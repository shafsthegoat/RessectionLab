#include "attach.hpp"

#include <algorithm>
#include <chrono>
#include <cmath>
#include <limits>
#include <optional>
#include <set>
#include <stdexcept>
#include <tuple>
#include <unordered_map>
#include <unordered_set>

#include "archive.hpp"
#include "contact.hpp"
#include "cutting.hpp"
#include "grasp.hpp"
#include "rigid.hpp"
#include "soft.hpp"
#include "stay.hpp"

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

bool includes_label(const std::vector<std::uint16_t>& labels, std::uint16_t label) {
    return std::binary_search(labels.begin(), labels.end(), label);
}

// Only the vessel side can ask for support. In particular, no chain of
// reciprocal declarations may turn two loose pieces into a foundation.
bool valid_ties(const AttachParameters& p, const Scene& scene) {
    const auto valid = [&](const std::vector<std::uint16_t>& labels, bool vessel) {
        std::uint16_t previous = 0;
        for (auto label : labels) {
            if (label <= previous || p.supportRevision != 6) return false;
            previous = label;
            const auto& table = scene.label_table();
            if (std::none_of(table.begin(), table.end(), [&](const auto& e) {
                return e.label == label && (e.material == "vessel") == vessel;
            })) return false;
        }
        return true;
    };
    return valid(p.vesselLabels, true) && valid(p.tiedLabels, false);
}

}  // namespace

Attach::Attach(World& world) : scene_(world.scene_ptr()), grid_(world.find<MaterialGrid>()) {
    for (const auto& tool : scene_->instruments())
        for (const auto& [key, value] : tool.numbers)
            if ((key == "plateStrengthN" || key == "threadStrengthN") && value > 0.) legacy_ = 3;   // v4 always writes bonds
    // Read once per world, outside the tick (an execution choice, never archived).
    if (const char* paths = std::getenv("RESECTIONLAB_REFERENCE_PATHS")) {
        std::string names = "," + std::string(paths) + ",";
        names.erase(std::remove(names.begin(), names.end(), ' '), names.end());
        sampleFlood_ = names.find(",attach-sample-flood,") != std::string::npos;
        hashWindow_ = names.find(",attach-hash-window,") != std::string::npos;
        repeatFaces_ = names.find(",attach-repeat-faces,") != std::string::npos;
        hashFlood_ = names.find(",attach-hash-flood,") != std::string::npos;
        materializeSupported_ = names.find(",attach-materialize-supported,") != std::string::npos;
        cellIslands_ = names.find(",attach-cell-islands,") != std::string::npos;
    }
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
    if (p.farSamples < 1 || !(p.farMm > 0.) || p.debrisSamples < 0 || !(p.friction >= 0.) || !std::isfinite(p.friction) ||
        (p.supportRevision < 1 || p.supportRevision > 6) || !valid_ties(p, *scene_) || p.separationRevision < 1 || p.separationRevision > 4 ||
        (revision_ < 4 && (p.separationRevision > 1 || p.supportRevision >= 5)))
        throw std::invalid_argument("PHYSICS_ATTACH_INVALID: parameters");
    if (p.separationRevision != params_.separationRevision &&
        (!crumbs_.empty() || !aspirated_.empty() || (grid_ && (grid_->parted_cells() || grid_->beds()))))
        throw std::invalid_argument("PHYSICS_ATTACH_INVALID: separationRevision cannot change while crumbs, parted faces or beds exist");
    if (p.vesselLabels != params_.vesselLabels || p.tiedLabels != params_.tiedLabels ||
        (p.supportRevision >= 5) != (params_.supportRevision >= 5) ||
        (p.supportRevision >= 5 && (p.farSamples != params_.farSamples || p.farMm != params_.farMm))) {
        islandsBuilt_ = false;
        islands_.clear();
        publishedIslands_.clear();
    }
    params_ = p;
}

std::int32_t Attach::group(std::int64_t cell, const MaterialGrid& grid) const {
    const auto label = grid.label(cell);
    if (!label) return std::numeric_limits<std::int32_t>::min();
    if (region_of_label_[label] >= 0) return region_of_label_[label];
    return -1 - grid.material_class(cell);
}

void Anchor::save(Writer& w) const { w.i64(cell); w.u32(sub); w.i64(region); }
void Anchor::load(Reader& r, const Scene& scene) {
    cell = r.i64(); sub = int(r.u32()); region = int(r.i64());
    if (cell < 0 || std::size_t(cell) >= scene.labels().size() || sub < 0 || sub >= GRID_SAMPLES ||
        region < -1 || (region >= 0 && (!scene.soft() || std::size_t(region) >= scene.soft()->regions.size())))
        throw std::invalid_argument("PHYSICS_ARCHIVE_INVALID: anchor");
}
Vec3 Anchor::point(World& w) const {
    const auto rest = w.find<MaterialGrid>()->sample_centre(cell, sub);
    return region < 0 ? rest : w.find<Soft>()->deformed(region, {rest}).front();
}
bool Anchor::retained(World& w) const {
    const auto& grid = *w.find<MaterialGrid>();
    return grid.occupied(cell, sub) && !grid.owner(cell);
}

bool Anchor::on_edge(World& w) const {
    const auto& grid = *w.find<MaterialGrid>();
    int exposed = 0;
    for (int axis = 0; axis < 3; ++axis) {
        for (int sign : {-1, 1}) {
            const auto next = step(sub, axis, sign);
            auto ijk = grid.index(cell);
            ijk[axis] += next.cellOffset;
            if (ijk[axis] >= 0 && ijk[axis] < w.scene().shape()[axis]) {
                const auto other = grid.cell_of(ijk[0], ijk[1], ijk[2]);
                if (!grid.owner(other) && grid.occupied(other, next.sub)) continue;
            }
            ++exposed;
            break;
        }
    }
    return exposed >= 2;
}

// Two midpoint springs in series: equal opposing tension k (distance - slack).
// The midpoint follows the endpoints each step, not a prescribed world position.
void Attach::tension(World& w, Bond& bond) {
    const auto x = bond.a.point(w), y = bond.b.point(w);
    const double len = norm(y - x);
    bond.load = bond.stiffness * std::max(0., len - bond.slack);
    auto* soft = w.find<Soft>();
    for (int i = 0; i < 2; ++i) {
        const auto& end = i ? bond.b : bond.a;
        const auto id = 2LL * bond.id + i;
        if (bond.load <= 0. || bond.load > bond.strength) soft->remove(end.region, id);
        else {
            const auto target = .5 * (x+y) + ((i ? .5 : -.5) * bond.slack / len) * (y-x);
            soft->set_hold(end.region, {id, w.find<MaterialGrid>()->sample_centre(end.cell, end.sub),
                                        target, 2. * bond.stiffness});
        }
    }
}

void Attach::join(World& w, Bond bond, Vec3 pivot) {
    bond.id = nextBond_++;
    if (bond.body) w.find<Rigid>()->add_hinge(bond.id, bond.body, pivot, {0,0,1}, 0, 0., 0.);
    else tension(w, bond);
    bonds_.push_back(bond);
}

void Attach::before_hands(World& w, double) {
    for (auto& b : bonds_)
        if (!b.body && b.a.retained(w) && b.b.retained(w)) tension(w, b);
    if (separates()) report_ = {};
    report_.entering = report_.adopted = report_.shared = 0;
    report_.adoptMs = 0.;
    // What came free since the last tick, and a held piece whose hold has gone, is a body before the tissue is solved: solved
    // as tissue without support it falls through what is under it for a tick.
    if (asks_held(w) && checkedValid_ && (!deferred_.empty() || checked_ != w.find<MaterialGrid>()->revision())) check(w);
}

// The crumb falls straight down from where the tissue carried it to the last open cell above material.
void Attach::crumble(World& world, const std::vector<CellBits>& bits, std::int32_t group) {
    const auto& grid = *world.find<MaterialGrid>();
    Vec3 at;
    std::int64_t samples = 0;
    std::map<std::uint16_t, std::int64_t> labels;
    for (const auto& piece : bits)
        grid.for_each_sample(piece.cell, piece.bits, [&](int, Vec3 centre) {
            at = at + centre;
            ++labels[grid.label(piece.cell)];
            ++samples;
        });
    at = (1. / samples) * at;
    if (const auto* soft = world.find<Soft>(); soft && group >= 0) at = soft->deformed(group, {at}).front();
    const auto cell_at = [&](Vec3 p) -> std::int64_t {
        const auto v = scene_->to_voxel(p);
        const std::int64_t i = std::llround(v.x), j = std::llround(v.y), k = std::llround(v.z);
        const auto& n = scene_->shape();
        return i < 0 || j < 0 || k < 0 || i >= n[0] || j >= n[1] || k >= n[2] ? -1 : grid.cell_of(i, j, k);
    };
    auto cell = cell_at(at);
    if (cell < 0) cell = bits.front().cell;
    cell = lowest(world, cell, at);
    auto& there = crumbs_[cell];
    for (const auto& [label, n] : labels) there[label] += n;
}

// The last open cell from ``cell`` straight down from ``at``. Separation revision 4: a body stops a crumb as well.
std::int64_t Attach::lowest(World& world, std::int64_t cell, Vec3 at) const {
    const auto g = world.gravity();
    if (!any_nonzero(g)) return cell;
    const auto& grid = *world.find<MaterialGrid>();
    const auto* rigid = params_.separationRevision >= 4 ? world.find<Rigid>() : nullptr;
    const auto& sp = scene_->spacing();
    const auto& n = scene_->shape();
    const Vec3 step = (.5 * std::min({sp.x, sp.y, sp.z})) * unit(g);
    for (;;) {
        at = at + step;
        const auto v = scene_->to_voxel(at);
        const std::int64_t i = std::llround(v.x), j = std::llround(v.y), k = std::llround(v.z);
        if (i < 0 || j < 0 || k < 0 || i >= n[0] || j >= n[1] || k >= n[2]) return cell;
        const auto next = grid.cell_of(i, j, k);
        if (next == cell) continue;
        if ((grid.mask(next) && !grid.owner(next)) || (rigid && rigid->piece_at(scene_->to_ras({double(i), double(j), double(k)})))) return cell;
        cell = next;
    }
}

