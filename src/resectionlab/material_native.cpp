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
#include <array>
#include <memory>
#include <cmath>
#include <cstdint>
#include <cstring>
#include <deque>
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
// surgical_label_boundary.STENCIL: lattice offsets within two tetrahedron edges, the carrier search order.
constexpr int kStencilSize = 64;
constexpr int kStencil[kStencilSize][3] = {{-1, 0, 0}, {0, -1, 0}, {0, 0, -1}, {0, 0, 1}, {0, 1, 0}, {1, 0, 0}, {-1, -1, 0}, {-1, 0, -1}, {-1, 0, 1}, {-1, 1, 0}, {0, -1, -1}, {0, -1, 1}, {0, 1, -1}, {0, 1, 1}, {1, -1, 0}, {1, 0, -1}, {1, 0, 1}, {1, 1, 0}, {-1, -1, -1}, {-1, -1, 1}, {-1, 1, -1}, {-1, 1, 1}, {1, -1, -1}, {1, -1, 1}, {1, 1, -1}, {1, 1, 1}, {-2, 0, 0}, {0, -2, 0}, {0, 0, -2}, {0, 0, 2}, {0, 2, 0}, {2, 0, 0}, {-2, -1, 0}, {-2, 0, -1}, {-1, -2, 0}, {-1, 0, -2}, {0, -2, -1}, {0, -1, -2}, {0, 1, 2}, {0, 2, 1}, {1, 0, 2}, {1, 2, 0}, {2, 0, 1}, {2, 1, 0}, {-2, -1, -1}, {-1, -2, -1}, {-1, -1, -2}, {1, 1, 2}, {1, 2, 1}, {2, 1, 1}, {-2, -2, 0}, {-2, 0, -2}, {0, -2, -2}, {0, 2, 2}, {2, 0, 2}, {2, 2, 0}, {-2, -2, -1}, {-2, -1, -2}, {-1, -2, -2}, {1, 2, 2}, {2, 1, 2}, {2, 2, 1}, {-2, -2, -2}, {2, 2, 2}};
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

// Each source has one slot. Independent order stamps reproduce each JSON map; emptied ids
// are sorted by source. A dropped row keeps its revision without retaining its old material.
constexpr std::uint8_t kMask = 1, kEmpty = 2, kFront = 4;
using U32 = std::uint32_t;
using U64 = std::uint64_t;
using U8 = std::uint8_t;
using I8 = std::int8_t;
using CheckedIds = py::array_t<i64, py::array::c_style>;
using CheckedWords = py::array_t<U32, py::array::c_style>;

struct FieldPage {
  std::unordered_map<i64, std::size_t> index;
  std::vector<i64> cells;
  std::vector<U8> flags;
  std::vector<U32> masks;
  std::vector<I8> front;
  std::vector<U64> revision, mask_order, front_order;
  U64 serial = 0, stamp = 0;
};

struct FieldColumn {
  std::shared_ptr<const FieldPage> page;
  std::string name;
  py::ssize_t count, words;

  template <class T>
  py::buffer_info buffer(const std::vector<T>& values, py::ssize_t width = 0) const {
    // The read-only exporter pins the allocation even when a sliced ndarray outlives the store.
    static T empty{};
    auto* address = values.empty() ? &empty : const_cast<T*>(values.data());
    const auto rows = static_cast<py::ssize_t>(page->cells.size());
    const py::ssize_t unit = sizeof(T);
    if (width)
      return {address, unit, py::format_descriptor<T>::format(), 2, {rows, width}, {width * unit, unit}, true};
    return {address, unit, py::format_descriptor<T>::format(), 1, {rows}, {unit}, true};
  }

  py::buffer_info view() const {
    if (name == "cells") return buffer(page->cells);
    if (name == "flags") return buffer(page->flags);
    if (name == "mask") return buffer(page->masks, words);
    if (name == "uncut") return buffer(page->front, count);
    if (name == "revision") return buffer(page->revision);
    if (name == "maskOrder") return buffer(page->mask_order);
    if (name == "frontOrder") return buffer(page->front_order);
    throw py::key_error(name);
  }
};

class FieldStore {
 public:
  FieldStore(int n, i64 limit) : n_(n), limit_(limit) {
    if ((n != 2 && n != 4 && n != 8) || limit < 1) throw std::invalid_argument("invalid material store frame");
    count_ = n * n * n;
    words_ = (count_ + 31) / 32;
  }

  FieldStore fork() const { return *this; }
  FieldColumn column(const std::string& name) const { return {page_, name, count_, words_}; }
  U64 serial() const { return page_->serial; }
  U64 stamp() const { return page_->stamp; }
  static py::dict byte_counts() {
    py::dict result;
    result["forkColumns"] = cow_bytes_;
    result["rowWrites"] = row_bytes_;
    result["gatherOutputs"] = gather_bytes_;
    return result;
  }
  int n() const { return n_; }
  i64 limit() const { return limit_; }

  std::size_t size(U8 kind) const {
    check_kind(kind);
    return sizes_[kind];
  }

  bool has(U8 kind, i64 cell) const {
    check_kind(kind);
    const auto it = page_->index.find(cell);
    return it != page_->index.end() && (page_->flags[it->second] & kind) != 0;
  }

  py::list keys(U8 kind) const {
    check_kind(kind);
    std::vector<std::size_t> rows;
    rows.reserve(sizes_[kind]);
    for (std::size_t i = 0; i < page_->flags.size(); ++i)
      if (page_->flags[i] & kind) rows.push_back(i);
    if (kind == kEmpty) {
      std::sort(rows.begin(), rows.end(), [this](auto a, auto b) { return page_->cells[a] < page_->cells[b]; });
    } else {
      const auto& order = kind == kMask ? page_->mask_order : page_->front_order;
      std::sort(rows.begin(), rows.end(), [&order](auto a, auto b) { return order[a] < order[b]; });
    }
    py::list result;
    for (auto i : rows) result.append(page_->cells[i]);
    return result;
  }

  const I8* front(i64 cell) const {
    const auto it = page_->index.find(cell);
    if (it == page_->index.end() || !(page_->flags[it->second] & kFront)) return nullptr;
    return page_->front.data() + it->second * count_;
  }

  py::list row(U8 kind, i64 cell) const {
    if (!has(kind, cell) || kind == kEmpty) throw py::key_error(std::to_string(cell));
    py::list result;
    if (kind == kMask) {
      const auto index = page_->index.at(cell);
      for (int word = 0; word < words_; ++word) result.append(page_->masks[index * words_ + word]);
    } else {
      const I8* data = front(cell);
      for (int i = 0; i < count_; i += 4) {
        U32 word = 0;
        for (int byte = 0; byte < 4; ++byte) word |= U32(static_cast<U8>(data[i + byte])) << (8 * byte);
        result.append(word);
      }
    }
    return result;
  }

  py::dict record(U8 kind) const {
    py::dict result;
    for (auto key : keys(kind)) {
      const auto cell = py::cast<i64>(key);
      result[py::str(std::to_string(cell))] = row(kind, cell);
    }
    return result;
  }

  void put(U8 kind, i64 cell, CheckedWords values) {
    check_kind(kind);
    const auto row = values.unchecked<1>();
    const int width = kind == kMask ? words_ : kind == kFront ? count_ / 4 : 0;
    if (cell < 0 || cell >= limit_ || row.shape(0) != width ||
        reinterpret_cast<std::uintptr_t>(values.data()) % alignof(U32))
      throw std::invalid_argument("invalid material row");
    if (kind == kMask && count_ < 32 && row(0) >= (U32(1) << count_))
      throw std::invalid_argument("material mask has padding bits");
    const auto index = writable_slot(cell);
    auto& flags = page_->flags[index];
    if (!(flags & kind)) {
      ++sizes_[kind];
      if (kind == kMask) page_->mask_order[index] = page_->serial;
      if (kind == kFront) page_->front_order[index] = page_->serial;
    }
    flags |= kind;
    if (kind == kMask) {
      std::copy_n(values.data(), words_, page_->masks.data() + words_ * index);
      row_bytes_ += words_ * sizeof(U32);
    } else if (kind == kFront) {
      auto* out = reinterpret_cast<U8*>(page_->front.data() + count_ * index);
      row_bytes_ += count_ * sizeof(I8);
      for (int i = 0; i < width; ++i)
        for (int byte = 0; byte < 4; ++byte) out[4 * i + byte] = static_cast<U8>(row(i) >> (8 * byte));
    }
  }

  void put_front(CheckedIds ids, py::array_t<I8, py::array::c_style> values) {
    const auto cells = checked_sources(ids);
    const auto rows = values.unchecked<2>();
    if (rows.shape(0) != cells.shape(0) || rows.shape(1) != count_)
      throw std::invalid_argument("invalid uncut distance span");
    for (py::ssize_t i = 0; i < cells.shape(0); ++i) {
      const auto slot = writable_slot(cells(i));
      auto& flags = page_->flags[slot];
      if (!(flags & kFront)) {
        flags |= kFront;
        ++sizes_[kFront];
        page_->front_order[slot] = page_->serial;
      }
      std::copy_n(values.data() + i * count_, count_, page_->front.data() + slot * count_);
      row_bytes_ += count_ * sizeof(I8);
    }
  }

  void put_masks(CheckedIds ids, py::array_t<bool, py::array::c_style> masks) {
    const auto cells = checked_sources(ids);
    const auto rows = masks.unchecked<2>();
    if (rows.shape(0) != cells.shape(0) || rows.shape(1) != count_)
      throw std::invalid_argument("invalid material mask span");
    for (py::ssize_t i = 0; i < cells.shape(0); ++i)
      if (has(kEmpty, cells(i))) throw std::invalid_argument("material source is already empty");
    for (py::ssize_t i = 0; i < cells.shape(0); ++i) {
      std::array<U32, 16> packed{};
      bool occupied = false;
      for (int bit = 0; bit < count_; ++bit) {
        if (rows(i, bit)) {
          packed[bit / 32] |= U32(1) << (bit % 32);
          occupied = true;
        }
      }
      if (!occupied) {
        drop(kMask, cells(i));
        const auto slot = writable_slot(cells(i));
        page_->flags[slot] |= kEmpty;
        ++sizes_[kEmpty];
        continue;
      }
      const auto slot = writable_slot(cells(i));
      auto& flags = page_->flags[slot];
      if (!(flags & kMask)) {
        flags |= kMask;
        ++sizes_[kMask];
        page_->mask_order[slot] = page_->serial;
      }
      std::copy_n(packed.data(), words_, page_->masks.data() + slot * words_);
      row_bytes_ += words_ * sizeof(U32);
    }
  }

  void drop(U8 kind, i64 cell) {
    if (!has(kind, cell)) return;
    const auto index = writable_slot(cell);
    page_->flags[index] &= ~kind;
    --sizes_[kind];
    if (kind == kMask) std::fill_n(page_->masks.data() + index * words_, words_, 0);
    if (kind == kFront) std::fill_n(page_->front.data() + index * count_, count_, 127);
  }

