#include "soft_solver.hpp"
#include "soft_factor.hpp"

#include <algorithm>
#include <bitset>
#include <chrono>
#include <cmath>
#include <cstring>
#include <numeric>
#include <cstdlib>
#include <string>
#include <limits>
#include <type_traits>
#include <utility>

#if defined(__aarch64__) && defined(__ARM_NEON)
#include <arm_neon.h>
#endif

namespace resectionlab::physics::softsolve {

namespace {

constexpr std::size_t NODE_CHUNK = 256;    // rows per task (fixed: never derived from the worker count)
constexpr std::size_t ELEM_CHUNK = 24;     // elements per assembly task
constexpr int POWER_STEPS = 6;
constexpr double HI_FACTOR = 1.3, LO_RATIO = 30.;
constexpr std::size_t COARSEST_DOFS = 150;
constexpr int MAX_LEVELS = 8;
constexpr double STRAND_STIFFNESS = .125;    // a weak piece has less than this share of the region's firmest
constexpr std::size_t STRAND_NODES = 192;    // the longest strand solved as one block
constexpr std::size_t STRAND_TASK = 400;     // factor blocks worth handing to another thread
constexpr std::size_t PARALLEL_NODES = 600;    // smaller levels run their (same) chunks on the calling thread

double now_ms() {
    return std::chrono::duration<double, std::milli>(std::chrono::steady_clock::now().time_since_epoch()).count();
}

std::size_t ntasks(std::size_t n, std::size_t chunk) { return (n + chunk - 1) / chunk; }

int color_of(const std::array<std::int64_t, 3>& e) {
    return static_cast<int>((e[0] & 1) * 4 + (e[1] & 1) * 2 + (e[2] & 1));
}

// Trilinear weights of the 8 corners of coarse element ``ce`` at fine lattice node ``p`` (coordinates in [0, 2]).
void coarse_weights(const std::array<std::int64_t, 3>& p, const std::array<std::int64_t, 3>& ce, double w[8]) {
    double t[3];
    for (int a = 0; a < 3; ++a) t[a] = static_cast<double>(p[static_cast<std::size_t>(a)] - 2 * ce[static_cast<std::size_t>(a)]) / 2.;
    hex8::corner_weights(t, w);
}

// Q += (W kron I)^T A (W kron I), W[8a + c] the weight of coarse corner c at fine corner a.
void project(const Mat24& A, const std::array<double, 64>& W, Mat24& Q) {
    double T[576];
    for (int r = 0; r < 24; ++r)
        for (int d = 0; d < 8; ++d)
            for (int j = 0; j < 3; ++j) {
                double s = 0.;
                for (int b = 0; b < 8; ++b) s += A[static_cast<std::size_t>(24 * r + 3 * b + j)] * W[static_cast<std::size_t>(8 * b + d)];
                T[24 * r + 3 * d + j] = s;
            }
    for (int c = 0; c < 8; ++c)
        for (int i = 0; i < 3; ++i)
            for (int k = 0; k < 24; ++k) {
                double s = 0.;
                for (int a = 0; a < 8; ++a) s += W[static_cast<std::size_t>(8 * a + c)] * T[24 * (3 * a + i) + k];
                Q[static_cast<std::size_t>(24 * (3 * c + i) + k)] += s;
            }
}

// Each half-size child has 27 nonzero weights. At fine corner b the
// midpoint axes are exactly the bits of b ^ Child. A coarse corner d
// gets weight 1/2 per midpoint axis if every other axis matches the
// child. Reuse that product, keeping b ascending in each of the sums.
template <int Child, int Stride, bool Add>
inline void transfer_corners(const double* src, double* dst) {
    constexpr double weight[8] = {1., .5, .5, .25, .5, .25, .25, .125};
    double sums[8] = {};
#if defined(__clang__)
#pragma clang loop unroll(full)
#endif
    for (int b = 0; b < 8; ++b) {
        const double value = src[b * Stride] * weight[b ^ Child];
#if defined(__clang__)
#pragma clang loop unroll(full)
#endif
        for (int d = 0; d < 8; ++d)
            if (!((d ^ Child) & ~(b ^ Child))) sums[d] += value;
    }
    for (int d = 0; d < 8; ++d) {
        if constexpr (Add) dst[d * Stride] += sums[d];
        else dst[d * Stride] = sums[d];
    }
}

template <int Child>
void project_child(const Mat24& A, Mat24& Q) {
    double T[576];
    for (int r = 0; r < 24; ++r)
        for (int j = 0; j < 3; ++j)
            transfer_corners<Child, 3, false>(&A[24 * r + j], &T[24 * r + j]);
    for (int k = 0; k < 72; ++k) transfer_corners<Child, 72, true>(T + k, Q.data() + k);
}

// Block (a, b) of R U R^T.
void rotate_block(const M3& r, const double u[9], double out[9]) {
    double t[9];
    for (int i = 0; i < 3; ++i)
        for (int j = 0; j < 3; ++j) t[3 * i + j] = r[static_cast<std::size_t>(3 * i)] * u[j] + r[static_cast<std::size_t>(3 * i + 1)] * u[3 + j] + r[static_cast<std::size_t>(3 * i + 2)] * u[6 + j];
    for (int i = 0; i < 3; ++i)
        for (int j = 0; j < 3; ++j) out[3 * i + j] = t[3 * i] * r[static_cast<std::size_t>(3 * j)] + t[3 * i + 1] * r[static_cast<std::size_t>(3 * j + 1)] + t[3 * i + 2] * r[static_cast<std::size_t>(3 * j + 2)];
}

// The rotated tangent of one level-0 piece: R (mu Kdev + kappa Kvol) R^T, as blocks (a, b) into ``out`` (row major).
void element_matrix(const hex8::Reference& ref, const M3& r, double mu, double kappa, Mat24& out) {
    const double kv = kappa * ref.volume;
    for (int a = 0; a < 8; ++a)
        for (int b = a; b < 8; ++b) {
            double k[9], g[9];
            for (int i = 0; i < 3; ++i)
                for (int j = 0; j < 3; ++j)
                    k[3 * i + j] = mu * ref.kdev[static_cast<std::size_t>(24 * (3 * a + i) + 3 * b + j)] +
                                   kv * ref.div[static_cast<std::size_t>(3 * a + i)] * ref.div[static_cast<std::size_t>(3 * b + j)];
            rotate_block(r, k, g);
            for (int i = 0; i < 3; ++i)
                for (int j = 0; j < 3; ++j) {
                    out[static_cast<std::size_t>(24 * (3 * a + i) + 3 * b + j)] = g[3 * i + j];
                    out[static_cast<std::size_t>(24 * (3 * b + j) + 3 * a + i)] = g[3 * i + j];
                }
        }
}

struct Dense {
    std::vector<std::int32_t> dofs;
    std::vector<double> L;
    std::vector<std::size_t> first;
    std::size_t offset = 0;  // this component's slice of the terminal level's unused smoother scratch
    std::vector<std::size_t> end;  // exclusive structural bound of each lower-triangular column
};

#if defined(__aarch64__) && defined(__ARM_NEON)
// Each 3x3 block stays row-major. LD3 reads the first two rows into three
// pairs, one per column. Each lane keeps its own ordered scalar sum. The
// last row adds the first two products before the third, also as before.
// Issue two independent gathers at a time without combining partial sums.
inline void block_row(const double* val, const std::int32_t* col, int begin, int end, const double* x,
                      double& s0, double& s1, double& s2) {
    float64x2_t sum = vdupq_n_f64(0.);
    const auto add = [&](int k) {
        const double* v = val + 9 * static_cast<std::size_t>(k);
        const double* z = x + 3 * static_cast<std::size_t>(col[k]);
        const auto rows = vld3q_f64(v);
        const auto xy = vld1q_f64(z);
        sum += vmulq_laneq_f64(rows.val[0], xy, 0) + vmulq_laneq_f64(rows.val[1], xy, 1)
             + vmulq_n_f64(rows.val[2], z[2]);
        s2 += vaddvq_f64(vld1q_f64(v + 6) * xy) + v[8] * z[2];
    };
    int k = begin;
    for (; k < end - 1; k += 2) {
        add(k);
        add(k + 1);
    }
    if (k < end) add(k);
    s0 = vgetq_lane_f64(sum, 0);
    s1 = vgetq_lane_f64(sum, 1);
}
#endif

}  // namespace

// A strand: connected nodes whose every piece has lost most of its stiffness. Repeated cuts leave such
// slivers one element wide, hanging from firm tissue. They bend and swing in ways no trilinear function of
// the next level can follow, and a smoother that sees one node at a time settles them only slowly. Strand
// revision 1 replaces the 3x3 blocks of their nodes by one exact block. The blocks still partition the
// nodes, so an element still meets at most eight and A <= 8 blockdiag(A) holds unchanged (see bound).
struct Strand {
    std::vector<std::int32_t> nodes;        // in elimination order
    std::vector<std::int32_t> start, below; // per node: the later nodes its column reaches (ascending)
    std::vector<M3> L, pivot;               // blocks of that unit lower column, and the inverse of each pivot block
};

struct Level {
    std::size_t N = 0;
    std::vector<std::array<std::int32_t, 8>> pieces;
    std::vector<std::array<std::int64_t, 3>> elem, pos;
    std::vector<std::int32_t> comp;
    std::int32_t ncomp = 0;
    // pattern
    std::vector<std::size_t> splitRows, originalRows;
    std::vector<std::int32_t> mPtr, mPiece;             // per node: the pieces holding it (ascending)
    std::vector<std::int32_t> ptr, col, slot, diagSlot;  // BSR rows, columns, per piece 64 block indices
    std::vector<std::int32_t> colorPieces;              // pieces grouped by element colour
    std::vector<std::array<std::size_t, 2>> tasks[8];   // per colour: ranges of colorPieces (whole elements)
    // values
    std::vector<double> val;
    std::vector<float> valf;                            // S8: the blocks rounded to float for the V-cycle (revision 2)
    std::vector<M3> dinv;
    std::vector<Mat24> A;                               // levels >= 1
    std::vector<std::uint8_t> changedPieces, changedNodes;  // contact changes on this coarse level
    double hi = 1., lo = .1;
    // towards the next coarser level
    std::vector<std::int32_t> pieceC;
    std::vector<std::array<double, 64>> W;
    std::vector<std::int32_t> grpPtr, grp;              // per coarse piece: its children (ascending)
    std::vector<std::int32_t> pPtr, pCol;               // per node: coarse nodes and weights
    std::vector<double> pW;
    std::vector<std::int32_t> rPtr, rCol;               // per coarse node: fine nodes and weights
    std::vector<double> rW;
    std::vector<std::int32_t> nodeQ;                    // per node: the coarse piece it interpolates from
    std::vector<std::array<double, 8>> nodeW;
    std::vector<std::int32_t> qnPtr, qn;                // per coarse piece: the nodes interpolating from it
    // coarsest
    std::vector<Dense> dense;
    // scratch
    std::vector<double> b, x, r, d;
    // strand revision 1, level 0 only
    std::vector<Strand> strands;
    std::vector<std::int32_t> strandOf, strandPlace;    // per node: its strand or -1, and its place in that strand
    std::vector<std::size_t> strandTasks;               // ranges of strands of similar cost
    std::vector<double> held;                           // residual of the strand nodes inside one smoothing pass
};

// Run the fixed chunks of a level: on the pool for large levels, in order on this thread for small ones (the same
// chunks and the same arithmetic either way).
template <class F>
void run_level(const Level& L, Pool& pool, std::size_t tasks, F&& f, std::size_t minimum = PARALLEL_NODES) {
    if (L.N < minimum) {
        for (std::size_t t = 0; t < tasks; ++t) f(t);
        return;
    }
    pool.run(tasks, f);
}

struct Solver::Impl {
    hex8::Reference ref;
    bool inCycle = false;   // S8: inside the preconditioner (products may read the float blocks)
    std::vector<Level> levels;
    std::array<Mat24, 8> refDev{}, refVol{};   // unit-modulus Galerkin projections of a child at each position
    bool ready = false;
    Values values;
    const Factor* factor = nullptr;
    // Solver 4. Only the active pressure set changes between rounds of
    // one linearization. For a few changes, update its inverse in the
    // factor basis. The assembled operator in CG always has every row.
    struct Local {
        static constexpr std::size_t maxChanges = 8;
        std::unique_ptr<Factor> base;
        std::vector<Rank> rows;
        struct Change {
            std::vector<double> direction;
            double scale;
        };
        std::vector<Change> changes;

        // For an addition or removal k vv^T, t=L^-1 v. If H is the
        // inverse after preceding corrections in this basis, apply
        // H <- H - (H t)(H t)^T / (1/k + t^T H t).
        void correct(std::vector<double>& x) const {
            // The inverse is a sum of outer products. All projections
            // use the original vector, including those for downdates.
            std::array<double,maxChanges> weights;
            for (std::size_t i=0; i<changes.size(); ++i) {
                const auto& c = changes[i];
                weights[i] = c.scale * std::inner_product(x.begin(),x.end(),c.direction.begin(),0.);
            }
            for (std::size_t i=0; i<changes.size(); ++i) {
                const auto& u = changes[i].direction;
                for (std::size_t j=0; j<x.size(); ++j) x[j] -= weights[i]*u[j];
            }
        }
        bool update(const Level& L, const Values& v) {
            const auto& now = *v.ranks;
            std::vector<const Rank*> add, remove;
            std::size_t i=0, j=0;
            while (j<now.size() && !now[j].directional) ++j;
            while (i<rows.size() || j<now.size()) {
                if (j==now.size() || (i<rows.size() && rows[i].row<now[j].row)) remove.push_back(&rows[i++]);
                else if (i==rows.size() || now[j].row<rows[i].row) add.push_back(&now[j++]);
                else { ++i; ++j; }
                // Bound the correction work, never the number of physical rows.
                if (add.size()+remove.size()>maxChanges) return false;
            }
            // Add first, so all intermediate free operators are positive
            // definite whenever the original and final ones are.
            const auto count = add.size();
            add.insert(add.end(),remove.begin(),remove.end());
            std::vector<double> t(3*L.N);
            for (std::size_t q=0; q<add.size(); ++q) {
                const auto& rank = *add[q];
                if (!(rank.k>0.)) return false;
                std::fill(t.begin(),t.end(),0.);
                for (int a=0; a<8; ++a) for (int d=0; d<3; ++d) {
                    const auto index = 3*L.pieces[rank.piece][a]+d;
                    if (!(*v.fixed)[index]) t[index] += rank.w[a]*rank.n[d];
                }
                base->sweep(t,false);
                auto u = t;
                correct(u);
                const double sign = q<count ? 1. : -1.;
                const double pivot = sign/rank.k + std::inner_product(t.begin(),t.end(),u.begin(),0.);
                if (!(sign*pivot>0.) || !std::isfinite(pivot)) return false;
                changes.push_back({std::move(u),1./pivot});
            }
            return true;
        }
        const Factor* setup(const Level& L, const Values& v) {
            const double t = now_ms();
            auto& stats = *v.stats;
            changes.clear();
            if (v.advance || !base || !update(L,v)) {
                changes.clear();
                base.reset();
                base = std::make_unique<Factor>(MatrixView{L.pos,L.ptr,L.col,L.comp,L.val,*v.fixed});
                ++stats.launches;
                rows.clear();
                if (!base->valid()) base.reset();
                else for (const auto& rank : *v.ranks) if (rank.directional) rows.push_back(rank);
            }
            stats.ms += now_ms()-t;
            if (!base) return nullptr;
            std::size_t bytes = base->bytes + rows.capacity()*sizeof(Rank) + changes.capacity()*sizeof(Change);
            for (const auto& change : changes) bytes += change.direction.capacity()*sizeof(double);
            stats.bytes = std::max(stats.bytes,bytes);
            return base.get();
        }
    } local;
    std::vector<double> freeMask;               // per dof of level 0: 1 free, 0 fixed
    std::vector<std::uint8_t> pieceFixed;       // per level-0 piece: any fixed dof
    // CG scratch
    std::vector<double> r, p, q, rb, part;

    // ------------------------------------------------------------------------------------------------ topology

