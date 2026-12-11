// Native polytope builder of the pia-clipped-v3 material lattice (resectionlab._material_cpp).
//
// The Python reference is surgical_material_boundary.polytopes; surgical_material_native selects this
// module and keeps the reference selectable (RESECTIONLAB_REFERENCE_PATHS=material-polytope-builder).
//
// Arithmetic contract (built with -O3 -fno-fast-math -ffp-contract=off, see build_material_native.py):
// * feasibility of every polytope vertex is an exact int64 sign test on the quantised corner values;
// * barycentric weights are IEEE divisions of exact small integers converted to binary64, as NumPy's
//   int64 / int64 true division;
// * the 4-term contraction einsum('tvc,tcd->tvd') is the fused chain NumPy's einsum inner loop computes on this
//   platform: fma(l3, x3, fma(l2, x2, fma(l1, x1, l0 * x0))). The loader qualifies it against np.einsum at load
//   time and refuses the module when they differ;
// * centres are sequential sums over the padded vertex rows divided by the width and radii the maximum of
//   sqrt((dx*dx + dy*dy) + dz*dz), the order NumPy uses for those reductions (also qualified at load);
// * nothing is fused or vectorised implicitly.
//
// The Lattice object is a typed mirror of the per-source-cell int8 rows: the quantised pial distance phi_pia
// (scene-static, the _Table values) and the stored carve front phi_uncut (the uncutDistance word lists). Python
// keeps the dict canonical and pushes changed rows; the builder only reads the mirror.
#include <pybind11/numpy.h>
#include <pybind11/pybind11.h>

#include <algorithm>
#include <cmath>
#include <cstdint>
#include <limits>
#include <stdexcept>
#include <unordered_map>
#include <utility>
#include <vector>

namespace py = pybind11;
using i64 = std::int64_t;
using I64Array = py::array_t<i64, py::array::c_style | py::array::forcecast>;
using F64Array = py::array_t<double, py::array::c_style | py::array::forcecast>;
using I8Array = py::array_t<std::int8_t, py::array::c_style | py::array::forcecast>;
using BoolArray = py::array_t<bool, py::array::c_style | py::array::forcecast>;

namespace {

// Corner c of a lattice cube is (i, j, k) with c = 4*i + 2*j + k (surgical_material_boundary._CUBE_OFFSETS).
constexpr int kOffsets[8][3] = {{0, 0, 0}, {0, 0, 1}, {0, 1, 0}, {0, 1, 1}, {1, 0, 0}, {1, 0, 1}, {1, 1, 0}, {1, 1, 1}};
constexpr int kTets[6][4] = {{0, 1, 3, 7}, {0, 1, 5, 7}, {0, 2, 3, 7}, {0, 2, 6, 7}, {0, 4, 5, 7}, {0, 4, 6, 7}};
constexpr int kEdges[6][2] = {{0, 1}, {0, 2}, {0, 3}, {1, 2}, {1, 3}, {2, 3}};
constexpr int kFaces[4][3] = {{1, 2, 3}, {0, 2, 3}, {0, 1, 3}, {0, 1, 2}};
constexpr int kSlots = 20;

inline i64 sign(i64 v) { return (v > 0) - (v < 0); }

inline double contract4(const double* lam, const double* x0, const double* x1, const double* x2, const double* x3,
                        int d) {
  double acc = lam[0] * x0[d];
  acc = std::fma(lam[1], x1[d], acc);
  acc = std::fma(lam[2], x2[d], acc);
  return std::fma(lam[3], x3[d], acc);
}

// One row source: a pointer to n^3 int8 values, or a constant.
struct Row {
  const std::int8_t* values;
  i64 constant;
  inline i64 at(i64 bit) const { return values ? static_cast<i64>(values[bit]) : constant; }
};

struct TetResult {
  double lam[kSlots][4];
  bool valid[kSlots];
};

// surgical_material_boundary._tet_vertices for one tetrahedron.
void tet_vertices(const i64* F, const i64* G, TetResult& out) {
  int slot = 0;
  for (int corner = 0; corner < 4; ++corner) {
    for (int c = 0; c < 4; ++c) out.lam[slot][c] = 0.;
    out.lam[slot][corner] = 1.;
    out.valid[slot] = F[corner] >= 0 && G[corner] >= 0;
    ++slot;
  }
  for (const auto& edge : kEdges) {
    const int i = edge[0], j = edge[1];
    for (int which = 0; which < 2; ++which) {
      const i64* A = which == 0 ? F : G;
      const i64* B = which == 0 ? G : F;
      const i64 ai = A[i], aj = A[j];
      const bool cross = (ai > 0 && aj < 0) || (ai < 0 && aj > 0);
      const i64 den = cross ? ai - aj : 1;
      const i64 other = B[j] * ai - B[i] * aj;
      out.valid[slot] = cross && other * sign(den) >= 0;
      const double t = static_cast<double>(ai) / static_cast<double>(den);
      for (int c = 0; c < 4; ++c) out.lam[slot][c] = 0.;
      out.lam[slot][i] = 1. - t;
      out.lam[slot][j] = t;
      ++slot;
    }
  }
  for (const auto& face : kFaces) {
    const int j = face[0], k = face[1], l = face[2];
    const i64 fj = F[j], fk = F[k], fl = F[l], gj = G[j], gk = G[k], gl = G[l];
    const i64 nj = fk * gl - fl * gk, nk = fl * gj - fj * gl, nl = fj * gk - fk * gj;
    const i64 det = nj + nk + nl;
    const i64 s = sign(det);
    out.valid[slot] = det != 0 && nj * s >= 0 && nk * s >= 0 && nl * s >= 0;
    const double safe = static_cast<double>(det != 0 ? det : 1);
    for (int c = 0; c < 4; ++c) out.lam[slot][c] = 0.;
    out.lam[slot][j] = static_cast<double>(nj) / safe;
    out.lam[slot][k] = static_cast<double>(nk) / safe;
    out.lam[slot][l] = static_cast<double>(nl) / safe;
    ++slot;
  }
}

class Lattice {
 public:
  Lattice(int n, i64 s0, i64 s1, i64 s2) : n_(n), count_(static_cast<i64>(n) * n * n) {
    if (n < 1 || s0 < 1 || s1 < 1 || s2 < 1) throw std::invalid_argument("lattice shape must be positive");
    shape_[0] = s0, shape_[1] = s1, shape_[2] = s2;
    for (int a = 0; a < 3; ++a) lattice_[a] = shape_[a] * n;
  }