  py::tuple gather(CheckedIds sources, bool masks, bool uncut) const {
    if (reinterpret_cast<std::uintptr_t>(sources.data()) % alignof(i64))
      throw std::invalid_argument("unaligned material sources");
    const auto ids = sources.unchecked<1>();
    const py::ssize_t rows = ids.shape(0);
    BoolArray bits, edited;
    I8Array distances;
    if (masks) {
      bits = BoolArray({rows, static_cast<py::ssize_t>(count_)});
      edited = BoolArray(rows);
    }
    if (uncut) distances = I8Array({rows, static_cast<py::ssize_t>(count_)});
    auto* bit_data = masks ? bits.mutable_data() : nullptr;
    auto* edited_data = masks ? edited.mutable_data() : nullptr;
    auto* distance_data = uncut ? distances.mutable_data() : nullptr;
    for (py::ssize_t row = 0; row < rows; ++row) {
      const auto it = page_->index.find(ids(row));
      const auto flags = it == page_->index.end() ? 0 : page_->flags[it->second];
      if (masks) {
        const bool has_mask = flags & kMask;
        edited_data[row] = has_mask;
        auto* out = bit_data + row * count_;
        if (has_mask) {
          const U32* packed = page_->masks.data() + it->second * words_;
          for (int bit = 0; bit < count_; ++bit) out[bit] = (packed[bit / 32] >> (bit % 32)) & 1;
        } else {
          std::fill_n(out, count_, true);
        }
      }
      if (uncut) {
        auto* out = distance_data + row * count_;
        if (flags & kFront) std::copy_n(page_->front.data() + it->second * count_, count_, out);
        else std::fill_n(out, count_, 127);
      }
    }
    gather_bytes_ += rows * ((masks ? (count_ + 1) * sizeof(bool) : 0) + (uncut ? count_ * sizeof(I8) : 0));
    return py::make_tuple(masks ? py::object(bits) : py::none(), masks ? py::object(edited) : py::none(),
                          uncut ? py::object(distances) : py::none());
  }

 private:
  auto checked_sources(const CheckedIds& ids) const -> decltype(ids.unchecked<1>()) {
    if (reinterpret_cast<std::uintptr_t>(ids.data()) % alignof(i64))
      throw std::invalid_argument("unaligned material sources");
    const auto cells = ids.unchecked<1>();
    // Both writers accept the original ordered span with each source appearing once.
    std::unordered_map<i64, bool> seen;
    for (py::ssize_t i = 0; i < cells.shape(0); ++i)
      if (cells(i) < 0 || cells(i) >= limit_ || !seen.emplace(cells(i), true).second)
        throw std::invalid_argument("invalid material sources");
    return cells;
  }

  static void check_kind(U8 kind) {
    if (kind != kMask && kind != kEmpty && kind != kFront) throw std::invalid_argument("unknown material row kind");
  }

  std::size_t writable_slot(i64 cell) {
    if (next_stamp_ == std::numeric_limits<U64>::max()) throw std::overflow_error("material store revision");
    if (page_.use_count() != 1) {
      const auto rows = page_->cells.size();
      page_ = std::make_shared<FieldPage>(*page_);
      cow_bytes_ += rows * (sizeof(i64) + sizeof(U8) + words_ * sizeof(U32) + count_ * sizeof(I8)
                            + 3 * sizeof(U64));
    }
    auto& page = *page_;
    const auto found = page.index.find(cell);
    std::size_t i;
    if (found != page.index.end()) {
      i = found->second;
    } else {
      i = page.cells.size();
      // Reserve all columns before publishing the slot to the index.
      if (i == page.cells.capacity() || i == page.flags.capacity() || i == page.revision.capacity() ||
          i == page.mask_order.capacity() || i == page.front_order.capacity() ||
          i == page.masks.capacity() / words_ || i == page.front.capacity() / count_) {
        const auto cap = std::max(i + 1, i * 2);
        if (cap > page.front.max_size() / count_ || cap > page.masks.max_size() / words_)
          throw std::length_error("material store capacity");
        page.cells.reserve(cap);
        page.flags.reserve(cap);
        page.masks.reserve(cap * words_);
        page.front.reserve(cap * count_);
        page.revision.reserve(cap);
        page.mask_order.reserve(cap);
        page.front_order.reserve(cap);
      }
      page.index.emplace(cell, i);
      page.cells.push_back(cell);
      page.flags.push_back(0);
      page.masks.resize((i + 1) * words_, 0);
      page.front.resize((i + 1) * count_, 127);
      page.revision.push_back(0);
      page.mask_order.push_back(0);
      page.front_order.push_back(0);
    }
    page.revision[i] = ++page.serial;
    page.stamp = ++next_stamp_;
    return i;
  }

  int n_, count_, words_;
  i64 limit_;
  std::shared_ptr<FieldPage> page_ = std::make_shared<FieldPage>();
  std::array<std::size_t, 5> sizes_{};
  // Every binding holds the GIL. A mutation on either side of a fork gets a
  // different stamp, including after rollback to a shared checkpoint.
  inline static U64 next_stamp_ = 0;
  inline static U64 cow_bytes_ = 0, row_bytes_ = 0;
  inline static U64 gather_bytes_ = 0;
};

// One row source: a pointer to n^3 int8 values, or a constant.
struct Row {
  const std::int8_t* values;
  i64 constant;
  inline i64 at(i64 bit) const { return values ? static_cast<i64>(values[bit]) : constant; }
};

