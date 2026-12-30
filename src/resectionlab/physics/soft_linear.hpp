// Linear system: body projection, operator, preconditioner blocks and conjugate gradients.
// Part of soft.cpp, not a standalone header: soft.cpp includes it once, inside struct Soft::Impl, so the family still compiles as one
// unit with the same code and inlining.

    struct System {
        std::vector<hex8::Tangent> tangent;
        std::vector<hex8::SpinTangent> spin;
        std::vector<double> pmu, pkappa;            // per piece: effective shear and bulk moduli
        std::vector<std::uint8_t> fixed;            // per dof
        std::vector<double> diag;                   // per node: M / h^2 + far field (isotropic)
        double supportScale = 1.;                   // 1 + sum gamma_b r_b: supports carry the instantaneous modulus
        std::vector<Embedding> holdEmb, loadEmb, contactEmb;
        std::vector<std::uint8_t> contactActive;
    };

    // At a cut, a face query can coincide with a virtual node of a different
    // component. Evaluate shape functions in the recorded source element.
    Embedding witness(const Region& R, Vec3 rest, int piece, PieceRange* hint = nullptr) const {
        if (piece < 0) return embed(R, rest, hint);
        const auto e = eijk(R,R.pieces[piece].gid);
        const auto v = scene->to_voxel(rest);
        const double t[3] = {(v.x+.5)/R.s-e[0],(v.y+.5)/R.s-e[1],(v.z+.5)/R.s-e[2]};
        Embedding out;
        out.piece = piece;
        weigh(R,R.pieces[piece].gid,t,out.w);
        return out;
    }

    static Vec3 field_at(const Region& R, const Embedding& e, const std::vector<double>& x) {
        Vec3 u;
        for (int j=0; j<8; ++j) {
            const auto i = 3*R.pieces[e.piece].nodes[j];
            u = u + e.w[j]*Vec3{x[i],x[i+1],x[i+2]};
        }
        return u;
    }

    static double normal_motion(const Region& R, const ContactRow& row, const Embedding& e,
                                const std::vector<double>& u) {
        const auto& piece = R.pieces[static_cast<std::size_t>(e.piece)];
        double normal = 0.;
        for (int k = 0; k < 8; ++k) {
            const auto i = 3 * static_cast<std::size_t>(piece.nodes[k]);
            normal += e.w[k] * (row.normal.x * u[i] + row.normal.y * u[i + 1] + row.normal.z * u[i + 2]);
        }
        return normal;
    }

    // Only the independent eight-corner interpolations are parallel. Keep
    // decisions, pressure changes and line-search reductions in row order.
    void contact_motion(Region& R, const System& S, const std::vector<double>& u,
                        std::vector<double>& out) const {
        constexpr std::size_t chunk = 128;
        const auto n = R.contacts.size();
        if (n < 4 * chunk || lane(R).workers() < 2 || serialGaps) return;
        out.resize(n);
        lane(R).run((n + chunk - 1) / chunk, [&](std::size_t t) {
            auto end = std::min(n, (t + 1) * chunk);
            for (std::size_t c = t * chunk; c < end; ++c) {
                const auto& e = S.contactEmb[c];
                if (e.piece >= 0) out[c] = normal_motion(R, R.contacts[c], e, u);
            }
        });
    }

    double opposite(const Region& R, const ContactRow& row, const std::vector<double>& x) const {
        if (row.opposite < 0) return 0.;
        return physics::dot(row.normal,field_at(R,witness(R,row.otherRest,row.opposite),x));
    }

    // Eliminate the six body increments from the active penalty system.
    // D = M/dt² + J' k J, U = H' k J (H embeds the Hex8 displacement).
    // Cholesky whitening gives A - (U/L') (U/L')', applied only on the fine
    // grid. The existing multigrid hierarchy still preconditions A.
    struct BodyProjection {
        using Six = softsolve::Six;
        struct Block {
            std::array<Six,6> L{};
            Six rhs{}, candidate{};
            ImpactMetric* body = nullptr;
            std::map<std::size_t,Six> nodes;
            Six forward(Six a) const {
                for (int i = 0; i < 6; ++i) {
                    for (int j = 0; j < i; ++j) a[i] -= L[i][j]*a[j];
                    a[i] /= L[i][i];
                }
                return a;
            }
            void factor() {
                for (int i = 0; i < 6; ++i) for (int j = 0; j <= i; ++j) {
                    double v = L[i][j];
                    for (int k = 0; k < j; ++k) v -= L[i][k]*L[j][k];
                    L[i][j] = i == j ? std::sqrt(v) : v/L[j][j];
                }
                rhs = forward(rhs);
                for (auto& [dof, v] : nodes) v = forward(v);
            }
        };
        std::map<std::uint32_t,Block> blocks;
        std::vector<std::pair<Block*,Six>> rows;
        static double inner(const Six& a, const Six& b) {
            return std::inner_product(a.begin(),a.end(),b.begin(),0.);
        }
        void assemble(const Region& R, const System& S, std::vector<double>& rhs, softsolve::Values& values) {
            if (!std::any_of(R.contacts.begin(),R.contacts.end(),[](const auto& c){return bool(c.impact);})) return;
            rows.resize(R.contacts.size());
            for (std::size_t c = 0; c < rows.size(); ++c) {
                const auto& r = R.contacts[c];
                if (!r.impact) continue;
                auto [it,created] = blocks.try_emplace(r.impact->id);
                auto& block = it->second;
                if (created) {
                    block.L = r.impact->metric;
                    block.body = r.impact.get();
                }
                const auto n = r.normal, t = cross(r.arm,n);
                const Six a{n.x,n.y,n.z,t.x,t.y,t.z};
                rows[c] = {&block,a};
                const auto& e = S.contactEmb[c];
                if (e.piece < 0) continue;
                const auto moment = cross(r.arm,r.drag);
                const Six drag{r.drag.x,r.drag.y,r.drag.z,moment.x,moment.y,moment.z};
                for (int i = 0; i < 6; ++i) block.rhs[i] -= drag[i];
                if (!S.contactActive[c]) continue;
                for (int i = 0; i < 6; ++i) {
                    const double k = r.stiffness*a[i];
                    block.rhs[i] += k*r.gap;
                    for (int j = 0; j <= i; ++j) block.L[i][j] += k*a[j];
                }
                for (int j = 0; j < 8; ++j) for (int d = 0; d < 3; ++d) {
                    auto& v = block.nodes[3*R.pieces[e.piece].nodes[j]+d];
                    const double k = r.stiffness*e.w[j]*a[d];
                    for (int i = 0; i < 6; ++i) v[i] += k*a[i];
                }
            }
            for (auto& [id,b] : blocks) {
                b.factor();
                if (!b.nodes.empty()) {
                    values.projection.emplace_back(b.nodes.begin(),b.nodes.end());
                    for (const auto& [dof,v] : b.nodes) rhs[dof] += inner(v,b.rhs);
                }
            }
            for (auto& [block,a] : rows) if (block) a = block->forward(a);
        }
        void recover(const std::vector<double>& x, std::vector<double>& shift) {
            if (rows.empty()) return;
            shift.resize(rows.size());
            std::map<const Block*,Six> z;
            for (auto& [id,b] : blocks) {
                auto& q = z[&b];
                q = b.rhs;
                for (const auto& [dof,v] : b.nodes)
                    for (int i = 0; i < 6; ++i) q[i] += v[i]*x[dof];
                b.candidate = q;
                for (int i = 5; i >= 0; --i) {
                    for (int j = i+1; j < 6; ++j) b.candidate[i] -= b.L[j][i]*b.candidate[j];
                    b.candidate[i] /= b.L[i][i];
                }
            }
            for (std::size_t c = 0; c < rows.size(); ++c)
                if (rows[c].first) shift[c] = inner(rows[c].second,z.at(rows[c].first));
        }
        // The reduced curvature omits the squared distance of the old
        // rigid increment to the conditional minimizer at the old x.
        double curvature(const std::vector<double>& from) const {
            double extra = 0.;
            for (const auto& [id,b] : blocks) {
                auto d = b.rhs;
                for (const auto& [i,v] : b.nodes)
                    for (int j=0; j<6; ++j) d[j] += v[j]*from[i];
                for (int j=0; j<6; ++j) for (int i=j; i<6; ++i) d[j] -= b.L[i][j]*b.body->increment[i];
                extra += inner(d,d);
            }
            return extra;
        }
        void accept(double alpha) const {
            for (const auto& [id,b] : blocks) {
                auto& d = b.body->increment;
                for (int j=0; j<6; ++j) d[j] = alpha*b.candidate[j]+(1.-alpha)*d[j];
                b.body->projected = true;
            }
        }
    };

    void gather(const Region& R, const Piece& p, const std::vector<double>& x, double out[24]) const {
        for (int c = 0; c < 8; ++c) {
            const auto n = static_cast<std::size_t>(p.nodes[static_cast<std::size_t>(c)]);
            out[3 * c] = x[3 * n];
            out[3 * c + 1] = x[3 * n + 1];
            out[3 * c + 2] = x[3 * n + 2];
        }
    }

    void scatter(const Piece& p, const double in[24], std::vector<double>& y) const {
        for (int c = 0; c < 8; ++c) {
            const auto n = static_cast<std::size_t>(p.nodes[static_cast<std::size_t>(c)]);
            y[3 * n] += in[3 * c];
            y[3 * n + 1] += in[3 * c + 1];
            y[3 * n + 2] += in[3 * c + 2];
        }
    }

    // y = A x (fixed dofs of x are taken as given).
    // y = A x on the dofs of component ``comp`` (-1: every component); other entries of y are left alone.
    void apply(const Region& R, const System& S, const std::vector<HoldSpring>& holds, const std::vector<double>& x,
               std::vector<double>& y, int comp = -1) const {
        if (comp < 0) {
            for (std::size_t c = 0; c < R.compNodes.size(); ++c) apply(R, S, holds, x, y, static_cast<int>(c));
            return;
        }
        const auto& nodes = R.compNodes[static_cast<std::size_t>(comp)];
        for (auto n : nodes) y[3 * static_cast<std::size_t>(n)] = y[3 * static_cast<std::size_t>(n) + 1] = y[3 * static_cast<std::size_t>(n) + 2] = 0.;
        double xl[24], yl[24];
        // Nonlinear residuals assemble the internal force separately.
        if (S.tangent.empty()) for (auto pi : R.compPieces[static_cast<std::size_t>(comp)]) {
            const auto p = static_cast<std::size_t>(pi);
            const auto& piece = R.pieces[p];
            gather(R, piece, x, xl);
            hex8::apply(piece.reference(R.ref), R.rot[p], S.pmu[p], S.pkappa[p], xl, yl);
            if (!S.spin.empty()) S.spin[p].add(xl, yl);
            scatter(piece, yl, y);
        }
        for (auto ni : nodes) {
            const auto n = static_cast<std::size_t>(ni);
            const double d = S.diag[n], k = S.supportScale;
            const auto& s = R.slide[n];
            const double a = x[3 * n], b = x[3 * n + 1], c = x[3 * n + 2];
            y[3 * n] += d * a + k * (s[0] * a + s[1] * b + s[2] * c);
            y[3 * n + 1] += d * b + k * (s[3] * a + s[4] * b + s[5] * c);
            y[3 * n + 2] += d * c + k * (s[6] * a + s[7] * b + s[8] * c);
            if (!R.coupleLabel.empty() && n < R.couple.size()) {
                const auto& q = R.couple[n];
                y[3 * n] += q[0] * a + q[1] * b + q[2] * c;
                y[3 * n + 1] += q[3] * a + q[4] * b + q[5] * c;
                y[3 * n + 2] += q[6] * a + q[7] * b + q[8] * c;
            }
        }
        for (std::size_t h = 0; h < holds.size(); ++h) {
            const auto& e = S.holdEmb[h];
            if (e.piece < 0) continue;
            const auto& piece = R.pieces[static_cast<std::size_t>(e.piece)];
            if (R.component[static_cast<std::size_t>(piece.nodes[0])] != comp) continue;
            double ux = 0., uy = 0., uz = 0.;
            for (int c = 0; c < 8; ++c) {
                const auto n = static_cast<std::size_t>(piece.nodes[static_cast<std::size_t>(c)]);
                ux += e.w[c] * x[3 * n]; uy += e.w[c] * x[3 * n + 1]; uz += e.w[c] * x[3 * n + 2];
            }
            if (holds[h].slides || holds[h].opens) {
                const Vec3 f = resisted(holds[h], {ux, uy, uz});
                for (int c = 0; c < 8; ++c) {
                    const auto n = 3 * static_cast<std::size_t>(piece.nodes[static_cast<std::size_t>(c)]);
                    y[n] += e.w[c] * f.x; y[n + 1] += e.w[c] * f.y; y[n + 2] += e.w[c] * f.z;
                }
                continue;
            }
            const double k = holds[h].stiffness;
            for (int c = 0; c < 8; ++c) {
                const auto n = static_cast<std::size_t>(piece.nodes[static_cast<std::size_t>(c)]);
                y[3 * n] += k * e.w[c] * ux; y[3 * n + 1] += k * e.w[c] * uy; y[3 * n + 2] += k * e.w[c] * uz;
            }
        }
        for (std::size_t r = 0; r < R.contacts.size(); ++r) {
            if (!S.contactActive[r]) continue;
            const auto& e = S.contactEmb[r];
            if (e.piece < 0) continue;
            const auto& row = R.contacts[r];
            const auto& piece = R.pieces[static_cast<std::size_t>(e.piece)];
            if (row.opposite >= 0) {
                const auto z = witness(R,row.otherRest,row.opposite);
                const auto f = row.stiffness * physics::dot(row.normal,field_at(R,e,x)-field_at(R,z,x));
                for (const auto* side : {&e,&z}) {
                    const auto& nodes = R.pieces[side->piece].nodes;
                    if (R.component[nodes[0]] != comp) continue;
                    for (int j=0; j<8; ++j) {
                        const int i = 3*nodes[j];
                        const auto v = ((side == &e ? f : -f)*side->w[j])*row.normal;
                        y[i] += v.x; y[i+1] += v.y; y[i+2] += v.z;
                    }
                }
                continue;
            }
            if (R.component[static_cast<std::size_t>(piece.nodes[0])] != comp) continue;
            double un = 0.;
            for (int c = 0; c < 8; ++c) {
                const auto n = static_cast<std::size_t>(piece.nodes[static_cast<std::size_t>(c)]);
                un += e.w[c] * (row.normal.x * x[3 * n] + row.normal.y * x[3 * n + 1] + row.normal.z * x[3 * n + 2]);
            }
            const double k = row.stiffness * un;
            for (int c = 0; c < 8; ++c) {
                const auto n = static_cast<std::size_t>(piece.nodes[static_cast<std::size_t>(c)]);
                y[3 * n] += k * e.w[c] * row.normal.x; y[3 * n + 1] += k * e.w[c] * row.normal.y; y[3 * n + 2] += k * e.w[c] * row.normal.z;
            }
        }
    }

    // The 3x3 block Jacobi preconditioner (inverted blocks; fixed dofs decoupled).
    std::vector<M3> blocks(const Region& R, const System& S, const std::vector<HoldSpring>& holds) const {
        const std::size_t N = R.nodeLattice.size();
        std::vector<M3> b(N, M3{});
        for (std::size_t p = 0; p < R.pieces.size(); ++p) {
            const auto& piece = R.pieces[p];
            const auto& r = R.rot[p];
            for (int c = 0; c < 8; ++c) {
                M3 local{};
                for (int i = 0; i < 3; ++i)
                    for (int j = 0; j < 3; ++j)
                        local[static_cast<std::size_t>(3 * i + j)] =
                            S.pmu[p] * piece.reference(R.ref).kdev[static_cast<std::size_t>(24 * (3 * c + i) + 3 * c + j)] +
                            S.pkappa[p] * R.ref.volume * R.ref.div[static_cast<std::size_t>(3 * c + i)] * R.ref.div[static_cast<std::size_t>(3 * c + j)];
                const M3 g = hex8::mul3(hex8::mul3(r, local), hex8::transpose3(r));
                auto& t = b[static_cast<std::size_t>(piece.nodes[static_cast<std::size_t>(c)])];
                for (int k = 0; k < 9; ++k) t[static_cast<std::size_t>(k)] += g[static_cast<std::size_t>(k)];
            }
        }
        for (std::size_t n = 0; n < N; ++n) {
            for (int k = 0; k < 9; ++k) b[n][static_cast<std::size_t>(k)] += S.supportScale * R.slide[n][static_cast<std::size_t>(k)];
            if (!R.coupleLabel.empty() && n < R.couple.size())
                for (int k = 0; k < 9; ++k) b[n][static_cast<std::size_t>(k)] += R.couple[n][static_cast<std::size_t>(k)];
            for (int i = 0; i < 3; ++i) b[n][static_cast<std::size_t>(4 * i)] += S.diag[n];
        }
        for (std::size_t h = 0; h < holds.size(); ++h) {
            const auto& e = S.holdEmb[h];
            if (e.piece < 0) continue;
            const auto& piece = R.pieces[static_cast<std::size_t>(e.piece)];
            for (int c = 0; c < 8; ++c)
                for (int i = 0; i < 3; ++i)
                    b[static_cast<std::size_t>(piece.nodes[static_cast<std::size_t>(c)])][static_cast<std::size_t>(4 * i)] += holds[h].stiffness * e.w[c] * e.w[c];
        }
        for (std::size_t r = 0; r < R.contacts.size(); ++r) {
            if (!S.contactActive[r] || S.contactEmb[r].piece < 0) continue;
            const auto& e = S.contactEmb[r];
            const auto& row = R.contacts[r];
            const double nv[3] = {row.normal.x, row.normal.y, row.normal.z};
            const auto& piece = R.pieces[static_cast<std::size_t>(e.piece)];
            for (int c = 0; c < 8; ++c)
                for (int i = 0; i < 3; ++i)
                    for (int j = 0; j < 3; ++j)
                        b[static_cast<std::size_t>(piece.nodes[static_cast<std::size_t>(c)])][static_cast<std::size_t>(3 * i + j)] +=
                            row.stiffness * e.w[c] * e.w[c] * nv[i] * nv[j];
        }
        for (std::size_t n = 0; n < N; ++n) {
            auto& m = b[n];
            for (int i = 0; i < 3; ++i)
                if (S.fixed[3 * n + static_cast<std::size_t>(i)])
                    for (int j = 0; j < 3; ++j) {
                        m[static_cast<std::size_t>(3 * i + j)] = i == j ? 1. : 0.;
                        m[static_cast<std::size_t>(3 * j + i)] = i == j ? 1. : 0.;
                    }
            const double d = hex8::det3(m);
            if (std::fabs(d) > 0. && std::isfinite(d)) {
                m = hex8::inverse3(m);
            } else {
                M3 inv{};
                for (int i = 0; i < 3; ++i) {
                    const double v = m[static_cast<std::size_t>(4 * i)];
                    inv[static_cast<std::size_t>(4 * i)] = v != 0. ? 1. / v : 1.;
                }
                m = inv;
            }
        }
        return b;
    }

    static double dot(const std::vector<double>& a, const std::vector<double>& b) {
        double s = 0.;
        for (std::size_t i = 0; i < a.size(); ++i) s += a[i] * b[i];
        return s;
    }

    void solver_topology(Region& R, Pool& workers) const {
        const auto P = R.pieces.size(), N = R.nodeLattice.size();
        if (!R.solverTopo) {
            std::vector<std::array<std::int32_t, 8>> pn(P);
            std::vector<std::array<std::int64_t, 3>> pe(P), np(N);
            for (std::size_t q = 0; q < P; ++q) {
                pn[q] = R.pieces[q].nodes;
                pe[q] = eijk(R, R.pieces[q].gid);
            }
            for (std::size_t n = 0; n < N; ++n) {
                const auto id = R.nodeLattice[n];
                np[n] = {id / (R.NL[1] * R.NL[2]), (id / R.NL[2]) % R.NL[1], id % R.NL[2]};
            }
            R.solver->topology(R.ref, std::move(pn), std::move(pe), std::move(np), R.component,
                               static_cast<std::int32_t>(R.compNodes.size()), workers, fullRebuild);
            R.solverTopo = true;
        }
    }

    // A detached, unloaded, massless piece is held by the unsupported-body rule. An obstacle
    // can carry it at zero force: project the rigid translation onto the contact half-spaces
    // in row order. A squeeze with no feasible translation falls through to the elastic system.
    // The clearance allowance is solely for roundoff in the 8 corner products.
    static bool carry(const Region& R, const System& S, const std::vector<std::size_t>& rows, Vec3& shift) {
        struct Plane { Vec3 n; double gap, pad; };
        std::vector<Plane> planes;
        for (auto c : rows) {
            const auto& e = S.contactEmb[c];
            const auto& row = R.contacts[c];
            const auto& piece = R.pieces[e.piece];
            double gap = row.gap, scale = std::fabs(gap);
            for (int k = 0; k < 8; ++k) {
                const auto i = 3 * piece.nodes[k];
                const Vec3 u{R.u[i], R.u[i + 1], R.u[i + 2]};
                gap += e.w[k] * physics::dot(u, row.normal);
                scale += e.w[k] * norm(u);
            }
            // Honour an explicitly cold row's first activation (including a one-round budget).
            if (!S.contactActive[c] && gap < 0.) return false;
            planes.push_back({row.normal, gap, 64 * std::numeric_limits<double>::epsilon() * (1. + scale)});
        }
        for (int sweep = 0; sweep < 32; ++sweep) {
            bool clear = true;
            for (const auto& plane : planes) {
                const double gap = plane.gap + physics::dot(shift, plane.n);
                if (gap >= 0.) continue;
                clear = false;
                shift = shift + (plane.pad - gap) * plane.n;
            }
            if (clear) return true;
        }
        return false;
    }

    // A unit Newton step across a contact kink can overshoot far enough to oscillate
    // between two pressure sets. Minimise the actual piecewise quadratic along that
    // step. The current matrix contains k*g for active rows: replace that term with
    // k*min(g,0) in the directional derivative. Only trial iterates are damped. The
    // chosen set must still be solved, and every row checked, before accepting it.
    bool damp(Region& R, const System& S, const std::vector<double>& b,
              const std::vector<double>& from, std::vector<double>& x, const std::vector<double>& oldShift,
              const std::vector<double>& newShift, double extra, double& alpha) const {
        struct Crossing { double start, slope, k; bool active; };
        std::vector<Crossing> crossings;
        std::vector<double> first, last;
        contact_motion(R, S, from, first);
        contact_motion(R, S, x, last);
        for (std::size_t c = 0; c < R.contacts.size(); ++c) {
            const auto& e = S.contactEmb[c];
            if (e.piece < 0) continue;
            const auto& row = R.contacts[c];
            const auto gap = [&](const auto& u, const auto& motion) {
                const double normal = motion.empty() ? normal_motion(R, row, e, u) : motion[c];
                return normal + row.gap - opposite(R,row,u);
            };
            const double g0 = gap(from, first) - (oldShift.empty() ? 0. : oldShift[c]);
            const double g1 = gap(x, last) - (newShift.empty() ? 0. : newShift[c]);
            const bool active = S.contactActive[c] != 0;
            if ((g0 < 0.) != active || (g1 < 0.) != active)
                crossings.push_back({g0, g1 - g0, row.stiffness, active});
        }
        if (crossings.empty()) return false;
        std::vector<double> d(x.size()), ad, ax;
        for (std::size_t i = 0; i < d.size(); ++i) d[i] = x[i] - from[i];
        // Two independent regions may need a line search at the same time.
        // Each Pool permits one caller, including for these extra products.
        R.solver->apply(d, ad, lane(R));
        R.solver->apply(x, ax, lane(R));
        for (std::size_t i = 0; i < ax.size(); ++i) ax[i] -= b[i];
        const double curvature = dot(d, ad) + extra, end = dot(d, ax);
        const auto derivative = [&](double alpha) {
            double value = end + (alpha - 1.) * curvature;
            for (const auto& row : crossings) {
                const double gap = row.start + alpha * row.slope;
                if ((gap < 0.) != row.active) value += (row.active ? -row.k : row.k) * gap * row.slope;
            }
            return value;
        };
        if (!(derivative(1.) > 0. && derivative(0.) < 0.)) return false;
        double lo = 0., hi = 1.;
        for (int pass = 0; pass < 48; ++pass) {
            const double mid = (lo + hi) * .5;
            if (derivative(mid) > 0.) hi = mid;
            else lo = mid;
        }
        alpha = hi;
        for (std::size_t i = 0; i < x.size(); ++i) x[i] = from[i] + hi * d[i];
        return true;
    }

    // S18. Both regional hierarchies retain their own edge, material and
    // preconditioner. The fine operator subtracts the two transpose cross
    // terms of the same point spring. A single PCG recurrence for both
    // blocks enforces reciprocity also on the first tick of a moving hold.
    struct Block {
        Region& r;
        std::vector<double> x, b, residual, direction, product, z;
        std::vector<std::uint8_t> fixed;
        std::vector<Embedding> contacts;
        bool finish=false;
        int iterations=0;
        double relative=0.;
        explicit Block(Region& r):r(r) {}
    };

    void cross_terms(const Block& a, const Block& b, const std::vector<double>& x, std::vector<double>& y) const {
        for (const auto& p : a.r.seam)
            transpose_add(a.r,p.self,-1.*traction(p,sample_field(b.r,p.partner,x)),y);
    }

    bool paired_cg(Block& A, Block& B, const SoftParameters& params, bool cold) {
        using Field=std::vector<double>;
        const auto product=[&](Field Block::*v) {
            A.r.solver->apply(A.*v,A.product,*pool);
            B.r.solver->apply(B.*v,B.product,*pool);
            cross_terms(A,B,B.*v,A.product);
            cross_terms(B,A,A.*v,B.product);
        };
        const auto inner=[&](Field Block::*a, Field Block::*b) {
            return dot(A.*a,A.*b)+dot(B.*a,B.*b);
        };
        for (auto* p : {&A,&B}) {
            p->direction=p->x;
            for (std::size_t i=0;i<p->x.size();++i) if (!p->fixed[i]) {
                p->direction[i]=0.;
                if (cold) p->x[i]=0.;
            }
        }
        // As for the one-body solve the scale excludes prescribed DOFs.
        product(&Block::direction);
        double scale=0.;
        for (auto* p : {&A,&B}) {
            p->residual.resize(p->x.size());
            for (std::size_t i=0;i<p->x.size();++i) if (!p->fixed[i]) {
                const double f=p->b[i]-p->product[i];
                scale+=f*f;
            }
        }
        product(&Block::x);
        for (auto* p : {&A,&B}) for (std::size_t i=0;i<p->x.size();++i)
            p->residual[i]=p->fixed[i]?0.:p->b[i]-p->product[i];
        if (scale==0.) scale=inner(&Block::residual,&Block::residual);
        if (scale==0.) scale=1.;
        double previous=0.;
        for (int k=0;;++k) {
            const double rr=inner(&Block::residual,&Block::residual);
            A.relative=B.relative=std::sqrt(rr/scale);
            if (!std::isfinite(A.relative)) return false;
            if (A.relative<=params.tolerance) return true;
            if (k>=params.maxIterations) return false;
            for (auto* p : {&A,&B}) {
                ++p->iterations;
                p->r.solver->precondition(p->residual,p->z,*pool,cold && k==0);
            }
            const double rz=inner(&Block::residual,&Block::z);
            if (!(rz>0.)) return false;
            const double beta=k?rz/previous:0.;
            previous=rz;
            for (auto* p : {&A,&B}) for (std::size_t i=0;i<p->x.size();++i)
                p->direction[i]=p->fixed[i]?0.:p->z[i]+beta*p->direction[i];
            product(&Block::direction);
            const double pap=inner(&Block::direction,&Block::product);
            if (!(pap>0.)) return false;
            const double alpha=rz/pap;
            for (auto* p : {&A,&B}) for (std::size_t i=0;i<p->x.size();++i) if (!p->fixed[i]) {
                p->x[i]+=alpha*p->direction[i];
                p->residual[i]-=alpha*p->product[i];
            }
        }
    }

    // Minimise the joint energy along a Newton direction that crosses
    // unilateral kinks. The exact derivative uses k min(g,0), including
    // contacts currently absent from the assembled operator.
    bool update_pair(Block& A, Block& B, const std::array<std::vector<double>,2>& start) {
        struct Crossing { double g, dg, k; bool active; };
        std::vector<Crossing> rows;
        bool changed=false;
        int side=0;
        for (auto* p : {&A,&B}) {
            const auto& from=start[side++];
            p->direction=p->x;
            for (std::size_t i=0;i<p->x.size();++i) p->direction[i]-=from[i];
            for (std::size_t c=0;c<p->contacts.size();++c) {
                const auto& e=p->contacts[c];
                if (e.piece<0) continue;
                const auto& row=p->r.contacts[c];
                const double g0=row.gap+physics::dot(row.normal,sample_field(p->r,e,from));
                const double g1=row.gap+physics::dot(row.normal,sample_field(p->r,e,p->x));
                changed |= (g1<0.)!=row.active;
                if ((g0<0.)!=row.active || (g1<0.)!=row.active)
                    rows.push_back({g0,g1-g0,row.stiffness,row.active});
            }
        }
        if (!changed) return false;
        double curvature=0.;
        for (auto* p : {&A,&B}) {
            const auto& other=p==&A?B:A;
            p->r.solver->apply(p->direction,p->product,*pool);
            cross_terms(*p,other,other.direction,p->product);
            curvature+=dot(p->direction,p->product);
        }
        auto derivative=[&](double t){
            double slope=(t-1.)*curvature;
            for (auto row : rows) {
                const double gap=row.g+t*row.dg;
                if ((gap<0.)!=row.active) slope+=(row.active?-row.k:row.k)*gap*row.dg;
            }
            return slope;
        };
        double lo=0., hi=1.;
        if (derivative(1.)>0. && derivative(0.)<0.) for (int i=0;i<48;++i) {
            const double t=(lo+hi)*.5;
            if (derivative(t)>0.) hi=t; else lo=t;
        }
        side=0;
        for (auto* p : {&A,&B}) {
            const auto& from=start[side++];
            if (hi<1.) for (std::size_t i=0;i<p->x.size();++i) p->x[i]=from[i]+hi*p->direction[i];
            for (std::size_t c=0;c<p->contacts.size();++c) {
                const auto& e=p->contacts[c];
                auto& row=p->r.contacts[c];
                row.active=e.piece>=0 && row.gap+physics::dot(row.normal,sample_field(p->r,e,p->x))<0.;
            }
        }
        return true;
    }
