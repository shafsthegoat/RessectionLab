// The cavity wall the page draws, built from the published wall rows (FIELD 6) of one unit after another: interior tiles
// of 2x2x2 cells, and the rims where the cut meets the registered pia. It reads rows, never the World, and keeps its own
// cells, so it may run beside a tick. Same output, bit for bit, as desktop/src/viewer/nativeFrontTiles.ts with
// materialBoundaryCore.ts (gap rows, registered pia, rim in compact slots), which stays the reference.
#pragma once

#include <array>
#include <cstdint>
#include <deque>
#include <memory>
#include <optional>
#include <unordered_map>
#include <vector>

#include "wall_parts.hpp"
#include "wall_rim.hpp"
#include "wall_table.hpp"

namespace resectionlab::physics::wall {

constexpr std::size_t ROW_WORDS = 35;   // flags and label, 2 mask words, 16 of pial distances, 16 of uncut distances
constexpr int CELL_SAMPLES = SAMPLES * SAMPLES * SAMPLES;
using Bytes = std::array<std::int8_t, CELL_SAMPLES>;

struct WallScene {
    std::array<int, 3> shape{};
    double spacing = 1., quantum = 1.;            // mm per cell, mm per distance byte
    const std::uint16_t* labels = nullptr;        // borrowed, as are the arrays of the pia
    std::vector<int> pialLabels, brainLabels;
    std::vector<TissueRegion> tissues;
    const float *positions = nullptr, *normals = nullptr;   // the registered pia at rest, voxel coordinates
    const std::uint32_t* triangles = nullptr;
    std::size_t vertices = 0, faces = 0;
};

// The registered pia (RAS mm) in the voxel coordinates the page holds, and the mm per cell it takes from the grid's affine:
// rasToVoxel, normalsToVoxel and inverseAffine of desktop/src/viewer, in their order of operations.
struct VoxelPia {
    std::vector<float> positions, normals;
    double spacing = 1.;
};
VoxelPia voxel_pia(const std::array<std::array<double, 4>, 3>& affine, const float* positions, const float* normals, std::size_t vertices);

struct WallCounts {
    std::int32_t rows = 0, latticePoints = 0, vertices = 0, wallTriangles = 0, patchTriangles = 0, hiddenTriangles = 0,
                 weldTriangles = 0, pialLoops = 0, wallLoops = 0, weldedLoops = 0, flippedLoops = 0, rimVertices = 0, rimFallbacks = 0,
                 rimEstimatedNormals = 0, rebuiltRims = 0, reusedWalks = 0, reusedSteps = 0;
};

// What changed since the build before. Tile arrays are one after another in the order of `tiles`.
struct WallBuild {
    struct Tile {
        std::int32_t key = 0, vertices = 0, nodes = 0, triangles = 0;   // no vertices: the tile is gone
    };
    struct Vertices {
        std::vector<float> positions, normals, vertexWeights, nodePositions, tint, tissue, depth;
        std::vector<std::int32_t> owners, vertexNodes, nodeOwners;
        std::vector<std::uint32_t> wall;
    };
    bool reset = false, rim = false;
    std::vector<Tile> tiles;
    Vertices tile, edge;                                               // edge: the rims, new slots only
    std::vector<std::int32_t> pialFace, patchFace, wallVertex;
    std::vector<float> pialBary, patchBary;
    std::vector<std::uint32_t> patchTriangles, patchSourceFaces, hidden;
    RimOrder order{};
    std::vector<std::int32_t> clipCells;                               // cells whose clip samples changed
    std::vector<std::uint8_t> clipHeld;                                // 0: the cell has none any more
    std::vector<std::int8_t> clipSamples;
    WallCounts counts;
};

// The build as the bytes a unit carries (docs/episode-stream-contract.md), little endian: RECORD_VERSION, reset, rim, the
// counts in order, sequence, vertexWrites, faceWrites, vertexLimit and faceLimit of the slot order, the number of columns
// and the length of each; then the columns, each padded to four bytes. desktop/src/viewer/nativeWallRecord.ts reads it.
constexpr std::int32_t RECORD_VERSION = 1;
std::vector<std::uint8_t> wall_record(const WallBuild& build);

class Wall {
public:
    explicit Wall(const WallScene& scene);
    static bool fits(const std::array<int, 3>& shape);   // a sample's index, one step off the grid too, is an int
    void restart();   // no rows again; the scene's own tables stay
    // Row edits in the order of the record: dropped cells, then rows set. A negative key is a gap row.
    void stage(const std::int32_t* keys, const std::uint32_t* rows, std::size_t count, const std::int32_t* dropped, std::size_t drops);
    const WallBuild& build();

private:
    struct Cell {
        bool row = false, sampled = false, hasPia = false, hasFront = false, projected = false, limited = false;
        Bytes pia, front, drawn;    // the row's two distances, and the front as projected
    };
    // Everything a tile's mesh was made from; an equal stencil keeps the mesh.
    struct Stencil {
        std::vector<std::int32_t> cubes;
        std::vector<float> uncut, pia;
        std::array<std::uint16_t, 256> needed{}, owned{};
        void take(Field& field, std::vector<std::int32_t>& cubes, bool reference);
        bool matches(const Field& field, const std::vector<std::int32_t>& cubes) const;
    };
    // A step off the grid's x faces gives a cell outside it: the page's arithmetic, and no brain.
    std::array<int, 3> point(int cell) const { return {floor_div(cell, plane_), floor_div(cell, shape_[2]) % shape_[1], cell % shape_[2]}; }
    int id(int x, int y, int z) const { return (x * shape_[1] + y) * shape_[2] + z; }
    const Cell* find(int cell) const {
        const int at = cellAt_.get(cell);
        return at < 0 ? nullptr : &cells_[at];
    }
    Cell& cell(int id);
    bool brain(int cell) const { return cell >= 0 && cell < shape_[0] * plane_ && brain_[labels_[cell]] != 0; }
    bool gap(int cell) const;
    Bytes gap_front(int cell) const;
    void update(int key, const std::uint32_t* row);
    const std::int8_t* rest_pia(int cell);
    const std::int8_t* front(int cell);
    std::vector<std::pair<int, Bytes>> leftovers();
    bool interior_front(int cell, const Bytes& front, Bytes& out) const;
    void mark(int cell, const std::int8_t* front);
    void project();
    void sample(const std::array<int, 3>& low, const std::array<int, 3>& high, Field& field);
    void tile_surface(const Field& field, const std::vector<std::int32_t>& cubes, WallBuild::Tile& tile);
    void attributes(TissueTable& table, WallBuild::Vertices& out, std::size_t from);
    void mixed_cubes(const std::array<int, 3>& low);
    void build_tile(int key);
    void touch_rim(int cell, bool neighbours = false);
    void patch_rim(RimState& state, std::vector<int>& changed);
    void build_rims();
    void join();

