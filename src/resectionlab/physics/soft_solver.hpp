// The linear solve of the soft-tissue family (unit U2b): conjugate gradients preconditioned by a piece-aware geometric
// multigrid V-cycle, on an assembled 3x3 block-sparse operator, with a warm start projected on recent solutions.
//
// OPERATOR. Every tick the region's system matrix (the rotated Hex8 tangents of the pieces, the per-node isotropic and
// sliding terms, and the rank terms of holds and active contacts) is assembled into block-sparse rows (BSR, one 3x3
// block per pair of nodes sharing a piece). It equals the matrix-free operator of U2 up to the order of the sums.
//
// HIERARCHY. Level l + 1 agglomerates level l by 2:1 on the element lattice and is piece-aware: the level-l pieces of
// one coarse element that share a node form one coarse piece (separated material stays separated), and the corners
// of two coarse pieces are one coarse node only where a shared fine node interpolates from both. Prolongation is
// trilinear inside the coarse piece a fine node belongs to, so rigid and affine motions of every piece are exact on
// every level; fixed fine dofs (Dirichlet rows, held components) get no interpolation. Level 1's element matrices are
// the Galerkin products of the pieces' unrotated tangents (exact reference projections scaled by the piece moduli),
// rotated by the rotation of the coarse piece's first child, plus the exact projections of the node terms, the rank
// terms and of every piece with a fixed dof; deeper levels are exact Galerkin products. Smoothing: degree-2 Chebyshev
// on 3x3 block Jacobi with the eight-node spectral bound on five or more levels or incomplete coarsening,
// and six power steps on shallower hierarchies that reach the dense threshold. Coarsest level: a dense
// Cholesky per connected component. All of it is rebuilt from the current state every tick (no lagged data), so the
// iterates are a pure function of the archived state.
//
// CG. One conjugate-gradient recursion per connected component (own step lengths, own relative residual to the
// declared tolerance, own iteration count), all sharing each operator and preconditioner pass.
//
// WARM START. The initial guess (the caller's, u + h v) is replaced by the Galerkin projection of the solution on
// span{initial guess, the last few solutions} (A-orthonormalised by modified Gram-Schmidt): never worse in the energy
// norm, and close when the load moves smoothly.
//
// DETERMINISM. Work is split into fixed chunks (by node or by element colour; never by worker count); every chunk
// writes only its own outputs; sums run in a fixed order (element colours in turn, then chunk partials in chunk
// order, then nodes in order per component). Any worker count and any task order give the same bytes.
#pragma once

#include <array>
#include <cstdint>
#include <functional>
#include <memory>
#include <vector>

#include "hex8.hpp"
#include "pool.hpp"
#include "math.hpp"

namespace resectionlab::physics::softsolve {

struct FactorSchedule;
struct FactorStats;
struct Compliance;
using M3 = hex8::M3;
using Mat24 = std::array<double, 576>;   // row major, symmetric

// A rank term on one piece: k (sum_c w_c u_c) w_c (holds, isotropic) or k n n^T (sum_c w_c u_c) w_c (contacts).
struct Rank {
    std::int32_t piece = -1;
    std::int32_t row = -1;  // contact index within a linearization, -1 for a bilateral term
    double w[8] = {};
    double k = 0.;
    bool directional = false;
    double n[3] = {0., 0., 0.};
};

// The values of one tick's system (the topology is given to ``Solver::topology``).
struct PressurePoint {
    int piece = -1;
    double w[8] = {};
    Vec3 normal;
    double k = 0., gap = 0.;
};

struct PatchInput {
    const std::vector<PressurePoint>& points;
    const std::vector<double>& rhs;
    std::vector<double>& x;
    std::vector<std::uint8_t>& active;
    int& nodes;
    std::function<void()> assemble;
};

using Six = std::array<double,6>;
struct Values {
    // Paired contact contributes two diagonal ranks on the multigrid hierarchy.
    // Their negative cross products couple otherwise disjoint components on level zero.
    std::vector<std::array<Rank,2>> pairs;
    // Whitened columns of each eliminated body's coupling to the fine grid.
    std::vector<std::vector<std::pair<std::size_t,Six>>> projection;
    const std::vector<Mat24>* tangent = nullptr;  // full finite-strain element Hessians
    const std::vector<hex8::SpinTangent>* spin = nullptr;
    const std::vector<M3>* rot = nullptr;           // per piece
    const std::vector<double>* mu = nullptr;        // per piece: effective shear modulus
    const std::vector<double>* kappa = nullptr;     // per piece: bulk modulus
    const std::vector<double>* nodeScalar = nullptr;   // per node: isotropic term (N/mm)
    const std::vector<M3>* nodeMatrix = nullptr;    // per node: anisotropic term (N/mm), symmetric
    const std::vector<Rank>* ranks = nullptr;
    const std::vector<std::uint8_t>* fixed = nullptr;   // per dof
    const std::vector<double>* previous = nullptr;
    const std::vector<Mat24>* matrix = nullptr;             // explicit piece matrices ...
    const std::vector<std::int32_t>* matrixOf = nullptr;    // ... and per piece its own, or -1
    std::vector<const std::vector<std::int32_t>*> floating;  // small unsupported components with contact
    bool powerBounds = false;  // reference: six power steps from a fixed start
    bool reference = false;   // separate sparse products and row updates for differential tests
    bool serialCoarseProducts = false;  // S5 sparse product scheduling
    bool separatePasses = false;  // separate smoother and reduction passes, original warm start
    bool scalarKernels = false;   // differential path for sparse products, component reductions and coarse solves
    bool singleGramSchmidt = false;   // reference: the warm start's former single Gram-Schmidt pass
    FactorSchedule* schedule = nullptr;
    FactorStats* stats = nullptr;
    bool advance = false;
    bool synchronous = false;  // solver 4: factor the current small operator
    const Compliance* dual = nullptr;
    bool singleCycle = false;   // S8 (solver revision 2): the V-cycle's sparse products read float copies of the blocks
};

struct SolveReport {
    std::int32_t iterations = 0;        // the largest per-component count
    std::int32_t totalIterations = 0;   // summed over components
    double residual = 0.;               // the largest relative residual
    bool converged = true;
    double setupMs = 0., projectMs = 0., cgMs = 0.;
    std::int32_t levels = 0, history = 0;
    double initialResidual = 0.;        // the largest relative residual after the warm start
};

class Solver {
public:
    Solver();
    ~Solver();
    Solver(const Solver&) = delete;
    Solver& operator=(const Solver&) = delete;

