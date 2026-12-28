// Native world tick of stepping revision 2 (optional ``resectionlab._world_cpp``).
//
// The field laws of ``surgical_effects.tick_fields`` after the sources loop:
// relocation of liquid out of material (``_relocate_keys``), overflow
// (``_overflow_reference``) and posture relaxation
// (``surgical_position._relax_fluid_reference``), over the resident arrays of
// ``surgical_world_state``. Every expression, comparison and accumulation is
// the Python reference's, in the same order and in binary64 (built with
// ``-O3 -fno-fast-math -ffp-contract=off``). Dicts are modelled as insertion
// ordered entry lists: a new key appends, a pop removes, an update keeps its
// position, exactly as CPython's dict. The caller rebuilds the JSON dicts from
// the returned order.
#include <pybind11/numpy.h>
#include <pybind11/pybind11.h>

#include <algorithm>
#include <cmath>
#include <cstdint>
#include <limits>
#include <queue>
#include <unordered_map>
#include <unordered_set>
#include <vector>

namespace py = pybind11;

namespace {

struct OrderedField {
    struct Entry { std::int64_t cell; double value; bool alive; };
    std::vector<Entry> entries;
    std::unordered_map<std::int64_t, std::size_t> index;

    void load(const std::int64_t* cells, const double* values, std::size_t n) {
        entries.reserve(n + 64); index.reserve(2 * n + 64);
        for (std::size_t i = 0; i < n; ++i) { entries.push_back({cells[i], values[i], true}); index[cells[i]] = i; }
    }
    bool has(std::int64_t cell) const { return index.count(cell) != 0; }
    double get(std::int64_t cell, double fallback) const {
        auto it = index.find(cell); return it == index.end() ? fallback : entries[it->second].value;
    }
    double& at(std::int64_t cell) { return entries[index.at(cell)].value; }
    void set(std::int64_t cell, double value) {
        auto it = index.find(cell);
        if (it != index.end()) { entries[it->second].value = value; return; }
        index[cell] = entries.size(); entries.push_back({cell, value, true});
    }
    double pop(std::int64_t cell) {
        auto it = index.find(cell);
        double value = entries[it->second].value;
        entries[it->second].alive = false; index.erase(it);
        return value;
    }
    std::vector<std::int64_t> keys() const {
        std::vector<std::int64_t> result; result.reserve(index.size());
        for (const auto& e : entries) if (e.alive) result.push_back(e.cell);
        return result;
    }
    py::tuple result() const {
        std::size_t n = 0; for (const auto& e : entries) n += e.alive;
        py::array_t<std::int64_t> cells(static_cast<py::ssize_t>(n));
        py::array_t<double> values(static_cast<py::ssize_t>(n));
        auto* c = cells.mutable_data(); auto* v = values.mutable_data();
        std::size_t i = 0;
        for (const auto& e : entries) if (e.alive) { c[i] = e.cell; v[i] = e.value; ++i; }
        return py::make_tuple(cells, values);
    }
};

// Python's ``max(0., x)`` and ``min(a, b)`` (the first argument unless the second is smaller/larger).
inline double py_max0(double x) { return x > 0. ? x : 0.; }
inline double py_min(double a, double b) { return b < a ? b : a; }

struct Grid {
    std::int64_t X, Y, Z, sx, sy, size;
    int neighbors(std::int64_t cell, std::int64_t out[6], bool inside[6]) const {
        std::int64_t i = cell / sx, rest = cell % sx, j = rest / sy, k = rest % sy;
        inside[0] = i > 0; out[0] = cell - sx; inside[1] = i < X - 1; out[1] = cell + sx;
        inside[2] = j > 0; out[2] = cell - sy; inside[3] = j < Y - 1; out[3] = cell + sy;
        inside[4] = k > 0; out[4] = cell - 1; inside[5] = k < Z - 1; out[5] = cell + 1;
        return 6;
    }
    bool boundary(std::int64_t cell) const {
        std::int64_t i = cell / sx, rest = cell % sx, j = rest / sy, k = rest % sy;
        return i == 0 || j == 0 || k == 0 || i == X - 1 || j == Y - 1 || k == Z - 1;
    }
};

struct Occupancy {
    std::uint32_t* memo; std::uint32_t tag; py::object lookup;
    std::size_t misses = 0;
    bool occupied(std::int64_t cell) {
        std::uint32_t entry = memo[cell];
        if ((entry >> 1) == tag) return entry & 1u;
        ++misses;
        bool value = py::cast<std::int64_t>(lookup(py::int_(cell))) != 0;
        memo[cell] = (tag << 1) | static_cast<std::uint32_t>(value);
        return value;
    }
};

template <class T> const T* buffer(const py::array& a, py::ssize_t n) {
    if (!a.dtype().is(py::dtype::of<T>()) || !(a.flags() & py::array::c_style) || a.ndim() != 1 || (n >= 0 && a.shape(0) != n))
        throw py::value_error("world tick buffers require exact one-dimensional contiguous arrays");
    return static_cast<const T*>(a.data());
}

py::tuple field_laws(const py::array& fluid_cells, const py::array& fluid_values,
                     const py::array& debris_cells, const py::array& debris_values,
                     std::int64_t X, std::int64_t Y, std::int64_t Z,
                     py::array memo, std::uint32_t tag, py::object lookup,
                     double capacity, double fluid_escaped, double debris_escaped,
                     bool relax, double relax_capacity, double fraction,
                     const py::array& directions, const py::array& allowed, std::int64_t max_cells) {
    const auto n = fluid_cells.shape(0), m = debris_cells.shape(0);
    Grid grid{X, Y, Z, Y * Z, Z, X * Y * Z};
    if (!memo.dtype().is(py::dtype::of<std::uint32_t>()) || !(memo.flags() & py::array::c_style) ||
        !memo.writeable() || memo.ndim() != 1 || memo.shape(0) != grid.size)
        throw py::value_error("world tick occupancy memo must be a writable uint32 raster of the grid");
    OrderedField fluid, debris;
    fluid.load(buffer<std::int64_t>(fluid_cells, -1), buffer<double>(fluid_values, n), static_cast<std::size_t>(n));
    debris.load(buffer<std::int64_t>(debris_cells, -1), buffer<double>(debris_values, m), static_cast<std::size_t>(m));
    const double* direction = buffer<double>(directions, 6);
    const bool* permitted = buffer<bool>(allowed, 6);
    Occupancy occupancy{static_cast<std::uint32_t*>(memo.mutable_data()), tag, lookup};
    bool fluid_escape_written = false, debris_escape_written = false;
    std::int64_t around[6]; bool inside[6];

    // _relocate_keys: the key snapshot in insertion order.
    for (std::int64_t cell : fluid.keys()) {
        if (!occupancy.occupied(cell)) continue;
        std::int64_t destination = -1;  // _free_outlet: the cell itself is occupied here.
        grid.neighbors(cell, around, inside);
        for (int d = 0; d < 6; ++d)
            if (inside[d] && !occupancy.occupied(around[d])) { destination = around[d]; break; }
        double amount = fluid.pop(cell);
        if (destination < 0) { fluid_escaped += amount; fluid_escape_written = true; }
        else fluid.set(destination, fluid.get(destination, 0.) + amount);
    }

    // _overflow_reference: the key snapshot in ascending cell order.
    {
        std::vector<std::int64_t> order = fluid.keys();
        std::sort(order.begin(), order.end());
        for (std::int64_t cell : order) {
            double excess = py_max0(fluid.get(cell, 0.) - capacity);
            if (!(excess != 0.)) continue;
            grid.neighbors(cell, around, inside);
            for (int d = 0; d < 6; ++d) {
                if (!inside[d]) continue;
                if (!(excess != 0.)) break;
                std::int64_t neighbor = around[d];
                if (occupancy.occupied(neighbor)) continue;
                double transfer = py_min(excess, py_max0(capacity - fluid.get(neighbor, 0.)));
                if (transfer != 0.) {
                    double sediment = debris.get(cell, 0.) * py_min(1., transfer / fluid.at(cell));
                    if (sediment != 0.) {
                        debris.at(cell) -= sediment;
                        debris.set(neighbor, debris.get(neighbor, 0.) + sediment);
                    }
                    fluid.set(neighbor, fluid.get(neighbor, 0.) + transfer);
                    fluid.at(cell) -= transfer; excess -= transfer;
                }
            }
            if (excess != 0. && grid.boundary(cell)) {
                double sediment = debris.get(cell, 0.) * py_min(1., excess / fluid.at(cell));
                if (sediment != 0.) {
                    debris.at(cell) -= sediment;
                    debris_escaped += sediment; debris_escape_written = true;
                }
                fluid.at(cell) -= excess; fluid_escaped += excess; fluid_escape_written = true;
            }
        }
    }

    // _relax_fluid_reference: the first max_cells wet cells in ascending order.
    if (relax) {
        std::unordered_map<std::int64_t, double> initial;
        std::vector<std::int64_t> order;
        for (const auto& e : fluid.entries)
            if (e.alive && e.value > 0) { initial[e.cell] = e.value; order.push_back(e.cell); }
        std::sort(order.begin(), order.end());
        if (static_cast<std::int64_t>(order.size()) > max_cells) order.resize(static_cast<std::size_t>(max_cells));
        std::unordered_map<std::int64_t, double> outgoing, incoming, sediment_out, sediment_in;
        auto get = [](const std::unordered_map<std::int64_t, double>& map, std::int64_t cell) {
            auto it = map.find(cell); return it == map.end() ? 0. : it->second;
        };
        struct Choice { double direction; std::int64_t cell; };
        std::vector<Choice> choices;
        for (std::int64_t c : order) {
            const double start = initial[c];
            if (start <= 0 || occupancy.occupied(c)) continue;
            choices.clear();
            grid.neighbors(c, around, inside);
            for (int d = 0; d < 6; ++d) {
                if (!inside[d]) continue;
                if (occupancy.occupied(around[d])) continue;
                if (permitted[d]) choices.push_back({direction[d], around[d]});
            }
            std::sort(choices.begin(), choices.end(), [](const Choice& a, const Choice& b) {
                return a.direction < b.direction || (a.direction == b.direction && a.cell < b.cell);
            });
            for (const auto& choice : choices) {
                const std::int64_t target = choice.cell;
                double available = start * fraction - get(outgoing, c);
                double room = relax_capacity - get(initial, target) - get(incoming, target);
                double amount = py_min(available, py_max0(room));
                if (amount <= 0) continue;
                outgoing[c] = get(outgoing, c) + amount; incoming[target] = get(incoming, target) + amount;
                double sediment = debris.get(c, 0.) * amount / start;
                sediment_out[c] = get(sediment_out, c) + sediment; sediment_in[target] = get(sediment_in, target) + sediment;
            }
        }
        std::vector<std::int64_t> changed;
        for (const auto& item : outgoing) changed.push_back(item.first);
        for (const auto& item : incoming) if (!outgoing.count(item.first)) changed.push_back(item.first);
        std::sort(changed.begin(), changed.end());
        for (int pass = 0; pass < 2; ++pass) {
            OrderedField& field = pass ? debris : fluid;
            const auto& out = pass ? sediment_out : outgoing;
            const auto& in = pass ? sediment_in : incoming;
            for (std::int64_t c : changed) {
                double amount = py_max0(field.get(c, 0.) - get(out, c) + get(in, c));
                if (amount != 0.) field.set(c, amount);
                else if (field.has(c)) field.pop(c);
            }
        }
    }
    return py::make_tuple(fluid.result(), debris.result(), fluid_escaped, fluid_escape_written,
                          debris_escaped, debris_escape_written, occupancy.misses);
}

// The revision-2 hydrostatic priority flood. Heap ties use the source cell ID.
// Both the flood and its downhill outlet probe contribute to the occupancy
// dependency set used by Python to validate reuse across changes in the wall.
py::tuple priority_flood(const py::array& zi, const py::array& zj, const py::array& zk,
                        double h0, double half, std::int64_t seed, std::int64_t target,
                        int flood_limit, int descent_limit, double eps, const py::array& memo,
                        std::uint32_t tag, const py::array& blocked, py::function free_on_miss) {
    using Cell = std::int64_t;
    using Entry = std::pair<double, Cell>;
    const auto* hi = buffer<double>(zi, -1);
    const auto* hj = buffer<double>(zj, -1);
    const auto* hk = buffer<double>(zk, -1);
    const auto* entries = buffer<std::uint32_t>(memo, -1);
    const auto* obstacles = buffer<Cell>(blocked, -1);
    const Cell X = zi.size(), Y = zj.size(), Z = zk.size();
    if (X <= 0 || Y <= 0 || Z <= 0 || memo.size() / X / Y != Z ||
        memo.size() % X != 0 || (memo.size() / X) % Y != 0 ||
        seed < 0 || seed >= memo.size() || target < 1 || flood_limit < 1 || descent_limit < 1)
        throw py::value_error("invalid hydrostatic flood domain");
    const Grid grid{X, Y, Z, Y * Z, Z, memo.size()};
    auto height = [&](Cell cell) {
        return ((hi[cell / grid.sx] + hj[(cell % grid.sx) / Z]) + hk[cell % Z]) + h0;
    };
    std::unordered_set<Cell> inspected{seed};
    auto free_at = [&](Cell cell) {
        inspected.insert(cell);
        const auto entry = entries[cell];
        if ((entry >> 1) != tag) return free_on_miss(cell).cast<bool>();
        return !(entry & 1) && !std::binary_search(obstacles, obstacles + blocked.size(), cell);
    };
    const Cell offsets[] = {-grid.sx, grid.sx, -Z, Z, -1, 1};
    auto drains_off_grid = [&](Cell cell) {
        double z = height(cell);
        for (int i = 0; i < descent_limit; ++i) {
            if (grid.boundary(cell)) return true;
            Entry best{};
            bool found = false;
            for (Cell offset : offsets) {
                const Cell n = cell + offset;
                const double h = height(n);
                if ((h < z - eps || (h <= z + eps && n < cell)) && free_at(n)) {
                    const Entry next{h,n};
                    if (!found || next < best) { best = next; found = true; }
                }
            }
            if (!found) return false;
            z = best.first;
            cell = best.second;
        }
        return true;
    };
    std::priority_queue<Entry, std::vector<Entry>, std::greater<Entry>> heap;
    heap.emplace(height(seed), seed);
    std::unordered_set<Cell> seen{seed};
    std::unordered_set<double> checked;
    std::vector<Cell> cells;
    std::vector<double> zs, theta;
    double running = -std::numeric_limits<double>::infinity();
    const char* end = "closed";
    double end_level = std::numeric_limits<double>::infinity();
    while (!heap.empty()) {
        const auto [z, cell] = heap.top();
        if (static_cast<Cell>(cells.size()) >= target && z > running + eps) {
            end = "valid"; end_level = z - half; break;
        }
        if (static_cast<Cell>(cells.size()) >= flood_limit) {
            end = "outlet"; end_level = running - half; break;
        }
        heap.pop();
        if (z > running) running = z;
        else if (z < running - eps && checked.insert(running).second && drains_off_grid(cell)) {
            end = "outlet"; end_level = running - half; break;
        }
        if (grid.boundary(cell)) { end = "outlet"; end_level = running - half; break; }
        cells.push_back(cell); zs.push_back(z); theta.push_back(running - half);
        for (Cell offset : offsets) {
            const Cell n = cell + offset;
            if (seen.insert(n).second && free_at(n)) heap.emplace(height(n), n);
        }
    }
    std::vector<Cell> dependency(inspected.begin(), inspected.end());
    std::sort(dependency.begin(), dependency.end());
    return py::make_tuple(py::array_t<Cell>(cells.size(), cells.data()),
                          py::array_t<double>(zs.size(), zs.data()), py::array_t<double>(theta.size(), theta.data()),
                          end, end_level, py::array_t<Cell>(dependency.size(), dependency.data()));
}

// Fluid law revision 4 (surgical_fluid_container): the priority flood over the
// container, the open space of the material field. As ``_flood`` with the
// container lookup: a cell is free when its raster cell is free (and outside
// every displacing object) or when it is a partly carved cell with open
// sub-samples (outside every displacing object); its key height is its open
// bottom plus half a cell (``ContainerLookup.key_height``); a face is crossed
// only where the open sub-samples of both sides meet (``ContainerLookup.link``,
// face words of n*n bits, directions -i +i -j +j -k +k). Partial cells are the
// sorted ``partial_cells`` with their ``lifts`` and six face ``words`` each; on
// the pia-clipped boundary a cell that is neither free in the raster nor listed
// is asked of ``extend_on_miss`` (None, or (lift, w0..w5)), exactly where the
// Python lookup extends lazily. Same heap order, ties, checks and binary64
// sums as the Python reference.
py::tuple priority_flood_container(const py::array& zi, const py::array& zj, const py::array& zk,
                                  double h0, double half, std::int64_t seed, std::int64_t target,
                                  int flood_limit, int descent_limit, double eps, const py::array& memo,
                                  std::uint32_t tag, const py::array& blocked, py::function free_on_miss,
                                  const py::array& partial_cells, const py::array& lifts, const py::array& words,
                                  std::uint64_t full, py::object extend_on_miss) {
    using Cell = std::int64_t;
    using Entry = std::pair<double, Cell>;
    const auto* hi = buffer<double>(zi, -1);
    const auto* hj = buffer<double>(zj, -1);
    const auto* hk = buffer<double>(zk, -1);
    const auto* entries = buffer<std::uint32_t>(memo, -1);
    const auto* obstacles = buffer<Cell>(blocked, -1);
    const auto* listed = buffer<Cell>(partial_cells, -1);
    const py::ssize_t count = partial_cells.size();
    const auto* lift_of = buffer<double>(lifts, count);
    const auto* word_of = buffer<std::uint64_t>(words, 6 * count);
    const Cell X = zi.size(), Y = zj.size(), Z = zk.size();
    if (X <= 0 || Y <= 0 || Z <= 0 || memo.size() / X / Y != Z ||
        memo.size() % X != 0 || (memo.size() / X) % Y != 0 ||
        seed < 0 || seed >= memo.size() || target < 1 || flood_limit < 1 || descent_limit < 1 || full == 0)
        throw py::value_error("invalid container flood domain");
    const bool pia = !extend_on_miss.is_none();
    const Grid grid{X, Y, Z, Y * Z, Z, memo.size()};
    auto cell_height = [&](Cell cell) {
        return ((hi[cell / grid.sx] + hj[(cell % grid.sx) / Z]) + hk[cell % Z]) + h0;
    };
    // Raster free and outside every displacing object (FreeLookup.scalar).
    auto raster_free = [&](Cell cell) {
        const auto entry = entries[cell];
        if ((entry >> 1) != tag) return free_on_miss(cell).cast<bool>();
        return !(entry & 1) && !std::binary_search(obstacles, obstacles + blocked.size(), cell);
    };
    auto is_blocked = [&](Cell cell) { return std::binary_search(obstacles, obstacles + blocked.size(), cell); };
    struct Extra { bool partial; double lift; std::uint64_t w[6]; };
    std::unordered_map<Cell, Extra> extended;
    // The partial entry of ``cell``: listed, or (pia only, ``extend``) asked once of the Python lookup.
    auto partial_of = [&](Cell cell, bool extend, double& lift, const std::uint64_t*& face) {
        const Cell* at = std::lower_bound(listed, listed + count, cell);
        if (at != listed + count && *at == cell) {
            const auto row = at - listed;
            lift = lift_of[row]; face = word_of + 6 * row;
            return true;
        }
        if (!pia) return false;
        auto it = extended.find(cell);
        if (it == extended.end()) {
            if (!extend) return false;
            Extra extra{false, 0., {0, 0, 0, 0, 0, 0}};
            py::object found = extend_on_miss(cell);
            if (!found.is_none()) {
                auto row = found.cast<py::tuple>();
                extra.partial = true;
                extra.lift = row[0].cast<double>();
                for (int q = 0; q < 6; ++q) extra.w[q] = row[q + 1].cast<std::uint64_t>();
            }
            it = extended.emplace(cell, extra).first;
        }
        if (!it->second.partial) return false;
        lift = it->second.lift; face = it->second.w;
        return true;
    };
    std::unordered_set<Cell> inspected{seed};
    auto free_at = [&](Cell cell) {
        inspected.insert(cell);
        if (raster_free(cell)) return true;
        double lift; const std::uint64_t* face;
        return partial_of(cell, true, lift, face) && !is_blocked(cell);
    };
    auto height = [&](Cell cell) {
        const double z = cell_height(cell);
        if (raster_free(cell)) return z;
        double lift; const std::uint64_t* face;
        return partial_of(cell, true, lift, face) ? z + lift : z;
    };
    auto link = [&](Cell c, Cell m) {
        double lift; const std::uint64_t* a = nullptr; const std::uint64_t* b = nullptr;
        const bool pc = partial_of(c, false, lift, a), pm = partial_of(m, false, lift, b);
        if (!pc && !pm) return true;
        const Cell d = m - c;
        const Cell ad = d < 0 ? -d : d;
        const int axis = ad == grid.sx ? 0 : ad == Z ? 1 : 2;
        const int toward = 2 * axis + (d > 0 ? 1 : 0), back = 2 * axis + (d > 0 ? 0 : 1);
        const std::uint64_t own = pc ? a[toward] : full, other = pm ? b[back] : full;
        return (own & other) != 0;
    };
    const Cell offsets[] = {-grid.sx, grid.sx, -Z, Z, -1, 1};
    auto drains_off_grid = [&](Cell cell) {
        double z = height(cell);
        for (int i = 0; i < descent_limit; ++i) {
            if (grid.boundary(cell)) return true;
            Entry best{};
            bool found = false;
            for (Cell offset : offsets) {
                const Cell n = cell + offset;
                const double h = height(n);
                if ((h < z - eps || (h <= z + eps && n < cell)) && free_at(n)) {
                    const Entry next{h, n};
                    if ((!found || next < best) && link(cell, n)) { best = next; found = true; }
                }
            }
            if (!found) return false;
            z = best.first;
            cell = best.second;
        }
        return true;
    };
    std::priority_queue<Entry, std::vector<Entry>, std::greater<Entry>> heap;
    heap.emplace(height(seed), seed);
    std::unordered_set<Cell> seen{seed};
    std::unordered_set<double> checked;
    std::vector<Cell> cells;
    std::vector<double> zs, theta;
    double running = -std::numeric_limits<double>::infinity();
    const char* end = "closed";
    double end_level = std::numeric_limits<double>::infinity();
    while (!heap.empty()) {
        const auto [z, cell] = heap.top();
        if (static_cast<Cell>(cells.size()) >= target && z > running + eps) {
            end = "valid"; end_level = z - half; break;
        }
        if (static_cast<Cell>(cells.size()) >= flood_limit) {
            end = "outlet"; end_level = running - half; break;
        }
        heap.pop();
        if (z > running) running = z;
        else if (z < running - eps && checked.insert(running).second && drains_off_grid(cell)) {
            end = "outlet"; end_level = running - half; break;
        }
        if (grid.boundary(cell)) { end = "outlet"; end_level = running - half; break; }
        cells.push_back(cell); zs.push_back(z); theta.push_back(running - half);
        for (Cell offset : offsets) {
            const Cell n = cell + offset;
            if (!seen.count(n) && free_at(n) && link(cell, n)) {
                seen.insert(n);
                heap.emplace(height(n), n);
            }
        }
    }
    std::vector<Cell> dependency(inspected.begin(), inspected.end());
    std::sort(dependency.begin(), dependency.end());
    return py::make_tuple(py::array_t<Cell>(cells.size(), cells.data()),
                          py::array_t<double>(zs.size(), zs.data()), py::array_t<double>(theta.size(), theta.data()),
                          end, end_level, py::array_t<Cell>(dependency.size(), dependency.data()));
}

// The zero-length capsule law in surgical_vessel_surface evaluates projected
// face, edge and vertex witnesses in binary64. Emit only the winning feature
// per row without materializing the intermediate triangle-by-feature arrays.
struct ContactPoint {
    double x, y, z;

