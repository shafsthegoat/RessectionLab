// The stroke query (stroke_query.hpp): ``physics_clearance.choose_stroke_reference`` on the live world, operation by operation.
//
// Reading order of the Python it follows: ``choose_stroke`` (settings, rim and mouth, the capsule of the stroke, the first sample in the path
// of each axis), ``_stroke_samples`` (the retained samples, soft cells moved to their deformed position), ``_stroke_limit`` (the sweep of the
// turn and the feed, 0.5 mm at a time, against the other tools and the stiff anatomy), ``other_tools``, ``rows_gap`` and
// ``anatomy_penetration``. The cells near each axis are built when that axis is tried (as ``_StrokeSamples`` does), and the stiff samples of the
// sweep's rows are gathered once for a wider capsule (``_StiffRows``).
#include "stroke_query.hpp"

#include <algorithm>
#include <chrono>
#include <cmath>
#include <limits>
#include <map>
#include <memory>
#include <mutex>
#include <stdexcept>
#include <unordered_map>
#include <unordered_set>

#include "contact.hpp"
#include "grasp.hpp"
#include "grid.hpp"
#include "soft.hpp"

namespace resectionlab::physics {
namespace {

constexpr double STROKE_MM = 20.;
constexpr double MAX_STROKE_TILT_DEG = 15.;
constexpr double ROUTE_PENETRATION_MM = .7;
constexpr double DISTAL_MM = 70.;
constexpr double CELL_MARGIN_MM = 1e-4;
constexpr double STIFF_MARGIN_MM = 1.5;
constexpr double AMBIGUOUS_MM = 1e-9;
constexpr double DECIDING_MM = 1e-6;   // a sample deeper than the limit less this can still decide, a shallower one cannot

using Steady = std::chrono::steady_clock;

// ``_unit``: v / norm(v) when the norm exceeds 1e-12, else v. The norm is NumPy's: a sequential sum of squares.
double seq_norm(Vec3 v) { return std::sqrt(v.x * v.x + v.y * v.y + v.z * v.z); }
Quat py_unit(Quat q) {
    const double n = std::sqrt(q.x * q.x + q.y * q.y + q.z * q.z + q.w * q.w);
    return n > 1e-12 ? Quat{q.x / n, q.y / n, q.z / n, q.w / n} : q;
}
// ``shaft_axis``: the tool's +z of a quaternion.
Vec3 py_shaft_axis(Quat q) {
    q = py_unit(q);
    return {2 * (q.x * q.z + q.w * q.y), 2 * (q.y * q.z - q.w * q.x), 1 - 2 * (q.x * q.x + q.y * q.y)};
}
double dot3(Vec3 a, Vec3 b) { return a.x * b.x + a.y * b.y + a.z * b.z; }
double clip(double v, double lo, double hi) { return std::min(std::max(v, lo), hi); }
double to_degrees(double radians) { return radians * (180.0 / 3.14159265358979323846); }
double to_radians(double degrees) { return degrees * (3.14159265358979323846 / 180.0); }

double number(const NumericMap& map, const char* key) {
    for (const auto& [k, v] : map)
        if (k == key) return v;
    throw std::out_of_range(std::string("STROKE_QUERY: missing number ") + key);
}
const double* find_number(const NumericMap& map, const char* key) {
    for (const auto& [k, v] : map)
        if (k == key) return &v;
    return nullptr;
}

std::string words(std::string text) {
    std::replace(text.begin(), text.end(), '_', ' ');
    return text;
}

using Rows = std::vector<std::array<double, 7>>;

Rows rows_of(const std::vector<Capsule>& parts) {
    Rows rows;
    rows.reserve(parts.size());
    for (const auto& c : parts) rows.push_back({c.a.x, c.a.y, c.a.z, c.b.x, c.b.y, c.b.z, c.radius});
    return rows;
}

// ``rows_gap``: the smallest surface to surface gap of two capsule sets (infinity when either is empty).
double rows_gap(const Rows& a, const Rows& b) {
    if (a.empty() || b.empty()) return std::numeric_limits<double>::infinity();
    double best = std::numeric_limits<double>::infinity();
    for (const auto& r : a)
        for (const auto& s : b) {
            const Vec3 p0{r[0], r[1], r[2]}, p1{r[3], r[4], r[5]}, q0{s[0], s[1], s[2]}, q1{s[3], s[4], s[5]};
            const Vec3 d1 = p1 - p0, d2 = q1 - q0, rr = p0 - q0;
            const double aa = dot3(d1, d1), ee = dot3(d2, d2), f = dot3(d2, rr), c = dot3(d1, rr), bb = dot3(d1, d2);
            const double den = aa * ee - bb * bb;
            const double safe_aa = aa > 1e-12 ? aa : 1., safe_ee = ee > 1e-12 ? ee : 1., safe_den = den > 1e-12 ? den : 1.;
            double u = den > 1e-12 ? clip((bb * f - c * ee) / safe_den, 0., 1.) : 0.;
            double t = ee > 1e-12 ? (bb * u + f) / safe_ee : 0.;
            t = clip(t, 0., 1.);
            u = aa > 1e-12 ? clip((bb * t - c) / safe_aa, 0., 1.) : 0.;
            t = ee > 1e-12 ? clip((bb * u + f) / safe_ee, 0., 1.) : 0.;
            const Vec3 d = (p0 + d1 * u) - (q0 + d2 * t);
            const double gap = seq_norm(d) - r[6] - s[6];
            best = std::min(best, gap);
        }
    return best;
}

struct Other {
    std::string name;
    Rows rows;
};

// ``other_tools``: the other hand's tool when it is in the field, then every placed instrument that is not the asking hand's own.
std::vector<Other> other_tools(const World& world, int slot) {
    std::vector<Other> found;
    const int mate = slot == RIGHT ? LEFT : RIGHT;
    const auto& other = world.hands().hand.at(mate);
    if (other.inserted)
        found.push_back({std::string(slot_name(mate)) + " instrument (" + words(other.instrument) + ")", rows_of(world.posed_tool(mate))});
    if (const auto* grasp = world.find<Grasp>())
        for (const auto& tool : grasp->placed()) {
            if (tool.owner == slot && tool.attached) continue;
            if (tool.owner == mate && tool.attached) continue;
            const auto* entry = world.scene().instrument(tool.instrument);
            if (!entry) throw std::out_of_range("STROKE_QUERY: placed instrument");
            found.push_back({std::string(slot_name(tool.owner)) + " " + words(tool.instrument) + " left in the field",
                             rows_of(posed(entry->shape, tool.pose, tool.aperture))});
        }
    return found;
}

// numpy.linspace(start, stop, num)[1:] (endpoint included), operation by operation.
std::vector<double> linspace_tail(double start, double stop, long num) {
    std::vector<double> y(static_cast<std::size_t>(num));
    const long div = num - 1;
    const double delta = stop - start;
    for (long i = 0; i < num; ++i) {
        const double index = static_cast<double>(i);
        if (div > 0) {
            const double step = delta / static_cast<double>(div);
            y[i] = step == 0. ? (index / static_cast<double>(div)) * delta : index * step;
        } else {
            y[i] = index * delta;
        }
        y[i] += start;
    }
    if (num > 1) y.back() = stop;
    y.erase(y.begin());
    return y;
}

// The stiff cells of the scene by block of BLOCK voxels a side, found when first asked for and remembered for the current scene (keyed by
// its digest): a function of the scene's labels alone, so it holds no state of the world. Only the tick thread of a world asks (an
// unpaced runner's caller thread otherwise), and the lock covers the odd second thread.
constexpr std::int64_t BLOCK = 8;

class StiffBlocks {
public:
    // A concurrent query keeps its own reference across an eviction.
    static std::shared_ptr<StiffBlocks> of(const Scene& scene, std::uint32_t classes) {
        static std::mutex guard;
        static std::string digest;
        static std::shared_ptr<StiffBlocks> current;
        std::lock_guard<std::mutex> lock(guard);
        if (!current || digest != scene.digest() || classes != current->classes_) {
            auto replacement = std::shared_ptr<StiffBlocks>(new StiffBlocks(scene, classes));
            digest = scene.digest();
            current = std::move(replacement);
        }
        return current;
    }

