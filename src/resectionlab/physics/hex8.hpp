// The retained Hex8 element of tissue mechanics revisions 3 and 4 (surgical_tissue_mechanics_v3/v4.py), as pure
// functions on plain arrays (unit U2 of the resident world).
//
// Trilinear hexahedron of a parallelepiped with edge vectors ``edges`` (the COLUMNS of a row-major 3x3: column a is
// the element's edge along lattice axis a, in RAS+ millimetres). Corner c = 4a + 2b + d sits at offsets (a, b, d) along
// the three axes (the Python ``CORNERS = product((0, 1), repeat=3)``). Displacements are corner-major: x[3c + i].
//
// * Shear: the deviatoric operator integrated at the 2x2x2 Gauss points, Kdev = sum B^T Ddev B w with
//   Ddev = diag(2, 2, 2, 1, 1, 1) - 2/3 m m^T (engineering shear strains), times the shear modulus mu.
// * Bulk: mean dilatation, Kvol = V div div^T (div the centre shape gradients), times the bulk modulus kappa; a
//   rank-one product, so it never locks as Poisson's ratio approaches 1/2.
// * Corotation: R, the polar rotation of the centre deformation gradient F = I + sum_c u_c (x) g_c, initially lagged.
//   The corotated corner displacement is d = R^T (X + u - mean u) - X (X the corners about the centre).
// * Internal force: f = R [(mu_eff Kdev + kappa Kvol) d] - sum_b gamma_b mu_b R Kdev z_b, the tangent action
//   y = R (mu_eff Kdev + kappa Kvol) R^T x with mu_eff = mu + sum_b gamma_b mu_b, gamma_b = tau_b / (tau_b + h);
//   the Prony memory update z_b <- gamma_b z_b + (1 - gamma_b) d. This is backward Euler of a Maxwell branch
//   sigma_b = mu_b Kdev (d - z_b), z_b its viscous corotated displacement.
//
// Units: mm, N, s; moduli in N/mm^2 (MPa). Double precision, fixed operation order, built without fast math and
// without contraction, so results are reproducible bit for bit on one machine.
#pragma once

#include <algorithm>
#include <array>
#include <cmath>
#include <cstdint>

