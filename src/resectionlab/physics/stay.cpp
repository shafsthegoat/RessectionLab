#include "stay.hpp"

#include "grasp.hpp"
#include "soft.hpp"

#include <algorithm>
#include <map>
#include <numeric>
#include <stdexcept>

namespace resectionlab::physics {
namespace {

constexpr int POINTS = 512;             // of a bite: the id range of its springs
constexpr double REACH = 1.5;           // of a bite's radius: how far bite revision 2 looks for its tissue
constexpr double STEP_MM = 2.;          // the farthest an unbalanced hand pull carries tissue in a tick
constexpr double ROUNDING = 1e-6;       // of a strength
constexpr double WAKE_MM = 1e-3;        // tissue at rest is left at rest until the pull asks its springs to aim this much elsewhere

double number(const NumericMap& values, const char* key, double fallback = 0.) {
    for (const auto& [name, value] : values) if (name == key) return std::max(0., value);
    return fallback;
}

const NumericMap* properties(const Scene& scene, std::uint16_t label) {
    for (const auto& row : scene.label_table()) if (row.label == label) return &row.properties;
    return nullptr;
}

int soft_region(const Scene& scene, std::uint16_t label) {
    if (const auto* soft = scene.soft())
        for (std::size_t r = 0; r < soft->regions.size(); ++r)
            if (std::binary_search(soft->regions[r].labels.begin(), soft->regions[r].labels.end(), label)) return static_cast<int>(r);
    return -1;
}

// The springs of a bite, and its weight, in id ranges no grip (negative) or suture (below 1 << 33) uses.
std::int64_t spring(std::uint32_t line, std::size_t i) {
    return (std::int64_t(1) << 41) + std::int64_t(line) * POINTS + static_cast<std::int64_t>(i);
}
std::int64_t weight(std::uint32_t line) { return (std::int64_t(1) << 42) + line; }

void finish(Hand& hand, Outcome& o, const std::string& reason) {
    if (reason.empty()) o.effect = "stay";
    else {
        o.status = "refused";
        o.reasonCode = reason;
    }
    if (hand.goal) hand.goal->finish(reason.empty() ? GoalStatus::Done : GoalStatus::Refused, o.reasonCode);
}

// The least distance between the segments a-b and c-d.
double apart(Vec3 a, Vec3 b, Vec3 c, Vec3 d) {
    const auto onto = [](Vec3 p, Vec3 u, Vec3 v) {
        const double l = dot(v - u, v - u);
        return norm(p - u - (l > 0. ? std::clamp(dot(p - u, v - u) / l, 0., 1.) : 0.) * (v - u));
    };
    double best = std::min({onto(a, c, d), onto(b, c, d), onto(c, a, b), onto(d, a, b)});
    const Vec3 u = b - a, v = d - c, w = a - c;
    const double uu = dot(u, u), uv = dot(u, v), vv = dot(v, v), det = uu * vv - uv * uv;
    if (det > 1e-12 * uu * vv) {
        const double s = (uv * dot(v, w) - vv * dot(u, w)) / det, t = (uu * dot(v, w) - uv * dot(u, w)) / det;
        if (s > 0. && s < 1. && t > 0. && t < 1.) best = std::min(best, norm(w + s * u - t * v));
    }
    return best;
}

double stretched(const StayLine& line, double length) { return std::max(0., length - line.slack) / line.give(); }

// ``stayTransferRevision`` 2: a line that comes off its arm keeps its length in the hand.
bool carries_over(const Scene& scene, const std::string& instrument) {
    const auto* tool = scene.instrument(instrument);
    return tool && number(tool->numbers, "stayTransferRevision") == 2.;
}

double purchase(const StayLine& line) { return std::accumulate(line.holds.begin(), line.holds.end(), 0.); }

// Why a line and its bite do not bear ``load`` (N), or nullptr.
const char* overloaded(const StayLine& line, double load) {
    if (load > line.strength * (1. + ROUNDING)) return "LINE_BROKE";
    if (load > purchase(line) * (1. + ROUNDING)) return "BITE_PULLED_OUT";
    return nullptr;
}

// Hard material (of no soft region) stands between the two ends, clear of the bite and of the tip.
bool blocked(World& world, Vec3 a, Vec3 b, double clear) {
    const auto& grid = *world.find<MaterialGrid>();
    const auto& scene = world.scene();
    const double length = norm(b - a);
    for (double t = clear; t < length - clear; t += .25) {
        const Vec3 v = scene.to_voxel(a + (t / length) * (b - a));
        const double x[] = {v.x, v.y, v.z};
        std::int64_t at[3];
        int sub = 0;
        bool inside = true;
        for (int i = 0; i < 3 && inside; ++i) {
            at[i] = static_cast<std::int64_t>(std::floor(x[i] + .5));
            inside = at[i] >= 0 && at[i] < scene.shape()[static_cast<std::size_t>(i)];
            sub = 4 * sub + std::clamp(static_cast<int>((x[i] + .5 - static_cast<double>(at[i])) * 4.), 0, 3);
        }
        if (!inside) continue;
        const auto cell = grid.cell_of(at[0], at[1], at[2]);
        if (grid.occupied(cell, sub) && !grid.owner(cell) && soft_region(scene, grid.label(cell)) < 0) return true;
    }
    return false;
}

}  // namespace

bool Stay::declared(const Scene& scene) {
    return std::any_of(scene.instruments().begin(), scene.instruments().end(),
                       [](const auto& tool) { return number(tool.numbers, "stayStiffnessN") > 0.; });
}

std::string Stay::take_bite(World& world, int slot, StayLine& line) const {
    const auto& grid = *world.find<MaterialGrid>();
    const auto& scene = world.scene();
    const auto& numbers = scene.instrument(world.hands().hand[slot].instrument)->numbers;
    const double radius = number(numbers, "stayBiteRadiusMm", 1.);
    const bool fills = number(numbers, "stayBiteRevision") == 2.;
    const Vec3 tip = world.tool_pose(slot).position;
    const auto near = near_samples(world, tip, fills ? REACH * radius : radius);
    if (near.empty()) return "NO_TISSUE_AT_TIP";
    const auto first = std::min_element(near.begin(), near.end(), [&](const auto& a, const auto& b) {
        return norm(a.position - tip) < norm(b.position - tip);
    });
    const int region = soft_region(scene, grid.label(first->cell));
    if (region < 0) return "NO_PURCHASE";
    // One connected piece of that layer: a bite across a cut would sew its two margins together.
    using Key = std::array<std::int64_t, 3>;
    const auto key = [&](const NearSample& s) {
        const auto [i, j, k] = grid.index(s.cell);
        return Key{4 * i + (s.sub >> 4), 4 * j + ((s.sub >> 2) & 3), 4 * k + (s.sub & 3)};
    };
    std::map<Key, const NearSample*> open;
    for (const auto& s : near) if (soft_region(scene, grid.label(s.cell)) == region) open[key(s)] = &s;
    std::map<std::int64_t, std::vector<const NearSample*>> cells;
    std::vector<Key> queue{key(*first)};
    cells[first->cell].push_back(&*first);
    open.erase(queue.front());
    double gathered = grid.fill(first->cell, first->sub);
    while (!queue.empty()) {
        const auto at = queue.back();
        queue.pop_back();
        for (int axis = 0; axis < 3; ++axis) for (int step : {-1, 1}) {
            auto to = at;
            to[static_cast<std::size_t>(axis)] += step;
            const auto it = open.find(to);
            if (it == open.end()) continue;
            cells[it->second->cell].push_back(it->second);
            queue.push_back(to);
            gathered += grid.fill(it->second->cell, it->second->sub);
            open.erase(it);
        }
    }
    const auto spacing = scene.spacing();
    const double sample = spacing.x * spacing.y * spacing.z / GRID_SAMPLES;
    const double half = 2. / 3. * 3.141592653589793 * radius * radius * radius / sample;
    if (fills && gathered > half) {
        std::vector<std::pair<double, const NearSample*>> all;
        for (const auto& [cell, samples] : cells) for (const auto* s : samples) all.push_back({norm(s->position - tip), s});
        std::stable_sort(all.begin(), all.end(), [](const auto& a, const auto& b) { return a.first < b.first; });
        std::size_t take = 0;
        gathered = 0.;
        for (const auto& [distance, s] : all) {
            const double n = grid.fill(s->cell, s->sub);
            if (gathered+n > half) break;
            gathered += n;
            ++take;
        }
        all.resize(take);
        cells.clear();
        for (const auto& [distance, s] : all) cells[s->cell].push_back(s);
    }
    const double whole = std::max(gathered, half);
    line.points.clear();
    line.holds.clear();
    for (auto& [cell, samples] : cells) {
        const auto* label = properties(scene, grid.label(cell));
        double volume = 0.;
        for (const auto* s : samples) volume += grid.fill(cell, s->sub);
        const double holds = (label ? number(*label, "stayPurchaseN") : 0.) * volume / whole;
        if (!(holds > 0.) || line.points.size() == POINTS) continue;
        Vec3 middle;
        for (const auto* s : samples) middle = middle + (grid.fill(cell, s->sub) / volume) * s->position;
        const auto* best = *std::min_element(samples.begin(), samples.end(), [&](const auto* a, const auto* b) {
            const double x = norm(a->position - middle), y = norm(b->position - middle);
            return x < y || (x == y && a->sub < b->sub);
        });
        line.points.push_back({cell, best->sub, region});
        line.holds.push_back(holds);
    }
    return line.points.empty() ? "NO_PURCHASE" : "";
}

Vec3 Stay::middle(World& world, const StayLine& line) const {
    const auto& grid = *world.find<MaterialGrid>();
    std::vector<Vec3> rest;
    for (const auto& p : line.points) rest.push_back(grid.sample_centre(p.cell, p.sub));
    Vec3 out;
    for (const auto& x : world.find<Soft>()->deformed(line.points.front().region, rest))
        out = out + (1. / static_cast<double>(rest.size())) * x;
    return out;
}

// Where the two ends are now, and so the line's tension. False: the instrument that held the line is gone.
bool Stay::follow(World& world, StayLine& line) const {
    line.at = middle(world, line);
    const auto& grasp = *world.find<Grasp>();
    const auto inHand = [&] { return line.pull * std::min(1., norm(line.end - line.at) / SHORTEST_MM); };
    // A line with a length of its own is paid out once it would pull harder than the hand does.
    const auto fit = [&](double length, double pull) {
        line.slack = std::max(length - pull * SHORTEST_MM / line.stiffness, 0.);
        if (line.slack > SHORTEST_MM) line.slack = length / (1. + pull / line.stiffness);
    };
    if (const auto* p = line.arm ? nullptr : grasp.attached(line.hand); p && p->instrument == line.instrument) {
        line.arm = p->id;
        line.end = p->pose.position;
        // T = EA (length - L0) / max(L0, 3 mm) at the pull the hand had
        if (!(line.slack > 0.)) fit(norm(line.end - line.at), inHand());
    }
    if (line.arm) for (const auto& p : grasp.placed()) if (p.id == line.arm) {
        line.hand = p.owner;
        line.end = p.pose.position;
        line.tension = stretched(line, norm(line.end - line.at));
        return true;
    }
    const bool transferred = line.arm != 0;
    line.arm = 0;
    if (!carries_over(world.scene(), line.instrument)) line.slack = 0.;
    const auto& hand = world.hands().hand[line.hand];
    if (!hand.inserted || hand.instrument != line.instrument) return false;
    line.end = world.tool_pose(line.hand).position;
    if (line.slack > 0.) {
        const double length = norm(line.end - line.at), carried = stretched(line, length);
        if (transferred) line.pull = std::min(std::max(line.pull, carried), line.strength);
        if (carried > line.pull) fit(length, line.pull);
        line.tension = std::min(carried, line.pull);
    } else line.tension = inHand();
    return true;
}

// The pull enters as a spring per point whose target lies ahead of the point by exactly that pull, so at rest the tissue
// bears the line's tension. While the tissue moves the spring stands for the line's own stiffness: a softer one lets it
// spring too far whenever the arm gives way, and the two drove each other until the line broke. A line that asks for more than
// it and its bite bear aims at the same place with a spring that starts at what they do bear.
void Stay::load_tissue(World& world, const StayLine& line) const {
    auto& soft = *world.find<Soft>();
    const auto& grid = *world.find<MaterialGrid>();
    const Vec3 along = line.end - line.at;
    const double length = norm(along);
    double k = line.arm || line.slack > 0. ? 1. / line.give() : std::min(line.stiffness / std::max(length, SHORTEST_MM), line.pull / STEP_MM);
    const double ahead = k > 0. ? line.tension / k : 0., bears = std::min(line.strength, purchase(line));   // mm, N
    if (line.tension > bears) k *= bears / line.tension;
    const int region = line.points.front().region;
    std::vector<Vec3> rest;
    for (const auto& p : line.points) rest.push_back(grid.sample_centre(p.cell, p.sub));
    const auto now = soft.deformed(region, rest);
    std::vector<HoldSpring> springs;
    bool steady = soft.at_rest(region);
    for (std::size_t i = 0; i < rest.size(); ++i) {
        const auto id = spring(line.id, i);
        const auto* old = soft.hold(region, id);
        if (line.tension > 0. && length > 0. && k > 0.) {
            springs.push_back({id, rest[i], now[i] + (ahead / length) * along, k / static_cast<double>(rest.size())});
            const auto& s = springs.back();
            steady = steady && old && norm(old->rest - s.rest) == 0. &&
                     norm(old->stiffness * (old->target - now[i]) - s.stiffness * (s.target - now[i])) <= s.stiffness * WAKE_MM;
        } else if (old) soft.remove(region, id);
    }
    if (!steady) for (const auto& s : springs) soft.set_hold(region, s);
    if (line.mass > 0. && (!steady || springs.empty()))
        soft.set_load(region, {weight(line.id), rest[rest.size() / 2], line.mass * world.gravity()});
}

void Stay::free_tissue(World& world, const StayLine& line) const {
    auto& soft = *world.find<Soft>();
    const int region = line.points.front().region;
    for (std::size_t i = 0; i < line.points.size(); ++i) soft.remove(region, spring(line.id, i));
    if (line.mass > 0.) soft.remove(region, weight(line.id));
}

void Stay::end(World& world, std::size_t i, int slot, const char* reason) {
    if (!lines_[i].points.empty()) free_tissue(world, lines_[i]);
    if (reason) world.pending().holdEnds.push_back({slot_name(slot), "stay", lines_[i].instrument, reason});
    lines_.erase(lines_.begin() + static_cast<std::ptrdiff_t>(i));
}

bool Stay::in_hand(int slot) const {
    return std::any_of(lines_.begin(), lines_.end(), [&](const auto& l) { return !l.arm && l.hand == slot; });
}

const StayLine* Stay::carried(std::uint64_t placedId) const {
    const auto it = std::find_if(lines_.begin(), lines_.end(), [&](const auto& l) { return l.arm == placedId; });
    return it == lines_.end() ? nullptr : &*it;
}

Vec3 Stay::pull_on(World& world, const PlacedTool& tool) const {
    const auto* line = carried(tool.id);
    if (!line) return {};
    const Vec3 along = middle(world, *line) - tool.pose.position;
    const double length = norm(along);
    return length > 0. ? (std::min(stretched(*line, length), line->strength) / length) * along : Vec3{};
}

// Runs after Grasp::prepare_contact has taken a released instrument off its arm.
bool Stay::command(World& world, int slot, Outcome* o) {
    auto& hand = world.hands().hand[slot];
    const auto* tool = world.scene().instrument(hand.instrument);
    const double stiffness = tool ? number(tool->numbers, "stayStiffnessN") : 0.;
    const bool press = stiffness > 0. && o && o->operation == "apply", again = press && pressed_[slot];
    pressed_[slot] = press;
    if (!(stiffness > 0.) || !world.find<Soft>()) return false;
    if (!o || again) return true;
    // The line this hand has: in the hand, on the arm it has not left yet, or taken off that arm in this tick.
    const auto& placed = world.find<Grasp>()->placed();
    const auto held = std::find_if(lines_.begin(), lines_.end(), [&](const auto& l) {
        return l.hand == slot && std::none_of(placed.begin(), placed.end(), [&](const auto& p) { return p.id == l.arm && !p.attached; });
    });
    if (o->operation == "hold") {
        if (held == lines_.end() || !blocked(world, held->at, world.tool_pose(slot).position, 2.)) return false;
        finish(hand, *o, "LINE_BLOCKED");
        return true;
    }
    if (o->operation == "release") {
        if (held == lines_.end()) return true;
        if (held->arm && hand.inserted && carries_over(world.scene(), held->instrument)) follow(world, *held);
        else if (held->arm && hand.inserted) held->arm = 0;
        else end(world, static_cast<std::size_t>(held - lines_.begin()), slot, nullptr);
        finish(hand, *o, {});
        return true;
    }
    if (o->operation != "apply" && o->operation != "grasp") return true;
    std::string why = !hand.inserted ? "TOOL_NOT_INSERTED" : "";
    if (why.empty() && held != lines_.end()) end(world, static_cast<std::size_t>(held - lines_.begin()), slot, nullptr);
    else if (why.empty()) {
        StayLine line;
        line.instrument = hand.instrument;
        line.hand = slot;
        line.stiffness = stiffness;
        line.strength = number(tool->numbers, "stayStrengthN");
        line.pull = std::min(number(hand.parameters, "stayPullN", number(tool->numbers, "stayPullN")), line.strength);
        line.mass = number(tool->numbers, "stayMassKg");
        why = line.pull > 0. ? take_bite(world, slot, line) : "NO_PULL";
        if (why.empty()) {
            line.id = next_++;
            follow(world, line);
            // A newly taken bite is already below the tip. This separation is
            // the initial length, not a pull by the operator. Subsequent motion
            // stretches and pays out the same elastic line used after pickup.
            if (carries_over(world.scene(), line.instrument) &&
                number(hand.parameters, "stayRestRevision", 1.) == 2.) {
                line.slack = norm(line.end - line.at);
                line.tension = 0.;
            }
            lines_.push_back(line);
        }
    }
    finish(hand, *o, why);
    return true;
}

void Stay::before_hands(World& world, double) {
    for (std::size_t i = 0; i < lines_.size();) {
        if (!follow(world, lines_[i])) {
            end(world, i, lines_[i].hand, "LINE_DROPPED");
            continue;
        }
        lines_[i].asked = lines_[i].tension;
        load_tissue(world, lines_[i++]);
    }
}

void Stay::after_families(World& world, double) {
    for (std::size_t i = 0; i < lines_.size();) {
        auto& line = lines_[i];
        const char* reason = nullptr;
        int slot = line.hand;
        // What the solve gave the bite. Tissue at rest is not solved and goes on bearing the same.
        const auto& solved = world.find<Soft>()->report(line.points.front().region);
        if (solved.rounds) {
            line.force = {};
            for (const auto& f : solved.holds)
                if (f.id >= spring(line.id, 0) && f.id < spring(line.id, line.points.size())) line.force = line.force + f.force;
            reason = overloaded(line, norm(line.force));
        }
        const auto lost = [&](const Anchor& p) { return !p.retained(world); };
        if (std::any_of(line.points.begin(), line.points.end(), lost)) {
            free_tissue(world, line);
            std::size_t kept = 0;
            for (std::size_t p = 0; p < line.points.size(); ++p) if (!lost(line.points[p])) {
                line.points[kept] = line.points[p];
                line.holds[kept++] = line.holds[p];
            }
            line.points.resize(kept);
            line.holds.resize(kept);
            if (!kept) reason = "BITE_CUT_AWAY";
        }
        if (!reason && !follow(world, line)) reason = "LINE_DROPPED";
        // Tissue that falls back into a slack line is stretched far past it within a tick, and comes back with the next.
        if (!reason && line.tension > .5 * line.asked && overloaded(line, line.asked)) reason = overloaded(line, line.tension);
        for (int s : {LEFT, RIGHT}) {
            const auto& hand = world.hands().hand[s];
            if (reason || !hand.inserted || (s == line.hand && !line.arm)) continue;
            const auto& shape = world.tool_shape(s);
            const auto parts = world.posed_tool(s);
            for (std::size_t p = 0; p < parts.size() && !reason; ++p)
                if (tool_flag(shape.parts[p].form) == ToolFlag::SharpEdge &&
                    apart(parts[p].a, parts[p].b, line.at, line.end) <= parts[p].radius) {
                    reason = "LINE_CUT";
                    slot = s;
                }
        }
        if (reason) end(world, i, slot, reason);
        else ++i;
    }
}

// One row a line: the bite and the instrument's tip (RAS mm), what the tissue bears (N), 1 while a hand has the line, and the
// instrument's place in the scene's catalogue.
void Stay::publish(World&, Publication& out, std::uint64_t revision, bool) {
    if (lines_.empty() && !published_) return;   // a world that never had one publishes no such field
    std::vector<std::int64_t> keys;
    std::vector<double> rows;
    for (const auto& l : lines_) {
        keys.push_back(l.id);
        const auto& tools = scene_.instruments();
        const auto tool = std::find_if(tools.begin(), tools.end(), [&](const auto& t) { return t.id == l.instrument; });
        rows.insert(rows.end(), {l.at.x, l.at.y, l.at.z, l.end.x, l.end.y, l.end.z, norm(l.force), l.arm ? 0. : 1.,
                                 static_cast<double>(tool - tools.begin())});
    }
    out.replace(FIELD_STAYS, RowType::F64, 9, keys.data(), rows.data(), keys.size(), revision);
    published_ = !lines_.empty();
}

void Stay::save(Writer& w) const {
    w.u32(next_);
    for (bool p : pressed_) w.boolean(p);
    w.u64(lines_.size());
    for (const auto& l : lines_) {
        w.u32(l.id);
        w.str(l.instrument);
        w.i64(l.hand);
        w.u64(l.arm);
        for (const Vec3& v : {l.at, l.end, l.force}) w.vec3(v);
        for (double v : {l.stiffness, l.pull, l.strength, l.mass, l.slack, l.tension}) w.f64(v);
        w.u64(l.points.size());
        for (std::size_t i = 0; i < l.points.size(); ++i) {
            l.points[i].save(w);
            w.f64(l.holds[i]);
        }
    }
}

void Stay::load(Reader& r, std::uint32_t version) {
    if (version != 1) throw std::invalid_argument("PHYSICS_ARCHIVE_INVALID: stay version");
    next_ = r.u32();
    for (auto& p : pressed_) p = r.boolean();
    lines_.assign(r.count(150), {});
    for (auto& l : lines_) {
        l.id = r.u32();
        l.instrument = r.str();
        l.hand = static_cast<int>(r.i64());
        l.arm = r.u64();
        for (Vec3* v : {&l.at, &l.end, &l.force}) *v = r.vec3();
        for (double* v : {&l.stiffness, &l.pull, &l.strength, &l.mass, &l.slack, &l.tension}) *v = r.f64();
        l.points.resize(r.count(20));
        l.holds.resize(l.points.size());
        for (std::size_t i = 0; i < l.points.size(); ++i) {
            l.points[i].load(r, scene_);
            l.holds[i] = r.f64();
        }
        if (!l.id || l.id >= next_ || !scene_.instrument(l.instrument) || l.hand < LEFT || l.hand > RIGHT ||
            !(l.stiffness > 0.) || !(l.pull > 0.) || !(l.strength >= l.pull) || !(l.mass >= 0.) || !(l.tension >= 0.) ||
            !(l.slack >= 0.) || l.points.empty() || l.points.size() > POINTS ||
            std::any_of(l.holds.begin(), l.holds.end(), [](double v) { return !(v > 0.); }) ||
            std::any_of(l.points.begin(), l.points.end(), [&](const auto& p) { return p.region < 0 || p.region != l.points[0].region; }))
            throw std::invalid_argument("PHYSICS_ARCHIVE_INVALID: stay");
    }
}

}  // namespace resectionlab::physics