    // A block row sees at most 27 lattice sites. Its relative block indices depend only on
    // the occupied octants, even after global re-numbering. Share these stencils across
    // all regions and all multigrid levels. A split site with two distinct virtual nodes
    // must instead use the original sorted row.
    struct Stencil {
        int count = 0;
        std::uint8_t slot[8][8]{};
    };
    static const auto& stencils() {
        static const auto table = [] {
            std::array<Stencil, 256> all{};
            const auto offset = [](int a, int b) {
                const auto& x = hex8::CORNER[a];
                const auto& y = hex8::CORNER[b];
                return 13 + 9 * (y[0] - x[0]) + 3 * (y[1] - x[1]) + y[2] - x[2];
            };
            for (int mask = 1; mask < 256; ++mask) {
                auto& row = all[mask];
                int col[27]{};
                for (int a = 0; a < 8; ++a)
                    if (mask & (1 << a))
                        for (int b = 0; b < 8; ++b) col[offset(a, b)] = 1;
                for (auto& x : col) if (x) x = row.count++;
                for (int a = 0; a < 8; ++a)
                    for (int b = 0; b < 8; ++b) row.slot[a][b] = col[offset(a, b)];
            }
            return all;
        }();
        return table;
    }

    static void pattern(Level& L, bool reference) {
        const std::size_t P = L.pieces.size(), N = L.N;
        std::vector<std::int32_t> count(N + 1, 0);
        for (const auto& pc : L.pieces)
            for (auto n : pc) ++count[static_cast<std::size_t>(n) + 1];
        L.mPtr.assign(N + 1, 0);
        for (std::size_t n = 0; n < N; ++n) L.mPtr[n + 1] = L.mPtr[n] + count[n + 1];
        L.mPiece.assign(static_cast<std::size_t>(L.mPtr[N]), 0);
        std::vector<std::int32_t> fill(L.mPtr.begin(), L.mPtr.end() - 1);
        std::vector<std::uint8_t> corners(L.mPiece.size()), masks(N);
        for (std::size_t p = 0; p < P; ++p)
            for (int a = 0; a < 8; ++a) {
                const auto n = L.pieces[p][a];
                const auto i = fill[n]++;
                L.mPiece[i] = static_cast<std::int32_t>(p);
                corners[i] = a;
                masks[n] |= 1 << a;
            }
        L.ptr.assign(N + 1, 0);
        L.col.clear();
        L.slot.resize(64 * P);
        L.diagSlot.resize(N);
        std::vector<std::int32_t> row;
        const auto& patterns = stencils();
        for (std::size_t n = 0; n < N; ++n) {
            const auto& shape = patterns[masks[n]];
            std::int32_t cols[27];
            std::fill_n(cols, shape.count, -1);
            bool simple = !reference;
            for (auto k = L.mPtr[n]; simple && k < L.mPtr[n + 1]; ++k) {
                const auto p = L.mPiece[k];
                const int a = corners[k];
                for (int b = 0; b < 8; ++b) {
                    const int i = shape.slot[a][b], m = L.pieces[p][b];
                    if (cols[i] != -1 && cols[i] != m) { simple = false; break; }
                    cols[i] = m;
                    L.slot[64 * p + 8 * a + b] = L.ptr[n] + i;
                    if (a == b) L.diagSlot[n] = L.ptr[n] + i;
                }
            }
            if (simple) L.col.insert(L.col.end(), cols, cols + shape.count);
            else {
                row.clear();
                for (auto k = L.mPtr[n]; k < L.mPtr[n + 1]; ++k)
                    for (auto m : L.pieces[L.mPiece[k]]) row.push_back(m);
                std::sort(row.begin(), row.end());
                row.erase(std::unique(row.begin(), row.end()), row.end());
                const auto find = [&](int m) {
                    return L.ptr[n] + static_cast<int>(std::lower_bound(row.begin(), row.end(), m) - row.begin());
                };
                for (auto k = L.mPtr[n]; k < L.mPtr[n + 1]; ++k) {
                    const auto p = L.mPiece[k];
                    for (int b = 0; b < 8; ++b) L.slot[64 * p + 8 * corners[k] + b] = find(L.pieces[p][b]);
                }
                L.diagSlot[n] = find(static_cast<int>(n));
                L.col.insert(L.col.end(), row.begin(), row.end());
            }
            L.ptr[n + 1] = static_cast<std::int32_t>(L.col.size());
        }
        // Form independent whole-row ranges by block count. Twelve ranges
        // cover either four or six workers evenly. Keep more than one wave
        // on large meshes for work stealing when some components finish.
        const auto partition = [&](std::vector<std::size_t>& cuts, std::size_t jobs) {
            for (std::size_t i = 0; i < jobs; ++i) {
                const auto cut = static_cast<std::int32_t>(i * L.col.size() / jobs);
                cuts.push_back(std::lower_bound(L.ptr.begin(), L.ptr.end(), cut) - L.ptr.begin());
            }
            cuts.push_back(N);
        };
        L.splitRows.clear();
        L.originalRows.clear();
        if (L.col.size() >= 1920) {
            partition(L.splitRows, 12 * ntasks(L.col.size(), 12 * 2400));
            if (L.col.size() < 32768)
                partition(L.originalRows, std::max<std::size_t>(8, 4 * ntasks(L.col.size(), 4096)));
        }
        L.val.assign(L.col.size() * 9, 0.);
        L.dinv.assign(N, M3{});
        // Colours: elements of one colour share no node, so their pieces scatter without conflict; the pieces of one
        // element (adjacent in piece order) stay in one task.
        L.colorPieces.clear();
        std::size_t start[9] = {};
        for (int c = 0; c < 8; ++c) {
            start[c] = L.colorPieces.size();
            for (std::size_t p = 0; p < P; ++p)
                if (color_of(L.elem[p]) == c) L.colorPieces.push_back(static_cast<std::int32_t>(p));
            L.tasks[c].clear();
            std::size_t i = start[c];
            const std::size_t end = L.colorPieces.size();
            while (i < end) {
                std::size_t j = i, elements = 0;
                while (j < end && elements < ELEM_CHUNK) {
                    const auto e = L.elem[static_cast<std::size_t>(L.colorPieces[j])];
                    while (j < end && L.elem[static_cast<std::size_t>(L.colorPieces[j])] == e) ++j;
                    ++elements;
                }
                L.tasks[c].push_back({i, j});
                i = j;
            }
        }
        L.b.assign(3 * N, 0.);
        L.x.assign(3 * N, 0.);
        L.r.assign(3 * N, 0.);
        L.d.assign(3 * N, 0.);
    }

    // The topology of the next coarser level (and this level's transfer data).
    static Level coarsen(Level& F) {
        Level C;
        const std::size_t PF = F.pieces.size();
        const auto cel = [&](std::size_t p) {
            return std::array<std::int64_t, 3>{F.elem[p][0] >> 1, F.elem[p][1] >> 1, F.elem[p][2] >> 1};
        };
        std::vector<std::int32_t> up(PF);
        std::iota(up.begin(), up.end(), 0);
        const auto find = [&](std::int32_t x) {
            while (up[static_cast<std::size_t>(x)] != x) x = up[static_cast<std::size_t>(x)] = up[static_cast<std::size_t>(up[static_cast<std::size_t>(x)])];
            return x;
        };
        for (std::size_t n = 0; n < F.N; ++n)
            for (auto i = F.mPtr[n]; i < F.mPtr[n + 1]; ++i)
                for (auto j = i + 1; j < F.mPtr[n + 1]; ++j) {
                    const auto a = F.mPiece[static_cast<std::size_t>(i)], b = F.mPiece[static_cast<std::size_t>(j)];
                    if (cel(static_cast<std::size_t>(a)) != cel(static_cast<std::size_t>(b))) continue;
                    const auto ra = find(a), rb = find(b);
                    if (ra != rb) up[static_cast<std::size_t>(std::max(ra, rb))] = std::min(ra, rb);
                }
        std::vector<std::pair<std::array<std::int64_t, 3>, std::int32_t>> keys;
        for (std::size_t p = 0; p < PF; ++p)
            if (find(static_cast<std::int32_t>(p)) == static_cast<std::int32_t>(p)) keys.push_back({cel(p), static_cast<std::int32_t>(p)});
        std::sort(keys.begin(), keys.end());
        std::vector<std::int32_t> index(PF, -1);
        for (std::size_t q = 0; q < keys.size(); ++q) index[static_cast<std::size_t>(keys[q].second)] = static_cast<std::int32_t>(q);
        F.pieceC.assign(PF, 0);
        for (std::size_t p = 0; p < PF; ++p) F.pieceC[p] = index[static_cast<std::size_t>(find(static_cast<std::int32_t>(p)))];
        const std::size_t PC = keys.size();
        C.elem.resize(PC);
        for (std::size_t q = 0; q < PC; ++q) C.elem[q] = keys[q].first;
        // Corner slots of coarse pieces united where a shared fine node interpolates from both.
        std::vector<std::int32_t> up2(PC * 8);
        std::iota(up2.begin(), up2.end(), 0);
        const auto find2 = [&](std::int32_t x) {
            while (up2[static_cast<std::size_t>(x)] != x) x = up2[static_cast<std::size_t>(x)] = up2[static_cast<std::size_t>(up2[static_cast<std::size_t>(x)])];
            return x;
        };
        std::vector<std::int32_t> qs;
        for (std::size_t n = 0; n < F.N; ++n) {
            qs.clear();
            for (auto i = F.mPtr[n]; i < F.mPtr[n + 1]; ++i) qs.push_back(F.pieceC[static_cast<std::size_t>(F.mPiece[static_cast<std::size_t>(i)])]);
            std::sort(qs.begin(), qs.end());
            qs.erase(std::unique(qs.begin(), qs.end()), qs.end());
            if (qs.size() < 2) continue;
            double w0[8];
            coarse_weights(F.pos[n], C.elem[static_cast<std::size_t>(qs[0])], w0);
            for (std::size_t k = 1; k < qs.size(); ++k) {
                double wk[8];
                coarse_weights(F.pos[n], C.elem[static_cast<std::size_t>(qs[k])], wk);
                for (int a = 0; a < 8; ++a) {
                    if (w0[a] == 0.) continue;
                    for (int b = 0; b < 8; ++b) {
                        if (wk[b] == 0.) continue;
                        bool same = true;
                        for (int ax = 0; ax < 3 && same; ++ax)
                            same = C.elem[static_cast<std::size_t>(qs[0])][static_cast<std::size_t>(ax)] + hex8::CORNER[a][ax] ==
                                   C.elem[static_cast<std::size_t>(qs[k])][static_cast<std::size_t>(ax)] + hex8::CORNER[b][ax];
                        if (!same) continue;
                        const auto ra = find2(qs[0] * 8 + a), rb = find2(qs[k] * 8 + b);
                        if (ra != rb) up2[static_cast<std::size_t>(std::max(ra, rb))] = std::min(ra, rb);
                    }
                }
            }
        }
        std::vector<std::pair<std::array<std::int64_t, 3>, std::int32_t>> nk;
        for (std::size_t s = 0; s < PC * 8; ++s)
            if (find2(static_cast<std::int32_t>(s)) == static_cast<std::int32_t>(s)) {
                const auto q = s / 8;
                const int c = static_cast<int>(s % 8);
                nk.push_back({{C.elem[q][0] + hex8::CORNER[c][0], C.elem[q][1] + hex8::CORNER[c][1], C.elem[q][2] + hex8::CORNER[c][2]},
                              static_cast<std::int32_t>(s)});
            }
        std::sort(nk.begin(), nk.end());
        std::vector<std::int32_t> nodeOf(PC * 8, -1);
        for (std::size_t i = 0; i < nk.size(); ++i) nodeOf[static_cast<std::size_t>(nk[i].second)] = static_cast<std::int32_t>(i);
        C.N = nk.size();
        C.pos.resize(C.N);
        for (std::size_t i = 0; i < C.N; ++i) C.pos[i] = nk[i].first;
        C.pieces.resize(PC);
        for (std::size_t q = 0; q < PC; ++q)
            for (int c = 0; c < 8; ++c) C.pieces[q][static_cast<std::size_t>(c)] = nodeOf[static_cast<std::size_t>(find2(static_cast<std::int32_t>(q * 8 + static_cast<std::size_t>(c))))];
        // Components carry over (coarse pieces never join components).
        C.comp.assign(C.N, 0);
        C.ncomp = F.ncomp;
        for (std::size_t p = 0; p < PF; ++p)
            for (auto cn : C.pieces[static_cast<std::size_t>(F.pieceC[p])]) C.comp[static_cast<std::size_t>(cn)] = F.comp[static_cast<std::size_t>(F.pieces[p][0])];
        // Interpolation of every fine node from the coarse piece of its first piece.
        F.nodeQ.assign(F.N, 0);
        F.nodeW.assign(F.N, {});
        F.pPtr.assign(F.N + 1, 0);
        F.pCol.clear();
        F.pW.clear();
        for (std::size_t n = 0; n < F.N; ++n) {
            const auto q = F.pieceC[static_cast<std::size_t>(F.mPiece[static_cast<std::size_t>(F.mPtr[n])])];
            F.nodeQ[n] = q;
            coarse_weights(F.pos[n], C.elem[static_cast<std::size_t>(q)], F.nodeW[n].data());
            for (int c = 0; c < 8; ++c) {
                const double w = F.nodeW[n][static_cast<std::size_t>(c)];
                if (w == 0.) continue;
                const auto cn = C.pieces[static_cast<std::size_t>(q)][static_cast<std::size_t>(c)];
                F.pCol.push_back(cn);
                F.pW.push_back(w);
                C.comp[static_cast<std::size_t>(cn)] = F.comp[n];
            }
            F.pPtr[n + 1] = static_cast<std::int32_t>(F.pCol.size());
        }
        // Restriction: the transpose, rows ordered by fine node.
        F.rPtr.assign(C.N + 1, 0);
        for (auto cn : F.pCol) ++F.rPtr[static_cast<std::size_t>(cn) + 1];
        for (std::size_t c = 0; c < C.N; ++c) F.rPtr[c + 1] += F.rPtr[c];
        F.rCol.assign(F.pCol.size(), 0);
        F.rW.assign(F.pCol.size(), 0.);
        {
            std::vector<std::int32_t> fill(F.rPtr.begin(), F.rPtr.end() - 1);
            for (std::size_t n = 0; n < F.N; ++n)
                for (auto k = F.pPtr[n]; k < F.pPtr[n + 1]; ++k) {
                    const auto cn = static_cast<std::size_t>(F.pCol[static_cast<std::size_t>(k)]);
                    F.rCol[static_cast<std::size_t>(fill[cn])] = static_cast<std::int32_t>(n);
                    F.rW[static_cast<std::size_t>(fill[cn]++)] = F.pW[static_cast<std::size_t>(k)];
                }
        }
        // Child weights, children per coarse piece, nodes per coarse piece.
        F.W.assign(PF, {});
        for (std::size_t p = 0; p < PF; ++p) {
            const auto& ce = C.elem[static_cast<std::size_t>(F.pieceC[p])];
            for (int a = 0; a < 8; ++a) {
                double w[8];
                coarse_weights(F.pos[static_cast<std::size_t>(F.pieces[p][static_cast<std::size_t>(a)])], ce, w);
                for (int c = 0; c < 8; ++c) F.W[p][static_cast<std::size_t>(8 * a + c)] = w[c];
            }
        }
        const auto group = [&](const std::vector<std::int32_t>& owner, std::vector<std::int32_t>& gptr, std::vector<std::int32_t>& g) {
            gptr.assign(PC + 1, 0);
            for (auto q : owner) ++gptr[static_cast<std::size_t>(q) + 1];
            for (std::size_t q = 0; q < PC; ++q) gptr[q + 1] += gptr[q];
            g.assign(owner.size(), 0);
            std::vector<std::int32_t> fill(gptr.begin(), gptr.end() - 1);
            for (std::size_t i = 0; i < owner.size(); ++i) g[static_cast<std::size_t>(fill[static_cast<std::size_t>(owner[i])]++)] = static_cast<std::int32_t>(i);
        };
        group(F.pieceC, F.grpPtr, F.grp);
        group(F.nodeQ, F.qnPtr, F.qn);
        return C;
    }