// Separation revision 4: what a crumb lay on may have gone.
void Attach::settle_crumbs(World& world) {
    std::vector<std::pair<std::int64_t, std::int64_t>> falls;
    const auto& grid = *world.find<MaterialGrid>();
    for (const auto& [cell, labels] : crumbs_) {
        const auto c = grid.index(cell);
        const auto to = lowest(world, cell, scene_->to_ras({double(c[0]), double(c[1]), double(c[2])}));
        if (to != cell) falls.push_back({cell, to});
    }
    for (const auto& [from, to] : falls) {
        const auto moved = std::move(crumbs_.at(from));
        crumbs_.erase(from);
        for (const auto& [label, n] : moved) crumbs_[to][label] += n;
    }
}

void Attach::draw_crumbs(World& world, double dt) {
    const auto& grid = *world.find<MaterialGrid>();
    const auto& sp = scene_->spacing();
    const double voxel = std::fabs(sp.x * sp.y * sp.z) / GRID_SAMPLES, half = .5 * std::max({sp.x, sp.y, sp.z});
    for (int slot : {LEFT, RIGHT}) {
        const auto& hand = world.hands().hand[slot];
        const auto& shape = world.tool_shape(slot);
        const auto* mouth = shape.suctionMouth ? &*shape.suctionMouth : shape.flatTube ? &*shape.flatTube : nullptr;
        const auto* entry = scene_->instrument(hand.instrument);
        if (!mouth || !entry || !hand.inserted || crumbs_.empty()) continue;
        bool driven = hand.active;
        for (const auto& o : world.pending().outcomes)
            driven = driven || (o.slot == slot_name(slot) && o.operation == "apply" && o.status != "refused");
        const auto number = [&](const char* key, double fallback) {
            for (const auto& [name, value] : entry->numbers) if (name == key) return value;
            return fallback;
        };
        double aspiration = number("defaultAspiration", 0.);
        for (const auto& [name, value] : hand.parameters) if (name == "aspiration") aspiration = value;
        aspiration = std::clamp(aspiration, 0., 1.);
        if (!driven || !(aspiration > 0.)) continue;
        const auto tube = posed(*mouth, world.tool_pose(slot));
        const Vec3 axis = unit(tube.end - tube.start);
        const double ahead = tube.innerRadius + number("suctionDrawMm", 0.) * aspiration;
        std::int64_t room = std::numeric_limits<std::int64_t>::max();
        if (const double rate = number("aspirationCapacityMm3PerSecond", 0.); rate > 0.) {
            const auto* cutting = world.find<Cutting>();
            room = static_cast<std::int64_t>(rate * aspiration * dt / voxel) - (cutting ? cutting->hand(slot).removedSubSamples : 0);
        }
        // Half a cell on either side: where in its cell a crumb lies is not known.
        const auto v = scene_->to_voxel(tube.end);
        const std::int64_t reach = static_cast<std::int64_t>(std::ceil((ahead + half) / std::min({sp.x, sp.y, sp.z}))) + 1;
        const std::int64_t c[3]{std::llround(v.x), std::llround(v.y), std::llround(v.z)};
        const auto& n = scene_->shape();
        std::vector<std::pair<double, std::int64_t>> near;
        for (auto i = std::max<std::int64_t>(0, c[0] - reach); i <= std::min(n[0] - 1, c[0] + reach); ++i)
            for (auto j = std::max<std::int64_t>(0, c[1] - reach); j <= std::min(n[1] - 1, c[1] + reach); ++j)
                for (auto k = std::max<std::int64_t>(0, c[2] - reach); k <= std::min(n[2] - 1, c[2] + reach); ++k) {
                    const auto cell = grid.cell_of(i, j, k);
                    if (!crumbs_.count(cell)) continue;
                    const Vec3 d = scene_->to_ras({double(i), double(j), double(k)}) - tube.end;
                    const double z = dot(d, axis);
                    if (z >= -half && z <= ahead + half && norm(d - z * axis) <= tube.innerRadius + half) near.push_back({norm(d), cell});
                }
        std::sort(near.begin(), near.end());
        for (const auto& [distance, cell] : near) {
            auto& there = crumbs_.at(cell);
            for (auto it = there.begin(); it != there.end() && room > 0;) {
                const auto taken = std::min(room, it->second);
                aspirated_[it->first] += taken;
                room -= taken;
                it->second -= taken;
                it = it->second ? std::next(it) : there.erase(it);
            }
            if (there.empty()) crumbs_.erase(cell);
        }
    }
}

void Attach::after_families(World& world, double dt) {
    auto* rigid = world.find<Rigid>();
    for (auto it = bonds_.begin(); it != bonds_.end();) {
        auto& b = *it;
        bool intact = b.a.retained(world);
        if (b.body) {
            if (!rigid->bodies().count(b.body) || !rigid->linked(b.body)) { it = bonds_.erase(it); continue; }
            const auto& grid = *world.find<MaterialGrid>();
            intact = intact && grid.owner(b.b.cell) == b.body && grid.occupied(b.b.cell, b.b.sub);
            b.load = norm(rigid->hinge(b.id).forceN);
        } else {
            intact = intact && b.b.retained(world);
            if (intact) b.load = b.stiffness * std::max(0., norm(b.b.point(world)-b.a.point(world))-b.slack);
        }
        if (intact && b.load <= b.strength) { ++it; continue; }
        if (b.body) rigid->remove_hinge(b.id);
        else {
            world.find<Soft>()->remove(b.a.region, 2LL*b.id);
            world.find<Soft>()->remove(b.b.region, 2LL*b.id+1);
        }
        it = bonds_.erase(it);
    }
    separate(world);
    check(world);
    if (!crumbs_.empty()) draw_crumbs(world, dt);
    if (!crumbs_.empty() && params_.separationRevision >= 4) settle_crumbs(world);
}

void Attach::separate(World& world) {
    report_.parted = 0;
    auto* soft = world.find<Soft>();
    auto* grid = world.find<MaterialGrid>();
    const auto* grasp = world.find<Grasp>();
    const auto* contact = world.find<Contact>();
    if (!separates() || !soft || !grid || !grasp || !contact) return;
    for (int region = 0; region < static_cast<int>(soft->region_count()); ++region) {
        std::vector<std::int64_t> clamped, others;
        for (int slot : {LEFT, RIGHT})
            if (const auto& g = grasp->hand(slot); g.kind == "jaw")
                for (const auto& p : g.points) if (p.region == region) clamped.push_back(p.cell);
        if (clamped.empty()) continue;
        std::sort(clamped.begin(), clamped.end());
        clamped.erase(std::unique(clamped.begin(), clamped.end()), clamped.end());
        for (const auto& row : contact->row_sources(region))
            if (row.placedId || grasp->hand(row.slot).kind != "jaw") others.push_back(row.cell);
        report_.parted += static_cast<std::int64_t>(grid->part(soft->part_front(region, *grid, clamped, others)));
    }
}

void Attach::restored(World& world) {
    report_ = AttachReport();
    published_.clear();
    if (const auto* grid = world.find<MaterialGrid>()) {
        checked_ = grid->revision();
        checkedValid_ = true;
    }
    released_.clear();
    if (const auto* soft = world.find<Soft>()) for (int r = 0; r < static_cast<int>(soft->region_count()); ++r) released_.push_back(soft->released_ties(r));
}

std::set<std::pair<std::int64_t, int>> Attach::held_samples(World& world) const {
    // Held samples (any grasp point) keep their component.
    std::set<std::pair<std::int64_t, int>> held;
    for (const auto& b : bonds_) if (!b.body) {
        held.insert({b.a.cell, b.a.sub});
        held.insert({b.b.cell, b.b.sub});
    }
    if (const auto* grasp = world.find<Grasp>())
        for (int slot = LEFT; slot <= RIGHT; ++slot)
            for (const auto& p : grasp->hand(slot).points) held.insert({p.cell, p.sub});
    if (const auto* stay = world.find<Stay>())
        for (const auto& line : stay->lines()) for (const auto& p : line.points) held.insert({p.cell, p.sub});
    return held;
}

void Attach::start_components(const MaterialGrid& grid) const {
    if (startComponentsBuilt_) return;
    // Face-connected cells of one rigid bond group with retained samples in the start's material; one pass over the
    // scene, once per world (a breadth-first flood per component; samples counted from the start masks).
    startComponentsBuilt_ = true;
    const auto& shape = scene_->shape();
    const auto start_mask = [&](std::int64_t c) -> std::uint64_t {
        if (startEmptied_.count(c)) return 0;
        const auto it = startMasks_.find(c);
        return it != startMasks_.end() ? it->second : grid.rest_mask(c);
    };
    const std::int64_t n = static_cast<std::int64_t>(shape[0]) * shape[1] * shape[2];
    std::vector<std::int64_t> queue;
    for (std::int64_t c0 = 0; c0 < n; ++c0) {
        const auto g = group(c0, grid);
        if (g >= 0 || g == std::numeric_limits<std::int32_t>::min() || startComponent_.count(c0) || !start_mask(c0)) continue;
        const auto id = static_cast<std::int32_t>(startComponentSamples_.size());
        std::int64_t samples = 0;
        queue.assign(1, c0);
        startComponent_[c0] = id;
        for (std::size_t i = 0; i < queue.size(); ++i) {
            const auto c = queue[i];
            samples += __builtin_popcountll(start_mask(c));
            const auto ijk = grid.index(c);
            for (int a = 0; a < 3; ++a)
                for (int dir : {-1, 1}) {
                    auto q = ijk;
                    q[static_cast<std::size_t>(a)] += dir;
                    if (q[static_cast<std::size_t>(a)] < 0 || q[static_cast<std::size_t>(a)] >= shape[static_cast<std::size_t>(a)]) continue;
                    const auto o = grid.cell_of(q[0], q[1], q[2]);
                    if (startComponent_.count(o) || group(o, grid) != g || !start_mask(o)) continue;
                    startComponent_[o] = id;
                    queue.push_back(o);
                }
        }
        startComponentSamples_.push_back(samples);
    }
}