    // The pieces (8 node indices each), their element lattice coordinates, the nodes' lattice coordinates and their
    // connected components. Builds the block pattern and the hierarchy's topology. ``cells`` (far field 2, soft_cells.hpp):
    // the 2x2x2 blocks of pieces, by position in the block, that move as one element of twice the edge. Every vector below
    // keeps the region's nodes.
    void topology(const hex8::Reference& ref, std::vector<std::array<std::int32_t, 8>> pieces,
                  std::vector<std::array<std::int64_t, 3>> elements, std::vector<std::array<std::int64_t, 3>> nodes,
                  std::vector<std::int32_t> component, std::int32_t components, Pool& pool, bool reference = false,
                  std::vector<std::array<std::int32_t, 8>> cells = {});
    // The unknown nodes and the pieces of the solve (fewer than the region's with ``cells``).
    std::array<std::size_t, 2> size() const;
    bool ready() const;
    bool factored() const;
    bool project_contact(Compliance& dual, FactorStats& stats, const std::vector<PressurePoint>& rows,
                         std::vector<double>& x, std::vector<std::uint8_t>& active,
                         std::vector<std::uint8_t>& working, std::vector<std::uint8_t>& last, double tol);

    // Assemble the operator and the preconditioner for ``values`` (kept by pointer until the next setup).
    // For later rounds of this tick only the ranks change.
    void setup(const Values& values, Pool& pool, bool ranksOnly = false, PatchInput* patch = nullptr);
    // y = A x (all dofs, fixed ones included as given).
    void apply(const std::vector<double>& x, std::vector<double>& y, Pool& pool) const;
    // One independent V-cycle for the S18 coupled block preconditioner.
    void precondition(std::vector<double>& r, std::vector<double>& z, Pool& pool, bool cold);
    // Solve A x = b on the free dofs, x holding the initial guess and the fixed values; ``history`` holds recent
    // solutions (same numbering), newest first. ``falling`` > 0: ``restart`` is asked each time the residual has fallen
    // by this factor since the solve began, instead of at ``milestones``.
    SolveReport solve(const std::vector<double>& b, std::vector<double>& x,
                      const std::vector<const std::vector<double>*>& history, double tolerance, int maxIterations,
                      Pool& pool, const std::function<bool()>& restart = {}, bool exactUnloaded = false,
                      const std::vector<double>* milestones = nullptr, bool predictorRound = true,
                      std::vector<double>* residuals = nullptr,
                      std::vector<std::array<double,3>>* cgSteps = nullptr, bool coldRestart = false,
                      double falling = 0.);

    struct Impl;

private:
    SolveReport solve_mesh(const std::vector<double>& b, std::vector<double>& x,
                           const std::vector<const std::vector<double>*>& history, double tolerance, int maxIterations,
                           Pool& pool, const std::function<bool()>& restart, bool exactUnloaded,
                           const std::vector<double>* milestones, bool predictorRound, std::vector<double>* residuals,
                           std::vector<std::array<double,3>>* cgSteps, bool coldRestart, double falling);
    std::unique_ptr<Impl> impl_;
};

}  // namespace resectionlab::physics::softsolve