    ContactPoint operator+(const ContactPoint& other) const { return {x + other.x, y + other.y, z + other.z}; }
    ContactPoint operator-(const ContactPoint& other) const { return {x - other.x, y - other.y, z - other.z}; }
    ContactPoint operator*(double scale) const { return {x * scale, y * scale, z * scale}; }
    // Match NumPy’s length-three sum with its positive-zero identity.
    double dot(const ContactPoint& other) const { return ((0. + x * other.x) + y * other.y) + z * other.z; }
    ContactPoint cross(const ContactPoint& other) const {
        return {y * other.z - z * other.y, z * other.x - x * other.z, x * other.y - y * other.x};
    }
    bool admitted() const { return std::abs(x) < 1e15 && std::abs(y) < 1e15 && std::abs(z) < 1e15; }
};

ContactPoint read_point(const double* values) { return {values[0], values[1], values[2]}; }

void write_point(double* output, const ContactPoint& point) {
    output[0] = point.x;
    output[1] = point.y;
    output[2] = point.z;
}

struct ContactWitness {
    ContactPoint delta{}, nearest{};
    double distance = std::numeric_limits<double>::infinity();

    void include(const ContactPoint& difference, const ContactPoint& closest) {
        const double candidate = std::sqrt(difference.dot(difference));
        // Choose the first exact distance tie as argmin does.
        if (candidate < distance) {
            distance = candidate;
            delta = difference;
            nearest = closest;
        }
    }
};

void edge_witness(ContactWitness& witness, const ContactPoint& point, const ContactPoint& start, const ContactPoint& end) {
    const ContactPoint edge = end - start;
    const double distance = (point - start).dot(edge) / std::max(edge.dot(edge), 1e-30);
    const ContactPoint projected = start + edge * std::clamp(distance, 0., 1.);
    witness.include(projected - point, projected);
}

ContactWitness closest_point(const ContactPoint& point, const ContactPoint& first, const ContactPoint& second, const ContactPoint& third) {
    ContactWitness witness;
    const ContactPoint u = second - first, v = third - first;
    const ContactPoint normal = u.cross(v);
    const double normal2 = normal.dot(normal);
    if (normal2 > 1e-30) {
        const ContactPoint delta = normal * (-(point - first).dot(normal) / normal2);
        const ContactPoint projected = point + delta;
        const double uv = u.dot(v), uu = u.dot(u), vv = v.dot(v);
        const double det = std::max(uu * vv - uv * uv, 1e-30);
        const ContactPoint rel = projected - first;
        const double pu = rel.dot(u), pv = rel.dot(v);
        const double s = (pu * vv - pv * uv) / det;
        const double t = (pv * uu - pu * uv) / det;
        if (s >= -1e-10 && t >= -1e-10 && s + t <= 1 + 1e-10)
            witness.include(delta, projected);
    }
    // The zero-length axis projection is the point plus a positive zero.
    const ContactPoint axis_point = point + ContactPoint{};
    edge_witness(witness, point, first, second);
    // Keep the order of the first occurrence of each reference feature.
    witness.include(first - axis_point, first);
    witness.include(second - axis_point, second);
    edge_witness(witness, point, second, third);
    witness.include(third - axis_point, third);
    edge_witness(witness, point, third, first);
    return witness;
}

py::object point_triangles(const py::array& point, const py::array& triangles, bool with_points) {
    if (!(point.flags() & py::array::c_style) || !(triangles.flags() & py::array::c_style)
            || reinterpret_cast<std::uintptr_t>(point.data()) % alignof(double)
            || reinterpret_cast<std::uintptr_t>(triangles.data()) % alignof(double)
            || !point.dtype().is(py::dtype::of<double>()) || !triangles.dtype().is(py::dtype::of<double>())
            || point.ndim() != 1 || point.shape(0) != 3 || triangles.ndim() != 3
            || triangles.shape(1) != 3 || triangles.shape(2) != 3)
        return py::none();
    const ContactPoint probe = read_point(static_cast<const double*>(point.data()));
    if (!probe.admitted()) return py::none();

    const auto count = triangles.shape(0);
    py::array_t<double> distances(count);
    py::array_t<double> differences({count, py::ssize_t(3)});
    py::array_t<double> nearest({with_points ? count : py::ssize_t(0), py::ssize_t(3)});
    auto* distance_out = distances.mutable_data();
    auto* difference_out = differences.mutable_data();
    auto* nearest_out = with_points ? nearest.mutable_data() : nullptr;
    const auto* faces = static_cast<const double*>(triangles.data());
    for (py::ssize_t i = 0; i < count; ++i) {
        const ContactPoint a = read_point(faces + 9 * i);
        const ContactPoint b = read_point(faces + 9 * i + 3);
        const ContactPoint c = read_point(faces + 9 * i + 6);
        if (!a.admitted() || !b.admitted() || !c.admitted()) return py::none();
        const ContactWitness witness = closest_point(probe, a, b, c);
        distance_out[i] = witness.distance;
        write_point(difference_out + 3 * i, witness.delta);
        if (with_points) write_point(nearest_out + 3 * i, witness.nearest);
    }
    if (with_points) return py::make_tuple(distances, differences, nearest);
    return py::make_tuple(distances, differences);
}


// Closest points for the pial distance table. Keep the first applicable region
// and the binary64 reduction order of surgical_material_boundary._closest_points_reference.
ContactPoint pial_closest(const ContactPoint& p, const ContactPoint& a, const ContactPoint& b,
                          const ContactPoint& c) {
    const ContactPoint ab = b - a, ac = c - a, ap = p - a;
    const double d1 = ab.dot(ap), d2 = ac.dot(ap);
    if (d1 <= 0. && d2 <= 0.) return a;
    const ContactPoint bp = p - b;
    const double d3 = ab.dot(bp), d4 = ac.dot(bp);
    if (d3 >= 0. && d4 <= d3) return b;
    const double vc = d1 * d4 - d3 * d2;
    if (vc <= 0. && d1 >= 0. && d3 <= 0.) {
        const double den = d1 - d3;
        return a + ab * (den != 0. ? d1 / den : 0.);
    }
    const ContactPoint cp = p - c;
    const double d5 = ab.dot(cp), d6 = ac.dot(cp);
    if (d6 >= 0. && d5 <= d6) return c;
    const double vb = d5 * d2 - d1 * d6;
    if (vb <= 0. && d2 >= 0. && d6 <= 0.) {
        const double den = d2 - d6;
        return a + ac * (den != 0. ? d2 / den : 0.);
    }
    const double va = d3 * d6 - d5 * d4;
    const double bp_side = d4 - d3, cp_side = d5 - d6;
    if (va <= 0. && bp_side >= 0. && cp_side >= 0.) {
        const double den = bp_side + cp_side;
        return b + (c - b) * (den != 0. ? bp_side / den : 0.);
    }
    const double den = (va + vb) + vc;
    const double safe = den != 0. ? den : 1.;
    return (a + ab * (vb / safe)) + ac * (vc / safe);
}

py::object pial_closest_points(const py::array& points, const py::array& triangles) {
    if (!(points.flags() & py::array::c_style) || !(triangles.flags() & py::array::c_style)
            || reinterpret_cast<std::uintptr_t>(points.data()) % alignof(double)
            || reinterpret_cast<std::uintptr_t>(triangles.data()) % alignof(double)
            || !points.dtype().is(py::dtype::of<double>()) || !triangles.dtype().is(py::dtype::of<double>())
            || points.ndim() != 2 || points.shape(1) != 3 || triangles.ndim() != 3
            || triangles.shape(1) != 3 || triangles.shape(2) != 3) return py::none();
    const auto probes = points.shape(0), faces = triangles.shape(0);
    const auto* xyz = static_cast<const double*>(points.data());
    const auto* verts = static_cast<const double*>(triangles.data());
    for (py::ssize_t i = 0; i < triangles.size(); i += 3)
        if (!read_point(verts + i).admitted()) return py::none();
    for (py::ssize_t i = 0; i < points.size(); i += 3)
        if (!read_point(xyz + i).admitted()) return py::none();
    py::array_t<double> result({probes, faces, py::ssize_t(3)});
    auto* out = result.mutable_data();
    for (py::ssize_t i = 0; i < probes; ++i) {
        const ContactPoint p = read_point(xyz + 3 * i);
        for (py::ssize_t j = 0; j < faces; ++j) {
            const auto* row = verts + 9 * j;
            const auto closest = pial_closest(p, read_point(row), read_point(row + 3), read_point(row + 6));
            if (!std::isfinite(closest.x) || !std::isfinite(closest.y) || !std::isfinite(closest.z))
                return py::none();
            write_point(out + 3 * (i * faces + j), closest);
        }
    }
    return result;
}

}  // namespace

PYBIND11_MODULE(_world_cpp, module) {
    module.attr("VERSION") = 1;
    module.def("field_laws", &field_laws);
    module.def("priority_flood", &priority_flood);
    module.def("priority_flood_container", &priority_flood_container);
    module.def("pial_closest_points", &pial_closest_points, py::arg("points").noconvert(),
               py::arg("triangles").noconvert());
    module.def("point_triangles", &point_triangles, py::arg("point").noconvert(),
               py::arg("triangles").noconvert(), py::arg("with_points"));
}