std::int64_t Attach::support_limit(const MaterialGrid& grid, std::int64_t cell) const {
    if (params_.supportRevision >= 4 && islands(grid).count(cell)) return params_.farSamples;   // half of a loose chip is no support
    start_components(grid);
    const auto it = startComponent_.find(cell);
    if (it == startComponent_.end()) return params_.farSamples;   // material the start did not have here
    return std::max<std::int64_t>(1, startComponentSamples_[static_cast<std::size_t>(it->second)] / 2);
}

// START ISLANDS (support revision 4). The components of the start's material that nothing holds, by the rules of ``flood``: cells
// joined where samples of both meet across a face. Only a cell that is not full can hold more than one part.
const std::map<std::int64_t, Attach::Island>& Attach::islands(const MaterialGrid& grid) const {
    if (islandsBuilt_) return islands_;
    islandsBuilt_ = true;
    const auto& shape = scene_->shape();
    const std::int64_t n = static_cast<std::int64_t>(shape[0]) * shape[1] * shape[2], next[] = {shape[1] * shape[2], shape[2], 1};
    constexpr auto NONE = std::numeric_limits<std::int32_t>::min();
    constexpr std::uint64_t LOW[] = {0xFFFFull, 0x000F000F000F000Full, 0x1111111111111111ull};
    constexpr int UP[] = {48, 12, 3};
    const auto start_mask = [&](std::int64_t c) -> std::uint64_t {
        // Support 5 excludes an exposure body's bed just as ENTRY does. A loose
        // body acquired during the run still belonged to the material at start.
        if (params_.supportRevision >= 5) {
            const auto owner = grid.owner(c);
            if (owner && owner < LOOSE_BODY) return 0;
        }
        if (startEmptied_.count(c)) return 0;
        const auto it = startMasks_.find(c);
        return it != startMasks_.end() ? it->second : grid.rest_mask(c);
    };
    // Nodes: one per cell, and from n on the further parts of the cells that have more than one.
    std::vector<std::int32_t> groups(static_cast<std::size_t>(n), NONE);
    std::vector<std::int64_t> parent(static_cast<std::size_t>(n)), extra;       // extra: the cell of each further node
    std::unordered_map<std::int64_t, std::vector<std::pair<std::uint64_t, std::int64_t>>> split;
    auto masks = cellIslands_ ? std::vector<std::uint64_t>(static_cast<std::size_t>(n)) :
                                grid.start_masks(params_.supportRevision >= 5);
    const auto grow = [](std::uint64_t r, std::uint64_t m) {
        for (;;) {
            const auto wide = (r | r << 16 | r >> 16 | (r & ~(LOW[1] << 12)) << 4 | (r & ~LOW[1]) >> 4 | (r & ~(LOW[2] << 3)) << 1 |
                               (r & ~LOW[2]) >> 1) & m;
            if (wide == r) return r;
            r = wide;
        }
    };
    for (std::int64_t c = 0; c < n; ++c) {
        if (!cellIslands_ && !masks[c]) continue;
        parent[static_cast<std::size_t>(c)] = c;
        groups[static_cast<std::size_t>(c)] = group(c, grid);
        if (groups[static_cast<std::size_t>(c)] == NONE) continue;
        if (cellIslands_) masks[c] = start_mask(c);
        const auto m = masks[c];
        if (!m || m == GRID_FULL) continue;
        auto rest = m & ~grow(m & -m, m);
        if (!rest) continue;
        auto& parts = split[c];
        parts.push_back({m & ~rest, c});
        while (rest) {
            const auto part = grow(rest & -rest, rest);
            parts.push_back({part, n + static_cast<std::int64_t>(extra.size())});
            extra.push_back(c);
            rest &= ~part;
        }
    }
    for (std::size_t i = 0; i < extra.size(); ++i) parent.push_back(n + static_cast<std::int64_t>(i));
    const auto root = [&](std::int64_t c) {
        while (parent[static_cast<std::size_t>(c)] != c) c = parent[static_cast<std::size_t>(c)] = parent[static_cast<std::size_t>(parent[static_cast<std::size_t>(c)])];
        return c;
    };
    const auto parts_of = [&](std::int64_t c) {
        const auto it = split.find(c);
        return it != split.end() ? it->second : std::vector<std::pair<std::uint64_t, std::int64_t>>{{masks[static_cast<std::size_t>(c)], c}};
    };
    const auto single = [&](std::int64_t c) {
        return (!cellIslands_ && masks[c] == GRID_FULL) || split.empty() || !split.count(c);
    };
    const auto index_of = [&](std::int64_t c) { return std::array<std::int64_t, 3>{c / next[0], c / next[1] % shape[1], c % shape[2]}; };
    for (std::int64_t c = 0; c < n; ++c) {
        if (!masks[static_cast<std::size_t>(c)]) continue;
        const auto ijk = index_of(c);
        for (int a = 0; a < 3; ++a) {
            if (ijk[static_cast<std::size_t>(a)] + 1 >= shape[static_cast<std::size_t>(a)]) continue;
            const auto o = c + next[a];
            if (groups[static_cast<std::size_t>(o)] != groups[static_cast<std::size_t>(c)] || !masks[static_cast<std::size_t>(o)]) continue;
            if (single(c) && single(o)) {
                if ((masks[static_cast<std::size_t>(c)] >> UP[a]) & masks[static_cast<std::size_t>(o)] & LOW[a]) parent[static_cast<std::size_t>(root(o))] = root(c);
            } else for (const auto& [m, x] : parts_of(c)) for (const auto& [k, y] : parts_of(o))
                if ((m >> UP[a]) & k & LOW[a]) parent[static_cast<std::size_t>(root(y))] = root(x);
        }
    }
    struct Sum { std::int64_t samples = 0; Vec3 lo{1e30, 1e30, 1e30}, hi{-1e30, -1e30, -1e30}; bool held = false; };
    std::unordered_map<std::int64_t, Sum> sums;
    const auto* soft = scene_->soft();
    const auto each = [&](auto visit) {
        for (std::int64_t c = 0; c < n; ++c) if (masks[c]) {
            if (!cellIslands_ && single(c)) visit(c, masks[c], root(c));
            else for (const auto& [m, x] : parts_of(c)) visit(c, m, root(x));
        }
    };
    each([&](std::int64_t c, std::uint64_t m, std::int64_t r) {
        auto& s = sums[r];
        // Neither the count nor the bounds can undo support already proven.
        if (!cellIslands_ && (s.held || s.samples > params_.farSamples)) return;
        s.samples += __builtin_popcountll(m);
        const auto ijk = index_of(c);
        const auto p = scene_->to_ras({double(ijk[0]), double(ijk[1]), double(ijk[2])});
        s.lo = {std::min(s.lo.x, p.x), std::min(s.lo.y, p.y), std::min(s.lo.z, p.z)};
        s.hi = {std::max(s.hi.x, p.x), std::max(s.hi.y, p.y), std::max(s.hi.z, p.z)};
        const auto g = groups[static_cast<std::size_t>(c)];
        const auto* tied = soft && g >= 0 ? &soft->regions[static_cast<std::size_t>(g)].tiedLabels : nullptr;
        for (int a = 0; a < 3 && !s.held; ++a) for (int dir : {-1, 1}) {
            auto q = ijk;
            q[static_cast<std::size_t>(a)] += dir;
            if (q[static_cast<std::size_t>(a)] < 0 || q[static_cast<std::size_t>(a)] >= shape[static_cast<std::size_t>(a)]) { s.held = true; break; }
            const auto o = c + dir * next[a];
            if (!tied || tied->empty() || !std::binary_search(tied->begin(), tied->end(), grid.label(o))) continue;
            const auto k = masks[static_cast<std::size_t>(o)];
            if (dir > 0 ? (m >> UP[a]) & k & LOW[a] : (k >> UP[a]) & m & LOW[a]) s.held = true;
        }
    });
    const auto supported = [&](const Sum& s) {
        return s.held || s.samples > params_.farSamples || norm(s.hi - s.lo) > params_.farMm;
    };
    // Look up the root of the specific part across the face, after all bed
    // components have been classified. A neighbouring loose part does not count.
    if (!params_.vesselLabels.empty()) each([&](std::int64_t c, std::uint64_t m, std::int64_t r) {
        if (!includes_label(params_.vesselLabels, grid.label(c)) || supported(sums.at(r))) return;
        const auto ijk = index_of(c);
        for (int a = 0; a < 3; ++a) for (int dir : {-1, 1}) {
            if (ijk[a] + dir < 0 || ijk[a] + dir >= shape[a]) continue;
            const auto o = c + dir * next[a];
            if (!masks[o] || !includes_label(params_.tiedLabels, grid.label(o))) continue;
            for (const auto& [k, y] : parts_of(o)) {
                if (!(dir > 0 ? (m >> UP[a]) & k & LOW[a] : (k >> UP[a]) & m & LOW[a])) continue;
                if (supported(sums.at(root(y)))) {
                    sums.at(r).held = true;
                    return;
                }
            }
        }
    });
    std::unordered_map<std::int64_t, std::uint32_t> ids;
    each([&](std::int64_t c, std::uint64_t m, std::int64_t r) {
        const auto& s = sums.at(r);
        if (supported(s)) return;
        const auto id = ids.try_emplace(r, static_cast<std::uint32_t>(ids.size() + 1)).first->second;
        auto& there = islands_[c];
        if (!there.id) there.id = id;                            // a cell of two islands goes with the first
        there.bits |= m;
    });
    return islands_;
}