    // The stiff cells of block (bi, bj, bk).
    const std::vector<std::int64_t>& cells(const Scene& scene, const MaterialGrid& grid_, std::int64_t bi, std::int64_t bj, std::int64_t bk) {
        std::lock_guard<std::mutex> lock(mu_);
        const std::int64_t key = (bi * nb_[1] + bj) * nb_[2] + bk;
        auto found = blocks_.find(key);
        if (found != blocks_.end()) return found->second;
        std::vector<std::int64_t> out;
        const auto& shape = scene.shape();
        for (std::int64_t i = bi * BLOCK; i < std::min(shape[0], (bi + 1) * BLOCK); ++i)
            for (std::int64_t j = bj * BLOCK; j < std::min(shape[1], (bj + 1) * BLOCK); ++j)
                for (std::int64_t k = bk * BLOCK; k < std::min(shape[2], (bk + 1) * BLOCK); ++k) {
                    const std::int64_t cell = grid_.cell_of(i, j, k);
                    const int cls = grid_.material_class(cell);
                    if (cls >= 0 && ((classes_ >> cls) & 1u)) out.push_back(cell);
                }
        return blocks_.emplace(key, std::move(out)).first->second;
    }
    std::array<std::int64_t, 3> blocks() const { return nb_; }

private:
    explicit StiffBlocks(const Scene& scene, std::uint32_t classes) : classes_(classes) {
        for (int i = 0; i < 3; ++i) nb_[i] = (scene.shape()[i] + BLOCK - 1) / BLOCK;
    }
    std::uint32_t classes_;
    std::array<std::int64_t, 3> nb_{};
    std::mutex mu_;
    std::unordered_map<std::int64_t, std::vector<std::int64_t>> blocks_;
};

// The stiff samples of the sweep's rows, gathered once per row for a capsule STIFF_MARGIN_MM wider (``_StiffRows``).
class StiffRows {
public:
    StiffRows(const World& world, const MaterialGrid* grid) : scene_(world.scene()), grid_(grid), contact_(world.find<Contact>()) {
        if (!grid_) return;
        std::vector<std::string> names;
        for (const char* wanted : {"bone", "vessel", "membrane"})
            if (std::find(grid_->material_classes().begin(), grid_->material_classes().end(), wanted) != grid_->material_classes().end())
                names.push_back(wanted);
        classes_ = grid_->classes_mask(names);
        cell_ = std::max(std::max(scene_.spacing().x, scene_.spacing().y), scene_.spacing().z);
    }

    std::uint64_t gathers = 0;
    double gatherMs = 0.;
    bool ambiguous = false;

