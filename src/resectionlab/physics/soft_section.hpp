// Section revision 1. Integrate a trilinear elasticity element only over the retained
// physical volume. Condense nine incompatible displacement modes (as in hex8.hpp),
// subtracting the mean of each mode's gradient so a homogeneous strain passes the
// patch test on a clipped element too. Called on topology change, never per iteration.
#pragma once

#include "hex8.hpp"
#include "section.hpp"

namespace resectionlab::physics::hex8 {

inline Reference section_reference(const Reference& parent, const Section& sheet,
                                   std::uint64_t bits, double nu) {
    // Each gradient is multilinear. Its products need at most second powers of each
    // coordinate. Exact integral of those products over each clipped sample prism.
    double moment[8][8] = {};
    for (auto m = bits; m; m &= m-1) {
        const int sub = __builtin_ctzll(m);
        const auto clip = sheet.clip(sub);
        double q[] = {(sub/16-1.5)*.25, ((sub/4)%4-1.5)*.25, (sub%4-1.5)*.25};
        q[sheet.axis] += clip.shift;
        double h[] = {.25,.25,.25};
        h[sheet.axis] *= clip.fill;
        double x[3][4];
        for (int i=0; i<3; ++i) {
            x[i][0] = 1.;
            x[i][1] = x[i][2] = q[i];
            x[i][3] = q[i]*q[i]+h[i]*h[i]/12.;
        }
        for (int i=0; i<7; ++i) for (int j=0; j<7; ++j) {
            const double v = x[0][(i&1)+2*(j&1)] * x[1][((i>>1)&1)+(j&2)] * x[2][(i>>2)+2*(j>>2)];
            moment[i][j] += v * clip.fill * (parent.volume/64.);
        }
    }
    // Basis monomials indexed by a bit per axis present in the product.
    const auto inv = inverse3(parent.edges);
    double b[33][7] = {};
    for (int c=0; c<8; ++c) for (int a=0; a<3; ++a) {
        const int u = (a+1)%3, v = (a+2)%3;
        const double su = 2*CORNER[c][u]-1, sv = 2*CORNER[c][v]-1;
        for (int d=0; d<3; ++d) {
            const double w = (2*CORNER[c][a]-1) * inv[3*a+d];
            auto& r = b[3*c+d];
            r[0] += .25*w;
            r[1<<u] += .5*su*w;
            r[1<<v] += .5*sv*w;
            r[(1<<u)+(1<<v)] += su*sv*w;
        }
    }
    for (int a=0; a<3; ++a) for (int d=0; d<3; ++d) {
        auto& row = b[24+3*a+d];
        row[1<<a] = inv[3*a+d];
        row[0] = -row[1<<a]*moment[0][1<<a]/moment[0][0];
    }
    double gram[33][33] = {};
    for (int i=0; i<33; ++i) {
        double integrated[7] = {};
        for (int k=0; k<7; ++k) for (int j=0; j<7; ++j) integrated[j] += b[i][k]*moment[k][j];
        for (int j=0; j<33; ++j) for (int k=0; k<7; ++k) gram[i][j] += integrated[k]*b[j][k];
    }
    const double lambda = lame_to_bulk(1.,nu)-2./3.;
    double K[33][33] = {};
    for (int i=0; i<33; ++i) for (int j=i; j<33; ++j) {
        const int a = i-i%3, b = j-j%3;
        double v = gram[a+j%3][b+i%3] + lambda*gram[i][j];
        if (i%3 == j%3) for (int d=0; d<3; ++d) v += gram[a+d][b+d];
        K[i][j] = K[j][i] = v;
    }
    for (int k=32; k>=24; --k) {
        if (!(K[k][k] > 0.)) throw std::invalid_argument("PHYSICS_SOFT_INVALID: singular section");
        for (int i=0; i<k; ++i) {
            const double a = K[i][k]/K[k][k];
            for (int j=i; j<k; ++j) K[i][j] -= a*K[j][k];
        }
    }
    // The full condensed elasticity is scaled by mu, with no separate centre bulk term.
    Reference ref = parent;
    for (int i=0; i<24; ++i) for (int j=i; j<24; ++j)
        ref.kdev[24*i+j] = ref.kdev[24*j+i] = K[i][j];
    // Nodes round a cell with next to none of the sheet are held by nothing and flew by up to 12.6 mm in a tick under a grip. A cell
    // that holds less than 1 % resists bending as that much of a full cell would. A uniform strain or a turn costs nothing, so the
    // sheet's own stretch stays what its material gives it. The level is ASSUMED: at .3 % the nodes still fly, at 1 % they move by about
    // a cell and no coupon changes by more than .42 %, at 3 % by .89 %.
    const double lack = .01 - moment[0][0]/parent.volume;
    if (lack > 0.) {
        double hold[24][24];
        for (int i=0; i<24; ++i) for (int j=0; j<24; ++j)
            hold[i][j] = lack*(parent.kdev[24*i+j] + lame_to_bulk(1.,nu)*parent.volume*parent.div[i]*parent.div[j]);
        // Only what no uniform strain or rigid motion of the cell contains.
        const auto bent = [](double* v, int stride) {
            for (int d=0; d<3; ++d) {
                double c[4] = {};
                for (int a=0; a<8; ++a) {
                    const double x = v[(3*a+d)*stride];
                    c[0] += x/8.;
                    for (int k=0; k<3; ++k) c[k+1] += (CORNER[a][k] ? x : -x)/8.;
                }
                for (int a=0; a<8; ++a) {
                    double part = c[0];
                    for (int k=0; k<3; ++k) part += CORNER[a][k] ? c[k+1] : -c[k+1];
                    v[(3*a+d)*stride] -= part;
                }
            }
        };
        for (int i=0; i<24; ++i) bent(hold[i], 1);
        for (int j=0; j<24; ++j) bent(&hold[0][j], 24);
        for (int i=0; i<24; ++i) for (int j=0; j<24; ++j) ref.kdev[24*i+j] += .5*(hold[i][j]+hold[j][i]);
    }
    // The part's rotation and strain are read over its own material. Read at the centre of the cell, a cell that holds only
    // a corner of the sheet takes its rotation from nodes that no material holds, and its solve never settles.
    for (int i=0; i<24; ++i) {
        double sum = 0.;
        for (int k=0; k<7; ++k) sum += b[i][k]*moment[0][k];
        ref.div[i] = sum/moment[0][0];
    }
    return ref;
}

inline void rotated_stiffness(const Reference& ref, const M3& r, double mu, double bulk,
                              std::array<double,576>& out) {
    const auto rt = transpose3(r);
    for (int a=0; a<8; ++a) for (int b=a; b<8; ++b) {
        M3 k;
        for (int i=0; i<3; ++i) for (int j=0; j<3; ++j) {
            const int c = 3*a+i, d = 3*b+j;
            k[3*i+j] = mu*ref.kdev[24*c+d] + bulk*ref.volume*ref.div[c]*ref.div[d];
        }
        const auto g = mul3(mul3(r,k),rt);
        for (int i=0; i<3; ++i) for (int j=0; j<3; ++j)
            out[24*(3*a+i)+3*b+j] = out[24*(3*b+j)+3*a+i] = g[3*i+j];
    }
}

}  // namespace resectionlab::physics::hex8