    // ------------------------------------------------------------------------------------------------- kernels

    // out = A x (rows of fixed dofs zeroed when ``mask``), or out = b - A x when ``b``.
    // Emit one finished row directly to its consumer. The consumer must not write x (other rows read it).
    template <class Emit>
    void product(const Level& L, const double* b, const std::vector<double>& x, bool mask, Pool& pool, Emit emit,
                 const std::uint8_t* active = nullptr) const {
        const bool use = mask && !freeMask.empty() && &L == &levels[0];
        // Each V-cycle streams the same block rows four times per nonterminal level.
        // The first coarse level often has fewer than 600 nodes but thousands of
        // 3x3 blocks. Split these products by whole rows, independently of the
        // much cheaper vector loops. Never change a reduction's chunk boundaries.
        const bool split = !values.serialCoarseProducts && !values.reference &&
                           (L.col.size() >= 4096 || (!values.separatePasses && !L.splitRows.empty()));
        const std::size_t chunk = split ? 64 : NODE_CHUNK;
        if (inCycle && !L.valf.empty()) {
            product_of(L, L.valf.data(), b, x, use, chunk, split, pool, emit, active);
            return;
        }
        product_of(L, L.val.data(), b, x, use, chunk, split, pool, emit, active);
    }

    // The rows of A x (or b - A x) from block values of type T, summed in double in the same order for either type.
    template <class T, class Emit>
    void product_of(const Level& L, const T* val, const double* b, const std::vector<double>& x, bool use,
                    std::size_t chunk, bool split, Pool& pool, Emit& emit, const std::uint8_t* active) const {
        const auto& cuts = values.singleBlocks ? L.originalRows : L.splitRows;
        const bool balanced = split && !values.separatePasses && !cuts.empty();
        const std::size_t group = !balanced || values.singleBlocks ? 1 :
                                  pool.workers() <= 4 ? 3 : pool.workers() <= 6 ? 2 : 1;
        const auto rows = [&](std::size_t t) {
            const std::size_t end = balanced ? cuts[(t + 1) * group] : std::min(L.N, (t + 1) * chunk);
            for (std::size_t n = balanced ? cuts[t * group] : t * chunk; n < end; ++n) {
                if (active && !active[L.comp[n]]) continue;
                double s0 = 0., s1 = 0., s2 = 0.;
                auto k = L.ptr[n];
#if defined(__aarch64__) && defined(__ARM_NEON)
                if constexpr (std::is_same_v<T, double>) {
                    if (!values.scalarKernels && !values.reference) {
                        block_row(val, L.col.data(), k, L.ptr[n + 1], x.data(), s0, s1, s2);
                        k = L.ptr[n + 1];
                    }
                }
#endif
                for (; k < L.ptr[n + 1]; ++k) {
                    const T* v = &val[9 * static_cast<std::size_t>(k)];
                    const std::size_t j = 3 * static_cast<std::size_t>(L.col[static_cast<std::size_t>(k)]);
                    const double x0 = x[j], x1 = x[j + 1], x2 = x[j + 2];
                    s0 += double(v[0]) * x0 + double(v[1]) * x1 + double(v[2]) * x2;
                    s1 += double(v[3]) * x0 + double(v[4]) * x1 + double(v[5]) * x2;
                    s2 += double(v[6]) * x0 + double(v[7]) * x1 + double(v[8]) * x2;
                }
                if (b) {
                    s0 = b[3 * n] - s0;
                    s1 = b[3 * n + 1] - s1;
                    s2 = b[3 * n + 2] - s2;
                }
                if (use) {
                    s0 *= freeMask[3 * n];
                    s1 *= freeMask[3 * n + 1];
                    s2 *= freeMask[3 * n + 2];
                }
                emit(n, s0, s1, s2);
            }
        };
        const auto tasks = balanced ? (cuts.size() - 1) / group : ntasks(L.N, chunk);
        if (split) pool.run(tasks, rows);
        else run_level(L, pool, tasks, rows);
    }

    void spmv(const Level& L, const double* b, const std::vector<double>& x, std::vector<double>& out, bool mask,
              Pool& pool, const std::uint8_t* active = nullptr) const {
        product(L, b, x, mask, pool, [&](std::size_t n, double a, double b1, double c) {
            out[3 * n] = a;
            out[3 * n + 1] = b1;
            out[3 * n + 2] = c;
        }, active);
        if (!inCycle && &L == &levels[0]) for (const auto& pair : values.pairs) {
            for (int side = 0; side < 2; ++side) {
                const auto& a = pair[side];
                const auto& z = pair[1-side];
                double un = 0.;
                for (int j=0; j<8; ++j) for (int d=0; d<3; ++d)
                    un += z.w[j]*z.n[d]*x[3*L.pieces[z.piece][j]+d];
                const double force = (b ? 1. : -1.)*a.k*un;
                for (int j=0; j<8; ++j) for (int d=0; d<3; ++d) {
                    const auto i = 3*L.pieces[a.piece][j]+d;
                    if (!mask || freeMask.empty() || freeMask[i]) out[i] += a.w[j]*a.n[d]*force;
                }
            }
        }
        if (!inCycle && &L == &levels[0]) for (const auto& group : values.projection) {
            Six t{};
            for (const auto& [i,v] : group) for (int j = 0; j < 6; ++j) t[j] += v[j]*x[i];
            for (const auto& [i,v] : group) if (!mask || freeMask.empty() || freeMask[i])
                out[i] += (b ? 1. : -1.)*std::inner_product(v.begin(), v.end(), t.begin(), 0.);
        }
    }

    // Apply a row-local operation to b - A x. The reference writes a temporary and takes a second pass.
    template <class Emit>
    void residual(Level& L, const std::vector<double>& b, const std::vector<double>* x, Pool& pool, Emit emit,
                  const std::uint8_t* active) {
        if (x && !values.reference) {
            product(L, b.data(), *x, true, pool, emit, active);
            return;
        }
        if (x) spmv(L, b.data(), *x, L.r, true, pool);
        const auto& r0 = x ? L.r : b;
        run_level(L, pool, ntasks(L.N, NODE_CHUNK), [&](std::size_t t) {
            const std::size_t end = std::min(L.N, (t + 1) * NODE_CHUNK);
            for (std::size_t n = t * NODE_CHUNK; n < end; ++n)
                emit(n, r0[3 * n], r0[3 * n + 1], r0[3 * n + 2]);
        });
    }

    static double dot_chunk(const double* a, const double* b, std::size_t N, std::size_t t) {
        const auto end = 3 * std::min(N, (t + 1) * NODE_CHUNK);
        double s = 0.;
        for (std::size_t i = 3 * t * NODE_CHUNK; i < end; ++i) s += a[i] * b[i];
        return s;
    }

    // Deterministic dot product: per-chunk partials summed in chunk order.
    double dot(const std::vector<double>& a, const std::vector<double>& b, std::size_t N, Pool& pool) {
        const std::size_t T = ntasks(N, NODE_CHUNK);
        part.resize(T);
        const auto chunk = [&](std::size_t t) { part[t] = dot_chunk(a.data(), b.data(), N, t); };
        if (N < PARALLEL_NODES)
            for (std::size_t t = 0; t < T; ++t) chunk(t);
        else
            pool.run(T, chunk);
        return std::accumulate(part.begin(), part.end(), 0.);
    }

    // Fuse one modified Gram-Schmidt update with the next coefficient.
    // Every w entry and every 256-node partial keeps its original order.
    void orthogonalize(const std::vector<std::vector<double>>& Q, const std::vector<std::vector<double>>& AQ,
                       std::vector<double>& w, std::size_t N, Pool& pool) {
        double c = dot(AQ[0], w, N, pool);
        const auto T = ntasks(N, NODE_CHUNK);
        for (std::size_t step = 0; step < 2 * Q.size(); ++step) {
            const auto* direction = Q[step % Q.size()].data();
            const auto* next = step + 1 == 2 * Q.size() ? nullptr : AQ[(step + 1) % Q.size()].data();
            pool.run(T, [&](std::size_t t) {
                const auto end = 3 * std::min(N, (t + 1) * NODE_CHUNK);
                const auto first = 3 * t * NODE_CHUNK;
                for (std::size_t i = first; i < end; ++i) w[i] -= c * direction[i];
                if (next) part[t] = dot_chunk(next, w.data(), N, t);
            });
            if (next) c = std::accumulate(part.begin(), part.end(), 0.);
        }
    }

    // The first Chebyshev increment only needs this node's residual. On a
    // zero start it can be computed by the pass producing the right side.
    static void first_increment(Level& L, std::size_t n, double a, double b, double c, double theta) {
        const auto& m = L.dinv[n];
        L.d[3 * n] = (m[0] * a + m[1] * b + m[2] * c) / theta;
        L.d[3 * n + 1] = (m[3] * a + m[4] * b + m[5] * c) / theta;
        L.d[3 * n + 2] = (m[6] * a + m[7] * b + m[8] * c) / theta;
    }

    // Chebyshev smoothing of level l: x += S (b - A x); ``zero``: x is zero on entry (one product saved).
    void smooth(Level& L, std::vector<double>& x, bool zero, Pool& pool, bool firstReady, double* rz,
                const std::uint8_t* active = nullptr) {
        const double theta = (L.hi + L.lo) / 2., delta = (L.hi - L.lo) / 2., sigma = theta / delta;
        const double rho0 = 1. / sigma, rho1 = 1. / (2. * sigma - rho0);
        const double c1 = rho1 * rho0, c2 = 2. * rho1 / delta;
        // Delay the first update of x until all rows of A x have been read. Keep both additions separate,
        // in the same order, and use only the saved first increment in the second product.
        if (!firstReady) residual(L, L.b, zero ? nullptr : &x, pool, [&](std::size_t n, double a, double b, double c) {
            if (!zero) {
                L.r[3 * n] = a;
                L.r[3 * n + 1] = b;
                L.r[3 * n + 2] = c;
            }
            first_increment(L, n, a, b, c, theta);
        }, active);
        const bool strands = !L.strands.empty();
        if (strands) each_strand(L, pool, active, [&](const Strand& s, double* y) {
            sweep(s, zero ? L.b : L.r, y);
            for (std::size_t i = 0; i < s.nodes.size(); ++i)
                for (std::size_t k = 0; k < 3; ++k) L.d[3 * static_cast<std::size_t>(s.nodes[i]) + k] = y[3 * i + k] / theta;
        });
        residual(L, zero ? L.b : L.r, &L.d, pool, [&](std::size_t n, double a, double b, double c) {
            if (strands && L.strandOf[n] >= 0) {
                L.held[3 * n] = a;
                L.held[3 * n + 1] = b;
                L.held[3 * n + 2] = c;
            }
            const auto& m = L.dinv[n];
            const double z[3] = {m[0] * a + m[1] * b + m[2] * c, m[3] * a + m[4] * b + m[5] * c,
                                 m[6] * a + m[7] * b + m[8] * c};
            for (int i = 0; i < 3; ++i) {
                const auto j = 3 * n + i;
                const double d = c1 * L.d[j] + c2 * z[i];
                x[j] = (zero ? L.d[j] : x[j] + L.d[j]) + d;
            }
            // Only the last fine smoother emits these PCG partials. They
            // are still reduced in node order after the product barrier.
            if (rz) rz[n] = L.b[3 * n] * x[3 * n] + L.b[3 * n + 1] * x[3 * n + 1] + L.b[3 * n + 2] * x[3 * n + 2];
        }, active);
        if (strands) each_strand(L, pool, active, [&](const Strand& s, double* y) {
            sweep(s, L.held, y);
            for (std::size_t i = 0; i < s.nodes.size(); ++i) {
                const auto n = static_cast<std::size_t>(s.nodes[i]);
                for (std::size_t k = 0; k < 3; ++k) x[3 * n + k] += c2 * y[3 * i + k];
                if (rz) rz[n] = L.b[3 * n] * x[3 * n] + L.b[3 * n + 1] * x[3 * n + 1] + L.b[3 * n + 2] * x[3 * n + 2];
            }
        });
    }

    // ------------------------------------------------------------------------------------------------- strands

    template <class Where, class F>
    static void each_strand(Where& L, Pool& pool, const std::uint8_t* active, F&& f) {
        const auto task = [&](std::size_t t) {
            double y[3 * STRAND_NODES];
            for (std::size_t s = L.strandTasks[t]; s < L.strandTasks[t + 1]; ++s)
                if (!active || active[L.comp[L.strands[s].nodes.front()]]) f(L.strands[s], y);
        };
        const std::size_t tasks = L.strandTasks.size() - 1;
        if (tasks == 1) task(0);
        else pool.run(tasks, task);
    }

    // y = (L D L^T)^-1 b on one strand.
    static void sweep(const Strand& s, const std::vector<double>& b, double* y) {
        const std::size_t n = s.nodes.size();
        for (std::size_t i = 0; i < n; ++i)
            for (std::size_t k = 0; k < 3; ++k) y[3 * i + k] = b[3 * static_cast<std::size_t>(s.nodes[i]) + k];
        for (std::size_t i = 0; i < n; ++i) {
            const double a = y[3 * i], c = y[3 * i + 1], d = y[3 * i + 2];
            for (auto k = s.start[i]; k < s.start[i + 1]; ++k) {
                const auto& m = s.L[static_cast<std::size_t>(k)];
                double* to = y + 3 * s.below[static_cast<std::size_t>(k)];
                to[0] -= m[0] * a + m[1] * c + m[2] * d;
                to[1] -= m[3] * a + m[4] * c + m[5] * d;
                to[2] -= m[6] * a + m[7] * c + m[8] * d;
            }
        }
        for (std::size_t i = n; i-- > 0;) {
            const auto& p = s.pivot[i];
            const double a = y[3 * i], c = y[3 * i + 1], d = y[3 * i + 2];
            double v0 = p[0] * a + p[1] * c + p[2] * d, v1 = p[3] * a + p[4] * c + p[5] * d, v2 = p[6] * a + p[7] * c + p[8] * d;
            for (auto k = s.start[i]; k < s.start[i + 1]; ++k) {
                const auto& m = s.L[static_cast<std::size_t>(k)];
                const double* from = y + 3 * s.below[static_cast<std::size_t>(k)];
                v0 -= m[0] * from[0] + m[3] * from[1] + m[6] * from[2];
                v1 -= m[1] * from[0] + m[4] * from[1] + m[7] * from[2];
                v2 -= m[2] * from[0] + m[5] * from[1] + m[8] * from[2];
            }
            y[3 * i] = v0; y[3 * i + 1] = v1; y[3 * i + 2] = v2;
        }
    }

    // Inverse of a pivot block. A direction whose stiffness is zero (fixed or empty), or vanished during the
    // elimination, gets a zero row and column and is left to the other levels, as in an empty 3x3 block.
    static M3 pivot_inverse(const M3& m, const double* before) {
        double l[3][3] = {}, w[3][3] = {}, d[3];      // w = l / d: the eliminated row before scaling
        for (int j = 0; j < 3; ++j) {
            double left = m[static_cast<std::size_t>(4 * j)];
            for (int k = 0; k < j; ++k) left -= l[j][k] * w[j][k];
            d[j] = before[j] > 0. && left > 1e-12 * before[j] ? 1. / left : 0.;
            for (int i = j + 1; i < 3; ++i) {
                w[i][j] = m[static_cast<std::size_t>(3 * i + j)];
                for (int k = 0; k < j; ++k) w[i][j] -= l[i][k] * w[j][k];
                l[i][j] = w[i][j] * d[j];
            }
        }
        // rows of the inverse unit triangle
        const double a = -l[1][0], c = -l[2][1], b = l[1][0] * l[2][1] - l[2][0];
        M3 out;
        out[0] = d[0] + a * a * d[1] + b * b * d[2];
        out[1] = out[3] = a * d[1] + b * c * d[2];
        out[2] = out[6] = b * d[2];
        out[4] = d[1] + c * c * d[2];
        out[5] = out[7] = c * d[2];
        out[8] = d[2];
        return out;
    }