// The rows of one needed cell: f and g, and under the label boundary the carrier row of a vacant skin cell
// (surgical_label_boundary: an index into kStencil, -1 not carried, -2 positive without a carrier).
struct CellRows {
  Row f{nullptr, 0}, g{nullptr, 0};
  const std::int8_t* carrier = nullptr;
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

// The polytopes of a set of cubes in lattice coordinates, before the candidate restriction and padding.
struct BuiltTet {
  i64 owner, bit, count;
  double vertices[kSlots][3];
};

struct Built {
  std::vector<i64> in_owner, in_bit, in_corner;  // interior cubes (in_corner: index into corner0)
  std::vector<BuiltTet> tets;                     // boundary tetrahedra, in cube order then kTets order
  bool any_boundary = false;
  i64 boundary_width = 0;
  i64 width() const {
    i64 w = in_owner.empty() ? 0 : 8;
    if (any_boundary) w = std::max<i64>(w, boundary_width ? boundary_width : 1);
    return w;
  }
};

// The polytopes of one lattice cube from its corner values (Lattice.build's per-cube rule): kind 0 (no corner with
// f > 0 or none with g > 0: nothing), 1 (interior: one polytope, the cube, owned by the corner with the largest
// min(f, g)) or 2 (boundary: the feasible part of each of the six tetrahedra, in kTets order).
struct CubePolys {
  int kind = 0;
  i64 owner = 0, bit = 0;
  std::vector<BuiltTet> tets;
};

void cube_polytopes(const i64 F[8], const i64 G[8], const i64 cells[8], const i64 bits[8], const double X[8][3],
                    CubePolys& out) {
  out.tets.clear();
  bool f_pos = false, g_pos = false, interior = true;
  for (int k = 0; k < 8; ++k) {
    f_pos |= F[k] > 0;
    g_pos |= G[k] > 0;
    interior &= F[k] > 0 && G[k] > 0;
  }
  if (!(f_pos && g_pos)) {
    out.kind = 0;
    return;
  }
  if (interior) {
    int best = 0;
    i64 top = std::min(F[0], G[0]);
    for (int k = 1; k < 8; ++k) {
      const i64 v = std::min(F[k], G[k]);
      if (v > top) top = v, best = k;
    }
    out.kind = 1, out.owner = cells[best], out.bit = bits[best];
    return;
  }
  out.kind = 2;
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
    for (int slot = 0; slot < kSlots; ++slot) count += r.valid[slot];
    if (!count) continue;
    int best = 0;
    i64 top = TG[0] > 0 ? std::min(TF[0], TG[0]) : std::numeric_limits<i64>::min();
    for (int v = 1; v < 4; ++v) {
      const i64 value = TG[v] > 0 ? std::min(TF[v], TG[v]) : std::numeric_limits<i64>::min();
      if (value > top) top = value, best = v;
    }
    BuiltTet t;
    t.owner = cells[tet[best]];
    t.bit = bits[tet[best]];
    t.count = count;
    const double* x0 = X[tet[0]];
    const double* x1 = X[tet[1]];
    const double* x2 = X[tet[2]];
    const double* x3 = X[tet[3]];
    int row = 0;
    for (int slot = 0; slot < kSlots; ++slot) {
      if (!r.valid[slot]) continue;
      for (int d = 0; d < 3; ++d) t.vertices[row][d] = contract4(r.lam[slot], x0, x1, x2, x3, d);
      ++row;
    }
    out.tets.push_back(t);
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
  i64 lattice_extent(int a) const { return lattice_[a]; }
  int n() const { return n_; }
  i64 extent(int a) const { return shape_[a]; }
  i64 cell_at(i64 x, i64 y, i64 z) const { return cell_of(x, y, z); }

  void bind_field(std::shared_ptr<const FieldStore> field) {
    if (field) {
      const auto limit = field->limit();
      if (field->n() != n_ || shape_[0] > limit / shape_[1] || shape_[0] * shape_[1] > limit / shape_[2] ||
          shape_[0] * shape_[1] * shape_[2] != limit)
        throw std::invalid_argument("material field does not match lattice");
    }
    field_ = std::move(field);
  }

  // The phi_uncut and phi_pia row sources of a needed cell (build's rules).
  void cell_rows(i64 cell, bool lab, bool keep, i64 unlabelled_uncut, Row& f, Row& g) const {
    if (!lab) {
      f = {nullptr, unlabelled_uncut};
      g = {nullptr, -127};
      return;
    }
    auto p = pia_index_.find(cell);
    if (p == pia_index_.end()) throw std::runtime_error("phi_pia row missing for a labelled cell");
    g = {pia_.data() + p->second * count_, 0};
    if (!keep) {
      f = {nullptr, -127};
      return;
    }
    f = front_row(cell);
  }
  // The per-needed-cell vacant flags, or nullptr for an empty array (no label boundary).
  static const bool* vacant_flags(const BoolArray& vacant, py::ssize_t m) {
    if (!vacant || vacant.size() == 0) return nullptr;
    if (vacant.ndim() != 1 || vacant.shape(0) != m) throw std::invalid_argument("needed and vacant differ");
    return vacant.data();
  }

  // cell_rows with the label boundary's vacant cells: a vacant cell with a skin row reads its stored phi_uncut
  // (+127 when none) and its vacant g and carrier rows; one without (not skin) is an unlabelled cell.
  void rows_of(i64 cell, bool lab, bool keep, bool vac, i64 unlabelled_uncut, CellRows& out) const {
    out.carrier = nullptr;
    if (vac) {
      auto v = vacant_index_.find(cell);
      if (v == vacant_index_.end()) throw std::runtime_error("vacant row missing for a vacant cell");
      if (v->second < 0) {
        out.f = {nullptr, unlabelled_uncut};
        out.g = {nullptr, -127};
        return;
      }
      out.g = {vacant_g_.data() + v->second * count_, 0};
      out.carrier = vacant_carrier_.data() + v->second * count_;
      out.f = front_row(cell);
      return;
    }
    cell_rows(cell, lab, keep, unlabelled_uncut, out.f, out.g);
  }

  // The value (F, G) and owner (cell, bit) of the lattice point (x, y, z) of ``cell`` (bit ``bit``) with rows
  // ``r``; ``lookup(cell)`` gives the rows of a carrier's cell (surgical_material_boundary._vacant_values).
  template <class Lookup>
  void point(i64 x, i64 y, i64 z, i64 cell, i64 bit, const CellRows& r, Lookup&& lookup, i64& F, i64& G, i64& oc,
             i64& ob) const {
    G = r.g.at(bit);
    oc = cell, ob = bit;
    if (!r.carrier || r.carrier[bit] == -1) {
      F = r.f.at(bit);
      return;
    }
    const int c = r.carrier[bit];
    if (c < 0) {
      F = -127;
      return;
    }
    const i64 qx = x + kStencil[c][0], qy = y + kStencil[c][1], qz = z + kStencil[c][2];
    const i64 qc = cell_of(qx, qy, qz);
    const i64 qb = ((qx % n_) * n_ + (qy % n_)) * n_ + (qz % n_);
    const CellRows* q = lookup(qc);
    if (!q) throw std::runtime_error("carrier cell not in needed");
    F = std::min(r.f.at(bit), q->f.at(qb));
    oc = qc, ob = qb;
  }

  // Vacant rows (label boundary): cells not mirrored yet; skin rows; cells without one (not skin).
  I64Array vacant_missing(I64Array cells) const {
    auto c = cells.unchecked<1>();
    std::vector<i64> out;
    for (py::ssize_t i = 0; i < c.shape(0); ++i)
      if (!vacant_index_.count(c(i))) out.push_back(c(i));
    return vector_array(out);
  }
  void vacant_put(I64Array cells, I8Array g, I8Array carrier) {
    auto c = cells.unchecked<1>();
    auto gv = g.unchecked<2>();
    auto cv = carrier.unchecked<2>();
    if (gv.shape(0) != c.shape(0) || cv.shape(0) != c.shape(0) || gv.shape(1) != count_ || cv.shape(1) != count_)
      throw std::invalid_argument("vacant rows must be (cells, n^3)");
    for (py::ssize_t i = 0; i < c.shape(0); ++i) {
      for (i64 b = 0; b < count_; ++b) {
        const int k = cv(i, b);
        if (k < -2 || k >= kStencilSize) throw std::invalid_argument("carrier outside the stencil");
      }
      auto it = vacant_index_.find(c(i));
      i64 row;
      if (it != vacant_index_.end() && it->second >= 0) {
        row = it->second;
      } else {
        row = static_cast<i64>(vacant_g_.size() / count_);
        vacant_g_.resize(vacant_g_.size() + count_);
        vacant_carrier_.resize(vacant_carrier_.size() + count_);
        vacant_index_[c(i)] = row;
      }
      for (i64 b = 0; b < count_; ++b) {
        vacant_g_[row * count_ + b] = gv(i, b);
        vacant_carrier_[row * count_ + b] = cv(i, b);
      }
    }
  }
  void vacant_none(I64Array cells) {
    auto c = cells.unchecked<1>();
    for (py::ssize_t i = 0; i < c.shape(0); ++i) vacant_index_[c(i)] = -1;
  }
  py::tuple vacant_row(i64 cell) const {
    auto it = vacant_index_.find(cell);
    if (it == vacant_index_.end() || it->second < 0) return py::make_tuple(py::none(), py::none());
    I8Array g(count_), carrier(count_);
    std::copy(vacant_g_.begin() + it->second * count_, vacant_g_.begin() + (it->second + 1) * count_, g.mutable_data());
    std::copy(vacant_carrier_.begin() + it->second * count_, vacant_carrier_.begin() + (it->second + 1) * count_,
              carrier.mutable_data());
    return py::make_tuple(g, carrier);
  }

  py::tuple shape() const { return py::make_tuple(shape_[0], shape_[1], shape_[2]); }
  py::dict sizes() const {
    py::dict d;
    d["piaRows"] = pia_index_.size();
    d["uncutRows"] = uncut_index_.size();
    d["uncutFreeRows"] = uncut_free_.size();
    d["vacantRows"] = vacant_g_.size() / static_cast<size_t>(count_);
    d["bytes"] = pia_.size() + uncut_.size() + vacant_g_.size() + vacant_carrier_.size();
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
    return polys_v(corner0, needed_cells, labelled, kept, candidates, unlabelled_uncut, BoolArray());
  }

  // ``polys`` with the label boundary's vacant cells (``vacant``: per needed cell; empty: none).
  py::tuple polys_v(I64Array corner0, I64Array needed_cells, BoolArray labelled, BoolArray kept,
                    I64Array candidates, i64 unlabelled_uncut, BoolArray vacant) const {
    auto c = corner0.unchecked<2>();
    auto cand = candidates.unchecked<1>();
    Built built = build(corner0, needed_cells, labelled, kept, unlabelled_uncut, vacant);
    std::vector<i64>& in_owner = built.in_owner;
    std::vector<i64>& in_bit = built.in_bit;
    std::vector<i64>& in_corner = built.in_corner;
    std::vector<BuiltTet>& tets = built.tets;
    const bool any_boundary = built.any_boundary;
    if (in_owner.empty() && !any_boundary) {
      return py::make_tuple(vector_array({}), vector_array({}), F64Array(std::vector<py::ssize_t>{0, 1, 3}),
                            vector_array({}));
    }
    const i64 width = built.width();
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

  // ``polys`` before the candidate restriction and padding.
  Built build(I64Array corner0, I64Array needed_cells, BoolArray labelled, BoolArray kept,
              i64 unlabelled_uncut, BoolArray vacant = BoolArray()) const {
    auto c = corner0.unchecked<2>();
    auto need = needed_cells.unchecked<1>();
    auto lab = labelled.unchecked<1>();
    auto keep = kept.unchecked<1>();
    const py::ssize_t m = need.shape(0);
    if (lab.shape(0) != m || keep.shape(0) != m) throw std::invalid_argument("needed, labelled and kept differ");
    const bool* vac = vacant_flags(vacant, m);
    std::unordered_map<i64, py::ssize_t> where;
    where.reserve(static_cast<size_t>(m) * 2);
    std::vector<CellRows> rows(m);
    for (py::ssize_t r = 0; r < m; ++r) {
      where.emplace(need(r), r);
      rows_of(need(r), lab(r), keep(r), vac && vac[r], unlabelled_uncut, rows[r]);
    }
    auto lookup = [&](i64 cell) -> const CellRows* {
      auto it = where.find(cell);
      return it == where.end() ? nullptr : &rows[it->second];
    };

    // Interior cubes and boundary tetrahedra, each in cube order (tetrahedra in kTets order within a cube).
    Built built;
    std::vector<i64>& in_owner = built.in_owner;
    std::vector<i64>& in_bit = built.in_bit;
    std::vector<i64>& in_corner = built.in_corner;
    std::vector<BuiltTet>& tets = built.tets;
    bool& any_boundary = built.any_boundary;
    i64& boundary_width = built.boundary_width;
    CubePolys cube;
    for (py::ssize_t q = 0; q < c.shape(0); ++q) {
      i64 F[8], G[8], cells[8], bits[8];
      double X[8][3];
      for (int k = 0; k < 8; ++k) {
        const i64 x = c(q, 0) + kOffsets[k][0], y = c(q, 1) + kOffsets[k][1], z = c(q, 2) + kOffsets[k][2];
        const i64 cell = cell_of(x, y, z);
        const i64 bit = ((x % n_) * n_ + (y % n_)) * n_ + (z % n_);
        const CellRows* r = lookup(cell);
        if (!r) throw std::runtime_error("corner cell not in needed");
        point(x, y, z, cell, bit, *r, lookup, F[k], G[k], cells[k], bits[k]);
        X[k][0] = static_cast<double>(x), X[k][1] = static_cast<double>(y), X[k][2] = static_cast<double>(z);
      }
      cube_polytopes(F, G, cells, bits, X, cube);
      if (cube.kind == 1) {
        in_owner.push_back(cube.owner);
        in_bit.push_back(cube.bit);
        in_corner.push_back(q);
      } else if (cube.kind == 2) {
        any_boundary = true;
        for (const auto& t : cube.tets) {
          boundary_width = std::max<i64>(boundary_width, t.count);
          tets.push_back(t);
        }
      }
    }
    return built;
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
  Row front_row(i64 cell) const {
    if (field_) return {field_->front(cell), 127};
    const auto u = uncut_index_.find(cell);
    return u == uncut_index_.end() ? Row{nullptr, 127} : Row{uncut_.data() + u->second * count_, 0};
  }

  std::shared_ptr<const FieldStore> field_;
  std::unordered_map<i64, i64> pia_index_, uncut_index_;
  std::vector<std::int8_t> pia_, uncut_;
  std::vector<i64> uncut_free_;
  std::unordered_map<i64, i64> vacant_index_;  // cell -> vacant row, or -1: no skin row
  std::vector<std::int8_t> vacant_g_, vacant_carrier_;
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
struct MapTransport {
  const i64* ids = nullptr;
  py::ssize_t count = 0;
  const i64* elements = nullptr;
  const double* low = nullptr;      // (E, 3)
  double cpe = 1.;
  const double* corners = nullptr;  // (E, 8, 3)
  double affine[12] = {0};          // rows of the (3, 4) affine
  const i64* block_of_row = nullptr;  // (E), null when all blocks are whole
  const i64* labels = nullptr;        // (B, m, m, m)
  const i64* piece_rows = nullptr;    // (B, P)
  i64 B = 0, m = 0, P = 0;
};

void read_split(MapTransport& T, i64 elements, const I64Array& block, const I64Array& labels, const I64Array& rows) {
  if (!block.size() && !labels.size() && !rows.size()) return;
  if (block.ndim() != 1 || block.shape(0) != elements || labels.ndim() != 4 || rows.ndim() != 2 ||
      labels.shape(0) != rows.shape(0) || labels.shape(1) == 0 || labels.shape(2) != labels.shape(1) ||
      labels.shape(3) != labels.shape(1) || rows.shape(1) == 0 || rows.shape(0) == 0)
    throw std::invalid_argument("split transport shapes");
  T.B = labels.shape(0);
  T.m = labels.shape(1);
  T.P = rows.shape(1);
  T.block_of_row = block.data();
  T.labels = labels.data();
  T.piece_rows = rows.data();
  for (i64 r = 0; r < elements; ++r)
    if (T.block_of_row[r] < -1 || T.block_of_row[r] >= T.B) throw std::invalid_argument("split block index");
  for (i64 r = 0; r < T.B * T.P; ++r)
    if (T.piece_rows[r] < -1 || T.piece_rows[r] >= elements) throw std::invalid_argument("split element row");
}

// split_piece_rows(..., void='keep') on a supported point. Keep the incoming piece at a shared face.
inline i64 piece_of(const MapTransport& T, i64 e, const double t[3]) {
  if (T.block_of_row == nullptr) return e;
  const i64 b = T.block_of_row[e];
  if (b < 0) return e;
  i64 low[3], high[3];
  for (int a = 0; a < 3; ++a) {
    const double x = t[a] * T.m;
    low[a] = std::clamp<i64>(static_cast<i64>(std::floor(x - 1e-9)), 0, T.m - 1);
    high[a] = std::clamp<i64>(static_cast<i64>(std::floor(x + 1e-9)), 0, T.m - 1);
  }
  const i64* rows = T.piece_rows + b * T.P;
  i64 owner_label = -1;
  for (i64 k = 0; k < T.P; ++k)
    if (rows[k] == e) owner_label = k;
  i64 first = -1;
  for (int c = 0; c < 8; ++c) {
    const i64 q0 = (c & 4) ? high[0] : low[0];
    const i64 q1 = (c & 2) ? high[1] : low[1];
    const i64 q2 = (c & 1) ? high[2] : low[2];
    const i64 label = T.labels[((b * T.m + q0) * T.m + q1) * T.m + q2];
    if (label < 0) continue;
    if (label == owner_label) return e;
    if (first < 0) first = label;
  }
  if (first < 0) return e;
  if (first >= T.P || rows[first] < 0) throw std::invalid_argument("split piece label");
  return rows[first];
}

// transport_rows is CutBoundaryTransport.points_ras without its affine part (which stays in NumPy on the whole
// batch, where a matrix product's rows depend on their position): per row the owner lookup (np.searchsorted,
// clipped), t = (index - element_low) / cells_per_element, the closed-element test, the trilinear weights in
// _corner_weights' order and the 8-term contraction einsum('nc,ncd->nd') as NumPy's fused chain
// fma(w7, c7, ... fma(w1, c1, w0 * c0)) (qualified against np.einsum).
py::tuple transport_rows(I64Array owner_ids, I64Array owner_elements, F64Array element_low, double cells_per_element,
                         F64Array corners, I64Array owners, F64Array index, I64Array split_block_of_row,
                         I64Array split_labels, I64Array split_rows) {
  auto ids = owner_ids.unchecked<1>();
  auto oe = owner_elements.unchecked<1>();
  auto low = element_low.unchecked<2>();
  auto cor = corners.unchecked<3>();
  auto ow = owners.unchecked<1>();
  auto ix = index.unchecked<2>();
  const py::ssize_t N = ow.shape(0), M = ids.shape(0);
  if (ix.shape(0) != N || ix.shape(1) != 3 || oe.shape(0) != M || cor.shape(1) != 8 || cor.shape(2) != 3 ||
      low.shape(1) != 3 || low.shape(0) != cor.shape(0))
    throw std::invalid_argument("transport_rows shapes");
  MapTransport T;
  read_split(T, low.shape(0), split_block_of_row, split_labels, split_rows);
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
    i64 e = oe(row);
    if (e < 0 || e >= low.shape(0)) continue;
    double t[3];
    bool inside = true;
    for (int a = 0; a < 3; ++a) {
      t[a] = (ix(n, a) - low(e, a)) / cells_per_element;
      inside = inside && (t[a] >= 0. && t[a] <= 1.);
    }
    if (!inside) continue;
    e = piece_of(T, e, t);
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

// ---- The pia-clipped-v3 lattice map (surgical_material_boundary.lattice_map_reference) ---------------------------
//
// The map of a lattice point is a function of that point, its owner and the location of the owner only: every
// operation below is one IEEE operation in a fixed order, with no fused multiply-add and nothing that depends on the
// other rows of the batch (a BLAS matrix product's rows do). The Python reference writes the same operations as
// explicit elementwise NumPy sums; tests/test_surgical_material_v3.py and the load-time qualification check that the
// two agree bit for bit.
// ((a0 * x0 + a1 * x1) + a2 * x2) + a3 per output axis.
inline void affine_row(const double* A, const double x[3], double out[3]) {
  for (int d = 0; d < 3; ++d) {
    double s = x[0] * A[4 * d];
    s = s + x[1] * A[4 * d + 1];
    s = s + x[2] * A[4 * d + 2];
    out[d] = s + A[4 * d + 3];
  }
}

// The transport row of an owner: its element, or -1 when the owner is not in owner_ids (np.searchsorted, clipped).
inline i64 element_of(const MapTransport& T, i64 owner) {
  if (T.count == 0) return -1;
  py::ssize_t row = std::lower_bound(T.ids, T.ids + T.count, owner) - T.ids;
  if (row > T.count - 1) row = T.count - 1;
  return T.ids[row] == owner ? T.elements[row] : -1;
}

// CutBoundaryTransport.points_ras of one row in row-independent arithmetic, for an owner whose element is ``e``
// (-1: not matched): the affine above, then for a point inside the closed element the trilinear weights
// ((1 * f0) * f1) * f2 in _corner_weights' order and the displacement w0 * c0 + w1 * c1 + ... + w7 * c7 summed left
// to right. Returns whether the row is supported.
inline bool transport_one(const MapTransport& T, i64 e, const double index[3], double out[3]) {
  affine_row(T.affine, index, out);
  if (e < 0) return false;
  double t[3];
  for (int a = 0; a < 3; ++a) {
    t[a] = (index[a] - T.low[3 * e + a]) / T.cpe;
    if (!(t[a] >= 0. && t[a] <= 1.)) return false;
  }
  e = piece_of(T, e, t);
  double w[8];
  for (int c = 0; c < 8; ++c) {
    double v = 1.;
    for (int a = 0; a < 3; ++a) v = v * (((c >> (2 - a)) & 1) ? t[a] : 1. - t[a]);
    w[c] = v;
  }
  const double* C = T.corners + 24 * e;
  for (int d = 0; d < 3; ++d) {
    double acc = w[0] * C[d];
    for (int c = 1; c < 8; ++c) acc = acc + w[c] * C[3 * c + d];
    out[d] = out[d] + acc;
  }
  return true;
}

inline bool finite3(const double m[3]) { return std::isfinite(m[0]) && std::isfinite(m[1]) && std::isfinite(m[2]); }

struct LatticeGeometry {
  int n = 1;
  i64 shape[3] = {1, 1, 1};
  i64 lattice[3] = {1, 1, 1};
  double frame[12] = {0};  // rows of the (3, 4) frame affine
};

// What the map needs of one owner cell: patch membership and element, or (outside the patch) its patch neighbours
// in raster order with their elements.
struct OwnerInfo {
  bool in_patch = false;
  i64 element = -1;
  std::size_t first = 0;  // neighbours [first, first + count) of OwnerTable::neighbours
  int count = 0;
};

struct Neighbour {
  i64 id, element;
  i64 c[3];
};

class OwnerTable {
 public:
  OwnerTable(const LatticeGeometry& G, const MapTransport* T, const i64* patch, py::ssize_t np_)
      : G_(G), T_(T), patch_(patch), np_(np_) {}

  const OwnerInfo& get(i64 own) {
    auto found = slot_.find(own);
    if (found != slot_.end()) return info_[found->second];
    OwnerInfo info;
    info.in_patch = np_ && std::binary_search(patch_, patch_ + np_, own);
    if (info.in_patch) {
      info.element = element_of(*T_, own);
    } else {
      info.first = neighbours.size();
      const i64 sy = G_.shape[1], sz = G_.shape[2];
      const i64 i = own / (sy * sz), j = (own / sz) % sy, k = own % sz;
      for (int di = -1; di <= 1; ++di)
        for (int dj = -1; dj <= 1; ++dj)
          for (int dk = -1; dk <= 1; ++dk) {
            if (!di && !dj && !dk) continue;
            const i64 c[3] = {i + di, j + dj, k + dk};
            if (c[0] < 0 || c[0] >= G_.shape[0] || c[1] < 0 || c[1] >= sy || c[2] < 0 || c[2] >= sz) continue;
            const i64 id = (c[0] * sy + c[1]) * sz + c[2];
            if (!np_ || !std::binary_search(patch_, patch_ + np_, id)) continue;
            neighbours.push_back({id, element_of(*T_, id), {c[0], c[1], c[2]}});
          }
      info.count = static_cast<int>(neighbours.size() - info.first);
    }
    slot_.emplace(own, info_.size());
    info_.push_back(info);
    return info_.back();
  }

  std::vector<Neighbour> neighbours;

 private:
  const LatticeGeometry& G_;
  const MapTransport* T_;
  const i64* patch_;
  py::ssize_t np_;
  std::unordered_map<i64, std::size_t> slot_;
  std::deque<OwnerInfo> info_;
};

// One lattice point (sub-sample lattice coordinates): its voxel coordinates and the owner of its nearest sample.
inline i64 owner_of(const LatticeGeometry& G, const double x[3], double vox[3]) {
  const double nf = static_cast<double>(G.n);
  i64 nearest[3];
  for (int d = 0; d < 3; ++d) {
    vox[d] = (x[d] + .5) / nf - .5;
    const i64 r = static_cast<i64>(std::nearbyint(x[d]));
    nearest[d] = std::min(std::max<i64>(r, 0), G.lattice[d] - 1);
  }
  return ((nearest[0] / G.n) * G.shape[1] + nearest[1] / G.n) * G.shape[2] + nearest[2] / G.n;
}

// The map of one point: the location shift of an owner drawn at another raster cell (``moved`` is that cell or the
// owner itself), the frame affine, then the owner's transport (a patch owner) or, under ``follow``, the displacement
// of its nearest patch neighbour by (g0 * g0 + g1 * g1) + g2 * g2 (the first of equal distances in raster order) at
// the point clamped into that neighbour's box.
inline void map_one(const LatticeGeometry& G, const MapTransport* T, OwnerTable* owners, bool follow, i64 own,
                    const double vox[3], i64 moved, double out[3]) {
  double sh[3] = {vox[0], vox[1], vox[2]};
  if (moved != own) {
    const i64 sy = G.shape[1], sz = G.shape[2];
    sh[0] = vox[0] + static_cast<double>(moved / (sy * sz) - own / (sy * sz));
    sh[1] = vox[1] + static_cast<double>((moved / sz) % sy - (own / sz) % sy);
    sh[2] = vox[2] + static_cast<double>(moved % sz - own % sz);
  }
  affine_row(G.frame, sh, out);
  if (T == nullptr) return;
  const OwnerInfo& info = owners->get(own);
  double m[3];
  if (info.in_patch) {
    if (transport_one(*T, info.element, vox, m) && finite3(m)) out[0] = m[0], out[1] = m[1], out[2] = m[2];
    return;
  }
  if (!follow || !info.count) return;
  double best = std::numeric_limits<double>::infinity();
  const Neighbour* pick = nullptr;
  for (int q = 0; q < info.count; ++q) {
    const Neighbour& nb = owners->neighbours[info.first + q];
    double g[3];
    for (int a = 0; a < 3; ++a) {
      const double v = std::fabs(vox[a] - static_cast<double>(nb.c[a])) - .5;
      g[a] = v > 0. ? v : 0.;
    }
    double dist = g[0] * g[0];
    dist = dist + g[1] * g[1];
    dist = dist + g[2] * g[2];
    if (dist < best) best = dist, pick = &nb;
  }
  double cl[3];
  for (int a = 0; a < 3; ++a) {
    const double lo = static_cast<double>(pick->c[a]) - .5, hi = static_cast<double>(pick->c[a]) + .5;
    double v = vox[a];
    v = v < lo ? lo : v;
    v = v > hi ? hi : v;
    cl[a] = v;
  }
  if (!(transport_one(*T, pick->element, cl, m) && finite3(m))) return;
  double rest[3];
  affine_row(G.frame, cl, rest);
  for (int d = 0; d < 3; ++d) out[d] = out[d] + (m[d] - rest[d]);
}

void read_affine(F64Array a, double out[12], const char* what) {
  auto v = a.unchecked<2>();
  if (v.shape(0) < 3 || v.shape(1) != 4) throw std::invalid_argument(what);
  for (int r = 0; r < 3; ++r)
    for (int c = 0; c < 4; ++c) out[4 * r + c] = v(r, c);
}

// The whole lattice map of a batch (no transport: empty owner_ids and patch). ``loc_keys`` (sorted) and
// ``loc_cells``: owners drawn at another raster cell. ``patch_sorted``: the patch owners, ascending.
F64Array lattice_map(F64Array points, int n, I64Array shape, F64Array frame_affine, I64Array loc_keys,
                     I64Array loc_cells, F64Array transport_affine, I64Array owner_ids, I64Array owner_elements,
                     F64Array element_low, double cells_per_element, F64Array corners, I64Array patch_sorted,
                     bool follow, I64Array split_block_of_row, I64Array split_labels, I64Array split_rows) {
  auto pts = points.unchecked<2>();
  auto sh = shape.unchecked<1>();
  if (pts.shape(1) != 3 || sh.shape(0) != 3 || n < 1) throw std::invalid_argument("lattice_map shapes");
  LatticeGeometry G;
  G.n = n;
  for (int a = 0; a < 3; ++a) G.shape[a] = sh(a), G.lattice[a] = sh(a) * n;
  read_affine(frame_affine, G.frame, "frame affine (3, 4)");
  MapTransport T;
  T.count = owner_ids.shape(0);
  if (owner_elements.shape(0) != T.count || element_low.ndim() != 2 || element_low.shape(1) != 3 ||
      corners.ndim() != 3 || corners.shape(1) != 8 || corners.shape(2) != 3 || corners.shape(0) != element_low.shape(0))
    throw std::invalid_argument("lattice_map transport shapes");
  T.ids = T.count ? owner_ids.data() : nullptr;
  T.elements = T.count ? owner_elements.data() : nullptr;
  T.low = element_low.data();
  T.cpe = cells_per_element;
  T.corners = corners.data();
  read_split(T, element_low.shape(0), split_block_of_row, split_labels, split_rows);
  if (T.count) read_affine(transport_affine, T.affine, "transport affine (3, 4)");
  const py::ssize_t np_ = patch_sorted.shape(0);
  const i64* patch = np_ ? patch_sorted.data() : nullptr;
  const py::ssize_t K = loc_keys.shape(0);
  const i64* keys = K ? loc_keys.data() : nullptr;
  const i64* cells = K ? loc_cells.data() : nullptr;
  const py::ssize_t M = pts.shape(0);
  F64Array world({M, static_cast<py::ssize_t>(3)});
  auto W = world.mutable_unchecked<2>();
  const bool transported = T.count && np_;
  OwnerTable owners(G, &T, patch, np_);
  for (py::ssize_t i = 0; i < M; ++i) {
    const double x[3] = {pts(i, 0), pts(i, 1), pts(i, 2)};
    double vox[3], out[3];
    const i64 own = owner_of(G, x, vox);
    i64 moved = own;
    if (K) {
      py::ssize_t at = std::lower_bound(keys, keys + K, own) - keys;
      if (at > K - 1) at = K - 1;
      if (keys[at] == own) moved = cells[at];
    }
    map_one(G, transported ? &T : nullptr, &owners, follow, own, vox, moved, out);
    W(i, 0) = out[0], W(i, 1) = out[1], W(i, 2) = out[2];
  }
  return world;
}

// The lattice map of one gather (lattice_map's arguments), holding its arrays and the owner table it fills.
class MapContext {
 public:
  MapContext(int n, I64Array shape, F64Array frame_affine, I64Array loc_keys, I64Array loc_cells,
             F64Array transport_affine, I64Array owner_ids, I64Array owner_elements, F64Array element_low,
             double cells_per_element, F64Array corners, I64Array patch_sorted, bool follow,
             I64Array split_block_of_row, I64Array split_labels, I64Array split_rows)
      : keys_(loc_keys), cells_(loc_cells), ids_(owner_ids), elements_(owner_elements), low_(element_low),
        corners_(corners), patch_(patch_sorted), split_block_(split_block_of_row), split_labels_(split_labels),
        split_rows_(split_rows), follow_(follow) {
    auto sh = shape.unchecked<1>();
    if (sh.shape(0) != 3 || n < 1) throw std::invalid_argument("MapContext shape");
    G_.n = n;
    for (int a = 0; a < 3; ++a) G_.shape[a] = sh(a), G_.lattice[a] = sh(a) * n;
    read_affine(frame_affine, G_.frame, "frame affine (3, 4)");
    T_.count = ids_.shape(0);
    if (elements_.shape(0) != T_.count || low_.ndim() != 2 || low_.shape(1) != 3 || corners_.ndim() != 3 ||
        corners_.shape(1) != 8 || corners_.shape(2) != 3 || corners_.shape(0) != low_.shape(0))
      throw std::invalid_argument("MapContext transport shapes");
    T_.ids = T_.count ? ids_.data() : nullptr;
    T_.elements = T_.count ? elements_.data() : nullptr;
    T_.low = low_.data();
    T_.cpe = cells_per_element;
    T_.corners = corners_.data();
    read_split(T_, low_.shape(0), split_block_, split_labels_, split_rows_);
    if (T_.count) read_affine(transport_affine, T_.affine, "transport affine (3, 4)");
    np_ = patch_.shape(0);
    K_ = keys_.shape(0);
    owners_ = std::make_unique<OwnerTable>(G_, &T_, np_ ? patch_.data() : nullptr, np_);
  }

  void map(const double x[3], double out[3]) {
    double vox[3];
    const i64 own = owner_of(G_, x, vox);
    i64 moved = own;
    if (K_) {
      const i64* keys = keys_.data();
      py::ssize_t at = std::lower_bound(keys, keys + K_, own) - keys;
      if (at > K_ - 1) at = K_ - 1;
      if (keys[at] == own) moved = cells_.data()[at];
    }
    map_one(G_, (T_.count && np_) ? &T_ : nullptr, owners_.get(), follow_, own, vox, moved, out);
  }

  bool located() const { return K_ > 0; }
  // The raster cell an owner is drawn at in this gather (itself unless relocated).
  i64 moved_of(i64 own) const {
    if (!K_) return own;
    const i64* keys = keys_.data();
    py::ssize_t at = std::lower_bound(keys, keys + K_, own) - keys;
    if (at > K_ - 1) at = K_ - 1;
    return keys[at] == own ? cells_.data()[at] : own;
  }
  const MapTransport& transport() const { return T_; }
  const LatticeGeometry& geometry() const { return G_; }
  const i64* patch() const { return np_ ? patch_.data() : nullptr; }
  py::ssize_t patch_count() const { return np_; }
  py::ssize_t element_count() const { return low_.shape(0); }
  bool follow() const { return follow_; }

 private:
  I64Array keys_, cells_, ids_, elements_;
  F64Array low_, corners_;
  I64Array patch_;
  I64Array split_block_, split_labels_, split_rows_;
  bool follow_;
  LatticeGeometry G_;
  MapTransport T_;
  py::ssize_t np_ = 0, K_ = 0;
  std::unique_ptr<OwnerTable> owners_;
};

// rf.segment_distance_squared of one point (the same operations in the same order).
inline double segment_distance_squared(const double p[3], const double a[3], const double b[3]) {
  const double d0 = b[0] - a[0], d1 = b[1] - a[1], d2 = b[2] - a[2];
  const double den = (d0 * d0 + d1 * d1) + d2 * d2;
  double x0 = p[0] - a[0], x1 = p[1] - a[1], x2 = p[2] - a[2];
  if (den > 0.) {
    double t = ((x0 * d0 + x1 * d1) + x2 * d2) / den;
    t = t < 0. ? 0. : (t > 1. ? 1. : t);  // np.clip(t, 0, 1): minimum(maximum(t, 0), 1)
    x0 = x0 - t * d0, x1 = x1 - t * d1, x2 = x2 - t * d2;
  }
  return (x0 * x0 + x1 * x1) + x2 * x2;
}

void read3(F64Array v, double out[3]) {
  if (v.size() != 3) throw std::invalid_argument("expected a 3-vector");
  for (int d = 0; d < 3; ++d) out[d] = v.data()[d];
}

// The cube prefilter of a gather: cubes (lower corners) whose mapped centre (corner + 0.5) lies within sqrt(slack2)
// of the segment a-b, in their order.
I64Array select_cubes(I64Array corner0, MapContext& ctx, F64Array a, F64Array b, double slack2) {
  auto c = corner0.unchecked<2>();
  double A[3], B[3];
  read3(a, A), read3(b, B);
  std::vector<py::ssize_t> keep;
  keep.reserve(c.shape(0));
  for (py::ssize_t q = 0; q < c.shape(0); ++q) {
    const double x[3] = {static_cast<double>(c(q, 0)) + .5, static_cast<double>(c(q, 1)) + .5,
                         static_cast<double>(c(q, 2)) + .5};
    double w[3];
    ctx.map(x, w);
    if (segment_distance_squared(w, A, B) <= slack2) keep.push_back(q);
  }
  I64Array out({static_cast<py::ssize_t>(keep.size()), static_cast<py::ssize_t>(3)});
  auto o = out.mutable_unchecked<2>();
  for (size_t r = 0; r < keep.size(); ++r)
    for (int d = 0; d < 3; ++d) o(r, d) = c(keep[r], d);
  return out;
}

// Lattice.polys, the lattice map of every vertex (a padding row maps as its first vertex), the bounds of
// Polytopes.__init__ over the padded rows and the gather's final filter sqrt(d2(centre, a-b)) - radius <= reach, in
// one pass: (owners, bits, vertices (P, W, 3), counts, centres, radii) of the kept polytopes.
py::tuple polys_mapped(const Lattice& lattice, I64Array corner0, I64Array needed_cells, BoolArray labelled,
                       BoolArray kept, I64Array candidates, i64 unlabelled_uncut, MapContext& ctx, F64Array a,
                       F64Array b, double reach, BoolArray vacant = BoolArray()) {
  auto c = corner0.unchecked<2>();
  auto cand = candidates.unchecked<1>();
  double A[3], B[3];
  read3(a, A), read3(b, B);
  Built built = lattice.build(corner0, needed_cells, labelled, kept, unlabelled_uncut, vacant);
  const i64 W = built.width();
  auto chosen = [&](i64 owner) { return std::binary_search(cand.data(0), cand.data(0) + cand.shape(0), owner); };
  std::vector<i64> owner, bit, count;
  std::vector<double> rows, centres, radii;  // rows: W * 3 per kept polytope
  std::unordered_map<i64, std::array<double, 3>> corner_map;  // interior cube corners by raveled lattice index
  const i64 L1 = lattice.lattice_extent(1), L2 = lattice.lattice_extent(2);
  std::vector<double> scratch(static_cast<size_t>(std::max<i64>(W, 1)) * 3);
  auto finish = [&](i64 o, i64 bt, i64 cnt) {
    // Bounds over the padded rows (rows past cnt repeat row 0), then the final filter.
    double centre[3];
    for (int d = 0; d < 3; ++d) {
      double s = scratch[d];
      for (i64 k = 1; k < W; ++k) s = s + scratch[3 * (k < cnt ? k : 0) + d];
      centre[d] = s / static_cast<double>(W);
    }
    double best = 0.;
    for (i64 k = 0; k < W; ++k) {
      const double* v = &scratch[3 * (k < cnt ? k : 0)];
      const double dx = v[0] - centre[0], dy = v[1] - centre[1], dz = v[2] - centre[2];
      const double dist = std::sqrt((dx * dx + dy * dy) + dz * dz);
      if (k == 0) {
        best = dist;
      } else if (!std::isnan(best) && (std::isnan(dist) || dist > best)) {
        best = dist;
      }
    }
    if (!(std::sqrt(segment_distance_squared(centre, A, B)) - best <= reach)) return;
    owner.push_back(o), bit.push_back(bt), count.push_back(cnt);
    for (i64 k = 0; k < W; ++k)
      for (int d = 0; d < 3; ++d) rows.push_back(scratch[3 * (k < cnt ? k : 0) + d]);
    centres.insert(centres.end(), centre, centre + 3);
    radii.push_back(best);
  };
  for (size_t r = 0; r < built.in_owner.size(); ++r) {
    if (!chosen(built.in_owner[r])) continue;
    const py::ssize_t q = static_cast<py::ssize_t>(built.in_corner[r]);
    for (int k = 0; k < 8; ++k) {
      const i64 x = c(q, 0) + kOffsets[k][0], y = c(q, 1) + kOffsets[k][1], z = c(q, 2) + kOffsets[k][2];
      const i64 key = (x * L1 + y) * L2 + z;
      auto found = corner_map.find(key);
      if (found == corner_map.end()) {
        const double p[3] = {static_cast<double>(x), static_cast<double>(y), static_cast<double>(z)};
        std::array<double, 3> w;
        ctx.map(p, w.data());
        found = corner_map.emplace(key, w).first;
      }
      for (int d = 0; d < 3; ++d) scratch[3 * k + d] = found->second[d];
    }
    finish(built.in_owner[r], built.in_bit[r], 8);
  }
  for (const auto& t : built.tets) {
    if (!chosen(t.owner)) continue;
    for (i64 k = 0; k < t.count; ++k) ctx.map(t.vertices[k], &scratch[3 * k]);
    finish(t.owner, t.bit, t.count);
  }
  const py::ssize_t P = static_cast<py::ssize_t>(owner.size());
  I64Array o_owner(P), o_bit(P), o_count(P);
  F64Array o_rows({P, static_cast<py::ssize_t>(std::max<i64>(W, 1)), static_cast<py::ssize_t>(3)});
  F64Array o_centres({P, static_cast<py::ssize_t>(3)}), o_radii(P);
  std::copy(owner.begin(), owner.end(), o_owner.mutable_data());
  std::copy(bit.begin(), bit.end(), o_bit.mutable_data());
  std::copy(count.begin(), count.end(), o_count.mutable_data());
  std::copy(rows.begin(), rows.end(), o_rows.mutable_data());
  std::copy(centres.begin(), centres.end(), o_centres.mutable_data());
  std::copy(radii.begin(), radii.end(), o_radii.mutable_data());
  return py::make_tuple(o_owner, o_bit, o_rows, o_count, o_centres, o_radii);
}

// ---- Resident cube cache (pia-clipped-v3 gathers from cached cubes) ---------------------------------------------
//
// A gather's polytopes are a function of each selected cube's eight corner values (f, g) and of the lattice map of
// its vertices; a vertex's map is a function of its owner cell (one of the cube's eight corner cells) and of that
// owner's transport inputs: patch membership, element contents and, outside the patch, the same of its 26 neighbours.
// The cache keeps per cube the corner values it was built from, its polytopes in lattice coordinates, its mapped
// vertices and mapped centre, and the map stamps of its corner cells. A cell's stamp changes whenever the transport
// inputs of that cell or of a raster neighbour change (``sync``, by bitwise comparison of the transport arrays with the
// last ones seen), and the raster cells its corner owners are drawn at in the gather (owners relocated by deformation),
// so equal corner values, stamps and draw cells mean equal bits. A changed frame or transport affine, cell size or
// follow rule clears the cache.
struct CachedPoly {
  i64 owner, bit;
  int count;
  std::uint32_t first;  // vertex offset into CubeEntry::rest / mapped
};

struct CubeEntry {
  std::int8_t F[8], G[8];
  i64 owner[8], owner_bit[8];  // the corner owners (a carried vacant point's carrier under the label boundary)
  bool built = false, mapped_ok = false, centre_ok = false;
  std::uint8_t kind = 0;
  int width = 0;
  std::vector<CachedPoly> polys;
  std::vector<double> rest, mapped;
  std::uint64_t stamps[8], centre_stamps[8];
  i64 moved[8], centre_moved[8];  // the raster cells the corner owners were drawn at when mapped
  double centre[3];
};

class CubeCache {
 public:
  explicit CubeCache(std::size_t max_cubes) : max_cubes_(max_cubes) {}

  // Bring the cell stamps to the context's transport; returns the number of cells whose stamp changed (-1: cleared).
  i64 sync(const MapContext& ctx) {
    const MapTransport& T = ctx.transport();
    const LatticeGeometry& G = ctx.geometry();
    const py::ssize_t E = ctx.element_count();
    const bool same_split = T.B == split_B_ && T.m == split_m_ && T.P == split_P_ &&
                            (!T.B || (E == static_cast<i64>(split_block_.size()) &&
                             std::equal(split_block_.begin(), split_block_.end(), T.block_of_row) &&
                             std::equal(split_labels_.begin(), split_labels_.end(), T.labels) &&
                             std::equal(split_rows_.begin(), split_rows_.end(), T.piece_rows)));
    const bool same_frame = synced_ && G.n == n_ && std::equal(G.shape, G.shape + 3, shape_) &&
                            std::memcmp(G.frame, frame_, sizeof(frame_)) == 0 && follow_ == ctx.follow() &&
                            (T.count == 0) == ids_.empty() &&
                            (T.count == 0 || (std::memcmp(T.affine, taffine_, sizeof(taffine_)) == 0 && same(T.cpe, cpe_)));
    std::vector<i64> ids(T.ids, T.ids + T.count), elems(T.elements, T.elements + T.count);
    std::vector<double> low(T.low, T.low + 3 * E), corners(T.corners, T.corners + 24 * E);
    std::vector<i64> patch(ctx.patch(), ctx.patch() + ctx.patch_count());
    i64 bumped = 0;
    if (!same_frame || !same_split) {
      clear();
      bumped = -1;
    } else {
      auto element_changed = [&](i64 old, i64 now) {
        return std::memcmp(&low_[3 * old], &low[3 * now], 3 * sizeof(double)) != 0 ||
               std::memcmp(&corners_[24 * old], &corners[24 * now], 24 * sizeof(double)) != 0;
      };
      // Each source in a split block can read any of its pieces, even a piece with no majority source owner.
      std::vector<bool> split_motion(T.B, false);
      for (i64 b = 0; b < T.B; ++b) {
        for (i64 k = 0; k < T.P; ++k) {
          const i64 piece = T.piece_rows[b * T.P + k];
          if (piece >= 0 && element_changed(piece, piece)) {
            split_motion[b] = true;
            break;
          }
        }
      }
      // Owners present in one transport only, or whose element contents differ.
      std::size_t i = 0, j = 0;
      while (i < ids_.size() || j < ids.size()) {
        if (j == ids.size() || (i < ids_.size() && ids_[i] < ids[j])) {
          bumped += bump(ids_[i++], G);
        } else if (i == ids_.size() || ids[j] < ids_[i]) {
          bumped += bump(ids[j++], G);
        } else {
          const i64 eo = elems_[i], en = elems[j];
          const i64 old_block = T.B ? T.block_of_row[eo] : -1;
          const i64 new_block = T.B ? T.block_of_row[en] : -1;
          if (element_changed(eo, en) || (eo != en && (old_block >= 0 || new_block >= 0)) ||
              (new_block >= 0 && split_motion[new_block]))
            bumped += bump(ids[j], G);
          ++i, ++j;
        }
      }
      i = j = 0;
      while (i < patch_.size() || j < patch.size()) {
        if (j == patch.size() || (i < patch_.size() && patch_[i] < patch[j])) {
          bumped += bump(patch_[i++], G);
        } else if (i == patch_.size() || patch[j] < patch_[i]) {
          bumped += bump(patch[j++], G);
        } else {
          ++i, ++j;
        }
      }
    }
    synced_ = true;
    n_ = G.n;
    std::copy(G.shape, G.shape + 3, shape_);
    std::memcpy(frame_, G.frame, sizeof(frame_));
    std::memcpy(taffine_, T.affine, sizeof(taffine_));
    cpe_ = T.cpe;
    follow_ = ctx.follow();
    if (!same_split) {
      split_B_ = T.B;
      split_m_ = T.m;
      split_P_ = T.P;
      if (T.B) {
        split_block_.assign(T.block_of_row, T.block_of_row + E);
        split_labels_.assign(T.labels, T.labels + T.B * T.m * T.m * T.m);
        split_rows_.assign(T.piece_rows, T.piece_rows + T.B * T.P);
      } else {
        split_block_.clear();
        split_labels_.clear();
        split_rows_.clear();
      }
    }
    ids_.swap(ids), elems_.swap(elems), low_.swap(low), corners_.swap(corners), patch_.swap(patch);
    return bumped;
  }

  void clear() {
    cubes_.clear();
    stamp_.clear();
  }

  std::uint64_t stamp(i64 cell) const {
    auto found = stamp_.find(cell);
    return found == stamp_.end() ? 0 : found->second;
  }

  CubeEntry& entry(i64 key) { return cubes_[key]; }

  std::uint64_t built = 0, mapped = 0, reused = 0;  // cubes built, cubes (re)mapped, cubes answered unchanged

  void bound() {
    if (cubes_.size() > max_cubes_) {
      cubes_.clear();
      ++evictions_;
    }
  }

  py::dict sizes() const {
    std::size_t polys = 0, doubles = 0;
    for (const auto& item : cubes_) polys += item.second.polys.size(), doubles += item.second.rest.size() * 2;
    py::dict d;
    d["cubes"] = cubes_.size();
    d["polytopes"] = polys;
    d["stampedCells"] = stamp_.size();
    d["evictions"] = evictions_;
    d["maxCubes"] = max_cubes_;
    d["built"] = built;
    d["mapped"] = mapped;
    d["reused"] = reused;
    d["bytes"] = cubes_.size() * (sizeof(CubeEntry) + 32) + polys * sizeof(CachedPoly) + doubles * sizeof(double) +
                 stamp_.size() * 32;
    return d;
  }

 private:
  static bool same(double x, double y) { return std::memcmp(&x, &y, sizeof(double)) == 0; }

  i64 bump(i64 cell, const LatticeGeometry& G) {
    const i64 sy = G.shape[1], sz = G.shape[2];
    const i64 i = cell / (sy * sz), j = (cell / sz) % sy, k = cell % sz;
    i64 count = 0;
    for (int di = -1; di <= 1; ++di)
      for (int dj = -1; dj <= 1; ++dj)
        for (int dk = -1; dk <= 1; ++dk) {
          const i64 c0 = i + di, c1 = j + dj, c2 = k + dk;
          if (c0 < 0 || c0 >= G.shape[0] || c1 < 0 || c1 >= sy || c2 < 0 || c2 >= sz) continue;
          stamp_[(c0 * sy + c1) * sz + c2] = ++counter_;
          ++count;
        }
    return count;
  }

  std::size_t max_cubes_;
  std::unordered_map<i64, CubeEntry> cubes_;
  std::unordered_map<i64, std::uint64_t> stamp_;
  std::uint64_t counter_ = 0;
  std::size_t evictions_ = 0;
  bool synced_ = false, follow_ = false;
  int n_ = 0;
  i64 shape_[3] = {0, 0, 0};
  double frame_[12] = {0}, taffine_[12] = {0}, cpe_ = 0.;
  std::vector<i64> ids_, elems_, patch_;
  i64 split_B_ = 0, split_m_ = 0, split_P_ = 0;
  std::vector<i64> split_block_, split_labels_, split_rows_;
  std::vector<double> low_, corners_;
};

// Per-call dense tables over the bounding box of a set of cells.
template <typename T>
class CellBox {
 public:
  CellBox(const Lattice& L, i64 lo[3], i64 hi[3], T fill) : sy_(L.extent(1)), sz_(L.extent(2)) {
    for (int a = 0; a < 3; ++a) lo_[a] = lo[a], span_[a] = hi[a] - lo[a] + 1;
    values_.assign(static_cast<size_t>(span_[0] * span_[1] * span_[2]), fill);
  }
  T& at(i64 cell) {
    const i64 i = cell / (sy_ * sz_) - lo_[0], j = (cell / sz_) % sy_ - lo_[1], k = cell % sz_ - lo_[2];
    if (i < 0 || j < 0 || k < 0 || i >= span_[0] || j >= span_[1] || k >= span_[2])
      throw std::out_of_range("cell outside the call's box");
    return values_[static_cast<size_t>((i * span_[1] + j) * span_[2] + k)];
  }

 private:
  i64 sy_, sz_, lo_[3], span_[3];
  std::vector<T> values_;
};

void cube_box(const Lattice& L, py::detail::unchecked_reference<i64, 2>& c, i64 lo[3], i64 hi[3]) {
  for (int a = 0; a < 3; ++a) lo[a] = std::numeric_limits<i64>::max(), hi[a] = std::numeric_limits<i64>::min();
  for (py::ssize_t q = 0; q < c.shape(0); ++q)
    for (int a = 0; a < 3; ++a) {
      lo[a] = std::min(lo[a], c(q, a) / L.n());
      hi[a] = std::max(hi[a], (c(q, a) + 1) / L.n());
    }
}

inline void corner_cells(const Lattice& L, const i64 x0[3], i64 cells[8], i64 bits[8], double X[8][3]) {
  const int n = L.n();
  for (int k = 0; k < 8; ++k) {
    const i64 x = x0[0] + kOffsets[k][0], y = x0[1] + kOffsets[k][1], z = x0[2] + kOffsets[k][2];
    cells[k] = L.cell_at(x, y, z);
    bits[k] = ((x % n) * n + (y % n)) * n + (z % n);
    X[k][0] = static_cast<double>(x), X[k][1] = static_cast<double>(y), X[k][2] = static_cast<double>(z);
  }
}

inline i64 cube_key(const Lattice& L, const i64 x0[3]) {
  return (x0[0] * L.lattice_extent(1) + x0[1]) * L.lattice_extent(2) + x0[2];
}

// select_cubes from cached mapped centres.
I64Array select_cached(const Lattice& L, CubeCache& cache, I64Array corner0, MapContext& ctx, F64Array a, F64Array b,
                       double slack2) {
  auto c = corner0.unchecked<2>();
  double A[3], B[3];
  read3(a, A), read3(b, B);
  std::vector<py::ssize_t> keep;
  keep.reserve(c.shape(0));
  if (c.shape(0)) {
    cache.bound();
    i64 lo[3], hi[3];
    cube_box(L, c, lo, hi);
    CellBox<std::uint64_t> stamps(L, lo, hi, std::numeric_limits<std::uint64_t>::max());
    for (py::ssize_t q = 0; q < c.shape(0); ++q) {
      const i64 x0[3] = {c(q, 0), c(q, 1), c(q, 2)};
      i64 cells[8], bits[8];
      double X[8][3];
      corner_cells(L, x0, cells, bits, X);
      std::uint64_t now[8];
      for (int k = 0; k < 8; ++k) {
        std::uint64_t& s = stamps.at(cells[k]);
        if (s == std::numeric_limits<std::uint64_t>::max()) s = cache.stamp(cells[k]);
        now[k] = s;
      }
      i64 moved[8];
      for (int k = 0; k < 8; ++k) moved[k] = ctx.moved_of(cells[k]);
      CubeEntry& e = cache.entry(cube_key(L, x0));
      if (!e.centre_ok || !std::equal(now, now + 8, e.centre_stamps) || !std::equal(moved, moved + 8, e.centre_moved)) {
        const double x[3] = {X[0][0] + .5, X[0][1] + .5, X[0][2] + .5};
        ctx.map(x, e.centre);
        std::copy(now, now + 8, e.centre_stamps);
        std::copy(moved, moved + 8, e.centre_moved);
        e.centre_ok = true;
      }
      if (segment_distance_squared(e.centre, A, B) <= slack2) keep.push_back(q);
    }
  }
  I64Array out({static_cast<py::ssize_t>(keep.size()), static_cast<py::ssize_t>(3)});
  auto o = out.mutable_unchecked<2>();
  for (size_t r = 0; r < keep.size(); ++r)
    for (int d = 0; d < 3; ++d) o(r, d) = c(keep[r], d);
  return out;
}

// A gather remaps shared lattice corners many times when the patch moves. MapContext maps a point
// independently of its caller, so keep one result per exact integral corner within this call.
class GatherCorners {
 public:
  GatherCorners(int n, const i64 lo[3], const i64 hi[3], bool enabled) {
    if (!enabled) return;
    constexpr i64 limit = 1 << 18;
    i64 total = 1;
    for (int d = 0; d < 3; ++d) {
      origin_[d] = lo[d] * n;
      span_[d] = (hi[d] - lo[d] + 1) * n;
      if (span_[d] <= 0 || span_[d] > limit / total) return;
      total *= span_[d];
    }
    size_ = static_cast<std::size_t>(total);
  }

  void map(MapContext& context, const double point[3], double result[3]) {
    if (!size_) { context.map(point, result); return; }
    i64 relative[3];
    for (int d = 0; d < 3; ++d) {
      // Keep every fractional coordinate and negative zero on the original path.
      const double offset = point[d] - static_cast<double>(origin_[d]);
      if (!(offset >= 0. && offset < span_[d]) || (point[d] == 0. && std::signbit(point[d]))) {
        context.map(point, result);
        return;
      }
      relative[d] = static_cast<i64>(offset);
      if (static_cast<double>(relative[d]) != offset) { context.map(point, result); return; }
    }
    if (points_.empty()) points_.resize(size_);
    auto& entry = points_[(relative[0] * span_[1] + relative[1]) * span_[2] + relative[2]];
    if (!entry.ready) {
      context.map(point, entry.ras);
      entry.ready = true;
    }
    std::copy(entry.ras, entry.ras + 3, result);
  }

 private:
  struct Entry { double ras[3]; bool ready = false; };
  i64 origin_[3], span_[3];
  std::size_t size_ = 0;
  std::vector<Entry> points_;
};

// polys_mapped from cached cubes: (re)build a cube whose corner values changed, (re)map one whose corner stamps
// changed, then assemble, bound and filter exactly as polys_mapped.
py::tuple polys_cached(const Lattice& L, CubeCache& cache, I64Array corner0, I64Array needed_cells,
                       BoolArray labelled, BoolArray kept, I64Array candidates, i64 unlabelled_uncut, MapContext& ctx,
                       F64Array a, F64Array b, double reach, BoolArray vacant = BoolArray(),
                       bool reuse_corners = false) {
  auto c = corner0.unchecked<2>();
  auto need = needed_cells.unchecked<1>();
  auto lab = labelled.unchecked<1>();
  auto keep = kept.unchecked<1>();
  auto cand = candidates.unchecked<1>();
  const py::ssize_t m = need.shape(0), Q = c.shape(0);
  if (lab.shape(0) != m || keep.shape(0) != m) throw std::invalid_argument("needed, labelled and kept differ");
  double A[3], B[3];
  read3(a, A), read3(b, B);
  std::vector<CubeEntry*> entries(Q, nullptr);
  i64 W = 0;
  bool any_interior = false, any_boundary = false;
  i64 boundary_width = 0;
  if (Q) {
    cache.bound();
    i64 lo[3], hi[3];
    cube_box(L, c, lo, hi);
    GatherCorners corners(L.n(), lo, hi, reuse_corners);
    const bool* vac = Lattice::vacant_flags(vacant, m);
    if (vac) {
      // A carrier lies within one cell of its carried point.
      for (int a = 0; a < 3; ++a) lo[a] = std::max<i64>(lo[a] - 1, 0), hi[a] = std::min<i64>(hi[a] + 1, L.extent(a) - 1);
    }
    struct CellInfo {
      CellRows rows;
      std::uint64_t stamp;
      bool present = false;
    };
    CellBox<CellInfo> info(L, lo, hi, CellInfo{});
    for (py::ssize_t r = 0; r < m; ++r) {
      CellInfo& ci = info.at(need(r));
      L.rows_of(need(r), lab(r), keep(r), vac && vac[r], unlabelled_uncut, ci.rows);
      ci.stamp = cache.stamp(need(r));
      ci.present = true;
    }
    auto lookup = [&](i64 cell) -> const CellRows* {
      const CellInfo& ci = info.at(cell);
      return ci.present ? &ci.rows : nullptr;
    };
    CubePolys built;
    for (py::ssize_t q = 0; q < Q; ++q) {
      const i64 x0[3] = {c(q, 0), c(q, 1), c(q, 2)};
      i64 cells[8], bits[8], F[8], G[8], owners[8], owner_bits[8];
      double X[8][3];
      corner_cells(L, x0, cells, bits, X);
      std::uint64_t now[8];
      for (int k = 0; k < 8; ++k) {
        const CellInfo& ci = info.at(cells[k]);
        if (!ci.present) throw std::runtime_error("corner cell not in needed");
        L.point(x0[0] + kOffsets[k][0], x0[1] + kOffsets[k][1], x0[2] + kOffsets[k][2], cells[k], bits[k], ci.rows,
                lookup, F[k], G[k], owners[k], owner_bits[k]);
        now[k] = ci.stamp;
      }
      CubeEntry& e = cache.entry(cube_key(L, x0));
      entries[q] = &e;
      bool same_values = e.built;
      for (int k = 0; k < 8 && same_values; ++k)
        same_values = e.F[k] == F[k] && e.G[k] == G[k] && e.owner[k] == owners[k] && e.owner_bit[k] == owner_bits[k];
      const bool fresh = !same_values;
      if (!same_values) {
        ++cache.built;
        cube_polytopes(F, G, owners, owner_bits, X, built);
        for (int k = 0; k < 8; ++k) {
          e.F[k] = static_cast<std::int8_t>(F[k]), e.G[k] = static_cast<std::int8_t>(G[k]);
          e.owner[k] = owners[k], e.owner_bit[k] = owner_bits[k];
        }
        e.built = true, e.mapped_ok = false;
        e.kind = static_cast<std::uint8_t>(built.kind);
        e.polys.clear(), e.rest.clear(), e.width = 0;
        if (built.kind == 1) {
          e.polys.push_back({built.owner, built.bit, 8, 0});
          for (int k = 0; k < 8; ++k) e.rest.insert(e.rest.end(), X[k], X[k] + 3);
          e.width = 8;
        } else if (built.kind == 2) {
          for (const auto& t : built.tets) {
            e.polys.push_back({t.owner, t.bit, static_cast<int>(t.count), static_cast<std::uint32_t>(e.rest.size() / 3)});
            for (i64 v = 0; v < t.count; ++v) e.rest.insert(e.rest.end(), t.vertices[v], t.vertices[v] + 3);
            e.width = std::max<int>(e.width, static_cast<int>(t.count));
          }
        }
      }
      i64 moved[8];
      for (int k = 0; k < 8; ++k) moved[k] = ctx.moved_of(cells[k]);
      if (e.kind != 0 &&
          (!e.mapped_ok || !std::equal(now, now + 8, e.stamps) || !std::equal(moved, moved + 8, e.moved))) {
        ++cache.mapped;
        e.mapped.resize(e.rest.size());
        for (std::size_t v = 0; v * 3 < e.rest.size(); ++v)
          corners.map(ctx, &e.rest[3 * v], &e.mapped[3 * v]);
        std::copy(now, now + 8, e.stamps);
        std::copy(moved, moved + 8, e.moved);
        e.mapped_ok = true;
      } else if (!fresh) {
        ++cache.reused;
      }
      if (e.kind == 1) any_interior = true;
      if (e.kind == 2) any_boundary = true, boundary_width = std::max<i64>(boundary_width, e.width);
    }
    W = any_interior ? 8 : 0;
    if (any_boundary) W = std::max<i64>(W, boundary_width ? boundary_width : 1);
  }
  auto chosen = [&](i64 owner) { return std::binary_search(cand.data(0), cand.data(0) + cand.shape(0), owner); };
  std::vector<i64> owner, bit, count;
  std::vector<double> rows, centres, radii;
  std::vector<double> scratch(static_cast<size_t>(std::max<i64>(W, 1)) * 3);
  auto emit = [&](const CachedPoly& p, const CubeEntry& e) {
    const i64 cnt = p.count;
    const double* v0 = &e.mapped[3 * p.first];
    for (i64 k = 0; k < cnt; ++k)
      for (int d = 0; d < 3; ++d) scratch[3 * k + d] = v0[3 * k + d];
    double centre[3];
    for (int d = 0; d < 3; ++d) {
      double s = scratch[d];
      for (i64 k = 1; k < W; ++k) s = s + scratch[3 * (k < cnt ? k : 0) + d];
      centre[d] = s / static_cast<double>(W);
    }
    double best = 0.;
    for (i64 k = 0; k < W; ++k) {
      const double* v = &scratch[3 * (k < cnt ? k : 0)];
      const double dx = v[0] - centre[0], dy = v[1] - centre[1], dz = v[2] - centre[2];
      const double dist = std::sqrt((dx * dx + dy * dy) + dz * dz);
      if (k == 0) {
        best = dist;
      } else if (!std::isnan(best) && (std::isnan(dist) || dist > best)) {
        best = dist;
      }
    }
    if (!(std::sqrt(segment_distance_squared(centre, A, B)) - best <= reach)) return;
    owner.push_back(p.owner), bit.push_back(p.bit), count.push_back(cnt);
    for (i64 k = 0; k < W; ++k)
      for (int d = 0; d < 3; ++d) rows.push_back(scratch[3 * (k < cnt ? k : 0) + d]);
    centres.insert(centres.end(), centre, centre + 3);
    radii.push_back(best);
  };
  for (py::ssize_t q = 0; q < Q; ++q)
    if (entries[q]->kind == 1 && chosen(entries[q]->polys[0].owner)) emit(entries[q]->polys[0], *entries[q]);
  for (py::ssize_t q = 0; q < Q; ++q)
    if (entries[q]->kind == 2)
      for (const auto& p : entries[q]->polys)
        if (chosen(p.owner)) emit(p, *entries[q]);
  const py::ssize_t P = static_cast<py::ssize_t>(owner.size());
  I64Array o_owner(P), o_bit(P), o_count(P);
  F64Array o_rows({P, static_cast<py::ssize_t>(std::max<i64>(W, 1)), static_cast<py::ssize_t>(3)});
  F64Array o_centres({P, static_cast<py::ssize_t>(3)}), o_radii(P);
  std::copy(owner.begin(), owner.end(), o_owner.mutable_data());
  std::copy(bit.begin(), bit.end(), o_bit.mutable_data());
  std::copy(count.begin(), count.end(), o_count.mutable_data());
  std::copy(rows.begin(), rows.end(), o_rows.mutable_data());
  std::copy(centres.begin(), centres.end(), o_centres.mutable_data());
  std::copy(radii.begin(), radii.end(), o_radii.mutable_data());
  return py::make_tuple(o_owner, o_bit, o_rows, o_count, o_centres, o_radii);
}

}  // namespace

PYBIND11_MODULE(_material_cpp, m) {
  m.doc() = "Native polytope builder of the pia-clipped-v3 material lattice (surgical_material_native).";
  py::class_<FieldColumn>(m, "_FieldColumn", py::buffer_protocol()).def_buffer(&FieldColumn::view);
  py::class_<FieldStore, std::shared_ptr<FieldStore>>(m, "FieldStore")
      .def(py::init<int, i64>())
      .def_static("byte_counts", &FieldStore::byte_counts)
      .def("fork", &FieldStore::fork)
      .def_property_readonly("serial", &FieldStore::serial)
      .def_property_readonly("stamp", &FieldStore::stamp)
      .def_property_readonly("n", &FieldStore::n)
      .def_property_readonly("limit", &FieldStore::limit)
      .def("column", &FieldStore::column)
      .def("size", &FieldStore::size)
      .def("keys", &FieldStore::keys)
      .def("has", &FieldStore::has)
      .def("row", &FieldStore::row)
      .def("record", &FieldStore::record)
      .def("put", &FieldStore::put, py::arg("kind"), py::arg("cell"), py::arg("values").noconvert())
      .def("put_front", &FieldStore::put_front, py::arg("sources").noconvert(), py::arg("values").noconvert())
      .def("put_masks", &FieldStore::put_masks, py::arg("sources").noconvert(), py::arg("masks").noconvert())
      .def("drop", &FieldStore::drop)
      .def("gather", &FieldStore::gather, py::arg("sources").noconvert(), py::arg("masks"), py::arg("uncut"));
  py::class_<Lattice>(m, "Lattice")
      .def(py::init<int, i64, i64, i64>())
      .def_property_readonly("count", &Lattice::count)
      .def_property_readonly("shape", &Lattice::shape)
      .def("sizes", &Lattice::sizes)
      .def("bind_field", &Lattice::bind_field)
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
      .def("polys_v", &Lattice::polys_v, py::arg("corner0"), py::arg("needed_cells"), py::arg("labelled"),
           py::arg("kept"), py::arg("candidates"), py::arg("unlabelled_uncut"), py::arg("vacant"))
      .def("vacant_missing", &Lattice::vacant_missing)
      .def("vacant_put", &Lattice::vacant_put)
      .def("vacant_none", &Lattice::vacant_none)
      .def("vacant_row", &Lattice::vacant_row)
      .def("shift", &Lattice::shift)
      .def("polys_mapped", &polys_mapped, py::arg("corner0"), py::arg("needed_cells"), py::arg("labelled"),
           py::arg("kept"), py::arg("candidates"), py::arg("unlabelled_uncut"), py::arg("context"), py::arg("a"),
           py::arg("b"), py::arg("reach"), py::arg("vacant") = BoolArray());
  py::class_<MapContext>(m, "MapContext")
      .def(py::init<int, I64Array, F64Array, I64Array, I64Array, F64Array, I64Array, I64Array, F64Array, double,
                    F64Array, I64Array, bool, I64Array, I64Array, I64Array>(),
           py::arg("n"), py::arg("shape"), py::arg("frame_affine"), py::arg("loc_keys"), py::arg("loc_cells"),
           py::arg("transport_affine"), py::arg("owner_ids"), py::arg("owner_elements"), py::arg("element_low"),
           py::arg("cells_per_element"), py::arg("corners"), py::arg("patch_sorted"), py::arg("follow"),
           py::arg("split_block_of_row") = I64Array(0),
           py::arg("split_labels") = I64Array(py::array::ShapeContainer{0, 0, 0, 0}),
           py::arg("split_rows") = I64Array(py::array::ShapeContainer{0, 0}));
  py::class_<CubeCache>(m, "CubeCache")
      .def(py::init<std::size_t>(), py::arg("max_cubes"))
      .def("sync", &CubeCache::sync, py::arg("context"))
      .def("clear", &CubeCache::clear)
      .def("sizes", &CubeCache::sizes)
      .def("select",
           [](CubeCache& self, const Lattice& lattice, I64Array corner0, MapContext& ctx, F64Array a, F64Array b,
              double slack2) { return select_cached(lattice, self, corner0, ctx, a, b, slack2); },
           py::arg("lattice"), py::arg("corner0"), py::arg("context"), py::arg("a"),
           py::arg("b"), py::arg("slack2"))
      .def("polys",
           [](CubeCache& self, const Lattice& lattice, I64Array corner0, I64Array needed, BoolArray labelled,
              BoolArray kept, I64Array candidates, i64 unlabelled_uncut, MapContext& ctx, F64Array a, F64Array b,
              double reach, bool reuse_corners) {
             return polys_cached(lattice, self, corner0, needed, labelled, kept, candidates, unlabelled_uncut, ctx, a,
                                 b, reach, BoolArray(), reuse_corners);
           },
           py::arg("lattice"), py::arg("corner0"), py::arg("needed_cells"),
           py::arg("labelled"), py::arg("kept"), py::arg("candidates"), py::arg("unlabelled_uncut"), py::arg("context"),
           py::arg("a"), py::arg("b"), py::arg("reach"), py::arg("reuse_corners") = false)
      .def("polys_v",
           [](CubeCache& self, const Lattice& lattice, I64Array corner0, I64Array needed, BoolArray labelled,
              BoolArray kept, I64Array candidates, i64 unlabelled_uncut, MapContext& ctx, F64Array a, F64Array b,
              double reach, BoolArray vacant, bool reuse_corners) {
             return polys_cached(lattice, self, corner0, needed, labelled, kept, candidates, unlabelled_uncut, ctx, a,
                                 b, reach, vacant, reuse_corners);
           },
           py::arg("lattice"), py::arg("corner0"), py::arg("needed_cells"),
           py::arg("labelled"), py::arg("kept"), py::arg("candidates"), py::arg("unlabelled_uncut"), py::arg("context"),
           py::arg("a"), py::arg("b"), py::arg("reach"), py::arg("vacant"), py::arg("reuse_corners") = false);
  m.attr("cube_corner_reuse") = true;
  m.def("select_cubes", &select_cubes, py::arg("corner0"), py::arg("context"), py::arg("a"), py::arg("b"),
        py::arg("slack2"));
  m.def("label_stencil", []() {
    I64Array out({static_cast<py::ssize_t>(kStencilSize), static_cast<py::ssize_t>(3)});
    auto o = out.mutable_unchecked<2>();
    for (int i = 0; i < kStencilSize; ++i)
      for (int d = 0; d < 3; ++d) o(i, d) = kStencil[i][d];
    return out;
  });
  m.def("bounds", &bounds);
  m.def("contract", &contract);
  m.def("transport_rows", &transport_rows, py::arg("owner_ids"), py::arg("owner_elements"), py::arg("element_low"),
        py::arg("cells_per_element"), py::arg("corners"), py::arg("owners"), py::arg("index"),
        py::arg("split_block_of_row") = I64Array(0),
        py::arg("split_labels") = I64Array(py::array::ShapeContainer{0, 0, 0, 0}),
        py::arg("split_rows") = I64Array(py::array::ShapeContainer{0, 0}));
  m.def("sumsq3", &sumsq3);
  m.def("neighbour_follow", &neighbour_follow, py::arg("shape"), py::arg("patch_sorted"), py::arg("owner"),
        py::arg("voxel"));
  m.def("lattice_map", &lattice_map, py::arg("points"), py::arg("n"), py::arg("shape"), py::arg("frame_affine"),
        py::arg("loc_keys"), py::arg("loc_cells"), py::arg("transport_affine"), py::arg("owner_ids"),
        py::arg("owner_elements"), py::arg("element_low"), py::arg("cells_per_element"), py::arg("corners"),
        py::arg("patch_sorted"), py::arg("follow"), py::arg("split_block_of_row") = I64Array(0),
        py::arg("split_labels") = I64Array(py::array::ShapeContainer{0, 0, 0, 0}),
        py::arg("split_rows") = I64Array(py::array::ShapeContainer{0, 0}));
}
