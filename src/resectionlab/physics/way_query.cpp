// The way query (way_query.hpp): a straight way swept against the tissue as it is now. See the header for what it answers.
//
// Samples: the retained samples of every cell with material near the swept tube (cells without a class and cells owned by a displaced body
// are left out, as ``stroke_query`` leaves them; contact's moved bodies are stiff where they are posed), soft ones moved to their deformed position by ``Soft::deformed`` region by region, stiff ones
// at rest. They are sorted by their coordinate along the way, so a row of the posed tool at a step looks only at the samples whose coordinate
// lies within its own extent. The sweep runs from the outer end of the way toward the tissue, so the first thing it meets is what the tool
// meets first.
#include "way_query.hpp"

#include <algorithm>
#include <array>
#include <chrono>
#include <cmath>
#include <limits>
#include <set>
#include <stdexcept>
#include <unordered_set>

#include "contact.hpp"
#include "grasp.hpp"
#include "grid.hpp"
#include "soft.hpp"

namespace resectionlab::physics {
namespace {

constexpr double DISTAL_MM = 70.;
constexpr std::size_t MAX_CELLS = 250000;
using Steady = std::chrono::steady_clock;
using Rows = std::vector<Capsule>;

double ms_since(Steady::time_point t) { return std::chrono::duration<double, std::milli>(Steady::now() - t).count(); }
std::string words(std::string text) {
    std::replace(text.begin(), text.end(), '_', ' ');
    return text;
}

// The distance from ``p`` to the segment ``a``-``b``.
double segment_distance(Vec3 p, Vec3 a, Vec3 b) {
    const Vec3 ab = b - a;
    const double span = dot(ab, ab);
    const double t = span < 1e-12 ? 0. : std::min(1., std::max(0., dot(p - a, ab) / span));
    return norm(p - (a + ab * t));
}

// The smallest surface to surface gap of two capsule sets (infinity when either is empty).
double rows_gap(const Rows& a, const Rows& b) {
    double best = std::numeric_limits<double>::infinity();
    for (const auto& r : a)
        for (const auto& s : b) {
            const Vec3 d1 = r.b - r.a, d2 = s.b - s.a, rr = r.a - s.a;
            const double aa = dot(d1, d1), ee = dot(d2, d2), f = dot(d2, rr), c = dot(d1, rr), bb = dot(d1, d2);
            const double den = aa * ee - bb * bb;
            double u = den > 1e-12 ? std::min(1., std::max(0., (bb * f - c * ee) / den)) : 0.;
            double t = ee > 1e-12 ? std::min(1., std::max(0., (bb * u + f) / ee)) : 0.;
            u = aa > 1e-12 ? std::min(1., std::max(0., (bb * t - c) / aa)) : 0.;
            t = ee > 1e-12 ? std::min(1., std::max(0., (bb * u + f) / ee)) : 0.;
            best = std::min(best, norm((r.a + d1 * u) - (s.a + d2 * t)) - r.radius - s.radius);
        }
    return best;
}

struct Other {
    std::string name;
    Rows rows;
};

std::vector<Other> other_tools(const World& world, int slot) {
    std::vector<Other> found;
    const int mate = slot == RIGHT ? LEFT : RIGHT;
    const auto& other = world.hands().hand.at(mate);
    if (other.inserted) found.push_back({std::string(slot_name(mate)) + " instrument (" + words(other.instrument) + ")", world.posed_tool(mate)});
    if (const auto* grasp = world.find<Grasp>())
        for (const auto& tool : grasp->placed()) {
            if (tool.owner == slot && tool.attached) continue;
            if (tool.owner == mate && tool.attached) continue;
            const auto* entry = world.scene().instrument(tool.instrument);
            if (!entry) throw std::out_of_range("WAY_QUERY: placed instrument");
            found.push_back({std::string(slot_name(tool.owner)) + " " + words(tool.instrument) + " left in the field", posed(entry->shape, tool.pose, tool.aperture)});
        }
    return found;
}

struct Sample {
    Vec3 p;
    double s = 0.;          // along the way, from its start
    std::int64_t cell = 0;
    std::uint16_t label = 0;
    bool stiff = false;
};

// A soft region's element lattice, to say whether a cell is held by it (as ``Samples::Plan`` in the stroke query).
struct Plan {
    int region = 0;
    std::vector<std::uint16_t> labels;
    std::int64_t size = 1;
    std::array<std::int64_t, 3> element{};
    std::unordered_set<std::int64_t> active;
    bool member(const MaterialGrid& grid, std::int64_t cell) const {
        if (!std::binary_search(labels.begin(), labels.end(), grid.label(cell))) return false;
        const auto ijk = grid.index(cell);
        return active.count(((ijk[0] / size) * element[1] + ijk[1] / size) * element[2] + ijk[2] / size) != 0;
    }
};

}  // namespace

WayAnswer way_query(const World& world, const WayRequest& request) {
    const auto began = Steady::now();
    WayAnswer answer;
    answer.minGapMm = std::numeric_limits<double>::infinity();
    const auto refuse = [&](std::string why) {
        answer.status = WayAnswer::Status::Refused;
        answer.reason = std::move(why);
        answer.ms = ms_since(began);
        return answer;
    };
    const auto* grid = world.find<MaterialGrid>();
    if (!grid) return refuse("there is no material grid");
    if (!(request.lengthMm >= 0.) || !(request.stepMm > 0.)) return refuse("WAY_QUERY_INVALID: length and step");
    const double axis_norm = norm(request.axis);
    if (axis_norm < 1e-9) return refuse("WAY_QUERY_INVALID: axis");
    const Vec3 axis = request.axis * (1. / axis_norm);
    const int slot = request.slot;
    const auto& hand = world.hands().hand.at(slot);
    const auto& shape = world.tool_shape(slot);
    const double aperture = hand.aperture(shape);
    const auto& scene = world.scene();
    const auto* soft = world.find<Soft>();
    const Quat q = request.quaternion;
    const double length = request.lengthMm;

    // The tool's extent about the way: along it (behind and ahead of its position) and across it.
    double s_low = 0., s_high = 0., across = 0.;
    {
        const Rows rows = posed(shape, Pose{request.start, q}, aperture);
        for (const auto& row : rows) {
            if (row.radius <= 0. || segment_distance(request.start, row.a, row.b) > DISTAL_MM) continue;
            for (const Vec3 e : {row.a, row.b}) {
                const Vec3 rel = e - request.start;
                const double along = dot(rel, axis);
                s_low = std::min(s_low, along - row.radius);
                s_high = std::max(s_high, along + row.radius);
                across = std::max(across, norm(rel - axis * along) + row.radius);
            }
        }
    }

    // Soft regions and how far their nodes have moved.
    std::vector<Plan> plans;
    double moved = 0.;
    if (soft && request.deformed) {
        const auto& shape3 = scene.shape();
        for (std::size_t r = 0; r < soft->region_count(); ++r) {
            const auto& input = soft->region_input(static_cast<int>(r));
            const auto active = soft->active(static_cast<int>(r));
            if (active.empty()) continue;
            Plan plan;
            plan.region = static_cast<int>(r);
            plan.labels = input.labels;
            plan.size = input.cellsPerElement;
            plan.element = {(shape3[0] + plan.size - 1) / plan.size, (shape3[1] + plan.size - 1) / plan.size, (shape3[2] + plan.size - 1) / plan.size};
            plan.active.insert(active.begin(), active.end());
            const auto& field = soft->field(static_cast<int>(r));
            double biggest = 0.;
            for (const auto& piece : soft->pieces(static_cast<int>(r)))
                for (const auto node : piece.nodes) {
                    const std::size_t n = static_cast<std::size_t>(node);
                    const Vec3 u{field.at(3 * n), field.at(3 * n + 1), field.at(3 * n + 2)};
                    biggest = std::max(biggest, norm(u));
                }
            moved = std::max(moved, biggest);
            plans.push_back(std::move(plan));
        }
    }

    // Candidate cells: those with material within the tube (the tool's across-extent, a sample's reach in its cell, and a soft cell's displacement).
    const Vec3 spacing = scene.spacing();
    const double cell_reach = .87 * std::max(std::max(spacing.x, spacing.y), spacing.z) + 1e-6;
    const double tube = across + cell_reach + moved + request.blockMm + 1.;
    const Vec3 tube_from = request.start + axis * (s_low - cell_reach - moved - 1.);
    const Vec3 tube_to = request.start + axis * (length + s_high + cell_reach + moved + 1.);
    std::set<std::int64_t> cells;
    {
        const Vec3 ab = tube_to - tube_from;
        const double total = norm(ab);
        const long pieces = std::max<long>(1, static_cast<long>(std::ceil(total / 8.)));
        const auto& dims = scene.shape();
        for (long piece = 0; piece < pieces; ++piece) {
            const Vec3 pa = tube_from + ab * (static_cast<double>(piece) / pieces), pb = tube_from + ab * (static_cast<double>(piece + 1) / pieces);
            const Vec3 lo{std::min(pa.x, pb.x) - tube, std::min(pa.y, pb.y) - tube, std::min(pa.z, pb.z) - tube};
            const Vec3 hi{std::max(pa.x, pb.x) + tube, std::max(pa.y, pb.y) + tube, std::max(pa.z, pb.z) + tube};
            std::array<double, 3> vmin{1e300, 1e300, 1e300}, vmax{-1e300, -1e300, -1e300};
            for (int corner = 0; corner < 8; ++corner) {
                const Vec3 v = scene.to_voxel({corner & 4 ? hi.x : lo.x, corner & 2 ? hi.y : lo.y, corner & 1 ? hi.z : lo.z});
                const double c[3] = {v.x, v.y, v.z};
                for (int i = 0; i < 3; ++i) {
                    vmin[i] = std::min(vmin[i], c[i]);
                    vmax[i] = std::max(vmax[i], c[i]);
                }
            }
            std::array<std::int64_t, 3> lo_i, hi_i;
            for (int i = 0; i < 3; ++i) {
                lo_i[i] = std::max<std::int64_t>(0, static_cast<std::int64_t>(std::floor(vmin[i])) - 1);
                hi_i[i] = std::min<std::int64_t>(dims[i] - 1, static_cast<std::int64_t>(std::ceil(vmax[i])) + 1);
                if (hi_i[i] < lo_i[i]) lo_i[i] = hi_i[i] + 1;
            }
            if (lo_i[0] > hi_i[0] || lo_i[1] > hi_i[1] || lo_i[2] > hi_i[2]) continue;
            for (const std::int64_t id : grid->cells_with_material(lo_i, hi_i)) cells.insert(id);
            // A tool posed obliquely to its way (or a way through a block of tissue) makes a tube of more cells than a query on the tick thread may read: refuse instead of holding the tick.
            if (cells.size() > MAX_CELLS) return refuse("WAY_QUERY_TOO_LARGE: the tube holds more than " + std::to_string(MAX_CELLS) + " cells");
        }
    }
    answer.cells = cells.size();

    // Samples of those cells, soft ones deformed, those inside the tube kept.
    std::vector<std::string> stiff_names;
    for (const char* wanted : {"bone", "vessel", "membrane"})
        if (std::find(grid->material_classes().begin(), grid->material_classes().end(), wanted) != grid->material_classes().end()) stiff_names.push_back(wanted);
    const std::uint32_t stiff_classes = grid->classes_mask(stiff_names);
    std::vector<Sample> samples;
    std::vector<Sample> soft_candidates;
    for (const std::int64_t id : cells) {
        const int cls = grid->material_class(id);
        if (cls < 0 || grid->owner(id)) continue;
        const std::uint64_t bits = grid->mask(id);
        if (!bits) continue;
        const bool stiff = ((stiff_classes >> cls) & 1u) != 0;
        const std::uint16_t label = grid->label(id);
        for (std::uint64_t rest = bits; rest; rest &= rest - 1) {
            const Vec3 p = grid->sample_centre(id, __builtin_ctzll(rest));
            Sample s{p, 0., id, label, stiff};
            if (stiff) {
                if (segment_distance(p, tube_from, tube_to) <= tube) samples.push_back(s);
            } else {
                soft_candidates.push_back(s);
            }
        }
    }
    if (const auto* contact = world.find<Contact>())
        for (const auto& m : contact->moved_near({{tube_from, tube_to}}, {tube}))
            for (std::uint64_t rest = grid->mask(m.cell); rest; rest &= rest - 1)
                samples.push_back({grid->posed_sample(m.cell, __builtin_ctzll(rest), m.centre), 0., m.cell, grid->label(m.cell), true});
    answer.phaseMs[0] = ms_since(began);
    const auto t_deform = Steady::now();
    if (request.deformed && !plans.empty() && !soft_candidates.empty()) {
        for (const auto& plan : plans) {
            std::vector<std::size_t> index;
            std::vector<Vec3> rest;
            for (std::size_t i = 0; i < soft_candidates.size(); ++i)
                if (plan.member(*grid, soft_candidates[i].cell)) {
                    index.push_back(i);
                    rest.push_back(soft_candidates[i].p);
                }
            if (rest.empty()) continue;
            const auto moved_points = soft->deformed(plan.region, rest);
            for (std::size_t k = 0; k < index.size(); ++k) soft_candidates[index[k]].p = moved_points[k];
        }
    }
    for (const auto& s : soft_candidates)
        if (segment_distance(s.p, tube_from, tube_to) <= tube) samples.push_back(s);
    answer.softSamples = soft_candidates.size();
    answer.phaseMs[1] = ms_since(t_deform);
    for (auto& s : samples) s.s = dot(s.p - request.start, axis);
    std::sort(samples.begin(), samples.end(), [](const Sample& x, const Sample& y) { return x.s < y.s; });
    answer.samples = samples.size();

    // The sweep, from the outer end toward the tissue.
    const auto t_sweep = Steady::now();
    const auto others = other_tools(world, slot);
    const long n = std::max<long>(1, static_cast<long>(std::ceil(length / request.stepMm)));
    answer.status = WayAnswer::Status::Ok;
    for (long i = 0; i <= n; ++i) {
        const double t = length * static_cast<double>(i) / static_cast<double>(n);
        const Vec3 position = request.start + axis * t;
        const Rows rows = posed(shape, Pose{position, q}, aperture);
        ++answer.steps;
        for (const auto& other : others) {
            const double gap = rows_gap(rows, other.rows);
            answer.minGapMm = std::min(answer.minGapMm, gap);
            if (gap < request.toolMarginMm && answer.clear) {
                answer.clear = false;
                answer.blockKind = "tool";
                answer.name = other.name;
                answer.blockedAtMm = t;
            }
        }
        if (!answer.clear) break;
        double stiff_depth = 0., soft_depth = 0.;
        std::uint16_t stiff_label = 0, soft_label = 0;
        for (const auto& row : rows) {
            if (row.radius <= 0. || segment_distance(position, row.a, row.b) > DISTAL_MM) continue;
            const double sa = dot(row.a - request.start, axis), sb = dot(row.b - request.start, axis);
            const double low = std::min(sa, sb) - row.radius, high = std::max(sa, sb) + row.radius;
            auto it = std::lower_bound(samples.begin(), samples.end(), low, [](const Sample& s, double v) { return s.s < v; });
            for (; it != samples.end() && it->s <= high; ++it) {
                const double depth = row.radius - segment_distance(it->p, row.a, row.b);
                if (it->stiff) {
                    if (depth > stiff_depth) { stiff_depth = depth; stiff_label = it->label; }
                } else if (depth > soft_depth) {
                    soft_depth = depth;
                    soft_label = it->label;
                }
            }
        }
        answer.maxStiffMm = std::max(answer.maxStiffMm, stiff_depth);
        answer.maxSoftMm = std::max(answer.maxSoftMm, soft_depth);
        if (stiff_depth > request.touchMm && answer.firstStiffMm < 0.) { answer.firstStiffMm = t; answer.firstStiffLabel = stiff_label; }
        if (soft_depth > request.touchMm && answer.firstSoftMm < 0.) { answer.firstSoftMm = t; answer.firstSoftLabel = soft_label; }
        if (stiff_depth > request.blockMm) {
            answer.clear = false; answer.blockKind = "stiff"; answer.label = stiff_label; answer.blockedAtMm = t;
        } else if (!request.softYields && soft_depth > request.blockMm) {
            answer.clear = false; answer.blockKind = "soft"; answer.label = soft_label; answer.blockedAtMm = t;
        }
        if (!answer.clear) break;
    }
    answer.phaseMs[2] = ms_since(t_sweep);
    answer.ms = ms_since(began);
    return answer;
}

}  // namespace resectionlab::physics