Attach::Component Attach::flood(World& world, const MaterialGrid& grid, std::int64_t cell0, int sub0,
                                const std::unordered_set<std::int64_t>* local, bool atStart,
                                const std::set<std::pair<std::int64_t, int>>& held,
                                std::unordered_map<std::int64_t, std::uint64_t>& seen,
                                const std::unordered_map<std::int64_t, std::uint64_t>* supported) const {
    const auto& shape = scene_->shape();
    const bool restrict = local != nullptr;
    const auto* softFamily = world.find<Soft>();
    const auto static_mask = [&](std::int64_t cell) -> std::uint64_t {
        if (grid.owner(cell)) return 0;
        if (!atStart) return grid.mask(cell);
        if (startEmptied_.count(cell)) return 0;
        const auto it = startMasks_.find(cell);
        return it != startMasks_.end() ? it->second : grid.rest_mask(cell);
    };
    const auto neighbour = [&](std::int64_t cell, int axis, int dir) -> std::int64_t {
        auto ijk = grid.index(cell);
        ijk[static_cast<std::size_t>(axis)] += dir;
        if (ijk[static_cast<std::size_t>(axis)] < 0 || ijk[static_cast<std::size_t>(axis)] >= shape[static_cast<std::size_t>(axis)]) return -1;
        return grid.cell_of(ijk[0], ijk[1], ijk[2]);
    };
    Component C;
    C.group = group(cell0, grid);
    // SUPPORT REVISION 4: what an earlier flood of this check found supported supports whatever hangs on it, and one tie is enough.
    const auto reached = [&](std::int64_t cell, int sub) {
        const auto it = supported->find(cell);
        return it != supported->end() && ((it->second >> sub) & 1u);
    };
    // SUPPORT REVISION 2 for a rigid (bone) group: no distance rule; the sample limit is half the start component's.
    // A vessel cannot support itself merely by retaining half its original
    // volume after the bed goes. Keep its boundary and far-field support.
    const bool vessel = !params_.vesselLabels.empty() && C.group < 0 &&
                        grid.material_classes().at(grid.material_class(cell0)) == "vessel";
    const bool connectivity = params_.supportRevision >= 2 && C.group < 0 && !vessel;
    const std::int64_t farLimit = connectivity ? support_limit(grid, cell0) : params_.farSamples;
    const auto* softIn = scene_->soft();
    const SoftRegionInput* region = C.group >= 0 && softIn ? &softIn->regions[static_cast<std::size_t>(C.group)] : nullptr;
    const Vec3 origin = scene_->to_ras(Vec3{double(grid.index(cell0)[0]), double(grid.index(cell0)[1]), double(grid.index(cell0)[2])});
    // Both flood implementations call this only across an intact face with a
    // retained sample on each side. A failed bed flood exhausts that component,
    // so a second contact need not walk it again. Bed labels cannot be vessels.
    std::unordered_map<std::int64_t, std::uint64_t> looseBed;
    const auto held_bed = [&](std::int64_t here, std::int64_t other, int sub) {
        if (!vessel || restrict || !includes_label(params_.vesselLabels, grid.label(here)) ||
            !includes_label(params_.tiedLabels, grid.label(other))) return false;
        if (supported && reached(other, sub)) return true;
        if ((looseBed[other] >> sub) & 1u) return false;
        const auto bed = flood(world, grid, other, sub, nullptr, atStart, held, looseBed, supported);
        return bed.far || bed.tied;
    };
    if (!restrict && !hashFlood_) {
        // S9: the same flood (the same stack, the same pushes in the same order, the same early stop) with each cell's
        // lookups (static mask, bond group, held samples, seen bits, face neighbours) made once per cell instead of
        // once per sample and face. The global floods of a dura edit beside a hold visited 137,000 samples in 240 ms.
        struct Info {
            std::int64_t cell = -1;
            std::uint64_t mask = 0, held = 0, bits = 0, support = 0;
            Links parted{};
            std::uint64_t* seen = nullptr;
            std::int8_t same = -1;            // bond group equals C.group: -1 unknown
            Info* nb[6] = {};
            bool nbKnown[6] = {};
        };
        std::unordered_map<std::int64_t, std::uint64_t> heldMask;
        for (const auto& [c, s] : held) heldMask[c] |= std::uint64_t(1) << s;
        std::unordered_map<std::int64_t, Info> infos;
        const auto info = [&](std::int64_t cell) -> Info& {
            auto [it, added] = infos.try_emplace(cell);
            if (added) {
                auto& I = it->second;
                I.cell = cell;
                I.mask = static_mask(cell);
                // Neither the grid nor support from completed floods changes
                // during this walk. The per-sample stack order still matters.
                if (!repeatFaces_) {
                    if (!atStart && grid.parted_cells()) I.parted = grid.severed(cell);
                    if (supported) {
                        const auto entry = supported->find(cell);
                        if (entry != supported->end()) I.support = entry->second;
                    }
                }
                const auto h = heldMask.find(cell);
                if (h != heldMask.end()) I.held = h->second;
            }
            return it->second;
        };
        const auto seen_of = [&](Info& I) -> std::uint64_t& {
            if (!I.seen) I.seen = &seen[I.cell];
            return *I.seen;
        };
        std::vector<std::pair<Info*, int>> todo;
        {
            auto& I0 = info(cell0);
            seen_of(I0) |= std::uint64_t(1) << sub0;
            todo.push_back({&I0, sub0});
        }
        while (!todo.empty()) {
            const auto [I, sub] = todo.back();
            todo.pop_back();
            if (!I->bits) {
                const auto ijk = grid.index(I->cell);
                if (!connectivity && norm(scene_->to_ras(Vec3{double(ijk[0]), double(ijk[1]), double(ijk[2])}) - origin) > params_.farMm) C.far = true;
                for (int a = 0; a < 3; ++a)
                    if (ijk[static_cast<std::size_t>(a)] == 0 || ijk[static_cast<std::size_t>(a)] == shape[static_cast<std::size_t>(a)] - 1) C.far = true;
            }
            I->bits |= std::uint64_t(1) << sub;
            ++C.samples;
            if (C.samples > farLimit || (supported && (repeatFaces_ ? reached(I->cell, sub) : (I->support >> sub) & 1u)))
                C.far = true;
            if (C.far || (supported && C.tied)) break;
            if ((I->held >> sub) & 1u) C.holds = true;
            for (int axis = 0; axis < 3; ++axis)
                for (int dir : {-1, 1}) {
                    const auto s = step(sub, axis, dir);
                    Info* O = I;
                    if (s.cellOffset) {
                        const int f = 2 * axis + (s.cellOffset > 0);
                        if (!I->nbKnown[f]) {
                            I->nbKnown[f] = true;
                            const auto other = neighbour(I->cell, axis, s.cellOffset);
                            I->nb[f] = other < 0 ? nullptr : &info(other);
                        }
                        O = I->nb[f];
                        if (!O) continue;
                        const auto* low = dir > 0 ? I : O;
                        if (!atStart && ((repeatFaces_ ? grid.severed(low->cell) : low->parted)[axis] >> (dir > 0 ? sub : s.sub) & 1u)) continue;
                        if (!((O->mask >> s.sub) & 1u)) continue;
                        if (O->same < 0) O->same = group(O->cell, grid) == C.group ? 1 : 0;
                        if (!O->same) {
                            if (!C.tied && held_bed(I->cell, O->cell, s.sub)) C.tied = true;
                            if (region && std::binary_search(region->tiedLabels.begin(), region->tiedLabels.end(), grid.label(O->cell)) &&
                                !(softFamily && !(atStart && supported) && softFamily->tie_released(C.group, I->cell)))
                                C.tied = true;
                            continue;
                        }
                    } else if (!((I->mask >> s.sub) & 1u) ||
                               (!atStart && (repeatFaces_ ? grid.severed(I->cell) : I->parted)[axis] >> (dir > 0 ? sub : s.sub) & 1u)) continue;
                    auto& seenBits = seen_of(*O);
                    if ((seenBits >> s.sub) & 1u) continue;
                    seenBits |= std::uint64_t(1) << s.sub;
                    todo.push_back({O, s.sub});
                }
        }
        // Start-state callers only inspect support. Current-state callers
        // read the cells only when the component is unsupported.
        if (!materializeSupported_ && (atStart || C.far || C.tied)) return C;
        for (const auto& [cell, I] : infos)
            if (I.bits) C.bits.emplace(cell, I.bits);
        return C;
    }
    std::vector<std::pair<std::int64_t, int>> stack{{cell0, sub0}};
    seen[cell0] |= std::uint64_t(1) << sub0;
    std::unordered_map<std::int64_t, std::int32_t> groupOf;
    const auto same = [&](std::int64_t cell) {
        auto it = groupOf.find(cell);
        if (it == groupOf.end()) it = groupOf.emplace(cell, group(cell, grid)).first;
        return it->second == C.group;
    };
    while (!stack.empty()) {
        const auto [cell, sub] = stack.back();
        stack.pop_back();
        auto& mine = C.bits[cell];
        if (!mine && !restrict) {
            const auto ijk = grid.index(cell);
            if (!connectivity && norm(scene_->to_ras(Vec3{double(ijk[0]), double(ijk[1]), double(ijk[2])}) - origin) > params_.farMm) C.far = true;
            // Material on the scene's boundary continues beyond it.
            for (int a = 0; a < 3; ++a)
                if (ijk[static_cast<std::size_t>(a)] == 0 || ijk[static_cast<std::size_t>(a)] == shape[static_cast<std::size_t>(a)] - 1) C.far = true;
        }
        mine |= std::uint64_t(1) << sub;
        ++C.samples;
        if (!restrict && (C.samples > farLimit || (supported && reached(cell, sub)))) C.far = true;
        if (C.far || (supported && C.tied)) break;
        if (held.count({cell, sub})) C.holds = true;
        for (int axis = 0; axis < 3; ++axis)
            for (int dir : {-1, 1}) {
                const auto s = step(sub, axis, dir);
                const std::int64_t other = s.cellOffset ? neighbour(cell, axis, s.cellOffset) : cell;
                if (other < 0) continue;
                if (other != cell) {
                    if ((restrict && !local->count(other)) || (!atStart && grid.severed(dir > 0 ? cell : other, dir > 0 ? sub : s.sub, axis))) continue;
                    const auto mask = static_mask(other);
                    if (!((mask >> s.sub) & 1u)) continue;
                    if (!same(other)) {
                        if (!C.tied && held_bed(cell, other, s.sub)) C.tied = true;
                        // A face against a tied label's retained static cell attaches a layer.
                        if (region && std::binary_search(region->tiedLabels.begin(), region->tiedLabels.end(), grid.label(other)) &&
                            !(softFamily && !(atStart && supported) && softFamily->tie_released(C.group, cell)))
                            C.tied = true;
                        continue;
                    }
                } else if (!((static_mask(cell) >> s.sub) & 1u) || (!atStart && grid.severed(cell, dir > 0 ? sub : s.sub, axis))) continue;
                auto& seenBits = seen[other];
                if ((seenBits >> s.sub) & 1u) continue;
                seenBits |= std::uint64_t(1) << s.sub;
                stack.push_back({other, s.sub});
            }
    }
    return C;
}