  i64 count() const { return count_; }
  py::tuple shape() const { return py::make_tuple(shape_[0], shape_[1], shape_[2]); }
  py::dict sizes() const {
    py::dict d;
    d["piaRows"] = pia_index_.size();
    d["uncutRows"] = uncut_index_.size();
    d["uncutFreeRows"] = uncut_free_.size();
    d["bytes"] = pia_.size() + uncut_.size();
    return d;
  }

  // Cells (sorted) that have no phi_pia row yet.
  I64Array pia_missing(I64Array cells) const {
    auto c = cells.unchecked<1>();
    std::vector<i64> out;
    for (py::ssize_t i = 0; i < c.shape(0); ++i)
      if (!pia_index_.count(c(i))) out.push_back(c(i));
    return vector_array(out);
  }

  void pia_put(I64Array cells, I8Array values) { put(cells, values, pia_index_, pia_, nullptr); }
  void uncut_put(I64Array cells, I8Array values) { put(cells, values, uncut_index_, uncut_, &uncut_free_); }

  void uncut_drop(I64Array cells) {
    auto c = cells.unchecked<1>();
    for (py::ssize_t i = 0; i < c.shape(0); ++i) {
      auto it = uncut_index_.find(c(i));
      if (it != uncut_index_.end()) {
        uncut_free_.push_back(it->second);
        uncut_index_.erase(it);
      }
    }
  }

  void uncut_clear() {
    uncut_index_.clear();
    uncut_free_.clear();
    uncut_.clear();
  }

  // The phi_uncut row of a cell (+127 when none is stored), for tests.
  I8Array uncut_row(i64 cell) const { return row_copy(uncut_index_, uncut_, cell, 127); }
  I8Array pia_row(i64 cell) const { return row_copy(pia_index_, pia_, cell, 127); }

