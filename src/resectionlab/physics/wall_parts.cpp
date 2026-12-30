// The self-contained parts of the native cavity wall: ports of desktop/src/viewer/pialDepthIndex.ts (with the parts of three 0.186.1 and
// three-mesh-bvh 0.9.16 it uses) and of the native-front path of cavityTissue.ts, and RimWriter of nativeRimSlots.ts. Every result has the TypeScript's bits, so the order of operations below is the TypeScript's, and a value that
// JavaScript reads from a Float32Array is widened to double BEFORE any arithmetic (in C++ float op float would round to float).
// Needs IEEE doubles without contraction: /fp:precise, or -fno-fast-math -ffp-contract=off.
#include "wall_parts.hpp"

#include <algorithm>
#include <cmath>
#include <cstring>
#include <limits>
#include <unordered_map>

#include "wall_table.hpp"

namespace resectionlab::physics::wall {

namespace {

struct V3 { double x, y, z; };
inline V3 sub(const V3& a, const V3& b) { return {a.x - b.x, a.y - b.y, a.z - b.z}; }
inline double dot(const V3& a, const V3& b) { return a.x * b.x + a.y * b.y + a.z * b.z; }
inline double distance2(const V3& a, const V3& b) { const V3 d = sub(a, b); return d.x * d.x + d.y * d.y + d.z * d.z; }
inline V3 add_scaled(const V3& a, const V3& v, double s) { return {a.x + v.x * s, a.y + v.y * s, a.z + v.z * s}; }
inline V3 read3(const float* p, std::size_t i) { return {double(p[3 * i]), double(p[3 * i + 1]), double(p[3 * i + 2])}; }
inline int sign(double v) { return v > 0 ? 1 : v < 0 ? -1 : 0; }
// Math.max(lo, Math.min(hi, v)) for lo <= hi; a NaN v stays NaN.
inline double clamp(double v, double lo, double hi) { const double m = v > hi ? hi : v; return m < lo ? lo : m; }

struct Triangle { V3 a, b, c; };

// three Triangle.getNormal: unit normal, or zero for a degenerate triangle.
V3 unit_normal(const Triangle& t) {
    const V3 u = sub(t.c, t.b), v = sub(t.a, t.b);
    const V3 n{u.y * v.z - u.z * v.y, u.z * v.x - u.x * v.z, u.x * v.y - u.y * v.x};
    const double l2 = dot(n, n);
    if (!(l2 > 0)) return {0, 0, 0};
    const double s = 1 / std::sqrt(l2);
    return {n.x * s, n.y * s, n.z * s};
}

// three Triangle.getBarycoord: false for a singular triangle.
bool barycentric(const V3& p, const Triangle& t, V3& out) {
    const V3 v0 = sub(t.c, t.a), v1 = sub(t.b, t.a), v2 = sub(p, t.a);
    const double d00 = dot(v0, v0), d01 = dot(v0, v1), d02 = dot(v0, v2), d11 = dot(v1, v1), d12 = dot(v1, v2);
    const double den = d00 * d11 - d01 * d01;
    if (den == 0) return false;
    const double inverse = 1 / den, u = (d11 * d02 - d01 * d12) * inverse, v = (d00 * d12 - d01 * d02) * inverse;
    out = {1 - u - v, v, u};
    return true;
}

// three Triangle.closestPointToPoint (Ericson 5.1.5).
V3 closest_point(const V3& p, const Triangle& t) {
    const V3 ab = sub(t.b, t.a), ac = sub(t.c, t.a), ap = sub(p, t.a);
    const double d1 = dot(ab, ap), d2 = dot(ac, ap);
    if (d1 <= 0 && d2 <= 0) return t.a;
    const V3 bp = sub(p, t.b);
    const double d3 = dot(ab, bp), d4 = dot(ac, bp);
    if (d3 >= 0 && d4 <= d3) return t.b;
    const double vc = d1 * d4 - d3 * d2;
    if (vc <= 0 && d1 >= 0 && d3 <= 0) return add_scaled(t.a, ab, d1 / (d1 - d3));
    const V3 cp = sub(p, t.c);
    const double d5 = dot(ab, cp), d6 = dot(ac, cp);
    if (d6 >= 0 && d5 <= d6) return t.c;
    const double vb = d5 * d2 - d1 * d6;
    if (vb <= 0 && d2 >= 0 && d6 <= 0) return add_scaled(t.a, ac, d2 / (d2 - d6));
    const double va = d3 * d6 - d5 * d4;
    if (va <= 0 && (d4 - d3) >= 0 && (d5 - d6) >= 0) return add_scaled(t.b, sub(t.c, t.b), (d4 - d3) / ((d4 - d3) + (d5 - d6)));
    const double den = 1 / (va + vb + vc);
    return add_scaled(add_scaled(t.a, ab, vb * den), ac, vc * den);
}

// Tolerance for equidistant triangles, in squared voxel units; barycentric weights below it are on an edge or a vertex.
constexpr double TIE = 1e-8;
constexpr int MAX_DEPTH = 40, LEAF_SIZE = 10;   // three-mesh-bvh DEFAULT_OPTIONS, strategy CENTER
constexpr double INF = std::numeric_limits<double>::infinity();

struct Face { std::uint32_t id; double distance2; int side, feature; };

}  // namespace

// The packed tree of three-mesh-bvh, nodes in preorder: the left child follows its parent, `link` is the right child's offset from the parent.
struct PialDepth::Tree {
    struct Node { float box[6]; std::uint32_t link; std::uint16_t count; bool leaf; };   // leaf: link = first entry of `order`