void Attach::make_body(World& world, MaterialGrid& grid, Detachment& d, const std::vector<std::int64_t>& cells,
                       const std::optional<Vec3>& displacement, Quat orientation, Vec3 spin) {
    auto* rigid = world.find<Rigid>();
    std::map<std::uint16_t, double> densities;
    Vec3 first{};
    double total = 0.;
    for (auto c : cells) {
        densities[grid.label(c)] = density_of_label_[grid.label(c)];
        const double m = density_of_label_[grid.label(c)];
        grid.for_each_sample(c, grid.mask(c), [&](int, Vec3 centre) {
            first = first + m * centre;
            total += m;
        });
    }
    const Vec3 centroid = (1. / total) * first;
    std::optional<Vec3> position;
    if (displacement) position = centroid + *displacement;
    while (rigid->bodies().count(nextId_) || nextId_ >= TOOL_OBSTACLE) nextId_ = nextId_ >= TOOL_OBSTACLE ? 1u << 20 : nextId_ + 1;
    d.body = nextId_++;
    // Rigid's mass integrates the voxel parts; the centre of mass equals the density-weighted sample centroid.
    rigid->make_body_from_cells(d.body, cells, densities, position, d.velocity, 0., params_.friction, orientation, spin);
    d.cells = static_cast<std::int64_t>(cells.size());
    d.massKg = rigid->body(d.body).mass;
    ledger_.push_back(d);
}

void Attach::soft_motion(World& world, const MaterialGrid& grid, const std::vector<std::int64_t>& cells,
                         std::int32_t group_, std::optional<Vec3>& displacement, Vec3& velocity, Quat* orientation, Vec3* spin,
                         const std::vector<Vec3>& gripped) const {
    const auto* soft = world.find<Soft>();
    if (group_ < 0 || !soft) return;
    // The density-weighted centroid of the cells (as make_body computes it) at its deformed position.
    Vec3 first{};
    double total = 0.;
    for (auto c : cells) {
        const double m = density_of_label_[grid.label(c)];
        grid.for_each_sample(c, grid.mask(c), [&](int, Vec3 centre) {
            first = first + m * centre;
            total += m;
        });
    }
    const Vec3 centroid = (1. / total) * first;
    displacement = soft->displacement_at(group_, {centroid})[0];
    velocity = soft->velocity_at(group_, {centroid})[0];
    if (!orientation) return;
    // The rotation nearest the deformed piece's: of the best affine fit over its samples. Directions a flat piece does not
    // fill take the unit map.
    std::vector<Vec3> rest;
    for (auto c : cells)
        grid.for_each_sample(c, grid.mask(c), [&](int, Vec3 centre) { rest.push_back(centre); });
    auto moved = soft->deformed(group_, rest);
    Vec3 from, to;
    const auto mean = [&] {
        from = to = {};
        for (std::size_t i = 0; i < rest.size(); ++i) from = from + rest[i], to = to + moved[i];
        from = (1. / rest.size()) * from;
        to = (1. / rest.size()) * to;
    };
    mean();
    hex8::M3 cross{}, own{};
    for (std::size_t i = 0; i < rest.size(); ++i) {
        const Vec3 a = moved[i] - to, b = rest[i] - from;
        const double x[] = {a.x, a.y, a.z}, X[] = {b.x, b.y, b.z};
        for (int r = 0; r < 3; ++r) for (int c = 0; c < 3; ++c) cross[3*r+c] += x[r]*X[c], own[3*r+c] += X[r]*X[c];
    }
    const double small = 1e-3 * (own[0] + own[4] + own[8]) + 1e-12;
    for (int i = 0; i < 3; ++i) cross[4*i] += small, own[4*i] += small;
    const auto R = hex8::polar(hex8::mul3(cross, hex8::inverse3(own)));
    // From the largest of the four components, so that a turn of any angle is found.
    const double a = R[0], b = R[4], c = R[8], squares[] = {a-b-c, b-a-c, c-a-b, a+b+c};
    const auto k = std::max_element(squares, squares + 4) - squares;
    const double s = std::sqrt(std::max(0., 1. + squares[k]));
    const double x = R[7]-R[5], y = R[2]-R[6], z = R[3]-R[1], xy = R[1]+R[3], yz = R[5]+R[7], zx = R[2]+R[6];
    const Quat four[] = {{s*s, xy, zx, x}, {xy, s*s, yz, y}, {zx, yz, s*s, z}, {x, y, z, s*s}};
    *orientation = unit(four[k]);
    if (!gripped.empty()) {
        rest = gripped;
        moved = soft->deformed(group_, rest);
        mean();
    }
    displacement = to + rotate(*orientation, centroid - from) - centroid;
    // The samples' mean velocity and the spin with their angular momentum about the mean.
    const auto v = soft->velocity_at(group_, rest);
    velocity = {};
    for (const auto& u : v) velocity = velocity + (1. / v.size()) * u;
    Vec3 turning;
    hex8::M3 spread{};
    for (std::size_t i = 0; i < rest.size(); ++i) {
        const Vec3 r = moved[i] - to;
        turning = turning + resectionlab::physics::cross(r, v[i]);
        const double q[] = {r.x, r.y, r.z};
        for (int m = 0; m < 3; ++m) for (int n = 0; n < 3; ++n) spread[3*m+n] += (m == n ? dot(r, r) : 0.) - q[m]*q[n];
    }
    const double floor = 1e-3 * (spread[0] + spread[4] + spread[8]) + 1e-12;
    for (int m = 0; m < 3; ++m) spread[4*m] += floor;
    const auto I = hex8::inverse3(spread);
    *spin = {I[0]*turning.x + I[1]*turning.y + I[2]*turning.z, I[3]*turning.x + I[4]*turning.y + I[5]*turning.z,
             I[6]*turning.x + I[7]*turning.y + I[8]*turning.z};
}

bool Attach::adopt(World& world, std::int32_t group_, const std::map<std::int64_t, std::uint64_t>& bits, bool& mobile) {
    auto* grid = world.find<MaterialGrid>();
    auto* rigid = world.find<Rigid>();
    if (!grid || !rigid || bits.empty()) return false;
    const double start = now_ms();
    ++report_.entering;
    const auto done = [&](bool made) {
        report_.adoptMs += now_ms() - start;
        return made;
    };
    auto* soft = world.find<Soft>();
    const bool resolved = soft && soft->free_soft() && group_ >= 0;
    // Whole cells only: a component sharing a cell with other retained material stays (nothing is cleared on entry).
    std::vector<std::int64_t> cells;
    for (const auto& [cell, b] : bits) {
        if (!grid->valid(cell) || grid->owner(cell) || group(cell, *grid) != group_ || (grid->mask(cell) & b) != b)
            return done(false);
        if (!resolved && (grid->mask(cell) & ~b)) {
            ++report_.shared;
            return done(false);
        }
        cells.push_back(cell);
    }
    // The detachment law's own flood decides: far field, a tied layer or a grasp keeps it.
    std::unordered_map<std::int64_t, std::uint64_t> seen;
    const auto& [cell0, mask0] = *bits.begin();
    const auto C = flood(world, *grid, cell0, __builtin_ctzll(mask0), nullptr, false, held_samples(world), seen);
    if (C.far || C.tied) return done(false);
    if (resolved && C.bits == bits && soft->resolves(group_, C.samples)) {
        mobile = true;
        return done(false);
    }
    for (const auto& [cell,b] : bits) if (grid->mask(cell) & ~b) {
        ++report_.shared;
        return done(false);
    }
    if (C.holds || C.bits != bits) return done(false);   // held, or not the whole bond component: it stays
    {
        // Supported in the start's material: an edit freed it, and the check at the end of this tick takes it by the
        // edit rules (debris, shared cells). ENTRY takes only what the start already left free.
        std::unordered_map<std::int64_t, std::uint64_t> seenStart;
        const auto before = flood(world, *grid, cell0, __builtin_ctzll(mask0), nullptr, true, held_samples(world), seenStart);
        if (before.far || before.tied) return done(false);
    }
    for (auto c : cells)
        if (!(density_of_label_[grid->label(c)] > 0.)) return done(false);
    // Our own claims separate nothing else: a check that was current stays current.
    const bool current = checkedValid_ && checked_ == grid->revision();
    Detachment d;
    d.tick = world.clock().ticks;
    d.group = group_;
    d.soft = group_ >= 0;
    d.samples = C.samples;
    d.entered = true;
    std::optional<Vec3> displacement;
    soft_motion(world, *grid, cells, group_, displacement, d.velocity);
    make_body(world, *grid, d, cells, displacement);
    if (current) checked_ = grid->revision();
    ++report_.adopted;
    return done(true);
}

bool Attach::asks_held(World& world) const {
    const auto* grasp = world.find<Grasp>();
    return separates() || (grasp && grasp->grip_revision() >= 2);
}

void Attach::check(World& world) {
    const double start = now_ms();
    // Two passes over the whole start, 50 ms each and more, that hold for good: in the first tick, before a hand has done anything,
    // not in the tick that first cuts something loose.
    if (params_.supportRevision >= 4) if (const auto* grid = world.find<MaterialGrid>()) {
        islands(*grid);
        start_components(*grid);
    }
    if (!separates()) {
        const auto entry = std::make_tuple(report_.entering, report_.adopted, report_.shared, report_.adoptMs);
        report_ = AttachReport();
        std::tie(report_.entering, report_.adopted, report_.shared, report_.adoptMs) = entry;
    }
    // One piece freed can free the next: jaws that went with it hold no other, a cell it took whole leaves a rest, tissue that
    // was tied to it has lost its tie.
    for (int i = 0; sweep(world) && repeats() && i < 16; ++i) {}
    report_.ms += now_ms() - start;
}