  // Every lattice cube (lower corner, sorted by raveled lattice index) with a corner in a candidate cell.
  I64Array cubes(I64Array candidates) const {
    auto c = candidates.unchecked<1>();
    std::vector<i64> keys;
    keys.reserve(static_cast<size_t>(c.shape(0)) * (n_ + 1) * (n_ + 1) * (n_ + 1));
    for (py::ssize_t q = 0; q < c.shape(0); ++q) {
      i64 cell = c(q);
      if (cell < 0 || cell >= shape_[0] * shape_[1] * shape_[2]) throw std::out_of_range("candidate cell");
      const i64 i = cell / (shape_[1] * shape_[2]), j = (cell / shape_[2]) % shape_[1], k = cell % shape_[2];
      for (int a = -1; a < n_; ++a)
        for (int b = -1; b < n_; ++b)
          for (int e = -1; e < n_; ++e) {
            const i64 x = i * n_ + a, y = j * n_ + b, z = k * n_ + e;
            if (x < 0 || y < 0 || z < 0 || x + 1 >= lattice_[0] || y + 1 >= lattice_[1] || z + 1 >= lattice_[2])
              continue;
            keys.push_back((x * lattice_[1] + y) * lattice_[2] + z);
          }
    }
    std::sort(keys.begin(), keys.end());
    keys.erase(std::unique(keys.begin(), keys.end()), keys.end());
    I64Array out({static_cast<py::ssize_t>(keys.size()), static_cast<py::ssize_t>(3)});
    auto o = out.mutable_unchecked<2>();
    for (size_t q = 0; q < keys.size(); ++q) {
      const i64 key = keys[q];
      o(q, 0) = key / (lattice_[1] * lattice_[2]);
      o(q, 1) = (key / lattice_[2]) % lattice_[1];
      o(q, 2) = key % lattice_[2];
    }
    return out;
  }

  // Sorted unique source cells of every corner of the cubes.
  I64Array needed(I64Array corner0) const {
    auto c = corner0.unchecked<2>();
    std::vector<i64> cells;
    cells.reserve(static_cast<size_t>(c.shape(0)) * 8);
    for (py::ssize_t q = 0; q < c.shape(0); ++q)
      for (const auto& off : kOffsets) cells.push_back(cell_of(c(q, 0) + off[0], c(q, 1) + off[1], c(q, 2) + off[2]));
    std::sort(cells.begin(), cells.end());
    cells.erase(std::unique(cells.begin(), cells.end()), cells.end());
    return vector_array(cells);
  }