    // Group the weak nodes and order every group. Needs only the topology and the moduli.
    void find_strands(Level& L) {
        L.strands.clear();
        L.strandOf.assign(L.N, -1);
        L.strandPlace.assign(L.N, 0);
        const auto& mu = *values.mu;
        const double weak = STRAND_STIFFNESS * *std::max_element(mu.begin(), mu.end());
        std::vector<std::uint8_t> open(L.N, 0);
        for (std::size_t n = 0; n < L.N; ++n) {
            bool all = L.mPtr[n] < L.mPtr[n + 1];
            for (auto k = L.mPtr[n]; all && k < L.mPtr[n + 1]; ++k) all = mu[static_cast<std::size_t>(L.mPiece[static_cast<std::size_t>(k)])] < weak;
            open[n] = all;
        }
        std::vector<std::int32_t> order, local(L.N, 0);
        std::vector<std::size_t> cost;
        using Near = std::bitset<STRAND_NODES>;
        std::vector<Near> near;
        for (std::size_t n = 0; n < L.N; ++n) {
            if (!open[n]) continue;
            // Breadth first. A group beyond the limit becomes several strands. Only the work is bounded by this.
            order.assign(1, static_cast<std::int32_t>(n));
            open[n] = 0;
            for (std::size_t i = 0; i < order.size() && order.size() < STRAND_NODES; ++i) {
                const auto m = static_cast<std::size_t>(order[i]);
                for (auto k = L.ptr[m]; k < L.ptr[m + 1] && order.size() < STRAND_NODES; ++k) {
                    const auto j = static_cast<std::size_t>(L.col[static_cast<std::size_t>(k)]);
                    if (open[j]) order.push_back(static_cast<std::int32_t>(j));
                    open[j] = 0;
                }
            }
            const std::size_t size = order.size();
            if (size < 2) continue;
            const auto id = static_cast<std::int32_t>(L.strands.size());
            for (std::size_t i = 0; i < size; ++i) {
                L.strandOf[static_cast<std::size_t>(order[i])] = id;
                local[static_cast<std::size_t>(order[i])] = static_cast<std::int32_t>(i);
            }
            near.assign(size, {});
            for (std::size_t i = 0; i < size; ++i) {
                const auto m = static_cast<std::size_t>(order[i]);
                for (auto k = L.ptr[m]; k < L.ptr[m + 1]; ++k) {
                    const auto j = static_cast<std::size_t>(L.col[static_cast<std::size_t>(k)]);
                    if (j != m && L.strandOf[j] == id) near[i].set(static_cast<std::size_t>(local[j]));
                }
            }
            // Minimum degree, the lowest index first among equals. Slivers are chains and trees: almost no fill.
            Strand s;
            std::vector<Near> reach;
            std::vector<std::int32_t> rank(size, -1);
            for (std::size_t step = 0; step < size; ++step) {
                std::size_t best = size, degree = STRAND_NODES;
                for (std::size_t i = 0; i < size; ++i)
                    if (rank[i] < 0 && near[i].count() < degree) { best = i; degree = near[i].count(); }
                rank[best] = static_cast<std::int32_t>(step);
                s.nodes.push_back(order[best]);
                const Near mine = near[best];
                reach.push_back(mine);
                for (std::size_t i = 0; i < size; ++i)
                    if (mine[i]) {
                        near[i] |= mine;
                        near[i].reset(i);
                        near[i].reset(best);
                    }
            }
            s.start.assign(1, 0);
            for (const auto& r : reach) {
                const auto from = static_cast<std::ptrdiff_t>(s.below.size());
                for (std::size_t i = 0; i < size; ++i) if (r[i]) s.below.push_back(rank[i]);
                std::sort(s.below.begin() + from, s.below.end());
                s.start.push_back(static_cast<std::int32_t>(s.below.size()));
            }
            s.L.resize(s.below.size());
            s.pivot.resize(size);
            for (std::size_t i = 0; i < size; ++i) L.strandPlace[static_cast<std::size_t>(s.nodes[i])] = static_cast<std::int32_t>(i);
            cost.push_back(s.below.size() + size);
            L.strands.push_back(std::move(s));
        }
        L.held.resize(3 * L.N);
        // Share the strands out in order, a few hundred factor blocks to a task.
        const std::size_t total = std::accumulate(cost.begin(), cost.end(), std::size_t{0});
        const std::size_t share = std::max<std::size_t>(STRAND_TASK, total / 12 + 1);
        L.strandTasks.assign(1, 0);
        for (std::size_t s = 0, sum = 0; s < cost.size(); ++s)
            if ((sum += cost[s]) >= share || s + 1 == cost.size()) {
                L.strandTasks.push_back(s + 1);
                sum = 0;
            }
    }

    // Exact blocks of the current matrix. ``dirty``: only strands holding a changed node.
    void factor_strands(Level& L, Pool& pool, const std::uint8_t* dirty) {
        if (L.strands.empty()) return;
        each_strand(L, pool, nullptr, [&](Strand& s, double*) {
            if (dirty && std::none_of(s.nodes.begin(), s.nodes.end(), [&](std::int32_t n) { return dirty[n]; })) return;
            const auto id = L.strandOf[static_cast<std::size_t>(s.nodes.front())];
            const std::size_t n = s.nodes.size();
            std::fill(s.L.begin(), s.L.end(), M3{});
            const auto block = [&](std::size_t column, std::int32_t row) -> M3& {
                const auto from = s.below.begin() + s.start[column];
                return s.L[static_cast<std::size_t>(std::lower_bound(from, s.below.begin() + s.start[column + 1], row) - s.below.begin())];
            };
            const auto fixed = [&](std::size_t node, std::size_t k) { return !freeMask.empty() && freeMask[3 * node + k] == 0.; };
            std::array<double, 3 * STRAND_NODES> before;
            for (std::size_t i = 0; i < n; ++i) {
                const auto m = static_cast<std::size_t>(s.nodes[i]);
                for (auto k = L.ptr[m]; k < L.ptr[m + 1]; ++k) {
                    const auto c = static_cast<std::size_t>(L.col[static_cast<std::size_t>(k)]);
                    if (L.strandOf[c] != id) continue;
                    const auto j = static_cast<std::size_t>(L.strandPlace[c]);
                    if (j > i) continue;
                    M3& to = j == i ? s.pivot[i] : block(j, static_cast<std::int32_t>(i));
                    const double* v = &L.val[9 * static_cast<std::size_t>(k)];
                    for (std::size_t a = 0; a < 3; ++a)
                        for (std::size_t b = 0; b < 3; ++b) to[3 * a + b] = fixed(m, a) || fixed(c, b) ? 0. : v[3 * a + b];
                }
                for (std::size_t a = 0; a < 3; ++a) before[3 * i + a] = s.pivot[i][4 * a];
            }
            const auto times = [](const M3& a, const M3& b, bool turned) {      // a b, or a b^T
                M3 c;
                for (std::size_t i = 0; i < 3; ++i)
                    for (std::size_t j = 0; j < 3; ++j)
                        c[3 * i + j] = turned ? a[3 * i] * b[3 * j] + a[3 * i + 1] * b[3 * j + 1] + a[3 * i + 2] * b[3 * j + 2]
                                              : a[3 * i] * b[j] + a[3 * i + 1] * b[3 + j] + a[3 * i + 2] * b[6 + j];
                return c;
            };
            for (std::size_t i = 0; i < n; ++i) {
                s.pivot[i] = pivot_inverse(s.pivot[i], &before[3 * i]);
                for (auto q = s.start[i]; q < s.start[i + 1]; ++q) {
                    const M3 old = s.L[static_cast<std::size_t>(q)];
                    s.L[static_cast<std::size_t>(q)] = times(old, s.pivot[i], false);
                    // Every later node this column reaches sees all those before it, in order.
                    for (auto k = s.start[i]; k <= q; ++k) {
                        const M3 t = times(old, s.L[static_cast<std::size_t>(k)], true);
                        const auto row = s.below[static_cast<std::size_t>(q)], column = s.below[static_cast<std::size_t>(k)];
                        M3& to = row == column ? s.pivot[static_cast<std::size_t>(row)] : block(static_cast<std::size_t>(column), row);
                        for (std::size_t e = 0; e < 9; ++e) to[e] -= t[e];
                    }
                }
            }
        });
        for (std::size_t n = 0; n < L.N; ++n)
            if (L.strandOf[n] >= 0) L.dinv[n] = M3{};
    }

    // z = V-cycle(level l) applied to levels[l].b, result in levels[l].x.
    void vcycle(std::size_t l, Pool& pool, bool firstReady, double* rz = nullptr,
                const std::uint8_t* active = nullptr) {
        Level& L = levels[l];
        if (l + 1 == levels.size()) {
            coarsest(L, pool, active);
            return;
        }
        Level& C = levels[l + 1];
        smooth(L, L.x, true, pool, firstReady, nullptr, active);
        spmv(L, L.b.data(), L.x, L.r, true, pool, active);
        // The terminal level uses a dense solve and has no smoother.
        const bool seedCoarse = firstReady && l + 2 < levels.size();
        const double theta = (C.hi + C.lo) / 2.;
        // Each transfer gathers several neighbours per node. Split these
        // earlier than vector updates, never changing a dot product chunk.
        const bool original = values.reference || values.separatePasses || values.singleBlocks;
        const std::size_t width = original ? NODE_CHUNK : 96;
        const std::size_t minimum = original ? PARALLEL_NODES : 170;
        run_level(C, pool, ntasks(C.N, width), [&](std::size_t t) {
            const std::size_t end = std::min(C.N, (t + 1) * width);
            for (std::size_t c = t * width; c < end; ++c) {
                if (active && !active[C.comp[c]]) continue;
                double s0 = 0., s1 = 0., s2 = 0.;
                for (auto k = L.rPtr[c]; k < L.rPtr[c + 1]; ++k) {
                    const std::size_t n = 3 * static_cast<std::size_t>(L.rCol[static_cast<std::size_t>(k)]);
                    const double w = L.rW[static_cast<std::size_t>(k)];
                    s0 += w * L.r[n]; s1 += w * L.r[n + 1]; s2 += w * L.r[n + 2];
                }
                C.b[3 * c] = s0; C.b[3 * c + 1] = s1; C.b[3 * c + 2] = s2;
                if (seedCoarse) first_increment(C, c, s0, s1, s2, theta);
            }
        }, minimum);
        vcycle(l + 1, pool, seedCoarse, nullptr, active);
        const bool masked = l == 0 && !freeMask.empty();
        run_level(L, pool, ntasks(L.N, width), [&](std::size_t t) {
            const std::size_t end = std::min(L.N, (t + 1) * width);
            for (std::size_t n = t * width; n < end; ++n) {
                if (active && !active[L.comp[n]]) continue;
                double s0 = 0., s1 = 0., s2 = 0.;
                for (auto k = L.pPtr[n]; k < L.pPtr[n + 1]; ++k) {
                    const std::size_t c = 3 * static_cast<std::size_t>(L.pCol[static_cast<std::size_t>(k)]);
                    const double w = L.pW[static_cast<std::size_t>(k)];
                    s0 += w * C.x[c]; s1 += w * C.x[c + 1]; s2 += w * C.x[c + 2];
                }
                if (masked) {
                    s0 *= freeMask[3 * n]; s1 *= freeMask[3 * n + 1]; s2 *= freeMask[3 * n + 2];
                }
                L.x[3 * n] += s0; L.x[3 * n + 1] += s1; L.x[3 * n + 2] += s2;
            }
        }, minimum);
        smooth(L, L.x, false, pool, false, rz, active);
    }

    void coarsest(Level& L, Pool& pool, const std::uint8_t* active = nullptr) {
        run_level(L, pool, L.dense.size(), [&](std::size_t c) {
            const auto& D = L.dense[c];
            if (active && !active[L.comp[D.dofs.front() / 3]]) return;
            const std::size_t n = D.dofs.size();
            std::vector<double> scratch;
            const bool scalar = values.scalarKernels || values.reference;
            if (scalar) scratch.resize(n);
            double* y = scalar ? scratch.data() : L.d.data() + D.offset;
            for (std::size_t i = 0; i < n; ++i) y[i] = L.b[static_cast<std::size_t>(D.dofs[i])];
            // The three coordinates of a node share their first structural
            // column. Subtract the shared prefix in three independent chains,
            // then resolve the dependencies within the diagonal 3x3 block.
            if (!scalar) {
                for (std::size_t i = 0; i < n; i += 3) {
                    const double* a = &D.L[i * n];
                    const double* b = a + n;
                    const double* c = b + n;
                    double u = y[i], v = y[i + 1], w = y[i + 2];
                    for (std::size_t k = D.first[i]; k < i; ++k) {
                        u -= a[k] * y[k];
                        v -= b[k] * y[k];
                        w -= c[k] * y[k];
                    }
                    y[i] = u / a[i];
                    y[i + 1] = (v - b[i] * y[i]) / b[i + 1];
                    y[i + 2] = (w - c[i] * y[i] - c[i + 1] * y[i + 1]) / c[i + 2];
                }
            } else for (std::size_t i = 0; i < n; ++i) {
                double t = y[i];
                for (std::size_t k = D.first[i]; k < i; ++k) t -= D.L[i * n + k] * y[k];
                y[i] = t / D.L[i * n + i];
            }
            bool finite = true;
            for (std::size_t i = n; i-- > 0;) {
                double t = y[i];
                if (D.end.empty()) {
                    for (std::size_t k = i + 1; k < n; ++k) t -= D.L[k * n + i] * y[k];
                } else {
                    const double* row = D.L.data() + i * n;
                    std::size_t k = i + 1;
                    for (; k < D.end[i]; ++k) t -= row[k] * y[k];
                    // Structural zeros still matter for a -0 result or a
                    // nonfinite input. Preserve those operations exactly.
                    if (!finite || t == 0.)
                        for (; k < n; ++k) t -= D.L[k * n + i] * y[k];
                }
                y[i] = t / D.L[i * n + i];
                finite &= std::isfinite(y[i]);
            }
            for (std::size_t i = 0; i < n; ++i) L.x[static_cast<std::size_t>(D.dofs[i])] = y[i];
        });
    }

    // ------------------------------------------------------------------------------------------------ assembly

    void zero_values(Level& L, Pool& pool) {
        run_level(L, pool, ntasks(L.N, NODE_CHUNK), [&](std::size_t t) {
            const std::size_t end = std::min(L.N, (t + 1) * NODE_CHUNK);
            const auto from = 9 * static_cast<std::size_t>(L.ptr[t * NODE_CHUNK]), to = 9 * static_cast<std::size_t>(L.ptr[end]);
            std::fill(L.val.begin() + static_cast<std::ptrdiff_t>(from), L.val.begin() + static_cast<std::ptrdiff_t>(to), 0.);
        });
    }

    void add_block(Level& L, std::size_t p, int a, int b, const double* blk) {
        double* v = &L.val[9 * static_cast<std::size_t>(L.slot[64 * p + static_cast<std::size_t>(8 * a + b)])];
        for (int k = 0; k < 9; ++k) v[k] += blk[k];
    }

    void scatter_matrix(Level& L, std::size_t p, const Mat24& A, const std::uint8_t* dirty = nullptr) {
        for (int a = 0; a < 8; ++a) {
            if (dirty && !dirty[L.pieces[p][a]]) continue;
            for (int b = 0; b < 8; ++b) {
                double blk[9];
                for (int i = 0; i < 3; ++i)
                    for (int j = 0; j < 3; ++j) blk[3 * i + j] = A[static_cast<std::size_t>(24 * (3 * a + i) + 3 * b + j)];
                add_block(L, p, a, b, blk);
            }
        }
    }

