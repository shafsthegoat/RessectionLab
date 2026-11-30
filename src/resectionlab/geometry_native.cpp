#include <pybind11/numpy.h>
#include <pybind11/pybind11.h>
#include <pybind11/stl.h>
#include <algorithm>
#include <array>
#include <cmath>
#include <cstdint>
#include <cstring>
#include <limits>
#include <memory>
#include <numeric>
#include <vector>
#include <stdexcept>
#include <tuple>
#include "state_native.hpp"
#include "executor_native.hpp"
#include "json_native.hpp"
#include "motion_native.hpp"
#include "validation_native.hpp"
#include "simulation_bindings_native.hpp"
#include "file_identity_native.hpp"
#include "wall_sweep_native.hpp"

namespace py = pybind11;
namespace {
constexpr std::int64_t max_primitives = 32768;
constexpr std::int64_t max_items = 64;
using Cell = std::array<std::int64_t, 3>;
using Triple = std::array<double, 3>;

// Copy small checked metadata under the GIL: writable/aliased caller buffers
// cannot change the primitive computation while another Python thread runs.
template <typename T>
std::vector<T> checked_array(const py::array& value, const std::vector<py::ssize_t>& shape,
                             const char* name) {
    if (!value.dtype().is(py::dtype::of<T>()) || !(value.flags() & py::array::c_style)
            || value.ndim() != static_cast<py::ssize_t>(shape.size()))
        throw py::value_error(std::string(name) + " must have exact native dtype and C-contiguous shape");
    for (py::ssize_t axis = 0; axis < value.ndim(); ++axis)
        if (shape[axis] >= 0 && value.shape(axis) != shape[axis])
            throw py::value_error(std::string(name) + " has invalid shape");
    std::vector<T> copied(static_cast<std::size_t>(value.size()));
    if (!copied.empty()) std::memcpy(copied.data(), value.data(), copied.size() * sizeof(T));
    return copied;
}

void finite_values(const std::vector<double>& values) {
    for (double value : values)
        if (!std::isfinite(value)) throw py::value_error("native geometry metadata must be finite");
}

py::object displacement_snapshot(py::handle field) {
    if (!PyDict_CheckExact(field.ptr()) || sizeof(double) != 8) return py::none();
    const Py_ssize_t size = PyDict_GET_SIZE(field.ptr());
    const Py_ssize_t row_bytes = 3 * sizeof(double);
    if (size > PY_SSIZE_T_MAX / row_bytes) return py::none();

    struct Row { py::object key; Triple values; };
    std::vector<Row> rows;
    rows.reserve(static_cast<std::size_t>(size));
    Py_ssize_t position = 0;
    PyObject *key, *value;
    while (PyDict_Next(field.ptr(), &position, &key, &value)) {
        if (!PyUnicode_CheckExact(key) || !PyList_CheckExact(value) || PyList_GET_SIZE(value) != 3)
            return py::none();
        Triple values;
        for (int axis = 0; axis < 3; ++axis) {
            PyObject* item = PyList_GET_ITEM(value, axis);
            if (!PyFloat_CheckExact(item)) return py::none();
            values[axis] = PyFloat_AS_DOUBLE(item);
            if (!std::isfinite(values[axis])) return py::none();
        }
        rows.push_back({py::reinterpret_borrow<py::object>(key), values});
    }
    // Keep Python's Unicode ordering and preserve the raw double bytes,
    // including a change of sign on zero.
    std::sort(rows.begin(), rows.end(), [](const Row& first, const Row& second) {
        const int order = PyUnicode_Compare(first.key.ptr(), second.key.ptr());
        if (order == -1 && PyErr_Occurred()) throw py::error_already_set();
        return order < 0;
    });
    py::tuple keys(size);
    PyObject* storage = PyBytes_FromStringAndSize(nullptr, size * row_bytes);
    if (!storage) throw py::error_already_set();
    auto packed = py::reinterpret_steal<py::bytes>(storage);
    char* bytes = PyBytes_AS_STRING(storage);
    for (Py_ssize_t i = 0; i < size; ++i) {
        keys[i] = rows[i].key;
        std::memcpy(bytes + i * row_bytes, rows[i].values.data(), row_bytes);
    }
    return py::make_tuple(keys, packed);
}

constexpr char wall_sweep_capsule[] = "resectionlab.wall-sweep.v1";

py::capsule make_wall_sweep(const py::array& rest, const py::array& vertices,
                            const py::array& owners, std::size_t owner_count, bool shared_vertex) {
    namespace wall = resectionlab::wall_sweep;
    if (rest.ndim() != 3 || std::size_t(rest.shape(0)) > wall::max_items || owner_count > wall::max_items)
        throw py::value_error("Native wall sweep exceeds the source geometry limit");
    const auto count = rest.shape(0);
    const auto coordinates = checked_array<double>(rest, {count, 3, 3}, "wall triangles");
    const auto indices = checked_array<std::int64_t>(vertices, {count, 3}, "wall vertices");
    const auto bindings = checked_array<std::int64_t>(owners, {count, 3}, "wall owners");
    auto source = std::make_unique<wall::Wall>();
    source->owner_count = owner_count;
    source->check_shared_vertex = shared_vertex;
    source->faces.resize(std::size_t(count));
    std::vector<std::int64_t> first_corner(shared_vertex ? 3*count : 0, -1);
    for (std::int64_t i = 0; i < count; ++i) {
        auto& face = source->faces[i];
        for (int j = 0; j < 3; ++j) {
            const auto owner = bindings[3*i+j], vertex = indices[3*i+j];
            if (owner < 0 || std::size_t(owner) >= owner_count || vertex < 0 || vertex >= 3*count)
                throw py::value_error("Native wall sweep requires valid vertex and owner indices");
            face.rest[j] = wall::load(coordinates.data()+9*i+3*j);
            if (!wall::bounded(face.rest[j]))
                throw py::value_error("Native wall sweep requires finite bounded source coordinates");
            face.vertices[j] = vertex;
            face.owners[j] = owner;
            if (shared_vertex) {
                auto& first = first_corner[vertex];
                if (first < 0) {
                    first = 3*i+j;
                } else {
                    const auto& previous = source->faces[first/3];
                    if (first/3 == i || previous.owners[first%3] != owner ||
                        previous.rest[first%3] != face.rest[j])
                        throw py::value_error("Native wall sweep requires a single position and owner per shared vertex");
                }
            }
        }
        face.box = wall::bounds(face.rest);
    }
    source->order.resize(std::size_t(count));
    std::iota(source->order.begin(), source->order.end(), 0);
    if (count) source->build(0, int(count));
    py::capsule result(source.get(), wall_sweep_capsule, [](void* pointer) {
        delete static_cast<wall::Wall*>(pointer);
    });
    source.release();
    return result;
}

bool wall_sweep_clear(const py::capsule& source, const py::array& prior,
                      const py::array& candidate, bool static_check) {
    namespace wall = resectionlab::wall_sweep;
    if (!PyCapsule_IsValid(source.ptr(), wall_sweep_capsule))
        throw py::value_error("Native wall sweep source binding is invalid");
    const auto& topology = *source.get_pointer<const wall::Wall>();
    const auto size = static_cast<py::ssize_t>(topology.owner_count);
    const auto before = checked_array<double>(prior, {size, 3}, "prior wall offsets");
    const auto after = checked_array<double>(candidate, {size, 3}, "candidate wall offsets");
    for (py::ssize_t i = 0; i < size; ++i) {
        if (!wall::bounded(wall::load(before.data()+3*i)) || !wall::bounded(wall::load(after.data()+3*i)))
            throw py::value_error("Native wall sweep requires finite bounded offsets");
    }
    if (!static_check && before == after) return true;
    py::gil_scoped_release release;
    return wall::Check(topology, before.data(), after.data(), static_check).run();
}

namespace wall = resectionlab::wall_sweep;
using Hinge = std::array<wall::Vec, 4>;
using HingeNormals = std::array<wall::Vec, 2>;

HingeNormals hinge_normals(const Hinge& points) {
    const auto edge = wall::sub(points[1], points[0]);
    return {wall::cross(edge, wall::sub(points[2], points[0])),
            wall::cross(edge, wall::sub(points[3], points[0]))};
}

bool hinge_bernstein_clear(const Hinge& before, const Hinge& after) {
    Hinge midpoint;
    for (std::size_t i = 0; i < midpoint.size(); ++i) {
        // Match the local certificate's rounded midpoint before taking differences.
        for (int axis = 0; axis < 3; ++axis)
            midpoint[i][axis] = (before[i][axis] + after[i][axis]) / 2.;
    }
    const auto first = hinge_normals(before), middle = hinge_normals(midpoint), last = hinge_normals(after);
    HingeNormals unit = middle;
    for (auto& normal : unit) {
        const double length = std::max(1e-30, std::sqrt(wall::dot(normal, normal)));
        for (double& component : normal) component /= length;
    }
    const auto axis = wall::sub(unit[0], unit[1]);
    for (int face = 0; face < 2; ++face) {
        const double start = wall::dot(first[face], axis);
        const double center = wall::dot(middle[face], axis);
        const double end = wall::dot(last[face], axis);
        const double control = 2. * center - .5 * (start + end);
        double scale = 1e-30;
        for (int component = 0; component < 3; ++component) {
            scale = std::max({scale, std::abs(first[face][component]),
                              std::abs(middle[face][component]), std::abs(last[face][component])});
        }
        // Coordinates are bounded and norm denominators are floored. The
        // three-term sums, sqrt and division change a unit component by only
        // a few ulps under alternate reduction order. Allow ample absolute
        // error on the projections and Bernstein coefficient, scaled by the
        // original normals so cancellation cannot understate the margin.
        const double margin = 4096. * std::numeric_limits<double>::epsilon() * scale;
        const double sign = face == 0 ? 1. : -1.;
        if (!(sign * start > margin && sign * center > margin && sign * end > margin &&
              sign * control > margin)) return false;
    }
    return true;
}

bool wall_hinges_separated(const py::array& before, const py::array& after, const py::array& quads) {
    if (before.ndim() != 2 || quads.ndim() != 2 ||
        std::size_t(before.shape(0)) > wall::max_items || std::size_t(quads.shape(0)) > wall::max_items)
        return false;
    const auto size = before.shape(0), count = quads.shape(0);
    const auto first = checked_array<double>(before, {size, 3}, "prior hinge vertices");
    const auto last = checked_array<double>(after, {size, 3}, "candidate hinge vertices");
    const auto indices = checked_array<int64_t>(quads, {count, 4}, "wall hinges");
    py::gil_scoped_release release;
    for (py::ssize_t row = 0; row < count; ++row) {
        Hinge start, end;
        for (int corner = 0; corner < 4; ++corner) {
            const auto vertex = indices[4 * row + corner];
            if (vertex < 0 || vertex >= size) return false;
            start[corner] = wall::load(first.data() + 3 * vertex);
            end[corner] = wall::load(last.data() + 3 * vertex);
            for (int axis = 0; axis < 3; ++axis) {
                if (!(std::abs(start[corner][axis]) <= 2. * wall::max_coordinate &&
                      std::abs(end[corner][axis]) <= 2. * wall::max_coordinate)) return false;
            }
        }
        if (!hinge_bernstein_clear(start, end)) return false;
    }
    return true;
}

double squared_norm(const Triple& value) {
    return (value[0] * value[0] + value[1] * value[1]) + value[2] * value[2];
}

double point_distance(const Triple& point, const double* query, const Triple& delta,
                      double length2, bool project) {
    Triple relative;
    for (int axis = 0; axis < 3; ++axis) relative[axis] = point[axis] - query[axis];
    double fraction = 0.;
    if (project) {
        const double dot = (relative[0] * delta[0] + relative[1] * delta[1]) + relative[2] * delta[2];
        fraction = std::clamp(dot / length2, 0., 1.);
    }
    Triple residual;
    for (int axis = 0; axis < 3; ++axis)
        residual[axis] = point[axis] - (query[axis] + fraction * delta[axis]);
    return std::sqrt(squared_norm(residual));
}

double point_distance(const Triple& point, const double* query, double eps) {
    Triple delta;
    for (int axis = 0; axis < 3; ++axis) delta[axis] = query[3 + axis] - query[axis];
    const double length2 = squared_norm(delta);
    return point_distance(point, query, delta, length2, length2 > eps * eps);
}

struct BoxSweep {
    Triple half, delta, squared_delta;
    int changing = 0;
    int changing_axis = 0;

