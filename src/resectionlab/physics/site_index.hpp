// Read-only broad phase for registered_sites at rest. Column coordinates here are continuous
// source voxel indices. The final ray tests and all distances are in patient RAS+ mm in Python.
#pragma once

#include <array>
#include <cstdint>
#include <vector>

#include "math.hpp"

namespace resectionlab::physics {

class SiteIndex {
public:
    using Pair = std::array<std::int64_t, 2>;

    // Arrays are borrowed only during construction. Each face retains its original source id.
    SiteIndex(const float* ijk, std::size_t vertices, const std::uint32_t* faces, std::size_t count,
              const std::int64_t* flap, std::size_t cells, int nx, int ny);
    std::vector<Pair> pairs(const double* origins, std::size_t anchors, const std::int64_t* offsets,
                            std::size_t steps, double halfWidth, bool firstOnly) const;

private:
    struct Face {
        Vec3 a, ab, ac;
        double det;
        std::int64_t id;
    };
    struct Bound {
        double z, x0, x1, y0, y1;
        std::size_t face;
    };
    int nx_, ny_;
    std::vector<int> keys_;
    std::vector<std::vector<Bound>> columns_;
    std::vector<Face> faces_;
};

}  // namespace resectionlab::physics
