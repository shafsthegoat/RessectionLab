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
        for (int a = 0; a < 3; ++a) {
            low_[a] = count_ ? std::min<std::int64_t>(low_[a], ijk[a]) : ijk[a];
            high_[a] = count_ ? std::max<std::int64_t>(high_[a], ijk[a]) : ijk[a];
        }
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
    const double at[3] = {v.x, v.y, v.z};
    for (int a = 0; a < 3; ++a)
        if (at[a] < double(low_[a]) - .5 || at[a] > double(high_[a]) + .5) return Side::Outside;   // beyond the skull's box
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

// Face-connected fragments of retained sub-samples. A node is one face-connected part of one cell's samples; parts
// join across a face when their cells belong to one bond group (a soft region, else a material class) or one is a
// soft region's cell against a tied label it has not released.
struct Fragments {
    std::vector<std::int64_t> cell;
    std::vector<std::uint64_t> bits;
    std::vector<std::int32_t> first;    // per cell, its first node or -1; a cell's nodes are consecutive
    std::vector<std::int32_t> parent;

    std::int32_t find(std::int32_t i) {
        while (parent[i] != i) i = parent[i] = parent[parent[i]];
        return i;
    }
    void join(std::int32_t a, std::int32_t b) {
        a = find(a);
        b = find(b);
        if (a != b) parent[std::max(a, b)] = std::min(a, b);
    }
    std::int32_t node(std::int64_t at, int sub) const {
        for (std::int32_t i = first[at]; i >= 0 && i < std::int32_t(cell.size()) && cell[i] == at; ++i)
            if (bits[i] >> sub & 1u) return i;
        return -1;
    }
};

std::uint64_t grow(std::uint64_t part, std::uint64_t mask) {
    constexpr std::uint64_t Y0 = 0x000F000F000F000Full, Y3 = Y0 << 12, Z0 = 0x1111111111111111ull, Z3 = Z0 << 3;
    for (;;) {
        const std::uint64_t next = (part | part << 16 | part >> 16 | (part & ~Y3) << 4 | (part & ~Y0) >> 4 |
                                    (part & ~Z3) << 1 | (part & ~Z0) >> 1) & mask;
        if (next == part) return part;
        part = next;
    }
}

struct Bonding {
    const MaterialGrid& grid;
    const Scene& scene;
    const Soft* soft;
    std::vector<std::int16_t> region;    // per label, its soft region or -1

    Bonding(const MaterialGrid& grid_, const Scene& scene_, const Soft* soft_)
        : grid(grid_), scene(scene_), soft(soft_), region(65536, -1) {
        if (scene.soft())
            for (std::size_t r = 0; r < scene.soft()->regions.size(); ++r)
                for (auto l : scene.soft()->regions[r].labels) region[l] = static_cast<std::int16_t>(r);
    }
    int group(std::int64_t cell) const {
        const int r = region[grid.label(cell)];
        return r >= 0 ? r : -1 - grid.material_class(cell);
    }
    bool tied(std::int64_t cell, std::int64_t other) const {
        const int r = region[grid.label(cell)];
        if (r < 0) return false;
        const auto& labels = scene.soft()->regions[r].tiedLabels;
        return std::binary_search(labels.begin(), labels.end(), grid.label(other)) &&
               !(soft && soft->tie_released(r, cell));
    }

