// The rim of the native cavity wall (see wall_rim.hpp). The order of every loop and of every sum is the reference's:
// changing one changes the last bits of a vertex or its number.
#include "wall_rim.hpp"

#include <cstring>
#include <limits>
#include <string>

namespace resectionlab::physics::wall {
namespace {

constexpr double INF = std::numeric_limits<double>::infinity();
constexpr double SNAP = 1e-4;          // |pial distance| (mm) under which a wall vertex lies on the pia
constexpr int CLIP_LEVELS = 2;         // subdivisions of a clipped pial triangle
constexpr int CLIP = 1 << CLIP_LEVELS;
constexpr int TETRAHEDRA[6][4] = {{0, 1, 3, 7}, {0, 1, 5, 7}, {0, 2, 3, 7}, {0, 2, 6, 7}, {0, 4, 5, 7}, {0, 4, 6, 7}};

double square(double x) { return x * x; }
double distance2(const Point& p, const Point& q) { return square(p[0] - q[0]) + square(p[1] - q[1]) + square(p[2] - q[2]); }
std::uint64_t edge_key(std::int32_t a, std::int32_t b) {
    if (a > b) std::swap(a, b);
    return static_cast<std::uint64_t>(static_cast<std::uint32_t>(a)) << 32 | static_cast<std::uint32_t>(b);
}
int floor_int(double x) { return static_cast<int>(std::floor(x)); }

// The lattice edge from a to a higher node b of the same cube, as one number (slot 7: the node a itself).
int lattice_edge(int a, int b, int plane, int row) {
    const int d = b - a;
    return 8 * a + (d == 1 ? 0 : d == row ? 1 : d == row + 1 ? 2 : d == plane ? 3 : d == plane + 1 ? 4 : d == plane + row ? 5 : 6);
}

std::vector<std::vector<Section>> make_sections() {
    std::vector<std::vector<Section>> all(256);
    for (int signs = 0; signs < 256; ++signs)
        for (const auto& tet : TETRAHEDRA) {
            std::vector<int> in, out;
            for (const int c : tet) (signs >> c & 1 ? in : out).push_back(c);
            if (in.empty() || out.empty()) continue;
            Section s;
            const auto edge = [&](int a, int b) {
                s.ends[s.count++] = static_cast<std::uint8_t>(a);
                s.ends[s.count++] = static_cast<std::uint8_t>(b);
            };
            if (out.size() == 1) for (const int c : in) edge(out[0], c);
            else if (in.size() == 1) for (const int c : out) edge(in[0], c);
            else for (const int c : in) for (const int d : out) edge(c, d);
            for (int axis = 0; axis < 3; ++axis) {
                const int mask = 4 >> axis;
                double o = 0., i = 0.;
                for (const int c : out) o += (c & mask) != 0;
                for (const int c : in) i += (c & mask) != 0;
                s.out[axis] = o / static_cast<double>(out.size()) - i / static_cast<double>(in.size());
            }
            all[signs].push_back(s);
        }
    return all;
}

double edge_contribution(const float* v, int i, int j, double a, double b, double half) {
    const double sum = a + b;
    return sum > 0. ? sum * sum * crease_height(v, i, j, b / sum, half) : 0.;
}

}  // namespace

const std::vector<Section>& sections(int signs) {
    static const std::vector<std::vector<Section>> table = make_sections();
    return table[signs];
}

// Two smooth cuts meet in a crease; the one-sided tangents are continued up to it, on supported edges only.
double crease_height(const float* values, int a, int b, double t, double half) {
    const double A = values[a], B = values[b], left = values[a - (b - a)], right = values[b + (b - a)];
    if (!(std::max(std::max(std::fabs(A), std::fabs(B)), std::max(std::fabs(left), std::fabs(right))) < half)) return 0.;
    const double up = 2. * A - left - B, down = 2. * B - right - A;
    if (up <= half * .04 || down <= half * .04) return 0.;
    return std::min(std::min(up * t, down * (1. - t)), half * .25);
}

double crossing_fraction(const float* uncut, int a, int b, double half) {
    const double ua = uncut[a], ub = uncut[b], t = ua / (ua - ub);
    if (!(crease_height(uncut, a, b, t, half) > 0.)) return t;
    double lo = 0., hi = 1.;
    for (int i = 0; i < 18; ++i) {
        const double m = (lo + hi) * .5;
        if (((1. - m) * ua + m * ub + crease_height(uncut, a, b, m, half) > 0.) == (ua > 0.)) lo = m;
        else hi = m;
    }
    return (lo + hi) * .5;
}

void sobel(const float* v, int i, int plane, int row, float out[3]) {
    float x = 0.f, y = 0.f, z = 0.f;
    for (int a = -1; a <= 1; ++a)
        for (int b = -1; b <= 1; ++b)
            for (int c = -1; c <= 1; ++c) {
                const float* p = v + i + a * plane + b * row + c;
                const float w = static_cast<float>((2 - std::abs(a)) * (2 - std::abs(b)) * (2 - std::abs(c)));
                x += w * ((p[plane] - p[-plane]) / 2.f);
                y += w * ((p[row] - p[-row]) / 2.f);
                z += w * ((p[1] - p[-1]) / 2.f);
            }
    out[0] = x;
    out[1] = y;
    out[2] = z;
}

void Pia::set(const float* p, std::size_t nv, const std::uint32_t* t, std::size_t nf) {
    positions = p;
    triangles = t;
    vertices = nv;
    faces = nf;
    ringStart.assign(nv + 1, 0);
    for (std::size_t k = 0; k < 3 * nf; ++k) ++ringStart[t[k] + 1];
    for (std::size_t v = 0; v < nv; ++v) ringStart[v + 1] += ringStart[v];
    std::vector<std::int32_t> fill(ringStart.begin(), ringStart.end() - 1);
    ringFaces.resize(3 * nf);
    for (std::size_t k = 0; k < 3 * nf; ++k) ringFaces[fill[t[k]]++] = static_cast<std::int32_t>(k / 3);
}

RimBuilder::RimBuilder(const Pia& pia, const PialDepth& depth, std::array<int, 3> shape, double spacing)
    : pia_(pia), depth_(depth), shape_(shape), maxBridge_(.5 / spacing) {}

// ---- What the edit changed: the samples whose crossings must be made again (a vertex reads the gradient two samples
// away and its own pial distance), and the box of the changed samples for the pial faces.
void RimBuilder::compare(const Field& field, RimState& state, const std::vector<int>* changed) {
    const int nx = field.size[0], ny = field.size[1], nz = field.size[2];
    invalid_.assign(field.uncut.size(), 0);
    allDirty_ = !changed && (state.uncut.empty() || state.g0 != field.g0 || state.size != field.size);
    anyDirty_ = false;
    if (allDirty_) {
        state.crossingAt.clear();
        state.crossings.clear();
        state.faceAt.clear();
        state.faces.clear();
        return;
    }
    const auto mark = [&](int x, int y, int z0, int z1) {
        const std::array<int, 3> low{x - 2, y - 2, z0 - 2}, high{x + 2, y + 2, z1 + 2};
        for (int a = 0; a < 3; ++a) {
            dirtyLow_[a] = anyDirty_ ? std::min(dirtyLow_[a], low[a]) : low[a];
            dirtyHigh_[a] = anyDirty_ ? std::max(dirtyHigh_[a], high[a]) : high[a];
        }
        anyDirty_ = true;
        const int from = std::max(0, low[2]), to = std::min(nz, high[2] + 1);
        for (int a = std::max(0, low[0]); a <= std::min(nx - 1, high[0]); ++a)
            for (int b = std::max(0, low[1]); b <= std::min(ny - 1, high[1]); ++b)
                std::memset(&invalid_[(a * ny + b) * nz + from], 1, to - from);
    };
    if (changed) {
        for (std::size_t n = 0; n < changed->size();) {
            const int first = (*changed)[n++];
            if (first < 0) {
                invalid_[~first] = 1;
                continue;
            }
            int last = first;
            while (n < changed->size() && (*changed)[n] == last + 1 && (last + 1) % nz) {
                ++n;
                ++last;
            }
            mark(first / (ny * nz), first / nz % ny, first % nz, last % nz);
        }
        return;
    }
    const float *u = field.uncut.data(), *old = state.uncut.data(), *p = field.pia.data(), *oldPia = state.pia.data();
    for (int x = 0, i = 0; x < nx; ++x)
        for (int y = 0; y < ny; ++y) {
            const int start = i, end = i + nz;
            if (!std::memcmp(u + i, old + i, nz * sizeof(float)) && !std::memcmp(p + i, oldPia + i, nz * sizeof(float))) {
                i = end;
                continue;
            }
            while (i < end) {
                if (u[i] == old[i]) {
                    if (p[i] != oldPia[i]) invalid_[i] = 1;
                    ++i;
                    continue;
                }
                const int first = i++;
                while (i < end && u[i] != old[i]) ++i;
                mark(x, y, first - start, i - 1 - start);
            }
        }
}

bool RimBuilder::touched(const std::array<std::int32_t, 6>& box, const Field& field) const {
    if (allDirty_) return true;
    if (!anyDirty_) return false;
    for (int a = 0; a < 3; ++a)
        if (box[a] > dirtyHigh_[a] || box[3 + a] < dirtyLow_[a]) return false;
    for (int x = box[0]; x <= box[3]; ++x)
        for (int y = box[1]; y <= box[4]; ++y) {
            const auto* row = &invalid_[field.index(x, y, 0)];
            for (int z = box[2]; z <= box[5]; ++z)
                if (row[z]) return true;
        }
    return false;
}

// ---- Marching tetrahedra on the uncut distance, over the whole rim cubes.
const float* RimBuilder::gradient(const Field& field, int node) {
    int at = gradientAt_.get(node);
    if (at < 0) {
        const auto [nx, ny, nz] = field.size;
        const int plane = ny * nz, x = node / plane, y = node / nz % ny, z = node % nz;
        float g[3] = {0.f, 0.f, 0.f};
        const float* v = field.uncut.data();
        if (x >= 2 && y >= 2 && z >= 2 && x + 2 < nx && y + 2 < ny && z + 2 < nz) sobel(v, node, plane, nz, g);
        else {
            const int step[3] = {plane, nz, 1};
            for (int a = std::max(0, x - 1); a <= std::min(nx - 1, x + 1); ++a)
                for (int b = std::max(0, y - 1); b <= std::min(ny - 1, y + 1); ++b)
                    for (int c = std::max(0, z - 1); c <= std::min(nz - 1, z + 1); ++c) {
                        const int j = field.index(a, b, c), q[3] = {a, b, c};
                        const float w = static_cast<float>((2 - std::abs(a - x)) * (2 - std::abs(b - y)) * (2 - std::abs(c - z)));
                        for (int k = 0; k < 3; ++k) {
                            const bool up = q[k] + 1 < field.size[k], down = q[k] > 0;
                            const float d = v[up ? j + step[k] : j] - v[down ? j - step[k] : j];
                            g[k] += w * (up && down ? d / 2.f : d);
                        }
                    }
        }
        at = static_cast<int>(gradients_.size() / 3);
        gradients_.insert(gradients_.end(), g, g + 3);
        gradientAt_.set(node, at);
    }
    return &gradients_[3 * at];
}

int RimBuilder::add_vertex(const Field& field, const std::int32_t* nodes, const double* weights, int count) {
    const int v = static_cast<int>(side_.size()), plane = field.size[1] * field.size[2];
    double p[3] = {0., 0., 0.}, g[3] = {0., 0., 0.}, s = 0.;
    for (int k = 0; k < 4; ++k) {
        const int i = k < count ? nodes[k] : -1;
        const double w = i >= 0 ? weights[k] : 0.;
        node_.push_back(i);
        weight_.push_back(w);
        if (w == 0.) continue;
        const float* n = gradient(field, i);
        const int at[3] = {i / plane, i / field.size[2] % field.size[1], i % field.size[2]};
        for (int a = 0; a < 3; ++a) {
            p[a] += w * field.coordinate(at[a], a);
            g[a] += w * n[a];
        }
        s += w * field.pia[i];
    }
    position_.insert(position_.end(), p, p + 3);
    side_.push_back(std::fabs(s) < SNAP ? 0. : s);
    double length = hypot3(g[0], g[1], g[2]);
    if (length == 0.) length = 1.;
    normal_.insert(normal_.end(), {-g[0] / length, -g[1] / length, -g[2] / length});
    return v;
}

int RimBuilder::crossing(const Field& field, int a, int b, const RimState& state) {
    if (a > b) std::swap(a, b);
    const float* u = field.uncut.data();
    // A distance can round to exactly zero: every edge meeting there shares the one vertex.
    const int zero = u[a] == 0.f ? a : u[b] == 0.f ? b : -1;
    const int key = zero >= 0 ? 8 * zero + 7 : lattice_edge(a, b, field.size[1] * field.size[2], field.size[2]);
    int v = vertexAt_.get(key);
    if (v >= 0) return v;
    if (zero >= 0) {
        const double one = 1.;
        v = add_vertex(field, &zero, &one, 1);
        vertexAt_.set(key, v);
        return v;
    }
    const int prior = invalid_[a] || invalid_[b] ? -1 : state.crossingAt.get(key);
    if (prior >= 0) {
        const double* r = &state.crossings[prior];
        v = static_cast<int>(side_.size());
        node_.insert(node_.end(), {a, b, -1, -1});
        weight_.insert(weight_.end(), {r[7], r[8], 0., 0.});
        position_.insert(position_.end(), r, r + 3);
        side_.push_back(r[3]);
        normal_.insert(normal_.end(), r + 4, r + 7);
    } else {
        const double t = crossing_fraction(u, a, b, field.half);
        const std::int32_t nodes[2] = {a, b};
        const double weights[2] = {1. - t, t};
        v = add_vertex(field, nodes, weights, 2);
    }
    nextCrossingAt_.set(key, static_cast<int>(nextCrossings_.size()));
    nextCrossings_.insert(nextCrossings_.end(), {position_[3 * v], position_[3 * v + 1], position_[3 * v + 2], side_[v],
                                                 normal_[3 * v], normal_[3 * v + 1], normal_[3 * v + 2],
                                                 weight_[4 * v], weight_[4 * v + 1]});
    vertexAt_.set(key, v);
    return v;
}

void RimBuilder::march(const Field& field, const std::vector<std::int32_t>& cubes, RimState& state) {
    vertexAt_.clear();
    gradientAt_.clear();
    gradients_.clear();
    nextCrossingAt_.clear();
    nextCrossings_.clear();
    for (auto* values : {&position_, &normal_, &weight_, &side_}) values->clear();
    node_.clear();
    raw_.clear();
    const int plane = field.size[1] * field.size[2], row = field.size[2];
    const int corner[8] = {0, 1, row, row + 1, plane, plane + 1, plane + row, plane + row + 1};
    const float* u = field.uncut.data();
    for (const int base : cubes) {
        int signs = 0, ids[4];
        for (int k = 0; k < 8; ++k) signs |= (u[base + corner[k]] > 0.f) << k;
        for (const Section& s : sections(signs)) {
            for (int k = 0; k < s.count; k += 2) ids[k / 2] = crossing(field, base + corner[s.ends[k]], base + corner[s.ends[k + 1]], state);
            const bool quad = s.count == 8;
            for (int j = 0; j < (quad ? 2 : 1); ++j) {
                const int p = ids[0], q = ids[j == 0 ? 1 : 3], r = ids[j == 0 && quad ? 3 : 2];
                if (p == q || q == r || r == p) continue;
                const double *P = &position_[3 * p], *Q = &position_[3 * q], *R = &position_[3 * r];
                const double ux = Q[0] - P[0], uy = Q[1] - P[1], uz = Q[2] - P[2], wx = R[0] - P[0], wy = R[1] - P[1], wz = R[2] - P[2];
                const double out = (uy * wz - uz * wy) * s.out[0] + (uz * wx - ux * wz) * s.out[1] + (ux * wy - uy * wx) * s.out[2];
                if (out >= 0.) raw_.insert(raw_.end(), {p, q, r});
                else raw_.insert(raw_.end(), {p, r, q});
            }
        }
    }
    std::swap(state.crossingAt, nextCrossingAt_);
    state.crossings.swap(nextCrossings_);
}

// ---- Restriction to the inside of the pia.
int RimBuilder::restrict_edge(const Field& field, int a, int b) {
    if (side_[a] == 0.) return a;
    if (side_[b] == 0.) return b;
    const auto key = edge_key(a, b);
    int v = edgeAt_.get(key);
    if (v >= 0) return v;
    const double t = side_[a] / (side_[a] - side_[b]);
    std::int32_t nodes[8];
    double weights[8];
    int count = 0;
    const auto add = [&](int node, double w) {
        if (node < 0) return;
        int k = 0;
        while (k < count && nodes[k] != node) ++k;
        if (k == count) {
            nodes[count] = node;
            weights[count++] = 0.;
        }
        weights[k] += w;
    };
    for (int k = 0; k < 4; ++k) {
        add(node_[4 * a + k], (1. - t) * weight_[4 * a + k]);
        add(node_[4 * b + k], t * weight_[4 * b + k]);
    }
    v = add_vertex(field, nodes, weights, count);
    side_[v] = 0.;
    edgeAt_.set(key, v);
    return v;
}

void RimBuilder::restrict_to_pia(const Field& field) {
    edgeAt_.clear();
    wall_.clear();
    for (std::size_t t = 0; t < raw_.size(); t += 3) {
        const std::int32_t* tri = &raw_[t];
        bool keep[3];
        int kept = 0;
        for (int k = 0; k < 3; ++k) kept += keep[k] = side_[tri[k]] >= 0.;
        if (kept == 3) wall_.insert(wall_.end(), tri, tri + 3);
        if (kept == 3 || !kept) continue;
        int r = 0;   // the vertex alone on its side comes first
        for (int k = 0; k < 3; ++k)
            if (keep[k] != keep[(k + 1) % 3] && keep[k] != keep[(k + 2) % 3]) r = k;
        const int p = tri[r], q = tri[(r + 1) % 3], s = tri[(r + 2) % 3];
        const int pq = restrict_edge(field, p, q), ps = restrict_edge(field, p, s);
        const auto push = [&](int a, int b, int c) {
            if (a != b && b != c && c != a) wall_.insert(wall_.end(), {a, b, c});
        };
        if (keep[r]) push(p, pq, ps);
        else {
            push(pq, q, s);
            push(pq, s, ps);
        }
    }
}

// ---- The pial patch.
// The uncut distance at a point, linear on the Kuhn tetrahedra with the same creases as the wall's edges.
double RimBuilder::uncut_at(const Field& field, const Point& p) const {
    const auto [sx, sy, sz] = field.size;
    const double u = (p[0] + .5) * SAMPLES - .5 - field.g0[0], w = (p[1] + .5) * SAMPLES - .5 - field.g0[1],
                 d = (p[2] + .5) * SAMPLES - .5 - field.g0[2];
    const int x = floor_int(u), y = floor_int(w), z = floor_int(d);
    if (x < 0 || y < 0 || z < 0 || x + 1 >= sx || y + 1 >= sy || z + 1 >= sz) return field.half;
    double a = u - x, b = w - y, c = d - z;
    int da = sy * sz, db = sz, dc = 1;
    if (a < b) std::swap(a, b), std::swap(da, db);
    if (b < c) std::swap(b, c), std::swap(db, dc);
    if (a < b) std::swap(a, b), std::swap(da, db);
    const float* v = field.uncut.data();
    const int i = field.index(x, y, z), j = i + da, k = j + db, l = k + dc;
    double value = v[i];
    if (x > 0 && y > 0 && z > 0 && x + 2 < sx && y + 2 < sy && z + 2 < sz) {
        const double o = 1. - a, q = a - b, r = b - c, half = field.half;
        value += edge_contribution(v, i, j, o, q, half);
        value += edge_contribution(v, i, k, o, r, half);
        value += edge_contribution(v, i, l, o, c, half);
        value += edge_contribution(v, j, k, q, r, half);
        value += edge_contribution(v, j, l, q, c, half);
        value += edge_contribution(v, k, l, r, c, half);
    }
    const double vi = v[i], vj = v[j], vk = v[k], vl = v[l];
    return value + a * (vj - vi) + b * (vk - vj) + c * (vl - vk);
}

// Subdivide the face twice and cut its small triangles along the zero of the uncut distance. The points have canonical
// keys and rest positions, so neighbouring faces agree on them.
void RimBuilder::clip_face(const Field& field, int f, ClippedFace& out) {
    const std::uint32_t* corner = pia_.triangles + 3 * f;
    const float* P[3] = {pia_.positions + 3 * corner[0], pia_.positions + 3 * corner[1], pia_.positions + 3 * corner[2]};
    out.near = out.whole = false;
    out.vertices.clear();
    out.triangles.clear();
    for (int a = 0; a < 3; ++a) {
        const double lo = std::min(std::min(P[0][a], P[1][a]), P[2][a]), hi = std::max(std::max(P[0][a], P[1][a]), P[2][a]);
        out.box[a] = std::max(0, floor_int((lo + .5) * SAMPLES - .5 - field.g0[a]) - 1);
        out.box[3 + a] = std::min(field.size[a] - 1, static_cast<int>(std::ceil((hi + .5) * SAMPLES - .5 - field.g0[a])) + 1);
    }
    for (int x = out.box[0]; x <= out.box[3] && !out.near; ++x)
        for (int y = out.box[1]; y <= out.box[4] && !out.near; ++y) {
            const float* row = &field.uncut[field.index(x, y, 0)];
            for (int z = out.box[2]; z <= out.box[5]; ++z)
                if (row[z] <= 0.f) {
                    out.near = true;
                    break;
                }
        }
    if (!out.near) return;
    // The direction in which an edge is bisected follows the reference's names: a corner is 'v' and its number in
    // decimal, a midpoint '(' lower ',' higher ')', compared as strings. '(' sorts before 'v'.
    struct Sub {
        std::array<int, 3> w;   // barycentric weights in units of 1 / CLIP
        std::int64_t key;
        int low, high;          // the two points it halves, in name order; for a corner -1 and the rank of its name
        Point rest;
        double uncut;
    };
    Sub subs[15];
    int count = 0;
    std::array<std::string, 3> digits;
    for (int k = 0; k < 3; ++k) digits[k] = std::to_string(corner[k]);
    const auto before = [&](int p, int q) {
        const auto compare = [&](const auto& self, int a, int b) -> int {
            if (a == b) return 0;
            const Sub &A = subs[a], &B = subs[b];
            if ((A.low < 0) != (B.low < 0)) return A.low < 0 ? 1 : -1;
            if (A.low < 0) return A.high - B.high;
            const int first = self(self, A.low, B.low);
            return first ? first : self(self, A.high, B.high);
        };
        return compare(compare, p, q) < 0;
    };
    const std::int64_t nv = static_cast<std::int64_t>(pia_.vertices), faceBase = nv + nv * nv * (CLIP - 1);
    const auto sub = [&](std::array<int, 3> w, int low, int high) {
        int at[3], n = 0;
        for (int k = 0; k < 3; ++k)
            if (w[k] > 0) at[n++] = k;
        std::int64_t key;
        if (n == 1) key = corner[at[0]];
        else if (n == 2) {
            if (!(corner[at[0]] < corner[at[1]])) std::swap(at[0], at[1]);
            key = nv + (corner[at[0]] * nv + corner[at[1]]) * (CLIP - 1) + (w[at[1]] - 1);
        } else key = faceBase + static_cast<std::int64_t>(f) * CLIP * CLIP + w[0] * CLIP + w[1];
        for (int i = 0; i < count; ++i)
            if (subs[i].key == key) return i;
        Sub& s = subs[count];
        s = {w, key, low, high, {}, 0.};
        for (int a = 0; a < 3; ++a)
            s.rest[a] = w[0] / double(CLIP) * P[0][a] + w[1] / double(CLIP) * P[1][a] + w[2] / double(CLIP) * P[2][a];
        s.uncut = uncut_at(field, s.rest);
        return count++;
    };
    const auto rank = [&](int k) { return (digits[(k + 1) % 3] < digits[k]) + (digits[(k + 2) % 3] < digits[k]); };
    std::array<std::array<int, 3>, 1 << (2 * CLIP_LEVELS)> level, next;
    level[0][0] = sub({CLIP, 0, 0}, -1, rank(0));
    level[0][1] = sub({0, CLIP, 0}, -1, rank(1));
    level[0][2] = sub({0, 0, CLIP}, -1, rank(2));
    int triangles = 1;
    for (int l = 0; l < CLIP_LEVELS; ++l) {
        const auto mid = [&](int p, int q) {
            const auto &a = subs[p].w, &b = subs[q].w;
            const bool first = before(p, q);
            return sub({(a[0] + b[0]) / 2, (a[1] + b[1]) / 2, (a[2] + b[2]) / 2}, first ? p : q, first ? q : p);
        };
        for (int t = 0; t < triangles; ++t) {
            const auto [p, q, r] = level[t];
            const int pq = mid(p, q), qr = mid(q, r), rp = mid(r, p);
            next[4 * t] = {p, pq, rp};
            next[4 * t + 1] = {pq, q, qr};
            next[4 * t + 2] = {rp, qr, r};
            next[4 * t + 3] = {pq, qr, rp};
        }
        triangles *= 4;
        level = next;
    }
    out.whole = true;
    for (int i = 0; i < count; ++i) out.whole &= subs[i].uncut > 0.;
    if (out.whole) return;

    int subAt[15], edgeAt[15][15];
    std::fill(subAt, subAt + 15, -1);
    std::fill(&edgeAt[0][0], &edgeAt[0][0] + 15 * 15, -1);
    const auto corner_of = [&](int s) {
        if (subAt[s] < 0) {
            subAt[s] = static_cast<int>(out.vertices.size());
            const auto& w = subs[s].w;
            out.vertices.push_back({{subs[s].key, -1}, {w[0] / double(CLIP), w[1] / double(CLIP), w[2] / double(CLIP)}});
        }
        return static_cast<std::uint8_t>(subAt[s]);
    };
    const auto cut_of = [&](int kept, int gone) {
        int& at = edgeAt[std::min(kept, gone)][std::max(kept, gone)];
        if (at < 0) {
            const bool forward = before(kept, gone);
            const Sub &A = subs[forward ? kept : gone], &B = subs[forward ? gone : kept];
            const bool firstKept = A.uncut > 0.;
            double lo = 0., hi = 1.;
            for (int i = 0; i < 24; ++i) {
                const double t = (lo + hi) / 2.;
                const double u = uncut_at(field, {A.rest[0] + t * (B.rest[0] - A.rest[0]), A.rest[1] + t * (B.rest[1] - A.rest[1]),
                                                  A.rest[2] + t * (B.rest[2] - A.rest[2])});
                if ((u > 0.) == firstKept) lo = t;
                else hi = t;
            }
            const double t = (lo + hi) / 2.;
            at = static_cast<int>(out.vertices.size());
            ClippedFace::Vertex v{{std::min(A.key, B.key), std::max(A.key, B.key)}, {}};
            for (int k = 0; k < 3; ++k) v.bary[k] = A.w[k] / double(CLIP) + t * (B.w[k] / double(CLIP) - A.w[k] / double(CLIP));
            out.vertices.push_back(v);
        }
        return static_cast<std::uint8_t>(at);
    };
    for (int i = 0; i < triangles; ++i) {
        const auto& tri = level[i];
        bool keep[3];
        int kept = 0;
        for (int k = 0; k < 3; ++k) kept += keep[k] = subs[tri[k]].uncut > 0.;
        if (!kept) continue;
        // The vertices are numbered in the order they are first asked for, so each is asked for on its own.
        if (kept == 3) {
            for (const int s : tri) out.triangles.push_back(corner_of(s));
            continue;
        }
        int r = 0;
        for (int k = 0; k < 3; ++k)
            if (keep[k] != keep[(k + 1) % 3] && keep[k] != keep[(k + 2) % 3]) r = k;
        const int p = tri[r], q = tri[(r + 1) % 3], t = tri[(r + 2) % 3];
        if (keep[r]) {
            const auto vp = corner_of(p), pq = cut_of(p, q), pt = cut_of(p, t);
            out.triangles.insert(out.triangles.end(), {vp, pq, pt});
        } else {
            const auto pq = cut_of(q, p), pt = cut_of(t, p), vq = corner_of(q), vt = corner_of(t);
            out.triangles.insert(out.triangles.end(), {pq, vq, vt, pq, vt, pt});
        }
    }
}

// The lowest face near the cut that holds a sub-vertex owns it; -1 when that is `face` itself.
int RimBuilder::creator(std::int64_t key, int face, Point& bary) {
    const std::int64_t nv = static_cast<std::int64_t>(pia_.vertices);
    if (key >= nv + nv * nv * (CLIP - 1)) return -1;
    std::int64_t p = key, q = -1;
    int wq = 0;
    if (key >= nv) {
        const std::int64_t e = key - nv, pq = e / (CLIP - 1);
        wq = static_cast<int>(e - pq * (CLIP - 1)) + 1;
        p = pq / nv;
        q = pq - p * nv;
    }
    const std::uint32_t* T = pia_.triangles;
    int best = face;
    for (int r = pia_.ringStart[p]; r < pia_.ringStart[p + 1]; ++r) {
        const int g = pia_.ringFaces[r];
        if (g >= best || nearFaces_.get(g) < 0) continue;
        if (q >= 0 && T[3 * g] != q && T[3 * g + 1] != q && T[3 * g + 2] != q) continue;
        best = g;
    }
    if (best == face) return -1;
    for (int k = 0; k < 3; ++k) {
        const std::int64_t v = T[3 * best + k];
        bary[k] = v == p ? (CLIP - wq) / double(CLIP) : v == q ? wq / double(CLIP) : 0.;
    }
    return best;
}

void RimBuilder::patch(const Field& field, RimState& state, RimSurface& surface, bool sameBox) {
    patchFace_.clear();
    patchBary_.clear();
    patchTriangles_.clear();
    patchCrossing_.clear();
    patchAt_.clear();
    nearFaces_.clear();
    double lo[3], hi[3];
    for (int a = 0; a < 3; ++a) {
        lo[a] = double(field.g0[a]) / SAMPLES - .5;
        hi[a] = double(field.g0[a] + field.size[a]) / SAMPLES - .5;
    }
    // An in-place update reuses the last bounds on this fixed pia.
    if (!sameBox) depth_.in_box(lo, hi, boxFaces_);
    std::vector<std::int32_t> global;
    for (const std::uint32_t id : boxFaces_) {
        const int f = static_cast<int>(id);
        int at = state.faceAt.get(f);
        const bool held = at >= 0;
        if (!held) {
            at = static_cast<int>(state.faces.size());
            state.faces.emplace_back();
            state.faceAt.set(f, at);
        }
        ClippedFace& face = state.faces[at];
        if (!held || touched(face.box, field)) clip_face(field, f, face);
        if (face.near) nearFaces_.set(f, 1);
        if (!face.near || face.whole) continue;
        surface.hidden.push_back(id);
        global.clear();
        for (const auto& vertex : face.vertices) {
            int v = patchAt_.get(vertex.key);
            if (v < 0) {
                v = static_cast<int>(patchFace_.size());
                patchAt_.set(vertex.key, v);
                Point bary = vertex.bary;
                const bool cut = vertex.key.b >= 0;
                const int owner = cut ? -1 : creator(vertex.key.a, f, bary);
                patchFace_.push_back(owner < 0 ? f : owner);
                patchBary_.insert(patchBary_.end(), bary.begin(), bary.end());
                patchCrossing_.push_back(cut);
            }
            global.push_back(v);
        }
        for (const auto k : face.triangles) patchTriangles_.push_back(global[k]);
        surface.patchSourceFaces.resize(patchTriangles_.size() / 3, id);
    }
    pialLoops_ = loops(patchTriangles_, patchCrossing_);
    surface.pialLoops = static_cast<int>(pialLoops_.size());
}

// The boundary edges between two marked vertices, chained in the direction of their triangles.
std::vector<std::vector<std::int32_t>> RimBuilder::loops(const std::vector<std::int32_t>& triangles, const std::vector<std::uint8_t>& on) {
    edgeAt_.clear();
    next_.clear();
    seen_.clear();
    std::vector<std::pair<std::int32_t, std::int32_t>> edges, chain;
    for (std::size_t t = 0; t < triangles.size(); t += 3)
        for (int e = 0; e < 3; ++e) {
            const int a = triangles[t + e], b = triangles[t + (e + 1) % 3];
            if (!on[a] || !on[b]) continue;
            edges.emplace_back(a, b);
            const auto key = edge_key(a, b);
            edgeAt_.set(key, std::max(0, edgeAt_.get(key)) + 1);
        }
    for (const auto& [a, b] : edges)
        if (edgeAt_.get(edge_key(a, b)) == 1 && next_.get(a) < 0) {
            next_.set(a, static_cast<int>(chain.size()));
            chain.emplace_back(a, b);
        }
    std::vector<std::vector<std::int32_t>> out;
    for (const auto& edge : chain) {
        const int start = edge.first;
        if (seen_.get(start) >= 0) continue;
        std::vector<std::int32_t> loop;
        int v = start;
        while (v >= 0 && seen_.get(v) < 0) {
            seen_.set(v, 1);
            loop.push_back(v);
            const int at = next_.get(v);
            v = at < 0 ? -1 : chain[at].second;
        }
        if (v == start && loop.size() >= 3) out.push_back(std::move(loop));
    }
    return out;
}

// ---- The weld.
// The cut's slope at a point of the clipped edge, for the shading of the wall's copy. Where a sample is a default, not a
// stored distance, the closest stored difference of each axis within the cube and one sample around it stands in.
Point RimBuilder::rim_gradient(const Field& field, const Point& p, RimSurface& surface) const {
    const float* u = field.uncut.data();
    const int step[3] = {field.size[1] * field.size[2], field.size[2], 1};
    double local[3], fraction[3];
    int at[3], order[3] = {0, 1, 2}, missing = 0;
    for (int a = 0; a < 3; ++a) {
        local[a] = (p[a] + .5) * SAMPLES - .5 - field.g0[a];
        at[a] = floor_int(local[a]);
        fraction[a] = local[a] - at[a];
    }
    std::stable_sort(order, order + 3, [&](int a, int b) { return fraction[a] > fraction[b]; });
    Point n{0., 0., 0.};
    int node = field.index(at[0], at[1], at[2]);
    for (const int a : order) {
        n[a] = double(u[node]) - double(u[node + step[a]]);
        if (!field.sampled[node] || !field.sampled[node + step[a]]) missing |= 1 << a;
        node += step[a];
    }
    ++surface.rimVertices;
    if (!missing) return n;
    ++surface.rimFallbacks;
    Point estimate = n, nearest;
    for (int a = 0; a < 3; ++a) nearest[a] = missing >> a & 1 ? INF : 0.;
    for (int i = std::max(0, at[0] - 1); i <= std::min(at[0] + 2, field.size[0] - 1); ++i)
        for (int j = std::max(0, at[1] - 1); j <= std::min(at[1] + 2, field.size[1] - 1); ++j)
            for (int k = std::max(0, at[2] - 1); k <= std::min(at[2] + 2, field.size[2] - 1); ++k) {
                const int v = field.index(i, j, k), q[3] = {i, j, k};
                if (!field.sampled[v]) continue;
                const double d[3] = {i - local[0], j - local[1], k - local[2]};
                for (int a = 0; a < 3; ++a) {
                    if (q[a] + 1 >= field.size[a] || !field.sampled[v + step[a]]) continue;
                    const double r2 = d[0] * d[0] + d[1] * d[1] + d[2] * d[2] + d[a] + .25;
                    if (r2 < nearest[a]) {
                        nearest[a] = r2;
                        estimate[a] = double(u[v]) - double(u[v + step[a]]);
                    }
                }
            }
    if (!(nearest[0] <= 4. && nearest[1] <= 4. && nearest[2] <= 4. && hypot3(estimate[0], estimate[1], estimate[2]) > 0.)) return n;
    ++surface.rimEstimatedNormals;
    return estimate;
}

namespace {

std::uint64_t bridge_key(const Point& p, const Point& w) {
    double k = p[0] + 3. * p[1] + 7. * p[2] + 13. * w[0] + 17. * w[1] + 23. * w[2];
    if (k == 0.) k = 0.;   // one key for both zeros
    std::uint64_t bits;
    std::memcpy(&bits, &k, sizeof bits);
    return bits;
}

Point loop_area(const std::vector<Point>& loop) {
    Point s{0., 0., 0.};
    for (std::size_t i = 0; i < loop.size(); ++i) {
        const Point &p = loop[i], &q = loop[(i + 1) % loop.size()];
        s[0] += p[1] * q[2] - p[2] * q[1];
        s[1] += p[2] * q[0] - p[0] * q[2];
        s[2] += p[0] * q[1] - p[1] * q[0];
    }
    return s;
}

// The walk of least total squared bridge length, every bridge within the limit; empty when there is none or the
// loops are too long to try.
std::vector<std::uint8_t> bounded_walk(const std::vector<Point>& rim, const std::vector<Point>& wall, std::size_t start, double limit2) {
    const std::size_t m = rim.size(), k = wall.size(), width = k + 1;
    if (double(m + 1) * double(width) > 4e6) return {};
    std::vector<std::uint8_t> previous((m + 1) * width);
    std::vector<double> cost(width, INF);
    for (std::size_t i = 0; i <= m; ++i) {
        bool reachable = false;
        for (std::size_t j = 0; j <= k; ++j) {
            const double above = cost[j], left = j ? cost[j - 1] : INF, best = i || j ? std::min(above, left) : 0.;
            cost[j] = INF;
            if (!std::isfinite(best)) continue;
            const double d = distance2(rim[i % m], wall[(start + j % k) % k]);
            if (!(d <= limit2)) continue;
            cost[j] = best + d;
            previous[i * width + j] = above < left;
            reachable = true;
        }
        if (!reachable) return {};
    }
    if (!std::isfinite(cost[k])) return {};
    std::vector<std::uint8_t> path(m + k);
    for (std::size_t i = m, j = k; i || j;) {
        const bool up = previous[i * width + j];
        path[i + j - 1] = up;
        if (up) --i;
        else --j;
    }
    return path;
}

}  // namespace

// Walk the pial edge and the wall edge together from their nearest pair, always over the shorter of the two next
// bridges. Stretches the last build walked between the same points are taken from it.
bool RimBuilder::walk_edges(const std::vector<Point>& rim, const std::vector<Point>& wall, const Walks& previous, Walk& out) {
    const std::size_t m = rim.size(), k = wall.size();
    auto& strip = out.strip;
    std::size_t start = 0, i = 0, j = 0, reused = 0;
    double nearest = INF;
    for (std::size_t v = 0; v < k; ++v) {
        const double d = distance2(rim[0], wall[v]);
        if (d < nearest) {
            nearest = d;
            start = v;
        }
    }
    const auto copy = [](std::size_t at) { return -1 - static_cast<std::int32_t>(at); };
    const auto index = [](std::size_t at) { return static_cast<std::int32_t>(at); };
    while (i < m || j < k) {
        const std::size_t p = i % m, pn = (i + 1) % m, w = (start + j) % k, wn = (start + j + 1) % k;
        if (i < m && j < k) {
            if (!spansReady_) {
                spansReady_ = true;
                spans_.clear();
                spanAt_.clear();
                for (const auto& walk : previous)
                    for (std::size_t at = 0; at < walk->greedy; at += 3) {
                        spans_.set(bridge_key(walk->rim[-1 - walk->strip[at]], walk->wall[walk->strip[at + 1]]), static_cast<int>(spanAt_.size()));
                        spanAt_.emplace_back(walk.get(), at);
                    }
            }
            const int hit = spans_.get(bridge_key(rim[p], wall[w]));
            if (hit >= 0) {
                const auto& [walk, at] = spanAt_[hit];
                std::size_t t = at;
                while (t < walk->greedy && i < m && j < k) {
                    const std::size_t a = -1 - walk->strip[t], b = walk->strip[t + 1], q = (start + j) % k, qn = (start + j + 1) % k;
                    if (walk->rim[a] != rim[i] || walk->wall[b] != wall[q] || walk->rim[(a + 1) % walk->rim.size()] != rim[(i + 1) % m] ||
                        walk->wall[(b + 1) % walk->wall.size()] != wall[qn]) break;
                    if (walk->strip[t + 2] < 0) {
                        strip.insert(strip.end(), {copy(i), index(q), copy((i + 1) % m)});
                        ++i;
                    } else {
                        strip.insert(strip.end(), {copy(i), index(q), index(qn)});
                        ++j;
                    }
                    t += 3;
                }
                if (t > at) {
                    reused += (t - at) / 3;
                    out.greedy = strip.size();
                    continue;
                }
            }
            out.greedy = strip.size() + 3;
        }
        if (distance2(rim[p], wall[w]) > maxBridge_ * maxBridge_) break;
        if (j >= k || (i < m && distance2(rim[pn], wall[w]) <= distance2(rim[p], wall[wn]))) {
            strip.insert(strip.end(), {copy(p), index(w), copy(pn)});
            ++i;
        } else {
            strip.insert(strip.end(), {copy(p), index(w), index(wn)});
            ++j;
        }
    }
    if (i < m || j < k) {
        // The nearest steps can run to the far side of an indentation and end at the limit: solve both edges as a pair.
        const auto path = bounded_walk(rim, wall, start, maxBridge_ * maxBridge_);
        if (path.empty()) return false;
        strip.clear();
        out.greedy = reused = i = j = 0;
        for (const bool advance : path) {
            const std::int32_t p = copy(i % m), w = index((start + j) % k);
            if (advance) strip.insert(strip.end(), {p, w, copy(++i % m)});
            else strip.insert(strip.end(), {p, w, index((start + ++j) % k)});
        }
    }
    walkSteps += static_cast<int>(reused);
    return true;
}

void RimBuilder::weld(const Field& field, const Walks& previous, RimSurface& surface, Walks& walks) {
    onEdge_.resize(side_.size());
    for (std::size_t v = 0; v < side_.size(); ++v) onEdge_[v] = side_[v] == 0.;
    const auto wallLoops = loops(wall_, onEdge_);
    surface.wallLoops = static_cast<int>(wallLoops.size());
    surface.wallVertex.assign(patchFace_.size(), -1);
    if (pialLoops_.empty()) return;
    const auto wall_point = [&](int v) { return Point{position_[3 * v], position_[3 * v + 1], position_[3 * v + 2]}; };
    // The wall's edge vertices in half-voxel buckets, each bucket in loop order.
    bucket_.clear();
    loopOf_.clear();
    std::vector<std::int32_t> head, tail, following, vertex;
    const auto bucket_key = [](std::int64_t x, std::int64_t y, std::int64_t z) {
        return static_cast<std::uint64_t>(((x + 2048) * 4096 + (y + 2048)) * 4096 + (z + 2048));
    };
    for (std::size_t i = 0; i < wallLoops.size(); ++i)
        for (const int v : wallLoops[i]) {
            loopOf_.set(v, static_cast<int>(i));
            const auto key = bucket_key(floor_int(position_[3 * v] * 2), floor_int(position_[3 * v + 1] * 2), floor_int(position_[3 * v + 2] * 2));
            const int id = static_cast<int>(vertex.size()), slot = bucket_.get(key);
            vertex.push_back(v);
            following.push_back(-1);
            if (slot < 0) {
                bucket_.set(key, static_cast<int>(head.size()));
                head.push_back(id);
                tail.push_back(id);
            } else {
                following[tail[slot]] = id;
                tail[slot] = id;
            }
        }
    const auto nearest_wall = [&](const Point& p, double& distance) {
        int best = -1;
        distance = INF;
        const int x = floor_int(p[0] * 2), y = floor_int(p[1] * 2), z = floor_int(p[2] * 2);
        for (int a = -1; a <= 1; ++a)
            for (int b = -1; b <= 1; ++b)
                for (int c = -1; c <= 1; ++c) {
                    const int slot = bucket_.get(bucket_key(x + a, y + b, z + c));
                    for (int id = slot < 0 ? -1 : head[slot]; id >= 0; id = following[id]) {
                        const int v = vertex[id];
                        const double d = hypot3(position_[3 * v] - p[0], position_[3 * v + 1] - p[1], position_[3 * v + 2] - p[2]);
                        if (d < distance) {
                            distance = d;
                            best = v;
                        }
                    }
                }
        return best;
    };
    std::vector<std::uint8_t> used(wallLoops.size());
    std::vector<std::vector<std::int32_t>*> ordered;
    for (auto& loop : pialLoops_) ordered.push_back(&loop);
    std::stable_sort(ordered.begin(), ordered.end(), [](const auto* a, const auto* b) { return a->size() > b->size(); });
    spansReady_ = false;
    for (auto* held : ordered) {
        auto& loop = *held;
        const std::size_t m = loop.size();
        std::vector<Point> rim(m), slope(m);
        for (std::size_t i = 0; i < m; ++i) {
            const int v = loop[i];
            rim[i] = {0., 0., 0.};
            for (int k = 0; k < 3; ++k) {
                const float* q = pia_.positions + 3 * pia_.triangles[3 * patchFace_[v] + k];
                for (int a = 0; a < 3; ++a) rim[i][a] += patchBary_[3 * v + k] * q[a];
            }
        }
        // Each point votes for the wall loop of its nearest wall vertex.
        struct Vote {
            int loop = -1, count = 0;
            double distance = 0.;
        };
        std::vector<Vote> votes;
        for (std::size_t i = 0; i < m; ++i) {
            slope[i] = rim_gradient(field, rim[i], surface);
            double distance;
            const int v = nearest_wall(rim[i], distance);
            if (v < 0) continue;
            const int id = loopOf_.get(v);
            if (used[id]) continue;
            auto vote = std::find_if(votes.begin(), votes.end(), [&](const Vote& o) { return o.loop == id; });
            if (vote == votes.end()) vote = votes.insert(votes.end(), Vote{id});
            ++vote->count;
            vote->distance += distance;
        }
        Vote best;
        for (const Vote& vote : votes)
            if (vote.count > best.count) best = vote;
        if (best.loop < 0 || best.count < m / 2. || best.distance / best.count > maxBridge_) continue;
        // Both edges bound one oriented surface, so the wall's is walked backward.
        const std::vector<std::int32_t> ring(wallLoops[best.loop].rbegin(), wallLoops[best.loop].rend());
        std::vector<Point> wall(ring.size());
        for (std::size_t i = 0; i < ring.size(); ++i) wall[i] = wall_point(ring[i]);
        const Point a = loop_area(rim), b = loop_area(wall);
        if (a[0] * b[0] + a[1] * b[1] + a[2] * b[2] < 0.) {
            std::reverse(loop.begin(), loop.end());
            std::reverse(slope.begin(), slope.end());
            std::reverse(rim.begin(), rim.end());
            ++surface.flippedLoops;
        }
        std::shared_ptr<const Walk> walk;
        for (const auto& old : previous)
            if (old->rim == rim && old->wall == wall) {
                walk = old;
                break;
            }
        if (walk) ++walkHits;
        else {
            auto made = std::make_shared<Walk>();
            if (!walk_edges(rim, wall, previous, *made)) continue;
            made->rim = rim;
            made->wall = std::move(wall);
            walk = std::move(made);
        }
        walks.push_back(walk);
        // The wall gets its own copy of the pial edge, which moves with the sheet and is lit as the cut.
        const int copies = static_cast<int>(side_.size());
        for (std::size_t i = 0; i < m; ++i) {
            const int v = loop[i];
            const Point& n = slope[i];
            double length = hypot3(n[0], n[1], n[2]);
            if (length == 0.) length = 1.;
            surface.wallVertex[v] = static_cast<std::int32_t>(side_.size());
            node_.insert(node_.end(), 4, -1);
            weight_.insert(weight_.end(), 4, 0.);
            position_.insert(position_.end(), rim[i].begin(), rim[i].end());
            side_.push_back(0.);
            normal_.insert(normal_.end(), {n[0] / length, n[1] / length, n[2] / length});
            copyFace_.push_back(patchFace_[v]);
            copyBary_.insert(copyBary_.end(), &patchBary_[3 * v], &patchBary_[3 * v] + 3);
        }
        for (const int v : walk->strip) wall_.push_back(v < 0 ? copies - 1 - v : ring[v]);
        surface.weldTriangles += static_cast<int>(walk->strip.size() / 3);
        ++surface.weldedLoops;
        used[best.loop] = 1;
    }
}

// ---- The arrays that leave: single precision, lattice nodes renumbered in the order the vertices name them.
void RimBuilder::finish(const Field& field, RimSurface& surface) {
    const std::size_t count = side_.size(), copies = copyFace_.size();
    const int plane = field.size[1] * field.size[2];
    nodeAt_.clear();
    surface.vertexNodes.assign(node_.size(), -1);
    for (std::size_t k = 0; k < node_.size(); ++k) {
        const int i = node_[k];
        if (i < 0) continue;
        int id = nodeAt_.get(i);
        if (id < 0) {
            id = static_cast<int>(surface.nodeOwners.size());
            nodeAt_.set(i, id);
            surface.nodeOwners.push_back(field.owner[i]);
            const int at[3] = {i / plane, i / field.size[2] % field.size[1], i % field.size[2]};
            for (int a = 0; a < 3; ++a) surface.nodePositions.push_back(static_cast<float>(field.coordinate(at[a], a)));
        }
        surface.vertexNodes[k] = id;
    }
    const auto narrow = [](const std::vector<double>& from, std::vector<float>& to) {
        to.resize(from.size());
        for (std::size_t i = 0; i < from.size(); ++i) to[i] = static_cast<float>(from[i]);
    };
    narrow(position_, surface.positions);
    narrow(normal_, surface.normals);
    narrow(weight_, surface.vertexWeights);
    narrow(patchBary_, surface.patchBary);
    surface.pialFace.assign(count, -1);
    std::copy(copyFace_.begin(), copyFace_.end(), surface.pialFace.end() - copies);
    surface.pialBary.assign(3 * count, 0.f);
    for (std::size_t i = 0; i < 3 * copies; ++i) surface.pialBary[3 * (count - copies) + i] = static_cast<float>(copyBary_[i]);
    surface.owners.resize(count);
    for (std::size_t v = 0; v < count; ++v)
        surface.owners[v] = (floor_int(position_[3 * v] + .5) * shape_[1] + floor_int(position_[3 * v + 1] + .5)) * shape_[2] +
                            floor_int(position_[3 * v + 2] + .5);
    surface.wall.assign(wall_.begin(), wall_.end());
    surface.patchFace = patchFace_;
    surface.patchTriangles.assign(patchTriangles_.begin(), patchTriangles_.end());
}

void RimBuilder::build(Field& field, const std::vector<std::int32_t>& cubes, const Walks& previous, RimState& state,
                       RimSurface& surface, Walks& walks, const std::vector<int>* changed) {
    walkHits = walkSteps = 0;
    copyFace_.clear();
    copyBary_.clear();
    compare(field, state, changed);
    march(field, cubes, state);
    restrict_to_pia(field);
    patch(field, state, surface, changed != nullptr);
    weld(field, previous, surface, walks);
    finish(field, surface);
    state.g0 = field.g0;
    state.size = field.size;
    state.uncut.swap(field.uncut);
    state.pia.swap(field.pia);
}

}  // namespace resectionlab::physics::wall