    std::array<int, 3> shape_;
    int plane_;
    double spacing_, quantum_, half_;
    const std::uint16_t* labels_;
    std::vector<std::uint8_t> pial_, brain_;
    std::array<float, 256> distance_;    // a stored byte in mm
    PialDepth depth_;
    Pia pia_;
    const bool reference_;
    TissueField tissue_;
    RimBuilder rimBuilder_;
    std::optional<RimWriter> writer_{std::in_place, reference_};

    Table<std::int32_t> cellAt_{10}, gapAt_, exteriorAt_{10}, boundaryAt_, liveAt_, cornerAt_{10};
    std::deque<Cell> cells_;
    std::vector<std::vector<std::pair<std::int32_t, Bytes>>> gaps_;     // per gap cell, the front of each donor row
    std::vector<Bytes> exterior_;                                       // pial distances of cells no row describes
    std::vector<double> corners_;                                       // pial depth at cell corners
    OrderedSet affected_, dirty_;
    struct Boundary {               // the cubes of one tile that meet the pia, x y z each; none: no longer
        int tile = 0;
        std::vector<std::int32_t> cubes;
    };
    std::vector<Boundary> boundary_;
    struct Live {
        std::unique_ptr<Stencil> stencil;
        TissueTable tissue;
    };
    std::vector<Live> live_;
    int liveCount_ = 0, boundaryCount_ = 0;
    std::vector<std::unique_ptr<RimState>> rims_;
    std::unique_ptr<TissueTable> rimTissue_;
    std::unordered_map<int, Bytes> fronts_;                             // united gap fronts of one projection
    bool reset_ = true;
    Field tileField_, rimField_;
    // Only the last opening owns the scratch owner and sampling columns.
    // Its signed fields live in RimState between builds.
    std::vector<std::int32_t> sampledRim_;
    OrderedSet rimEdits_;
    WallBuild out_;

    // Scratch of one tile.
    std::vector<std::int32_t> edge_, node_, tileCubes_;
    std::vector<float> slopes_;
    std::vector<std::uint8_t> sloped_, beside_;
    std::vector<const Cell*> around_;
    std::vector<double> xyz_;
};

}  // namespace resectionlab::physics::wall