    // ``anatomy_penetration(rows, tip) > ROUTE_PENETRATION_MM`` for the rows of one step. Only a sample within ``radius - ROUTE_PENETRATION_MM`` of a
    // row's segment can decide it (the penetration is the radius less that distance), so a row no thicker than the limit never can, and
    // the samples kept for a row are those that can for any row near it.
    bool exceeds(const Rows& rows, Vec3 tip) {
        if (!grid_) return false;
        double worst = 0.;
        for (std::size_t k = 0; k < rows.size(); ++k) {
            const auto& row = rows[k];
            const double radius = row[6];
            const Vec3 a{row[0], row[1], row[2]}, b{row[3], row[4], row[5]};
            if (radius <= ROUTE_PENETRATION_MM - DECIDING_MM || seq_norm(a - tip) > DISTAL_MM) continue;
            auto& held = held_[k];
            const double moved = held.valid ? std::max(seq_norm(a - held.a), seq_norm(b - held.b)) : 0.;
            if (!held.valid || radius > held.radius || moved > STIFF_MARGIN_MM - 1e-3) {
                held.valid = true;
                held.a = a;
                held.b = b;
                held.radius = radius;
                gather(held, a, b, radius);
            }
            const double bound = radius - ROUTE_PENETRATION_MM + std::max(moved, 0.) + DECIDING_MM;
            const Vec3 ab = b - a;
            const double span = dot3(ab, ab);
            for (const auto& sample : held.samples) {
                if (sample.near > bound) break;
                const Vec3& c = sample.centre;
                const double t = span < 1e-12 ? 0. : clip(dot3(c - a, ab) / span, 0., 1.);
                const double pen = radius - seq_norm(c - (a + ab * t));
                worst = std::max(worst, pen);
            }
            if (worst > ROUTE_PENETRATION_MM + AMBIGUOUS_MM) return true;
        }
        if (std::fabs(worst - ROUTE_PENETRATION_MM) <= AMBIGUOUS_MM) ambiguous = true;
        return worst > ROUTE_PENETRATION_MM;
    }

private:
    struct Sample {
        double near;    // its distance from the segment the row was gathered on
        Vec3 centre;
    };
    struct Held {
        bool valid = false;
        Vec3 a, b;
        double radius = 0.;
        std::vector<Sample> samples;   // ascending ``near``
    };

    // The stiff samples that can lie within ``radius`` of the segment: every stiff cell of the index box of the capsule that is near it, tested by
    // the cell's class (the scene's labels) before its mask is read, so a box of mostly soft cells costs an array read per cell, not a lookup.
    void gather(Held& held, Vec3 a, Vec3 b, double radius) {
        ++gathers;
        const auto began = Steady::now();
        held.samples.clear();
        const auto& scene = scene_;
        const double reach = radius - ROUTE_PENETRATION_MM + STIFF_MARGIN_MM + 2e-3;
        const Vec3 ab = b - a;
        const double span = dot3(ab, ab);
        const double cell_reach = reach + 2. * cell_;
        // The blocks near the segment, then the cells of each that are.
        const Vec3 lo{std::min(a.x, b.x) - cell_reach, std::min(a.y, b.y) - cell_reach, std::min(a.z, b.z) - cell_reach};
        const Vec3 hi{std::max(a.x, b.x) + cell_reach, std::max(a.y, b.y) + cell_reach, std::max(a.z, b.z) + cell_reach};
        std::array<double, 3> vmin{1e300, 1e300, 1e300}, vmax{-1e300, -1e300, -1e300};
        for (int corner = 0; corner < 8; ++corner) {
            const Vec3 v = scene.to_voxel({corner & 4 ? hi.x : lo.x, corner & 2 ? hi.y : lo.y, corner & 1 ? hi.z : lo.z});
            const double c[3] = {v.x, v.y, v.z};
            for (int i = 0; i < 3; ++i) {
                vmin[i] = std::min(vmin[i], c[i]);
                vmax[i] = std::max(vmax[i], c[i]);
            }
        }
        const auto blocks = StiffBlocks::of(scene, classes_);
        const auto nb = blocks->blocks();
        std::int64_t from[3], to[3];
        for (int i = 0; i < 3; ++i) {
            from[i] = std::max<std::int64_t>(0, static_cast<std::int64_t>(std::floor(vmin[i] - 1)) / BLOCK);
            to[i] = std::min<std::int64_t>(nb[i] - 1, std::max<std::int64_t>(0, static_cast<std::int64_t>(std::ceil(vmax[i] + 1))) / BLOCK);
        }
        const double block_reach = cell_reach + .87 * static_cast<double>(BLOCK) * cell_ * 1.01;   // half a block's diagonal
        for (std::int64_t bi = from[0]; bi <= to[0]; ++bi)
            for (std::int64_t bj = from[1]; bj <= to[1]; ++bj)
                for (std::int64_t bk = from[2]; bk <= to[2]; ++bk) {
                    const Vec3 middle = scene.to_ras({(bi + .5) * BLOCK - .5, (bj + .5) * BLOCK - .5, (bk + .5) * BLOCK - .5});
                    const double tm = span < 1e-12 ? 0. : clip(dot3(middle - a, ab) / span, 0., 1.);
                    if (seq_norm(middle - (a + ab * tm)) > block_reach) continue;
                    for (const std::int64_t cell : blocks->cells(scene, *grid_, bi, bj, bk)) {
                        const auto ijk = grid_->index(cell);
                        const Vec3 centre = scene.to_ras({double(ijk[0]), double(ijk[1]), double(ijk[2])});
                        const double t = span < 1e-12 ? 0. : clip(dot3(centre - a, ab) / span, 0., 1.);
                        if (seq_norm(centre - (a + ab * t)) > cell_reach) continue;
                        const std::uint64_t bits = grid_->mask(cell);
                        if (!bits || grid_->owner(cell)) continue;   // a displaced flap's resting samples are not in the opening
                        for (std::uint64_t rest = bits; rest; rest &= rest - 1) {
                            const Vec3 c = grid_->sample_centre(cell, __builtin_ctzll(rest));
                            const double u = span < 1e-12 ? 0. : clip(dot3(c - a, ab) / span, 0., 1.);
                            const double near = seq_norm(c - (a + ab * u));
                            if (near <= reach) held.samples.push_back({near, c});
                        }
                    }
                }
        if (contact_)
            for (const auto& m : contact_->moved_near({{a, b}}, {reach}))
                for (std::uint64_t rest = grid_->mask(m.cell); rest; rest &= rest - 1) {
                    const Vec3 c = grid_->posed_sample(m.cell, __builtin_ctzll(rest), m.centre);
                    const double u = span < 1e-12 ? 0. : clip(dot3(c - a, ab) / span, 0., 1.);
                    const double near = seq_norm(c - (a + ab * u));
                    if (near <= reach) held.samples.push_back({near, c});
                }
        std::sort(held.samples.begin(), held.samples.end(), [](const Sample& x, const Sample& y) { return x.near < y.near; });
        gatherMs += std::chrono::duration<double, std::milli>(Steady::now() - began).count();
    }