namespace resectionlab::physics::hex8 {

using M3 = std::array<double, 9>;   // row major

constexpr int CORNER[8][3] = {{0, 0, 0}, {0, 0, 1}, {0, 1, 0}, {0, 1, 1}, {1, 0, 0}, {1, 0, 1}, {1, 1, 0}, {1, 1, 1}};

struct Reference {
    M3 edges{};
    double volume = 0.;
    std::array<double, 576> kdev{};     // unit-modulus deviatoric stiffness, symmetric, row major
    std::array<double, 24> div{};       // centre shape gradients, corner major (the mean-dilatation row)
    std::array<double, 24> rest{};      // corner positions about the element centre
    std::array<std::array<double, 24>, 8> gauss{};   // shape gradients at the Gauss points
};

inline double det3(const M3& a) {
    return a[0] * (a[4] * a[8] - a[5] * a[7]) - a[1] * (a[3] * a[8] - a[5] * a[6]) + a[2] * (a[3] * a[7] - a[4] * a[6]);
}

inline M3 inverse3(const M3& a) {
    const double d = det3(a);
    return {(a[4] * a[8] - a[5] * a[7]) / d, (a[2] * a[7] - a[1] * a[8]) / d, (a[1] * a[5] - a[2] * a[4]) / d,
            (a[5] * a[6] - a[3] * a[8]) / d, (a[0] * a[8] - a[2] * a[6]) / d, (a[2] * a[3] - a[0] * a[5]) / d,
            (a[3] * a[7] - a[4] * a[6]) / d, (a[1] * a[6] - a[0] * a[7]) / d, (a[0] * a[4] - a[1] * a[3]) / d};
}

inline M3 mul3(const M3& a, const M3& b) {
    M3 c{};
    for (int i = 0; i < 3; ++i)
        for (int j = 0; j < 3; ++j) c[3 * i + j] = a[3 * i] * b[j] + a[3 * i + 1] * b[3 + j] + a[3 * i + 2] * b[6 + j];
    return c;
}

inline M3 transpose3(const M3& a) { return {a[0], a[3], a[6], a[1], a[4], a[7], a[2], a[5], a[8]}; }

// Physical gradients (8 x 3, corner major) of the trilinear shape functions at reference point ``xi`` in [-1, 1]^3.
inline void shape_gradients(const M3& edges, const double xi[3], double out[24]) {
    M3 half{};
    for (int k = 0; k < 9; ++k) half[k] = edges[k] / 2.;
    const M3 inv = inverse3(half);
    for (int c = 0; c < 8; ++c) {
        double d[3];
        for (int axis = 0; axis < 3; ++axis) {
            double v = (2. * CORNER[c][axis] - 1.);
            for (int other = 0; other < 3; ++other)
                if (other != axis) v *= 1. + (2. * CORNER[c][other] - 1.) * xi[other];
            d[axis] = v / 8.;
        }
        for (int j = 0; j < 3; ++j) out[3 * c + j] = d[0] * inv[j] + d[1] * inv[3 + j] + d[2] * inv[6 + j];
    }
}

inline Reference make_reference(const M3& edges) {
    Reference ref;
    ref.edges = edges;
    ref.volume = std::fabs(det3(edges));
    const double weight = ref.volume / 8.;
    // Ddev = diag(2,2,2,1,1,1) - 2/3 m m^T, Voigt order xx, yy, zz, xy, yz, zx.
    double ddev[6][6] = {};
    for (int i = 0; i < 6; ++i)
        for (int j = 0; j < 6; ++j) ddev[i][j] = (i == j ? (i < 3 ? 2. : 1.) : 0.) - (i < 3 && j < 3 ? 2. / 3. : 0.);
    const double g = 1. / std::sqrt(3.);
    int point = 0;
    for (int a = 0; a < 2; ++a)
        for (int b = 0; b < 2; ++b)
            for (int c = 0; c < 2; ++c, ++point) {
                const double xi[3] = {a ? g : -g, b ? g : -g, c ? g : -g};
                auto& grad = ref.gauss[point];
                shape_gradients(edges, xi, grad.data());
                double bm[6][24] = {};
                for (int n = 0; n < 8; ++n) {
                    const double x = grad[3 * n], y = grad[3 * n + 1], z = grad[3 * n + 2];
                    const int k = 3 * n;
                    bm[0][k] = x; bm[1][k + 1] = y; bm[2][k + 2] = z;
                    bm[3][k] = y; bm[3][k + 1] = x;
                    bm[4][k + 1] = z; bm[4][k + 2] = y;
                    bm[5][k] = z; bm[5][k + 2] = x;
                }
                double db[6][24];
                for (int i = 0; i < 6; ++i)
                    for (int j = 0; j < 24; ++j) {
                        double s = 0.;
                        for (int k = 0; k < 6; ++k) s += ddev[i][k] * bm[k][j];
                        db[i][j] = s;
                    }
                for (int i = 0; i < 24; ++i)
                    for (int j = 0; j < 24; ++j) {
                        double s = 0.;
                        for (int k = 0; k < 6; ++k) s += bm[k][i] * db[k][j];
                        ref.kdev[24 * i + j] += s * weight;
                    }
            }
    // Symmetrise exactly (the sums above are symmetric up to rounding).
    for (int i = 0; i < 24; ++i)
        for (int j = i + 1; j < 24; ++j) {
            const double s = (ref.kdev[24 * i + j] + ref.kdev[24 * j + i]) / 2.;
            ref.kdev[24 * i + j] = ref.kdev[24 * j + i] = s;
        }
    const double zero[3] = {0., 0., 0.};
    shape_gradients(edges, zero, ref.div.data());
    for (int c = 0; c < 8; ++c)
        for (int i = 0; i < 3; ++i) {
            double v = 0.;
            for (int a = 0; a < 3; ++a) v += edges[3 * i + a] * (CORNER[c][a] - .5);
            ref.rest[3 * c + i] = v;
        }
    return ref;
}

inline double lame_to_bulk(double mu, double nu) { return 2. * mu * (1. + nu) / (3. * (1. - 2. * nu)); }

// Nine incompatible displacement modes on an affine brick (Wilson, ch. 6, eqs. 6.14–15).
// Each vector coefficient of 1−xi_a² gives a gradient proportional to xi_a times the
// reciprocal-axis normal n. Normalise the scalar factor to ±1 at the Gauss points.
// The three modes per direction have unit-shear acoustic tensor I + (1+lambda) nnᵀ,
// and different directions are orthogonal under the quadrature. Thus the 9x9 Schur
// complement reduces to three 3x3 contractions. Condense once per reference element.
// Keep the centre volume term in its existing slot, with all remaining terms scaled
// by mu. This decomposition requires a fixed kappa/mu and no Prony branches.
inline void incompatible_modes(Reference& ref, double nu) {
    const double bulk = lame_to_bulk(1., nu), lambda = bulk - 2./3.;
    const auto inv = inverse3(ref.edges);
    // Restore full bulk integration before eliminating the internal displacements.
    for (int i = 0; i < 24; ++i)
        for (int j = i; j < 24; ++j) {
            double value = 0.;
            for (const auto& g : ref.gauss) value += (g[i]-ref.div[i])*(g[j]-ref.div[j]);
            ref.kdev[24*i+j] += bulk*ref.volume*value/8.;
        }
    for (int a = 0; a < 3; ++a) {
        double n[3] = {inv[3*a], inv[3*a+1], inv[3*a+2]};
        const double length = std::sqrt(n[0]*n[0] + n[1]*n[1] + n[2]*n[2]);
        for (double& x : n) x /= length;
        // Columns of the coupling block are tractions sigma(B_i) n projected onto this mode.
        double t[24][3] = {}, normal[24] = {};
        for (int k = 0; k < 8; ++k) {
            const double w = (2*CORNER[k][a]-1)/8.;
            for (int i = 0; i < 24; ++i) {
                const auto* g = &ref.gauss[k][3*(i/3)];
                const int d = i%3;
                t[i][d] += w*(n[0]*g[0] + n[1]*g[1] + n[2]*g[2]);
                for (int j = 0; j < 3; ++j) t[i][j] += w*(g[j]*n[d] + lambda*g[d]*n[j]);
            }
        }
        for (int i = 0; i < 24; ++i)
            for (int j = 0; j < 3; ++j) normal[i] += n[j]*t[i][j];
        for (int i = 0; i < 24; ++i)
            for (int j = i; j < 24; ++j) {
                double value = -(1.+lambda)/(2.+lambda)*normal[i]*normal[j];
                for (int d = 0; d < 3; ++d) value += t[i][d]*t[j][d];
                ref.kdev[24*i+j] -= ref.volume*value;
                ref.kdev[24*j+i] = ref.kdev[24*i+j];
            }
    }
}

// Eigen decomposition of a symmetric 3x3 by cyclic Jacobi rotations: ``values`` ascending, ``vectors`` columns.
inline void sym_eigen(const M3& s, double values[3], M3* vectors = nullptr) {
    double a[3][3] = {{s[0], s[1], s[2]}, {s[3], s[4], s[5]}, {s[6], s[7], s[8]}};
    double v[3][3] = {{1., 0., 0.}, {0., 1., 0.}, {0., 0., 1.}};
    for (int sweep = 0; sweep < 64; ++sweep) {
        const double off = std::fabs(a[0][1]) + std::fabs(a[0][2]) + std::fabs(a[1][2]);
        const double scale = std::fabs(a[0][0]) + std::fabs(a[1][1]) + std::fabs(a[2][2]);
        if (off == 0. || off <= 1e-300 || off <= scale * 1e-17) break;
        for (int p = 0; p < 2; ++p)
            for (int q = p + 1; q < 3; ++q) {
                if (a[p][q] == 0.) continue;
                const double theta = (a[q][q] - a[p][p]) / (2. * a[p][q]);
                const double t = (theta >= 0. ? 1. : -1.) / (std::fabs(theta) + std::sqrt(theta * theta + 1.));
                const double c = 1. / std::sqrt(t * t + 1.), sn = t * c;
                for (int k = 0; k < 3; ++k) {   // A <- J^T A J
                    const double akp = a[k][p], akq = a[k][q];
                    a[k][p] = c * akp - sn * akq;
                    a[k][q] = sn * akp + c * akq;
                }
                for (int k = 0; k < 3; ++k) {
                    const double apk = a[p][k], aqk = a[q][k];
                    a[p][k] = c * apk - sn * aqk;
                    a[q][k] = sn * apk + c * aqk;
                }
                for (int k = 0; k < 3; ++k) {
                    const double vkp = v[k][p], vkq = v[k][q];
                    v[k][p] = c * vkp - sn * vkq;
                    v[k][q] = sn * vkp + c * vkq;
                }
            }
    }
    int order[3] = {0, 1, 2};
    for (int i = 0; i < 3; ++i)
        for (int j = i + 1; j < 3; ++j)
            if (a[order[j]][order[j]] < a[order[i]][order[i]]) {
                const int t = order[i];
                order[i] = order[j];
                order[j] = t;
            }
    for (int i = 0; i < 3; ++i) values[i] = a[order[i]][order[i]];
    if (vectors)
        for (int r = 0; r < 3; ++r)
            for (int i = 0; i < 3; ++i) (*vectors)[3 * r + i] = v[r][order[i]];
}

// The rotation of the polar decomposition F = R U. det F > 0: Higham's Newton iteration X <- (X + X^-T) / 2 (to
// rounding); otherwise R = W diag(1, 1, -1) V^T with the smallest singular direction reflected, as the Python
// reference's SVD gives it.
inline M3 polar(const M3& f) {
    const double d = det3(f);
    if (d > 0. && std::isfinite(d)) {
        M3 x = f;
        for (int it = 0; it < 64; ++it) {
            const M3 inv_t = transpose3(inverse3(x));
            M3 next{};
            double change = 0.;
            for (int k = 0; k < 9; ++k) {
                next[k] = (x[k] + inv_t[k]) / 2.;
                change += std::fabs(next[k] - x[k]);
            }
            x = next;
            if (change <= 4e-16) break;
        }
        return x;
    }
    // Singular or inverted: through the eigen decomposition of F^T F.
    const M3 c = mul3(transpose3(f), f);
    double lam[3];
    M3 v{};
    sym_eigen(c, lam, &v);   // ascending: column 0 is the smallest singular direction
    M3 r{};
    double sigma[3];
    for (int i = 0; i < 3; ++i) sigma[i] = std::sqrt(std::fmax(lam[i], 0.));
    // u_i = F v_i / sigma_i for the two largest, u_0 completes a right-handed frame (reflection of the smallest).
    double u[3][3];
    for (int i = 1; i < 3; ++i)
        for (int r0 = 0; r0 < 3; ++r0) {
            double s = 0.;
            for (int k = 0; k < 3; ++k) s += f[3 * r0 + k] * v[3 * k + i];
            u[i][r0] = sigma[i] > 0. ? s / sigma[i] : (r0 == i ? 1. : 0.);
        }
    // R = sum_i u_i v_i^T with u_0 = u_1 x u_2 times the sign that makes det R = +1 against the V frame.
    const double vdet = det3(v);
    u[0][0] = (u[1][1] * u[2][2] - u[1][2] * u[2][1]) * vdet;
    u[0][1] = (u[1][2] * u[2][0] - u[1][0] * u[2][2]) * vdet;
    u[0][2] = (u[1][0] * u[2][1] - u[1][1] * u[2][0]) * vdet;
    for (int r0 = 0; r0 < 3; ++r0)
        for (int c0 = 0; c0 < 3; ++c0) {
            double s = 0.;
            for (int i = 0; i < 3; ++i) s += u[i][r0] * v[3 * c0 + i];
            r[3 * r0 + c0] = s;
        }
    return r;
}

// F = I + sum_c u_c (x) div_c.
inline M3 deformation_gradient(const Reference& ref, const double u[24]) {
    M3 f{1., 0., 0., 0., 1., 0., 0., 0., 1.};
    for (int i = 0; i < 3; ++i)
        for (int j = 0; j < 3; ++j) {
            double s = 0.;
            for (int c = 0; c < 8; ++c) s += u[3 * c + i] * ref.div[3 * c + j];
            f[3 * i + j] += s;
        }
    return f;
}

inline M3 rotation(const Reference& ref, const double u[24]) { return polar(deformation_gradient(ref, u)); }

// out_c = R^T in_c
inline void rotate_t(const M3& r, const double in[24], double out[24]) {
    for (int c = 0; c < 8; ++c) {
        const double x = in[3 * c], y = in[3 * c + 1], z = in[3 * c + 2];
        out[3 * c] = r[0] * x + r[3] * y + r[6] * z;
        out[3 * c + 1] = r[1] * x + r[4] * y + r[7] * z;
        out[3 * c + 2] = r[2] * x + r[5] * y + r[8] * z;
    }
}

// out_c = R in_c
inline void rotate(const M3& r, const double in[24], double out[24]) {
    for (int c = 0; c < 8; ++c) {
        const double x = in[3 * c], y = in[3 * c + 1], z = in[3 * c + 2];
        out[3 * c] = r[0] * x + r[1] * y + r[2] * z;
        out[3 * c + 1] = r[3] * x + r[4] * y + r[5] * z;
        out[3 * c + 2] = r[6] * x + r[7] * y + r[8] * z;
    }
}

// y = Kdev x (column form: contiguous, vectorisable without reassociation).
inline void kdev_apply(const Reference& ref, const double x[24], double y[24]) {
    for (int i = 0; i < 24; ++i) y[i] = 0.;
    for (int j = 0; j < 24; ++j) {
        const double xj = x[j];
        const double* col = ref.kdev.data() + 24 * j;   // symmetric: row j is column j
        for (int i = 0; i < 24; ++i) y[i] += col[i] * xj;
    }
}

// y = (mu Kdev + kappa Kvol) x in the element frame.
inline void local_apply(const Reference& ref, double mu, double kappa, const double x[24], double y[24]) {
    kdev_apply(ref, x, y);
    double dv = 0.;
    for (int i = 0; i < 24; ++i) dv += ref.div[i] * x[i];
    const double scale = kappa * ref.volume * dv;
    for (int i = 0; i < 24; ++i) y[i] = mu * y[i] + scale * ref.div[i];
}

// y = R (mu Kdev + kappa Kvol) R^T x: the tangent action of one element.
inline void apply(const Reference& ref, const M3& r, double mu, double kappa, const double x[24], double y[24]) {
    double local[24], t[24];
    rotate_t(r, x, local);
    local_apply(ref, mu, kappa, local, t);
    rotate(r, t, y);
}

// d = R^T (X + u - mean u) - X.
inline void corotated(const Reference& ref, const M3& r, const double u[24], double d[24]) {
    double mean[3] = {0., 0., 0.};
    for (int c = 0; c < 8; ++c)
        for (int i = 0; i < 3; ++i) mean[i] += u[3 * c + i];
    for (int i = 0; i < 3; ++i) mean[i] /= 8.;
    double cur[24];
    for (int c = 0; c < 8; ++c)
        for (int i = 0; i < 3; ++i) cur[3 * c + i] = ref.rest[3 * c + i] + u[3 * c + i] - mean[i];
    rotate_t(r, cur, d);
    for (int k = 0; k < 24; ++k) d[k] -= ref.rest[k];
}

// f = R [(mu_eff Kdev + kappa Kvol) d] - sum_b gamma_b mu_b R Kdev z_b, with d = corotated(u). ``z`` holds the
// branches contiguously (branches x 24).
inline void internal_force(const Reference& ref, const M3& r, double mu_eff, double kappa, const double u[24],
                           int branches, const double* gamma, const double* mu_b, const double* z, double f[24]) {
    double d[24], t[24];
    corotated(ref, r, u, d);
    local_apply(ref, mu_eff, kappa, d, t);
    for (int b = 0; b < branches; ++b) {
        double m[24];
        kdev_apply(ref, z + 24 * b, m);
        const double coefficient = gamma[b] * mu_b[b];
        for (int k = 0; k < 24; ++k) t[k] -= coefficient * m[k];
    }
    rotate(r, t, f);
}

// z_b <- gamma_b z_b + (1 - gamma_b) corotated(u).
inline void prony_update(const Reference& ref, const M3& r, const double u[24], int branches, const double* gamma,
                         double* z) {
    double d[24];
    corotated(ref, r, u, d);
    for (int b = 0; b < branches; ++b)
        for (int k = 0; k < 24; ++k) z[24 * b + k] = gamma[b] * z[24 * b + k] + (1. - gamma[b]) * d[k];
}

// Rotated-frame small strain at the element centre: sym(sum_c d_c (x) div_c).
inline M3 strain(const Reference& ref, const M3& r, const double u[24]) {
    double d[24];
    corotated(ref, r, u, d);
    M3 g{};
    for (int i = 0; i < 3; ++i)
        for (int j = 0; j < 3; ++j) {
            double s = 0.;
            for (int c = 0; c < 8; ++c) s += d[3 * c + i] * ref.div[3 * c + j];
            g[3 * i + j] = s;
        }
    M3 e{};
    for (int i = 0; i < 3; ++i)
        for (int j = 0; j < 3; ++j) e[3 * i + j] = (g[3 * i + j] + g[3 * j + i]) / 2.;
    return e;
}

// Budday 2017 Table 7: Wiso = 2 mu / alpha² (sum (lambda J^-1/3)^alpha - 3).
// Fung QLV on the isochoric second Piola stress (Berjamin et al., 2021, eqs 4,17).
// Memory is the low-pass filtered Siso/mu, in the material frame, per branch and Gauss point.
// Its contribution to P is -F Z, so the history also contributes to the geometric stiffness.
using StressField = std::array<M3, 8>;
using Tangent = std::array<double, 576>;

inline void relax(double* z, const StressField& stress, double gamma) {
    for (const auto& s : stress)
        for (double v : s) {
            *z = gamma * *z + (1. - gamma) * v;
            ++z;
        }
}

// mean J from the same quadrature. V kappa/2 (mean J - 1)^2 gives both a rank-one
// term and p d(cof F). Return false on inversion or an unrepresentable trial state.
template<bool Project = false>
inline bool ogden(const Reference& ref, const double u[24], double mu, double alpha, double bulk,
                  const StressField& memory, StressField& stress, double force[24], Tangent* tangent) {
    M3 grad[8]{};
    double J[8], mean = 0., volumeRow[24]{};
    const double w = ref.volume / 8.;
    for (int q = 0; q < 8; ++q) {
        const auto& g = ref.gauss[q];
        for (int a = 0; a < 8; ++a)
            for (int i = 0; i < 3; ++i)
                for (int j = 0; j < 3; ++j)
                    grad[q][3*i+j] += u[3*a+i] * g[3*a+j];
        M3 f = grad[q];
        for (int i = 0; i < 3; ++i) f[4*i] += 1.;
        J[q] = det3(f);
        if (!(J[q] > 0.) || !std::isfinite(J[q])) return false;
        mean += (J[q] - 1.) / 8.;
    }
    for (int k = 0; k < 24; ++k) force[k] = 0.;
    if (tangent) tangent->fill(0.);
    for (int q = 0; q < 8; ++q) {
        const auto& g = ref.gauss[q];
        const M3& h = grad[q];
        M3 C = mul3(transpose3(h), h), V, F = h;
        for (int i = 0; i < 9; ++i) C[i] += h[i] + transpose3(h)[i]; // C-I for relative accuracy
        for (int i = 0; i < 3; ++i) F[4*i] += 1.;
        double e[3], s[3], logS[3], power[3], d[3];
        sym_eigen(C, e, &V);
        M3 U = mul3(F, V);
        double avg = 0., sum = 0.;
        for (int i = 0; i < 3; ++i) {
            if (!(e[i] > -1.)) return false;
            s[i] = std::sqrt(1. + e[i]);
            logS[i] = .5 * std::log1p(e[i]);
            avg += logS[i] / 3.;
            for (int k = 0; k < 3; ++k) U[3*k+i] /= s[i];
        }
        for (int i = 0; i < 3; ++i) {
            power[i] = std::expm1(alpha * (logS[i] - avg));
            sum += power[i] / 3.;
        }
        M3 D = V;
        for (int i = 0; i < 3; ++i) {
            d[i] = 2. / alpha * (power[i] - sum);
            for (int k = 0; k < 3; ++k) D[3*k+i] *= d[i] / (1. + e[i]);
        }
        stress[q] = mul3(D, transpose3(V));
        const double pj = bulk * mean * J[q];
        M3 S = stress[q];
        for (int i = 0; i < 9; ++i) S[i] = mu * S[i] - memory[q][i];
        M3 P = mul3(F, S);
        for (int i = 0; i < 3; ++i)
            for (int j = 0; j < 3; ++j)
                for (int k = 0; k < 3; ++k)
                    P[3*i+j] += pj * U[3*i+k] * V[3*j+k] / s[k];
        for (int a = 0; a < 8; ++a)
            for (int i = 0; i < 3; ++i)
                for (int j = 0; j < 3; ++j) force[3*a+i] += w * P[3*i+j] * g[3*a+j];
        if (!tangent) continue;

        // In the singular frame H = U^T deltaF V. Diagonal response A_ij H_jj,
        // off-diagonal B_ij H_ij + T_ij H_ji. The divided difference of Kirchhoff
        // stresses tends to mu * power / lambda² as the two stretches coincide.
        double A[3][3], B[3][3]{}, T[3][3]{};
        for (int i = 0; i < 3; ++i)
            for (int j = 0; j < 3; ++j) {
                const double ij = s[i] * s[j];
                const double projected = (i == j ? 1. + power[i] : 0.) +
                                         (sum - power[i] - power[j] - 1.) / 3.;
                A[i][j] = (2. * mu * projected + (i == j ? -mu*d[i] : pj)) / ij;
                if (i == j) continue;
                B[i][j] = std::fabs(e[i]-e[j]) <= 1e-7 * ij
                    ? mu * (1. + .5*(power[i]+power[j])) / ij
                    : mu * (d[i]-d[j]) / (e[i]-e[j]);
                T[i][j] = (B[i][j] * (1. + e[j]) - mu*d[j] - pj) / ij;
            }
        if constexpr (Project) {
            // Solver 6, elastic only. Project the 3 diagonal directions
            // and the symmetric/skew pair for each off-diagonal block
            // of the local Hessian. Keep the true stress, constraints
            // and positive mean-volume outer product unchanged.
            M3 diag{}, basis;
            double eigen[3];
            for (int i = 0; i < 3; ++i)
                for (int j = 0; j < 3; ++j) diag[3*i+j] = A[i][j];
            sym_eigen(diag, eigen, &basis);
            for (int k = 0; k < 3; ++k) if (eigen[k] < 0.)
                for (int i = 0; i < 3; ++i)
                    for (int j = 0; j < 3; ++j)
                        A[i][j] -= eigen[k] * basis[3*i+k] * basis[3*j+k];
            for (int i = 0; i < 3; ++i)
                for (int j = 0; j < 3; ++j) if (i != j) {
                    const double sum = std::max(0., B[i][j] + T[i][j]);
                    const double diff = std::max(0., B[i][j] - T[i][j]);
                    B[i][j] = .5 * (sum + diff);
                    T[i][j] = .5 * (sum - diff);
                }
        }
        double G[24], Z[24];
        rotate_t(V, g.data(), G);
        rotate(memory[q], g.data(), Z);
        for (int a = 0; a < 8; ++a) {
            const auto* x = G + 3*a;
            for (int i = 0; i < 3; ++i)
                for (int k = 0; k < 3; ++k)
                    volumeRow[3*a+i] += J[q] * U[3*i+k] * x[k] / (8. * s[k]);
            for (int b = a; b < 8; ++b) {
                const auto* y = G + 3*b;
                M3 block{};
                double z = 0.;
                for (int i = 0; i < 3; ++i) {
                    z += g[3*a+i] * Z[3*b+i];
                    for (int j = 0; j < 3; ++j) {
                        block[3*i+j] += A[i][j]*x[i]*y[j] + T[i][j]*x[j]*y[i];
                        block[4*i] += B[i][j]*x[j]*y[j];
                    }
                }
                const M3 K = mul3(mul3(U, block), transpose3(U));
                for (int i = 0; i < 3; ++i)
                    for (int j = 0; j < 3; ++j)
                        (*tangent)[24*(3*a+i)+3*b+j] += w * (K[3*i+j] - (i == j ? z : 0.));
            }
        }
    }
    for (int i = 0; i < 24; ++i) {
        if (!std::isfinite(force[i])) return false;
        if (tangent)
            for (int j = i; j < 24; ++j) {
                const double k = (*tangent)[24*i+j] + ref.volume * bulk * volumeRow[i] * volumeRow[j];
                if (!std::isfinite(k)) return false;
                (*tangent)[24*i+j] = (*tangent)[24*j+i] = k;
            }
    }
    return true;
}

// Positive part of the polar derivative at the element centre. In the principal frame of U = R^T F,
// dR_ij = (dF_ij - dF_ji)/(stretch_i + stretch_j). Differentiating R S adds the skew-mode
// energy V (stress_i + stress_j)/(2 (stretch_i + stretch_j)) (dF_ij - dF_ji)^2 to the
// frozen-R tangent. Compressive modes are omitted to keep CG positive definite. This is a
// quasi-Newton correction only (no change to internal force or to the Prony constitutive law).
struct SpinTangent {
    double row[3][24] = {};

