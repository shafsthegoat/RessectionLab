// Native contact kernels of the flat CUSA tip (optional ``resectionlab._contact_cpp``).
//
// Removal field revision 2 tests retained material sub-samples (balls of
// radius rho about their centres) against the exact solid cylinder of the flat
// tip (surgical_cusa_flat_tip). The Python functions are the reference:
// ``cylinder_gap``, ``swept_gap`` (golden-section search over the translation)
// and the march-and-bisection loop of ``contact_limited_pose``. Every
// expression here is the reference's NumPy expression, elementwise, in the same
// order and in binary64 (built with ``-O3 -fno-fast-math -ffp-contract=off``):
// ``d @ axis`` is ``(d0*a0 + d1*a1) + d2*a2`` and a row sum of three squares is
// ``(x0 + x1) + x2`` (both checked against this NumPy build by the
// differential tests), ``np.maximum``/``np.minimum`` keep NumPy's NaN and
// signed-zero choice. Nothing is reordered, fused or vectorised across points.
#include <pybind11/numpy.h>
#include <pybind11/pybind11.h>

#include <cmath>
#include <cstdint>
#include <stdexcept>
#include <vector>

namespace py = pybind11;

namespace {

using Points = py::array_t<double, py::array::c_style>;

// np.maximum / np.minimum: the first operand when it compares >= (<=) or is NaN.
inline double np_max(double a, double b) { return (a >= b || std::isnan(a)) ? a : b; }
inline double np_min(double a, double b) { return (a <= b || std::isnan(a)) ? a : b; }

struct Cylinder {
    double face[3], axis[3], radius, length;
};

// cylinder_gap for one point already offset by the caller (q = point, or point - t*delta).
inline double gap(const double q0, const double q1, const double q2, const Cylinder& c) {
    const double d0 = q0 - c.face[0], d1 = q1 - c.face[1], d2 = q2 - c.face[2];
    const double z = (d0 * c.axis[0] + d1 * c.axis[1]) + d2 * c.axis[2];
    const double r0 = d0 - z * c.axis[0], r1 = d1 - z * c.axis[1], r2 = d2 - z * c.axis[2];
    const double r = std::sqrt((r0 * r0 + r1 * r1) + r2 * r2);
    const double dz = np_max(z, 0.) + np_max(-c.length - z, 0.);
    const double dr = np_max(r - c.radius, 0.);
    return std::sqrt(dz * dz + dr * dr);
}

const double* rows(const Points& points, py::ssize_t& count) {
    if (points.ndim() != 2 || points.shape(1) != 3) throw std::invalid_argument("points must have shape (n, 3)");
    count = points.shape(0);
    return points.data();
}

Cylinder cylinder(const Points& face, const Points& axis, double radius, double length) {
    if (face.size() != 3 || axis.size() != 3) throw std::invalid_argument("face and axis must have 3 values");
    Cylinder c{};
    for (int i = 0; i < 3; ++i) { c.face[i] = face.data()[i]; c.axis[i] = axis.data()[i]; }
    c.radius = radius; c.length = length;
    return c;
}

py::array_t<double> cylinder_gap(const Points& points, const Points& face, const Points& axis,
                                 double radius, double length) {
    py::ssize_t n; const double* p = rows(points, n);
    const Cylinder c = cylinder(face, axis, radius, length);
    py::array_t<double> out(n);
    double* o = out.mutable_data();
    {
        py::gil_scoped_release release;
        for (py::ssize_t i = 0; i < n; ++i) o[i] = gap(p[3 * i], p[3 * i + 1], p[3 * i + 2], c);
    }
    return out;
}

// surgical_cusa_flat_tip.swept_gap for start != end: golden-section search of
// the convex distance over the translation parameter, then the two ends.
py::array_t<double> swept_gap(const Points& points, const Points& start, const Points& end, const Points& axis,
                              double radius, double length, double golden, int steps) {
    py::ssize_t n; const double* p = rows(points, n);
    const Cylinder c = cylinder(start, axis, radius, length);
    if (end.size() != 3) throw std::invalid_argument("end must have 3 values");
    const double delta[3] = {end.data()[0] - c.face[0], end.data()[1] - c.face[1], end.data()[2] - c.face[2]};
    py::array_t<double> out(n);
    double* o = out.mutable_data();
    {
        py::gil_scoped_release release;
        auto at = [&](const double* q, double t) {
            return gap(q[0] - t * delta[0], q[1] - t * delta[1], q[2] - t * delta[2], c);
        };
        for (py::ssize_t i = 0; i < n; ++i) {
            const double* q = p + 3 * i;
            double low = 0., high = 1.;
            for (int s = 0; s < steps; ++s) {
                const double first = high - golden * (high - low);
                const double second = low + golden * (high - low);
                const bool better = at(q, first) <= at(q, second);
                const double next_high = better ? second : high;
                const double next_low = better ? low : first;
                high = next_high; low = next_low;
            }
            const double ends = np_min(at(q, 0.), at(q, 1.));
            o[i] = np_min(np_min(at(q, low), at(q, high)), ends);
        }
    }
    return out;
}

// The march and bisection of contact_limited_pose: the first sub-step pose
// along start -> requested at which any material ball penetrates the cylinder
// deeper than ``allowed`` (its start depth, per ball), bisected ``bisection``
// times. Returns (blocked, low pose); the caller keeps the unblocked answer.
py::tuple contact_march(const Points& centres, const Points& rho, const Points& allowed, const Points& start,
                        const Points& requested, const Points& axis, double radius, double length,
                        std::int64_t steps, int bisection) {
    py::ssize_t n; const double* p = rows(centres, n);
    if (rho.ndim() != 1 || rho.shape(0) != n || allowed.ndim() != 1 || allowed.shape(0) != n)
        throw std::invalid_argument("rho and allowed must have one value per centre");
    if (start.size() != 3 || requested.size() != 3) throw std::invalid_argument("poses must have 3 values");
    const double* rh = rho.data();
    const double* al = allowed.data();
    const double s[3] = {start.data()[0], start.data()[1], start.data()[2]};
    const double e[3] = {requested.data()[0], requested.data()[1], requested.data()[2]};
    Cylinder c = cylinder(start, axis, radius, length);
    auto blocked = [&](const double* point) {
        for (int k = 0; k < 3; ++k) c.face[k] = point[k];
        for (py::ssize_t i = 0; i < n; ++i)
            if (gap(p[3 * i], p[3 * i + 1], p[3 * i + 2], c) - rh[i] < al[i]) return true;
        return false;
    };
    double low[3] = {s[0], s[1], s[2]}, high[3];
    bool hit = false;
    {
        py::gil_scoped_release release;
        const double diff[3] = {e[0] - s[0], e[1] - s[1], e[2] - s[2]};
        for (std::int64_t index = 1; index <= steps && !hit; ++index) {
            const double fraction = static_cast<double>(index) / static_cast<double>(steps);
            for (int k = 0; k < 3; ++k) high[k] = s[k] + diff[k] * fraction;
            if (blocked(high)) {
                for (int b = 0; b < bisection; ++b) {
                    double mid[3];
                    for (int k = 0; k < 3; ++k) mid[k] = (low[k] + high[k]) / 2;
                    if (blocked(mid)) { for (int k = 0; k < 3; ++k) high[k] = mid[k]; }
                    else { for (int k = 0; k < 3; ++k) low[k] = mid[k]; }
                }
                hit = true;
                break;
            }
            for (int k = 0; k < 3; ++k) low[k] = high[k];
        }
    }
    py::array_t<double> pose(3);
    for (int k = 0; k < 3; ++k) pose.mutable_data()[k] = low[k];
    return py::make_tuple(hit, pose);
}

}  // namespace

PYBIND11_MODULE(_contact_cpp, module) {
    module.doc() = "Flat CUSA tip contact kernels of removal field revision 2 (bit-exact to the Python reference)";
    module.def("cylinder_gap", &cylinder_gap, py::arg("points").noconvert(), py::arg("face").noconvert(),
               py::arg("axis").noconvert(), py::arg("radius"), py::arg("length"));
    module.def("swept_gap", &swept_gap, py::arg("points").noconvert(), py::arg("start").noconvert(),
               py::arg("end").noconvert(), py::arg("axis").noconvert(), py::arg("radius"), py::arg("length"),
               py::arg("golden"), py::arg("steps"));
    module.def("contact_march", &contact_march, py::arg("centres").noconvert(), py::arg("rho").noconvert(),
               py::arg("allowed").noconvert(), py::arg("start").noconvert(), py::arg("requested").noconvert(),
               py::arg("axis").noconvert(), py::arg("radius"), py::arg("length"), py::arg("steps"),
               py::arg("bisection"));
}