    const Scene& scene_;
    const MaterialGrid* grid_;
    const Contact* contact_;       // its moved bodies are stiff where they are posed
    std::uint32_t classes_ = 0;
    double cell_ = 1.;
    std::map<std::size_t, Held> held_;
};

struct StrokeTube {
    Vec3 start, end;
    double inner = 0., outer = 0.;
    double length = 0.;
};

struct Sweep {
    double end = 0.;
    bool blocked = false;
    std::string why;
};

// ``_stroke_limit``: the last clear depth and the limiting obstacle.
Sweep stroke_limit(const World& world, int slot, const StrokeTube& tube, const ToolShape& shape, double aperture, Vec3 p, Quat q, Vec3 axis,
                   Quat quaternion, const std::vector<Other>& others, double distance, StiffRows& stiff, std::uint64_t& steps) {
    const double angle = to_degrees(std::acos(clip(dot3(py_shaft_axis(q), axis), -1., 1.)));
    Pose start{p, q};
    const double turn = std::min(distance, angle * 5. / 30.);
    double end = 0.;
    const auto turn_steps = linspace_tail(0., turn, static_cast<long>(std::ceil(angle / .5)) + 1);
    const auto feed_steps = linspace_tail(turn, distance, static_cast<long>(std::ceil((distance - turn) / .5)) + 1);
    std::vector<double> depths(turn_steps);
    depths.insert(depths.end(), feed_steps.begin(), feed_steps.end());
    for (const double depth : depths) {
        ++steps;
        const double t = turn != 0. ? std::min(1., depth / turn) : 1.;
        const Vec3 position = p + axis * depth;
        const Quat blended{q.x + (quaternion.x - q.x) * t, q.y + (quaternion.y - q.y) * t, q.z + (quaternion.z - q.z) * t,
                           q.w + (quaternion.w - q.w) * t};
        const Pose pose{position, py_unit(blended)};
        Rows rows = rows_of(swept(shape, start, pose, aperture, aperture));
        // The capsule cover of an ultrasonic working end omits most of the open tube: include its full length, capped at both ends.
        const Vec3 mid = p + axis * ((end + depth) / 2.);
        const Quat sum{start.quaternion.x + pose.quaternion.x, start.quaternion.y + pose.quaternion.y,
                       start.quaternion.z + pose.quaternion.z, start.quaternion.w + pose.quaternion.w};
        const Vec3 direction = py_shaft_axis(py_unit(sum));
        const double allowance = (depth - end) / 2. + (depth <= turn ? tube.length * to_radians(.25) : 0.);
        const Vec3 tail = mid - direction * tube.length;
        rows.push_back({tail.x, tail.y, tail.z, mid.x, mid.y, mid.z, tube.outer + allowance});
        for (const auto& other : others)
            if (rows_gap(rows, other.rows) <= 0.) return {end, true, "the stroke is blocked by the " + other.name};
        if (stiff.exceeds(rows, p)) return {end, true, "the shaft meets bone, a vessel or a membrane"};
        start = pose;
        end = depth;
    }
    (void)world;
    (void)slot;
    return {end, false, {}};
}

// The retained samples of the capsule around the stroke (``_stroke_samples``: the samples whose centres lie inside the capsule of radius
// ``R`` about the shaft, of cells with a class and without an owner, soft ones moved to their deformed position), found per axis: a cell is
// looked at when the cylinder of the axis (the tube's outer radius from ``-tol`` along it, widened by the cell's reach and, for a soft cell,
// by the largest nodal displacement of its region) reaches it, and is remembered for the axes that follow. A sample that is not in the path
// of the axis asked about never enters its reductions, so they are those of the whole capsule. The first axis usually answers.
class Samples {
public:
    Samples(const World& world, const MaterialGrid& grid, const Soft* soft, Vec3 tip, Vec3 shaft, double radius, double outer, double tol)
        : scene_(world.scene()), grid_(grid), soft_(soft), tip_(tip), outer_(outer), tol_(tol) {
        // The reference reads ``maxDisplacementMm`` of the restored world's last report, which is 0: the capsule is not widened by it.
        const double pad = 0.;
        const double span = STROKE_MM + radius;
        capsule_ = {tip, tip + shaft * span, radius + pad + span * std::sin(to_radians(MAX_STROKE_TILT_DEG))};
        capsule_d_ = capsule_.b - capsule_.a;
        capsule_dd_ = dot3(capsule_d_, capsule_d_);
        length_ = span + capsule_.radius;
        for (int i = 0; i < GRID_SAMPLES; ++i) {
            const Vec3 o = grid.sample_centre(0, i);
            offsets_[i] = o;
        }
        for (int i = 0; i < GRID_SAMPLES; ++i) delta_[i] = offsets_[i] - offsets_[0];
        // A cell's samples are tested from the middle of their extent, so that every one lies within ``reach_`` of it.
        Vec3 low = delta_[0], high = delta_[0];
        for (const auto& d : delta_) {
            low = {std::min(low.x, d.x), std::min(low.y, d.y), std::min(low.z, d.z)};
            high = {std::max(high.x, d.x), std::max(high.y, d.y), std::max(high.z, d.z)};
        }
        mid_ = {.5 * (low.x + high.x), .5 * (low.y + high.y), .5 * (low.z + high.z)};
        for (const auto& d : delta_) reach_ = std::max(reach_, seq_norm(d - mid_) * (1. + 1e-9) + 1e-9);
        const auto& classes = grid.material_classes();
        for (std::size_t i = 0; i < classes.size(); ++i)
            if (classes[i] == "vessel") vessel_mask_ |= std::uint64_t(1) << i;
        last_class_vessel_ = !classes.empty() && classes.back() == "vessel";   // Python's classes[-1] for a cell without a class
        for (const auto& entry : scene_.label_table()) {
            const auto* r = find_number(entry.properties, "fragmentationRelativeRate");
            if (r && *r > 0.) fragmenting_.insert(entry.label);
        }
        if (soft) {
            const auto& shape = scene_.shape();
            for (std::size_t r = 0; r < soft->region_count(); ++r) {
                const auto& input = soft->region_input(static_cast<int>(r));
                const auto active = soft->active(static_cast<int>(r));
                if (active.empty()) continue;
                Plan plan;
                plan.region = static_cast<int>(r);
                plan.labels = input.labels;
                plan.size = input.cellsPerElement;
                plan.element = {(shape[0] + plan.size - 1) / plan.size, (shape[1] + plan.size - 1) / plan.size,
                                (shape[2] + plan.size - 1) / plan.size};
                plan.active.insert(active.begin(), active.end());
                // A deformed point of an element moves by a convex combination of the displacements of its pieces' nodes (``Soft::deformed``).
                const auto& field = soft->field(static_cast<int>(r));
                double biggest = 0.;
                for (const auto& piece : soft->pieces(static_cast<int>(r))) {
                    double most = 0.;
                    for (const auto node : piece.nodes) {
                        const std::size_t n = static_cast<std::size_t>(node);
                        most = std::max(most, seq_norm({field.at(3 * n), field.at(3 * n + 1), field.at(3 * n + 2)}));
                    }
                    auto& slot = plan.bound[piece.gid];
                    slot = std::max(slot, most);
                    biggest = std::max(biggest, most);
                }
                moved_ += biggest;
                plans_.push_back(std::move(plan));
            }
            if (!plans_.empty()) moved_ += 1e-6;
        }
    }