    // Level 0: rotated piece tangents by colour, node terms, rank terms.
    void assemble0(Pool& pool) {
        Level& L = levels[0];
        const auto& rot = *values.rot;
        const auto& mu = *values.mu;
        const auto& kappa = *values.kappa;
        zero_values(L, pool);
        for (int c = 0; c < 8; ++c)
            pool.run(L.tasks[c].size(), [&](std::size_t t) {
                Mat24 A;
                for (std::size_t i = L.tasks[c][t][0]; i < L.tasks[c][t][1]; ++i) {
                    const auto p = static_cast<std::size_t>(L.colorPieces[i]);
                    if (values.tangent) A = (*values.tangent)[p];
                    else element_matrix(ref, rot[p], mu[p], kappa[p], A);
                    if (values.spin) (*values.spin)[p].assemble(A);
                    scatter_matrix(L, p, A);
                }
            });
        const auto& ns = *values.nodeScalar;
        const auto* nm = values.nodeMatrix;
        pool.run(ntasks(L.N, NODE_CHUNK), [&](std::size_t t) {
            const std::size_t end = std::min(L.N, (t + 1) * NODE_CHUNK);
            for (std::size_t n = t * NODE_CHUNK; n < end; ++n) {
                double* v = &L.val[9 * static_cast<std::size_t>(L.diagSlot[n])];
                for (int i = 0; i < 3; ++i) v[4 * i] += ns[n];
                if (nm)
                    for (int k = 0; k < 9; ++k) v[k] += (*nm)[n][static_cast<std::size_t>(k)];
            }
        });
    }

    // Save the rank-free blocks a round will touch, before scattering any rank. Restoring them instead of
    // subtracting old penalties preserves the summation order even for overlapping, very stiff constraints.
    std::vector<std::pair<int, M3>> fineBase;
    std::vector<std::pair<int, Mat24>> coarseBase;
    std::vector<std::uint8_t> savedFine, savedCoarse;
    const bool repeatRankBases = [] {
        const auto* paths = std::getenv("RESECTIONLAB_REFERENCE_PATHS");
        std::string names = "," + std::string(paths ? paths : "") + ",";
        names.erase(std::remove(names.begin(), names.end(), ' '), names.end());
        return names.find(",soft-repeat-rank-bases,") != std::string::npos;
    }();

    // During one linearization only the ordered rank list changes. A changed rank
    // invalidates eight fine block rows (including contributions from neighbouring
    // pieces) and one coarse element. Replay those destinations from the unmodified
    // matrix in input order. Subtracting old penalties would lose low bits.
    struct Destinations {
        std::vector<std::size_t> base;
        std::vector<std::uint8_t> dirty;
        std::vector<int> touched;
        static constexpr auto missing = std::numeric_limits<std::size_t>::max();

        void begin(std::size_t size, bool reuse) {
            if (!reuse) {
                base.assign(size, missing);
                dirty.assign(size, 0);
            } else for (auto i : touched) dirty[i] = 0;
            touched.clear();
        }
        void mark(int i) {
            if (!dirty[i]) touched.push_back(i);
            dirty[i] = 1;
        }
    } fine, coarse;
    std::vector<double> rowBase;
    std::vector<Rank> previousRanks;
    bool incremental = false;

    void changed_ranks(bool reuse) {
        auto& L = levels[0];
        const bool multi = levels.size() > 1;
        fine.begin(L.N, reuse);
        if (multi) coarse.begin(levels[1].pieces.size(), reuse);
        if (!reuse) {
            previousRanks.clear();
            rowBase.clear();
            coarseBase.clear();
        }
        const auto mark = [&](const Rank& r) {
            if (r.piece < 0) return;
            for (int n : L.pieces[r.piece]) fine.mark(n);
            if (multi) coarse.mark(L.pieceC[r.piece]);
        };
        // Match an ordered subsequence. Repeated indices (bilateral and paired
        // rows) are safe even if the match is incomplete: mark both differences.
        const auto& next = *values.ranks;
        std::size_t i = 0, j = 0;
        while (i < previousRanks.size() && j < next.size()) {
            const auto& a = previousRanks[i];
            const auto& b = next[j];
            if (a.row < b.row) { mark(a); ++i; continue; }
            if (a.row > b.row) { mark(b); ++j; continue; }
            if (a.piece != b.piece || a.directional != b.directional ||
                std::memcmp(&a.k, &b.k, sizeof(a.k)) || std::memcmp(a.w, b.w, sizeof(a.w)) ||
                std::memcmp(a.n, b.n, sizeof(a.n))) {
                mark(a);
                mark(b);
            }
            ++i;
            ++j;
        }
        for (; i < previousRanks.size(); ++i) mark(previousRanks[i]);
        for (; j < next.size(); ++j) mark(next[j]);
        previousRanks = next;
        for (auto n : fine.touched) {
            auto& offset = fine.base[n];
            auto* row = L.val.data() + 9 * static_cast<std::size_t>(L.ptr[n]);
            const auto length = 9 * (L.ptr[n + 1] - L.ptr[n]);
            if (offset == Destinations::missing) {
                offset = rowBase.size();
                rowBase.insert(rowBase.end(), row, row + length);
            } else std::copy_n(rowBase.data() + offset, length, row);
        }
    }

    // A rank touches eight fine block rows. Two pieces may share nodes, so
    // partition by destination node, never by piece. Append in input order
    // to preserve every addition even with overlapping constraints.
    static constexpr std::size_t RANK_BINS = 16;
    struct RankRow { const Rank* rank; int corner; };
    std::array<std::vector<RankRow>, RANK_BINS> fineRows;
    std::array<std::vector<const Rank*>, RANK_BINS> coarseRows;

    bool parallel_ranks(const Pool& pool) const {
        return pool.workers() > 1 && values.ranks->size() >= 96
               && !values.serialRanks && !values.scalarKernels && !values.reference;
    }

    void save_blocks(bool reuse) {
        Level& L = levels[0];
        if (reuse)
            for (const auto& [slot, block] : fineBase)
                std::copy_n(block.data(), 9, L.val.data() + 9 * slot);
        // A ranks-only round has just restored the old base on both levels.
        // Preserve those copies. Only the first rank to reach a new piece
        // needs to gather blocks, still before any row is scattered.
        if (!reuse || repeatRankBases || values.reference || values.serialRanks ||
            values.synchronous || values.schedule || savedFine.size() != L.pieces.size()) {
            fineBase.clear();
            coarseBase.clear();
            savedFine.assign(L.pieces.size(), 0);
            savedCoarse.clear();
        }
        auto& saved = savedFine;
        for (const auto& rk : *values.ranks) {
            if (rk.piece < 0 || saved[rk.piece]) continue;
            saved[rk.piece] = 1;
            for (int k = 0; k < 64; ++k) {
                const auto slot = L.slot[64 * rk.piece + k];
                auto& block = fineBase.emplace_back();
                block.first = slot;
                std::copy_n(L.val.data() + 9 * slot, 9, block.second.data());
            }
        }
    }

    void ranks0(bool reuse, Pool& pool) {
        Level& L = levels[0];
        if (incremental) changed_ranks(reuse);
        else save_blocks(reuse);
        const auto scatter = [&](const Rank& rk, int a) {
            const auto p = static_cast<std::size_t>(rk.piece);
            for (int b = 0; b < 8; ++b) {
                const double s = rk.k * rk.w[a] * rk.w[b];
                double blk[9] = {};
                if (rk.directional) {
                    for (int i = 0; i < 3; ++i)
                        for (int j = 0; j < 3; ++j) blk[3 * i + j] = s * rk.n[i] * rk.n[j];
                } else {
                    blk[0] = blk[4] = blk[8] = s;
                }
                add_block(L, p, a, b, blk);
            }
        };
        if (!parallel_ranks(pool)) {
            for (const auto& rk : *values.ranks)
                if (rk.piece >= 0) for (int a = 0; a < 8; ++a)
                    if (!incremental || fine.dirty[L.pieces[rk.piece][a]]) scatter(rk, a);
            return;
        }
        for (auto& bin : fineRows) bin.clear();
        for (const auto& rk : *values.ranks) {
            if (rk.piece < 0) continue;
            for (int a = 0; a < 8; ++a) {
                const int n = L.pieces[rk.piece][a];
                if (!incremental || fine.dirty[n]) fineRows[n % RANK_BINS].push_back({&rk, a});
            }
        }
        pool.run(RANK_BINS, [&](std::size_t t) {
            for (const auto& row : fineRows[t]) scatter(*row.rank, row.corner);
        });
    }

    // Level 1 from level 0: reference projections of the unrotated tangents rotated by the first child's rotation,
    // exact projections of the node terms, the rank terms and of every piece with a fixed dof.
    void project_piece(const Level& F, std::size_t p, const Mat24& A, Mat24& Q) const {
        // Do not skip a zero product if its other factor could be nonfinite
        // (including overflow in the first pass). Both sums start at +0.
        bool safe = !values.denseProjection && !values.reference && !values.scalarKernels;
        for (double v : A) safe &= std::abs(v) <= std::numeric_limits<double>::max() / 8.;
        if (!safe) return project(A, F.W[p], Q);
        constexpr std::array run{project_child<0>, project_child<1>, project_child<2>, project_child<3>,
                                 project_child<4>, project_child<5>, project_child<6>, project_child<7>};
        run[color_of(F.elem[p])](A, Q);
    }

    void galerkin1(Pool& pool) {
        Level& F = levels[0];
        Level& C = levels[1];
        const auto& rot = *values.rot;
        const auto& mu = *values.mu;
        const auto& kappa = *values.kappa;
        const auto& ns = *values.nodeScalar;
        const auto* nm = values.nodeMatrix;
        const auto& fixed = *values.fixed;
        const std::size_t PC = C.pieces.size();
        C.A.resize(PC);
        pool.run(ntasks(PC, 64), [&](std::size_t t) {
            const std::size_t end = std::min(PC, (t + 1) * 64);
            Mat24 U, E;
            for (std::size_t q = t * 64; q < end; ++q) {
                std::fill(U.begin(), U.end(), 0.);
                const auto first = static_cast<std::size_t>(F.grp[static_cast<std::size_t>(F.grpPtr[q])]);
                bool any = false;
                for (auto k = F.grpPtr[q]; k < F.grpPtr[q + 1]; ++k) {
                    const auto p = static_cast<std::size_t>(F.grp[static_cast<std::size_t>(k)]);
                    if (pieceFixed[p] || values.spin || values.tangent) continue;
                    any = true;
                    const auto& e = F.elem[p];
                    const int s = static_cast<int>((e[0] & 1) * 4 + (e[1] & 1) * 2 + (e[2] & 1));
                    const auto& kd = refDev[static_cast<std::size_t>(s)];
                    const auto& kv = refVol[static_cast<std::size_t>(s)];
                    for (std::size_t i = 0; i < 576; ++i) U[i] += mu[p] * kd[i] + kappa[p] * kv[i];
                }
                auto& Q = C.A[q];
                std::fill(Q.begin(), Q.end(), 0.);
                if (any) {
                    const auto& r = rot[first];
                    for (int a = 0; a < 8; ++a)
                        for (int b = 0; b < 8; ++b) {
                            double blk[9], g[9];
                            for (int i = 0; i < 3; ++i)
                                for (int j = 0; j < 3; ++j) blk[3 * i + j] = U[static_cast<std::size_t>(24 * (3 * a + i) + 3 * b + j)];
                            rotate_block(r, blk, g);
                            for (int i = 0; i < 3; ++i)
                                for (int j = 0; j < 3; ++j) Q[static_cast<std::size_t>(24 * (3 * a + i) + 3 * b + j)] = g[3 * i + j];
                        }
                }
                for (auto k = F.grpPtr[q]; k < F.grpPtr[q + 1]; ++k) {
                    const auto p = static_cast<std::size_t>(F.grp[static_cast<std::size_t>(k)]);
                    if (!pieceFixed[p] && !values.spin && !values.tangent) continue;
                    if (values.tangent) E = (*values.tangent)[p];
                    else element_matrix(ref, rot[p], mu[p], kappa[p], E);
                    if (values.spin) (*values.spin)[p].assemble(E);
                    for (int a = 0; a < 24; ++a)
                        if (fixed[3 * static_cast<std::size_t>(F.pieces[p][static_cast<std::size_t>(a / 3)]) + static_cast<std::size_t>(a % 3)])
                            for (int b = 0; b < 24; ++b) E[static_cast<std::size_t>(24 * a + b)] = E[static_cast<std::size_t>(24 * b + a)] = 0.;
                    project_piece(F, p, E, Q);
                }
                for (auto k = F.qnPtr[q]; k < F.qnPtr[q + 1]; ++k) {
                    const auto n = static_cast<std::size_t>(F.qn[static_cast<std::size_t>(k)]);
                    double m[9] = {ns[n], 0., 0., 0., ns[n], 0., 0., 0., ns[n]};
                    if (nm)
                        for (int i = 0; i < 9; ++i) m[i] += (*nm)[n][static_cast<std::size_t>(i)];
                    bool nonzero = false;
                    for (int i = 0; i < 3; ++i)
                        for (int j = 0; j < 3; ++j) {
                            if (fixed[3 * n + static_cast<std::size_t>(i)] || fixed[3 * n + static_cast<std::size_t>(j)]) m[3 * i + j] = 0.;
                            nonzero = nonzero || m[3 * i + j] != 0.;
                        }
                    if (!nonzero) continue;
                    const auto& w = F.nodeW[n];
                    for (int c = 0; c < 8; ++c) {
                        if (w[static_cast<std::size_t>(c)] == 0.) continue;
                        for (int d = 0; d < 8; ++d) {
                            const double s = w[static_cast<std::size_t>(c)] * w[static_cast<std::size_t>(d)];
                            if (s == 0.) continue;
                            for (int i = 0; i < 3; ++i)
                                for (int j = 0; j < 3; ++j) Q[static_cast<std::size_t>(24 * (3 * c + i) + 3 * d + j)] += s * m[3 * i + j];
                        }
                    }
                }
            }
        });
    }

    void ranks1(Pool& pool) {
        Level& F = levels[0];
        Level& C = levels[1];
        const auto& fixed = *values.fixed;
        if (incremental) {
            for (int q : coarse.touched) {
                auto& offset = coarse.base[q];
                if (offset == Destinations::missing) {
                    offset = coarseBase.size();
                    coarseBase.emplace_back(q, C.A[q]);
                } else C.A[q] = coarseBase[offset].second;
            }
        } else {
            if (savedCoarse.size() != C.pieces.size()) savedCoarse.assign(C.pieces.size(), 0);
            for (const auto& rk : *values.ranks) {
                if (rk.piece < 0) continue;
                const auto q = F.pieceC[rk.piece];
                if (!savedCoarse[q]) coarseBase.emplace_back(q, C.A[q]);
                savedCoarse[q] = 1;
            }
        }
        // Each coarse piece owns a separate matrix, including where
        // neighbouring pieces share fine nodes. Group by that matrix.
        const auto scatter = [&](const Rank& rk) {
            const auto p = static_cast<std::size_t>(rk.piece);
            auto& Q = C.A[static_cast<std::size_t>(F.pieceC[p])];
            if (rk.directional && !pieceFixed[p] && !values.serialRanks && !values.scalarKernels && !values.reference) {
                // With all degrees of freedom free, projection is identical
                // along all axes. Keep the multiply order of each entry.
                double g[24], normal[24];
                for (int c = 0; c < 8; ++c) {
                    double sum = 0.;
                    for (int a = 0; a < 8; ++a) sum += rk.w[a] * F.W[p][8 * a + c];
                    for (int i = 0; i < 3; ++i) {
                        g[3 * c + i] = sum;
                        normal[3 * c + i] = rk.n[i];
                    }
                }
                for (int i = 0; i < 24; ++i) {
                    const double left = rk.k * g[i] * normal[i];
                    for (int j = 0; j < 24; ++j) Q[24 * i + j] += left * g[j] * normal[j];
                }
                return;
            }
            double g[3][8] = {};
            for (int i = 0; i < 3; ++i)
                for (int c = 0; c < 8; ++c) {
                    double s = 0.;
                    for (int a = 0; a < 8; ++a)
                        if (!fixed[3 * static_cast<std::size_t>(F.pieces[p][static_cast<std::size_t>(a)]) + static_cast<std::size_t>(i)])
                            s += rk.w[a] * F.W[p][static_cast<std::size_t>(8 * a + c)];
                    g[i][c] = s;
                }
            for (int c = 0; c < 8; ++c)
                for (int d = 0; d < 8; ++d)
                    for (int i = 0; i < 3; ++i)
                        for (int j = 0; j < 3; ++j) {
                            const double v = rk.directional ? rk.k * g[i][c] * rk.n[i] * g[j][d] * rk.n[j]
                                                            : (i == j ? rk.k * g[i][c] * g[j][d] : 0.);
                            Q[static_cast<std::size_t>(24 * (3 * c + i) + 3 * d + j)] += v;
                        }
        };
        if (!parallel_ranks(pool)) {
            for (const auto& rk : *values.ranks)
                if (rk.piece >= 0 && (!incremental || coarse.dirty[F.pieceC[rk.piece]])) scatter(rk);
            return;
        }
        for (auto& bin : coarseRows) bin.clear();
        for (const auto& rk : *values.ranks)
            if (rk.piece >= 0 && (!incremental || coarse.dirty[F.pieceC[rk.piece]]))
                coarseRows[F.pieceC[rk.piece] % RANK_BINS].push_back(&rk);
        pool.run(RANK_BINS, [&](std::size_t t) {
            for (const auto* rk : coarseRows[t]) scatter(*rk);
        });
    }

