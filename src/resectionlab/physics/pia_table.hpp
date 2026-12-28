// Immutable rest material of pia-clipped-v1. All arrays are borrowed, C-contiguous and read only for the
// duration of the build. Coordinates are registered, undeformed patient RAS+ millimetres.
#pragma once

#include <array>
#include <cstdint>
#include <vector>

#include "scene.hpp"

namespace resectionlab::physics {

struct PiaInput {
    const std::uint16_t* labels;
    std::array<std::int64_t, 3> shape;
    const double* affine;               // row-major 4 x 4
    std::vector<std::uint16_t> regions;
    const double* triangles;            // (faces, 3, 3), in source face order
    const bool* trusted;                // source support and consistent, closed neighbourhood
    std::size_t faces;
    const std::int64_t* order;          // source centroid tree's leaf permutation (16th-neighbour ties)
    int leafSize;
    int orientation;
    double extent, limit, clamp, quantum;
};

// Writes only piaCells and piaValues. MaterialGrid derives its rest masks from positive bytes.
void build_pia_table(const PiaInput& in, int workers, MaterialSceneInput& out);

}  // namespace resectionlab::physics