bool Attach::sweep(World& world) {
    auto* grid = world.find<MaterialGrid>();
    if (!grid) return false;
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
    // SUPPORT REVISION 4: a layer that has lost its tie to what was edited, or by a load, may have nothing else (HUNG).
    std::set<std::int64_t> hung;
    const auto* layers = scene_->soft();
    const bool ties = params_.supportRevision >= 4 && layers;
    if (params_.supportRevision >= 4) {
        // An island of the start that an edit touches.
        const auto& loose = islands(*grid);
        if (!loose.empty()) for (auto cell : changed) {
            const auto c = grid->index(cell);
            for (int f = -1; f < 6; ++f) {
                auto n = c;
                if (f >= 0) n[static_cast<std::size_t>(f / 2)] += f % 2 ? 1 : -1;
                const auto other = f < 0 ? cell : grid->cell_of(n[0], n[1], n[2]);
                if ((f < 0 || (n[static_cast<std::size_t>(f / 2)] >= 0 && n[static_cast<std::size_t>(f / 2)] < shape[static_cast<std::size_t>(f / 2)])) &&
                    loose.count(other)) hung.insert(other);
            }
        }
    }
    if (ties) {
        const auto* tissue = world.find<Soft>();
        const auto tied = [&](std::int64_t cell, int r) {
            const auto& labels = layers->regions[static_cast<std::size_t>(r)].tiedLabels;
            return std::binary_search(labels.begin(), labels.end(), grid->label(cell));
        };
        for (auto cell : changed) {
            const auto c = grid->index(cell);
            std::array<std::int64_t, 7> near{cell, -1, -1, -1, -1, -1, -1};
            for (int f = 0; f < 6; ++f) {
                auto n = c;
                n[static_cast<std::size_t>(f / 2)] += f % 2 ? 1 : -1;
                if (n[static_cast<std::size_t>(f / 2)] >= 0 && n[static_cast<std::size_t>(f / 2)] < shape[static_cast<std::size_t>(f / 2)])
                    near[static_cast<std::size_t>(f) + 1] = grid->cell_of(n[0], n[1], n[2]);
            }
            for (int r = 0; r < static_cast<int>(layers->regions.size()); ++r) {
                if (layers->regions[static_cast<std::size_t>(r)].tiedLabels.empty() ||
                    std::none_of(near.begin(), near.end(), [&](auto n) { return n >= 0 && tied(n, r); })) continue;
                for (auto n : near) if (n >= 0 && region_of_label_[grid->label(n)] == r) hung.insert(n);
            }
        }
        released_.resize(layers->regions.size());
        for (std::size_t r = 0; tissue && r < released_.size(); ++r) {
            const auto& now = tissue->released_ties(static_cast<int>(r));
            if (now.size() == released_[r].size()) continue;
            for (auto cell : now) if (!released_[r].count(cell)) hung.insert(cell);
            released_[r] = now;
        }
    }
    const auto waiting = std::exchange(deferred_, {});
    const bool asks = asks_held(world);
    if (!asks) changed.insert(changed.end(), waiting.begin(), waiting.end());
    report_.held = report_.preexisting = 0;
    std::sort(changed.begin(), changed.end());
    changed.erase(std::unique(changed.begin(), changed.end()), changed.end());
    checked_ = grid->revision();
    checkedValid_ = true;
    if (changed.empty() && hung.empty() && (!asks || waiting.empty())) return false;

    const auto neighbour = [&](std::int64_t cell, int axis, int dir) -> std::int64_t {
        auto ijk = grid->index(cell);
        ijk[static_cast<std::size_t>(axis)] += dir;
        if (ijk[static_cast<std::size_t>(axis)] < 0 || ijk[static_cast<std::size_t>(axis)] >= shape[static_cast<std::size_t>(axis)]) return -1;
        return grid->cell_of(ijk[0], ijk[1], ijk[2]);
    };
    const auto static_mask = [&](std::int64_t cell) -> std::uint64_t { return grid->owner(cell) ? 0 : grid->mask(cell); };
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
    // A bed edit can take the last contact without splitting the vessel.
    // Claims and clears by a remote detachment touch every bed cell, so the
    // next sweep of this same check also visits vessels over the released end.
    if (!params_.vesselLabels.empty()) for (auto cell : seedCells)
        if (includes_label(params_.vesselLabels, grid->label(cell))) hung.insert(cell);
    // The local box is the union of the two-cell halos, not the entire
    // bounding box. The sample flood needs a set. The word flood already
    // has one dense slot per cell so it can mark that union in place.
    const auto eachLocal = [&](auto visit) {
        for (auto cell : changed) {
            if (!grid->valid(cell)) continue;
            const auto c = grid->index(cell);
            for (auto i = std::max<std::int64_t>(0, c[0]-2); i <= c[0]+2 && i < shape[0]; ++i)
                for (auto j = std::max<std::int64_t>(0, c[1]-2); j <= c[1]+2 && j < shape[1]; ++j)
                    for (auto k = std::max<std::int64_t>(0, c[2]-2); k <= c[2]+2 && k < shape[2]; ++k)
                        visit(i, j, k);
        }
    };
    std::unordered_set<std::int64_t> local;
    if (sampleFlood_ || hashWindow_)
        eachLocal([&](auto i, auto j, auto k) { local.insert(grid->cell_of(i, j, k)); });
    const auto held = held_samples(world);

    // --- local components of the seeds ---
    std::unordered_map<std::int64_t, std::uint64_t> seenLocal;
    std::vector<std::pair<std::int64_t, int>> starts;   // one seed per local component holding seeds, in seed order
    if (!sampleFlood_) {
        // S5: the same components by a word-level flood over a dense window of the local cells (whole sub-sample
        // masks per cell: within a cell by shifts, across a face by its layer), instead of one hash lookup per sample
        // and face. Only the set of samples each local component reaches is used here, so the result is the same.
        std::int64_t lo[3] = {shape[0], shape[1], shape[2]}, hi[3] = {-1, -1, -1};
        const auto include = [&](std::int64_t cell, int radius) {
            const auto c = grid->index(cell);
            for (int a = 0; a < 3; ++a) {
                lo[a] = std::min(lo[a], std::max<std::int64_t>(0, c[a] - radius));
                hi[a] = std::max(hi[a], std::min(shape[a] - 1, c[a] + radius));
            }
        };
        if (hashWindow_) {
            for (auto cell : local) include(cell, 0);
        } else {
            for (auto cell : changed) if (grid->valid(cell)) include(cell, 2);
        }
        const std::int64_t W[3] = {hi[0] - lo[0] + 1, hi[1] - lo[1] + 1, hi[2] - lo[2] + 1};
        const auto n = hi[0] < lo[0] ? 0 : static_cast<std::size_t>(W[0] * W[1] * W[2]);
        std::vector<std::uint64_t> masks(n, 0), seen(n, 0);
        std::vector<std::int32_t> groups(n, std::numeric_limits<std::int32_t>::min());
        const auto index = [&](std::int64_t i, std::int64_t j, std::int64_t k) {
            return static_cast<std::size_t>(((i - lo[0]) * W[1] + (j - lo[1])) * W[2] + (k - lo[2]));
        };
        const auto fill = [&](std::int64_t cell, std::size_t at) {
            masks[at] = static_mask(cell);
            if (masks[at]) groups[at] = group(cell, *grid);
        };
        if (hashWindow_) {
            for (auto cell : local) {
                const auto c = grid->index(cell);
                fill(cell, index(c[0], c[1], c[2]));
            }
        } else {
            eachLocal([&](auto i, auto j, auto k) {
                const auto at = index(i, j, k);
                if (seen[at]) return;
                seen[at] = 1;
                fill(grid->cell_of(i, j, k), at);
            });
            std::fill(seen.begin(), seen.end(), 0);
        }
        constexpr std::uint64_t X0 = 0xFFFFull, X3 = X0 << 48, Y0 = 0x000F000F000F000Full, Y3 = Y0 << 12,
                                Z0 = 0x1111111111111111ull, Z3 = Z0 << 3;
        const auto grow = [&](std::uint64_t r, std::uint64_t m, std::int64_t cell) {
            const auto cut = grid->cut(cell);
            if (cut[0] | cut[1] | cut[2]) for (;;) {
                const auto up = [&](int a, int stride) { return (r & ~OUTER_LINKS[a] & ~cut[a]) << stride; };
                const auto down = [&](int a, int stride) { return (r >> stride) & ~OUTER_LINKS[a] & ~cut[a]; };
                const std::uint64_t next = (r | up(0, 16) | down(0, 16) | up(1, 4) | down(1, 4) | up(2, 1) | down(2, 1)) & m;
                if (next == r) return r;
                r = next;
            }
            if (!hashWindow_ && m == GRID_FULL) return m;
            for (;;) {
                const std::uint64_t next = (r | r << 16 | r >> 16 | (r & ~Y3) << 4 | (r & ~Y0) >> 4 | (r & ~Z3) << 1 |
                                            (r & ~Z0) >> 1) & m;
                if (next == r) return r;
                r = next;
            }
        };
        std::vector<std::array<std::int64_t, 3>> queue;
        for (auto cell : seedCells) {
            const auto mask = static_mask(cell);
            if (!mask || group(cell, *grid) == std::numeric_limits<std::int32_t>::min()) continue;
            const auto c0 = grid->index(cell);
            const auto at0 = index(c0[0], c0[1], c0[2]);
            if (!hashWindow_ && seen[at0] == mask) {
                report_.seeds += __builtin_popcountll(mask);
                continue;
            }
            for (int sub = 0; sub < GRID_SAMPLES; ++sub) {
                if (!((mask >> sub) & 1u)) continue;
                ++report_.seeds;
                if ((seen[at0] >> sub) & 1u) continue;
                const auto g0 = groups[at0];
                seen[at0] |= grow(std::uint64_t(1) << sub, masks[at0], cell);
                queue.assign(1, c0);
                while (!queue.empty()) {
                    const auto c = queue.back();
                    queue.pop_back();
                    const auto r = seen[index(c[0], c[1], c[2])];
                    const std::uint64_t out[6] = {(r & X3) >> 48, (r & X0) << 48, (r & Y3) >> 12, (r & Y0) << 12,
                                                  (r & Z3) >> 3, (r & Z0) << 3};
                    for (int f = 0; f < 6; ++f) {
                        auto d = c;
                        d[static_cast<std::size_t>(f / 2)] += f % 2 ? -1 : 1;
                        if (d[0] < lo[0] || d[0] > hi[0] || d[1] < lo[1] || d[1] > hi[1] || d[2] < lo[2] || d[2] > hi[2]) continue;
                        const auto at = index(d[0], d[1], d[2]);
                        if (groups[at] != g0) continue;   // outside the local cells, empty, or another bond group
                        auto through = out[f];   // as the samples entered
                        if (grid->parted_cells()) {
                            const auto& low = f % 2 ? d : c;
                            const auto cut = grid->severed(grid->cell_of(low[0], low[1], low[2]))[static_cast<std::size_t>(f / 2)];
                            const int shift = f < 2 ? 48 : f < 4 ? 12 : 3;
                            through &= ~(f % 2 ? cut : cut >> shift);
                        }
                        const auto entry = through & masks[at] & ~seen[at];
                        if (!entry) continue;
                        seen[at] |= grow(entry, masks[at] & ~seen[at], grid->cell_of(d[0], d[1], d[2]));
                        queue.push_back(d);
                    }
                }
                starts.push_back({cell, sub});
            }
        }
    } else
    for (auto cell : seedCells) {
        const auto mask = static_mask(cell);
        if (!mask || group(cell, *grid) == std::numeric_limits<std::int32_t>::min()) continue;
        for (int sub = 0; sub < GRID_SAMPLES; ++sub) {
            if (!((mask >> sub) & 1u)) continue;
            ++report_.seeds;
            if ((seenLocal[cell] >> sub) & 1u) continue;
            flood(world, *grid, cell, sub, &local, false, held, seenLocal);
            starts.push_back({cell, sub});
        }
    }
    report_.localComponents = static_cast<std::int64_t>(starts.size());
    // One local component per bond group cannot have been separated by the edit.
    std::map<std::int32_t, int> perGroup;
    for (const auto& [cell, sub] : starts) ++perGroup[group(cell, *grid)];
    auto* rigid = world.find<Rigid>();
    auto* soft = world.find<Soft>();
    auto* grasp = world.find<Grasp>();
    // A held piece that was free the last time is asked about again, whatever has been edited since: its hold may have ended.
    std::vector<std::pair<std::int64_t, int>> again;
    if (asks) for (auto cell : waiting) if (grid->valid(cell))
        for (int sub = 0; sub < GRID_SAMPLES; ++sub) if ((static_mask(cell) >> sub) & 1u) again.push_back({cell, sub});
    const auto asked = again.size();
    for (auto cell : hung) for (int sub = 0; sub < GRID_SAMPLES; ++sub) if ((static_mask(cell) >> sub) & 1u) again.push_back({cell, sub});
    starts.insert(starts.begin(), again.begin(), again.end());
    const bool whole = params_.supportRevision >= 4;
    std::unordered_map<std::int64_t, std::uint64_t> seenGlobal, supported;
    std::vector<Component> pieces;   // separation revision 2: all of them are known before the first becomes a body
    bool freed = false;
    const auto detach = [&](const Component& C, std::array<bool, 2> takes) {
        const bool taken = takes[LEFT] || takes[RIGHT];
        // What is too small for a body beside a split is no crumb: it stays on the tissue it was cut from.
        if (!taken && C.samples <= params_.debrisSamples && !grid->cuts().empty()) {
            const auto apart = [&](std::int64_t a, int i, std::int64_t b, int j) {
                if (!soft || C.group < 0) return 0.;
                const std::vector<Vec3> rest{grid->sample_centre(a, i), grid->sample_centre(b, j)};
                const auto now = soft->deformed(C.group, rest);
                return norm((now[1] - rest[1]) - (now[0] - rest[0]));
            };
            // Its neighbour can be as loose as it is: they go on together until they hang on more than a crumb. One that another
            // crumb of this sweep has already tied to tissue is left alone, or it would bridge the cut.
            bool stays = false;
            for (auto loose = C.bits;;) {
                std::vector<std::pair<std::int64_t, int>> reached{{loose.begin()->first, __builtin_ctzll(loose.begin()->second)}};
                loose = {{reached[0].first, std::uint64_t(1) << reached[0].second}};
                for (std::size_t n = 0; !stays && n < reached.size(); ++n) for (int axis = 0; axis < 3; ++axis) for (int sign : {1, -1}) {
                    const auto [cell, sub] = reached[n];
                    std::int64_t other;
                    int there;
                    if (!grid->next(cell, sub, axis, sign, &other, &there) || !(static_mask(other) >> there & 1u) ||
                        group(other, *grid) != C.group ||
                        (sign > 0 ? grid->severed(cell, sub, axis) : grid->severed(other, there, axis))) continue;
                    auto& bits = loose[other];
                    if (bits >> there & 1u) continue;
                    bits |= std::uint64_t(1) << there;
                    reached.push_back({other, there});
                    stays = reached.size() > static_cast<std::size_t>(params_.debrisSamples);
                }
                if (stays || !grid->mend(loose, [&](std::int64_t cell) { return group(cell, *grid) == C.group; }, apart)) break;
            }
            if (stays) return;
        }
        Detachment d;
        d.tick = world.clock().ticks;
        d.group = C.group;
        d.soft = C.group >= 0;
        d.samples = C.samples;
        d.entered = C.entered;
        std::vector<CellBits> debris;
        std::vector<std::int64_t> cells;
        if (separates() && std::any_of(C.bits.begin(), C.bits.end(), [&](const auto& b) { return grid->owner(b.first) != 0; })) {
            freed = true;   // a piece of this sweep took a cell they shared: the next sweep finds what is left of this one
            return;
        }
        // A piece that a split (cutting.hpp, 1b) freed shares cells with what it came from too: a blade takes nothing away.
        if ((separates() || !grid->cuts().empty()) && (taken || C.samples > params_.debrisSamples)) {
            // Nothing is given up: a shared cell goes whole to the side that has more of it.
            d.samples = 0;
            for (const auto& [c, b] : C.bits) {
                const auto own = __builtin_popcountll(b), all = __builtin_popcountll(grid->mask(c));
                if (2 * own < all) continue;
                cells.push_back(c);
                d.samples += all;
            }
            if (cells.empty()) for (const auto& [c, b] : C.bits) debris.push_back({c, b});   // no cell is mostly its own: crumbs
        } else if (C.samples <= params_.debrisSamples) {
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
            return;
        }
        freed = true;
        for (const auto& e : debris) d.debris += __builtin_popcountll(e.bits);
        if (!debris.empty()) grid->clear_cells(debris);
        if (!debris.empty() && separates()) crumble(world, debris, C.group);
        report_.debrisSamples += d.debris;
        if (cells.empty()) return;
        std::optional<Vec3> displacement;
        Quat orientation;
        Vec3 spin;
        std::vector<Vec3> gripped;
        for (int slot : {LEFT, RIGHT}) if (takes[slot])
            for (const auto& p : grasp->hand(slot).points) if (C.bits.count(p.cell)) gripped.push_back(grid->sample_centre(p.cell, p.sub));
        if (soft) soft_motion(world, *grid, cells, C.group, displacement, d.velocity, separates() ? &orientation : nullptr, &spin, gripped);
        make_body(world, *grid, d, cells, displacement, orientation, spin);
        if (taken) {
            auto bed = rigid->cells_touched(d.body, .25 * std::min({scene_->spacing().x, scene_->spacing().y, scene_->spacing().z}));
            bed.erase(std::remove_if(bed.begin(), bed.end(), [&](auto c) { return group(c, *grid) < 0; }), bed.end());
            grid->lay(d.body, std::move(bed));
        }
        if (separates() && grasp) grasp->hand_over(world, d.body, takes);
        ++report_.freed;
    };
    // A mobile soft component and a deferred hold can lose structural
    // support without clearing or claiming the cells underneath a vessel.
    // Add its vessel neighbours to this sweep even if they were never edited.
    const auto ordinaryEnd = starts.size();
    const auto wake_vessels = [&](const Component& bed) {
        if (params_.vesselLabels.empty()) return;
        for (const auto& [c, bits] : bed.bits) {
            if (!includes_label(params_.tiedLabels, grid->label(c))) continue;
            for (int a = 0; a < 3; ++a) for (int dir : {-1, 1}) {
                const auto other = neighbour(c, a, dir);
                if (other < 0 || !includes_label(params_.vesselLabels, grid->label(other)) || !hung.insert(other).second) continue;
                auto mask = static_mask(other);
                for (; mask; mask &= mask - 1) starts.emplace_back(other, __builtin_ctzll(mask));
            }
        }
    };
    for (std::size_t n = 0; n < starts.size(); ++n) {
        const auto [cell, sub] = starts[n];
        const bool known = n < asked;
        if (n >= again.size() && n < ordinaryEnd && perGroup[group(cell, *grid)] < 2) continue;
        if ((seenGlobal[cell] >> sub) & 1u) continue;
        if (whole) if (const auto it = supported.find(cell); it != supported.end() && ((it->second >> sub) & 1u)) continue;
        // A supported flood stops early, leaving a partly visited component. Its
        // frontier can separate a second seed from the same support. In revision 3
        // cache which rigid seeds it reached, but never use that cache as a barrier.
        // Revision 4: of every group, and what hangs on something supported is supported.
        const bool independent = params_.supportRevision == 3 && group(cell, *grid) < 0;
        std::unordered_map<std::int64_t, std::uint64_t> visited;
        auto C = flood(world, *grid, cell, sub, nullptr, false, held, independent || whole ? visited : seenGlobal, whole ? &supported : nullptr);
        if (whole) {
            auto& into = C.far || C.tied ? supported : seenGlobal;
            if (into.size() < visited.size()) std::swap(into, visited);
            for (const auto& [id, bits] : visited) into[id] |= bits;
        }
        if (independent) for (const auto& start : starts) {
            const auto it = visited.find(start.first);
            if (it != visited.end()) seenGlobal[start.first] |= it->second;
        }
        ++report_.floods;
        report_.floodedSamples += C.samples;
        if (C.far || C.tied) continue;
        if (!known) {
            // Detached by the edits only if it was attached in the start's material: an island the start already had (a
            // segmentation fleck inside another tissue, a piece the prepared start had separated) stays anatomy.
            std::unordered_map<std::int64_t, std::uint64_t> seenStart;
            const std::unordered_map<std::int64_t, std::uint64_t> none;
            const auto looseAtStart = [&] {
                // A remote bed can already belong to a newly detached body.
                // The start inventory still has its original contact masks.
                if (includes_label(params_.vesselLabels, grid->label(cell))) {
                    const auto& initial = islands(*grid);
                    const auto it = initial.find(cell);
                    return it != initial.end() && ((it->second.bits >> sub) & 1u);
                }
                const auto before = flood(world, *grid, cell, sub, nullptr, true, held, seenStart, whole ? &none : nullptr);
                return !before.far && !before.tied;
            };
            if (looseAtStart()) {
                ++report_.preexisting;
                if (!whole) continue;
                C.entered = true;                                // START ISLANDS: with its surroundings gone nothing holds it
            }
        }
        // A supported grasp can keep this component outside the automatic box for an
        // arbitrary time. Admit the entire component, including shared virtual cells.
        if (soft && C.group >= 0 && C.samples > params_.debrisSamples && soft->resolves(C.group,C.samples)) {
            std::vector<std::int64_t> retained;
            for (const auto& [id,mask] : C.bits) retained.push_back(id);
            wake_vessels(C);
            soft->retain(C.group,*grid,retained);
            ++report_.freed;
            continue;
        }
        // Jaws let a free piece go or go with it (Grasp::takers). Suction, a band or a suture keeps it as it is.
        const bool jaws = separates() && grasp && grasp->grip_revision() >= 2 && !grasp->sucks(C.bits) &&
            std::none_of(bonds_.begin(), bonds_.end(), [&](const Bond& b) {
                return !b.body && (C.bits.count(b.a.cell) || C.bits.count(b.b.cell));
            });
        if (C.holds && !jaws) {
            wake_vessels(C);
            ++report_.held;
            if (asks) for (const auto& [id, mask] : C.bits) deferred_.push_back(id);
            else deferred_.push_back(C.bits.begin()->first);
            continue;
        }
        if (separates()) pieces.push_back(std::move(C));
        else detach(C, {});
    }
    std::vector<const std::map<std::int64_t, std::uint64_t>*> between;
    for (const auto& C : pieces) between.push_back(&C.bits);
    const auto takers = grasp && !pieces.empty() ? grasp->takers(between) : std::array<int, 2>{-1, -1};
    for (int i = 0; i < static_cast<int>(pieces.size()); ++i) {
        const auto takes = [&](int slot) {
            return takers[slot] == i || (grasp && pieces[i].samples > params_.debrisSamples && grasp->keeps(slot, pieces[i].bits));
        };
        detach(pieces[i], {takes(LEFT), takes(RIGHT)});
    }
    if (!(repeats() || !grid->cuts().empty()) || !freed) checked_ = grid->revision();   // our own clears and claims separate nothing else
    return freed;
}