    // Level l + 1 from explicit level-l matrices: exact Galerkin products.
    void galerkin(std::size_t l, Pool& pool, bool partial) {
        Level& F = levels[l];
        Level& C = levels[l + 1];
        const std::size_t PC = C.pieces.size();
        C.A.resize(PC);
        if (partial) {
            C.changedPieces.assign(PC, 0);
            for (std::size_t p = 0; p < F.pieces.size(); ++p)
                if (F.changedPieces[p]) C.changedPieces[F.pieceC[p]] = 1;
        }
        pool.run(ntasks(PC, 16), [&](std::size_t t) {
            const std::size_t end = std::min(PC, (t + 1) * 16);
            for (std::size_t q = t * 16; q < end; ++q) {
                if (partial && !C.changedPieces[q]) continue;
                auto& Q = C.A[q];
                std::fill(Q.begin(), Q.end(), 0.);
                for (auto k = F.grpPtr[q]; k < F.grpPtr[q + 1]; ++k) {
                    const auto p = static_cast<std::size_t>(F.grp[static_cast<std::size_t>(k)]);
                    project_piece(F, p, F.A[p], Q);
                }
            }
        });
    }

    void assemble_explicit(Level& L, Pool& pool, bool partial) {
        if (partial) {
            // Revisit every incident piece of a dirty node in the original
            // colour order, including neighbours whose own matrix is unchanged.
            L.changedNodes.assign(L.N, 0);
            for (std::size_t p = 0; p < L.pieces.size(); ++p)
                if (L.changedPieces[p]) for (auto n : L.pieces[p]) L.changedNodes[n] = 1;
            for (std::size_t n = 0; n < L.N; ++n)
                if (L.changedNodes[n])
                    std::fill_n(L.val.data() + 9 * static_cast<std::size_t>(L.ptr[n]), 9 * (L.ptr[n + 1] - L.ptr[n]), 0.);
        } else zero_values(L, pool);
        for (int c = 0; c < 8; ++c)
            run_level(L, pool, L.tasks[c].size(), [&](std::size_t t) {
                for (std::size_t i = L.tasks[c][t][0]; i < L.tasks[c][t][1]; ++i) {
                    const auto p = static_cast<std::size_t>(L.colorPieces[i]);
                    scatter_matrix(L, p, L.A[p], partial ? L.changedNodes.data() : nullptr);
                }
            });
    }

    // Block-Jacobi inverses; rows of fixed (or empty) dofs are zero.
    void jacobi(Level& L, bool level0, Pool& pool, const std::uint8_t* dirty) {
        run_level(L, pool, ntasks(L.N, NODE_CHUNK), [&](std::size_t t) {
            const std::size_t end = std::min(L.N, (t + 1) * NODE_CHUNK);
            for (std::size_t n = t * NODE_CHUNK; n < end; ++n) {
                if (dirty && !dirty[n]) continue;
                M3 m;
                const double* v = &L.val[9 * static_cast<std::size_t>(L.diagSlot[n])];
                for (int k = 0; k < 9; ++k) m[static_cast<std::size_t>(k)] = v[k];
                bool off[3];
                for (int i = 0; i < 3; ++i) {
                    off[i] = (level0 && !freeMask.empty() && freeMask[3 * n + static_cast<std::size_t>(i)] == 0.) || !(m[static_cast<std::size_t>(4 * i)] > 0.);
                    if (off[i])
                        for (int j = 0; j < 3; ++j) {
                            m[static_cast<std::size_t>(3 * i + j)] = i == j ? 1. : 0.;
                            m[static_cast<std::size_t>(3 * j + i)] = i == j ? 1. : 0.;
                        }
                }
                M3 inv = hex8::inverse3(m);
                for (int i = 0; i < 3; ++i)
                    if (off[i])
                        for (int j = 0; j < 3; ++j) inv[static_cast<std::size_t>(3 * i + j)] = inv[static_cast<std::size_t>(3 * j + i)] = 0.;
                L.dinv[n] = inv;
            }
        });
    }

    static void conservative_bound(Level& L) {
        L.hi = 8.;
        L.lo = L.hi / (HI_FACTOR * LO_RATIO);
    }

    // Each PSD term E (element, projected element, hold, contact or support) acts on at most
    // eight nodes. Writing E = B^T B, ||sum_i B_i x_i||^2 <= 8 sum_i ||B_i x_i||^2.
    // Summing gives A <= 8 blockdiag(A) on every level, also after masking fixed dofs.
    // A short power iteration can underestimate this on a regular grid, making the symmetric
    // Chebyshev V-cycle indefinite. Preserve the old ratio between the two ends of the interval.
    void bound(Level& L, Pool& pool) {
        // Keep the established iterates of shallower regions. On deep hierarchies the six-step
        // estimate missed the fine-grid spectral edge, including on a plain, uncut block: from
        // four levels (a box of 8^3 one-millimetre elements on far-field support alone broke down
        // at iteration 0 with the estimate). Detached pieces can also stop coarsening above the
        // dense threshold. On these fragmented meshes the power estimate can make the V-cycle indefinite.
        // The estimate knows only 3x3 blocks.
        if (!L.strands.empty() || (!values.powerBounds && (levels.size() >= 4 || 3 * levels.back().N > COARSEST_DOFS))) {
            conservative_bound(L);
            return;
        }
        std::vector<double>& x = L.x;
        std::vector<double>& y = L.r;
        std::vector<double>& z = L.d;
        for (std::size_t n = 0; n < L.N; ++n) {
            const auto& m = L.dinv[n];
            for (int i = 0; i < 3; ++i) {
                const double on = m[static_cast<std::size_t>(4 * i)] != 0. ? 1. : 0.;
                x[3 * n + static_cast<std::size_t>(i)] = on * (1. + .5 * std::sin(1.7 * static_cast<double>(3 * n + static_cast<std::size_t>(i)) + .3));
            }
        }
        double lambda = 1.;
        for (int k = 0; k < POWER_STEPS; ++k) {
            const double nx = std::sqrt(dot(x, x, L.N, pool));
            if (!(nx > 0.)) break;
            for (auto& v : x) v /= nx;
            spmv(L, nullptr, x, y, false, pool);
            run_level(L, pool, ntasks(L.N, NODE_CHUNK), [&](std::size_t t) {
                const std::size_t end = std::min(L.N, (t + 1) * NODE_CHUNK);
                for (std::size_t n = t * NODE_CHUNK; n < end; ++n) {
                    const auto& m = L.dinv[n];
                    const double a = y[3 * n], b = y[3 * n + 1], c = y[3 * n + 2];
                    z[3 * n] = m[0] * a + m[1] * b + m[2] * c;
                    z[3 * n + 1] = m[3] * a + m[4] * b + m[5] * c;
                    z[3 * n + 2] = m[6] * a + m[7] * b + m[8] * c;
                }
            });
            lambda = dot(x, z, L.N, pool);
            std::swap(x, z);
        }
        if (!(lambda > 0.) || !std::isfinite(lambda)) lambda = 1.;
        L.hi = HI_FACTOR * lambda;
        L.lo = lambda / LO_RATIO;
    }

