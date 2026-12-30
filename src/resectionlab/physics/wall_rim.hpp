// The rim of the native cavity wall: where the cut meets the registered pia, the wall is marched on the signed samples,
// clipped to the pia, joined to the clipped pial patch and welded to it loop by loop. One opening is one RimState.
// Reference: desktop/src/viewer/materialBoundarySurface.ts, `bandSurfaceSteps` on native rows (pia-clipped-v2).
#pragma once

#include <array>
#include <cstdint>
#include <memory>
#include <vector>

#include "wall_parts.hpp"
#include "wall_table.hpp"

namespace resectionlab::physics::wall {

constexpr int SAMPLES = 4;   // sub-samples per cell and axis

using Point = std::array<double, 3>;

// Signed samples on a box of sub-sample centres. `uncut` > 0 is material, `pia` > 0 is inside the registered pia.
struct Field {
    std::array<int, 3> g0{}, size{};
    double half = 0.;   // the clamp of the stored distances
    std::vector<float> uncut, pia;
    std::vector<std::int32_t> owner;
    std::vector<std::uint8_t> sampled;
    double coordinate(int l, int axis) const { return (g0[axis] + l + .5) / SAMPLES - .5; }
    int index(int x, int y, int z) const { return (x * size[1] + y) * size[2] + z; }
};

// The registered pia at rest in voxel coordinates, and the faces around each vertex.
struct Pia {
    const float* positions = nullptr;
    const std::uint32_t* triangles = nullptr;
    std::size_t vertices = 0, faces = 0;
    std::vector<std::int32_t> ringStart, ringFaces;
    void set(const float* p, std::size_t nv, const std::uint32_t* t, std::size_t nf);
};

// The triangles of one cube for the signs of its eight corners: the edges crossed by each tetrahedron and the direction
// out of the material.
struct Section {
    int count = 0;   // edge ends: 6 or 8
    std::array<std::uint8_t, 8> ends{};
    std::array<double, 3> out{};
};
const std::vector<Section>& sections(int signs);

double crease_height(const float* values, int a, int b, double t, double half);
// Where the signed samples cross zero between two neighbouring nodes, as a fraction from a.
double crossing_fraction(const float* uncut, int a, int b, double half);
// The Sobel gradient at a node at least two nodes inside the box (plane, row: the index steps of x and y).
void sobel(const float* values, int i, int plane, int row, float out[3]);

// One stretch of weld between two closed edges. `strip` counts wall vertices from 0 and rim copies from -1 down.
struct Walk {
    std::vector<Point> rim, wall;
    std::vector<std::int32_t> strip;
    std::size_t greedy = 0;
};
using Walks = std::vector<std::shared_ptr<const Walk>>;

struct RimSurface {
    std::vector<float> positions, normals, vertexWeights, pialBary, nodePositions, patchBary;
    std::vector<std::int32_t> owners, vertexNodes, pialFace, nodeOwners, patchFace, wallVertex;
    std::vector<std::uint32_t> wall, hidden, patchTriangles, patchSourceFaces;
    int pialLoops = 0, wallLoops = 0, weldedLoops = 0, flippedLoops = 0, weldTriangles = 0;
    int rimVertices = 0, rimFallbacks = 0, rimEstimatedNormals = 0;
};

// One source face of the pial patch, a pure function of the face and the samples in its box.
struct ClippedFace {
    std::array<std::int32_t, 6> box{};
    bool near = false, whole = false;   // the cut reaches its box; it removes nothing of the face
    struct Vertex {
        KeyPair key;       // a sub-vertex (b = -1), or the two ends of a crossed edge
        Point bary{};
    };
    std::vector<Vertex> vertices;
    std::vector<std::uint8_t> triangles;
};

// What an opening keeps between builds. Everything but the surface only saves work.
struct RimState {
    std::vector<std::int32_t> tiles;   // its name: the tiles it spans, ascending
    std::array<int, 3> g0{}, size{};
    std::vector<float> uncut, pia;
    Table<std::int32_t> crossingAt, faceAt;
    std::vector<double> crossings;
    std::vector<ClippedFace> faces;
    Walks walks;
    RimSurface surface;
};

class RimBuilder {
public:
    RimBuilder(const Pia& pia, const PialDepth& depth, std::array<int, 3> shape, double spacing);
    // The surface of `field` over the ascending `cubes`. `state` holds the opening's last build (or is new); on return it
    // holds this one, except its surface and walks, which come back in `surface` and `walks`.
    // For an in-place edit a sample index means a change to uncut (two
    // samples of halo), its complement means only the pia changed.
    void build(Field& field, const std::vector<std::int32_t>& cubes, const Walks& previous, RimState& state,
               RimSurface& surface, Walks& walks, const std::vector<int>* changed);
    int walkHits = 0, walkSteps = 0;   // reuse of the last build

private:
    void compare(const Field& field, RimState& state, const std::vector<int>* changed);
    int add_vertex(const Field& field, const std::int32_t* nodes, const double* weights, int count);
    const float* gradient(const Field& field, int node);
    int crossing(const Field& field, int a, int b, const RimState& state);
    void march(const Field& field, const std::vector<std::int32_t>& cubes, RimState& state);
    int restrict_edge(const Field& field, int a, int b);
    void restrict_to_pia(const Field& field);
    double uncut_at(const Field& field, const Point& p) const;
    bool touched(const std::array<std::int32_t, 6>& box, const Field& field) const;
    void clip_face(const Field& field, int face, ClippedFace& out);
    int creator(std::int64_t key, int face, Point& bary);
    void patch(const Field& field, RimState& state, RimSurface& surface, bool sameBox);
    Point rim_gradient(const Field& field, const Point& p, RimSurface& surface) const;
    bool walk_edges(const std::vector<Point>& rim, const std::vector<Point>& wall, const Walks& previous, Walk& out);
    void weld(const Field& field, const Walks& previous, RimSurface& surface, Walks& walks);
    void finish(const Field& field, RimSurface& surface);
    std::vector<std::vector<std::int32_t>> loops(const std::vector<std::int32_t>& triangles, const std::vector<std::uint8_t>& on);

    const Pia& pia_;
    const PialDepth& depth_;
    const std::array<int, 3> shape_;
    const double maxBridge_;

    // Scratch of one build. Vertices stay in double precision until the end.
    std::vector<std::uint8_t> invalid_;
    bool anyDirty_ = false, allDirty_ = false;
    std::array<int, 3> dirtyLow_{}, dirtyHigh_{};
    Table<std::int32_t> vertexAt_{10}, gradientAt_{10}, nextCrossingAt_{10}, nodeAt_{10}, nearFaces_{10}, next_{8}, seen_{8}, loopOf_{8};
    Table<std::uint64_t> edgeAt_{8}, spans_{8}, bucket_{8};
    Table<KeyPair> patchAt_{10};
    std::vector<float> gradients_;
    std::vector<double> nextCrossings_;
    std::vector<double> position_, normal_, weight_, side_;   // 3, 3, 4, 1 per vertex; side: the pial distance
    std::vector<std::int32_t> node_, raw_, wall_;             // 4 per vertex; marched and kept triangles
    std::vector<std::int32_t> patchFace_, patchTriangles_, copyFace_;
    std::vector<double> patchBary_, copyBary_;
    std::vector<std::uint8_t> patchCrossing_, onEdge_;
    std::vector<std::vector<std::int32_t>> pialLoops_;
    std::vector<std::pair<const Walk*, std::size_t>> spanAt_;
    bool spansReady_ = false;
    std::vector<std::uint32_t> boxFaces_;
};

}  // namespace resectionlab::physics::wall