    template <class MaskOf> Fragments fragments(MaskOf maskOf) const {
        const auto& shape = scene.shape();
        const std::int64_t stride[3] = {std::int64_t(shape[1]) * shape[2], std::int64_t(shape[2]), 1};
        constexpr std::uint64_t HIGH[3] = {0xFFFFull << 48, 0x000F000F000F000Full << 12, 0x8888888888888888ull};
        constexpr int DOWN[3] = {48, 12, 3};    // a high face onto the low face of the next cell
        Fragments f;
        f.first.assign(static_cast<std::size_t>(grid.cell_count()), -1);
        for (std::int64_t cell = 0; cell < grid.cell_count(); ++cell) {
            if (!grid.label(cell)) continue;
            for (auto mask = maskOf(cell); mask;) {
                const auto part = grow(mask & (~mask + 1), mask);
                if (f.first[cell] < 0) f.first[cell] = std::int32_t(f.cell.size());
                f.parent.push_back(std::int32_t(f.cell.size()));
                f.cell.push_back(cell);
                f.bits.push_back(part);
                mask &= ~part;
            }
        }
        for (std::int32_t a = 0; a < std::int32_t(f.cell.size()); ++a) {
            const auto cell = f.cell[a];
            const auto ijk = grid.index(cell);
            for (int axis = 0; axis < 3; ++axis) {
                const auto face = (f.bits[a] & HIGH[axis]) >> DOWN[axis];
                if (!face || ijk[axis] + 1 >= shape[axis]) continue;
                const auto other = cell + stride[axis];
                const auto from = f.first[other];
                if (from < 0 || !(group(cell) == group(other) || tied(cell, other) || tied(other, cell))) continue;
                for (auto b = from; b < std::int32_t(f.cell.size()) && f.cell[b] == other; ++b)
                    if (face & f.bits[b]) f.join(a, b);
            }
        }
        return f;
    }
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

    const auto& input = grid->input();
    std::unordered_map<std::int64_t, std::uint64_t> startMasks;
    for (std::size_t i = 0; i < input.startCells.size(); ++i) startMasks[input.startCells[i]] = input.startMasks[i];
    for (auto cell : input.startEmptied) startMasks[cell] = 0;
    const auto startOf = [&](std::int64_t cell) {
        const auto edited = startMasks.find(cell);
        return edited == startMasks.end() ? grid->rest_mask(cell) : edited->second;
    };

    // --- static anatomy: its fragments by connectivity, whatever the engine has or has not noticed about them ---
    const Bonding bonding(*grid, scene, soft);
    const auto flap = [&](std::int64_t cell) {
        const auto body = grid->owner(cell);
        return body && !(rigid && rigid->bodies().count(body));
    };
    Fragments now = bonding.fragments([&](std::int64_t c) { return grid->owner(c) ? 0 : grid->mask(c); });
    Fragments began = bonding.fragments([&](std::int64_t c) { return flap(c) ? 0 : startOf(c); });
    if (attach)
        for (const auto& bond : attach->bonds()) {
            if (bond.body) continue;
            const auto a = now.node(bond.a.cell, bond.a.sub), b = now.node(bond.b.cell, bond.b.sub);
            if (a >= 0 && b >= 0) now.join(a, b);
        }

    // Anchored: reaching the grid's edge (it continues beyond the scan), or holding more than half of what is still
    // there of a time-zero component.
    const auto nodes = static_cast<std::int32_t>(now.cell.size());
    std::vector<std::int32_t> root(nodes), whole(nodes, -1);
    std::vector<std::uint64_t> size(nodes, 0), retained(began.cell.size(), 0);
    std::vector<std::uint8_t> edge(nodes, 0), anchoredAt(nodes, 0), anchoredWhole(began.cell.size(), 0);
    for (std::int32_t i = 0; i < nodes; ++i) {
        root[i] = now.find(i);
        size[root[i]] += count(now.bits[i]);
        const auto first = began.node(now.cell[i], __builtin_ctzll(now.bits[i]));
        if (first >= 0) {
            whole[i] = began.find(first);
            retained[whole[i]] += count(now.bits[i]);
        }
        const auto ijk = grid->index(now.cell[i]);
        for (int a = 0; a < 3; ++a) edge[root[i]] |= ijk[a] == 0 || ijk[a] + 1 == scene.shape()[a];
    }
    for (std::int32_t i = 0; i < nodes; ++i)
        if (edge[root[i]] || (whole[i] >= 0 && 2 * size[root[i]] > retained[whole[i]])) anchoredAt[root[i]] = 1;
    for (std::int32_t i = 0; i < nodes; ++i)
        if (whole[i] >= 0 && anchoredAt[root[i]]) anchoredWhole[whole[i]] = 1;