    std::size_t cells() const { return slots_.size(); }
    std::uint64_t built() const { return built_; }
    std::uint64_t points() const { return points_.size(); }

    // The first sample in the path of ``axis`` (distance past the face, vein depth) as ``choose_stroke_reference``'s loop reads them.
    struct Reach {
        bool anyFragment = false;
        double nearestFragment = std::numeric_limits<double>::infinity();   // min of z - reach over the fragmentable samples
        bool anyVein = false;
        double nearestVein = std::numeric_limits<double>::infinity();      // min z over the vessel samples
    };

    Reach reach(Vec3 axis, double tilt, double rim, double mouth, double inner) {
        // After a few axes the cone of them all is what is being asked: register the capsule's cells once and test them by array.
        if (++asked_ == 3 && !all_) enumerate_capsule();
        const auto need = all_ ? scan(axis) : enumerate(axis);
        const double aligned = tilt * 5. / 30.;
        Reach out;
        for (const std::size_t i : need) {
            const Cell& cell = slots_[i];
            for (std::int32_t k = 0; k < cell.count; ++k) {
                const Vec3 p = points_[static_cast<std::size_t>(cell.start + k)];
                // numpy.einsum('ij,j->i'): the second product plus (the third fused with the first).
                const double z = p.y * axis.y + std::fma(p.z, axis.z, p.x * axis.x);
                const double dx = p.x - z * axis.x, dy = p.y - z * axis.y, dz = p.z - z * axis.z;
                const double radial = std::sqrt(dx * dx + dy * dy + dz * dz);
                if (!(z >= -tol_ && radial <= outer_)) continue;
                if (cell.fragment && z >= aligned - tol_) {
                    out.anyFragment = true;
                    out.nearestFragment = std::min(out.nearestFragment, z - (radial < inner ? mouth : rim));
                }
                if (cell.vessel) {
                    out.anyVein = true;
                    out.nearestVein = std::min(out.nearestVein, z);
                }
            }
        }
        return out;
    }

private:
    struct Plan {
        int region = 0;
        std::vector<std::uint16_t> labels;
        std::int64_t size = 1;
        std::array<std::int64_t, 3> element{};
        std::unordered_set<std::int64_t> active;
        std::unordered_map<std::int64_t, double> bound;   // per element: the largest nodal displacement of its pieces
    };
    struct Cell {
        std::int64_t id = 0;
        Vec3 centre0, relative;
        double squared = 0., slack = 0.;
        std::uint64_t bits = 0;
        std::int32_t start = 0, count = 0;
        bool soft = false, vessel = false, fragment = false, built = false;
    };

    bool contains(Vec3 p) const {
        const Vec3 ap = p - capsule_.a;
        double t = capsule_dd_ > 0. ? dot3(ap, capsule_d_) / capsule_dd_ : 0.;
        t = std::min(1., std::max(0., t));
        const Vec3 q = p - (capsule_.a + t * capsule_d_);
        return dot3(q, q) <= capsule_.radius * capsule_.radius;
    }

