// The self-contained parts of the native cavity wall (wall.hpp): each is a pure function of its inputs and its own history.
// Arrays are what the TypeScript holds: positions and normals in single precision, voxel coordinates (cell centres at integers).
#pragma once
#include <array>
#include <cstddef>
#include <cstdint>
#include <memory>
#include <vector>

namespace resectionlab::physics::wall {

// Parcel 1: desktop/src/viewer/pialDepthIndex.ts (depth and inBox only; nearestFace is not used by the band).
class PialDepth {
public:
    // Borrowed for the life of the object: vertices*3, vertices*3, faces*3.
    PialDepth(const float* positions, const float* normals, std::size_t vertices, const std::uint32_t* triangles, std::size_t faces);
    ~PialDepth();
    // Signed distance in voxel units; NaN is the TypeScript's null. reach may be infinite.
    double depth(double x, double y, double z, double reach) const;
    // Every face of every leaf whose bounds meet the box (the leaves are three-mesh-bvh's: same tree), and their vertices, both ascending.
    void in_box(const double lo[3], const double hi[3], std::vector<std::uint32_t>& vertices, std::vector<std::uint32_t>& faces) const;
private:
    struct Tree;
    std::unique_ptr<Tree> tree_;
};

// Parcel 2: desktop/src/viewer/cavityTissue.ts, the nativeFront path of TissueClassField and NativeTissueTable (refine = false: no DeepProbes).
struct TissueRegion { int id; int tissue; };   // tissue: index in TISSUE_CLASSES, or -1; the name rules stay with the caller
class TissueField {
public:
    TissueField(const std::uint16_t* labels, std::array<int, 3> shape, const std::vector<TissueRegion>& regions);
    ~TissueField();
    struct Blocks;
    std::unique_ptr<Blocks> blocks;
};
class TissueTable {   // one per tile and one for the rim
public:
    // normals point OUT of the tissue, as in the surface. tint 3*count, tissue 4*count. Returns the rows reused.
    int update(TissueField& field, const float* positions, const float* normals, std::size_t count, std::vector<float>& tint, std::vector<float>& tissue);
private:
    std::vector<std::uint32_t> slots_;
    std::vector<std::int32_t> keys_;
    std::vector<float> values_;
};

// Parcel 3: RimWriter of desktop/src/viewer/nativeRimSlots.ts (RimReader stays in the page).
struct RimPart {   // the canonical surface of one opening
    const float *positions, *normals, *pialBary, *vertexWeights;   // 3, 3, 3, 4 per vertex
    const std::int32_t *owners, *pialFace;
    std::size_t vertices;
    const std::uint32_t* wall;
    std::size_t faces;
};
struct RimOrder {
    std::int32_t sequence, vertexWrites, faceWrites, vertexLimit, faceLimit;
    std::vector<std::int32_t> vertices, faces;
};
class RimWriter {
public:
    RimWriter();
    ~RimWriter();
    RimOrder order(const std::vector<RimPart>& parts);
private:
    struct Slots;
    std::unique_ptr<Slots> vertices_, faces_;
    std::int32_t sequence_ = 0;
};

}  // namespace resectionlab::physics::wall