    const float *positions, *normals;
    const std::uint32_t* triangles;
    std::vector<std::uint32_t> order;   // the indirect buffer: triangle ids by leaf
    std::vector<Node> nodes;

    Tree(const float* p, const float* n, const std::uint32_t* t, std::size_t faces) : positions(p), normals(n), triangles(t), order(faces) {
        for (std::size_t i = 0; i < faces; i++) order[i] = std::uint32_t(i);
        // Centre and padded half extent per axis, as Float32, moved together with `order`.
        std::vector<float> bounds(6 * faces);
        for (std::size_t i = 0; i < faces; i++) {
            const float *a = p + 3 * std::size_t(t[3 * i]), *b = p + 3 * std::size_t(t[3 * i + 1]), *c = p + 3 * std::size_t(t[3 * i + 2]);
            for (int k = 0; k < 3; k++) {
                const double lo = std::min(std::min(a[k], b[k]), c[k]), hi = std::max(std::max(a[k], b[k]), c[k]);
                const double half = (hi - lo) / 2;
                bounds[6 * i + 2 * k] = float(lo + half);
                bounds[6 * i + 2 * k + 1] = float(half + (std::fabs(lo) + half) * 0x1p-24);
            }
        }
        nodes.reserve(faces / 2 + 1);
        split(bounds, 0, faces, 0);
    }

    // Preorder, so a subtree is written where three-mesh-bvh's packing puts it.
    void split(std::vector<float>& bounds, std::size_t offset, std::size_t count, int depth) {
        const std::size_t at = nodes.size();
        nodes.push_back({});
        double lo[3] = {INF, INF, INF}, hi[3] = {-INF, -INF, -INF}, clo[3] = {INF, INF, INF}, chi[3] = {-INF, -INF, -INF};
        for (std::size_t i = offset; i < offset + count; i++) for (int k = 0; k < 3; k++) {
            const double c = bounds[6 * i + 2 * k], h = bounds[6 * i + 2 * k + 1], l = c - h, r = c + h;
            if (l < lo[k]) lo[k] = l;
            if (r > hi[k]) hi[k] = r;
            if (c < clo[k]) clo[k] = c;
            if (c > chi[k]) chi[k] = c;
        }
        for (int k = 0; k < 3; k++) { nodes[at].box[k] = float(lo[k]); nodes[at].box[k + 3] = float(hi[k]); }
        std::size_t middle = offset;
        if (count > std::size_t(LEAF_SIZE) && depth < MAX_DEPTH) {
            int axis = -1;
            double longest = -INF;
            for (int k = 0; k < 3; k++) { const double d = chi[k] - clo[k]; if (d > longest) { longest = d; axis = k; } }
            if (axis >= 0) middle = partition(bounds, offset, count, axis, (clo[axis] + chi[axis]) / 2);
        }
        if (middle == offset || middle == offset + count) {
            nodes[at].link = std::uint32_t(offset);
            nodes[at].count = std::uint16_t(count);
            nodes[at].leaf = true;
            return;
        }
        split(bounds, offset, middle - offset, depth + 1);
        nodes[at].link = std::uint32_t(nodes.size() - at);
        split(bounds, middle, offset + count - middle, depth + 1);
    }