  // The polytopes of the cubes in lattice coordinates (surgical_material_boundary.polytopes up to the world map):
  // owners, bits, points (P, W, 3), counts, restricted to owners in ``candidates`` (sorted).
  // ``unlabelled_uncut``: phi_uncut of an unlabelled cell (-127 under pia-clipped-v3, +127 otherwise:
  // surgical_material_boundary.unlabelled_uncut).
  py::tuple polys(I64Array corner0, I64Array needed_cells, BoolArray labelled, BoolArray kept,
                  I64Array candidates, i64 unlabelled_uncut) const {
    auto c = corner0.unchecked<2>();
    auto need = needed_cells.unchecked<1>();
    auto lab = labelled.unchecked<1>();
    auto keep = kept.unchecked<1>();
    auto cand = candidates.unchecked<1>();
    const py::ssize_t m = need.shape(0);
    if (lab.shape(0) != m || keep.shape(0) != m) throw std::invalid_argument("needed, labelled and kept differ");
    std::unordered_map<i64, py::ssize_t> where;
    where.reserve(static_cast<size_t>(m) * 2);
    std::vector<Row> f_rows(m), g_rows(m);
    for (py::ssize_t r = 0; r < m; ++r) {
      const i64 cell = need(r);
      where.emplace(cell, r);
      if (!lab(r)) {
        f_rows[r] = {nullptr, unlabelled_uncut};
        g_rows[r] = {nullptr, -127};
        continue;
      }
      auto p = pia_index_.find(cell);
      if (p == pia_index_.end()) throw std::runtime_error("phi_pia row missing for a labelled cell");
      g_rows[r] = {pia_.data() + p->second * count_, 0};
      if (!keep(r)) {
        f_rows[r] = {nullptr, -127};
      } else {
        auto u = uncut_index_.find(cell);
        f_rows[r] = u == uncut_index_.end() ? Row{nullptr, 127} : Row{uncut_.data() + u->second * count_, 0};
      }
    }

    // Interior cubes and boundary tetrahedra, each in cube order (tetrahedra in kTets order within a cube).
    std::vector<i64> in_owner, in_bit, in_corner;  // in_corner: index into corner0
    struct Tet {
      i64 owner, bit, count;
      double vertices[kSlots][3];
    };
    std::vector<Tet> tets;
    bool any_boundary = false;
    i64 boundary_width = 0;
    for (py::ssize_t q = 0; q < c.shape(0); ++q) {
      i64 F[8], G[8], cells[8], bits[8];
      double X[8][3];
      bool f_pos = false, g_pos = false, interior = true;
      for (int k = 0; k < 8; ++k) {
        const i64 x = c(q, 0) + kOffsets[k][0], y = c(q, 1) + kOffsets[k][1], z = c(q, 2) + kOffsets[k][2];
        cells[k] = cell_of(x, y, z);
        bits[k] = ((x % n_) * n_ + (y % n_)) * n_ + (z % n_);
        auto it = where.find(cells[k]);
        if (it == where.end()) throw std::runtime_error("corner cell not in needed");
        F[k] = f_rows[it->second].at(bits[k]);
        G[k] = g_rows[it->second].at(bits[k]);
        f_pos |= F[k] > 0;
        g_pos |= G[k] > 0;
        interior &= F[k] > 0 && G[k] > 0;
        X[k][0] = static_cast<double>(x), X[k][1] = static_cast<double>(y), X[k][2] = static_cast<double>(z);
      }
      if (!(f_pos && g_pos)) continue;
      if (interior) {
        int best = 0;
        i64 top = std::min(F[0], G[0]);
        for (int k = 1; k < 8; ++k) {
          const i64 s = std::min(F[k], G[k]);
          if (s > top) top = s, best = k;
        }
        in_owner.push_back(cells[best]);
        in_bit.push_back(bits[best]);
        in_corner.push_back(q);
        continue;
      }
      any_boundary = true;
      for (const auto& tet : kTets) {
        i64 TF[4], TG[4];
        bool tf = false, tg = false;
        for (int v = 0; v < 4; ++v) {
          TF[v] = F[tet[v]], TG[v] = G[tet[v]];
          tf |= TF[v] > 0;
          tg |= TG[v] > 0;
        }
        if (!(tf && tg)) continue;
        TetResult r;
        tet_vertices(TF, TG, r);
        int count = 0;
        for (int s = 0; s < kSlots; ++s) count += r.valid[s];
        if (!count) continue;
        int best = 0;
        i64 top = TG[0] > 0 ? std::min(TF[0], TG[0]) : std::numeric_limits<i64>::min();
        for (int v = 1; v < 4; ++v) {
          const i64 s = TG[v] > 0 ? std::min(TF[v], TG[v]) : std::numeric_limits<i64>::min();
          if (s > top) top = s, best = v;
        }
        Tet out;
        out.owner = cells[tet[best]];
        out.bit = bits[tet[best]];
        out.count = count;
        const double* x0 = X[tet[0]];
        const double* x1 = X[tet[1]];
        const double* x2 = X[tet[2]];
        const double* x3 = X[tet[3]];
        int row = 0;
        for (int s = 0; s < kSlots; ++s) {
          if (!r.valid[s]) continue;
          for (int d = 0; d < 3; ++d) out.vertices[row][d] = contract4(r.lam[s], x0, x1, x2, x3, d);
          ++row;
        }
        boundary_width = std::max<i64>(boundary_width, count);
        tets.push_back(out);
      }
    }
    if (in_owner.empty() && !any_boundary) {
      return py::make_tuple(vector_array({}), vector_array({}), F64Array(std::vector<py::ssize_t>{0, 1, 3}),
                            vector_array({}));
    }
    i64 width = 0;
    if (!in_owner.empty()) width = 8;
    if (any_boundary) width = std::max<i64>(width, boundary_width ? boundary_width : 1);

    auto chosen = [&](i64 owner) { return std::binary_search(cand.data(0), cand.data(0) + cand.shape(0), owner); };
    py::ssize_t total = 0;
    for (i64 o : in_owner) total += chosen(o);
    for (const auto& t : tets) total += chosen(t.owner);
    I64Array owners(total), bits_out(total), counts(total);
    F64Array points({total, static_cast<py::ssize_t>(width), static_cast<py::ssize_t>(3)});
    auto ow = owners.mutable_unchecked<1>();
    auto bi = bits_out.mutable_unchecked<1>();
    auto co = counts.mutable_unchecked<1>();
    auto pt = points.mutable_unchecked<3>();
    py::ssize_t p = 0;
    for (size_t r = 0; r < in_owner.size(); ++r) {
      if (!chosen(in_owner[r])) continue;
      const py::ssize_t q = static_cast<py::ssize_t>(in_corner[r]);
      ow(p) = in_owner[r], bi(p) = in_bit[r], co(p) = 8;
      for (i64 v = 0; v < width; ++v) {
        const int k = v < 8 ? static_cast<int>(v) : 0;
        for (int d = 0; d < 3; ++d) pt(p, v, d) = static_cast<double>(c(q, d) + kOffsets[k][d]);
      }
      ++p;
    }
    for (const auto& t : tets) {
      if (!chosen(t.owner)) continue;
      ow(p) = t.owner, bi(p) = t.bit, co(p) = t.count;
      for (i64 v = 0; v < width; ++v) {
        const i64 k = v < t.count ? v : 0;
        for (int d = 0; d < 3; ++d) pt(p, v, d) = t.vertices[k][d];
      }
      ++p;
    }
    return py::make_tuple(owners, bits_out, points, counts);
  }