    void build(const Reference& ref, const M3& r, const double u[24], double mu, double bulk) {
        double eps[3];
        M3 v;
        sym_eigen(strain(ref, r, u), eps, &v);
        const M3 rv = mul3(r, v);
        const double pressure = (bulk - 2. * mu / 3.) * (eps[0] + eps[1] + eps[2]);
        for (int k = 0; k < 3; ++k) {
            const int i = (k + 1) % 3, j = (k + 2) % 3;
            const double sum = eps[i] + eps[j];
            const double stress = pressure + mu * sum;
            const double scale = stress > 0. && sum > -2. ? std::sqrt(ref.volume * stress / (2. + sum)) : 0.;
            for (int c = 0; c < 8; ++c) {
                const auto grad = [&](int a) {
                    return ref.div[3*c]*v[a] + ref.div[3*c+1]*v[3+a] + ref.div[3*c+2]*v[6+a];
                };
                for (int a = 0; a < 3; ++a)
                    row[k][3*c+a] = scale * (rv[3*a+i] * grad(j) - rv[3*a+j] * grad(i));
            }
        }
    }

    void add(const double x[24], double y[24]) const {
        for (const auto& b : row) {
            double d = 0.;
            for (int i = 0; i < 24; ++i) d += b[i] * x[i];
            for (int i = 0; i < 24; ++i) y[i] += b[i] * d;
        }
    }

    void assemble(std::array<double, 576>& A) const {
        for (const auto& b : row)
            for (int i = 0; i < 24; ++i)
                for (int j = 0; j < 24; ++j) A[24*i+j] += b[i] * b[j];
    }
};

// Trilinear weights of the 8 corners at element-local coordinates t in [0, 1]^3.
inline void corner_weights(const double t[3], double w[8]) {
    for (int c = 0; c < 8; ++c) {
        double v = 1.;
        for (int a = 0; a < 3; ++a) v *= CORNER[c][a] ? t[a] : 1. - t[a];
        w[c] = v;
    }
}

}  // namespace resectionlab::physics::hex8