    // Hoare partition; a centre on the plane belongs to the right.
    std::size_t partition(std::vector<float>& bounds, std::size_t offset, std::size_t count, int axis, double pos) {
        std::size_t left = offset, end = offset + count;   // end = right + 1 of the TypeScript
        for (;;) {
            while (left < end && double(bounds[6 * left + 2 * axis]) < pos) left++;
            while (left < end && double(bounds[6 * (end - 1) + 2 * axis]) >= pos) end--;
            if (left + 1 >= end) return left;
            std::swap(order[left], order[end - 1]);
            std::swap_ranges(bounds.begin() + std::ptrdiff_t(6 * left), bounds.begin() + std::ptrdiff_t(6 * left + 6),
                             bounds.begin() + std::ptrdiff_t(6 * (end - 1)));
            left++;
            end--;
        }
    }

    struct Search { V3 point; double distance2; std::vector<Face> faces; };

    static double score(const Node& n, const V3& p) {
        return distance2({clamp(p.x, n.box[0], n.box[3]), clamp(p.y, n.box[1], n.box[4]), clamp(p.z, n.box[2], n.box[5])}, p);
    }

    // Nearer child first; its test sees the distance as it is after the other's subtree.
    void nearest(std::size_t at, Search& s) const {
        const Node& n = nodes[at];
        if (n.leaf) {
            for (std::size_t i = n.link, end = i + n.count; i < end; i++) visit(order[i], s);
            return;
        }
        std::size_t first = at + 1, second = at + n.link;
        double d1 = score(nodes[first], s.point), d2 = score(nodes[second], s.point);
        if (d2 < d1) { std::swap(first, second); std::swap(d1, d2); }
        if (d1 <= s.distance2 + TIE) nearest(first, s);
        if (d2 <= s.distance2 + TIE) nearest(second, s);
    }

    void visit(std::uint32_t id, Search& s) const {
        const std::uint32_t* t = triangles + 3 * std::size_t(id);
        const Triangle triangle{read3(positions, t[0]), read3(positions, t[1]), read3(positions, t[2])};
        const V3 closest = closest_point(s.point, triangle);
        const double d2 = distance2(closest, s.point);
        if (!std::isfinite(d2) || d2 > s.distance2 + TIE) return;
        const V3 normal = unit_normal(triangle);
        V3 w;
        if (dot(normal, normal) < .5 || !barycentric(closest, triangle, w)) return;
        if (d2 < s.distance2 - TIE) s.faces.clear();
        if (d2 < s.distance2) s.distance2 = d2;
        // The geometric face is oriented by the retained source vertex normals, whatever the handedness of the affine.
        const V3 na = read3(normals, t[0]), nb = read3(normals, t[1]), nc = read3(normals, t[2]);
        const V3 reference{w.x * na.x + w.y * nb.x + w.z * nc.x, w.x * na.y + w.y * nb.y + w.z * nc.y, w.x * na.z + w.y * nb.z + w.z * nc.z};
        const double orientation = dot(normal, reference);
        const int side = std::fabs(orientation) < TIE ? 0 : sign(dot(sub(closest, s.point), normal)) * sign(orientation);
        s.faces.push_back({id, d2, side, (w.x > TIE ? 1 : 0) | (w.y > TIE ? 2 : 0) | (w.z > TIE ? 4 : 0)});
    }

    static bool has(const std::uint32_t* t, std::uint32_t v) { return t[0] == v || t[1] == v || t[2] == v; }

