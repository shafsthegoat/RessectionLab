// Physical section of a declared layer in the material lattice. Distances in millimetres.
// The 4x4 in-plane quadrature columns are clipped exactly along the dominant axis.
// A boundary sample keeps its identity but its weight and centre are those of the clipped interval.
#pragma once

#include <algorithm>
#include <array>
#include <cstdint>
#include <string>
#include "math.hpp"

namespace resectionlab::physics {

struct SectionInput {
    std::uint32_t revision;
    double thicknessMm;
    std::string midSurface, evidence, source;
};

struct Section {
    struct Interval { double fill = 0., shift = 0.; };
    Vec3 point, normal;             // RAS, sign of normal arbitrary
    int axis = 0;
    double half = 0., offset = 0., slope[3] = {};  // relative to source centre, voxel coordinates
    std::uint64_t bits = 0;
    double middle[3] = {};           // of its material, from the cell's centre, in voxels
    Vec3 shift;                      // the same in RAS mm

    Interval clip(int sub) const {
        const double q[] = {(sub/16 - 1.5)*.25, ((sub/4)%4 - 1.5)*.25, (sub%4 - 1.5)*.25};
        const double d = offset - (slope[0]*q[0] + slope[1]*q[1] + slope[2]*q[2]);
        const double a = std::max(-.125, d-half), b = std::min(.125, d+half);
        return b-a > 1.e-12 ? Interval{4.*(b-a), .5*(a+b)} : Interval{};
    }

    void fill_bits() {
        bits = 0;
        double sum[3] = {}, n = 0.;
        for (int sub=0; sub<64; ++sub) if (const auto part = clip(sub); part.fill) {
            bits |= std::uint64_t(1)<<sub;
            double q[] = {(sub/16-1.5)*.25, ((sub/4)%4-1.5)*.25, (sub%4-1.5)*.25};
            q[axis] += part.shift;
            for (int a=0; a<3; ++a) sum[a] += part.fill*q[a];
            n += part.fill;
        }
        for (int a=0; a<3; ++a) middle[a] = n ? sum[a]/n : 0.;
    }

    // The samples of the cell that are shut to liquid while ``kept`` of the sheet stands. A cell holds one pool, and the sheet
    // has a side to each hand of it: the whole cell is shut, as the label drew it, but for the columns cut through.
    std::uint64_t shut(std::uint64_t kept) const {
        if (!kept) return 0;
        const int step = axis == 0 ? 16 : axis == 1 ? 4 : 1;
        std::uint64_t open = 0;
        for (int sub=0; sub<64; ++sub) if (sub/step%4 == 0) {
            const auto column = (std::uint64_t(1) | std::uint64_t(1)<<step | std::uint64_t(1)<<2*step | std::uint64_t(1)<<3*step) << sub;
            if (bits & column && !(kept & column)) open |= column;
        }
        return ~open;
    }

    // How far (voxels) a point of the cell, in 0..1 on each axis, lies from the sheet's material in the cell.
    double off(const double t[3]) const {
        double out = 0., height = offset;
        for (int a=0; a<3; ++a) {
            out = std::max({out, -t[a], t[a]-1.});
            if (a != axis) height -= slope[a]*(t[a]-.5);
        }
        return std::max(out, std::abs(t[axis]-.5-height)-half);
    }

    double count(std::uint64_t mask) const {
        double n = 0.;
        for (; mask; mask &= mask-1) n += clip(__builtin_ctzll(mask)).fill;
        return n;
    }
};

}  // namespace resectionlab::physics
