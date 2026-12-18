// Solver 3. Sparse multifrontal Cholesky of a frozen free-DOF tangent.
// The lattice separator is one node thick because Hex8 couples adjacent coordinates only.
#pragma once
#include <array>
#include <cstdint>
#include <vector>

namespace resectionlab::physics::softsolve {
struct Matrix {
    std::vector<std::array<std::int64_t,3>> pos;
    std::vector<int> ptr, col, component;
    std::vector<double> val;
    std::vector<std::uint8_t> fixed;
};

class Factor {
    struct Panel {
        std::vector<int> index;
        int width;
        std::vector<double> lower;
    };
    std::vector<Panel> panels;
public:
    std::size_t bytes = 0;
    double ms = 0.;
    explicit Factor(const Matrix& a);
    bool valid() const { return !panels.empty(); }
    void apply(const std::vector<double>& rhs, std::vector<double>& out) const;
};
}