  // surgical_material_boundary._map_lattice_points before its matrix product: the shifted voxel coordinates
  // (location moves applied), the voxel coordinates and the owner of each lattice point.
  py::tuple shift(F64Array points, I64Array loc_keys, I64Array loc_cells) const {
    auto pts = points.unchecked<2>();
    auto keys = loc_keys.unchecked<1>();
    auto cells = loc_cells.unchecked<1>();
    const py::ssize_t m = pts.shape(0), k = keys.shape(0);
    const double nf = static_cast<double>(n_);
    F64Array shifted({m, static_cast<py::ssize_t>(3)}), voxel({m, static_cast<py::ssize_t>(3)});
    I64Array owner(m);
    auto sh = shifted.mutable_unchecked<2>();
    auto vo = voxel.mutable_unchecked<2>();
    auto ow = owner.mutable_unchecked<1>();
    for (py::ssize_t i = 0; i < m; ++i) {
      i64 nearest[3];
      for (int d = 0; d < 3; ++d) {
        const double x = pts(i, d);
        vo(i, d) = (x + .5) / nf - .5;
        i64 r = static_cast<i64>(std::nearbyint(x));
        nearest[d] = std::min(std::max<i64>(r, 0), lattice_[d] - 1);
      }
      const i64 own = ((nearest[0] / n_) * shape_[1] + nearest[1] / n_) * shape_[2] + nearest[2] / n_;
      ow(i) = own;
      for (int d = 0; d < 3; ++d) sh(i, d) = vo(i, d);
      if (k) {
        const i64* begin = keys.data(0);
        py::ssize_t at = std::lower_bound(begin, begin + k, own) - begin;
        if (at > k - 1) at = k - 1;
        const i64 moved = keys(at) == own ? cells(at) : own;
        if (moved != own) {
          const i64 mi = moved / (shape_[1] * shape_[2]), mj = (moved / shape_[2]) % shape_[1], mk = moved % shape_[2];
          const i64 oi = own / (shape_[1] * shape_[2]), oj = (own / shape_[2]) % shape_[1], ok = own % shape_[2];
          sh(i, 0) = vo(i, 0) + static_cast<double>(mi - oi);
          sh(i, 1) = vo(i, 1) + static_cast<double>(mj - oj);
          sh(i, 2) = vo(i, 2) + static_cast<double>(mk - ok);
        }
      }
    }
    return py::make_tuple(shifted, voxel, owner);
  }

 private:
  i64 cell_of(i64 x, i64 y, i64 z) const { return ((x / n_) * shape_[1] + y / n_) * shape_[2] + z / n_; }

  void put(I64Array cells, I8Array values, std::unordered_map<i64, i64>& index, std::vector<std::int8_t>& block,
           std::vector<i64>* free_rows) {
    auto c = cells.unchecked<1>();
    auto v = values.unchecked<2>();
    if (v.shape(0) != c.shape(0) || v.shape(1) != count_) throw std::invalid_argument("rows must be (cells, n^3)");
    for (py::ssize_t i = 0; i < c.shape(0); ++i) {
      i64 row;
      auto it = index.find(c(i));
      if (it != index.end()) {
        row = it->second;
      } else if (free_rows && !free_rows->empty()) {
        row = free_rows->back();
        free_rows->pop_back();
        index.emplace(c(i), row);
      } else {
        row = static_cast<i64>(block.size() / count_);
        block.resize(block.size() + count_);
        index.emplace(c(i), row);
      }
      std::int8_t* dst = block.data() + row * count_;
      for (i64 b = 0; b < count_; ++b) dst[b] = v(i, b);
    }
  }