    // The cells whose samples can lie in the path of ``axis``, registered (their samples built) when first reached.
    std::vector<std::size_t> enumerate(Vec3 axis) {
        std::vector<std::size_t> need;
        const double widest = reach_ + moved_ + CELL_MARGIN_MM;
        const double radius = outer_ + widest + CELL_MARGIN_MM;
        const Vec3 from = tip_ - axis * (tol_ + widest + 1e-3), to = tip_ + axis * length_;
        const Vec3 ab = to - from;
        const double span = dot3(ab, ab), total = std::sqrt(span);
        const long pieces = std::max<long>(1, static_cast<long>(std::ceil(total / 8.)));
        const auto& shape = scene_.shape();
        const double box = radius + reach_ + 1.;
        for (long piece = 0; piece < pieces; ++piece) {
            const double t0 = static_cast<double>(piece) / pieces, t1 = static_cast<double>(piece + 1) / pieces;
            const Vec3 pa = from + ab * t0, pb = from + ab * t1;
            const Vec3 lo{std::min(pa.x, pb.x) - box, std::min(pa.y, pb.y) - box, std::min(pa.z, pb.z) - box};
            const Vec3 hi{std::max(pa.x, pb.x) + box, std::max(pa.y, pb.y) + box, std::max(pa.z, pb.z) + box};
            std::array<double, 3> vmin{1e300, 1e300, 1e300}, vmax{-1e300, -1e300, -1e300};
            for (int corner = 0; corner < 8; ++corner) {
                const Vec3 v = scene_.to_voxel({corner & 4 ? hi.x : lo.x, corner & 2 ? hi.y : lo.y, corner & 1 ? hi.z : lo.z});
                const double c[3] = {v.x, v.y, v.z};
                for (int i = 0; i < 3; ++i) {
                    vmin[i] = std::min(vmin[i], c[i]);
                    vmax[i] = std::max(vmax[i], c[i]);
                }
            }
            std::int64_t lo_i[3], hi_i[3];
            for (int i = 0; i < 3; ++i) {
                lo_i[i] = std::max<std::int64_t>(0, static_cast<std::int64_t>(std::ceil(vmin[i] - 1.)));
                hi_i[i] = std::min<std::int64_t>(shape[i] - 1, static_cast<std::int64_t>(std::floor(vmax[i] + 1.)));
            }
            for (std::int64_t i = lo_i[0]; i <= hi_i[0]; ++i)
                for (std::int64_t j = lo_i[1]; j <= hi_i[1]; ++j)
                    for (std::int64_t k = lo_i[2]; k <= hi_i[2]; ++k) {
                        const std::int64_t id = grid_.cell_of(i, j, k);
                        const Vec3 centre0 = grid_.sample_centre(id, 0);
                        const Vec3 centre = centre0 + mid_;
                        const Vec3 relative = centre - tip_;
                        const double along = dot3(relative, axis);
                        const double squared = dot3(relative, relative);
                        const double lenient = (outer_ + widest + CELL_MARGIN_MM) * (outer_ + widest + CELL_MARGIN_MM);
                        if (!(along >= -tol_ - widest - CELL_MARGIN_MM && squared - along * along <= lenient)) continue;
                        // Each cell belongs to the piece its projection falls in.
                        const double t = span < 1e-12 ? 0. : clip(dot3(centre - from, ab) / span, 0., 1.);
                        if (!(t >= t0 && (t < t1 || piece + 1 == pieces))) continue;
                        auto found = index_.find(id);
                        if (found == index_.end()) {
                            // Not yet seen: the cell's own reach decides before its samples are looked at.
                            const double bound = plans_.empty() ? -1. : soft_bound(id);
                            const double own = reach_ + (bound >= 0. ? bound : 0.);
                            const double narrow = (outer_ + own + CELL_MARGIN_MM) * (outer_ + own + CELL_MARGIN_MM);
                            if (!(along >= -tol_ - own - CELL_MARGIN_MM && squared - along * along <= narrow)) continue;
                        }
                        std::size_t slot = found == index_.end() ? register_cell(id, centre0, relative, squared) : found->second;
                        const Cell& cell = slots_[slot];
                        if (cell.bits == 0) continue;   // no sample inside the capsule, or no class
                        const double wide = (outer_ + cell.slack + CELL_MARGIN_MM) * (outer_ + cell.slack + CELL_MARGIN_MM);
                        if (along >= -tol_ - cell.slack - CELL_MARGIN_MM && squared - along * along <= wide) {
                            build(slot);
                            need.push_back(slot);
                        }
                    }
        }
        return need;
    }

    // Every cell of the capsule, registered (the cells a later axis can reach lie in it).
    void enumerate_capsule() {
        const auto& shape = scene_.shape();
        const Vec3 ab = capsule_d_;
        const double total = std::sqrt(capsule_dd_);
        const long pieces = std::max<long>(1, static_cast<long>(std::ceil(total / 8.)));
        const double box = capsule_.radius + reach_ + 1.;
        for (long piece = 0; piece < pieces; ++piece) {
            const double t0 = static_cast<double>(piece) / pieces, t1 = static_cast<double>(piece + 1) / pieces;
            const Vec3 pa = capsule_.a + ab * t0, pb = capsule_.a + ab * t1;
            const Vec3 lo{std::min(pa.x, pb.x) - box, std::min(pa.y, pb.y) - box, std::min(pa.z, pb.z) - box};
            const Vec3 hi{std::max(pa.x, pb.x) + box, std::max(pa.y, pb.y) + box, std::max(pa.z, pb.z) + box};
            std::array<double, 3> vmin{1e300, 1e300, 1e300}, vmax{-1e300, -1e300, -1e300};
            for (int corner = 0; corner < 8; ++corner) {
                const Vec3 v = scene_.to_voxel({corner & 4 ? hi.x : lo.x, corner & 2 ? hi.y : lo.y, corner & 1 ? hi.z : lo.z});
                const double c[3] = {v.x, v.y, v.z};
                for (int i = 0; i < 3; ++i) {
                    vmin[i] = std::min(vmin[i], c[i]);
                    vmax[i] = std::max(vmax[i], c[i]);
                }
            }
            std::int64_t lo_i[3], hi_i[3];
            for (int i = 0; i < 3; ++i) {
                lo_i[i] = std::max<std::int64_t>(0, static_cast<std::int64_t>(std::ceil(vmin[i] - 1.)));
                hi_i[i] = std::min<std::int64_t>(shape[i] - 1, static_cast<std::int64_t>(std::floor(vmax[i] + 1.)));
            }
            for (std::int64_t i = lo_i[0]; i <= hi_i[0]; ++i)
                for (std::int64_t j = lo_i[1]; j <= hi_i[1]; ++j)
                    for (std::int64_t k = lo_i[2]; k <= hi_i[2]; ++k) {
                        const std::int64_t id = grid_.cell_of(i, j, k);
                        if (index_.count(id)) continue;
                        const Vec3 centre0 = grid_.sample_centre(id, 0);
                        const Vec3 centre = centre0 + mid_;
                        // A cell whose centre is farther than the capsule's radius and the cell's reach has no sample inside.
                        const Vec3 ap = centre - capsule_.a;
                        double t = capsule_dd_ > 0. ? dot3(ap, capsule_d_) / capsule_dd_ : 0.;
                        t = std::min(1., std::max(0., t));
                        const Vec3 q = centre - (capsule_.a + t * capsule_d_);
                        const double far = capsule_.radius + reach_ + 1e-6;
                        if (dot3(q, q) > far * far) continue;
                        const Vec3 relative = centre - tip_;
                        register_cell(id, centre0, relative, dot3(relative, relative));
                    }
        }
        all_ = true;
    }