    // All incident nondegenerate faces tie at the closest edge or vertex. An open or non-manifold feature gives no side.
    bool closed_feature(const Face& first, const std::vector<Face>& faces) const {
        const auto ids = [&](const Face& f) { return triangles + 3 * std::size_t(f.id); };
        std::uint32_t feature[3];
        int n = 0;
        for (int k = 0; k < 3; k++) if (first.feature & (1 << k)) feature[n++] = ids(first)[k];
        if (n == 2) {
            const std::uint32_t* pair[2] = {nullptr, nullptr};
            int paired = 0;
            for (const Face& f : faces) if (has(ids(f), feature[0]) && has(ids(f), feature[1])) { if (paired < 2) pair[paired] = ids(f); paired++; }
            return paired == 2 && !(has(pair[1], pair[0][0]) && has(pair[1], pair[0][1]) && has(pair[1], pair[0][2]));
        }
        if (n != 1) return false;
        struct Link { std::uint32_t id, to[2]; int count; };
        std::vector<Link> links;   // few: searched linearly, in insertion order as the Map
        const auto find = [&](std::uint32_t id) -> Link* { for (Link& l : links) if (l.id == id) return &l; return nullptr; };
        const auto connect = [&](std::uint32_t from, std::uint32_t to) {
            Link* l = find(from);
            if (!l) { links.push_back({from, {to, 0}, 1}); return; }
            if (l->count < 2) l->to[l->count] = to;
            l->count++;
        };
        for (const Face& f : faces) {
            const std::uint32_t* t = ids(f);
            if (!has(t, feature[0])) continue;
            std::uint32_t other[3];
            int m = 0;
            for (int k = 0; k < 3; k++) if (t[k] != feature[0]) other[m++] = t[k];
            if (m < 2) return false;   // a repeated index has no area and never gets here
            connect(other[0], other[1]);
            connect(other[1], other[0]);
        }
        if (links.size() < 3) return false;
        for (const Link& l : links) if (l.count != 2 || l.to[0] == l.to[1]) return false;
        const std::uint32_t start = links[0].id;
        std::uint32_t from = start, at = links[0].to[0];
        std::size_t count = 1;
        while (at != start && count < links.size()) {
            const Link* l = find(at);
            const std::uint32_t next = l->to[0] == from ? l->to[1] : l->to[0];
            from = at;
            at = next;
            count++;
        }
        return at == start && count == links.size();
    }

    // Whole leaves, left before right. The root's own box is not tested, as in shapecast.
    void collect(std::size_t at, const double lo[3], const double hi[3], std::vector<std::uint32_t>& faces) const {
        const Node& n = nodes[at];
        if (n.leaf) {
            faces.insert(faces.end(), order.begin() + std::ptrdiff_t(n.link), order.begin() + std::ptrdiff_t(n.link + std::size_t(n.count)));
            return;
        }
        for (const std::size_t child : {at + 1, at + n.link}) {
            const float* b = nodes[child].box;
            if (hi[0] >= b[0] && lo[0] <= b[3] && hi[1] >= b[1] && lo[1] <= b[4] && hi[2] >= b[2] && lo[2] <= b[5]) collect(child, lo, hi, faces);
        }
    }
};

PialDepth::PialDepth(const float* positions, const float* normals, const std::uint32_t* triangles, std::size_t faces)
    : tree_(new Tree(positions, normals, triangles, faces)) {}
PialDepth::~PialDepth() = default;

double PialDepth::depth(double x, double y, double z, double reach) const {
    constexpr double none = std::numeric_limits<double>::quiet_NaN();
    const double reach2 = reach * reach;
    Tree::Search s{{x, y, z}, reach2, {}};
    tree_->nearest(0, s);
    const double limit = std::min(s.distance2 + TIE, reach2);
    std::vector<Face>& faces = s.faces;
    faces.erase(std::remove_if(faces.begin(), faces.end(), [&](const Face& f) { return !(f.distance2 <= limit); }), faces.end());
    if (faces.empty()) return none;
    if (s.distance2 < TIE * TIE) return 0;
    // One side for all, with a stable source-id tie break: opposing sheets at the same distance give no signed measurement.
    const Face* first = &faces[0];
    for (const Face& f : faces) if (f.id < first->id) first = &f;
    if (!first->side) return none;
    for (const Face& f : faces) if (f.side != first->side) return none;
    if (first->feature != 7 && !tree_->closed_feature(*first, faces)) return none;
    return first->side * std::sqrt(s.distance2);
}

void PialDepth::in_box(const double lo[3], const double hi[3], std::vector<std::uint32_t>& faces) const {
    faces.clear();
    tree_->collect(0, lo, hi, faces);
    std::sort(faces.begin(), faces.end());
}

// ---- tissue attributes ----

namespace {

constexpr int K = 5, GREY = 1;          // TISSUE_CLASSES: white, grey, rim, core, vessel
constexpr int BLOCK = 8, RADIUS = 3, PADDED = BLOCK + 2 * RADIUS;
constexpr double PROBE = .35;           // TISSUE_PROBE_CELLS
// V8's values, taken as literals because the C library's exp and pow differ in the last bit between machines: the Float32 Gaussian of
// sigma .8 cells, the cube of its sum, and the linear RGB of WALL_TISSUE_SRGB.
constexpr float KERNEL[2 * RADIUS + 1] = {0x1.cf6128p-11f, 0x1.67ee6ep-5f, 0x1.d4d244p-2f, 1.f, 0x1.d4d244p-2f, 0x1.67ee6ep-5f, 0x1.cf6128p-11f};
constexpr double MASS = 0x1.020b349c6f48dp+3;
constexpr double LINEAR[K][3] = {
    {0x1.a95aab567f88fp-1, 0x1.6e6f60e5452b1p-1, 0x1.2121ddd15aecep-1},
    {0x1.27b89f9ce8c4bp-1, 0x1.4fa50fcdfde15p-2, 0x1.21f1be50339e7p-2},
    {0x1.67f82969543a2p-2, 0x1.8bb428514f067p-2, 0x1.458d421f735dfp-3},
    {0x1.2656e41649ae3p-2, 0x1.4ae60dac4229dp-2, 0x1.df1ca289d34b8p-4},
    {0x1.3f565fb1a5fd5p-3, 0x1.7c8292a3db6b4p-7, 0x1.061551372c694p-6},
};

}  // namespace

// Smoothed class indicators by blocks of 8^3 cells, made on demand: one thread at a time. The labels are borrowed and never change.
struct TissueField::Blocks {
    const std::uint16_t* labels;
    std::array<int, 3> shape, blocks;
    std::vector<std::int8_t> tissue;                 // by label, -1 where a label carries none
    std::vector<std::unique_ptr<float[]>> smoothed;  // K values per cell, cell-major
    std::vector<float> work, next;
    const bool reference;