  I8Array row_copy(const std::unordered_map<i64, i64>& index, const std::vector<std::int8_t>& block, i64 cell,
                   std::int8_t fill) const {
    I8Array out(count_);
    auto o = out.mutable_unchecked<1>();
    auto it = index.find(cell);
    for (i64 b = 0; b < count_; ++b) o(b) = it == index.end() ? fill : block[it->second * count_ + b];
    return out;
  }

  static I64Array vector_array(const std::vector<i64>& values) {
    I64Array out(static_cast<py::ssize_t>(values.size()));
    std::copy(values.begin(), values.end(), out.mutable_data());
    return out;
  }

  int n_;
  i64 count_;
  i64 shape_[3];
  i64 lattice_[3];
  std::unordered_map<i64, i64> pia_index_, uncut_index_;
  std::vector<std::int8_t> pia_, uncut_;
  std::vector<i64> uncut_free_;
};

// Polytopes.__init__'s bounds: centres = sequential sum over the padded rows / width, radii = max distance.
py::tuple bounds(F64Array vertices) {
  auto v = vertices.unchecked<3>();
  const py::ssize_t P = v.shape(0), W = v.shape(1);
  F64Array centres({P, static_cast<py::ssize_t>(3)});
  F64Array radii(P);
  auto c = centres.mutable_unchecked<2>();
  auto r = radii.mutable_unchecked<1>();
  for (py::ssize_t p = 0; p < P; ++p) {
    for (int d = 0; d < 3; ++d) {
      double s = v(p, 0, d);
      for (py::ssize_t k = 1; k < W; ++k) s = s + v(p, k, d);
      c(p, d) = s / static_cast<double>(W);
    }
    // np.max: the first NaN wins, otherwise the largest value.
    double best = 0.;
    for (py::ssize_t k = 0; k < W; ++k) {
      const double dx = v(p, k, 0) - c(p, 0), dy = v(p, k, 1) - c(p, 1), dz = v(p, k, 2) - c(p, 2);
      const double dist = std::sqrt((dx * dx + dy * dy) + dz * dz);
      if (k == 0) {
        best = dist;
      } else if (!std::isnan(best) && (std::isnan(dist) || dist > best)) {
        best = dist;
      }
    }
    r(p) = best;
  }
  return py::make_tuple(centres, radii);
}

// The contraction alone, for the load-time qualification against np.einsum('tvc,tcd->tvd').
F64Array contract(F64Array lam, F64Array X) {
  auto l = lam.unchecked<3>();
  auto x = X.unchecked<3>();
  const py::ssize_t T = l.shape(0), W = l.shape(1);
  if (l.shape(2) != 4 || x.shape(0) != T || x.shape(1) != 4 || x.shape(2) != 3)
    throw std::invalid_argument("shapes (T, W, 4) and (T, 4, 3)");
  F64Array out({T, W, static_cast<py::ssize_t>(3)});
  auto o = out.mutable_unchecked<3>();
  for (py::ssize_t t = 0; t < T; ++t)
    for (py::ssize_t w = 0; w < W; ++w) {
      const double row[4] = {l(t, w, 0), l(t, w, 1), l(t, w, 2), l(t, w, 3)};
      const double x0[3] = {x(t, 0, 0), x(t, 0, 1), x(t, 0, 2)};
      const double x1[3] = {x(t, 1, 0), x(t, 1, 1), x(t, 1, 2)};
      const double x2[3] = {x(t, 2, 0), x(t, 2, 1), x(t, 2, 2)};
      const double x3[3] = {x(t, 3, 0), x(t, 3, 1), x(t, 3, 2)};
      for (int d = 0; d < 3; ++d) o(t, w, d) = contract4(row, x0, x1, x2, x3, d);
    }
  return out;
}


// ---- Cut transport of mapped lattice points (surgical_material_boundary._transport_points) ----------------------
//
// transport_rows is CutBoundaryTransport.points_ras without its affine part (which stays in NumPy on the whole
// batch, where a matrix product's rows depend on their position): per row the owner lookup (np.searchsorted,
// clipped), t = (index - element_low) / cells_per_element, the closed-element test, the trilinear weights in
// _corner_weights' order and the 8-term contraction einsum('nc,ncd->nd') as NumPy's fused chain
// fma(w7, c7, ... fma(w1, c1, w0 * c0)) (qualified against np.einsum at load). Split (fractured) blocks are not
// handled here: their callers stay in Python.
py::tuple transport_rows(I64Array owner_ids, I64Array owner_elements, F64Array element_low, double cells_per_element,
                         F64Array corners, I64Array owners, F64Array index) {
  auto ids = owner_ids.unchecked<1>();
  auto oe = owner_elements.unchecked<1>();
  auto low = element_low.unchecked<2>();
  auto cor = corners.unchecked<3>();
  auto ow = owners.unchecked<1>();
  auto ix = index.unchecked<2>();
  const py::ssize_t N = ow.shape(0), M = ids.shape(0);
  if (ix.shape(0) != N || ix.shape(1) != 3 || oe.shape(0) != M || cor.shape(1) != 8 || cor.shape(2) != 3 ||
      low.shape(1) != 3)
    throw std::invalid_argument("transport_rows shapes");
  F64Array displacement({N, static_cast<py::ssize_t>(3)});
  BoolArray supported(N);
  auto D = displacement.mutable_unchecked<2>();
  auto S = supported.mutable_unchecked<1>();
  const i64* first = M ? ids.data(0) : nullptr;
  for (py::ssize_t n = 0; n < N; ++n) {
    S(n) = false;
    D(n, 0) = D(n, 1) = D(n, 2) = 0.;
    if (M == 0) continue;
    py::ssize_t row = std::lower_bound(first, first + M, ow(n)) - first;
    if (row > M - 1) row = M - 1;
    if (ids(row) != ow(n)) continue;
    const i64 e = oe(row);
    double t[3];
    bool inside = true;
    for (int a = 0; a < 3; ++a) {
      t[a] = (ix(n, a) - low(e, a)) / cells_per_element;
      inside = inside && (t[a] >= 0. && t[a] <= 1.);
    }
    if (!inside) continue;
    double w[8];
    for (int c = 0; c < 8; ++c) {
      double v = 1.;
      for (int a = 0; a < 3; ++a) v = v * (((c >> (2 - a)) & 1) ? t[a] : 1. - t[a]);
      w[c] = v;
    }
    for (int d = 0; d < 3; ++d) {
      double acc = w[0] * cor(e, 0, d);
      for (int c = 1; c < 8; ++c) acc = std::fma(w[c], cor(e, c, d), acc);
      D(n, d) = acc;
    }
    S(n) = true;
  }
  return py::make_tuple(displacement, supported);
}

// The 3-term squared length einsum('rkd,rkd->rk') as NumPy's inner loop computes it on this platform (two
// lanes: fma(g2, g2, g0 * g0) + g1 * g1), for the load-time qualification.
F64Array sumsq3(F64Array g) {
  auto v = g.unchecked<2>();
  if (v.shape(1) != 3) throw std::invalid_argument("shape (R, 3)");
  F64Array out(v.shape(0));
  auto o = out.mutable_unchecked<1>();
  for (py::ssize_t r = 0; r < v.shape(0); ++r) {
    o(r) = std::fma(v(r, 2), v(r, 2), v(r, 0) * v(r, 0)) + v(r, 1) * v(r, 1);
  }
  return out;
}

// The follow rule of pia-clipped-v3 for points whose owner is not a patch owner: among the 26 raster neighbours of
// the owner that are patch owners (``patch_sorted``, ascending), the one whose box [c - 0.5, c + 0.5] is nearest
// (squared gap as sumsq3; the first of equal distances in raster order, the lower id), and the point clamped into
// that box. Returns (rows that have such a neighbour, the neighbour, the clamped point).
py::tuple neighbour_follow(I64Array shape, I64Array patch_sorted, I64Array owner, F64Array voxel) {
  auto sh = shape.unchecked<1>();
  auto P = patch_sorted.unchecked<1>();
  auto ow = owner.unchecked<1>();
  auto vx = voxel.unchecked<2>();
  if (sh.shape(0) != 3 || vx.shape(0) != ow.shape(0) || vx.shape(1) != 3)
    throw std::invalid_argument("neighbour_follow shapes");
  const i64 sx = sh(0), sy = sh(1), sz = sh(2);
  const py::ssize_t R = ow.shape(0), NP = P.shape(0);
  const i64* pp = NP ? P.data(0) : nullptr;
  std::unordered_map<i64, std::size_t> slot_of;
  std::vector<i64> table;  // 26 neighbour ids per distinct owner, -1 where not a patch owner
  std::vector<i64> rows, chosen;
  std::vector<double> clamped;
  for (py::ssize_t r = 0; r < R; ++r) {
    const i64 o = ow(r);
    auto found = slot_of.find(o);
    std::size_t base;
    if (found == slot_of.end()) {
      base = table.size();
      slot_of.emplace(o, base);
      table.resize(base + 26, -1);
      const i64 i = o / (sy * sz), j = (o / sz) % sy, k = o % sz;
      int q = 0;
      for (int di = -1; di <= 1; ++di)
        for (int dj = -1; dj <= 1; ++dj)
          for (int dk = -1; dk <= 1; ++dk) {
            if (!di && !dj && !dk) continue;
            const i64 c0 = i + di, c1 = j + dj, c2 = k + dk;
            if (c0 >= 0 && c0 < sx && c1 >= 0 && c1 < sy && c2 >= 0 && c2 < sz) {
              const i64 id = (c0 * sy + c1) * sz + c2;
              if (NP && std::binary_search(pp, pp + NP, id)) table[base + q] = id;
            }
            ++q;
          }
    } else {
      base = found->second;
    }
    double best = std::numeric_limits<double>::infinity();
    i64 pick = -1, pc[3] = {0, 0, 0};
    for (int q = 0; q < 26; ++q) {
      const i64 id = table[base + q];
      if (id < 0) continue;
      const i64 c[3] = {id / (sy * sz), (id / sz) % sy, id % sz};
      double g[3];
      for (int a = 0; a < 3; ++a) {
        const double v = std::fabs(vx(r, a) - static_cast<double>(c[a])) - .5;
        g[a] = v > 0. ? v : 0.;
      }
      const double dist = std::fma(g[2], g[2], g[0] * g[0]) + g[1] * g[1];
      if (dist < best) {
        best = dist;
        pick = id;
        pc[0] = c[0], pc[1] = c[1], pc[2] = c[2];
      }
    }
    if (pick < 0) continue;
    rows.push_back(r);
    chosen.push_back(pick);
    for (int a = 0; a < 3; ++a) {
      const double lo = static_cast<double>(pc[a]) - .5, hi = static_cast<double>(pc[a]) + .5;
      double v = vx(r, a);
      v = v < lo ? lo : v;  // np.clip: minimum(maximum(v, lo), hi)
      v = v > hi ? hi : v;
      clamped.push_back(v);
    }
  }
  const py::ssize_t K = static_cast<py::ssize_t>(rows.size());
  I64Array out_rows(K), out_chosen(K);
  F64Array out_clamped({K, static_cast<py::ssize_t>(3)});
  std::copy(rows.begin(), rows.end(), out_rows.mutable_data());
  std::copy(chosen.begin(), chosen.end(), out_chosen.mutable_data());
  std::copy(clamped.begin(), clamped.end(), out_clamped.mutable_data());
  return py::make_tuple(out_rows, out_chosen, out_clamped);
}

}  // namespace

