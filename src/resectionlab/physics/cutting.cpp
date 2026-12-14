#include "cutting.hpp"

#include <algorithm>
#include <chrono>
#include <cmath>
#include <limits>
#include <stdexcept>

#include "contact.hpp"
#include "soft.hpp"
#include "tools.hpp"

namespace resectionlab::physics {

namespace {

constexpr double INF = std::numeric_limits<double>::infinity();
constexpr double DEFAULT_EDGE_RADIUS_MM = .01;        // B2's fixture wedge (not from the literature)
constexpr double DEFAULT_INCLUDED_ANGLE_DEG = 15.;
constexpr double MAX_ADVANCE_MM = 1.;   // one tick's kerf never runs further than the contact sweep's chunk

double now_ms() {
    return std::chrono::duration<double, std::milli>(std::chrono::steady_clock::now().time_since_epoch()).count();
}

[[noreturn]] void invalid(const std::string& what) { throw std::invalid_argument("PHYSICS_CUTTING_INVALID: " + what); }

double number(const NumericMap& map, const char* key, double fallback) {
    for (const auto& [k, v] : map)
        if (k == key) return v;
    return fallback;
}
bool has(const NumericMap& map, const char* key) {
    for (const auto& [k, v] : map)
        if (k == key) return true;
    return false;
}

double capsule_clearance(Vec3 a, Vec3 b, double radius, Vec3 p, Vec3* closest) {
    const Vec3 d = b - a;
    const double dd = dot(d, d);
    const double t = dd > 0. ? std::clamp(dot(p - a, d) / dd, 0., 1.) : 0.;
    const Vec3 q = a + t * d;
    if (closest) *closest = q;
    return norm(p - q) - radius;
}

double point_segment(Vec3 p, Vec3 a, Vec3 b) {
    const Vec3 d = b - a;
    const double dd = dot(d, d);
    const double t = dd > 0. ? std::clamp(dot(p - a, d) / dd, 0., 1.) : 0.;
    return norm(p - a - t * d);
}

// The unit eigenvector of the largest eigenvalue of a symmetric 3x3 (cyclic Jacobi).
Vec3 principal(const hex8::M3& m, double* value) {
    double a[3][3] = {{m[0], m[1], m[2]}, {m[3], m[4], m[5]}, {m[6], m[7], m[8]}};
    double v[3][3] = {{1, 0, 0}, {0, 1, 0}, {0, 0, 1}};
    for (int sweep = 0; sweep < 32; ++sweep) {
        const double off = a[0][1] * a[0][1] + a[0][2] * a[0][2] + a[1][2] * a[1][2];
        if (off < 1e-30) break;
        for (int p = 0; p < 2; ++p)
            for (int q = p + 1; q < 3; ++q) {
                if (std::fabs(a[p][q]) < 1e-300) continue;
                const double theta = (a[q][q] - a[p][p]) / (2. * a[p][q]);
                const double t = (theta >= 0. ? 1. : -1.) / (std::fabs(theta) + std::sqrt(theta * theta + 1.));
                const double c = 1. / std::sqrt(t * t + 1.), s = t * c;
                for (int k = 0; k < 3; ++k) {
                    const double akp = a[k][p], akq = a[k][q];
                    a[k][p] = c * akp - s * akq;
                    a[k][q] = s * akp + c * akq;
                }
                for (int k = 0; k < 3; ++k) {
                    const double apk = a[p][k], aqk = a[q][k];
                    a[p][k] = c * apk - s * aqk;
                    a[q][k] = s * apk + c * aqk;
                }
                for (int k = 0; k < 3; ++k) {
                    const double vkp = v[k][p], vkq = v[k][q];
                    v[k][p] = c * vkp - s * vkq;
                    v[k][q] = s * vkp + c * vkq;
                }
            }
    }
    int best = 0;
    for (int i = 1; i < 3; ++i)
        if (a[i][i] > a[best][best]) best = i;
    *value = a[best][best];
    return unit(Vec3{v[0][best], v[1][best], v[2][best]});
}

}  // namespace

void HandCut::save(Writer& w) const {
    w.f64(capacityCarryMm3);
    w.f64(aspirationCarryMm3);
    w.u64(edgeLoads.size());
    for (std::size_t i = 0; i < edgeLoads.size(); ++i) {
        w.vec3(edgeLoads[i]);
        w.u8(edgeStiff[i]);
    }
    w.str(jawInstrument);
    w.f64(jawAperture);
    w.str(law);
    w.str(reason);
    w.i64(removedSubSamples);
    w.i64(emptiedCells);
    w.f64(edgeLengthMm);
    w.f64(lineLoadNPerMm);
    w.f64(requiredNPerMm);
    w.f64(advanceMm);
}

void HandCut::load(Reader& r) {
    capacityCarryMm3 = r.f64();
    aspirationCarryMm3 = r.f64();
    edgeLoads.assign(r.count(25), Vec3{});
    edgeStiff.assign(edgeLoads.size(), 0);
    for (std::size_t i = 0; i < edgeLoads.size(); ++i) {
        edgeLoads[i] = r.vec3();
        edgeStiff[i] = r.u8();
    }
    jawInstrument = r.str();
    jawAperture = r.f64();
    law = r.str();
    reason = r.str();
    removedSubSamples = r.i64();
    emptiedCells = r.i64();
    edgeLengthMm = r.f64();
    lineLoadNPerMm = r.f64();
    requiredNPerMm = r.f64();
    advanceMm = r.f64();
}

Cutting::Cutting(std::shared_ptr<const Scene> scene) : scene_(std::move(scene)) {
    if (!scene_ || !scene_->material()) invalid("the cutting family needs the material grid");
    materials_.assign(65536, CutMaterial());
    for (const auto& entry : scene_->label_table()) {
        auto& m = materials_[entry.label];
        const auto& p = entry.properties;
        m.toughness = number(p, "cuttingToughnessNPerMm", 0.);
        m.wedgeMPa = number(p, "wedgeResistanceMPa", 0.);
        m.edgeCuttable = has(p, "cuttingToughnessNPerMm") && has(p, "wedgeResistanceMPa");
        m.punctureMPa = number(p, "punctureStrengthMPa", 0.);
        m.punctures = has(p, "punctureStrengthMPa");
        m.fragmentation = number(p, "fragmentationRelativeRate", 0.);
        m.kind = static_cast<std::int32_t>(number(p, "fragmentationKind", -1.));
        m.vessel = number(p, "vesselWall", 0.) != 0.;
        if (m.toughness < 0. || m.wedgeMPa < 0. || m.punctureMPa < 0. || m.fragmentation < 0. ||
            (m.punctures && !(m.punctureMPa > 0.)))
            invalid("parameters of label " + std::to_string(entry.label));
    }
    for (const auto& entry : scene_->instruments()) {
        if (!(edge_radius(&entry) > 0.)) invalid("edgeRadiusMm of " + entry.id);
        const double angle = number(entry.numbers, "edgeIncludedAngleDeg", DEFAULT_INCLUDED_ANGLE_DEG);
        if (!(angle > 0. && angle < 180.)) invalid("edgeIncludedAngleDeg of " + entry.id);
        for (const char* key : {"ultrasonicBaseRateMm3PerSecond", "aspirationCapacityMm3PerSecond", "ultrasonicStrokeMm",
                                "suctionDrawMm", "defaultAmplitude", "defaultAspiration"})
            if (number(entry.numbers, key, 0.) < 0.) invalid(std::string(key) + " of " + entry.id);
    }
}

double Cutting::edge_radius(const InstrumentEntry* entry) const {
    return entry ? number(entry->numbers, "edgeRadiusMm", DEFAULT_EDGE_RADIUS_MM) : DEFAULT_EDGE_RADIUS_MM;
}

// --- state ----------------------------------------------------------------------------------------------------------
void Cutting::save(Writer& w) const {
    for (const auto& h : hands_) h.save(w);
    w.u64(lacerated_.size());
    for (const auto& [cell, cause] : lacerated_) {
        w.i64(cell);
        w.u32(cause);
    }
    w.u64(vesselCut_.size());
    for (auto cell : vesselCut_) w.i64(cell);
    w.u64(byLabel_.size());
    for (const auto& [label, n] : byLabel_) {
        w.u32(label);
        w.u64(n);
    }
    for (auto n : byFlag_) w.u64(n);
    w.u64(byKind_.size());
    for (const auto& [kind, n] : byKind_) {
        w.i64(kind);
        w.u64(n);
    }
}

void Cutting::load(Reader& r, std::uint32_t version) {
    if (version != VERSION) throw std::invalid_argument("PHYSICS_ARCHIVE_INVALID: cutting version");
    std::array<HandCut, 2> hands;
    for (auto& h : hands) h.load(r);
    std::map<std::int64_t, std::uint32_t> lacerated;
    for (auto n = r.count(12); n; --n) {
        const auto cell = r.i64();
        lacerated[cell] = r.u32();
    }
    std::vector<std::int64_t> vessel(r.count(8));
    for (auto& cell : vessel) cell = r.i64();
    std::map<std::uint16_t, std::uint64_t> byLabel;
    for (auto n = r.count(12); n; --n) {
        const auto label = r.u32();
        if (label > 65535) throw std::invalid_argument("PHYSICS_ARCHIVE_INVALID: cutting label");
        byLabel[static_cast<std::uint16_t>(label)] = r.u64();
    }
    std::array<std::uint64_t, 8> byFlag{};
    for (auto& n : byFlag) n = r.u64();
    std::map<std::int32_t, std::uint64_t> byKind;
    for (auto n = r.count(16); n; --n) {
        const auto kind = static_cast<std::int32_t>(r.i64());
        byKind[kind] = r.u64();
    }
    hands_ = hands;
    lacerated_ = std::move(lacerated);
    vesselCut_ = std::move(vessel);
    byLabel_ = std::move(byLabel);
    byFlag_ = byFlag;
    byKind_ = std::move(byKind);
}

void Cutting::restored(World&) {
    published_ = false;
    changed_.clear();
    timing_ = Timing();
}

void Cutting::publish(World&, Publication& out, std::uint64_t revision, bool full) {
    auto row_of = [&](std::int64_t cell, std::uint32_t* row) {
        const auto it = lacerated_.find(cell);
        row[0] = it == lacerated_.end() ? 0u : it->second;
        row[1] = std::binary_search(vesselCut_.begin(), vesselCut_.end(), cell) ? 1u : 0u;
    };
    if (full || !published_) {
        std::vector<std::int64_t> keys;
        for (const auto& [cell, cause] : lacerated_) keys.push_back(cell);
        std::vector<std::uint32_t> rows(2 * keys.size());
        for (std::size_t i = 0; i < keys.size(); ++i) row_of(keys[i], &rows[2 * i]);
        out.replace(FIELD_INJURY, RowType::U32, 2, keys.data(), rows.data(), keys.size(), revision);
        published_ = true;
        changed_.clear();
        return;
    }
    if (changed_.empty()) return;
    std::sort(changed_.begin(), changed_.end());
    changed_.erase(std::unique(changed_.begin(), changed_.end()), changed_.end());
    std::vector<std::uint32_t> rows(2 * changed_.size());
    for (std::size_t i = 0; i < changed_.size(); ++i) row_of(changed_[i], &rows[2 * i]);
    out.upsert(FIELD_INJURY, RowType::U32, 2, changed_.data(), rows.data(), changed_.size(), revision);
    changed_.clear();
}

// --- helpers --------------------------------------------------------------------------------------------------------
std::vector<Cutting::Point> Cutting::gather(World& world, const std::vector<std::pair<Vec3, Vec3>>& segments,
                                            double reach) const {
    const auto& grid = *world.find<MaterialGrid>();
    auto* soft = world.find<Soft>();
    const auto& shape = scene_->shape();
    const auto& sp = scene_->spacing();
    const double h = std::min({sp.x, sp.y, sp.z});
    // Soft-active cells move: widen the rest-frame search by the largest displacement of the regions.
    double moved = 0.;
    std::vector<std::vector<std::int64_t>> gids;
    if (soft) {
        for (std::size_t r = 0; r < soft->region_count(); ++r) {
            gids.push_back(soft->active(static_cast<int>(r)));
            moved = std::max(moved, soft->report(static_cast<int>(r)).maxDisplacementMm);
        }
    }
    const double cellReach = .5 * norm(Vec3{sp.x, sp.y, sp.z});
    std::vector<std::int64_t> cells;
    for (const auto& [a, b] : segments) {
        const Vec3 va = scene_->to_voxel(a), vb = scene_->to_voxel(b);
        const double pad = (reach + moved + cellReach) / h + 1.;
        std::array<std::int64_t, 3> lo, hi;
        const double ca[3] = {va.x, va.y, va.z}, cb[3] = {vb.x, vb.y, vb.z};
        bool empty = false;
        for (int ax = 0; ax < 3; ++ax) {
            lo[ax] = std::max<std::int64_t>(0, static_cast<std::int64_t>(std::floor(std::min(ca[ax], cb[ax]) - pad)));
            hi[ax] = std::min<std::int64_t>(shape[ax] - 1, static_cast<std::int64_t>(std::ceil(std::max(ca[ax], cb[ax]) + pad)));
            if (lo[ax] > hi[ax]) empty = true;
        }
        if (empty) continue;
        for (auto i = lo[0]; i <= hi[0]; ++i)
            for (auto j = lo[1]; j <= hi[1]; ++j)
                for (auto k = lo[2]; k <= hi[2]; ++k) {
                    const auto cell = grid.cell_of(i, j, k);
                    if (!grid.label(cell) || !grid.mask(cell) || grid.owner(cell) != 0) continue;
                    const Vec3 centre = scene_->to_ras({static_cast<double>(i), static_cast<double>(j), static_cast<double>(k)});
                    if (point_segment(centre, a, b) > reach + moved + cellReach) continue;
                    cells.push_back(cell);
                }
    }
    std::sort(cells.begin(), cells.end());
    cells.erase(std::unique(cells.begin(), cells.end()), cells.end());
    // Which soft region (if any) holds each cell actively.
    std::vector<int> regionOf(cells.size(), -1);
    if (soft)
        for (std::size_t n = 0; n < cells.size(); ++n) {
            for (std::size_t r = 0; r < soft->region_count() && regionOf[n] < 0; ++r) {
                const auto& in = soft->region_input(static_cast<int>(r));
                if (gids[r].empty() || !std::binary_search(in.labels.begin(), in.labels.end(), grid.label(cells[n])))
                    continue;
                const auto ijk = grid.index(cells[n]);
                const auto s = static_cast<std::int64_t>(in.cellsPerElement);
                const std::int64_t Ej = (shape[1] + s - 1) / s, Ek = (shape[2] + s - 1) / s;
                const std::int64_t gid = (ijk[0] / s * Ej + ijk[1] / s) * Ek + ijk[2] / s;
                if (std::binary_search(gids[r].begin(), gids[r].end(), gid)) regionOf[n] = static_cast<int>(r);
            }
        }
    std::vector<Point> out;
    std::vector<std::vector<std::size_t>> softIndex(gids.size());
    std::vector<std::vector<Vec3>> softRest(gids.size());
    for (std::size_t n = 0; n < cells.size(); ++n) {
        const auto bits = grid.mask(cells[n]);
        for (int sub = 0; sub < GRID_SAMPLES; ++sub) {
            if (!(bits >> sub & 1u)) continue;
            const Vec3 p = grid.sample_centre(cells[n], sub);
            if (regionOf[n] >= 0) {
                softIndex[static_cast<std::size_t>(regionOf[n])].push_back(out.size());
                softRest[static_cast<std::size_t>(regionOf[n])].push_back(p);
            }
            out.push_back({cells[n], sub, p});
        }
    }
    for (std::size_t r = 0; r < softIndex.size(); ++r) {
        if (softIndex[r].empty()) continue;
        const auto deformed = soft->deformed(static_cast<int>(r), softRest[r]);
        for (std::size_t i = 0; i < softIndex[r].size(); ++i) out[softIndex[r][i]].p = deformed[i];
    }
    return out;
}

void Cutting::book(World& world, int slot, const std::vector<CellBits>& edits, std::uint32_t cause, int flag) {
    if (edits.empty()) return;
    auto& grid = *world.find<MaterialGrid>();
    std::int64_t samples = 0, emptied = 0;
    for (const auto& e : edits) {
        const auto before = grid.mask(e.cell);
        const auto taken = before & e.bits;
        if (!taken) continue;
        const auto n = static_cast<std::uint64_t>(__builtin_popcountll(taken));
        samples += static_cast<std::int64_t>(n);
        if (taken == before) ++emptied;
        const auto label = grid.label(e.cell);
        byLabel_[label] += n;
        byFlag_[static_cast<std::size_t>(flag)] += n;
        const auto& m = materials_[label];
        if (cause == CAUSE_FRAGMENTATION && m.kind >= 0) byKind_[m.kind] += n;
        lacerated_[e.cell] |= cause;
        changed_.push_back(e.cell);
        if (m.vessel) {
            const auto at = std::lower_bound(vesselCut_.begin(), vesselCut_.end(), e.cell);
            if (at == vesselCut_.end() || *at != e.cell) vesselCut_.insert(at, e.cell);
        }
    }
    grid.clear_cells(edits, grid.tool_front(world, slot, cause, edits));
    if (slot >= 0) {
        auto& h = hands_[static_cast<std::size_t>(slot)];
        h.removedSubSamples += samples;
        h.emptiedCells += emptied;
    }
}

// Group (cell, sub) points into per-cell bit edits, ascending cells.
static std::vector<CellBits> edits_of(std::vector<std::pair<std::int64_t, int>> taken) {
    std::sort(taken.begin(), taken.end());
    std::vector<CellBits> out;
    for (const auto& [cell, sub] : taken) {
        if (out.empty() || out.back().cell != cell) out.push_back({cell, 0});
        out.back().bits |= std::uint64_t(1) << sub;
    }
    return out;
}

// --- 1. sharp edges -------------------------------------------------------------------------------------------------
// End of a tick: each sharp part's load on the anatomy (the coupling force on static anatomy, else its soft rows).
void Cutting::edge_loads(World& world, int slot) {
    auto& h = hands_[static_cast<std::size_t>(slot)];
    h.edgeLoads.clear();
    h.edgeStiff.clear();
    const auto* contact = world.find<Contact>();
    auto* soft = world.find<Soft>();
    if (!contact) return;
    const auto& hand = world.hands().hand[static_cast<std::size_t>(slot)];
    const auto& c = contact->hand(slot);
    if (!c.tracking || !hand.inserted || c.instrument != hand.instrument || !c.contact) return;
    const auto& shape = world.tool_shape(slot);
    bool any = false;
    for (const auto& part : shape.parts) any |= tool_flag(part.form) == ToolFlag::SharpEdge;
    if (!any) return;
    const auto capsules = posed(shape, c.actual, hand.aperture(shape));
    const auto& sp = scene_->spacing();
    const double hs = std::min({sp.x, sp.y, sp.z}) / GRID_N;
    struct Row { Vec3 world, force; };
    std::vector<Row> rows;
    if (soft && !c.stiff)
        for (std::size_t r = 0; r < soft->region_count(); ++r) {
            const auto& sources = contact->row_sources(static_cast<int>(r));
            const auto& forces = soft->report(static_cast<int>(r)).contactForces;
            if (forces.size() != sources.size()) continue;
            for (std::size_t i = 0; i < sources.size(); ++i)
                if (sources[i].slot == slot && forces[i] > 0.) rows.push_back({sources[i].world, sources[i].normal * forces[i]});
        }
    h.edgeLoads.assign(shape.parts.size(), Vec3{});
    h.edgeStiff.assign(shape.parts.size(), 0);
    for (std::size_t i = 0; i < shape.parts.size(); ++i) {
        if (tool_flag(shape.parts[i].form) != ToolFlag::SharpEdge) continue;
        if (c.stiff) {
            h.edgeLoads[i] = c.force;
            h.edgeStiff[i] = 1;
            continue;
        }
        const auto& cap = capsules[i];
        for (const auto& row : rows)
            if (capsule_clearance(cap.a, cap.b, cap.radius, row.world, nullptr) < contact->parameters().rowMarginMm + hs)
                h.edgeLoads[i] = h.edgeLoads[i] + row.force;
    }
}

// Start of a tick: the kerf of each loaded sharp part at the tool's actual pose.
void Cutting::sharp_edges(World& world, int slot) {
    const auto* contact = world.find<Contact>();
    const auto& grid = *world.find<MaterialGrid>();
    auto& h = hands_[static_cast<std::size_t>(slot)];
    if (!contact || h.edgeLoads.empty()) return;
    const auto& hand = world.hands().hand[static_cast<std::size_t>(slot)];
    const auto& c = contact->hand(slot);
    const auto& shape = world.tool_shape(slot);
    if (!c.tracking || !hand.inserted || c.instrument != hand.instrument || h.edgeLoads.size() != shape.parts.size()) {
        h.edgeLoads.clear();
        h.edgeStiff.clear();
        return;
    }
    const auto* entry = scene_->instrument(hand.instrument);
    const Coupling k = coupling_of(entry);
    const double tol = contact->parameters().stiffToleranceMm;
    const auto& sp = scene_->spacing();
    const double hs = std::min({sp.x, sp.y, sp.z}) / GRID_N;
    // The blade's thickness at its engaged depth: the wedge (edge radius, included angle) one sub-sample behind the
    // edge, the depth over which the law resolves the engaged material; never more than the part's cover.
    const double angle = entry ? number(entry->numbers, "edgeIncludedAngleDeg", DEFAULT_INCLUDED_ANGLE_DEG)
                               : DEFAULT_INCLUDED_ANGLE_DEG;
    const double wedge = 2. * edge_radius(entry) + 2. * hs * std::tan(.5 * angle * M_PI / 180.);
    const Pose pose = c.actual;
    const auto capsules = posed(shape, pose, hand.aperture(shape));
    const Vec3 nb = unit(rotate(unit(pose.quaternion), {0., 1., 0.}));   // blade-plane normal (thickness)
    for (std::size_t index = 0; index < shape.parts.size(); ++index) {
        const Vec3 load = h.edgeLoads[index];
        const double magnitude = norm(load);
        if (!(magnitude > 0.)) continue;
        const auto& cap = capsules[index];
        const double t = std::min(wedge, 2. * cap.radius);
        Vec3 a = load - nb * dot(load, nb);
        if (norm(a) < 1e-6 * magnitude) continue;   // a load on the blade's flat side
        a = unit(a);
        const Vec3 across = unit(cross(nb, a));
        const double Fa = dot(load, a);
        if (!(Fa > 0.)) continue;
        const double band = tol + hs;
        const double reach = cap.radius + band + MAX_ADVANCE_MM;
        const auto points = gather(world, {{cap.a, cap.b}}, reach);
        timing_.candidates += static_cast<std::int64_t>(points.size());
        double lo = INF, hi = -INF;
        std::vector<std::size_t> engaged;
        for (std::size_t n = 0; n < points.size(); ++n) {
            Vec3 q;
            const double cl = capsule_clearance(cap.a, cap.b, cap.radius, points[n].p, &q);
            if (cl >= band) continue;
            const Vec3 out = points[n].p - q;
            if (dot(out, a) <= .25 * norm(out)) continue;   // not on the leading side
            engaged.push_back(n);
            const double x = dot(points[n].p, across);
            lo = std::min(lo, x);
            hi = std::max(hi, x);
        }
        if (engaged.empty()) continue;
        const double L = hi - lo + hs;
        const double q = Fa / L;
        h.edgeLengthMm = std::max(h.edgeLengthMm, L);
        h.lineLoadNPerMm = std::max(h.lineLoadNPerMm, q);
        // Labels the available line load can cut, and the nearest engaged sample of them.
        double required = INF, nearest = INF, cutRequired = 0.;
        for (auto n : engaged) {
            const auto& m = materials_[grid.label(points[n].cell)];
            const double need = m.edgeCuttable ? m.toughness + m.wedgeMPa * t : INF;
            required = std::min(required, need);
            if (need <= q) {
                cutRequired = std::max(cutRequired, need);
                nearest = std::min(nearest, capsule_clearance(cap.a, cap.b, cap.radius, points[n].p, nullptr));
            }
        }
        if (std::isfinite(required)) h.requiredNPerMm = std::max(h.requiredNPerMm, required);
        if (!std::isfinite(nearest)) {
            if (h.law.empty()) h.reason = BELOW_CUTTING_LOAD;
            continue;
        }
        // Advance: where the driver's spring balances q_req L, at least through the nearest cuttable engaged sample.
        // On soft rows the admittance takes the tool toward the command once the tissue gives way: the kerf reaches
        // as far as the command lies along a, so the tool is never driven into uncut tissue it already cut through.
        double s = (Fa - cutRequired * L) / k.stiffness;
        if (!h.edgeStiff[index]) s = std::max(s, dot(hand.position - pose.position, a));
        s = std::clamp(std::max(s, nearest + tol), 0., MAX_ADVANCE_MM);
        // The body the part sweeps over the advance, in steps of half a sub-sample (conservative at that spacing).
        const int steps = std::max(1, static_cast<int>(std::ceil(s / (.5 * hs))));
        std::vector<std::pair<std::int64_t, int>> taken;
        for (const auto& pt : points) {
            const auto& m = materials_[grid.label(pt.cell)];
            if (!(m.edgeCuttable && m.toughness + m.wedgeMPa * t <= q)) continue;
            Vec3 q0;
            capsule_clearance(cap.a, cap.b, cap.radius, pt.p, &q0);
            if (dot(pt.p - q0, a) <= -.5 * hs) continue;   // behind the edge's axis
            for (int i = 1; i <= steps; ++i) {
                const Vec3 da = a * (s * i / steps);
                if (capsule_clearance(cap.a + da, cap.b + da, cap.radius, pt.p, nullptr) < tol) {
                    taken.emplace_back(pt.cell, pt.sub);
                    break;
                }
            }
        }
        if (taken.empty()) continue;
        h.advanceMm = std::max(h.advanceMm, s);
        h.law = "sharpEdge";
        h.reason.clear();
        book(world, slot, edits_of(std::move(taken)), CAUSE_EDGE, static_cast<int>(ToolFlag::SharpEdge));
    }
}

// Closing jaws: the sweep of each moving edge from the last aperture to this tick's, loaded by the grip.
void Cutting::closing_jaws(World& world, int slot) {
    const auto& grid = *world.find<MaterialGrid>();
    const auto* contact = world.find<Contact>();
    auto& h = hands_[static_cast<std::size_t>(slot)];
    const auto& hand = world.hands().hand[static_cast<std::size_t>(slot)];
    const auto& shape = world.tool_shape(slot);
    const double now = hand.aperture(shape);
    const double before = h.jawInstrument == hand.instrument ? h.jawAperture : now;
    h.jawInstrument = hand.inserted ? hand.instrument : std::string();
    h.jawAperture = now;
    if (!hand.inserted || !(now < before - 1e-9) || !contact) return;
    const auto* entry = scene_->instrument(hand.instrument);
    const double grip = number(hand.parameters, "gripForceN", entry ? number(entry->numbers, "gripForceCapN", 1.) : 1.);
    const double tol = contact->parameters().stiffToleranceMm;
    const auto& sp = scene_->spacing();
    const double hs = std::min({sp.x, sp.y, sp.z}) / GRID_N;
    const double angle = entry ? number(entry->numbers, "edgeIncludedAngleDeg", DEFAULT_INCLUDED_ANGLE_DEG)
                               : DEFAULT_INCLUDED_ANGLE_DEG;
    const double wedge = 2. * edge_radius(entry) + 2. * hs * std::tan(.5 * angle * M_PI / 180.);
    const Pose pose = world.tool_pose(slot);
    const auto from = posed(shape, pose, before), to = posed(shape, pose, now);
    const Vec3 nb = unit(rotate(unit(pose.quaternion), {0., 1., 0.}));
    for (std::size_t index = 0; index < shape.parts.size(); ++index) {
        const auto& part = shape.parts[index];
        if (tool_flag(part.form) != ToolFlag::SharpEdge || (!any_nonzero(part.a1) && !any_nonzero(part.b1))) continue;
        const auto& c0 = from[index];
        const auto& c1 = to[index];
        Vec3 motion = .5 * ((c1.a + c1.b) - (c0.a + c0.b));
        motion = motion - nb * dot(motion, nb);
        if (!(norm(motion) > 1e-9)) continue;
        const Vec3 a = unit(motion);
        const Vec3 across = unit(cross(nb, a));
        const double travel = std::max(norm(c1.a - c0.a), norm(c1.b - c0.b));
        const int steps = std::max(1, static_cast<int>(std::ceil(travel / (.5 * hs))));
        const auto points = gather(world, {{c0.a, c0.b}, {c1.a, c1.b}}, c0.radius + travel + hs);
        timing_.candidates += static_cast<std::int64_t>(points.size());
        // The material in the edge's sweep: the engaged length and the cut set.
        std::vector<std::size_t> swept;
        double lo = INF, hi = -INF;
        for (std::size_t n = 0; n < points.size(); ++n) {
            for (int i = 0; i <= steps; ++i) {
                const double f = static_cast<double>(i) / steps;
                const Vec3 pa = c0.a + (c1.a - c0.a) * f, pb = c0.b + (c1.b - c0.b) * f;
                if (capsule_clearance(pa, pb, c0.radius, points[n].p, nullptr) < tol) {
                    swept.push_back(n);
                    const double x = dot(points[n].p, across);
                    lo = std::min(lo, x);
                    hi = std::max(hi, x);
                    break;
                }
            }
        }
        if (swept.empty()) continue;
        const double L = hi - lo + hs;
        const double q = grip / L;
        const double t = std::min(wedge, 2. * c0.radius);
        h.edgeLengthMm = std::max(h.edgeLengthMm, L);
        h.lineLoadNPerMm = std::max(h.lineLoadNPerMm, q);
        std::vector<std::pair<std::int64_t, int>> taken;
        double required = INF;
        for (auto n : swept) {
            const auto& m = materials_[grid.label(points[n].cell)];
            const double need = m.edgeCuttable ? m.toughness + m.wedgeMPa * t : INF;
            required = std::min(required, need);
            if (need <= q) taken.emplace_back(points[n].cell, points[n].sub);
        }
        if (std::isfinite(required)) h.requiredNPerMm = std::max(h.requiredNPerMm, required);
        if (taken.empty()) {
            if (h.law.empty()) h.reason = BELOW_CUTTING_LOAD;
            continue;
        }
        h.law = "sharpEdge";
        h.reason.clear();
        book(world, slot, edits_of(std::move(taken)), CAUSE_EDGE, static_cast<int>(ToolFlag::SharpEdge));
    }
}

// --- 2. ultrasonic fragmentation ------------------------------------------------------------------------------------
void Cutting::fragmentation(World& world, int slot, double dt) {
    const auto& grid = *world.find<MaterialGrid>();
    const auto& hand = world.hands().hand[static_cast<std::size_t>(slot)];
    auto& h = hands_[static_cast<std::size_t>(slot)];
    const auto& shape = world.tool_shape(slot);
    const auto* entry = scene_->instrument(hand.instrument);
    const double base = entry ? number(entry->numbers, "ultrasonicBaseRateMm3PerSecond", 0.) : 0.;
    bool driven = hand.active;
    for (const auto& o : world.pending().outcomes)
        if (o.slot == slot_name(slot) && o.operation == "apply" && o.status != "refused") driven = true;
    if (!hand.inserted || !shape.flatTube || !(base > 0.) || !driven) {
        h.capacityCarryMm3 = h.aspirationCarryMm3 = 0.;
        return;
    }
    const double amplitude = std::clamp(number(hand.parameters, "amplitude", number(entry->numbers, "defaultAmplitude", 0.)), 0., 1.);
    const double aspiration = std::clamp(number(hand.parameters, "aspiration", number(entry->numbers, "defaultAspiration", 0.)), 0., 1.);
    const double stroke = number(entry->numbers, "ultrasonicStrokeMm", 0.) * amplitude;
    const double draw = number(entry->numbers, "suctionDrawMm", 0.) * aspiration;
    const double aspirationRate = number(entry->numbers, "aspirationCapacityMm3PerSecond", INF);
    const auto* contact = world.find<Contact>();
    const double tol = contact ? contact->parameters().stiffToleranceMm : .05;
    const auto tube = posed(*shape.flatTube, world.tool_pose(slot));
    const Vec3 u = unit(tube.end - tube.start);
    const auto& sp = scene_->spacing();
    const double hs = std::min({sp.x, sp.y, sp.z}) / GRID_N;
    const double voxel = std::fabs(sp.x * sp.y * sp.z) / GRID_SAMPLES;   // mm^3 per sub-sample
    const double depth = std::max(stroke, stroke + draw) + .5 * hs;
    const auto points = gather(world, {{tube.end - u * tol, tube.end + u * depth}}, tube.outerRadius + hs);
    timing_.candidates += static_cast<std::int64_t>(points.size());
    struct Candidate { double z, r; std::int64_t cell; int sub; double cost; };
    std::vector<Candidate> zone;
    bool touched = false;
    for (const auto& pt : points) {
        const Vec3 w = pt.p - tube.end;
        const double z = dot(w, u);
        const double r = norm(w - u * z);
        if (z < -tol || r > tube.outerRadius) continue;
        const bool rim = r >= tube.innerRadius && z <= stroke + .5 * hs;
        const bool mouth = r < tube.innerRadius && z <= stroke + draw + .5 * hs;
        if (!rim && !mouth) continue;
        touched = true;
        const double rate = materials_[grid.label(pt.cell)].fragmentation;
        if (!(rate > 0.)) continue;
        zone.push_back({z, r, pt.cell, pt.sub, voxel / rate});
    }
    if (zone.empty()) {
        h.capacityCarryMm3 = h.aspirationCarryMm3 = 0.;
        if (h.law.empty()) h.reason = touched ? BELOW_CUTTING_LOAD : NO_TISSUE_IN_CUTTING_REGION;
        return;
    }
    std::sort(zone.begin(), zone.end(), [](const Candidate& x, const Candidate& y) {
        if (x.z != y.z) return x.z < y.z;
        if (x.r != y.r) return x.r < y.r;
        if (x.cell != y.cell) return x.cell < y.cell;
        return x.sub < y.sub;
    });
    double capacity = h.capacityCarryMm3 + base * amplitude * dt;
    double carry = h.aspirationCarryMm3 + (std::isfinite(aspirationRate) ? aspirationRate * aspiration * dt : INF);
    std::vector<std::pair<std::int64_t, int>> taken;
    std::size_t next = 0;
    for (; next < zone.size(); ++next) {
        const auto& cnd = zone[next];
        if (cnd.cost > capacity + 1e-12 || voxel > carry + 1e-12) break;
        capacity -= cnd.cost;
        carry -= voxel;
        taken.emplace_back(cnd.cell, cnd.sub);
    }
    // The remainder carries only while the zone still holds material it is saving for.
    h.capacityCarryMm3 = next < zone.size() ? std::max(0., capacity) : 0.;
    h.aspirationCarryMm3 = next < zone.size() && std::isfinite(carry) ? std::max(0., carry) : 0.;
    if (taken.empty()) return;
    h.law = "fragmentation";
    h.reason.clear();
    book(world, slot, edits_of(std::move(taken)), CAUSE_FRAGMENTATION, static_cast<int>(ToolFlag::Suction));
}

// --- 3. failure under a blunt tool ----------------------------------------------------------------------------------
void Cutting::failure(World& world) {
    auto* soft = world.find<Soft>();
    const auto* contact = world.find<Contact>();
    const auto& grid = *world.find<MaterialGrid>();
    if (!soft || !contact) return;
    const auto& sp = scene_->spacing();
    const double hs = std::min({sp.x, sp.y, sp.z}) / GRID_N;
    const double area = hs * hs;
    const auto& shape = scene_->shape();
    for (std::size_t r = 0; r < soft->region_count(); ++r) {
        const int region = static_cast<int>(r);
        const auto& report = soft->report(region);
        if (!report.solved) continue;
        // Puncture: per row, pressure over one sub-sample face.
        const auto& sources = contact->row_sources(region);
        const auto& forces = report.contactForces;
        std::array<std::vector<std::pair<std::int64_t, int>>, 2> punctured;
        if (forces.size() == sources.size()) {
            std::array<std::vector<ToolSolid>, 2> solids;
            for (int slot = LEFT; slot <= RIGHT; ++slot) {
                const auto& hand = world.hands().hand[static_cast<std::size_t>(slot)];
                const auto& ts = world.tool_shape(slot);
                if (hand.inserted) solids[static_cast<std::size_t>(slot)] = tool_solids(ts, world.tool_pose(slot), hand.aperture(ts));
            }
            for (std::size_t i = 0; i < sources.size(); ++i) {
                const auto& src = sources[i];
                const auto& m = materials_[grid.label(src.cell)];
                if (!m.punctures || !(forces[i] / area > m.punctureMPa)) continue;
                // The samples of the row's cell along the tool's face: within one sub-sample of the tool solids.
                const auto bits = grid.mask(src.cell);
                std::vector<Vec3> rest;
                std::vector<int> subs;
                for (int sub = 0; sub < GRID_SAMPLES; ++sub)
                    if (bits >> sub & 1u) {
                        rest.push_back(grid.sample_centre(src.cell, sub));
                        subs.push_back(sub);
                    }
                if (rest.empty()) continue;
                const auto moved = soft->deformed(region, rest);
                const auto& own = solids[static_cast<std::size_t>(src.slot)];
                for (std::size_t n = 0; n < moved.size(); ++n) {
                    double best = INF;
                    for (const auto& s : own) best = std::min(best, clearance(s, moved[n], nullptr));
                    if (best < hs && norm(moved[n] - src.world) <= 1.5 * hs)
                        punctured[static_cast<std::size_t>(src.slot)].emplace_back(src.cell, subs[n]);
                }
            }
        }
        for (int slot = LEFT; slot <= RIGHT; ++slot) {
            auto& list = punctured[static_cast<std::size_t>(slot)];
            if (list.empty()) continue;
            std::sort(list.begin(), list.end());
            list.erase(std::unique(list.begin(), list.end()), list.end());
            auto& h = hands_[static_cast<std::size_t>(slot)];
            if (h.law.empty()) h.law = "puncture";
            h.reason.clear();
            book(world, slot, edits_of(std::move(list)), CAUSE_PUNCTURE, static_cast<int>(ToolFlag::Blunt));
        }
        // Tear: elements past the region's tensile tear strain split along their plane of maximum tension.
        const auto& in = soft->region_input(region);
        if (!(in.tensileTearStrain > 0.) || !(report.maxDisplacementMm > 0.)) continue;
        std::vector<std::pair<std::int64_t, int>> torn;
        const std::int64_t s = in.cellsPerElement;
        const std::int64_t Ej = (shape[1] + s - 1) / s, Ek = (shape[2] + s - 1) / s;
        // Under a tool: the elements holding a cell of a contact row of this tick.
        std::vector<std::int64_t> under;
        for (const auto& src : sources) {
            const auto ijk = grid.index(src.cell);
            under.push_back((ijk[0] / s * Ej + ijk[1] / s) * Ek + ijk[2] / s);
        }
        std::sort(under.begin(), under.end());
        under.erase(std::unique(under.begin(), under.end()), under.end());
        if (under.empty()) continue;
        for (const auto& e : soft->strains(region)) {
            if (!(e.tensile > in.tensileTearStrain) || !std::binary_search(under.begin(), under.end(), e.gid)) continue;
            double value = 0.;
            const Vec3 n = principal(e.strain, &value);
            const std::int64_t ea = e.gid / (Ej * Ek), eb = (e.gid / Ek) % Ej, ec = e.gid % Ek;
            const Vec3 centre = scene_->to_ras({ea * s + .5 * (s - 1), eb * s + .5 * (s - 1), ec * s + .5 * (s - 1)});
            for (std::int64_t i = ea * s; i < std::min(shape[0], ea * s + s); ++i)
                for (std::int64_t j = eb * s; j < std::min(shape[1], eb * s + s); ++j)
                    for (std::int64_t k = ec * s; k < std::min(shape[2], ec * s + s); ++k) {
                        const auto cell = grid.cell_of(i, j, k);
                        if (!std::binary_search(in.labels.begin(), in.labels.end(), grid.label(cell)) || grid.owner(cell))
                            continue;
                        const auto bits = grid.mask(cell);
                        for (int sub = 0; sub < GRID_SAMPLES; ++sub)
                            if ((bits >> sub & 1u) && std::fabs(dot(grid.sample_centre(cell, sub) - centre, n)) <= .5 * hs + 1e-9)
                                torn.emplace_back(cell, sub);
                    }
        }
        if (!torn.empty()) {
            std::sort(torn.begin(), torn.end());
            torn.erase(std::unique(torn.begin(), torn.end()), torn.end());
            for (auto& h : hands_)
                if (h.law.empty()) h.law = "tear";
            book(world, -1, edits_of(std::move(torn)), CAUSE_TEAR, static_cast<int>(ToolFlag::Blunt));
        }
    }
}

// --- the tick -------------------------------------------------------------------------------------------------------
void Cutting::before_hands(World& world, double) {
    const double t0 = now_ms();
    timing_ = Timing();
    for (auto& h : hands_) {
        h.law.clear();
        h.reason.clear();
        h.removedSubSamples = h.emptiedCells = 0;
        h.edgeLengthMm = h.lineLoadNPerMm = h.requiredNPerMm = h.advanceMm = 0.;
    }
    if (!world.find<MaterialGrid>()) return;
    for (int slot = LEFT; slot <= RIGHT; ++slot) sharp_edges(world, slot);
    timing_.edgeMs = now_ms() - t0;
    timing_.ms = timing_.edgeMs;
}

void Cutting::after_families(World& world, double dt) {
    const double t0 = now_ms();
    if (!world.find<MaterialGrid>()) return;
    double t = now_ms();
    for (int slot = LEFT; slot <= RIGHT; ++slot) closing_jaws(world, slot);
    timing_.edgeMs += now_ms() - t;
    t = now_ms();
    for (int slot = LEFT; slot <= RIGHT; ++slot) fragmentation(world, slot, dt);
    timing_.fragmentationMs = now_ms() - t;
    t = now_ms();
    failure(world);
    timing_.failureMs = now_ms() - t;
    for (int slot = LEFT; slot <= RIGHT; ++slot) edge_loads(world, slot);
    // A tool with a law that removed nothing says why: nothing in its reach, or a load below what the material needs.
    const auto* contact = world.find<Contact>();
    for (int slot = LEFT; slot <= RIGHT; ++slot) {
        auto& h = hands_[static_cast<std::size_t>(slot)];
        if (!h.law.empty() || !h.reason.empty()) continue;
        const auto& hand = world.hands().hand[static_cast<std::size_t>(slot)];
        if (!hand.inserted) continue;
        const auto& shape = world.tool_shape(slot);
        const auto* entry = scene_->instrument(hand.instrument);
        bool law = shape.flatTube && entry && number(entry->numbers, "ultrasonicBaseRateMm3PerSecond", 0.) > 0.;
        for (const auto& part : shape.parts) law |= tool_flag(part.form) == ToolFlag::SharpEdge;
        if (law) h.reason = contact && contact->hand(slot).contact ? BELOW_CUTTING_LOAD : NO_TISSUE_IN_CUTTING_REGION;
    }
    // The hand's outcome of this tick carries what it removed.
    auto& outcomes = world.pending().outcomes;
    for (int slot = LEFT; slot <= RIGHT; ++slot) {
        const auto& h = hands_[static_cast<std::size_t>(slot)];
        for (auto it = outcomes.rbegin(); it != outcomes.rend(); ++it) {
            if (it->slot != slot_name(slot)) continue;
            if (it->status == "refused") break;
            it->removedSubSamples = h.removedSubSamples;
            it->removedCells = h.emptiedCells;
            it->effect = h.law;
            it->effectReason = h.reason;
            break;
        }
    }
    timing_.ms += now_ms() - t0;
}

}  // namespace resectionlab::physics