    Blocks(const std::uint16_t* l, std::array<int, 3> s, const std::vector<TissueRegion>& regions, bool original)
        : labels(l), shape(s), tissue(65536, -1), reference(original) {
        for (const TissueRegion& r : regions) if (r.tissue >= 0 && r.id >= 0 && r.id < 65536) tissue[std::size_t(r.id)] = std::int8_t(r.tissue);
        for (int a = 0; a < 3; a++) blocks[a] = (s[a] + BLOCK - 1) / BLOCK;
        smoothed.resize(std::size_t(blocks[0]) * std::size_t(blocks[1]) * std::size_t(blocks[2]));
    }

    const float* block(int bx, int by, int bz) {
        std::unique_ptr<float[]>& held = smoothed[(std::size_t(bx) * std::size_t(blocks[1]) + std::size_t(by)) * std::size_t(blocks[2]) + std::size_t(bz)];
        if (!held) held = smooth(bx * BLOCK - RADIUS, by * BLOCK - RADIUS, bz * BLOCK - RADIUS);
        return held.get();
    }

    // Three separable passes (z, y, x) of the unnormalised kernel, each stored as Float32. Classes absent from the padded block stay zero, and a
    // pass skips the cells that no later pass reads.
    std::unique_ptr<float[]> smooth(int x0, int y0, int z0) {
        constexpr int S = PADDED;
        std::unique_ptr<float[]> out(new float[BLOCK * BLOCK * BLOCK * K]());
        for (int c = 0; c < K; c++) {
            work.assign(S * S * S, 0.f);
            bool any = false;
            for (int x = std::max(0, -x0); x < std::min(S, shape[0] - x0); x++) for (int y = std::max(0, -y0); y < std::min(S, shape[1] - y0); y++)
                for (int z = std::max(0, -z0); z < std::min(S, shape[2] - z0); z++) {
                    const std::size_t cell = (std::size_t(x0 + x) * std::size_t(shape[1]) + std::size_t(y0 + y)) * std::size_t(shape[2]) + std::size_t(z0 + z);
                    if (tissue[labels[cell]] == c) { work[std::size_t((x * S + y) * S + z)] = 1; any = true; }
                }
            if (!any) continue;
            next.assign(S * S * S, 0.f);
            pass(0, S, 0, S, 1);
            pass(0, S, RADIUS, S - RADIUS, S);
            pass(RADIUS, S - RADIUS, RADIUS, S - RADIUS, S * S);
            for (int x = 0; x < BLOCK; x++) for (int y = 0; y < BLOCK; y++) for (int z = 0; z < BLOCK; z++)
                out[std::size_t(((x * BLOCK + y) * BLOCK + z) * K + c)] = work[std::size_t(((x + RADIUS) * S + y + RADIUS) * S + z + RADIUS)];
        }
        return out;
    }
    void pass(int xa, int xb, int ya, int yb, int stride) {
        for (int x = xa; x < xb; x++) for (int y = ya; y < yb; y++) for (int z = RADIUS; z < PADDED - RADIUS; z++) {
            const int at = (x * PADDED + y) * PADDED + z;
            double sum = 0;
            for (int i = -RADIUS; i <= RADIUS; i++) sum += double(KERNEL[i + RADIUS]) * double(work[std::size_t(at + i * stride)]);
            next[std::size_t(at)] = float(sum);
        }
        work.swap(next);
    }