    std::vector<std::size_t> scan(Vec3 axis) {
        std::vector<std::size_t> need;
        for (std::size_t i = 0; i < slots_.size(); ++i) {
            const Cell& cell = slots_[i];
            if (cell.bits == 0) continue;
            const double along = dot3(cell.relative, axis);
            const double wide = (outer_ + cell.slack + CELL_MARGIN_MM) * (outer_ + cell.slack + CELL_MARGIN_MM);
            if (along >= -tol_ - cell.slack - CELL_MARGIN_MM && cell.squared - along * along <= wide) {
                build(i);
                need.push_back(i);
            }
        }
        return need;
    }

    // The most a point of the cell can move when the cell is soft (the sum over the regions that hold it), else a negative number.
    double soft_bound(std::int64_t id) const {
        double bound = -1.;
        for (const auto& plan : plans_) {
            if (!std::binary_search(plan.labels.begin(), plan.labels.end(), grid_.label(id))) continue;
            const auto ijk = grid_.index(id);
            const std::int64_t gid = ((ijk[0] / plan.size) * plan.element[1] + ijk[1] / plan.size) * plan.element[2] + ijk[2] / plan.size;
            if (!plan.active.count(gid)) continue;
            const auto found = plan.bound.find(gid);
            bound = std::max(bound, 0.) + (found == plan.bound.end() ? 0. : found->second);
        }
        return bound < 0. ? bound : bound + 1e-6;
    }

    std::size_t register_cell(std::int64_t id, Vec3 centre0, Vec3 relative, double squared) {
        Cell cell;
        cell.id = id;
        cell.centre0 = centre0;
        cell.relative = relative;
        cell.squared = squared;
        cell.slack = reach_;
        const int cls = grid_.material_class(id);
        std::uint64_t mask = cls < 0 ? 0 : grid_.mask(id);
        for (std::uint64_t rest = mask; rest; rest &= rest - 1) {
            const int sub = __builtin_ctzll(rest);
            if (contains(grid_.sample_centre(id, sub))) cell.bits |= std::uint64_t(1) << sub;
        }
        if (cell.bits && grid_.owner(id)) cell.bits = 0;   // a displaced flap's resting samples are not in the opening
        if (cell.bits) {
            cell.vessel = cls >= 0 ? ((vessel_mask_ >> cls) & 1u) != 0 : last_class_vessel_;
            cell.fragment = fragmenting_.count(grid_.label(id)) != 0;
            const double bound = soft_bound(id);
            if (bound >= 0.) {
                cell.soft = true;
                cell.slack = reach_ + bound;
            }
        }
        slots_.push_back(cell);
        index_[id] = slots_.size() - 1;
        return slots_.size() - 1;
    }

    // The cell's samples in the path-relative frame: the rest centre plus the offset, soft ones deformed, then minus the tip.
    void build(std::size_t slot) {
        Cell& cell = slots_[slot];
        if (cell.built) return;
        cell.built = true;
        cell.start = static_cast<std::int32_t>(points_.size());
        ++built_;
        std::vector<Vec3> rest;
        for (std::uint64_t bits = cell.bits; bits; bits &= bits - 1) {
            const Vec3 d = delta_[__builtin_ctzll(bits)];
            rest.push_back({cell.centre0.x + d.x, cell.centre0.y + d.y, cell.centre0.z + d.z});
        }
        for (const auto& plan : plans_) {
            if (!cell.soft || !member(plan, cell.id)) continue;
            rest = soft_->deformed(plan.region, rest);
        }
        for (const Vec3& p : rest) points_.push_back(p - tip_);
        cell.count = static_cast<std::int32_t>(rest.size());
    }

    bool member(const Plan& plan, std::int64_t id) const {
        if (!std::binary_search(plan.labels.begin(), plan.labels.end(), grid_.label(id))) return false;
        const auto ijk = grid_.index(id);
        const std::int64_t gid = ((ijk[0] / plan.size) * plan.element[1] + ijk[1] / plan.size) * plan.element[2] + ijk[2] / plan.size;
        return plan.active.count(gid) != 0;
    }