    BoxSweep(const double* query, const std::vector<double>& spacing) {
        for (int axis = 0; axis < 3; ++axis) {
            half[axis] = spacing[axis] / 2.;
            delta[axis] = query[9 + axis];
            squared_delta[axis] = delta[axis] * delta[axis];
            if (delta[axis] != 0.) { ++changing; changing_axis = axis; }
        }
    }
};

double box_distance(const Cell& cell, const double* query, const std::vector<double>& spacing,
                    const BoxSweep& sweep, double eps, double uncertainty) {
    Triple origin;
    for (int axis = 0; axis < 3; ++axis)
        origin[axis] = (query[6 + axis] - static_cast<double>(cell[axis])) * spacing[axis];
    const auto& half = sweep.half;
    const auto& delta = sweep.delta;
    auto at = [&](double time) {
        Triple excess;
        for (int axis = 0; axis < 3; ++axis)
            excess[axis] = std::max(std::abs(origin[axis] + time * delta[axis]) - half[axis], 0.);
        return squared_norm(excess);
    };
    if (!sweep.changing) return std::sqrt(at(0.));
    const auto axis = sweep.changing_axis;
    if (sweep.changing == 1 && std::abs(delta[axis]) > eps)
        return std::sqrt(at(std::clamp(-origin[axis] / delta[axis], 0., 1.)));
    std::array<double, 8> times{0., 0., 0., 0., 0., 0., 0., 1.};
    for (int axis = 0; axis < 3; ++axis) {
        if (std::abs(delta[axis]) > eps) {
            times[1 + 2 * axis] = std::clamp((-half[axis] - origin[axis]) / delta[axis], 0., 1.);
            times[2 + 2 * axis] = std::clamp((half[axis] - origin[axis]) / delta[axis], 0., 1.);
        }
    }
    std::sort(times.begin(), times.end());
    const double hit_limit = std::max(query[12] - uncertainty, 0.);
    const double hit_limit2 = hit_limit * hit_limit;
    double minimum = std::numeric_limits<double>::infinity();
    for (int interval = 0; interval < 7; ++interval) {
        // Consecutive identical singleton intervals repeat the same predicate.
        // Keep signed zero distinct when face crossings land exactly at zero.
        if (interval && times[interval - 1] == times[interval] && times[interval] == times[interval + 1]
                && std::signbit(times[interval - 1]) == std::signbit(times[interval])
                && std::signbit(times[interval]) == std::signbit(times[interval + 1]))
            continue;
        const double midpoint = (times[interval] + times[interval + 1]) / 2.;
        Triple numerators{}, denominators{};
        for (int axis = 0; axis < 3; ++axis) {
            const double position = origin[axis] + midpoint * delta[axis];
            if (std::abs(position) > half[axis]) {
                const double offset = origin[axis] - (position > half[axis] ? half[axis] : -half[axis]);
                numerators[axis] = offset * delta[axis];
                denominators[axis] = sweep.squared_delta[axis];
            }
        }
        const double numerator = (numerators[0] + numerators[1]) + numerators[2];
        const double denominator = (denominators[0] + denominators[1]) + denominators[2];
        const double optimum = denominator > eps * eps ? -numerator / denominator : midpoint;
        minimum = std::min(minimum, at(std::clamp(optimum, times[interval], times[interval + 1])));
        // Later intervals can only lower this distance. The squared cutoff
        // avoids a square root for misses, and the original unsquared test
        // keeps every threshold-adjacent result on the full path.
        if (minimum < hit_limit2) {
            const double distance = std::sqrt(minimum);
            if (distance <= query[12] && std::abs(distance - query[12]) > uncertainty) return distance;
        }
    }
    return std::sqrt(minimum);
}

void advance_cell(Cell& cell, const std::int64_t* span) {
    if (++cell[2] <= span[5]) return;
    cell[2] = span[2];
    if (++cell[1] <= span[4]) return;
    cell[1] = span[1];
    ++cell[0];
}

py::array_t<std::int64_t> owned_cells(const std::vector<Cell>& cells) {
    py::array_t<std::int64_t> result({static_cast<py::ssize_t>(cells.size()), py::ssize_t(3)});
    if (!cells.empty()) std::memcpy(result.mutable_data(), cells.data(), cells.size() * sizeof(Cell));
    return result;
}

py::tuple capsule_chunk(const py::array& query_array, const py::array& span_array,
                         const py::array& affine_array, const py::array& spacing_array,
                         double cell_radius, double eps) {
    if (query_array.ndim() != 2 || query_array.shape(0) > max_items)
        throw py::value_error("native geometry batch shape or item cap exceeded");
    const auto count = query_array.shape(0);
    auto queries = checked_array<double>(query_array, {count, 14}, "queries");
    auto spans = checked_array<std::int64_t>(span_array, {count, 8}, "spans");
    auto affine = checked_array<double>(affine_array, {4, 4}, "affine");
    auto spacing = checked_array<double>(spacing_array, {3}, "spacing");
    finite_values(queries); finite_values(affine); finite_values(spacing);
    if (!std::isfinite(cell_radius) || cell_radius < 0. || !std::isfinite(eps) || eps <= 0.)
        throw py::value_error("invalid native geometry radius/epsilon");
    const bool shear = spacing[0] == 0. && spacing[1] == 0. && spacing[2] == 0.;
    if (!shear && std::any_of(spacing.begin(), spacing.end(), [](double v) { return v <= 0.; }))
        throw py::value_error("spacing must be positive or all zero for shear");
    if (std::abs(affine[12]) > 1e-10 || std::abs(affine[13]) > 1e-10
            || std::abs(affine[14]) > 1e-10 || std::abs(affine[15] - 1.) > 1e-10)
        throw py::value_error("affine must have homogeneous final row");
    const double determinant = affine[0] * (affine[5] * affine[10] - affine[6] * affine[9])
        - affine[1] * (affine[4] * affine[10] - affine[6] * affine[8])
        + affine[2] * (affine[4] * affine[9] - affine[5] * affine[8]);
    if (!std::isfinite(determinant) || std::abs(determinant) < 1e-12)
        throw py::value_error("affine must be invertible");
    std::int64_t primitives = 0;
    for (py::ssize_t item = 0; item < count; ++item) {
        const auto* span = spans.data() + item * 8;
        const auto* query = queries.data() + item * 14;
        std::int64_t volume = 1;
        for (int axis = 0; axis < 3; ++axis) {
            if (span[axis] < 0 || span[axis + 3] < span[axis]
                    || span[axis + 3] == std::numeric_limits<std::int64_t>::max())
                throw py::value_error("invalid candidate bounds");
            const auto width = span[axis + 3] - span[axis] + 1;
            if (volume > std::numeric_limits<std::int64_t>::max() / width)
                throw py::value_error("candidate volume overflow");
            volume *= width;
        }
        if (span[6] < 0 || span[7] < 0 || span[6] > volume || span[7] > volume - span[6]
                || span[7] > max_primitives - primitives)
            throw py::value_error("candidate span exceeds bounds or primitive cap");
        if (query[12] < 0. || query[13] < query[12])
            throw py::value_error("invalid distance thresholds");
        primitives += span[7];
    }
    std::vector<std::vector<Cell>> hits(count), ambiguous(count);
    {
        py::gil_scoped_release release;
        for (py::ssize_t item = 0; item < count; ++item) {
            const auto* span = spans.data() + item * 8;
            const auto* query = queries.data() + item * 14;
            const auto width_y = span[4] - span[1] + 1, width_z = span[5] - span[2] + 1;
            const auto plane = width_y * width_z;
            Triple delta;
            for (int axis = 0; axis < 3; ++axis) delta[axis] = query[3 + axis] - query[axis];
            const double length2 = squared_norm(delta);
            const bool project = length2 > eps * eps;
            const BoxSweep sweep(query, spacing);
            const bool degenerate_boundary = std::abs(length2 - eps * eps) <=
                128. * std::numeric_limits<double>::epsilon() * std::max(length2, eps * eps);
            if (!span[7]) continue;
            Cell cell{span[0] + span[6] / plane, span[1] + (span[6] % plane) / width_z,
                      span[2] + span[6] % width_z};
            for (std::int64_t offset = span[6]; offset < span[6] + span[7]; ++offset, advance_cell(cell, span)) {
                if (degenerate_boundary) { ambiguous[item].push_back(cell); continue; }
                Triple world;
                double magnitude = 1.;
                for (int axis = 0; axis < 3; ++axis) {
                    const auto* row = affine.data() + 4 * axis;
                    world[axis] = ((cell[0] * row[0] + cell[1] * row[1]) + cell[2] * row[2]) + row[3];
                    magnitude += std::abs(cell[0] * row[0]) + std::abs(cell[1] * row[1])
                               + std::abs(cell[2] * row[2]) + std::abs(row[3])
                               + std::abs(query[axis]) + std::abs(query[3 + axis]);
                    if (!shear) magnitude += std::abs(query[9 + axis]) + spacing[axis];
                }
                // Different BLAS dot evaluation is resolved by the unchanged
                // reference predicates only for cells near either threshold.
                const double uncertainty = 512. * std::numeric_limits<double>::epsilon() * magnitude;
                const double broad = point_distance(world, query, delta, length2, project);
                if (!std::isfinite(broad)) throw std::runtime_error("native geometry distance overflow");
                if (std::abs(broad - query[13]) <= uncertainty) {
                    ambiguous[item].push_back(cell); continue;
                }
                if (broad > query[13]) continue;
                const double fine = shear ? broad - cell_radius : box_distance(cell, query, spacing, sweep, eps, uncertainty);
                if (!std::isfinite(fine)) throw std::runtime_error("native geometry distance overflow");
                if (std::abs(fine - query[12]) <= uncertainty) ambiguous[item].push_back(cell);
                else if (fine <= query[12]) hits[item].push_back(cell);
            }
        }
    }
    py::tuple result(count);
    for (py::ssize_t item = 0; item < count; ++item)
        result[item] = py::make_tuple(owned_cells(hits[item]), owned_cells(ambiguous[item]));
    return result;
}

// Return -1 at arithmetic branch/threshold ambiguity; Python then evaluates
// the original scalar predicate. No approximate distance enters physical state.
int segment_predicate_values(const double* points, double threshold, double eps) {
    Triple u, v, w;
    for (int axis = 0; axis < 3; ++axis) {
        u[axis] = points[3 + axis] - points[axis];
        v[axis] = points[9 + axis] - points[6 + axis];
        w[axis] = points[axis] - points[6 + axis];
    }
    auto dot = [](const Triple& a, const Triple& b) {
        return (a[0] * b[0] + a[1] * b[1]) + a[2] * b[2];
    };
    const double aa = dot(u, u), bb = dot(u, v), cc = dot(v, v);
    const double dd = dot(u, w), ee = dot(v, w);
    int u_axis = -1, v_axis = -1, u_count = 0, v_count = 0;
    for (int axis = 0; axis < 3; ++axis) {
        if (u[axis] != 0.) { u_axis = axis; ++u_count; }
        if (v[axis] != 0.) { v_axis = axis; ++v_count; }
    }
    // These dots contain one product, matching NumPy's evaluation exactly.
    const bool axis_parallel = u_count == 1 && v_count == 1 && u_axis == v_axis;
    const double machine_eps = std::numeric_limits<double>::epsilon();
    for (double length2 : {aa, cc})
        if (std::abs(length2 - eps * eps) <= 128. * machine_eps * std::max(length2, eps * eps))
            return -1;
    double minimum = std::numeric_limits<double>::infinity();
    for (int endpoint = 0; endpoint < 4; ++endpoint) {
        Triple point;
        std::copy_n(points + 3 * endpoint, 3, point.begin());
        const double distance = point_distance(point, points + (endpoint < 2 ? 6 : 0), eps);
        minimum = std::min(minimum, distance);
    }
    const double product = aa * cc, determinant = product - bb * bb;
    const double branch = eps * eps * std::max(product, 1.);
    double condition = 1.;
    if (aa > 0. && cc > 0.) {
        const double branch_error = 1024. * machine_eps * std::max(product, 1.);
        if (!axis_parallel && std::abs(determinant - branch) <= branch_error) return -1;
        if (determinant > branch) {
            condition = axis_parallel ? 1. : std::max(1., product / determinant);
            if (condition > 1e8) return -1;
            const double s = (bb * ee - cc * dd) / determinant;
            const double t = (aa * ee - bb * dd) / determinant;
            const double parameter_error = 1024. * machine_eps * condition * std::max({1., std::abs(s), std::abs(t)});
            if (!axis_parallel && std::min({std::abs(s), std::abs(t), std::abs(1. - s), std::abs(1. - t)}) <= parameter_error)
                return -1;
            if (s >= 0. && s <= 1. && t >= 0. && t <= 1.) {
                Triple residual;
                for (int axis = 0; axis < 3; ++axis) residual[axis] = (w[axis] + s * u[axis]) - t * v[axis];
                minimum = std::min(minimum, std::sqrt(squared_norm(residual)));
            }
        }
    }
    double magnitude = 1. + threshold;
    for (int index = 0; index < 12; ++index) magnitude += std::abs(points[index]);
    const double uncertainty = 1024. * machine_eps * magnitude * condition;
    if (!std::isfinite(minimum) || !std::isfinite(product) || !std::isfinite(determinant))
        throw std::runtime_error("native segment predicate overflow");
    if (std::abs(minimum - threshold) <= uncertainty) return -1;
    return minimum <= threshold ? 1 : 0;
}
int segment_predicate(const py::array& endpoints, double threshold, double eps) {
    auto points = checked_array<double>(endpoints, {4, 3}, "endpoints");
    finite_values(points);
    if (!std::isfinite(threshold) || threshold < 0. || !std::isfinite(eps) || eps <= 0.)
        throw py::value_error("invalid segment predicate threshold/epsilon");
    return segment_predicate_values(points.data(), threshold, eps);
}

std::tuple<int, int, int> segment_predicate_batch(
    const py::array& endpoints, const py::array& thresholds, double eps) {
    if (endpoints.ndim() != 3 || endpoints.shape(0) > max_items)
        throw py::value_error("segment batch shape or item cap exceeded");
    const auto count = endpoints.shape(0);
    auto points = checked_array<double>(endpoints, {count, 4, 3}, "endpoints");
    auto limits = checked_array<double>(thresholds, {count}, "thresholds");
    if (!std::isfinite(eps) || eps <= 0.)
        throw py::value_error("invalid segment predicate threshold/epsilon");
    int first = -1, status = 0, examined = 0;
    {
        py::gil_scoped_release release;
        for (int index = 0; index < count; ++index) {
            const double* row = points.data() + 12 * index;
            for (int coordinate = 0; coordinate < 12; ++coordinate)
                if (!std::isfinite(row[coordinate]))
                    throw std::invalid_argument("native geometry metadata must be finite");
            if (!std::isfinite(limits[index]) || limits[index] < 0.)
                throw std::invalid_argument("invalid segment predicate threshold/epsilon");
            ++examined;
            status = segment_predicate_values(row, limits[index], eps);
            if (status != 0) { first = index; break; }
        }
    }
    return std::make_tuple(first, status, examined);
}

double lumen_sign(double value) {
    return (value > 0.) - (value < 0.);
}

bool lumen_unresolved(double a, double b) {
    constexpr double guard = 64. * std::numeric_limits<double>::epsilon();
    return std::abs(a - b) <= guard * (1. + std::abs(a) + std::abs(b));
}

// Match the NumPy round-cone operation order, including nested/degenerate
// endpoint balls. The Python predicates resolve close arithmetic branches.
double lumen_round_cone(const double* point, const double* segment, double offset,
                        bool& ambiguous) {
    Triple ba{}, pa{}, pb{};
    for (int axis = 0; axis < 3; ++axis) {
        ba[axis] = segment[axis + 3] - segment[axis];
        pa[axis] = point[axis] - segment[axis];
        pb[axis] = point[axis] - segment[axis + 3];
    }
    const double ra = segment[6] + offset, rb = segment[7] + offset;
    const double l2 = squared_norm(ba), rr = ra - rb, a2 = l2 - rr * rr;
    const double cone_threshold = 1e-12 * std::max(l2, 1e-12);
    if (l2 > 0.) ambiguous |= lumen_unresolved(a2, cone_threshold);
    if (a2 <= cone_threshold)
        return std::min(std::sqrt(squared_norm(pa)) - ra, std::sqrt(squared_norm(pb)) - rb);
    const double y = (pa[0] * ba[0] + pa[1] * ba[1]) + pa[2] * ba[2];
    const double z = y - l2;
    Triple transverse{};
    for (int axis = 0; axis < 3; ++axis)
        transverse[axis] = pa[axis] * l2 - ba[axis] * y;
    const double x2 = squared_norm(transverse);
    const double y2 = y * y * l2, z2 = z * z * l2;
    const double k = lumen_sign(rr) * rr * rr * x2;
    const double top = lumen_sign(z) * a2 * z2;
    const double bottom = lumen_sign(y) * a2 * y2;
    const double il2 = 1. / l2;
    ambiguous |= lumen_unresolved(top, k) || lumen_unresolved(bottom, k);
    if (top > k) return std::sqrt(x2 + z2) * il2 - rb;
    if (bottom < k) return std::sqrt(x2 + y2) * il2 - ra;
    return (std::sqrt(std::max(x2 * a2 * il2, 0.)) + y * rr) * il2 - ra;
}

py::tuple lumen_annulus_fields(const py::array& point_array, const py::array& segment_array,
                              const py::array& piece_array, const py::array& clip_array,
                              py::ssize_t main_pieces, double thickness) {
    if (point_array.ndim() != 2 || segment_array.ndim() != 2 || piece_array.ndim() != 2)
        throw py::value_error("native lumen points, segments and pieces must be matrices");
    const auto n = point_array.shape(0), s = segment_array.shape(0), p = piece_array.shape(0);
    if (n < 1 || s < 1 || s > max_primitives / n || p > max_items ||
            main_pieces < 1 || main_pieces > p || !std::isfinite(thickness) || thickness <= 0.)
        throw py::value_error("native lumen geometry primitive limit or invalid thickness");
    const auto points = checked_array<double>(point_array, {n, 3}, "lumen points");
    const auto segments = checked_array<double>(segment_array, {s, 8}, "lumen segments");
    const auto pieces = checked_array<std::int64_t>(piece_array, {p, 2}, "lumen pieces");
    const auto clips = checked_array<double>(clip_array, {p, n}, "lumen clipping");
    finite_values(points);
    finite_values(segments);
    const double infinity = std::numeric_limits<double>::infinity();
    for (auto value : clips)
        if (value != -infinity && !std::isfinite(value))
            throw py::value_error("native lumen clipping must be finite or inactive");
    std::int64_t next = 0;
    for (py::ssize_t i = 0; i < p; ++i) {
        const auto first = pieces[2*i], count = pieces[2*i+1];
        if (first != next || count < 1 || count > s - next)
            throw py::value_error("native lumen pieces must partition ordered segments");
        next += count;
    }
    if (next != s) throw py::value_error("native lumen pieces do not cover ordered segments");
    for (py::ssize_t i = 0; i < s; ++i)
        if (segments[8*i+6] <= 0. || segments[8*i+7] <= 0.)
            throw py::value_error("native lumen radii must be positive");
    py::array_t<double> values({n, py::ssize_t(3)});
    py::array_t<std::uint8_t> ambiguous_rows(n);
    double* values_out = values.mutable_data();
    auto* ambiguous_out = ambiguous_rows.mutable_data();
    {
        py::gil_scoped_release release;
        for (py::ssize_t i = 0; i < n; ++i) {
            const auto* point = points.data() + 3*i;
            double inner = infinity, outer = infinity, wall = infinity;
            bool ambiguous = false;
            for (py::ssize_t piece = 0; piece < p; ++piece) {
                double radial_inner = infinity, radial_outer = infinity;
                const auto first = pieces[2*piece], count = pieces[2*piece+1];
                for (auto j = first; j < first + count; ++j) {
                    const double* segment = segments.data() + 8*j;
                    radial_inner = std::min(radial_inner, lumen_round_cone(point, segment, 0., ambiguous));
                    if (piece < main_pieces)
                        radial_outer = std::min(radial_outer, lumen_round_cone(point, segment, thickness, ambiguous));
                }
                const double clip = clips[piece*n+i];
                if (piece < main_pieces) {
                    inner = std::min(inner, std::max(radial_inner, clip));
                    outer = std::min(outer, std::max(radial_outer, clip));
                    wall = std::min(wall, std::max(std::max(radial_outer, -radial_inner), clip));
                } else {
                    wall = std::max(wall, -std::max(radial_inner, clip));
                }
            }
            values_out[3*i] = inner;
            values_out[3*i+1] = wall;
            values_out[3*i+2] = outer;
            ambiguous_out[i] = ambiguous || !std::isfinite(inner) || !std::isfinite(wall) ||
                !std::isfinite(outer) || lumen_unresolved(inner, 0.) || lumen_unresolved(wall, 0.) ||
                lumen_unresolved(outer, 0.);
        }
    }
    return py::make_tuple(values, ambiguous_rows);
}

}  // namespace