    // Trilinear indicators at a voxel point; every addition is rounded to Float32, corner by corner.
    void sample(double px, double py, double pz, float out[K]) {
        const double x = std::floor(px), y = std::floor(py), z = std::floor(pz), fx = px - x, fy = py - y, fz = pz - z;
        std::fill_n(out, K, 0.f);
        // Inside one block all eight corners have fixed strides. On a
        // seam or a grid edge keep the per-corner bounds and block checks.
        if (!reference && x >= 0. && y >= 0. && z >= 0. && x + 1 < shape[0] && y + 1 < shape[1] && z + 1 < shape[2]) {
            const int a = int(x), b = int(y), c = int(z);
            if (a % BLOCK != BLOCK - 1 && b % BLOCK != BLOCK - 1 && c % BLOCK != BLOCK - 1) {
                const float* first = block(a / BLOCK, b / BLOCK, c / BLOCK) + (((a % BLOCK) * BLOCK + b % BLOCK) * BLOCK + c % BLOCK) * K;
                for (int dx = 0; dx < 2; ++dx) for (int dy = 0; dy < 2; ++dy) for (int dz = 0; dz < 2; ++dz) {
                    const double w = (dx ? fx : 1 - fx) * (dy ? fy : 1 - fy) * (dz ? fz : 1 - fz);
                    if (w == 0.) continue;
                    const float* row = first + ((dx * BLOCK + dy) * BLOCK + dz) * K;
                    for (int m = 0; m < K; ++m) out[m] = float(double(out[m]) + w * double(row[m]));
                }
                return;
            }
        }
        for (int dx = 0; dx < 2; dx++) for (int dy = 0; dy < 2; dy++) for (int dz = 0; dz < 2; dz++) {
            const double w = (dx ? fx : 1 - fx) * (dy ? fy : 1 - fy) * (dz ? fz : 1 - fz);
            if (w == 0) continue;
            const double i = x + dx, j = y + dy, k = z + dz;
            if (!(i >= 0 && j >= 0 && k >= 0 && i < shape[0] && j < shape[1] && k < shape[2])) continue;
            const int a = int(i), b = int(j), c = int(k);
            const float* row = block(a / BLOCK, b / BLOCK, c / BLOCK) + (((a % BLOCK) * BLOCK + b % BLOCK) * BLOCK + c % BLOCK) * K;
            for (int m = 0; m < K; m++) out[m] = float(double(out[m]) + w * double(row[m]));
        }
    }