// Rows that are new or changed since ``sent``, and the keys that are gone.
template <std::size_t W>
void send(Publication& out, const char* field, std::map<std::int64_t, std::array<std::uint32_t, W>> now,
          std::map<std::int64_t, std::array<std::uint32_t, W>>& sent, std::uint64_t revision, bool full) {
    if ((now.empty() && sent.empty()) || (!full && now == sent)) return;
    std::vector<std::int64_t> keys, gone;
    std::vector<std::uint32_t> rows;
    for (const auto& [key, row] : now) {
        const auto it = sent.find(key);
        if (!full && it != sent.end() && it->second == row) continue;
        keys.push_back(key);
        rows.insert(rows.end(), row.begin(), row.end());
    }
    for (const auto& [key, row] : sent) if (!now.count(key)) gone.push_back(key);
    if (full) out.replace(field, RowType::U32, W, keys.data(), rows.data(), keys.size(), revision);
    else {
        if (!keys.empty()) out.upsert(field, RowType::U32, W, keys.data(), rows.data(), keys.size(), revision);
        if (!gone.empty()) out.erase(field, RowType::U32, W, gone.data(), gone.size(), revision);
    }
    sent = std::move(now);
}

void Attach::publish(World& world, Publication& out, std::uint64_t revision, bool full) {
    decltype(published_) bodies;
    if (const auto* rigid = world.find<Rigid>())
        for (const auto& d : ledger_)
            if (rigid->bodies().count(d.body))
                for (const auto& c : rigid->body(d.body).cells) bodies[c.cell] = {d.body};
    send(out, FIELD_DETACHED, std::move(bodies), published_, revision, full);
    if (params_.separationRevision >= 4) {
        decltype(publishedCrumbs_) crumbs;
        for (const auto& [cell, labels] : crumbs_) {
            // The label with most of them names the cell's crumbs; the ledger counts every label.
            const auto most = std::max_element(labels.begin(), labels.end(), [](const auto& a, const auto& b) { return a.second < b.second; });
            std::int64_t all = 0;
            for (const auto& [label, n] : labels) all += n;
            crumbs[cell] = {static_cast<std::uint32_t>(all), most->first};
        }
        send(out, FIELD_CRUMBS, std::move(crumbs), publishedCrumbs_, revision, full);
        decltype(publishedLedger_) ledger;
        for (const auto& [cell, labels] : crumbs_) for (const auto& [label, n] : labels) ledger[label][0] += static_cast<std::uint32_t>(n);
        for (const auto& [label, n] : aspirated_) ledger[label][1] = static_cast<std::uint32_t>(n);
        send(out, FIELD_LOOSE, std::move(ledger), publishedLedger_, revision, full);
    }
    if (params_.supportRevision >= 4 && (full || publishedIslands_.empty())) if (const auto* grid = world.find<MaterialGrid>()) {
        decltype(publishedIslands_) rows;
        for (const auto& [cell, i] : islands(*grid)) rows[cell] = {i.id, static_cast<std::uint32_t>(i.bits), static_cast<std::uint32_t>(i.bits >> 32)};
        send(out, FIELD_ISLANDS, std::move(rows), publishedIslands_, revision, full);
    }
}