    void factor_coarsest(Level& L, Pool& pool) {
        std::vector<std::vector<std::int32_t>> dofs(static_cast<std::size_t>(std::max(1, L.ncomp)));
        for (std::size_t n = 0; n < L.N; ++n)
            for (int i = 0; i < 3; ++i) dofs[static_cast<std::size_t>(L.comp[n])].push_back(static_cast<std::int32_t>(3 * n + static_cast<std::size_t>(i)));
        L.dense.clear();
        std::size_t offset = 0;
        for (auto& d : dofs) {
            if (d.empty()) continue;
            L.dense.push_back({std::move(d), {}, {}, offset, {}});
            offset += L.dense.back().dofs.size();
        }
        std::vector<std::int32_t> local(3 * L.N, -1);
        for (const auto& D : L.dense)
            for (std::size_t i = 0; i < D.dofs.size(); ++i) local[static_cast<std::size_t>(D.dofs[i])] = static_cast<std::int32_t>(i);
        run_level(L, pool, L.dense.size(), [&](std::size_t c) {
            auto& D = L.dense[c];
            const std::size_t n = D.dofs.size();
            D.L.assign(n * n, 0.);
            D.first.assign(n, 0);
            for (std::size_t i = 0; i < n; ++i) {
                const auto dof = static_cast<std::size_t>(D.dofs[i]);
                const auto node = dof / 3, ci = dof % 3;
                // With this ordering Cholesky never fills before the first structural entry
                // of a row. Fragmentation can stop coarsening while the main body is large.
                // Omit only leading structural zeros, preserving every other subtraction.
                if (!values.reference) D.first[i] = local[3 * L.col[L.ptr[node]]];
                for (auto k = L.ptr[node]; k < L.ptr[node + 1]; ++k) {
                    const auto m = static_cast<std::size_t>(L.col[static_cast<std::size_t>(k)]);
                    for (std::size_t cj = 0; cj < 3; ++cj) {
                        const auto j = local[3 * m + cj];
                        D.L[i * n + static_cast<std::size_t>(j)] = L.val[9 * static_cast<std::size_t>(k) + 3 * ci + cj];
                    }
                }
            }
            const bool level0 = &L == &levels[0] && !freeMask.empty();
            for (std::size_t i = 0; i < n; ++i)
                if (!(D.L[i * n + i] > 0.) || (level0 && freeMask[static_cast<std::size_t>(D.dofs[i])] == 0.)) {
                    // a fixed dof, or an empty one (every fine contributor fixed): decoupled
                    for (std::size_t k = 0; k < n; ++k) D.L[i * n + k] = D.L[k * n + i] = 0.;
                    D.L[i * n + i] = 1.;
                }
            // An incomplete hierarchy can leave hundreds of degrees of freedom
            // in the terminal solve. Mirror the factor into its unused upper
            // triangle, so back substitution reads a contiguous prefix. Column
            // j can only reach rows with first[i] <= j, even after fill-in.
            const bool mirror = n >= 48 && !values.columnSolve && !values.scalarKernels && !values.reference;
            if (mirror) {
                D.end.resize(n);
                for (std::size_t i = 0; i < n; ++i) D.end[D.first[i]] = i + 1;
                for (std::size_t j = 1; j < n; ++j) D.end[j] = std::max(D.end[j], D.end[j - 1]);
            }
            for (std::size_t j = 0; j < n; ++j) {
                double s = D.L[j * n + j];
                for (std::size_t k = D.first[j]; k < j; ++k) s -= D.L[j * n + k] * D.L[j * n + k];
                if (!(s > 0.)) s = std::fabs(D.L[j * n + j]) > 0. ? std::fabs(D.L[j * n + j]) * 1e-12 : 1.;
                const double d = std::sqrt(s);
                D.L[j * n + j] = d;
                const auto end = mirror ? D.end[j] : n;
                for (std::size_t i = j + 1; i < end; ++i) {
                    if (D.first[i] > j) {
                        if (mirror) D.L[j * n + i] = 0.;
                        continue;
                    }
                    double t = D.L[i * n + j];
                    for (std::size_t k = std::max(D.first[i], D.first[j]); k < j; ++k) t -= D.L[i * n + k] * D.L[j * n + k];
                    D.L[i * n + j] = t / d;
                    if (mirror) D.L[j * n + i] = D.L[i * n + j];
                }
            }
        });
    }
};

// ======================================================================================================== Solver

Solver::Solver() : impl_(std::make_unique<Impl>()) {}
Solver::~Solver() = default;

bool Solver::ready() const { return impl_->ready; }

void Solver::topology(const hex8::Reference& ref, std::vector<std::array<std::int32_t, 8>> pieces,
                      std::vector<std::array<std::int64_t, 3>> elements, std::vector<std::array<std::int64_t, 3>> nodes,
                      std::vector<std::int32_t> component, std::int32_t components, Pool& pool, bool reference) {
    (void)pool;
    auto& I = *impl_;
    I.ref = ref;
    // Unit-modulus Galerkin projections of a child element at each of the 8 positions of its coarse element.
    Mat24 kd, kv;
    for (std::size_t i = 0; i < 576; ++i) kd[i] = ref.kdev[i];
    for (int i = 0; i < 24; ++i)
        for (int j = 0; j < 24; ++j) kv[static_cast<std::size_t>(24 * i + j)] = ref.volume * ref.div[static_cast<std::size_t>(i)] * ref.div[static_cast<std::size_t>(j)];
    for (int s = 0; s < 8; ++s) {
        std::array<double, 64> W{};
        for (int a = 0; a < 8; ++a) {
            double t[3], w[8];
            for (int ax = 0; ax < 3; ++ax) t[ax] = (hex8::CORNER[s][ax] + hex8::CORNER[a][ax]) / 2.;
            hex8::corner_weights(t, w);
            for (int c = 0; c < 8; ++c) W[static_cast<std::size_t>(8 * a + c)] = w[c];
        }
        I.refDev[static_cast<std::size_t>(s)].fill(0.);
        I.refVol[static_cast<std::size_t>(s)].fill(0.);
        project(kd, W, I.refDev[static_cast<std::size_t>(s)]);
        project(kv, W, I.refVol[static_cast<std::size_t>(s)]);
    }
    I.levels.clear();
    I.levels.emplace_back();
    Level& L0 = I.levels[0];
    L0.N = nodes.size();
    L0.pieces = std::move(pieces);
    L0.elem = std::move(elements);
    L0.pos = std::move(nodes);
    L0.comp = std::move(component);
    L0.ncomp = components;
    Impl::pattern(L0, reference);
    // Coarsen while it pays: stop at a small problem, a weak reduction, or the level limit.
    while (I.levels.size() < static_cast<std::size_t>(MAX_LEVELS) && 3 * I.levels.back().N > COARSEST_DOFS) {
        Level C = Impl::coarsen(I.levels.back());
        if (static_cast<double>(C.N) > .8 * static_cast<double>(I.levels.back().N)) {
            // No useful reduction (many isolated pieces): this level becomes the coarsest.
            I.levels.back().pieceC.clear();
            break;
        }
        Impl::pattern(C, reference);
        I.levels.push_back(std::move(C));
    }
    I.ready = !I.levels.front().pieces.empty();   // push_back may have invalidated L0
}

// Each pressure point is a tributary patch centroid, an unresolved single
// sample or an anatomy constraint. For gap g, d(g)/d(u_i) = N_i n = a.
// The nodal residual gets k min(g,0) a and its tangent gets k a a^T while closed.
// A symmetric sweep of local Newton steps solves for the three translations of
// each loaded node with its neighbours frozen. Update all the gaps it supports
// before moving on. This is a predictor only: the global solve below uses the
// full consistent tangent (including inter-node terms), checks all posed rows
// and requires at least the original tolerance.
static int project_patches(const Level& L, PatchInput& patch, const std::vector<std::uint8_t>& fixed) {
    struct Link { int point; Vec3 a; };
    auto& x = patch.x;
    const auto& points = patch.points;
    std::vector<std::vector<Link>> links(L.N);
    std::vector<double> gap(points.size());
    std::vector<int> nodes;
    const auto at = [&](int n) { return Vec3{x[3*n],x[3*n+1],x[3*n+2]}; };
    for (std::size_t q = 0; q < points.size(); ++q) {
        const auto& p = points[q];
        if (p.piece < 0) continue;
        gap[q] = p.gap;
        for (int i = 0; i < 8; ++i) {
            if (p.w[i] == 0.) continue;
            const int n = L.pieces[p.piece][i];
            const auto a = p.w[i] * p.normal;
            gap[q] += dot(a, at(n));
            if (fixed[3*n] || fixed[3*n+1] || fixed[3*n+2]) continue;
            if (links[n].empty()) nodes.push_back(n);
            links[n].push_back({static_cast<int>(q), a});
        }
    }
    const auto mul = [](const double* m, Vec3 v) {
        return Vec3{m[0]*v.x + m[1]*v.y + m[2]*v.z, m[3]*v.x + m[4]*v.y + m[5]*v.z,
                    m[6]*v.x + m[7]*v.y + m[8]*v.z};
    };
    const auto step = [&](int n) {
        const auto& incident = links[n];
        const auto* diag = L.val.data() + 9 * L.diagSlot[n];
        M3 H;
        std::copy_n(diag, 9, H.begin());
        Vec3 f;
        bool loaded = false;
        for (const auto& [q, a] : incident) {
            if (gap[q] >= 0.) continue;
            loaded = true;
            const double k = points[q].k;
            f = f - (k * gap[q]) * a;
            const double v[] = {a.x, a.y, a.z};
            for (int i = 0; i < 3; ++i)
                for (int j = 0; j < 3; ++j) H[3*i+j] += k * v[i] * v[j];
        }
        if (!loaded || !(hex8::det3(H) > 0.)) return;
        const auto& b = patch.rhs;
        Vec3 bulk{b[3*n], b[3*n+1], b[3*n+2]};
        for (auto j = L.ptr[n]; j < L.ptr[n+1]; ++j)
            bulk = bulk - mul(L.val.data() + 9*j, at(L.col[j]));
        const auto direction = mul(hex8::inverse3(H).data(), bulk + f);
        // Backtrack on the actual one-sided energy when the step crosses a kink.
        const double slope = dot(direction, bulk);
        const double bend = .5 * dot(direction, mul(diag, direction));
        if (!(dot(direction, bulk + f) > 0.)) return;
        for (double t = 1.; t > std::numeric_limits<double>::epsilon(); t *= .5) {
            double change = t * (t*bend - slope);
            for (const auto& [q, a] : incident) {
                const double before = std::min(0., gap[q]);
                const double after = std::min(0., gap[q] + t * dot(a, direction));
                change += .5 * points[q].k * (after-before) * (after+before);
            }
            if (!(change < 0.)) continue;
            const auto du = t * direction;
            x[3*n] += du.x; x[3*n+1] += du.y; x[3*n+2] += du.z;
            for (const auto& [q, a] : incident) gap[q] += dot(a, du);
            break;
        }
    };
    for (int n : nodes) step(n);
    for (auto i = nodes.rbegin(); i != nodes.rend(); ++i) step(*i);
    for (std::size_t q = 0; q < points.size(); ++q)
        if (points[q].piece >= 0) patch.active[q] = gap[q] < 0.;
    return static_cast<int>(nodes.size());
}

bool Solver::factored() const { return impl_->factor != nullptr; }

// At the first pass x is the free solution. After correcting against the
// current tangent it includes the preceding active reactions. Subtract their
// compliance in the dual right hand side and apply only the change in force.
bool Solver::project_contact( Compliance& dual, FactorStats& stats,
                     const std::vector<PressurePoint>& rows,
                     std::vector<double>& x, std::vector<std::uint8_t>& active,
                     std::vector<std::uint8_t>& working, std::vector<std::uint8_t>& last, double tol) {
    const auto start=now_ms();
    const auto& pieces=impl_->levels[0].pieces;
    const auto& fixed=*impl_->values.fixed;
    const auto& previous=*impl_->values.previous;
    const auto& factor=*impl_->factor;
    const auto dot_row = [&](const PressurePoint& row, const auto& u) {
        double g=row.gap;
        for (int j=0; j<8; ++j) {
            const int i=3*pieces[row.piece][j];
            g+=row.w[j]*(u[i]*row.normal.x+u[i+1]*row.normal.y+u[i+2]*row.normal.z);
        }
        return g;
    };
    // An enlarged contact space needs a new projection. Inside the
    // same space a wrong sign after the true correction supplies the
    // semismooth Newton set directly. Repeating an inexact projection
    // can otherwise keep returning the same wrong sign.
    bool project=working.empty();
    if (working.empty()) working.resize(rows.size());
    for (std::size_t i=0; i<rows.size(); ++i)
        if (active[i] && !working[i]) project=true;
    std::vector<int> chosen;
    for (std::size_t i=0; i<rows.size(); ++i) {
        if (rows[i].piece<0) continue;
        if (active[i] || dot_row(rows[i],previous)<=1e-4) working[i]=1;
        if (project ? working[i] : active[i]) chosen.push_back(static_cast<int>(i));
    }
    const int n=static_cast<int>(chosen.size());
    // Bound scratch, never the number of enforced rows. Oversized systems
    // use the complete primal solve with all candidates.
    if (std::size_t(n)*(x.size()+2*n) > (1ull<<26)) return false;
    stats.working=std::max(stats.working,n);
    ++stats.projections;
    dual.z.assign(x.size()*n,0.);
    std::vector<double> gap(n), k(n), force(n), old(n);
    for (int i=0; i<n; ++i) {
        const int c=chosen[i];
        const auto& row=rows[c];
        gap[i]=dot_row(row,x);
        k[i]=row.k;
        if (!last.empty() && last[c]) old[i]=-k[i]*gap[i];
        force[i]=std::max(0.,last.empty() ? -k[i]*dot_row(row,previous) : old[i]);
        for (int j=0; j<8; ++j) {
            const int d=3*pieces[row.piece][j];
            const double normal[3]={row.normal.x,row.normal.y,row.normal.z};
            for (int a=0; a<3; ++a) if (!fixed[d+a])
                dual.z[std::size_t(d+a)*n+i]=row.w[j]*normal[a];
        }
    }
    stats.sweeps+=dual.project(factor,x,gap,k,force,old,tol,project);
    if (project) for (int i=0; i<n; ++i) active[chosen[i]]=force[i]>0.;
    last=active;
    stats.contactMs+=now_ms()-start;
    return true;
}

void Solver::setup(const Values& values, Pool& pool, bool ranksOnly, PatchInput* patch) {
    auto& I = *impl_;
    I.values = values;
    const auto& fixed = *values.fixed;
    const std::size_t D = 3 * I.levels[0].N;
    bool anyFixed = false;
    for (auto f : fixed) anyFixed = anyFixed || f;
    I.freeMask.clear();
    if (anyFixed) {
        I.freeMask.assign(D, 1.);
        for (std::size_t i = 0; i < D; ++i)
            if (fixed[i]) I.freeMask[i] = 0.;
    }
    Level& L0 = I.levels[0];
    I.pieceFixed.assign(L0.pieces.size(), 0);
    if (anyFixed)
        for (std::size_t p = 0; p < L0.pieces.size(); ++p)
            for (auto n : L0.pieces[p])
                for (int i = 0; i < 3; ++i) I.pieceFixed[p] = I.pieceFixed[p] || fixed[3 * static_cast<std::size_t>(n) + static_cast<std::size_t>(i)];
    // Keep the same storage scheme for the entire linearization. A projection
    // or a factor may need a second assembly before the hierarchy is ready.
    if (!ranksOnly)
        I.incremental = !patch && !values.schedule && !values.synchronous && !values.reference &&
                        !I.repeatRankBases && !values.fullContactAssembly && !values.serialRanks && !values.scalarKernels;
    if (ranksOnly) {
        if (!I.incremental) for (const auto& [q, base] : I.coarseBase) I.levels[1].A[q] = base;
    } else {
        I.assemble0(pool);
    }
    if (patch) {
        // The base operator for local equilibrium includes bilateral springs.
        const bool holds = !values.ranks->empty();
        if (holds) I.ranks0(false, pool);
        patch->nodes = project_patches(L0, *patch, fixed);
        patch->assemble();
        I.ranks0(holds, pool);
    } else I.ranks0(ranksOnly, pool);
    if (!values.schedule) I.factor=nullptr;
    else if (values.advance)
        I.factor=values.schedule->advance(MatrixView{L0.pos,L0.ptr,L0.col,L0.comp,L0.val,fixed},*values.stats);
    if (values.synchronous) {
        I.factor = I.local.setup(L0,values);
        // The preceding round may not have needed the hierarchy.
        if (!I.factor) ranksOnly = false;
    } else if (I.local.base) I.local = {};
    if (I.factor) return;
    const bool partial = ranksOnly && I.incremental;
    I.jacobi(L0, true, pool, partial ? I.fine.dirty.data() : nullptr);
    if (!ranksOnly) {
        if (values.strands && I.levels.size() > 1) I.find_strands(L0);
        else L0.strands.clear();
    }
    I.factor_strands(L0, pool, partial ? I.fine.dirty.data() : nullptr);
    for (std::size_t l = 1; l < I.levels.size(); ++l) {
        Level& L = I.levels[l];
        if (l == 1) {
            if (!ranksOnly) I.galerkin1(pool);
            I.ranks1(pool);
            if (partial) L.changedPieces = I.coarse.dirty;
        } else I.galerkin(l - 1, pool, partial);
        I.assemble_explicit(L, pool, partial);
        I.jacobi(L, false, pool, partial ? L.changedNodes.data() : nullptr);
    }
    for (std::size_t l = 0; l + 1 < I.levels.size(); ++l) I.bound(I.levels[l], pool);
    I.factor_coarsest(I.levels.back(), pool);
    // S8: float copies of the non-coarsest levels' blocks for the V-cycle (the coarsest level is solved densely).
    for (std::size_t l = 0; l < I.levels.size(); ++l) {
        Level& L = I.levels[l];
        if (!values.singleCycle || l + 1 == I.levels.size()) {
            L.valf.clear();
            continue;
        }
        L.valf.resize(L.val.size());
        run_level(L, pool, ntasks(L.N, NODE_CHUNK), [&](std::size_t t) {
            const std::size_t end = std::min(L.N, (t + 1) * NODE_CHUNK);
            for (auto k = 9 * static_cast<std::size_t>(L.ptr[t * NODE_CHUNK]); k < 9 * static_cast<std::size_t>(L.ptr[end]); ++k)
                L.valf[k] = static_cast<float>(L.val[k]);
        });
    }
}

void Solver::apply(const std::vector<double>& x, std::vector<double>& y, Pool& pool) const {
    y.assign(x.size(), 0.);
    impl_->spmv(impl_->levels[0], nullptr, x, y, false, pool);
}

void Solver::precondition(std::vector<double>& r, std::vector<double>& z, Pool& pool, bool cold) {
    auto& I=*impl_;
    auto& L=I.levels[0];
    if (cold)
        for (std::size_t l=0;l+1<I.levels.size();++l) Impl::conservative_bound(I.levels[l]);
    r.swap(L.b);
    I.inCycle=true;
    I.vcycle(0,pool,false);
    I.inCycle=false;
    r.swap(L.b);
    z=L.x;
}

// A small detached, massless fragment may have only one contact normal supporting six rigid modes.
// Solve its actual rows by rank-revealing QR of A^T, choosing the solution nearest the previous
// displacement in the unconstrained directions. No spring is added. Check every original row below,
// including any dependent row with an inconsistent load, against the ordinary component tolerance.
static void solve_fragment(const Level& L, const std::vector<std::int32_t>& nodes, const std::vector<double>& previous,
                           const std::vector<double>& b, std::vector<double>& x, std::vector<double>& residual) {
    const std::size_t n = 3 * nodes.size();
    std::vector<double> a(n * n), rhs(n), delta(n);
    const auto dof = [&](std::size_t i) { return 3 * nodes[i / 3] + i % 3; };
    for (std::size_t i = 0; i < nodes.size(); ++i) {
        const auto row = nodes[i];
        for (auto k = L.ptr[row]; k < L.ptr[row + 1]; ++k) {
            const auto j = std::lower_bound(nodes.begin(), nodes.end(), L.col[k]) - nodes.begin();
            for (int d = 0; d < 3; ++d)
                std::copy_n(&L.val[9 * k + 3 * d], 3, &a[(3 * i + d) * n + 3 * j]);
        }
    }
    const auto original = a;
    for (std::size_t i = 0; i < n; ++i) {
        rhs[i] = b[dof(i)];
        for (std::size_t j = 0; j < n; ++j) rhs[i] -= a[i*n+j] * previous[dof(j)];
    }
    // Pivot on the longest residual row. Two orthogonalisation passes keep the basis orthogonal
    // when a fragment is very thin or its retained material samples are nearly collinear.
    double threshold = 0.;
    for (std::size_t k = 0; k < n; ++k) {
        std::size_t pivot = k;
        double length = 0.;
        for (std::size_t i = k; i < n; ++i) {
            const auto* row = &a[i*n];
            const double squared = std::inner_product(row, row + n, row, 0.);
            if (squared > length) { pivot = i; length = squared; }
        }
        length = std::sqrt(length);
        if (!k) threshold = length * n * std::numeric_limits<double>::epsilon();
        if (!(length > threshold)) break;
        auto* q = &a[k*n];
        if (pivot != k) {
            std::swap_ranges(q, q + n, &a[pivot*n]);
            std::swap(rhs[k], rhs[pivot]);
        }
        rhs[k] /= length;
        for (std::size_t j = 0; j < n; ++j) {
            q[j] /= length;
            delta[j] += rhs[k] * q[j];
        }
        for (std::size_t i = k + 1; i < n; ++i)
            for (int pass = 0; pass < 2; ++pass) {
                auto* row = &a[i*n];
                const double c = std::inner_product(row, row + n, q, 0.);
                for (std::size_t j = 0; j < n; ++j) row[j] -= c * q[j];
                rhs[i] -= c * rhs[k];
            }
    }
    for (std::size_t i = 0; i < n; ++i) x[dof(i)] = previous[dof(i)] + delta[i];
    for (std::size_t i = 0; i < n; ++i) {
        double r = b[dof(i)];
        for (std::size_t j = 0; j < n; ++j) r -= original[i*n+j] * x[dof(j)];
        residual[dof(i)] = r;
    }
}

SolveReport Solver::solve(const std::vector<double>& b, std::vector<double>& x,
                          const std::vector<const std::vector<double>*>& history, double tolerance, int maxIterations,
                          Pool& pool, const std::function<bool()>& restart, bool exactUnloaded,
                          const std::vector<double>* milestones, bool predictorRound, std::vector<double>* residuals,
                          std::vector<std::array<double,3>>* cgSteps, bool coldRestart, double falling) {
    auto& I = *impl_;
    SolveReport out;
    out.levels = static_cast<std::int32_t>(I.levels.size());
    Level& L0 = I.levels[0];
    const std::size_t N = L0.N, D = 3 * N;
    const bool projectedBody = !I.values.projection.empty() || !I.values.pairs.empty();
    // A rigid body can join otherwise disjoint tissue components.
    const std::vector<std::int32_t> joined(projectedBody ? N : 0, 0);
    const auto& comp = projectedBody ? joined : L0.comp;
    const std::size_t C = projectedBody ? 1 : static_cast<std::size_t>(std::max(1, L0.ncomp));
    const auto& mask = I.freeMask;
    const double t0 = now_ms();
    auto& r = I.r;
    auto& z = L0.x;   // the V-cycle writes the preconditioned residual here
    auto& p = I.p;
    auto& q = I.q;
    auto& rb = I.rb;
    const bool separate = projectedBody || I.values.separatePasses || I.values.scalarKernels || I.values.reference;
    const bool fused = !separate && !I.factor && I.levels.size() > 1;
    // A shallow hierarchy can underestimate the spectral edge too.
    // Retry with the same safe Chebyshev interval as a deep mesh.
    if (coldRestart)
        for (std::size_t l = 0; l + 1 < I.levels.size(); ++l) Impl::conservative_bound(I.levels[l]);
    const double fineTheta = (L0.hi + L0.lo) / 2.;
    // Only r has unwritten entries (fixed degrees of a projected start).
    r.assign(D, 0.);
    if (separate) {
        p.assign(D, 0.); q.assign(D, 0.); rb.assign(D, 0.);
    } else {
        p.resize(D); q.resize(D); rb.resize(D);
    }
    // Per-component sums of per-node partials, in node order.
    // The first reduction precedes the first search direction. After
    // the warm start and unloaded check, rb is free for all later partials.
    std::vector<double> scratch;
    if (separate) scratch.resize(N);
    double* nodePart = separate ? scratch.data() : p.data();
    const auto reduce = [&](std::vector<double>& sums) {
        sums.assign(C, 0.);
        if (I.values.scalarKernels || I.values.reference) {
            for (std::size_t n = 0; n < N; ++n) sums[static_cast<std::size_t>(comp[n])] += nodePart[n];
            return;
        }
        // Keep the running sum in a register between consecutive nodes of
        // the same component. On re-entry continue from its previous sum.
        if (C == 1) {
            sums[0] = std::accumulate(nodePart, nodePart + N, 0.);
            return;
        }
        for (std::size_t n = 0; n < N;) {
            const auto c = comp[n];
            double sum = sums[c];
            do { sum += nodePart[n++]; } while (n < N && comp[n] == c);
            sums[c] = sum;
        }
    };
    const auto comp_sums = [&](const std::vector<double>& a, const std::vector<double>& c2, std::vector<double>& sums,
                               bool seedFine = false) {
        pool.run(ntasks(N, NODE_CHUNK), [&](std::size_t t) {
            const std::size_t end = std::min(N, (t + 1) * NODE_CHUNK);
            for (std::size_t n = t * NODE_CHUNK; n < end; ++n) {
                nodePart[n] = a[3 * n] * c2[3 * n] + a[3 * n + 1] * c2[3 * n + 1] + a[3 * n + 2] * c2[3 * n + 2];
                if (seedFine) Impl::first_increment(L0, n, a[3 * n], a[3 * n + 1], a[3 * n + 2], fineTheta);
            }
        });
        reduce(sums);
    };
    // rb = b - A xd on the free dofs (xd: the fixed values alone).
    {
        std::vector<double>& xd = q;
        for (std::size_t i = 0; i < D; ++i) xd[i] = mask.empty() || mask[i] != 0. ? 0. : x[i];
        I.spmv(L0, b.data(), xd, rb, true, pool);
        // A severed, unloaded component then starts at its exact
        // solution instead of normalising against a subnormal residual.
        if (coldRestart) x = xd;
    }
    std::vector<double> normB;
    comp_sums(rb, rb, normB);
    for (auto& v : normB) v = std::sqrt(v);
    // Warm start: Galerkin projection on span{x, history}, A-orthonormalised. The vectors are nearly collinear while
    // the field changes slowly (x = u + h v is itself 2 h1 - h2), so the basis is rank-revealing: modified
    // Gram-Schmidt twice (one pass loses A-orthogonality in proportion to the cancellation, and the "projection"
    // with a non-orthogonal basis can be far worse than the best in the span), A w recomputed exactly for each
    // kept direction, and a direction dropped when less than 1e-8 of its length (1e-16 of its energy) survives.
    // RESECTIONLAB_REFERENCE_PATHS=soft-single-gram-schmidt selects the earlier single pass (threshold 1e-20).
    const double t1 = now_ms();
    bool projected = false;
    if (!history.empty()) {
        const bool together = !separate && !I.values.singleGramSchmidt && !I.values.separateHistory &&
                              N >= PARALLEL_NODES && pool.workers() > 1;
        std::vector<std::vector<double>> Q, AQ;
        const auto add = [&](const std::vector<double>& v) {
            std::vector<double> w(D), aw(D);
            for (std::size_t i = 0; i < D; ++i) w[i] = mask.empty() ? v[i] : v[i] * mask[i];
            I.spmv(L0, nullptr, w, aw, true, pool);
            const double e0 = I.dot(w, aw, N, pool);
            if (!(e0 > 0.) || !std::isfinite(e0)) return;
            const bool single = I.values.singleGramSchmidt;
            if (together && !Q.empty()) I.orthogonalize(Q, AQ, w, N, pool);
            else for (int pass = 0; pass < (single ? 1 : 2); ++pass)
                for (std::size_t k = 0; k < Q.size(); ++k) {
                    const double c = I.dot(AQ[k], w, N, pool);
                    for (std::size_t i = 0; i < D; ++i) {
                        w[i] -= c * Q[k][i];
                        if (single) aw[i] -= c * AQ[k][i];
                    }
                }
            // With no prior direction neither pass touched w or A w.
            const bool unchanged = !separate && Q.empty();
            if (!single && !unchanged) I.spmv(L0, nullptr, w, aw, true, pool);
            const double e = unchanged ? e0 : I.dot(w, aw, N, pool);
            if (!(e > (single ? 1e-20 : 1e-16) * e0) || !std::isfinite(e)) return;
            const double s = 1. / std::sqrt(e);
            for (std::size_t i = 0; i < D; ++i) {
                w[i] *= s;
                aw[i] *= s;
            }
            Q.push_back(std::move(w));
            AQ.push_back(std::move(aw));
        };
        add(x);
        for (const auto* h : history)
            if (h && h->size() == D) add(*h);
        if (!Q.empty()) {
            out.history = static_cast<std::int32_t>(Q.size());
            std::vector<double> y(Q.size());
            const auto T = ntasks(N, NODE_CHUNK);
            if (together) {
                I.part.resize(T * Q.size());
                pool.run(I.part.size(), [&](std::size_t task) {
                    I.part[task] = I.dot_chunk(Q[task / T].data(), rb.data(), N, task % T);
                });
                for (std::size_t k = 0; k < Q.size(); ++k)
                    for (std::size_t t = 0; t < T; ++t) y[k] += I.part[k * T + t];
            } else {
                for (std::size_t k = 0; k < Q.size(); ++k) y[k] = I.dot(Q[k], rb, N, pool);
            }
            const auto combine = [&](std::size_t first, std::size_t end) {
                for (std::size_t i = first; i < end; ++i) {
                    if (!mask.empty() && mask[i] == 0.) continue;
                    double s = 0., ar = rb[i];
                    for (std::size_t k = 0; k < Q.size(); ++k) {
                        s += y[k] * Q[k][i];
                        ar -= y[k] * AQ[k][i];
                    }
                    x[i] = s;
                    r[i] = ar;
                }
            };
            if (together) pool.run(T, [&](std::size_t t) {
                combine(3 * t * NODE_CHUNK, 3 * std::min(N, (t + 1) * NODE_CHUNK));
            });
            else combine(0, D);
            projected = true;
        }
    }
    if (!projected) I.spmv(L0, b.data(), x, r, true, pool);
    out.projectMs = now_ms() - t1;
    // Per-component conjugate gradients sharing each product and preconditioner pass.
    std::vector<double> rr, rz(C, 0.), res(C, 0.), alpha(C, 0.), beta(C, 0.), curv;
    std::vector<std::int32_t> its(C, 0);
    std::vector<std::uint8_t> active(C, 0), broke(C, 0), present(C, 0);
    for (std::size_t n = 0; n < N; ++n) present[static_cast<std::size_t>(comp[n])] = 1;
    std::vector<std::uint8_t> direct(C);
    for (const auto* nodes : I.values.floating) {
        solve_fragment(L0, *nodes, *I.values.previous, b, x, r);
        direct[comp[nodes->front()]] = 1;
    }
    // A severed clamped component with exactly zero free RHS has the
    // exact free solution zero. Projected history can leave a tiny nonzero
    // residual (observed 2.37e-152 N), whose square underflows in CG.
    // Inspect every entry: a vanishing dot product alone is insufficient.
    if (exactUnloaded && std::find(normB.begin(), normB.end(), 0.) != normB.end()) {
        auto loaded = direct;
        for (std::size_t i = 0; i < D; ++i)
            if (rb[i] != 0.) loaded[comp[i / 3]] = 1;
        for (std::size_t i = 0; i < D; ++i)
            if (!loaded[comp[i / 3]] && (mask.empty() || mask[i] != 0.)) x[i] = r[i] = 0.;
    }
    if (!separate) nodePart = rb.data();
    // Seed the fine smoother from the actual residual, after all fragment
    // corrections. An early exit simply discards these scratch increments.
    comp_sums(r, r, rr, fused);
    bool any = false;
    for (std::size_t c = 0; c < C; ++c) {
        if (!present[c]) continue;
        const double r0 = std::sqrt(rr[c]);
        if (!(normB[c] > 0.)) normB[c] = r0 > 0. ? r0 : 1.;
        res[c] = r0 / normB[c];
        out.initialResidual = std::max(out.initialResidual, res[c]);
        active[c] = !direct[c] && res[c] > tolerance;
        any = any || active[c];
    }
    // In a deep fine mesh (element volume at most 1 mm³), a three-step prediction can exhaust
    // the contact rounds before resolving the pressure distribution. Also finish short solves
    // when already halfway to the residual target in digits: restarting them can amplify small
    // differences in a weakly constrained component. Neither choice changes the stopping test.
    const bool predict = restart && predictorRound && !(I.levels.size() >= 5 && I.ref.volume <= 1.) &&
                         out.initialResidual > std::sqrt(tolerance);
    // S8 (solver revision 2): in a round without the fixed-iteration predictor, the caller's test of its assumed
    // contact set when the largest relative residual of the components first falls below each milestone.
    std::size_t milestone = 0;
    const bool milestoned = restart && milestones && !predict;
    if (milestoned)
        while (milestone < milestones->size() && !(out.initialResidual < (*milestones)[milestone])) ++milestone;
    double ask = restart && !predict ? falling * out.initialResidual : 0.;
    // Coarsening, restriction and prolongation never join components. Once the
    // unprojected PCG recurrence stops a component its step stays zero for the
    // rest of this solve. No other component can read its scratch rows. Keep
    // the full passes for coupled bodies, paired constraints and factor solves.
    const std::uint8_t* live = fused && C > 1 && !I.values.allComponents ? active.data() : nullptr;
    const auto precondition = [&](std::vector<double>& sums) {
        if (I.factor) {
            if (I.values.synchronous && !I.local.changes.empty()) {
                z = r;
                I.factor->sweep(z,false);
                I.local.correct(z);
                I.factor->sweep(z,true);
            } else I.factor->apply(r,z,I.values.dual);
            comp_sums(r, z, sums);
            return;
        }
        // The V-cycle reads the fine RHS without modifying it.
        r.swap(L0.b);
        I.inCycle = true;
        I.vcycle(0, pool, fused, fused ? nodePart : nullptr, live);
        I.inCycle = false;
        r.swap(L0.b);
        if (fused) reduce(sums);
        else comp_sums(r, z, sums);
    };
    if (any) {
        precondition(rz);
        for (std::size_t i = 0; i < D; ++i) p[i] = active[static_cast<std::size_t>(comp[i / 3])] ? z[i] : 0.;
        std::vector<double> rzNew;
        for (int iteration = 0; iteration < maxIterations; ++iteration) {
            if (projectedBody || I.values.reference) {
                I.spmv(L0, nullptr, p, q, true, pool);
                comp_sums(p, q, curv);
            } else {
                I.product(L0, nullptr, p, true, pool, [&](std::size_t n, double a, double b1, double c) {
                    q[3 * n] = a;
                    q[3 * n + 1] = b1;
                    q[3 * n + 2] = c;
                    nodePart[n] = p[3 * n] * a + p[3 * n + 1] * b1 + p[3 * n + 2] * c;
                }, live);
                reduce(curv);
            }
            for (std::size_t c = 0; c < C; ++c) {
                alpha[c] = 0.;
                if (!active[c]) continue;
                if (!std::isfinite(curv[c]) || curv[c] <= 0. || rz[c] <= 0.) {
                    broke[c] = 1;
                    active[c] = 0;
                    continue;
                }
                alpha[c] = rz[c] / curv[c];
                // Per-component PCG recurrence. The incoming beta is zero on step one.
                if (cgSteps) cgSteps->push_back({double(c),alpha[c],beta[c]});
            }
            pool.run(ntasks(N, NODE_CHUNK), [&](std::size_t t) {
                const std::size_t end = std::min(N, (t + 1) * NODE_CHUNK);
                for (std::size_t n = t * NODE_CHUNK; n < end; ++n) {
                    const double a = alpha[static_cast<std::size_t>(comp[n])];
                    if (a != 0.)
                        for (std::size_t i = 3 * n; i < 3 * n + 3; ++i) {
                            x[i] += a * p[i];
                            r[i] -= a * q[i];
                        }
                    if (!I.values.reference)
                        nodePart[n] = r[3 * n] * r[3 * n] + r[3 * n + 1] * r[3 * n + 1] + r[3 * n + 2] * r[3 * n + 2];
                    if (fused && (!live || live[comp[n]]))
                        Impl::first_increment(L0, n, r[3 * n], r[3 * n + 1], r[3 * n + 2], fineTheta);
                }
            });
            if (I.values.reference) comp_sums(r, r, rr);
            else reduce(rr);
            bool going = false;
            for (std::size_t c = 0; c < C; ++c) {
                if (!active[c]) continue;
                ++its[c];
                res[c] = std::sqrt(rr[c]) / normB[c];
                if (!std::isfinite(res[c]) || res[c] <= tolerance) active[c] = 0;
                going = going || active[c];
            }
            if (residuals) {
                double worst = 0.;
                for (std::size_t c=0; c<C; ++c) if (present[c]) worst = std::max(worst,res[c]);
                residuals->push_back(worst);
            }
            if (!going) break;
            // An intermediate iterate may already disprove the assumed contact set. Only the caller
            // can discard that system. A stable set always runs to the requested residual.
            if (predict && (iteration == 2 || iteration == 6 || iteration == 12) && restart()) break;
            if (ask > 0.) {
                double worst = 0.;
                for (std::size_t c = 0; c < C; ++c)
                    if (present[c] && !direct[c]) worst = std::max(worst, res[c]);
                if (worst < ask) {
                    if (restart()) break;
                    while (worst < ask) ask *= falling;
                }
            }
            if (milestoned && milestone < milestones->size()) {
                double worst = 0.;
                for (std::size_t c = 0; c < C; ++c)
                    if (present[c] && !direct[c]) worst = std::max(worst, res[c]);
                bool crossed = false;
                while (milestone < milestones->size() && worst < (*milestones)[milestone]) {
                    ++milestone;
                    crossed = true;
                }
                if (crossed && restart()) break;
            }
            precondition(rzNew);
            for (std::size_t c = 0; c < C; ++c) {
                beta[c] = 0.;
                if (!active[c]) continue;
                beta[c] = rzNew[c] / rz[c];
                rz[c] = rzNew[c];
            }
            pool.run(ntasks(N, NODE_CHUNK), [&](std::size_t t) {
                const std::size_t end = std::min(N, (t + 1) * NODE_CHUNK);
                for (std::size_t n = t * NODE_CHUNK; n < end; ++n) {
                    const auto c = static_cast<std::size_t>(comp[n]);
                    for (std::size_t i = 3 * n; i < 3 * n + 3; ++i) p[i] = active[c] ? z[i] + beta[c] * p[i] : 0.;
                }
            });
        }
    }
    for (std::size_t c = 0; c < C; ++c) {
        if (!present[c]) continue;
        out.iterations = std::max(out.iterations, its[c]);
        out.totalIterations += its[c];
        out.residual = std::max(out.residual, res[c]);
        out.converged = out.converged && !broke[c] && std::isfinite(res[c]) && res[c] <= tolerance;
    }
    // The recurrence can drift near the threshold. Reapply the current
    // operator with fixed values included before accepting a corrected step.
    if (I.values.stats || coldRestart) {
        I.spmv(L0,b.data(),x,q,true,pool);
        comp_sums(q,q,rr);
        double worst=0.;
        for (std::size_t c=0; c<C; ++c) if (present[c]) {
            const double rel=std::sqrt(rr[c])/normB[c];
            worst=std::isfinite(rel) ? std::max(worst,rel) : std::numeric_limits<double>::infinity();
        }
        if (I.values.stats) I.values.stats->trueResidual=worst;
        if (coldRestart || I.values.schedule || I.values.synchronous) {
            out.residual=worst;
            out.converged=out.converged && worst<=tolerance;
        }
    }
    out.cgMs = now_ms() - t0 - out.projectMs;
    return out;
}

}  // namespace resectionlab::physics::softsolve