    // Class weights at a wall point with unit normal q into the tissue. Where the first probe has little support a second, one cell deep, fades in.
    void weights(double px, double py, double pz, double qx, double qy, double qz, float out[K]) {
        sample(px + PROBE * qx, py + PROBE * qy, pz + PROBE * qz, out);
        double sum = 0;
        for (int c = 0; c < K; c++) sum += double(out[c]);
        if (sum < MASS) {
            float deeper[K];
            sample(px + qx, py + qy, pz + qz, deeper);
            const double gain = 1 - sum / MASS;
            for (int c = 0; c < K; c++) {
                const double more = gain * double(deeper[c]);
                out[c] = float(double(out[c]) + more);
                sum += more;
            }
            const double missing = .05 * MASS - sum, grey = missing > 0 ? missing : 0;
            out[GREY] = float(double(out[GREY]) + grey);
            sum += grey;
        }
        for (int c = 0; c < K; c++) out[c] = float(double(out[c]) / sum);
    }
};

TissueField::TissueField(const std::uint16_t* labels, std::array<int, 3> shape, const std::vector<TissueRegion>& regions, bool reference)
    : blocks(new Blocks(labels, shape, regions, reference)) {}
TissueField::~TissueField() = default;

// A row is reused when its position and normal have the same six words as a row of the last call. The hash only selects a starting slot, so it can
// change no value.
void TissueTable::update(TissueField& field, const float* positions, const float* normals, std::size_t count, std::vector<float>& tint, std::vector<float>& tissue) {
    tint.resize(3 * count);
    tissue.resize(4 * count);
    const auto key_of = [&](std::size_t v, std::int32_t key[6]) {
        std::memcpy(key, positions + 3 * v, 12);
        std::memcpy(key + 3, normals + 3 * v, 12);
        std::uint32_t h = 0;
        for (int k = 0; k < 3; k++) {
            h = (h ^ std::uint32_t(key[k])) * 0x9e3779b1u;
            h = (h ^ std::uint32_t(key[3 + k])) * 0x85ebca6bu;
        }
        return std::size_t(h ^ (h >> 16));
    };
    std::int32_t key[6];
    for (std::size_t v = 0; v < count; v++) {
        const float* found = nullptr;
        if (!slots_.empty()) {
            const std::size_t mask = slots_.size() - 1;
            for (std::size_t j = key_of(v, key) & mask; slots_[j]; j = (j + 1) & mask) {
                const std::size_t row = slots_[j] - 1;
                if (!std::memcmp(&keys_[6 * row], key, sizeof key)) { found = &values_[7 * row]; break; }
            }
        }
        float *rgb = &tint[3 * v], *classes = &tissue[4 * v];
        if (found) {
            std::copy_n(found, 3, rgb);
            std::copy_n(found + 3, 4, classes);
            continue;
        }
        const double x = -double(normals[3 * v]), y = -double(normals[3 * v + 1]), z = -double(normals[3 * v + 2]);
        double l = hypot3(x, y, z);
        if (l == 0 || l != l) l = 1;
        float w[K];
        field.blocks->weights(double(positions[3 * v]), double(positions[3 * v + 1]), double(positions[3 * v + 2]), x / l, y / l, z / l, w);
        for (int a = 0; a < 3; a++) {
            double sum = 0;
            for (int c = 0; c < K; c++) sum += double(w[c]) * LINEAR[c][a];
            rgb[a] = float(sum);
        }
        std::copy_n(w, 4, classes);
    }
    std::size_t capacity = 8;
    while (capacity < count) capacity *= 2;
    if (slots_.size() < 2 * count || slots_.size() > 4 * capacity) {
        slots_.assign(2 * capacity, 0);
        keys_.assign(6 * capacity, 0);
        values_.assign(7 * capacity, 0.f);
    } else std::fill(slots_.begin(), slots_.end(), 0u);
    const std::size_t mask = slots_.size() - 1;
    for (std::size_t v = 0; v < count; v++) {
        std::size_t j = key_of(v, key) & mask;
        while (slots_[j]) j = (j + 1) & mask;
        slots_[j] = std::uint32_t(v + 1);
        std::memcpy(&keys_[6 * v], key, sizeof key);
        std::copy_n(&tint[3 * v], 3, &values_[7 * v]);
        std::copy_n(&tissue[4 * v], 4, &values_[7 * v + 3]);
    }
}

// ---- rim slot order ----

// Payload rows keep their slot while the weld renumbers the vertices. A hash only selects a candidate, every word is then compared (so -0 and 0
// differ); the slots of lost rows are free only for the next call. The hash and its probing decide which copy of a coincident row owns which slot.
struct RimWriter::Slots {
    using Map = std::unordered_map<std::int32_t, std::int32_t>;
    std::size_t width;
    const bool reference;
    Map old, next;
    // Each entry in the flat table indexes a slot in insertion order.
    // The reference maps store the slot directly and order holds the keys.
    Table<std::int32_t> oldIndex, nextIndex;
    std::vector<std::int32_t> order, before;
    std::vector<std::int32_t> free, words;
    std::int32_t limit = 0;

    Slots(std::size_t w, bool original) : width(w), reference(original) {}

    void begin(bool reset) {
        if (!reset) return;
        old.clear();
        if (!reference) {
            oldIndex = Table<std::int32_t>();
            nextIndex = Table<std::int32_t>();
        }
        before.clear();
        free.clear();
        words.clear();
        limit = 0;
    }