    const Scene& scene_;
    const MaterialGrid& grid_;
    const Soft* soft_;
    Vec3 tip_;
    double outer_, tol_, reach_ = 0., moved_ = 0., length_ = 0.;
    Capsule capsule_;
    Vec3 capsule_d_;
    double capsule_dd_ = 0.;
    std::array<Vec3, GRID_SAMPLES> offsets_, delta_;
    Vec3 mid_;
    std::uint64_t vessel_mask_ = 0;
    bool last_class_vessel_ = false;
    std::unordered_set<std::uint16_t> fragmenting_;
    std::vector<Plan> plans_;
    std::vector<Cell> slots_;
    std::unordered_map<std::int64_t, std::size_t> index_;
    std::vector<Vec3> points_;
    std::uint64_t built_ = 0;
    int asked_ = 0;
    bool all_ = false;
};

}  // namespace

StrokeAnswer stroke_query(const World& world, const StrokeRequest& request) {
    const auto began = Steady::now();
    StrokeAnswer answer;
    const double* stiff_timer = nullptr;
    const auto finish = [&](StrokeAnswer::Status status, std::string reason = {}) {
        answer.status = status;
        answer.reason = std::move(reason);
        answer.ms = std::chrono::duration<double, std::milli>(Steady::now() - began).count();
        if (stiff_timer) answer.phaseMs[4] = *stiff_timer;
        return answer;
    };
    const int slot = request.slot;
    const auto& hand = world.hands().hand.at(slot);
    const Pose tool = world.tool_pose(slot);
    answer.position = tool.position;
    answer.quaternion = tool.quaternion;
    answer.instrument = hand.instrument;
    const auto& scene = world.scene();
    if (!hand.inserted) return finish(StrokeAnswer::Status::Refused, "the instrument is withdrawn. Bring it to the working point first (F)");
    const auto& shape = world.tool_shape(slot);
    const auto* grid = world.find<MaterialGrid>();
    if (!shape.flatTube || !grid) return finish(StrokeAnswer::Status::Refused, "there is no ultrasonic cutting region here");
    const auto* entry = scene.instrument(hand.instrument);
    if (!entry) throw std::out_of_range("STROKE_QUERY: instrument");
    const auto& law = entry->numbers;
    const double* own_amplitude = find_number(hand.parameters, "amplitude");
    const double* own_aspiration = find_number(hand.parameters, "aspiration");
    const double amplitude = request.amplitude ? *request.amplitude : own_amplitude ? *own_amplitude : number(law, "defaultAmplitude");
    const double aspiration = request.aspiration ? *request.aspiration : own_aspiration ? *own_aspiration : number(law, "defaultAspiration");
    if (std::min(amplitude, aspiration) <= 0.) return finish(StrokeAnswer::Status::Refused, "the cutter needs positive amplitude and aspiration");
    // The caller's axes were made from the pose it read: any other pose (instrument, position, orientation) means asking again.
    if (hand.instrument != request.instrument || tool.position.x != request.position.x || tool.position.y != request.position.y ||
        tool.position.z != request.position.z || tool.quaternion.x != request.quaternion.x || tool.quaternion.y != request.quaternion.y ||
        tool.quaternion.z != request.quaternion.z || tool.quaternion.w != request.quaternion.w)
        return finish(StrokeAnswer::Status::Stale);

    const auto posed_tube = posed(*shape.flatTube, Pose{});
    const StrokeTube tube{posed_tube.start, posed_tube.end, posed_tube.innerRadius, posed_tube.outerRadius, posed_tube.length()};
    const double rim = number(law, "ultrasonicStrokeMm") * amplitude + std::min(std::min(scene.spacing().x, scene.spacing().y), scene.spacing().z) / 8.;
    const double mouth = rim + number(law, "suctionDrawMm") * aspiration;
    const Vec3 tip = tool.position;
    const auto others = other_tools(world, slot);
    const auto* contact = world.find<Contact>();
    const double tol = contact ? contact->parameters().stiffToleranceMm : .05;
    const double aperture = hand.aperture(shape);
    answer.phaseMs[0] = std::chrono::duration<double, std::milli>(Steady::now() - began).count();
    Samples samples(world, *grid, world.find<Soft>(), tip, request.shaft, tube.outer + mouth, tube.outer, tol);
    answer.phaseMs[1] = std::chrono::duration<double, std::milli>(Steady::now() - began).count() - answer.phaseMs[0];

    StiffRows stiff(world, grid);
    stiff_timer = &stiff.gatherMs;
    std::string reason;
    bool have_reason = false;
    const auto note = [&](const std::string& why) {
        if (!have_reason && !why.empty()) {
            reason = why;
            have_reason = true;
        }
    };
    for (std::size_t k = 0; k < request.candidates.size(); ++k) {
        const auto& candidate = request.candidates[k];
        ++answer.axesTried;
        const auto t_reach = Steady::now();
        const auto reach = samples.reach(candidate.axis, candidate.tiltDeg, rim, mouth, tube.inner);
        answer.phaseMs[2] += std::chrono::duration<double, std::milli>(Steady::now() - t_reach).count();
        const double aligned = candidate.tiltDeg * 5. / 30.;
        const double first = reach.anyFragment ? std::max(aligned, reach.nearestFragment) : std::numeric_limits<double>::infinity();
        const double limit = reach.anyVein ? std::min(STROKE_MM, std::max(0., reach.nearestVein - tol)) : STROKE_MM;
        if (first > limit) {
            if (reach.anyVein && reach.nearestVein <= STROKE_MM) note("a vessel blocks the cutter before it can reach tissue it can fragment");
            continue;
        }
        const auto t_sweep = Steady::now();
        const auto sweep = stroke_limit(world, slot, tube, shape, aperture, tip, tool.quaternion, candidate.axis, candidate.quaternion, others,
                                        limit, stiff, answer.steps);
        answer.phaseMs[3] += std::chrono::duration<double, std::milli>(Steady::now() - t_sweep).count();
        if (stiff.ambiguous) {
            answer.cells = samples.cells();
            return finish(StrokeAnswer::Status::Ambiguous);
        }
        if (sweep.end < first) {
            note(sweep.why);
            continue;
        }
        answer.chosen = k;
        answer.firstMm = first;
        answer.travelMm = sweep.end;
        answer.limit = sweep.why;
        answer.cells = samples.cells();
        answer.builtCells = samples.built();
        answer.points = samples.points();
        answer.gathers = stiff.gathers;
        return finish(StrokeAnswer::Status::Stroke);
    }
    answer.cells = samples.cells();
    answer.builtCells = samples.built();
    answer.points = samples.points();
    answer.gathers = stiff.gathers;
    return finish(StrokeAnswer::Status::Refused, have_reason ? reason : "no tissue the cutter can fragment is within reach");
}

}  // namespace resectionlab::physics
