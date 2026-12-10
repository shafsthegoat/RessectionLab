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

#include <algorithm>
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


// ---------------------------------------------------------------------------
// pia-clipped-v3 polytope kernels (surgical_material_boundary): the scalar
// Python reference (tube_touch_reference, capsule_touch_reference,
// tube_sweep_reference) operation for operation. Python ``max(a, b)`` is
// ``(b > a) ? b : a``; points equal under ``==`` (so -0. and 0.) are one hull
// vertex, as in the reference's ``set``.
namespace v3 {

struct P2 { double x, y; };

inline double py_max(double a, double b) { return (b > a) ? b : a; }

struct Frame { double f[3], a[3], u[3], v[3]; };

inline void local(const double* p, const Frame& fr, double& x, double& y, double& z) {
    const double d0 = p[0] - fr.f[0], d1 = p[1] - fr.f[1], d2 = p[2] - fr.f[2];
    z = (d0 * fr.a[0] + d1 * fr.a[1]) + d2 * fr.a[2];
    x = (d0 * fr.u[0] + d1 * fr.u[1]) + d2 * fr.u[2];
    y = (d0 * fr.v[0] + d1 * fr.v[1]) + d2 * fr.v[2];
}

inline bool sphere_clear(const double* c, double radius, const Frame& fr, double z0, double z1, double rin,
                         double rout) {
    double x, y, z;
    local(c, fr, x, y, z);
    const double r = std::sqrt(x * x + y * y);
    const double dz = py_max(z - z1, 0.) + py_max(z0 - z, 0.);
    double dr = py_max(r - rout, 0.);
    if (rin > 0.) dr = py_max(dr, rin - r);
    return std::sqrt(dz * dz + dr * dr) > radius;
}

inline bool less(const P2& a, const P2& b) { return a.x < b.x || (a.x == b.x && a.y < b.y); }

std::vector<P2> hull2(std::vector<P2> pts) {
    std::sort(pts.begin(), pts.end(), less);
    pts.erase(std::unique(pts.begin(), pts.end(), [](const P2& a, const P2& b) { return a.x == b.x && a.y == b.y; }),
              pts.end());
    if (pts.size() < 3) return pts;
    auto chain = [](const std::vector<P2>& ordered) {
        std::vector<P2> result;
        for (const P2& p : ordered) {
            while (result.size() >= 2) {
                const P2& o = result[result.size() - 2];
                const P2& q = result[result.size() - 1];
                if ((q.x - o.x) * (p.y - o.y) - (q.y - o.y) * (p.x - o.x) <= 0.) result.pop_back();
                else break;
            }
            result.push_back(p);
        }
        return result;
    };
    std::vector<P2> lower = chain(pts);
    std::vector<P2> reversed(pts.rbegin(), pts.rend());
    std::vector<P2> upper = chain(reversed);
    std::vector<P2> hull(lower.begin(), lower.end() - 1);
    hull.insert(hull.end(), upper.begin(), upper.end() - 1);
    return hull;
}

bool disc_meets(const std::vector<P2>& hull, double rr) {
    const std::size_t m = hull.size();
    for (const P2& p : hull) if (p.x * p.x + p.y * p.y <= rr) return true;
    const long edges = m >= 3 ? static_cast<long>(m) : static_cast<long>(m) - 1;
    for (long i = 0; i < edges; ++i) {
        const double px = hull[i].x, py = hull[i].y;
        const double qx = hull[(i + 1) % m].x, qy = hull[(i + 1) % m].y;
        const double dx = qx - px, dy = qy - py;
        const double length = dx * dx + dy * dy;
        double t = 0.;
        if (length > 0.) {
            t = -(px * dx + py * dy) / length;
            t = t < 0. ? 0. : (t > 1. ? 1. : t);
        }
        const double cx = px + t * dx, cy = py + t * dy;
        if (cx * cx + cy * cy <= rr) return true;
    }
    if (m >= 3) {
        for (std::size_t i = 0; i < m; ++i) {
            const double px = hull[i].x, py = hull[i].y;
            const double qx = hull[(i + 1) % m].x, qy = hull[(i + 1) % m].y;
            if ((qx - px) * (-py) - (qy - py) * (-px) < 0.) return false;
        }
        return true;
    }
    return false;
}

bool section_meets(const std::vector<double>& xs, const std::vector<double>& ys, const std::vector<double>& zs,
                   double z0, double z1, double rin, double rout) {
    const std::size_t k = zs.size();
    std::vector<P2> section;
    for (std::size_t i = 0; i < k; ++i)
        if (z0 <= zs[i] && zs[i] <= z1) section.push_back({xs[i], ys[i]});
    for (std::size_t i = 0; i < k; ++i) {
        const double zi = zs[i];
        for (std::size_t j = i + 1; j < k; ++j) {
            const double zj = zs[j];
            const double planes[2] = {z0, z1};
            for (double c : planes) {
                if ((zi < c && c < zj) || (zj < c && c < zi)) {
                    const double t = (c - zi) / (zj - zi);
                    section.push_back({xs[i] + t * (xs[j] - xs[i]), ys[i] + t * (ys[j] - ys[i])});
                }
            }
        }
    }
    if (section.empty()) return false;
    if (rin > 0.) {
        double largest = 0.;
        for (const P2& p : section) {
            const double value = p.x * p.x + p.y * p.y;
            if (value > largest) largest = value;
        }
        if (largest < rin * rin) return false;
    }
    return disc_meets(hull2(section), rout * rout);
}

inline double dot3(const double* x, const double* y) { return (x[0] * y[0] + x[1] * y[1]) + x[2] * y[2]; }

double segment_distance_squared(const double* p, const double* a, const double* b) {
    const double e[3] = {b[0] - a[0], b[1] - a[1], b[2] - a[2]};
    const double d[3] = {p[0] - a[0], p[1] - a[1], p[2] - a[2]};
    const double denominator = (e[0] * e[0] + e[1] * e[1]) + e[2] * e[2];
    double t = 0.;
    if (denominator > 0.) {
        t = ((d[0] * e[0] + d[1] * e[1]) + d[2] * e[2]) / denominator;
        t = t < 0. ? 0. : (t > 1. ? 1. : t);
    }
    const double w[3] = {d[0] - t * e[0], d[1] - t * e[1], d[2] - t * e[2]};
    return (w[0] * w[0] + w[1] * w[1]) + w[2] * w[2];
}

double triangle_distance_squared(const double* p, const double* a, const double* b, const double* c) {
    const double ab[3] = {b[0] - a[0], b[1] - a[1], b[2] - a[2]};
    const double ac[3] = {c[0] - a[0], c[1] - a[1], c[2] - a[2]};
    const double ap[3] = {p[0] - a[0], p[1] - a[1], p[2] - a[2]};
    const double zero[3] = {0., 0., 0.};
    double q[3];
    auto at = [&](const double* origin, double s, const double* d1v, double t, const double* d2v) {
        for (int i = 0; i < 3; ++i) q[i] = origin[i] + s * d1v[i] + t * d2v[i];
    };
    const double d1 = dot3(ab, ap), d2 = dot3(ac, ap);
    if (d1 <= 0. && d2 <= 0.) {
        for (int i = 0; i < 3; ++i) q[i] = a[i];
    } else {
        const double bp[3] = {p[0] - b[0], p[1] - b[1], p[2] - b[2]};
        const double d3 = dot3(ab, bp), d4 = dot3(ac, bp);
        const double cp[3] = {p[0] - c[0], p[1] - c[1], p[2] - c[2]};
        const double d5 = dot3(ab, cp), d6 = dot3(ac, cp);
        const double vc = d1 * d4 - d3 * d2;
        const double vb = d5 * d2 - d1 * d6;
        const double va = d3 * d6 - d5 * d4;
        if (d3 >= 0. && d4 <= d3) {
            for (int i = 0; i < 3; ++i) q[i] = b[i];
        } else if (vc <= 0. && d1 >= 0. && d3 <= 0. && d1 - d3 != 0.) {
            at(a, d1 / (d1 - d3), ab, 0., zero);
        } else if (d6 >= 0. && d5 <= d6) {
            for (int i = 0; i < 3; ++i) q[i] = c[i];
        } else if (vb <= 0. && d2 >= 0. && d6 <= 0. && d2 - d6 != 0.) {
            at(a, 0., zero, d2 / (d2 - d6), ac);
        } else if (va <= 0. && d4 - d3 >= 0. && d5 - d6 >= 0. && (d4 - d3) + (d5 - d6) != 0.) {
            const double w = (d4 - d3) / ((d4 - d3) + (d5 - d6));
            const double bc[3] = {c[0] - b[0], c[1] - b[1], c[2] - b[2]};
            at(b, w, bc, 0., zero);
        } else {
            const double denominator = va + vb + vc;
            if (denominator == 0.) {
                for (int i = 0; i < 3; ++i) q[i] = a[i];
            } else {
                at(a, vb / denominator, ab, vc / denominator, ac);
            }
        }
    }
    const double e[3] = {p[0] - q[0], p[1] - q[1], p[2] - q[2]};
    return dot3(e, e);
}

bool ball_meets(const double* rows, long count, const double* centre, double rr) {
    for (long i = 0; i < count; ++i) {
        const double* p = rows + 3 * i;
        const double d[3] = {p[0] - centre[0], p[1] - centre[1], p[2] - centre[2]};
        if ((d[0] * d[0] + d[1] * d[1]) + d[2] * d[2] <= rr) return true;
    }
    for (long i = 0; i < count; ++i)
        for (long j = i + 1; j < count; ++j)
            if (segment_distance_squared(centre, rows + 3 * i, rows + 3 * j) <= rr) return true;
    for (long i = 0; i < count; ++i)
        for (long j = i + 1; j < count; ++j)
            for (long k = j + 1; k < count; ++k)
                if (triangle_distance_squared(centre, rows + 3 * i, rows + 3 * j, rows + 3 * k) <= rr) return true;
    return false;
}

void locals(const double* rows, long count, const Frame& fr, std::vector<double>& xs, std::vector<double>& ys,
            std::vector<double>& zs) {
    xs.resize(count); ys.resize(count); zs.resize(count);
    for (long i = 0; i < count; ++i) local(rows + 3 * i, fr, xs[i], ys[i], zs[i]);
}

struct Rows {
    const double* vertices; const std::int64_t* counts; const double* centres; const double* radii;
    py::ssize_t n, width;
};

Rows rows_of(const Points& vertices, const py::array_t<std::int64_t, py::array::c_style>& counts,
             const Points& centres, const Points& radii) {
    if (vertices.ndim() != 3 || vertices.shape(2) != 3) throw std::invalid_argument("vertices must be (P, K, 3)");
    const py::ssize_t n = vertices.shape(0);
    if (counts.ndim() != 1 || counts.shape(0) != n || centres.ndim() != 2 || centres.shape(0) != n
            || centres.shape(1) != 3 || radii.ndim() != 1 || radii.shape(0) != n)
        throw std::invalid_argument("counts, centres and radii must have one row per polytope");
    const std::int64_t* c = counts.data();
    for (py::ssize_t i = 0; i < n; ++i)
        if (c[i] < 1 || c[i] > vertices.shape(1)) throw std::invalid_argument("count outside the vertex rows");
    return {vertices.data(), c, centres.data(), radii.data(), n, vertices.shape(1)};
}

Frame frame_of(const Points& face, const Points& axis, const Points& u, const Points& v) {
    if (face.size() != 3 || axis.size() != 3 || u.size() != 3 || v.size() != 3)
        throw std::invalid_argument("frame vectors must have 3 values");
    Frame fr{};
    for (int i = 0; i < 3; ++i) {
        fr.f[i] = face.data()[i]; fr.a[i] = axis.data()[i]; fr.u[i] = u.data()[i]; fr.v[i] = v.data()[i];
    }
    return fr;
}

py::array_t<std::uint8_t> tube_touch(const Points& vertices, const py::array_t<std::int64_t, py::array::c_style>& counts,
                                     const Points& centres, const Points& radii, const Points& face, const Points& axis,
                                     const Points& u, const Points& v, double z0, double z1, double rin, double rout) {
    const Rows r = rows_of(vertices, counts, centres, radii);
    const Frame fr = frame_of(face, axis, u, v);
    py::array_t<std::uint8_t> out(r.n);
    std::uint8_t* o = out.mutable_data();
    {
        py::gil_scoped_release release;
        std::vector<double> xs, ys, zs;
        for (py::ssize_t p = 0; p < r.n; ++p) {
            o[p] = 0;
            if (sphere_clear(r.centres + 3 * p, r.radii[p], fr, z0, z1, rin, rout)) continue;
            locals(r.vertices + 3 * r.width * p, static_cast<long>(r.counts[p]), fr, xs, ys, zs);
            o[p] = section_meets(xs, ys, zs, z0, z1, rin, rout) ? 1 : 0;
        }
    }
    return out;
}

py::array_t<std::uint8_t> capsule_touch(const Points& vertices,
                                        const py::array_t<std::int64_t, py::array::c_style>& counts,
                                        const Points& centres, const Points& radii, const Points& a, const Points& b,
                                        const Points& axis, const Points& u, const Points& v, double length,
                                        double radius) {
    const Rows r = rows_of(vertices, counts, centres, radii);
    const Frame fr = frame_of(a, axis, u, v);
    if (b.size() != 3) throw std::invalid_argument("b must have 3 values");
    const double* pa = a.data();
    const double* pb = b.data();
    const double rr = radius * radius;
    py::array_t<std::uint8_t> out(r.n);
    std::uint8_t* o = out.mutable_data();
    {
        py::gil_scoped_release release;
        std::vector<double> xs, ys, zs;
        for (py::ssize_t p = 0; p < r.n; ++p) {
            o[p] = 0;
            if (std::sqrt(segment_distance_squared(r.centres + 3 * p, pa, pb)) > radius + r.radii[p]) continue;
            const double* rows = r.vertices + 3 * r.width * p;
            const long count = static_cast<long>(r.counts[p]);
            locals(rows, count, fr, xs, ys, zs);
            if (section_meets(xs, ys, zs, 0., length, 0., radius)) { o[p] = 1; continue; }
            o[p] = (ball_meets(rows, count, pa, rr) || ball_meets(rows, count, pb, rr)) ? 1 : 0;
        }
    }
    return out;
}

py::tuple tube_sweep(const Points& vertices, const py::array_t<std::int64_t, py::array::c_style>& counts,
                     const Points& centres, const Points& radii, const Points& start, const Points& delta,
                     const Points& axis, const Points& u, const Points& v, double z0, double z1, double rin,
                     double rout, int bisection) {
    const Rows r = rows_of(vertices, counts, centres, radii);
    const Frame fr = frame_of(start, axis, u, v);
    if (delta.size() != 3) throw std::invalid_argument("delta must have 3 values");
    const double dl[3] = {delta.data()[0], delta.data()[1], delta.data()[2]};
    const double span = std::sqrt((dl[0] * dl[0] + dl[1] * dl[1]) + dl[2] * dl[2]);
    bool hit = false;
    double low = 0., high = 1.;
    {
        py::gil_scoped_release release;
        std::vector<double> xs, ys, zs, rows;
        auto touch = [&](double t) {
            const double shift[3] = {t * dl[0], t * dl[1], t * dl[2]};
            for (py::ssize_t p = 0; p < r.n; ++p) {
                const double* c = r.centres + 3 * p;
                const double centre[3] = {c[0] - .5 * shift[0], c[1] - .5 * shift[1], c[2] - .5 * shift[2]};
                if (sphere_clear(centre, r.radii[p] + .5 * t * span, fr, z0, z1, rin, rout)) continue;
                const long count = static_cast<long>(r.counts[p]);
                const double* src = r.vertices + 3 * r.width * p;
                rows.assign(src, src + 3 * count);
                for (long i = 0; i < count; ++i)
                    for (int k = 0; k < 3; ++k) rows.push_back(src[3 * i + k] - shift[k]);
                locals(rows.data(), 2 * count, fr, xs, ys, zs);
                if (section_meets(xs, ys, zs, z0, z1, rin, rout)) return true;
            }
            return false;
        };
        if (touch(1.)) {
            hit = true;
            for (int b = 0; b < bisection; ++b) {
                const double mid = (low + high) / 2;
                if (touch(mid)) high = mid; else low = mid;
            }
        } else {
            low = 1.;
        }
    }
    return py::make_tuple(hit, hit ? low : 1.);
}

}  // namespace v3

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
    module.def("tube_touch", &v3::tube_touch, py::arg("vertices").noconvert(), py::arg("counts").noconvert(),
               py::arg("centres").noconvert(), py::arg("radii").noconvert(), py::arg("face").noconvert(),
               py::arg("axis").noconvert(), py::arg("u").noconvert(), py::arg("v").noconvert(), py::arg("z0"),
               py::arg("z1"), py::arg("rin"), py::arg("rout"));
    module.def("capsule_touch", &v3::capsule_touch, py::arg("vertices").noconvert(), py::arg("counts").noconvert(),
               py::arg("centres").noconvert(), py::arg("radii").noconvert(), py::arg("a").noconvert(),
               py::arg("b").noconvert(), py::arg("axis").noconvert(), py::arg("u").noconvert(),
               py::arg("v").noconvert(), py::arg("length"), py::arg("radius"));
    module.def("tube_sweep", &v3::tube_sweep, py::arg("vertices").noconvert(), py::arg("counts").noconvert(),
               py::arg("centres").noconvert(), py::arg("radii").noconvert(), py::arg("start").noconvert(),
               py::arg("delta").noconvert(), py::arg("axis").noconvert(), py::arg("u").noconvert(),
               py::arg("v").noconvert(), py::arg("z0"), py::arg("z1"), py::arg("rin"), py::arg("rout"),
               py::arg("bisection"));
}