void Attach::save(Writer& w) const { save_as(w, version()); }

std::uint32_t Attach::omitted_state(Writer& w) const {
    save_as(w, legacy_);   // called at registration: the state is the empty family's
    return legacy_;
}

void Attach::save_as(Writer& w, std::uint32_t revision) const {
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
        w.boolean(d.entered);
    }
    if (revision >= 4) w.u32(params_.supportRevision);
    if (revision >= 4 && params_.supportRevision == 6) {
        for (const auto* labels : {&params_.vesselLabels, &params_.tiedLabels}) {
            w.u64(labels->size());
            for (auto label : *labels) w.u32(label);
        }
    }
    if (revision >= 5) {
        w.u32(params_.separationRevision);
        w.u64(crumbs_.size());
        for (const auto& [cell, labels] : crumbs_) {
            w.i64(cell);
            w.u64(labels.size());
            for (const auto& [label, n] : labels) { w.u32(label); w.i64(n); }
        }
        w.u64(aspirated_.size());
        for (const auto& [label, n] : aspirated_) { w.u32(label); w.i64(n); }
    }
    if (revision >= 3) {
        w.u32(nextBond_); w.u64(bonds_.size());
        for (const auto& b : bonds_) {
            w.u32(b.id); w.u32(b.body); b.a.save(w); b.b.save(w);
            w.f64(b.strength); w.f64(b.stiffness); w.f64(b.slack); w.f64(b.load);
        }
    }
}

void Attach::load(Reader& r, std::uint32_t version) {
    if (version < 1 || version > 5) throw std::invalid_argument("PHYSICS_ARCHIVE_INVALID: attach version");
    revision_ = std::clamp(version, 2u, 4u);
    bonds_.clear();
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
        d.entered = version >= 2 ? r.boolean() : false;
    }
    // v4 (O1): the support revision; an archive before it keeps the distance and sample rules (support revision 1).
    const auto previousSupport = params_.supportRevision;
    params_.supportRevision = version >= 4 ? r.u32() : 1u;
    if (previousSupport >= 5 || params_.supportRevision >= 5) {
        islandsBuilt_ = false;
        islands_.clear();
        publishedIslands_.clear();
    }
    for (auto* labels : {&params_.vesselLabels, &params_.tiedLabels}) {
        labels->clear();
        if (params_.supportRevision == 6) for (auto n = r.count(4); n > 0; --n) {
            const auto label = r.u32();
            if (label > 65535 || labels->size() >= 65535)
                throw std::invalid_argument("PHYSICS_ARCHIVE_INVALID: vessel tie label");
            labels->push_back(static_cast<std::uint16_t>(label));
        }
    }
    if (params_.supportRevision < 1 || params_.supportRevision > 6 || !valid_ties(params_, *scene_))
        throw std::invalid_argument("PHYSICS_ARCHIVE_INVALID: attach support revision");
    params_.separationRevision = version >= 5 ? r.u32() : 1u;
    if (version >= 5 && (params_.separationRevision < 2 || params_.separationRevision > 4))
        throw std::invalid_argument("PHYSICS_ARCHIVE_INVALID: attach separation revision");
    crumbs_.clear();
    aspirated_.clear();
    if (version >= 5) {
        const auto amounts = [&](std::map<std::uint16_t, std::int64_t>& out) {
            for (std::size_t i = r.count(12); i > 0; --i) {
                const auto label = r.u32();
                const auto n = r.i64();
                if (label >= region_of_label_.size() || n <= 0 || !out.emplace(static_cast<std::uint16_t>(label), n).second)
                    throw std::invalid_argument("PHYSICS_ARCHIVE_INVALID: crumb");
            }
        };
        for (std::size_t i = r.count(16); i > 0; --i) amounts(crumbs_[r.i64()]);
        amounts(aspirated_);
    }
    if (version >= 3) {
        nextBond_ = r.u32(); bonds_.resize(r.count(80));
        for (auto& b : bonds_) {
            b.id = r.u32(); b.body = r.u32(); b.a.load(r, *scene_); b.b.load(r, *scene_);
            b.strength = r.f64(); b.stiffness = r.f64(); b.slack = r.f64(); b.load = r.f64();
            if (b.id >= nextBond_ || !(b.strength > 0.) || !(b.slack >= 0.) ||
                (!b.body && (b.a.region < 0 || b.b.region < 0 || !(b.stiffness > 0.))))
                throw std::invalid_argument("PHYSICS_ARCHIVE_INVALID: bond");
        }
    }
}

}  // namespace resectionlab::physics