    // Where a static sample is now: carried by the soft mesh of its region, else where it was.
    const auto position = [&](std::int64_t cell, int sub) {
        const auto rest = grid->sample_centre(cell, sub);
        const int r = bonding.region[grid->label(cell)];
        return r >= 0 && soft ? soft->deformed(r, {rest}).front() : rest;
    };
    std::vector<std::int32_t> order(nodes);    // the nodes, fragment by fragment
    for (std::int32_t i = 0; i < nodes; ++i) order[i] = i;
    std::stable_sort(order.begin(), order.end(), [&](std::int32_t a, std::int32_t b) { return root[a] < root[b]; });
    std::set<std::int32_t> gripped;
    if (grasp)
        for (int slot : {LEFT, RIGHT})
            for (const auto& p : grasp->hand(slot).points) {
                const auto i = now.node(p.cell, p.sub);
                if (i >= 0) gripped.insert(root[i]);
            }
    // Material that was within the skull and now lies wholly beyond it has left, however large: up to 64 of its
    // samples tell (a fragment that only deforms keeps one inside).
    auto carriedOut = [&](std::int32_t begin, std::int32_t end) {
        const auto total = size[root[order[begin]]];
        const std::uint64_t stride = std::max<std::uint64_t>(1, total / 64);
        std::vector<std::pair<std::int64_t, int>> picked;
        std::uint64_t seen = 0;
        for (auto k = begin; k < end; ++k)
            for (auto rest = now.bits[order[k]]; rest; rest &= rest - 1, ++seen)
                if (seen % stride == 0) picked.emplace_back(now.cell[order[k]], __builtin_ctzll(rest));
        for (const auto& [cell, sub] : picked)
            if (rim().side(position(cell, sub)) != Side::Outside) return false;
        for (const auto& [cell, sub] : picked)
            if (rim().side(grid->sample_centre(cell, sub)) != Side::Outside) return true;
        return false;
    };
    for (std::int32_t begin = 0, end = 0; begin < nodes; begin = end) {
        const auto r = root[order[begin]];
        while (end < nodes && root[order[end]] == r) ++end;
        if (anchoredAt[r] && (edge[r] || !carriedOut(begin, end))) continue;   // attached: counted below
        LedgerPiece piece;
        piece.cell = now.cell[order[begin]];
        piece.samples = size[r];
        Place place = Place::InTransit;
        const char* reason = "held";
        const auto part = whole[order[begin]];
        if (gripped.count(r)) piece.state = "held";
        else if (!anchoredAt[r] && !(part >= 0 && anchoredWhole[part])) {
            // No fragment of its time-zero component is the bulk: which of them is the patient cannot be told.
            place = Place::Unresolved;
            reason = "anchorUnknown";
            piece.state = "anchorUnknown";
        } else {
            Sides sides;
            for (auto k = begin; k < end && !sides.settled(); ++k)
                for (auto rest = now.bits[order[k]]; rest && !sides.settled(); rest &= rest - 1)
                    sides.add(rim().side(position(now.cell[order[k]], __builtin_ctzll(rest))));
            const auto where = placed(sides, reason);
            place = where.first;
            piece.state = where.second;
        }
        for (auto k = begin; k < end; ++k) put(place, now.cell[order[k]], now.bits[order[k]], reason);
        out.pieces.push_back(piece);
    }

    // --- every cell: at rest, at the start, and what static anatomy still holds ---
    for (std::int64_t cell = 0; cell < grid->cell_count(); ++cell) {
        const auto label = grid->label(cell);
        if (!label) continue;
        const auto rest = grid->rest_mask(cell), mask = grid->mask(cell);
        const auto start = startOf(cell);
        auto& row = out.labels[label];
        row.rest += count(rest);
        row.start += count(start);
        const auto placedBits = taken.find(cell);
        const auto attached = mask & ~(placedBits == taken.end() ? 0 : placedBits->second);
        row.at[static_cast<int>(Place::Attached)] += count(attached);
        if (wanted.count(cell)) {
            auto& t = out.target[label];
            t.start += count(start);
            t.removed += count(start & ~mask);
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
