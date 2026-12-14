#include "pia_table.hpp"

#include <algorithm>
#include <cmath>
#include <limits>
#include <stdexcept>

#include "grid.hpp"
#include "pool.hpp"

namespace resectionlab::physics {
namespace {

struct Triangle {
    Vec3 a, b, c, ab, ac, normal;
    bool trusted;

    // Ericson regions in _closest_points_reference order, including degenerate faces.
    Vec3 closest(Vec3 p) const {
        const Vec3 ap = p - a;
        const double d1 = dot(ab, ap), d2 = dot(ac, ap);
        if (d1 <= 0. && d2 <= 0.) return a;
        const Vec3 bp = p - b;
        const double d3 = dot(ab, bp), d4 = dot(ac, bp);
        if (d3 >= 0. && d4 <= d3) return b;
        const double vc = d1 * d4 - d3 * d2;
        if (vc <= 0. && d1 >= 0. && d3 <= 0.) return a + ab * (d1 != d3 ? d1 / (d1 - d3) : 0.);
        const Vec3 cp = p - c;
        const double d5 = dot(ab, cp), d6 = dot(ac, cp);
        if (d6 >= 0. && d5 <= d6) return c;
        const double vb = d5 * d2 - d1 * d6;
        if (vb <= 0. && d2 >= 0. && d6 <= 0.) return a + ac * (d2 != d6 ? d2 / (d2 - d6) : 0.);
        const double va = d3 * d6 - d5 * d4;
        const double u = d4 - d3, v = d5 - d6;
        if (va <= 0. && u >= 0. && v >= 0.) return b + (c - b) * (u + v != 0. ? u / (u + v) : 0.);
        const double den = va + vb + vc, safe = den != 0. ? den : 1.;
        return a + ab * (vb / safe) + ac * (vc / safe);
    }
};

// Both the pending boxes (minimum first) and neighbours (maximum first) use strict priority.
// Equal priorities stay put, with the left child winning a tie on pop. This matters if the 16th
// and 17th centroids are equidistant: cKDTree keeps the first 16 encountered in its own traversal.
template<class Entry>
struct Heap {
    std::vector<Entry> items;

    void push(Entry entry) {
        auto i = items.size();
        items.push_back(entry);
        while (i && entry.priority < items[(i - 1) / 2].priority) {
            items[i] = items[(i - 1) / 2];
            i = (i - 1) / 2;
        }
        items[i] = entry;
    }

    Entry pop() {
        const auto first = items.front(), tail = items.back();
        items.pop_back();
        std::size_t i = 0;
        while (2 * i + 1 < items.size()) {
            auto child = 2 * i + 1;
            if (child + 1 < items.size() && items[child + 1].priority < items[child].priority) ++child;
            if (!(items[child].priority < tail.priority)) break;
            items[i] = items[child];
            i = child;
        }
        if (!items.empty()) items[i] = tail;
        return first;
    }
};

struct Centroid {
    Vec3 p;
    int face;
};

// The registered index supplies the source permutation. Reconstruct its median splits and store contiguous
// leaves, so a cell uses one search for both the nearest 16 and every face in the radius.
struct Index {
    struct Node {
        int begin, end, axis = -1, left = -1, right = -1;
        double split = 0.;
    };
    struct Box {
        double priority;
        int node;
        std::array<double, 3> sides;
    };
    struct Hit { double priority; int face; };
    struct Scratch {
        Heap<Box> boxes;
        Heap<Hit> nearest;
        std::vector<int> faces;
    };

    std::vector<Centroid> centres;
    std::vector<Node> nodes;
    int leafSize;
    std::array<double, 3> lower, upper;
    static constexpr double Vec3::*axes[3] = {&Vec3::x, &Vec3::y, &Vec3::z};

    int build(int begin, int end, std::vector<double>& coord) {
        const int id = static_cast<int>(nodes.size());
        nodes.push_back({begin, end});
        if (end - begin <= leafSize && id != 0) return id;
        int axis = -1;
        double span = 0.;
        for (int a = 0; a < 3; ++a) {
            double lo = centres[begin].p.*axes[a], hi = lo;
            for (int i = begin + 1; i < end; ++i) {
                const double v = centres[i].p.*axes[a];
                lo = std::min(lo, v);
                hi = std::max(hi, v);
            }
            if (id == 0) { lower[a] = lo; upper[a] = hi; }
            if (hi - lo > span) { axis = a; span = hi - lo; }
        }
        if (axis < 0 || end - begin <= leafSize) return id;
        coord.clear();
        for (int i = begin; i < end; ++i) coord.push_back(centres[i].p.*axes[axis]);
        auto mid = coord.begin() + coord.size() / 2;
        std::nth_element(coord.begin(), mid, coord.end());
        double split = *mid;
        // With a repeated minimum at the median, the source tree slides the split just above it.
        if (centres[begin].p.*axes[axis] >= split)
            split = std::nextafter(split, std::numeric_limits<double>::infinity());
        int at = begin;
        while (at < end && centres[at].p.*axes[axis] < split) ++at;
        if (at == begin || at == end) throw std::invalid_argument("PHYSICS_SCENE_INVALID: pia index");
        nodes[id].axis = axis;
        nodes[id].split = split;
        nodes[id].left = build(begin, at, coord);
        nodes[id].right = build(at, end, coord);
        return id;
    }

