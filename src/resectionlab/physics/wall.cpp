// The native cavity wall (see wall.hpp). Orders of visit follow the reference: they number vertices, tiles and slots.
#include "wall.hpp"

#include <cstdlib>
#include <cstring>
#include <limits>
#include <map>
#include <stdexcept>
#include <string>

namespace resectionlab::physics::wall {
namespace {

// Read the switch once per wall. A Reset replaces the slot writer,
// but keeps the same comparison path for that wall.
bool reference_wall() {
    const char* paths = std::getenv("RESECTIONLAB_REFERENCE_PATHS");
    std::string names = "," + std::string(paths ? paths : "") + ",";
    names.erase(std::remove(names.begin(), names.end(), ' '), names.end());
    return names.find(",native-wall-rebuild,") != std::string::npos;
}

constexpr int TILE = 2;                                   // cells along a tile
constexpr int SIDE = (TILE + 2) * SAMPLES;                // samples along a tile with a cell of padding on each side
constexpr int POINTS = SIDE * SIDE * SIDE;
constexpr int CORNERS[8] = {0, 1, SIDE, SIDE + 1, SIDE * SIDE, SIDE * SIDE + 1, SIDE * SIDE + SIDE, SIDE * SIDE + SIDE + 1};

// Only the 9 x 9 x 9 corners of the owned cubes can start an edge.
// Keep the seven monotone directions and the exact-zero slot together.
constexpr int WIDTH = TILE * SAMPLES + 1;
static_assert(SIDE == 16 && WIDTH == 9);
constexpr auto corner_keys() {
    std::array<std::uint16_t, POINTS> keys{};
    for (int x = 0; x < WIDTH; ++x)
        for (int y = 0; y < WIDTH; ++y)
            for (int z = 0; z < WIDTH; ++z)
                keys[((x + SAMPLES) * SIDE + y + SAMPLES) * SIDE + z + SAMPLES] = 8 * ((x * WIDTH + y) * WIDTH + z);
    return keys;
}
constexpr auto EDGES = corner_keys();

template <class T> void append(std::vector<T>& to, const std::vector<T>& from) { to.insert(to.end(), from.begin(), from.end()); }

// A limited stroke can leave a volume of retained samples at the smallest positive byte: signs, not distances of
// 0.004 mm. Beside such a plateau the magnitudes are made again from the signs around them (a Gaussian-smoothed sign).
bool clamped_front(const Bytes& front, const std::array<std::int8_t, 512>& s, Bytes& out) {
    std::array<std::uint8_t, 512> near{};
    bool plateau = false;
    for (int x = 1; x <= 6; ++x)
        for (int y = 1; y <= 6; ++y)
            for (int z = 1; z <= 6; ++z) {
                const int i = x * 64 + y * 8 + z;
                if (s[i] != 1 || (s[i - 1] != 1 && s[i + 1] != 1) || (s[i - 8] != 1 && s[i + 8] != 1) ||
                    (s[i - 64] != 1 && s[i + 64] != 1)) continue;
                plateau = true;
                for (int a = i - 64; a <= i + 64; a += 64)
                    for (int b = a - 8; b <= a + 8; b += 8)
                        for (int c = b - 1; c <= b + 1; ++c) near[c] = 1;
            }
    if (!plateau) return false;
    out = front;
    constexpr int w[5] = {1, 4, 6, 4, 1};
    static const double scale = 127. / 2. * std::sqrt(3.141592653589793 / 2.) / 4096.;
    for (int k = 0; k < CELL_SAMPLES; ++k) {
        const int i = (2 + (k >> 4)) * 64 + (2 + (k >> 2 & 3)) * 8 + 2 + (k & 3);
        if (!near[i] || !front[k]) continue;
        int sum = 0;
        for (int x = 0; x < 5; ++x)
            for (int y = 0; y < 5; ++y)
                for (int z = 0; z < 5; ++z) {
                    const int v = s[i + (x - 2) * 64 + (y - 2) * 8 + z - 2];
                    sum += w[x] * w[y] * w[z] * ((v > 0) - (v < 0));
                }
        const int d = static_cast<int>(js_round(sum * scale));
        out[k] = static_cast<std::int8_t>(front[k] > 0 ? std::max(1, d) : std::min(-1, d));
    }
    return true;
}

// Same plateau and sign kernel as clamped_front. A byte holds one row
// along z. The integer passes peak at 16, 256 and 4096, with no rounding
// before the final conversion back into distance bytes.
bool filtered_front(const Bytes& front, const std::array<std::int8_t, 512>& s, Bytes& out) {
    std::uint8_t limited[64]{}, near[64]{};
    for (int i = 0; i < 64; ++i)
        for (int z = 0; z < 8; ++z)
            if (s[8 * i + z] == 1) limited[i] |= std::uint8_t(1 << z);
    bool plateau = false;
    for (int x = 1; x <= 6; ++x)
        for (int y = 1; y <= 6; ++y) {
            const int i = 8 * x + y, m = limited[i];
            const int centres = m & ((m >> 1) | (m << 1)) & (limited[i - 1] | limited[i + 1]) & (limited[i - 8] | limited[i + 8]) & 0x7e;
            if (!centres) continue;
            plateau = true;
            const auto mask = std::uint8_t(centres | (centres << 1) | (centres >> 1));
            for (int j = i - 8; j <= i + 8; j += 8)
                for (int k = j - 1; k <= j + 1; ++k) near[k] |= mask;
        }
    if (!plateau) return false;
    std::int16_t sign[512], z[256], y[128];
    for (int i = 0; i < 512; ++i) sign[i] = (s[i] > 0) - (s[i] < 0);
    const auto kernel = [](const std::int16_t* p, int step) {
        return p[0] + 4 * p[step] + 6 * p[2 * step] + 4 * p[3 * step] + p[4 * step];
    };
    for (int i = 0; i < 64; ++i)
        for (int k = 0; k < 4; ++k) z[4 * i + k] = static_cast<std::int16_t>(kernel(sign + 8 * i + k, 1));
    for (int i = 0; i < 8; ++i)
        for (int k = 0; k < 16; ++k) y[16 * i + k] = static_cast<std::int16_t>(kernel(z + 32 * i + k, 4));
    out = front;
    static const double scale = 127. / 2. * std::sqrt(3.141592653589793 / 2.) / 4096.;
    for (int k = 0; k < CELL_SAMPLES; ++k) {
        if (!(near[(2 + (k >> 4)) * 8 + 2 + (k >> 2 & 3)] & (4 << (k & 3))) || !front[k]) continue;
        const int d = static_cast<int>(js_round(kernel(y + k, 16) * scale));
        out[k] = static_cast<std::int8_t>(front[k] > 0 ? std::max(1, d) : std::min(-1, d));
    }
    return true;
}

struct Region {
    std::vector<std::int32_t> tiles;
    std::array<int, 3> low, high;
};

template <class T> bool same_bits(const std::vector<T>& a, const std::vector<T>& b) {
    return a.size() == b.size() && (a.empty() || !std::memcmp(a.data(), b.data(), a.size() * sizeof(T)));
}
bool same_rim(const RimSurface& a, const RimSurface& b) {
    return same_bits(a.positions, b.positions) && same_bits(a.normals, b.normals) && same_bits(a.wall, b.wall) &&
           same_bits(a.hidden, b.hidden) && same_bits(a.owners, b.owners) && same_bits(a.pialFace, b.pialFace) &&
           same_bits(a.pialBary, b.pialBary) && same_bits(a.vertexNodes, b.vertexNodes) && same_bits(a.vertexWeights, b.vertexWeights) &&
           same_bits(a.nodePositions, b.nodePositions) && same_bits(a.nodeOwners, b.nodeOwners) && same_bits(a.patchFace, b.patchFace) &&
           same_bits(a.patchBary, b.patchBary) && same_bits(a.patchTriangles, b.patchTriangles) &&
           same_bits(a.patchSourceFaces, b.patchSourceFaces) && same_bits(a.wallVertex, b.wallVertex);
}

// Every column of a build, in the order the record keeps.
template <class Visit> void columns(const WallBuild& b, Visit&& visit) {
    visit(b.tiles);
    for (const auto* v : {&b.tile, &b.edge}) {
        visit(v->positions), visit(v->normals), visit(v->owners), visit(v->vertexNodes), visit(v->vertexWeights);
        visit(v->nodePositions), visit(v->nodeOwners), visit(v->wall), visit(v->tint), visit(v->tissue), visit(v->depth);
    }
    visit(b.pialFace), visit(b.pialBary), visit(b.patchFace), visit(b.patchBary), visit(b.wallVertex);
    visit(b.patchTriangles), visit(b.patchSourceFaces), visit(b.hidden), visit(b.order.vertices), visit(b.order.faces);
    visit(b.clipCells), visit(b.clipSamples), visit(b.clipHeld);
}

}  // namespace

std::vector<std::uint8_t> wall_record(const WallBuild& build) {
    static_assert(sizeof(WallCounts) == 17 * 4 && sizeof(WallBuild::Tile) == 4 * 4, "the record holds them as they are");
    std::vector<std::int32_t> head{RECORD_VERSION, build.reset, build.rim};
    const auto* counts = reinterpret_cast<const std::int32_t*>(&build.counts);
    head.insert(head.end(), counts, counts + 17);
    const RimOrder& o = build.order;
    head.insert(head.end(), {o.sequence, o.vertexWrites, o.faceWrites, o.vertexLimit, o.faceLimit, 0});
    const std::size_t number = head.size() - 1;
    std::size_t bytes = 0;
    columns(build, [&](const auto& column) {
        ++head[number];
        head.push_back(static_cast<std::int32_t>(column.size()));
        bytes += (column.size() * sizeof(column[0]) + 3) & ~std::size_t(3);
    });
    std::vector<std::uint8_t> out(head.size() * 4 + bytes);
    std::memcpy(out.data(), head.data(), head.size() * 4);
    std::size_t at = head.size() * 4;
    columns(build, [&](const auto& column) {
        const std::size_t size = column.size() * sizeof(column[0]);
        if (size) std::memcpy(out.data() + at, column.data(), size);
        at += (size + 3) & ~std::size_t(3);
    });
    return out;
}

VoxelPia voxel_pia(const std::array<std::array<double, 4>, 3>& m, const float* positions, const float* normals, std::size_t vertices) {
    const auto [a, b, c, tx] = m[0];
    const auto [d, e, f, ty] = m[1];
    const auto [g, h, i, tz] = m[2];
    const double det = a * (e * i - f * h) - b * (d * i - f * g) + c * (d * h - e * g);
    const double inverse[3][3] = {{(e * i - f * h) / det, (c * h - b * i) / det, (b * f - c * e) / det},
                                  {(f * g - d * i) / det, (a * i - c * g) / det, (c * d - a * f) / det},
                                  {(d * h - e * g) / det, (b * g - a * h) / det, (a * e - b * d) / det}};
    VoxelPia out;
    out.positions.resize(3 * vertices);
    out.normals.resize(3 * vertices);
    for (std::size_t v = 0; v < 3 * vertices; v += 3) {
        const double x = positions[v], y = positions[v + 1], z = positions[v + 2];
        const double nx = normals[v], ny = normals[v + 1], nz = normals[v + 2];
        double length = 0.;
        for (int k = 0; k < 3; ++k) {
            const double* r = inverse[k];
            out.positions[v + k] = static_cast<float>(r[0] * x + r[1] * y + r[2] * z + -(r[0] * tx + r[1] * ty + r[2] * tz));
            const double n = m[0][k] * nx + m[1][k] * ny + m[2][k] * nz;
            out.normals[v + k] = static_cast<float>(n);
            length += n * n;
        }
        length = std::sqrt(length);
        if (length == 0.) continue;
        for (int k = 0; k < 3; ++k) out.normals[v + k] = static_cast<float>(out.normals[v + k] / length);
    }
    out.spacing = hypot3(a, d, g);
    if (out.spacing == 0.) out.spacing = 1.;
    return out;
}

bool Wall::fits(const std::array<int, 3>& s) { return 16. * s[1] * s[2] * (4. * s[0] + 1.) <= std::numeric_limits<int>::max(); }

Wall::Wall(const WallScene& scene)
    : shape_(scene.shape), plane_(scene.shape[1] * scene.shape[2]), spacing_(scene.spacing), quantum_(scene.quantum),
      half_(scene.quantum * 127.), labels_(scene.labels), pial_(65536), brain_(65536),
      depth_(scene.positions, scene.normals, scene.triangles, scene.faces),
      reference_(reference_wall()), tissue_(scene.labels, scene.shape, scene.tissues, reference_),
      rimBuilder_(pia_, depth_, scene.shape, scene.spacing),
      edge_(8 * (reference_ ? POINTS : WIDTH * WIDTH * WIDTH)), node_(POINTS), slopes_(3 * POINTS), sloped_(POINTS) {
    if (!fits(shape_)) throw std::invalid_argument("PHYSICS_SCENE_INVALID: grid too large for the cavity wall");
    for (const int label : scene.pialLabels) pial_[label] = 1;
    for (const int label : scene.brainLabels) brain_[label] = 1;
    for (int v = -128; v < 128; ++v) distance_[v + 128] = static_cast<float>(v * quantum_);
    pia_.set(scene.positions, scene.vertices, scene.triangles, scene.faces);
}

void Wall::restart() {
    for (auto* table : {&cellAt_, &gapAt_, &exteriorAt_, &boundaryAt_, &liveAt_, &cornerAt_}) table->clear();
    cells_.clear();
    gaps_.clear();
    exterior_.clear();
    corners_.clear();
    affected_.clear();
    dirty_.clear();
    boundary_.clear();
    live_.clear();
    rims_.clear();
    sampledRim_.clear();
    rimEdits_.clear();
    rimTissue_.reset();
    writer_.emplace(reference_);
    liveCount_ = boundaryCount_ = 0;
    reset_ = true;
}

Wall::Cell& Wall::cell(int id) {
    int at = cellAt_.get(id);
    if (at < 0) {
        at = static_cast<int>(cells_.size());
        cells_.emplace_back();
        cellAt_.set(id, at);
    }
    return cells_[at];
}
bool Wall::gap(int cell) const {
    const int at = gapAt_.get(cell);
    return at >= 0 && !gaps_[at].empty();
}
Bytes Wall::gap_front(int cell) const {
    const auto& donors = gaps_[gapAt_.get(cell)];
    Bytes out = donors[0].second;
    for (std::size_t d = 1; d < donors.size(); ++d)
        for (int k = 0; k < CELL_SAMPLES; ++k) out[k] = std::min(out[k], donors[d].second[k]);
    return out;
}

// ---- Rows.
void Wall::stage(const std::int32_t* keys, const std::uint32_t* rows, std::size_t count, const std::int32_t* dropped, std::size_t drops) {
    for (std::size_t i = 0; i < drops; ++i) update(dropped[i], nullptr);
    for (std::size_t i = 0; i < count; ++i) update(keys[i], rows + i * ROW_WORDS);
}

void Wall::update(int key, const std::uint32_t* row) {
    constexpr std::uint32_t NO_MASK = 65536, NO_PIA = 131072, NO_FRONT = 262144;
    const std::uint32_t flags = row ? row[0] : 0;
    const int label = static_cast<int>(flags & 65535);
    const bool front = row && !(flags & NO_FRONT);
    if (key < 0) {
        // The front of a removed cortical label, extended into the undrawn gap under the pia. A brain sample wins.
        const int target = (-1 - key) % (shape_[0] * plane_);
        if (brain(target)) return;
        int at = gapAt_.get(target);
        const auto donor = [&](const std::pair<std::int32_t, Bytes>& d) { return d.first == key; };
        if (front && pial_[label] && brain_[label]) {
            if (at < 0) {
                at = static_cast<int>(gaps_.size());
                gaps_.emplace_back();
                gapAt_.set(target, at);
            }
            auto& donors = gaps_[at];
            auto held = std::find_if(donors.begin(), donors.end(), donor);
            if (held == donors.end()) held = donors.insert(donors.end(), {key, {}});
            std::memcpy(held->second.data(), row + 19, CELL_SAMPLES);
        } else {
            if (at < 0) return;
            const auto held = std::find_if(gaps_[at].begin(), gaps_[at].end(), donor);
            if (held == gaps_[at].end()) return;
            gaps_[at].erase(held);
        }
        touch_rim(target);
        affected_.add(target);
        return;
    }
    touch_rim(key);
    const Cell* held = find(key);
    const bool hadFront = held && held->row && held->hasFront, projected = held && held->projected;
    bool hasFront = false;
    if (row && brain_[label]) {
        Cell& c = cell(key);
        c.row = true;
        c.sampled = front;
        c.hasPia = !(flags & NO_PIA);
        if (c.hasPia) std::memcpy(c.pia.data(), row + 3, CELL_SAMPLES);
        if (front) std::memcpy(c.front.data(), row + 19, CELL_SAMPLES);
        else if (!(flags & NO_MASK)) {
            // A whole-cell removal can predate the distances.
            c.front.fill(127);
            for (int k = 0; k < CELL_SAMPLES; ++k)
                if ((!c.hasPia || c.pia[k] > 0) && !(row[1 + (k >> 5)] >> (k & 31) & 1)) {
                    c.front[k] = -127;
                    hasFront = true;
                }
        }
        c.hasFront = hasFront = hasFront || front;
        if (!reference_) c.limited = c.hasFront && std::memchr(c.front.data(), 1, CELL_SAMPLES);
    } else if (held) cell(key).row = false;
    if (hasFront || hadFront || projected) affected_.add(key);
}

// The pial distances of a cell: its row's, or for a cell no row describes those of the registered pia. Null: the cell is
// inside the pia throughout.
const std::int8_t* Wall::rest_pia(int cell) {
    const Cell* c = find(cell);
    const bool row = c && c->row, draws = row || brain(cell);
    if (draws && ((row && c->hasPia) || pial_[labels_[cell]])) return row && c->hasPia ? c->pia.data() : nullptr;
    int at = exteriorAt_.get(cell);
    if (at < 0) {
        const auto [x, y, z] = point(cell);
        const double centre = depth_.depth(x, y, z, draws ? std::numeric_limits<double>::infinity() : 3.);
        Bytes p;
        if (std::isnan(centre) || std::fabs(centre) > 1.12) p.fill(centre > 0. ? 127 : -127);
        else
            for (int k = 0; k < CELL_SAMPLES; ++k) {
                double d = depth_.depth(x + (k >> 4) / 4. - .375, y + (k >> 2 & 3) / 4. - .375, z + (k & 3) / 4. - .375, 2.);
                if (std::isnan(d)) d = centre;
                p[k] = static_cast<std::int8_t>(js_round(std::min(127., std::max(-127., d * spacing_ / quantum_))));
            }
        at = static_cast<int>(exterior_.size());
        exterior_.push_back(p);
        exteriorAt_.set(cell, at);
    }
    return exterior_[at].data();
}

// ---- Projection: the fronts the wall is marched on.
const std::int8_t* Wall::front(int cell) {
    if (gap(cell)) {
        const auto held = fronts_.find(cell);
        return (held != fronts_.end() ? held : fronts_.emplace(cell, gap_front(cell)).first)->second.data();
    }
    const Cell* c = find(cell);
    return c && c->row && c->hasFront ? c->front.data() : nullptr;
}

// The gap under the registered pia holds no engine tissue. What a cut left of it is drawn only while it reaches, face to
// face, tissue the engine holds or gap no tool has touched. Returns the fronts with the other samples cut.
std::vector<std::pair<int, Bytes>> Wall::leftovers() {
    const int nz = shape_[2], X = 16 * plane_, Y = 4 * nz, steps[7] = {0, 1, -1, Y, -Y, X, -X};
    const auto cell_of = [&](int i) { return id(floor_div(i, X) >> 2, floor_div(i, Y) % (4 * shape_[1]) >> 2, i % Y >> 2); };
    const auto bit_of = [&](int i) { return ((floor_div(i, X) & 3) * 4 + (floor_div(i, Y) & 3)) * 4 + (i % Y & 3); };
    const auto beyond = [&](int cell, int k) {
        const std::int8_t* p = rest_pia(cell);
        return p && p[k] <= 0;
    };
    const auto cut = [&](int cell, int k) {
        const std::int8_t* f = front(cell);
        return f && f[k] <= 0;
    };
    std::vector<std::pair<int, Bytes>> out;
    Table<std::int32_t> outAt, seen(10), held(8);
    OrderedSet near;
    for (const int cell : affected_.keys())
        for (const int d : {0, 1, -1, nz, -nz, plane_, -plane_})
            if (gap(cell + d)) near.add(cell + d);
    std::vector<int> piece;
    for (const int cell : near.keys()) {
        const auto [x, y, z] = point(cell);
        for (int k = 0; k < CELL_SAMPLES; ++k) {
            const int start = (4 * x + (k >> 4)) * X + (4 * y + (k >> 2 & 3)) * Y + 4 * z + (k & 3);
            if (cut(cell, k) || seen.get(start) >= 0 || beyond(cell, k)) continue;
            piece.assign(1, start);
            seen.set(start, 1);
            bool hangs = false;
            for (std::size_t n = 0; n < piece.size() && !hangs; ++n)
                for (int s = 1; s < 7; ++s) {
                    const int i = piece[n] + steps[s], c = cell_of(i), b = bit_of(i);
                    const bool reached = held.get(i) >= 0;
                    if (!reached && (seen.get(i) >= 0 || cut(c, b) || beyond(c, b))) continue;
                    hangs = reached || !gap(c);
                    if (hangs) break;
                    seen.set(i, 1);
                    piece.push_back(i);
                }
            // The sheet passes between a sample and the one beyond the pia: both go.
            for (const int i : piece) {
                if (hangs) {
                    held.set(i, 1);
                    continue;
                }
                for (const int step : steps) {
                    const int c = cell_of(i + step), b = bit_of(i + step);
                    if (!gap(c) || (step && !beyond(c, b))) continue;
                    int at = outAt.get(c);
                    if (at < 0) {
                        at = static_cast<int>(out.size());
                        outAt.set(c, at);
                        const Cell* old = find(c);
                        Bytes f;
                        if (!affected_.has(c) && old && old->projected) f = old->drawn;
                        else std::memcpy(f.data(), front(c), CELL_SAMPLES);
                        out.emplace_back(c, f);
                    }
                    auto& v = out[at].second[b];
                    v = static_cast<std::int8_t>(-std::abs(v));
                }
            }
        }
    }
    return out;
}

bool Wall::interior_front(int id_, const Bytes& front, Bytes& out) const {
    const auto [x, y, z] = point(id_);
    const std::int8_t* around[27];
    bool limited = false;
    for (int a = x - 1, n = 0; a <= x + 1; ++a)
        for (int b = y - 1; b <= y + 1; ++b)
            for (int c = z - 1; c <= z + 1; ++c, ++n) {
                const bool inside = a >= 0 && b >= 0 && c >= 0 && a < shape_[0] && b < shape_[1] && c < shape_[2];
                const Cell* row = inside ? find(id(a, b, c)) : nullptr;
                around[n] = row && row->row && row->hasFront ? row->front.data() : nullptr;
                limited = limited || (around[n] && (reference_ ? std::memchr(around[n], 1, CELL_SAMPLES) != nullptr : row->limited));
            }
    if (!limited) return false;
    std::array<std::int8_t, 512> stencil;
    if (!reference_) {
        // Two halo samples, one complete row and two more halo samples.
        for (int a = 0; a < 8; ++a)
            for (int b = 0; b < 8; ++b) {
                const int n = ((a + 2) >> 2) * 9 + ((b + 2) >> 2) * 3;
                const int k = ((a + 2) & 3) * 16 + ((b + 2) & 3) * 4;
                auto* row = stencil.data() + 64 * a + 8 * b;
                if (around[n]) std::memcpy(row, around[n] + k + 2, 2); else std::memset(row, 127, 2);
                if (around[n + 1]) std::memcpy(row + 2, around[n + 1] + k, 4); else std::memset(row + 2, 127, 4);
                if (around[n + 2]) std::memcpy(row + 6, around[n + 2] + k, 2); else std::memset(row + 6, 127, 2);
            }
        return filtered_front(front, stencil, out);
    }
    for (int a = 0; a < 8; ++a)
        for (int b = 0; b < 8; ++b)
            for (int c = 0; c < 8; ++c) {
                const std::int8_t* row = around[((a + 2) >> 2) * 9 + ((b + 2) >> 2) * 3 + ((c + 2) >> 2)];
                stencil[64 * a + 8 * b + c] = row ? row[((a + 2) & 3) * 16 + ((b + 2) & 3) * 4 + ((c + 2) & 3)] : 127;
            }
    return clamped_front(front, stencil, out);
}

void Wall::mark(int id_, const std::int8_t* front) {
    const Cell* old = find(id_);
    const std::int8_t* before = old && old->projected ? old->drawn.data() : nullptr;
    int low[3] = {4, 4, 4}, high[3] = {-1, -1, -1};
    for (int k = 0; k < CELL_SAMPLES; ++k) {
        if ((front ? front[k] : 127) == (before ? before[k] : 127)) continue;
        const int at[3] = {k >> 4, k >> 2 & 3, k & 3};
        for (int a = 0; a < 3; ++a) {
            low[a] = std::min(low[a], at[a]);
            high[a] = std::max(high[a], at[a]);
        }
    }
    if (front) {
        Cell& c = cell(id_);
        c.projected = true;
        std::memcpy(c.drawn.data(), front, CELL_SAMPLES);
    } else if (before) cell(id_).projected = false;
    // A new or retired projection can enable the registered pia in an
    // adjacent gap even if its entire distance row is +127.
    if ((before != nullptr) != (front != nullptr)) touch_rim(id_, true);
    else if (high[0] >= 0) touch_rim(id_);
    if (high[0] < 0) return;
    out_.clipCells.push_back(id_);
    out_.clipHeld.push_back(front != nullptr);
    if (front) out_.clipSamples.insert(out_.clipSamples.end(), front, front + CELL_SAMPLES);
    else out_.clipSamples.insert(out_.clipSamples.end(), CELL_SAMPLES, 127);
    // A crossing reads its far end and a gradient two samples away: the tiles within one cell on either side.
    constexpr int WIDTH = TILE * SAMPLES;
    const auto p = point(id_);
    int from[3], to[3];
    for (int a = 0; a < 3; ++a) {
        from[a] = std::max(0, SAMPLES * p[a] + low[a] - 3) / WIDTH;
        to[a] = (SAMPLES * p[a] + high[a] + 2) / WIDTH;
    }
    for (int a = from[0]; a <= to[0]; ++a)
        for (int b = from[1]; b <= to[1]; ++b)
            for (int c = from[2]; c <= to[2]; ++c) dirty_.add(id(a, b, c));
}

void Wall::project() {
    OrderedSet candidates;
    for (const int c : affected_.keys()) candidates.add(c);
    // A changed sign can change the magnitudes made for a neighbouring row.
    for (const int c : affected_.keys()) {
        if (!brain(c)) continue;
        const auto [x, y, z] = point(c);
        for (int a = std::max(0, x - 1); a <= std::min(shape_[0] - 1, x + 1); ++a)
            for (int b = std::max(0, y - 1); b <= std::min(shape_[1] - 1, y + 1); ++b)
                for (int d = std::max(0, z - 1); d <= std::min(shape_[2] - 1, z + 1); ++d) {
                    const Cell* row = find(id(a, b, d));
                    if (row && row->row && row->hasFront) candidates.add(id(a, b, d));
                }
    }
    fronts_.clear();
    const auto cut = leftovers();
    std::unordered_map<int, const Bytes*> cutAt;
    for (const auto& [cell, front] : cut) {
        candidates.add(cell);
        cutAt.emplace(cell, &front);
    }
    affected_.clear();
    for (const int c : candidates.keys()) {
        const Cell* row = find(c);
        Bytes made;
        if (gap(c)) {
            const auto at = cutAt.find(c);
            if (at == cutAt.end()) made = gap_front(c);
            mark(c, at == cutAt.end() ? made.data() : at->second->data());
        } else if (!row || !row->row || !row->hasFront) mark(c, nullptr);
        else if (row->sampled && !row->hasPia && interior_front(c, row->front, made)) mark(c, made.data());
        else {
            made = row->front;
            mark(c, made.data());
        }
    }
}

// ---- The signed samples of the cells [low, high) and one cell around them.
void Wall::sample(const std::array<int, 3>& low, const std::array<int, 3>& high, Field& field) {
    std::array<int, 3> from, to, wide;
    for (int a = 0; a < 3; ++a) {
        field.g0[a] = (low[a] - 1) * SAMPLES;
        field.size[a] = (high[a] - low[a] + 2) * SAMPLES;
        from[a] = std::max(0, low[a] - 1);
        to[a] = std::min(shape_[a], high[a] + 1);
        wide[a] = to[a] - from[a] + 2;
    }
    const std::size_t count = std::size_t(field.size[0]) * field.size[1] * field.size[2];
    field.half = half_;
    field.uncut.assign(count, static_cast<float>(half_));
    field.pia.assign(count, static_cast<float>(-half_));
    field.owner.assign(count, -1);
    field.sampled.assign(count, 0);
    // The cells of the box and one more around it, and those with a front within one cell: a cube that crosses the wall
    // needs the side of the pia on all its corners, also where no row describes it.
    const int strideX = wide[1] * wide[2], strideY = wide[2];
    around_.assign(std::size_t(wide[0]) * strideX, nullptr);
    beside_.assign(around_.size(), 0);
    for (int x = std::max(0, from[0] - 1); x < std::min(shape_[0], to[0] + 1); ++x)
        for (int y = std::max(0, from[1] - 1); y < std::min(shape_[1], to[1] + 1); ++y)
            for (int z = std::max(0, from[2] - 1); z < std::min(shape_[2], to[2] + 1); ++z) {
                const int at = (x - from[0] + 1) * strideX + (y - from[1] + 1) * strideY + z - from[2] + 1;
                const Cell* c = around_[at] = find(id(x, y, z));
                if (!c || !c->projected) continue;
                for (int a = std::max(x - 1, from[0]); a <= std::min(x + 1, to[0] - 1); ++a)
                    for (int b = std::max(y - 1, from[1]); b <= std::min(y + 1, to[1] - 1); ++b)
                        for (int d = std::max(z - 1, from[2]); d <= std::min(z + 1, to[2] - 1); ++d)
                            beside_[(a - from[0] + 1) * strideX + (b - from[1] + 1) * strideY + d - from[2] + 1] = 1;
            }
    for (int x = from[0]; x < to[0]; ++x)
        for (int y = from[1]; y < to[1]; ++y)
            for (int z = from[2]; z < to[2]; ++z) {
                const int at = (x - from[0] + 1) * strideX + (y - from[1] + 1) * strideY + z - from[2] + 1, cell = id(x, y, z);
                const Cell* c = around_[at];
                const bool row = c && c->row;
                if (!row && !beside_[at] && !brain(cell)) continue;
                const bool measured = (row && c->sampled) || gap(cell);
                const std::int8_t *p = rest_pia(cell), *d = c && c->projected ? c->drawn.data() : nullptr;
                for (int a = 0, k = 0; a < SAMPLES; ++a)
                    for (int b = 0; b < SAMPLES; ++b) {
                        int i = field.index(SAMPLES * x - field.g0[0] + a, SAMPLES * y - field.g0[1] + b, SAMPLES * z - field.g0[2]);
                        for (int e = 0; e < SAMPLES; ++e, ++k, ++i) {
                            field.owner[i] = cell;
                            field.sampled[i] = measured;
                            field.pia[i] = p ? distance_[p[k] + 128] : static_cast<float>(half_);
                            if (d) field.uncut[i] = distance_[d[k] + 128];
                        }
                    }
            }
}

// ---- Interior tiles.
void Wall::Stencil::take(Field& field, std::vector<std::int32_t>& from, bool reference) {
    cubes.swap(from);
    needed.fill(0);
    owned.fill(0);
    for (const int i : cubes) {
        const int start = i / SIDE, mask = 0b111111 << (i % SIDE - 2);
        for (int x = start - 2 * SIDE; x <= start + 3 * SIDE; x += SIDE)
            for (int row = x - 2; row <= x + 3; ++row) needed[row] = static_cast<std::uint16_t>(needed[row] | mask);
    }
    // Each cell supplies all four samples of its row or none.
    const int step = reference ? 1 : SAMPLES, mask = (1 << step) - 1;
    for (int row = 0; row < SIDE * SIDE; ++row) {
        if (!needed[row]) continue;
        for (int bit = 0; bit < SIDE; bit += step)
            if (field.owner[row * SIDE + bit] != -1) owned[row] |= std::uint16_t(needed[row] & (mask << bit));
    }
    uncut.swap(field.uncut);
    pia.swap(field.pia);
}

bool Wall::Stencil::matches(const Field& field, const std::vector<std::int32_t>& other) const {
    if (cubes != other) return false;
    for (int row = 0; row < SIDE * SIDE; ++row)
        for (int bit = 0; bit < SIDE; ++bit) {
            const int i = row * SIDE + bit;
            if (needed[row] >> bit & 1 && (uncut[i] != field.uncut[i] || pia[i] != field.pia[i] ||
                                           (owned[row] >> bit & 1) != (field.owner[i] != -1))) return false;
        }
    return true;
}

// Marching tetrahedra on cubes strictly inside the pia. A corner starts seven Kuhn edges or is an exact zero (slot 7).
void Wall::tile_surface(const Field& field, const std::vector<std::int32_t>& cubes, WallBuild::Tile& tile) {
    auto& out = out_.tile;
    const float* u = field.uncut.data();
    const std::size_t firstVertex = out.owners.size(), firstNode = out.nodeOwners.size(), firstIndex = out.wall.size();
    std::fill(edge_.begin(), edge_.end(), -1);
    std::fill(node_.begin(), node_.end(), -1);
    std::fill(sloped_.begin(), sloped_.end(), std::uint8_t(0));
    xyz_.clear();
    const auto node = [&](int i) {
        if (node_[i] < 0) {
            node_[i] = static_cast<std::int32_t>(out.nodeOwners.size() - firstNode);
            const int at[3] = {i / (SIDE * SIDE), i / SIDE % SIDE, i % SIDE};
            for (int a = 0; a < 3; ++a) out.nodePositions.push_back(static_cast<float>(field.coordinate(at[a], a)));
            out.nodeOwners.push_back(field.owner[i]);
        }
        return node_[i];
    };
    const auto slope = [&](int i) {
        if (!sloped_[i]) {
            sobel(u, i, SIDE * SIDE, SIDE, &slopes_[3 * i]);
            sloped_[i] = 1;
        }
        return &slopes_[3 * i];
    };
    const auto vertex = [&](int a, int b) {
        if (a > b) std::swap(a, b);
        if (u[a] == 0.f) b = a;
        else if (u[b] == 0.f) a = b;
        int key;
        if (reference_) {
            int slot = 7;
            if (a != b)
                for (slot = 0; CORNERS[slot + 1] != b - a;) ++slot;
            key = 8 * a + slot;
        } else {
            const int d = b - a;
            // A corner offset is 256*x + 16*y + z. Pack its three bits.
            const int bits = (d & 1) | ((d >> 3) & 2) | ((d >> 6) & 4);
            key = EDGES[a] + (d ? bits - 1 : 7);
        }
        std::int32_t& v = edge_[key];
        if (v >= 0) return v;
        v = static_cast<std::int32_t>(xyz_.size() / 3);
        const double t = a == b ? 0. : crossing_fraction(u, a, b, field.half), s = 1. - t;
        const int na = node(a), nb = node(b);
        out.vertexNodes.insert(out.vertexNodes.end(), {na, a == b ? -1 : nb, -1, -1});
        out.vertexWeights.insert(out.vertexWeights.end(), {static_cast<float>(s), static_cast<float>(t), 0.f, 0.f});
        const float *ga = slope(a), *gb = slope(b);
        const float *ca = &out.nodePositions[3 * (firstNode + na)], *cb = &out.nodePositions[3 * (firstNode + nb)];
        double p[3], g[3];
        for (int k = 0; k < 3; ++k) {
            p[k] = s * ca[k] + t * cb[k];
            g[k] = s * ga[k] + t * gb[k];
        }
        double length = hypot3(g[0], g[1], g[2]);
        if (length == 0.) length = 1.;
        for (int k = 0; k < 3; ++k) {
            xyz_.push_back(p[k]);
            out.positions.push_back(static_cast<float>(p[k]));
            out.normals.push_back(static_cast<float>(-g[k] / length));
        }
        out.owners.push_back(id(static_cast<int>(std::floor(p[0] + .5)), static_cast<int>(std::floor(p[1] + .5)), static_cast<int>(std::floor(p[2] + .5))));
        return v;
    };
    for (const int base : cubes) {
        int signs = 0, ids[4];
        for (int k = 0; k < 8; ++k) signs |= (u[base + CORNERS[k]] > 0.f) << k;
        for (const Section& s : sections(signs)) {
            for (int k = 0; k < s.count; k += 2) ids[k / 2] = vertex(base + CORNERS[s.ends[k]], base + CORNERS[s.ends[k + 1]]);
            const bool quad = s.count == 8;
            for (int j = 0; j < (quad ? 2 : 1); ++j) {
                const std::uint32_t p = ids[0], q = ids[j == 0 ? 1 : 3], r = ids[j == 0 && quad ? 3 : 2];
                if (p == q || q == r || r == p) continue;
                const double *P = &xyz_[3 * p], *Q = &xyz_[3 * q], *R = &xyz_[3 * r];
                const double ux = Q[0] - P[0], uy = Q[1] - P[1], uz = Q[2] - P[2], wx = R[0] - P[0], wy = R[1] - P[1], wz = R[2] - P[2];
                const double dot = (uy * wz - uz * wy) * s.out[0] + (uz * wx - ux * wz) * s.out[1] + (ux * wy - uy * wx) * s.out[2];
                if (dot >= 0.) out.wall.insert(out.wall.end(), {p, q, r});
                else out.wall.insert(out.wall.end(), {p, r, q});
            }
        }
    }
    tile.vertices = static_cast<std::int32_t>(out.owners.size() - firstVertex);
    tile.nodes = static_cast<std::int32_t>(out.nodeOwners.size() - firstNode);
    tile.triangles = static_cast<std::int32_t>((out.wall.size() - firstIndex) / 3);
}

// Tissue colour and depth under the registered pia of the vertices from `from` on.
void Wall::attributes(TissueTable& table, WallBuild::Vertices& out, std::size_t from) {
    const std::size_t count = out.owners.size() - from;
    const float* p = out.positions.data() + 3 * from;
    std::vector<float> tint, tissue;
    table.update(tissue_, p, out.normals.data() + 3 * from, count, tint, tissue);
    append(out.tint, tint);
    append(out.tissue, tissue);
    const double reach = 8. / spacing_;
    std::array<int, 3> last{};
    double heights[8]{};
    for (std::size_t v = 0; v < count; ++v) {
        const double x = p[3 * v], y = p[3 * v + 1], z = p[3 * v + 2];
        const int i = static_cast<int>(std::floor(x)), j = static_cast<int>(std::floor(y)), k = static_cast<int>(std::floor(z));
        // Repeated cells are common in canonical vertex order. Keep all
        // eight signed depths and interpolate with each point's own weights.
        const bool read = reference_ || !v || i != last[0] || j != last[1] || k != last[2];
        if (read) last = {i, j, k};
        int corner = 0;
        double d = 0.;
        for (int a = i; a <= i + 1; ++a)
            for (int b = j; b <= j + 1; ++b)
                for (int c = k; c <= k + 1; ++c) {
                    if (read) {
                        const int key = (a * (shape_[1] + 2) + b) * (shape_[2] + 2) + c;
                        int at = cornerAt_.get(key);
                        if (at < 0) {
                            const double h = depth_.depth(a, b, c, reach);
                            at = static_cast<int>(corners_.size());
                            corners_.push_back(std::isnan(h) ? reach : h);
                            cornerAt_.set(key, at);
                        }
                        heights[corner] = corners_[at];
                    }
                    d += heights[corner++] * (1. - std::fabs(x - a)) * (1. - std::fabs(y - b)) * (1. - std::fabs(z - c));
                }
        out.depth.push_back(static_cast<float>(std::max(0., d * spacing_)));
    }
}

// Find all mixed cubes in one tile before touching its 16³ padded
// distance fields. Mark nonpositive samples, including exact zeros.
// The 9th sample along each axis belongs to the next cell.
void Wall::mixed_cubes(const std::array<int, 3>& low) {
    std::uint16_t rows[9 * 9]{};
    for (int x = 0; x <= TILE && low[0] + x < shape_[0]; ++x)
        for (int y = 0; y <= TILE && low[1] + y < shape_[1]; ++y)
            for (int z = 0; z <= TILE && low[2] + z < shape_[2]; ++z) {
                const Cell* c = find(id(low[0] + x, low[1] + y, low[2] + z));
                if (!c || !c->projected) continue;
                for (int a = 0; a < (x == TILE ? 1 : SAMPLES); ++a)
                    for (int b = 0; b < (y == TILE ? 1 : SAMPLES); ++b) {
                        const auto* d = c->drawn.data() + 16 * a + 4 * b;
                        const int mask = (d[0] <= 0) | ((d[1] <= 0) << 1) | ((d[2] <= 0) << 2) | ((d[3] <= 0) << 3);
                        rows[(4 * x + a) * 9 + 4 * y + b] |= std::uint16_t(mask << (4 * z));
                    }
            }
    for (int a = 0; a < 8; ++a)
        for (int b = 0; b < 8; ++b) {
            const auto* d = rows + a * 9 + b;
            const int cut = d[0] | d[1] | d[9] | d[10], kept = 511 ^ (d[0] & d[1] & d[9] & d[10]);
            int mixed = (cut | (cut >> 1)) & (kept | (kept >> 1)) & 255;
            for (int k = 0; mixed; ++k, mixed >>= 1)
                if (mixed & 1) tileCubes_.push_back(((a + SAMPLES) * SIDE + b + SAMPLES) * SIDE + k + SAMPLES);
        }
}

void Wall::build_tile(int key) {
    std::array<int, 3> low = point(key), high;
    for (int a = 0; a < 3; ++a) {
        low[a] *= TILE;
        high[a] = low[a] + TILE;
    }
    const Field& field = tileField_;
    out_.counts.latticePoints += POINTS;
    tileCubes_.clear();
    std::vector<std::int32_t> rim;
    if (!reference_ && static_cast<float>(quantum_) > 0.f) {
        mixed_cubes(low);
        if (!tileCubes_.empty()) sample(low, high, tileField_);
        std::size_t n = 0;
        for (const int i : tileCubes_) {
            int inside = 0;
            for (const int c : CORNERS) inside += field.pia[i + c] > 0.f;
            if (inside == 8) tileCubes_[n++] = i;
            else if (inside) rim.insert(rim.end(), {field.g0[0] + i / (SIDE * SIDE), field.g0[1] + i / SIDE % SIDE, field.g0[2] + i % SIDE});
        }
        tileCubes_.resize(n);
    } else {
        sample(low, high, tileField_);
        for (int x = SAMPLES; x < SIDE - SAMPLES; ++x)
            for (int y = SAMPLES; y < SIDE - SAMPLES; ++y)
                for (int z = SAMPLES; z < SIDE - SAMPLES; ++z) {
                    const int i = field.index(x, y, z);
                    int material = 0, inside = 0;
                    for (const int c : CORNERS) {
                        material += field.uncut[i + c] > 0.f;
                        inside += field.pia[i + c] > 0.f;
                    }
                    if (material == 0 || material == 8 || inside == 0) continue;
                    if (inside == 8) tileCubes_.push_back(i);
                    else rim.insert(rim.end(), {field.g0[0] + x, field.g0[1] + y, field.g0[2] + z});
                }
    }
    int at = boundaryAt_.get(key);
    if (!rim.empty() || (at >= 0 && !boundary_[at].cubes.empty())) {
        out_.rim = true;
        if (at < 0) {
            at = static_cast<int>(boundary_.size());
            boundary_.push_back({key, {}});
            boundaryAt_.set(key, at);
        }
        boundaryCount_ += int(!rim.empty()) - int(!boundary_[at].cubes.empty());
        boundary_[at].cubes = std::move(rim);
    }
    at = liveAt_.get(key);
    Live* live = at < 0 ? nullptr : &live_[at];
    if (tileCubes_.empty()) {
        // The halo of an edit often reaches empty tiles: only one that had a mesh is reported, once.
        if (!live || !live->stencil) return;
        *live = Live{};
        --liveCount_;
        out_.tiles.push_back({key, 0, 0, 0});
        return;
    }
    if (live && live->stencil && live->stencil->matches(field, tileCubes_)) return;
    if (!live) {
        liveAt_.set(key, static_cast<int>(live_.size()));
        live_.emplace_back();
        live = &live_.back();
    }
    if (!live->stencil) {
        live->stencil = std::make_unique<Stencil>();
        ++liveCount_;
    }
    WallBuild::Tile tile;
    tile.key = key;
    const std::size_t from = out_.tile.owners.size();
    tile_surface(field, tileCubes_, tile);
    attributes(live->tissue, out_.tile, from);
    live->stencil->take(tileField_, tileCubes_, reference_);
    out_.tiles.push_back(tile);
}

// ---- Rims. Openings whose clip boxes meet are one surface: a closed edge is welded as a whole.
// Changes accumulate through tile-only builds. Clip the set to the box
// that is actually resident, including its one-cell padding.
void Wall::touch_rim(int cell, bool neighbours) {
    if (sampledRim_.empty()) return;
    const auto p = point(cell);
    const int r = neighbours ? 1 : 0;
    int lo[3], hi[3];
    for (int a = 0; a < 3; ++a) {
        lo[a] = std::max({0, p[a] - r, rimField_.g0[a] / SAMPLES});
        hi[a] = std::min({shape_[a], p[a] + r + 1, (rimField_.g0[a] + rimField_.size[a]) / SAMPLES});
    }
    for (int x = lo[0]; x < hi[0]; ++x)
        for (int y = lo[1]; y < hi[1]; ++y)
            for (int z = lo[2]; z < hi[2]; ++z) rimEdits_.add(id(x, y, z));
}

void Wall::patch_rim(RimState& state, std::vector<int>& changed) {
    auto& f = rimField_;
    f.uncut.swap(state.uncut);
    f.pia.swap(state.pia);
    for (const int cell : rimEdits_.keys()) {
        const auto [x, y, z] = point(cell);
        const Cell* c = find(cell);
        const bool row = c && c->row;
        const auto* d = c && c->projected ? c->drawn.data() : nullptr;
        bool present = row || d != nullptr || brain(cell);
        if (!present) {
            for (int i = std::max(0, x - 1); !present && i < shape_[0] && i <= x + 1; ++i)
                for (int j = std::max(0, y - 1); !present && j < shape_[1] && j <= y + 1; ++j)
                    for (int k = std::max(0, z - 1); !present && k < shape_[2] && k <= z + 1; ++k) {
                        const Cell* other = find(id(i, j, k));
                        present = other && other->projected;
                    }
        }
        const auto* p = present ? rest_pia(cell) : nullptr;
        const bool measured = present && ((row && c->sampled) || gap(cell));
        for (int i = 0, k = 0; i < SAMPLES; ++i)
            for (int j = 0; j < SAMPLES; ++j) {
                int at = f.index(x * SAMPLES - f.g0[0] + i, y * SAMPLES - f.g0[1] + j, z * SAMPLES - f.g0[2]);
                for (int l = 0; l < SAMPLES; ++l, ++k, ++at) {
                    const float cut = d ? distance_[d[k] + 128] : static_cast<float>(half_);
                    const float pia = p ? distance_[p[k] + 128] : static_cast<float>(present ? half_ : -half_);
                    f.owner[at] = present ? cell : -1;
                    f.sampled[at] = measured;
                    if (f.uncut[at] != cut) changed.push_back(at);
                    else if (f.pia[at] != pia) changed.push_back(~at);
                    f.uncut[at] = cut;
                    f.pia[at] = pia;
                }
            }
    }
}

void Wall::build_rims() {
    std::vector<Region> regions;
    std::vector<std::int32_t> tiles;
    for (const auto& b : boundary_)
        if (!b.cubes.empty()) tiles.push_back(b.tile);
    std::sort(tiles.begin(), tiles.end());
    constexpr int REACH = 3;
    for (const int tile : tiles) {
        Region grown{{tile}, point(tile), point(tile)};
        for (std::size_t i = 0; i < regions.size();) {
            const Region& r = regions[i];
            bool apart = false, grew = false;
            for (int a = 0; a < 3; ++a) apart = apart || grown.low[a] > r.high[a] + REACH || grown.high[a] < r.low[a] - REACH;
            if (apart) {
                ++i;
                continue;
            }
            for (int a = 0; a < 3; ++a) {
                grew = grew || r.low[a] < grown.low[a] || r.high[a] > grown.high[a];
                grown.low[a] = std::min(grown.low[a], r.low[a]);
                grown.high[a] = std::max(grown.high[a], r.high[a]);
            }
            append(grown.tiles, r.tiles);
            regions.erase(regions.begin() + static_cast<std::ptrdiff_t>(i));
            if (grew) i = 0;
        }
        regions.push_back(std::move(grown));
    }
    for (auto& r : regions) std::sort(r.tiles.begin(), r.tiles.end());
    std::sort(regions.begin(), regions.end(), [](const Region& a, const Region& b) { return a.tiles[0] < b.tiles[0]; });

    // A split or merged opening has a new name but may keep distant bridges: it is offered every walk there was.
    Walks all;
    for (const auto& rim : rims_) append(all, rim->walks);
    const std::size_t before = rims_.size();
    std::vector<std::unique_ptr<RimState>> next;
    for (const Region& region : regions) {
        const auto held = std::find_if(rims_.begin(), rims_.end(), [&](const auto& r) { return r && r->tiles == region.tiles; });
        std::unique_ptr<RimState> state = held == rims_.end() ? nullptr : std::move(*held);
        const bool known = state != nullptr;
        if (known && std::none_of(region.tiles.begin(), region.tiles.end(), [&](int t) { return dirty_.has(t); })) {
            next.push_back(std::move(state));
            continue;
        }
        std::array<int, 3> low{}, high{};
        bool first = true;
        for (const int tile : region.tiles) {
            const auto& cubes = boundary_[boundaryAt_.get(tile)].cubes;
            for (std::size_t i = 0; i < cubes.size(); i += 3, first = false)
                for (int a = 0; a < 3; ++a) {
                    const int c = cubes[i + a] / SAMPLES;
                    low[a] = first ? c - 1 : std::min(low[a], c - 1);
                    high[a] = first ? c + 3 : std::max(high[a], c + 3);
                }
        }
        // A dense replacement costs less as a sequential fill. Also
        // bound the temporary list to at most a quarter of the grid.
        bool patch = known && sampledRim_ == region.tiles && rimEdits_.keys().size() * CELL_SAMPLES <= state->uncut.size() / 4;
        for (int a = 0; patch && a < 3; ++a)
            patch = state->g0[a] == (low[a] - 1) * SAMPLES && state->size[a] == (high[a] - low[a] + 2) * SAMPLES;
        std::vector<int> changed;
        if (patch) patch_rim(*state, changed);
        else {
            sample(low, high, rimField_);
            if (!reference_ && rimField_.uncut.size() <= (1u << 20)) sampledRim_ = region.tiles;
            else sampledRim_.clear();
        }
        rimEdits_.clear();
        out_.counts.latticePoints += static_cast<std::int32_t>(rimField_.uncut.size());
        std::vector<std::int32_t> cubes;
        for (const int tile : region.tiles) {
            const auto& list = boundary_[boundaryAt_.get(tile)].cubes;
            for (std::size_t i = 0; i < list.size(); i += 3)
                cubes.push_back(rimField_.index(list[i] - rimField_.g0[0], list[i + 1] - rimField_.g0[1], list[i + 2] - rimField_.g0[2]));
        }
        std::sort(cubes.begin(), cubes.end());
        if (!known) {
            state = std::make_unique<RimState>();
            state->tiles = region.tiles;
        }
        RimSurface surface;
        Walks walks;
        rimBuilder_.build(rimField_, cubes, known ? state->walks : all, *state, surface, walks, patch ? &changed : nullptr);
        out_.counts.reusedWalks += rimBuilder_.walkHits;
        out_.counts.reusedSteps += rimBuilder_.walkSteps;
        if (!known || !same_rim(state->surface, surface)) {
            state->surface = std::move(surface);
            state->walks = std::move(walks);
            ++out_.counts.rebuiltRims;
        }
        next.push_back(std::move(state));
    }
    // A changed interior sample can touch an opening without changing a drawn row of it.
    out_.rim = reset_ || out_.counts.rebuiltRims > 0 || next.size() != before;
    rims_ = std::move(next);
    if (!sampledRim_.empty() && std::none_of(rims_.begin(), rims_.end(), [&](const auto& s) { return s->tiles == sampledRim_; })) {
        sampledRim_.clear();
        rimEdits_.clear();
    }
}

// The rims as one surface, with the vertices and triangles that have no slot yet.
void Wall::join() {
    std::vector<RimPart> parts;
    for (const auto& rim : rims_) {
        const RimSurface& s = rim->surface;
        parts.push_back({s.positions.data(), s.normals.data(), s.pialBary.data(), s.vertexWeights.data(), s.owners.data(), s.pialFace.data(),
                         s.owners.size(), s.wall.data(), s.wall.size() / 3});
    }
    out_.order = writer_->order(parts);
    const auto slot = [](std::int32_t v) { return static_cast<std::uint32_t>(v < 0 ? ~v : v); };
    std::size_t v = 0, f = 0;
    for (const auto& rim : rims_) {
        const RimSurface& s = rim->surface;
        const auto nodes = static_cast<std::int32_t>(out_.edge.nodeOwners.size());
        const auto patch = static_cast<std::uint32_t>(out_.patchFace.size());
        const std::size_t count = s.owners.size();
        for (std::size_t i = 0; i < count; ++i) {
            if (out_.order.vertices[v + i] >= 0) continue;
            const auto push = [&](std::vector<float>& to, const std::vector<float>& from, std::size_t width) {
                to.insert(to.end(), from.begin() + static_cast<std::ptrdiff_t>(width * i), from.begin() + static_cast<std::ptrdiff_t>(width * (i + 1)));
            };
            push(out_.edge.positions, s.positions, 3);
            push(out_.edge.normals, s.normals, 3);
            push(out_.edge.vertexWeights, s.vertexWeights, 4);
            push(out_.pialBary, s.pialBary, 3);
            out_.edge.owners.push_back(s.owners[i]);
            out_.pialFace.push_back(s.pialFace[i]);
        }
        for (std::size_t i = 0; i < s.wall.size(); i += 3)
            if (out_.order.faces[f++] < 0)
                for (std::size_t a = 0; a < 3; ++a) out_.edge.wall.push_back(slot(out_.order.vertices[v + s.wall[i + a]]));
        // Nodes, the patch and the hidden faces keep the numbers of the whole surface.
        append(out_.edge.nodePositions, s.nodePositions);
        append(out_.edge.nodeOwners, s.nodeOwners);
        for (const int n : s.vertexNodes) out_.edge.vertexNodes.push_back(n < 0 ? n : n + nodes);
        append(out_.patchFace, s.patchFace);
        append(out_.patchBary, s.patchBary);
        append(out_.patchSourceFaces, s.patchSourceFaces);
        append(out_.hidden, s.hidden);
        for (const auto t : s.patchTriangles) out_.patchTriangles.push_back(t + patch);
        for (const int w : s.wallVertex) out_.wallVertex.push_back(w < 0 ? w : w + static_cast<std::int32_t>(v));
        v += count;
    }
}

const WallBuild& Wall::build() {
    out_ = WallBuild{};
    out_.reset = out_.rim = reset_;
    project();
    for (const int key : dirty_.keys()) build_tile(key);
    if (out_.rim) build_rims();
    if (out_.rim) {
        join();
        if (out_.edge.owners.empty()) rimTissue_.reset();
        else {
            if (!rimTissue_) rimTissue_ = std::make_unique<TissueTable>();
            attributes(*rimTissue_, out_.edge, 0);
        }
    }
    // Both memos are pure or nearly so; a long cut must not keep all of its history. The floor serves small cuts, whose
    // few tiles stand in the reach of far more exterior cells than they hold.
    const int tiles = liveCount_ + boundaryCount_;
    const std::size_t blocks = tiles ? static_cast<std::size_t>(std::max(tiles, 128)) : 0;
    if (corners_.size() > blocks * (TILE + 3) * (TILE + 3) * (TILE + 3)) {
        cornerAt_.clear();
        corners_.clear();
    }
    if (exterior_.size() > blocks * (TILE + 2) * (TILE + 2) * (TILE + 2)) {
        exteriorAt_.clear();
        exterior_.clear();
    }
    WallCounts& n = out_.counts;
    n.rows = static_cast<std::int32_t>(out_.clipCells.size());
    for (const auto& rim : rims_) {
        const RimSurface& s = rim->surface;
        if (out_.rim) {
            n.vertices += static_cast<std::int32_t>(s.owners.size());
            n.wallTriangles += static_cast<std::int32_t>(s.wall.size() / 3);
            n.patchTriangles += static_cast<std::int32_t>(s.patchTriangles.size() / 3);
            n.hiddenTriangles += static_cast<std::int32_t>(s.hidden.size());
            n.weldTriangles += s.weldTriangles;
        }
        n.pialLoops += s.pialLoops;
        n.wallLoops += s.wallLoops;
        n.weldedLoops += s.weldedLoops;
        n.flippedLoops += s.flippedLoops;
        n.rimVertices += s.rimVertices;
        n.rimFallbacks += s.rimFallbacks;
        n.rimEstimatedNormals += s.rimEstimatedNormals;
    }
    for (const auto& tile : out_.tiles) {
        n.vertices += tile.vertices;
        n.wallTriangles += tile.triangles;
    }
    reset_ = false;
    dirty_.clear();
    return out_;
}

}  // namespace resectionlab::physics::wall
