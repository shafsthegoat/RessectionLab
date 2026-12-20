// Solver 3. Sparse multifrontal Cholesky of a frozen free-DOF tangent.
// The lattice separator is one node thick because Hex8 couples adjacent coordinates only.
#pragma once
#include <array>
#include <cstdint>
#include <vector>
#include <future>
#include <atomic>
#include <memory>
#include "archive.hpp"

namespace resectionlab::physics::softsolve {
struct MatrixView {
    const std::vector<std::array<std::int64_t,3>>& pos;
    const std::vector<int>& ptr;
    const std::vector<int>& col;
    const std::vector<int>& component;
    const std::vector<double>& val;
    const std::vector<std::uint8_t>& fixed;
};
struct Matrix {
    std::vector<std::array<std::int64_t,3>> pos;
    std::vector<int> ptr, col, component;
    std::vector<double> val;
    std::vector<std::uint8_t> fixed;
    std::atomic<bool> cancelled{false};
};

struct Compliance;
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
    explicit Factor(const MatrixView& a, const std::atomic<bool>* cancelled = nullptr);
    bool valid() const { return !panels.empty(); }
    void sweep(std::vector<double>& out, bool reverse) const;
    void forward_columns(std::vector<double>& z, int n) const;
    void apply(const std::vector<double>& rhs, std::vector<double>& out, const Compliance* dual) const;
};

struct Compliance {
    int width = 0;
    std::vector<double> z, lower;
    int project(const Factor& factor, std::vector<double>& x, std::vector<double>& gap,
                const std::vector<double>& k, std::vector<double>& force, const std::vector<double>& old,
                double tolerance, bool project);
    void correct(std::vector<double>& y) const;
};

// Live and pending jobs own immutable copies. The archive needs only the
// numeric blocks: the canonical BSR pattern follows from the region's pieces.
struct FactorJob {
    std::shared_ptr<Matrix> input;
    std::shared_future<std::shared_ptr<const Factor>> result;
    void launch();
};

struct FactorStats {
    double ms = 0., waitMs = 0.;
    std::size_t bytes = 0;
    int launches = 0, waits = 0, discarded = 0;
    int working = 0, projections = 0, sweeps = 0, freeIterations = 0;
    double contactMs = 0., violation = 0., trueResidual = 0.;
};

struct FactorSchedule {
    static constexpr unsigned period = 8, lag = 4;
    unsigned phase = 0;
    FactorJob live, pending;
    void save(Writer& w) const;
    void load(Reader& r, std::size_t nodes);
    void invalidate(FactorStats& stats);
    const Factor* advance(const MatrixView& a, FactorStats& stats);
};
}