    void query(Vec3 p, double radius2, Scratch& scratch) const {
        constexpr std::size_t k = 16;
        auto& [boxes, nearest, faces] = scratch;
        boxes.items.clear();
        nearest.items.clear();
        faces.clear();
        Box box{};
        for (int a = 0; a < 3; ++a) {
            const double d = std::max({lower[a] - p.*axes[a], p.*axes[a] - upper[a], 0.});
            box.sides[a] = d * d;
            box.priority += d * d;
        }
        double bound = std::numeric_limits<double>::infinity();
        for (;;) {
            const auto& node = nodes[box.node];
            if (node.axis >= 0) {
                const int a = node.axis;
                const double diff = p.*axes[a] - node.split;
                Box other = box;
                box.node = diff < 0. ? node.left : node.right;
                other.node = diff < 0. ? node.right : node.left;
                other.priority += diff * diff - box.sides[a];
                other.sides[a] = diff * diff;
                if (other.priority <= bound) boxes.push(other);
                continue;
            }
            for (int i = node.begin; i < node.end; ++i) {
                const auto d = p - centres[i].p;
                const double d2 = dot(d, d);
                if (d2 <= radius2) faces.push_back(centres[i].face);
                if (faces.size() >= k) {
                    bound = radius2;
                } else if (d2 < bound) {
                    if (nearest.items.size() == k) nearest.pop();
                    nearest.push({-d2, centres[i].face});
                    if (nearest.items.size() == k) bound = -nearest.items.front().priority;
                }
            }
            if (boxes.items.empty() || boxes.items.front().priority > bound) break;
            box = boxes.pop();
        }
        if (faces.size() < k)
            for (auto h : nearest.items)
                if (-h.priority > radius2) faces.push_back(h.face);
        std::sort(faces.begin(), faces.end());
    }
};

struct Distance {
    double signedMm;
    bool trusted;
};

struct LocalFace {
    const Triangle* triangle;
    double distance;
};

Distance nearest(Vec3 p, std::vector<LocalFace>& local) {
    double best = std::numeric_limits<double>::infinity();
    Vec3 difference;
    for (auto& f : local) {
        const auto d = p - f.triangle->closest(p);
        f.distance = norm(d);
        if (f.distance < best) {
            best = f.distance;
            difference = d;
        }
    }
    // Tied raw (area-weighted) normals sum in source order. Trust has its own, wider band.
    Vec3 direction{};
    bool trusted = true;
    for (const auto& f : local) {
        if (f.distance <= best + 1e-7) direction = direction + f.triangle->normal;
        if (f.distance <= best + .02 && !f.triangle->trusted) trusted = false;
    }
    return {dot(difference, direction) > 0. ? -best : best, trusted};
}

Vec3 transform(const double* a, Vec3 v) {
    return {a[0] * v.x + a[1] * v.y + a[2] * v.z + a[3],
            a[4] * v.x + a[5] * v.y + a[6] * v.z + a[7],
            a[8] * v.x + a[9] * v.y + a[10] * v.z + a[11]};
}

struct Rows {
    std::vector<std::int64_t> cells;
    std::vector<std::int8_t> values;
};

}  // namespace

void build_pia_table(const PiaInput& in, int workers, MaterialSceneInput& out) {
    if (in.leafSize < 1 || !in.faces || in.faces > std::numeric_limits<int>::max() ||
        (in.orientation != 1 && in.orientation != -1) || !(in.quantum > 0.) || !(in.clamp > 0.) ||
        !(in.limit > 0.) || !(in.extent >= 0.) || !std::isfinite(in.quantum + in.clamp + in.limit + in.extent))
        throw std::invalid_argument("PHYSICS_SCENE_INVALID: pia parameters");
    for (int i = 0; i < 16; ++i)
        if (!std::isfinite(in.affine[i])) throw std::invalid_argument("PHYSICS_SCENE_INVALID: pia affine");
    std::array<bool, 65536> clipped{};
    for (auto label : in.regions) clipped[label] = true;
    clipped[0] = false;
    Pool pool(workers);
    Index index;
    index.leafSize = in.leafSize;
    std::vector<Triangle> triangles;
    triangles.reserve(in.faces);
    index.centres.reserve(in.faces);
    for (std::size_t i = 0; i < in.faces; ++i) {
        const auto* v = in.triangles + 9 * i;
        const Vec3 a{v[0], v[1], v[2]}, b{v[3], v[4], v[5]}, c{v[6], v[7], v[8]};
        if (!std::isfinite(dot(a, a) + dot(b, b) + dot(c, c)))
            throw std::invalid_argument("PHYSICS_SCENE_INVALID: pia triangle");
        triangles.push_back({a, b, c, b - a, c - a, cross(b - a, c - a) * in.orientation, in.trusted[i]});
    }
    std::vector<bool> seen(in.faces);
    for (std::size_t i = 0; i < in.faces; ++i) {
        if (in.order[i] < 0 || std::size_t(in.order[i]) >= in.faces || seen[in.order[i]])
            throw std::invalid_argument("PHYSICS_SCENE_INVALID: pia index");
        const int face = static_cast<int>(in.order[i]);
        seen[face] = true;
        const auto& t = triangles[face];
        const Vec3 sum = t.a + t.b + t.c;
        index.centres.push_back({{sum.x / 3., sum.y / 3., sum.z / 3.}, face});
    }
    std::vector<double> coord;
    coord.reserve(in.faces);
    index.build(0, static_cast<int>(in.faces), coord);
    std::array<Vec3, GRID_SAMPLES> offsets;
    double radius = 0.;
    for (int s = 0; s < GRID_SAMPLES; ++s) {
        auto axis = [](int i) { return (i + .5) / GRID_N - .5; };
        offsets[s] = {axis(s / 16), axis((s / 4) % 4), axis(s % 4)};
        const auto* a = in.affine;
        radius = std::max(radius, norm(transform(a, offsets[s]) - Vec3{a[3], a[7], a[11]}));
    }

    const auto ni = in.shape[0], nj = in.shape[1], nk = in.shape[2];
    const std::int64_t count = ni * nj * nk;
    constexpr std::int64_t chunk = 4096;
    std::vector<Rows> rows((count + chunk - 1) / chunk);
    pool.run(rows.size(), [&](std::size_t task) {
        auto& result = rows[task];
        Index::Scratch hits;
        std::vector<LocalFace> local;
        const std::int64_t begin = task * chunk;
        for (auto cell = begin; cell < std::min(count, begin + chunk); ++cell) {
            if (!clipped[in.labels[cell]]) continue;
            const Vec3 ijk{double(cell / (nj * nk)), double(cell / nk % nj), double(cell % nk)};
            const auto centre = transform(in.affine, ijk);
            const double reach = in.limit + in.extent;
            index.query(centre, reach * reach, hits);
            local.clear();
            for (auto face : hits.faces) local.push_back({&triangles[face], 0.});
            const auto side = nearest(centre, local);
            if (std::abs(side.signedMm) > in.limit) {
                if (side.trusted && side.signedMm < 0.) {
                    result.cells.push_back(cell);
                    result.values.insert(result.values.end(), GRID_SAMPLES, -127);
                }
                continue;
            }

            // By the triangle inequality a face more than twice the sample radius behind the closest
            // face at the centre cannot enter even the .02 mm trust band. Allow for roundoff in mm.
            const auto cutoff = std::abs(side.signedMm) + 2. * radius + .02 + 1e-9;
            local.erase(std::remove_if(local.begin(), local.end(),
                                       [&](const LocalFace& f) { return f.distance > cutoff; }), local.end());
            std::array<std::int8_t, GRID_SAMPLES> row;
            bool keep = false;
            for (int s = 0; s < GRID_SAMPLES; ++s) {
                const auto sample = nearest(transform(in.affine, ijk + offsets[s]), local);
                const double mm = std::clamp(sample.signedMm, -in.clamp, in.clamp);
                const double q = std::nearbyint(mm / in.quantum);   // rint, ties to even
                row[s] = static_cast<std::int8_t>(std::clamp(q, sample.trusted ? -127. : 1., 127.));
                keep |= row[s] != 127;
            }
            if (keep) {
                result.cells.push_back(cell);
                result.values.insert(result.values.end(), row.begin(), row.end());
            }
        }
    });
    for (const auto& part : rows) {
        out.piaCells.insert(out.piaCells.end(), part.cells.begin(), part.cells.end());
        out.piaValues.insert(out.piaValues.end(), part.values.begin(), part.values.end());
    }
}

}  // namespace resectionlab::physics