PYBIND11_MODULE(_material_cpp, m) {
  m.doc() = "Native polytope builder of the pia-clipped-v3 material lattice (surgical_material_native).";
  py::class_<Lattice>(m, "Lattice")
      .def(py::init<int, i64, i64, i64>())
      .def_property_readonly("count", &Lattice::count)
      .def_property_readonly("shape", &Lattice::shape)
      .def("sizes", &Lattice::sizes)
      .def("pia_missing", &Lattice::pia_missing)
      .def("pia_put", &Lattice::pia_put)
      .def("pia_row", &Lattice::pia_row)
      .def("uncut_put", &Lattice::uncut_put)
      .def("uncut_drop", &Lattice::uncut_drop)
      .def("uncut_clear", &Lattice::uncut_clear)
      .def("uncut_row", &Lattice::uncut_row)
      .def("cubes", &Lattice::cubes)
      .def("needed", &Lattice::needed)
      .def("polys", &Lattice::polys, py::arg("corner0"), py::arg("needed_cells"), py::arg("labelled"),
           py::arg("kept"), py::arg("candidates"), py::arg("unlabelled_uncut") = 127)
      .def("shift", &Lattice::shift);
  m.def("bounds", &bounds);
  m.def("contract", &contract);
  m.def("transport_rows", &transport_rows, py::arg("owner_ids"), py::arg("owner_elements"), py::arg("element_low"),
        py::arg("cells_per_element"), py::arg("corners"), py::arg("owners"), py::arg("index"));
  m.def("sumsq3", &sumsq3);
  m.def("neighbour_follow", &neighbour_follow, py::arg("shape"), py::arg("patch_sorted"), py::arg("owner"),
        py::arg("voxel"));
}
