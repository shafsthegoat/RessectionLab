#include "ledger.hpp"

#include "attach.hpp"
#include "cutting.hpp"
#include "grasp.hpp"
#include "rigid.hpp"
#include "soft.hpp"

#include <algorithm>
#include <cmath>
#include <limits>
#include <set>
#include <stdexcept>
#include <unordered_map>
#include <unordered_set>

namespace resectionlab::physics {

// The components a grasp keeps from becoming bodies (``deferred_``), found again by the detachment law's own flood.
// Defined here so that the law itself stays as it is.
std::vector<CellBits> Attach::held_free_material(World& world) const {
    std::vector<CellBits> out;
    const auto* grid = world.find<MaterialGrid>();
    if (!grid || deferred_.empty()) return out;
    const auto held = held_samples(world);
    std::unordered_map<std::int64_t, std::uint64_t> seen;
    for (auto cell : deferred_) {
        if (!grid->valid(cell) || grid->owner(cell)) continue;
        for (auto rest = grid->mask(cell) & ~seen[cell]; rest; rest = grid->mask(cell) & ~seen[cell]) {
            const int sub = __builtin_ctzll(rest);
            const auto found = flood(world, *grid, cell, sub, nullptr, false, held, seen);
            seen[cell] |= std::uint64_t(1) << sub;
            if (found.far || found.tied || !found.holds) continue;
            for (const auto& [at, bits] : found.bits) out.push_back({at, bits});
        }
    }
    return out;
}

IntactSkull::IntactSkull(const World& world) : scene_(&world.scene()) {
    const auto* grid = world.find<MaterialGrid>();
    if (!grid) return;
    const auto& classes = grid->material_classes();
    const auto bone = std::find(classes.begin(), classes.end(), "bone");
    if (bone == classes.end()) return;
    const int wanted = static_cast<int>(bone - classes.begin());
    bone_.assign(static_cast<std::size_t>(grid->cell_count()), 0);
    Vec3 sum;
    for (std::int64_t cell = 0; cell < grid->cell_count(); ++cell) {
        if (grid->material_class(cell) != wanted || !grid->rest_mask(cell)) continue;
        bone_[static_cast<std::size_t>(cell)] = 1;
        const auto ijk = grid->index(cell);
        sum = sum + Vec3{double(ijk[0]), double(ijk[1]), double(ijk[2])};
        ++count_;
    }
    if (!count_) return;
    voxelCentre_ = (1. / double(count_)) * sum;
    centre_ = scene_->to_ras(voxelCentre_);
}

// Whether a bone cell lies on ``from`` + t * d for t in [0, until] (voxels; exact grid traversal, cell i covers
// [i-.5, i+.5)). The walk ends where the ray leaves the grid; a start outside the grid meets nothing.
bool IntactSkull::meets(Vec3 from, Vec3 direction, double until) const {
    const double at[3] = {from.x, from.y, from.z}, d[3] = {direction.x, direction.y, direction.z};
    const auto& shape = scene_->shape();
    std::int64_t i[3];
    int step[3];
    double next[3], delta[3];
    for (int a = 0; a < 3; ++a) {
        const double rounded = std::floor(at[a] + .5);
        if (!(rounded >= 0. && rounded < double(shape[a]))) return false;
        i[a] = static_cast<std::int64_t>(rounded);
        step[a] = d[a] > 0. ? 1 : d[a] < 0. ? -1 : 0;
        delta[a] = step[a] ? 1. / std::fabs(d[a]) : std::numeric_limits<double>::infinity();
        next[a] = step[a] ? (double(i[a]) + .5 * step[a] - at[a]) / d[a] : std::numeric_limits<double>::infinity();
    }
    for (;;) {
        if (bone_[static_cast<std::size_t>((i[0] * shape[1] + i[1]) * shape[2] + i[2])]) return true;
        const int a = next[0] <= next[1] ? (next[0] <= next[2] ? 0 : 2) : (next[1] <= next[2] ? 1 : 2);
        if (!(next[a] <= until)) return false;
        i[a] += step[a];
        if (i[a] < 0 || i[a] >= shape[a]) return false;
        next[a] += delta[a];
    }
}

Side IntactSkull::side(Vec3 point) const {
    if (!count_) return Side::Unknown;
    const Vec3 v = scene_->to_voxel(point), d = v - voxelCentre_;
    if (meets(v, d, std::numeric_limits<double>::infinity())) return Side::Inside;
    return meets(voxelCentre_, d, 1.) ? Side::Outside : Side::Inside;
}

namespace {

std::uint64_t count(std::uint64_t bits) { return static_cast<std::uint64_t>(__builtin_popcountll(bits)); }

// The source-frame point a body's pose carries to ``pose.position``: the two volume centroids (as grasp.cpp).
Vec3 source_origin(const RigidBody& b, const MaterialGrid& grid, const std::vector<CellBits>& cells) {
    Vec3 source, centred;
    double samples = 0., volume = 0.;
    for (const auto& [cell, bits] : cells)
        for (auto rest = bits; rest; rest &= rest - 1) {
            source = source + grid.sample_centre(cell, __builtin_ctzll(rest));
            ++samples;
        }
    for (const auto& part : b.parts) {
        const auto h = part.box.half;
        const double v = h.x * h.y * h.z;
        centred = centred + v * part.box.centre;
        volume += v;
    }
    return (1. / samples) * source - (1. / volume) * centred;
}

// inside, outside or crossing (both), over the piece's sample positions; unknown without a skull.
struct Sides {
    bool inside = false, outside = false, unknown = false;
    void add(Side s) {
        inside |= s == Side::Inside;
        outside |= s == Side::Outside;
        unknown |= s == Side::Unknown;
    }
    bool settled() const { return unknown || (inside && outside); }
};

}  // namespace

MaterialLedger material_ledger(World& world, const std::map<std::uint32_t, bool>& startBodies,
                               const std::vector<std::int64_t>& targetCells) {
    const auto* grid = world.find<MaterialGrid>();
    if (!grid) throw std::invalid_argument("PHYSICS_LEDGER_UNAVAILABLE: no material grid");
    const auto* rigid = world.find<Rigid>();
    const auto* grasp = world.find<Grasp>();
    const auto* cutting = world.find<Cutting>();
    const auto* attach = world.find<Attach>();
    const auto* soft = world.find<Soft>();
    const auto& scene = world.scene();
    MaterialLedger out;
    const std::unordered_set<std::int64_t> wanted(targetCells.begin(), targetCells.end());
    for (auto cell : wanted)
        if (!grid->valid(cell)) throw std::invalid_argument("MATERIAL_QUERY_INVALID: cell");

    // Samples that are not static attached anatomy, by cell: what the passes below have placed.
    std::unordered_map<std::int64_t, std::uint64_t> taken;
    auto put = [&](Place place, std::int64_t cell, std::uint64_t bits, const char* reason = nullptr) {
        if (!bits) return;
        const auto label = grid->label(cell);
        out.labels[label].at[static_cast<int>(place)] += count(bits);
        if (reason) out.reasons[reason][label] += count(bits);
        if (wanted.count(cell)) out.target[label].at[static_cast<int>(place)] += count(bits);
        taken[cell] |= bits;
    };

    std::unique_ptr<IntactSkull> skull;
    auto rim = [&]() -> const IntactSkull& {
        if (!skull) skull = std::make_unique<IntactSkull>(world);
        return *skull;
    };
    auto placed = [&](const Sides& s, const char*& reason) {
        reason = nullptr;
        if (s.unknown) { reason = "noSkull"; return std::pair<Place, const char*>{Place::Unresolved, "unknown"}; }
        if (s.inside && s.outside) {
            reason = "crossing";
            return std::pair<Place, const char*>{Place::InTransit, "crossing"};
        }
        return s.outside ? std::pair<Place, const char*>{Place::ExtractedOutside, "outside"}
                         : std::pair<Place, const char*>{Place::LooseInside, "inside"};
    };

    // --- owned cells: detached bodies, then the start's flaps (owners that are not rigid bodies) ---
    std::map<std::uint32_t, std::vector<CellBits>> owned;
    for (const auto& [cell, body] : grid->owners())
        if (grid->mask(cell)) owned[body].push_back({cell, grid->mask(cell)});
    for (auto& [id, cells] : owned)
        std::sort(cells.begin(), cells.end(), [](const CellBits& a, const CellBits& b) { return a.cell < b.cell; });
    // A body hinged to the world, bonded to anatomy, or hinged to such a body is still attached.
    std::set<std::uint32_t> anchored;
    if (attach)
        for (const auto& bond : attach->bonds())
            if (bond.body) anchored.insert(bond.body);
    if (rigid)
        for (bool grew = true; grew;) {
            grew = false;
            for (const auto& [id, joint] : rigid->hinges())
                if ((!joint.parent || anchored.count(joint.parent)) && anchored.insert(joint.child).second) grew = true;
        }
    for (const auto& [id, cells] : owned) {
        if (!rigid || !rigid->bodies().count(id)) {
            const auto declared = startBodies.find(id);
            for (const auto& [cell, bits] : cells) {
                if (declared == startBodies.end()) put(Place::Unresolved, cell, bits, "undeclaredStartBody");
                else put(declared->second ? Place::ExtractedOutside : Place::Attached, cell, bits);
            }
            continue;
        }
        const auto& body = rigid->body(id);
        bool held = false;
        if (grasp)
            for (int slot : {LEFT, RIGHT}) held |= grasp->hand(slot).body == id;
        LedgerBody row;
        row.id = id;
        for (const auto& c : cells) row.samples += count(c.bits);
        Place place = Place::Attached;
        const char* reason = nullptr;
        if (anchored.count(id)) row.state = "attached";
        else if (held) {
            place = Place::InTransit;
            reason = "held";
            row.state = "held";
        } else {
            Sides sides;
            const Vec3 origin = source_origin(body, *grid, cells);
            const Quat q = unit(body.pose.quaternion);
            for (const auto& [cell, bits] : cells) {
                for (auto rest = bits; rest && !sides.settled(); rest &= rest - 1)
                    sides.add(rim().side(body.pose.position +
                                         rotate(q, grid->sample_centre(cell, __builtin_ctzll(rest)) - origin)));
                if (sides.settled()) break;
            }
            const auto where = placed(sides, reason);
            place = where.first;
            row.state = where.second;
        }
        out.bodies.push_back(row);
        for (const auto& [cell, bits] : cells) put(place, cell, bits, reason);
    }

    // --- cut free while a hand holds it: still static until the hold ends ---
    if (attach)
        for (const auto& [cell, bits] : attach->held_free_material(world))
            put(Place::InTransit, cell, bits & ~taken[cell], "cutFreeWhileHeld");

    // --- free pieces kept in the soft mesh (opt-in free soft) ---
    if (soft && soft->free_soft())
        for (int r = 0; r < static_cast<int>(soft->region_count()); ++r) {
            if (!soft->has_mobile(r)) continue;
            const auto& labels = soft->region_input(r).labels;
            std::map<int, std::vector<std::pair<std::int64_t, int>>> pieces;
            for (std::int64_t cell = 0; cell < grid->cell_count(); ++cell) {
                if (!std::binary_search(labels.begin(), labels.end(), grid->label(cell)) || grid->owner(cell)) continue;
                const auto held = taken.find(cell);
                for (auto rest = grid->mask(cell) & ~(held == taken.end() ? 0 : held->second); rest; rest &= rest - 1) {
                    const int sub = __builtin_ctzll(rest);
                    const int component = soft->mobile_component(r, grid->sample_centre(cell, sub));
                    if (component >= 0) pieces[component].emplace_back(cell, sub);
                }
            }
            std::set<int> gripped;
            if (grasp)
                for (int slot : {LEFT, RIGHT})
                    for (const auto& p : grasp->hand(slot).points)
                        if (p.region == r) gripped.insert(soft->mobile_component(r, grid->sample_centre(p.cell, p.sub)));
            for (const auto& [component, samples] : pieces) {
                Place place = Place::InTransit;
                const char* reason = "held";
                if (!gripped.count(component)) {
                    std::vector<Vec3> rest;
                    for (const auto& [cell, sub] : samples) rest.push_back(grid->sample_centre(cell, sub));
                    Sides sides;
                    for (const auto p : soft->deformed(r, rest)) {
                        sides.add(rim().side(p));
                        if (sides.settled()) break;
                    }
                    place = placed(sides, reason).first;
                }
                for (const auto& [cell, sub] : samples) put(place, cell, std::uint64_t(1) << sub, reason);
            }
        }

    // --- every cell: at rest, at the start, and what static anatomy still holds ---
    const auto& input = grid->input();
    std::unordered_map<std::int64_t, std::uint64_t> startMasks;
    for (std::size_t i = 0; i < input.startCells.size(); ++i) startMasks[input.startCells[i]] = input.startMasks[i];
    for (auto cell : input.startEmptied) startMasks[cell] = 0;
    for (std::int64_t cell = 0; cell < grid->cell_count(); ++cell) {
        const auto label = grid->label(cell);
        if (!label) continue;
        const auto rest = grid->rest_mask(cell), now = grid->mask(cell);
        const auto edited = startMasks.find(cell);
        const auto start = edited == startMasks.end() ? rest : edited->second;
        auto& row = out.labels[label];
        row.rest += count(rest);
        row.start += count(start);
        const auto placedBits = taken.find(cell);
        const auto attached = now & ~(placedBits == taken.end() ? 0 : placedBits->second);
        row.at[static_cast<int>(Place::Attached)] += count(attached);
        if (wanted.count(cell)) {
            auto& t = out.target[label];
            t.start += count(start);
            t.removed += count(start & ~now);
            t.at[static_cast<int>(Place::Attached)] += count(attached);
        }
    }

    // --- what left the grid, from the running counters ---
    std::map<std::uint16_t, std::uint64_t> startRemoved(input.startRemovedByLabel.begin(),
                                                        input.startRemovedByLabel.end());
    std::map<std::uint16_t, std::uint64_t> cut, aspirated;
    std::set<std::uint16_t> unsplit;
    if (cutting) {
        cut = cutting->removed_by_label();
        out.aspiratedTotal = cutting->removed_by_flag()[static_cast<std::size_t>(ToolFlag::Suction)];
        // Exact per kind; per label when one label of the kind lost material, or all the kind's labels lost it only so.
        std::map<std::int32_t, std::uint64_t> kinds = cutting->removed_by_kind();
        std::uint64_t kinded = 0;
        for (const auto& [kind, n] : kinds) kinded += n;
        if (out.aspiratedTotal > kinded) kinds[-1] = out.aspiratedTotal - kinded;
        std::map<std::int32_t, std::vector<std::uint16_t>> members;
        for (const auto& [label, n] : cut)
            if (n && cutting->material(label).fragmentation > 0.) members[cutting->material(label).kind].push_back(label);
        for (const auto& [kind, total] : kinds) {
            if (!total) continue;
            const auto& labels = members[kind];
            std::uint64_t sum = 0;
            for (auto label : labels) sum += cut.at(label);
            if (sum == total)
                for (auto label : labels) aspirated[label] = cut.at(label);
            else if (labels.size() == 1) aspirated[labels[0]] = total;
            else {
                out.unsplitByKind[kind] = total;
                unsplit.insert(labels.begin(), labels.end());
            }
        }
    }
    const auto& counter = grid->removed_by_label();
    for (std::size_t l = 1; l < counter.size(); ++l)
        if (counter[l]) out.labels[static_cast<std::uint16_t>(l)];
    for (auto& [label, row] : out.labels) {
        const auto at = [&](const std::map<std::uint16_t, std::uint64_t>& m) {
            const auto found = m.find(label);
            return found == m.end() ? std::uint64_t(0) : found->second;
        };
        const std::uint64_t removed = (label < counter.size() ? counter[label] : 0) - at(startRemoved);
        const std::uint64_t extracted = grasp ? at(grasp->extracted()) : 0;
        const std::uint64_t cutHere = at(cut), sucked = std::min(at(aspirated), cutHere);
        const std::int64_t unbooked = std::int64_t(removed) - std::int64_t(extracted) - std::int64_t(cutHere);
        row.at[static_cast<int>(Place::ExtractedOutside)] += extracted;
        row.at[static_cast<int>(Place::Aspirated)] += at(aspirated);
        auto unresolved = [&](const char* reason, std::uint64_t n) {
            if (!n) return;
            row.at[static_cast<int>(Place::Unresolved)] += n;
            out.reasons[reason][label] += n;
        };
        unresolved(unsplit.count(label) ? "splitUnknown" : "cutByOtherLaw", cutHere - sucked);
        unresolved("unbooked", unbooked > 0 ? std::uint64_t(unbooked) : 0);
        std::int64_t sum = 0;
        for (auto n : row.at) sum += std::int64_t(n);
        row.identityResidual = std::int64_t(row.start) - sum;
    }

    std::set<std::uint16_t> weightless;
    for (const auto& entry : scene.label_table()) {
        const bool dense = std::any_of(entry.properties.begin(), entry.properties.end(),
                                       [](const auto& p) { return p.first == "densityKgPerM3" && p.second > 0.; });
        const auto found = out.labels.find(entry.label);
        if (!dense && found != out.labels.end() && found->second.start) weightless.insert(entry.label);
    }
    out.labelsWithoutDensity.assign(weightless.begin(), weightless.end());
    if (skull) {
        out.skullCells = skull->cells();
        out.skullCentre = skull->centre();
    }
    return out;
}

}  // namespace resectionlab::physics