PYBIND11_MODULE(_geometry_cpp, module) {
    module.def("bindings_unchanged",&resectionlab::file_identity::bindings_unchanged);
    py::class_<resectionlab::file_identity::FileIdentities>(module,"FileIdentities")
        .def(py::init<py::handle,py::handle>())
        .def("changed",&resectionlab::file_identity::FileIdentities::changed);
    module.attr("BUILD_IDENTITY") = RSL_BUILD_IDENTITY;
    module.attr("MAX_PRIMITIVES") = max_primitives;
    module.attr("MAX_BATCH_ITEMS") = max_items;
    module.attr("WALL_SWEEP_VERSION") = 2;
    module.attr("LUMEN_ANNULUS_VERSION") = 1;
    module.def("displacement_snapshot", &displacement_snapshot);
    module.def("make_wall_sweep", &make_wall_sweep, py::arg("rest").noconvert(),
               py::arg("vertices").noconvert(), py::arg("owners").noconvert(), py::arg("owner_count"),
               py::arg("shared_vertex") = false);
    module.def("wall_sweep_clear", &wall_sweep_clear, py::arg("source").noconvert(),
               py::arg("prior").noconvert(), py::arg("candidate").noconvert(), py::arg("static_check"));
    module.def("wall_hinges_separated", &wall_hinges_separated, py::arg("before").noconvert(),
               py::arg("after").noconvert(), py::arg("quads").noconvert());
    module.def("capsule_chunk", &capsule_chunk, py::arg("queries").noconvert(),
        py::arg("spans").noconvert(), py::arg("affine").noconvert(), py::arg("spacing").noconvert(),
        py::arg("cell_radius"), py::arg("eps"));
    module.def("segment_predicate", &segment_predicate, py::arg("endpoints").noconvert(),
               py::arg("threshold"), py::arg("eps"));
    module.def("segment_predicate_batch", &segment_predicate_batch,
               py::arg("endpoints").noconvert(), py::arg("thresholds").noconvert(), py::arg("eps"));
    module.def("lumen_annulus_fields", &lumen_annulus_fields, py::arg("points").noconvert(),
               py::arg("segments").noconvert(), py::arg("pieces").noconvert(), py::arg("clips").noconvert(),
               py::arg("main_pieces"), py::arg("thickness"));
    bind_state_native(module);
    bind_executor_physical(module);
    bind_executor_trajectory(module);
    bind_executor_state(module);
    bind_executor_cache(module);
    bind_executor_occupancy(module);
    bind_canonical_json(module);
    bind_motion_native(module);
    bind_validation_native(module);
    resectionlab::sim::boundary::bind(module);
}