    // The slot of a resident row, or the complement of the slot given to a new one.
    std::int32_t bind(const std::int32_t* row) {
        std::uint32_t hash = 0;
        for (std::size_t j = 0; j < width; j++) hash = (hash ^ std::uint32_t(row[j])) * 0x9e3779b1u;
        if (reference) {
            while (next.count(std::int32_t(hash))) hash++;
            const std::int32_t key = std::int32_t(hash);
            order.push_back(key);
            const auto prior = old.find(key);
            if (prior != old.end() && !std::memcmp(row, &words[std::size_t(prior->second) * width], width * sizeof *row)) {
                const std::int32_t slot = prior->second;
                old.erase(prior);
                next.emplace(key, slot);
                return slot;
            }
        } else {
            while (nextIndex.get(std::int32_t(hash)) >= 0) ++hash;
            const auto key = std::int32_t(hash);
            nextIndex.set(key, static_cast<int>(order.size()));
            const int prior = oldIndex.get(key);
            if (prior >= 0 && !std::memcmp(row, &words[std::size_t(before[prior]) * width], width * sizeof *row)) {
                // This key cannot be requested again: it is now in nextIndex.
                const auto slot = before[prior];
                before[prior] = -1;
                order.push_back(slot);
                return slot;
            }
        }
        std::int32_t slot = limit;
        if (free.empty()) limit++;
        else { slot = free.back(); free.pop_back(); }
        const std::size_t at = std::size_t(slot) * width;
        if (at + width > words.size()) words.resize(std::max(16 * width, 2 * words.size()), 0);
        std::copy_n(row, width, words.begin() + std::ptrdiff_t(at));
        if (reference) next.emplace(std::int32_t(hash), slot);
        else order.push_back(slot);
        return ~slot;
    }

    void end() {
        if (reference) {
            for (const std::int32_t key : before) { const auto lost = old.find(key); if (lost != old.end()) free.push_back(lost->second); }
            old.clear();
            old.swap(next);
        } else {
            for (const auto slot : before) if (slot >= 0) free.push_back(slot);
            oldIndex.clear();
            std::swap(oldIndex, nextIndex);
        }
        before.swap(order);
        order.clear();
    }
};

RimWriter::RimWriter(bool reference) : vertices_(new Slots(15, reference)), faces_(new Slots(3, reference)) {}
RimWriter::~RimWriter() = default;

RimOrder RimWriter::order(const std::vector<RimPart>& parts) {
    std::size_t vertices = 0, faces = 0;
    for (const RimPart& p : parts) { vertices += p.vertices; faces += p.faces; }
    RimOrder out{};
    out.vertices.reserve(vertices);
    out.faces.reserve(faces);
    const bool reset = std::size_t(vertices_->limit) > 4 * vertices || std::size_t(faces_->limit) > 4 * faces;
    vertices_->begin(reset);
    faces_->begin(reset);
    for (const RimPart& p : parts) {
        const std::size_t base = out.vertices.size();
        for (std::size_t i = 0; i < p.vertices; i++) {
            std::int32_t row[15];
            std::memcpy(row, p.positions + 3 * i, 12);
            std::memcpy(row + 3, p.normals + 3 * i, 12);
            std::memcpy(row + 6, p.pialBary + 3 * i, 12);
            std::memcpy(row + 9, p.vertexWeights + 4 * i, 16);
            row[13] = p.owners[i];
            row[14] = p.pialFace[i];
            const std::int32_t slot = vertices_->bind(row);
            out.vertices.push_back(slot);
            if (slot < 0) out.vertexWrites++;
        }
        for (std::size_t i = 0; i < p.faces; i++) {
            std::int32_t row[3];
            for (std::size_t a = 0; a < 3; a++) { const std::int32_t v = out.vertices[base + p.wall[3 * i + a]]; row[a] = v < 0 ? ~v : v; }
            const std::int32_t slot = faces_->bind(row);
            out.faces.push_back(slot);
            if (slot < 0) out.faceWrites++;
        }
    }
    vertices_->end();
    faces_->end();
    out.sequence = ++sequence_;
    out.vertexLimit = vertices_->limit;
    out.faceLimit = faces_->limit;
    return out;
}

}  // namespace resectionlab::physics::wall
