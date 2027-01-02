// The implicit step of one region.
// Part of soft.cpp, not a standalone header: soft.cpp includes it once, inside struct Soft::Impl, so the family still compiles as one
// unit with the same code and inlining.

    // One tick (``statics`` false) or one iterate of the settle (``statics`` true: a proximal step of ``settleH``
    // seconds about the last iterate, no viscous terms, the equilibrium moduli, components without support held, velocities
    // zero, no Prony update or exposure).
    void step(Region& R, double dt, const SoftParameters& params, Vec3 gravity, bool statics = false, double settleH = 0.,
              std::vector<double>* trial = nullptr, const std::vector<PointLoad>* reactions = nullptr, bool guarded = false,
              const MaterialGrid* sweep = nullptr, Block* block = nullptr) {

        auto& rep = R.report;
        rep = RegionReport();
        rep.region = R.in->name;
        const bool ogden = R.in->ogden();
        rep.materialLaw = R.in->materialLaw;
        rep.fringeAdded = R.added;
        rep.fringeRemoved = R.removed;
        rep.budgetDropped = R.dropped;
        rep.fringeMs = R.fringeMs;
        rep.prepareMs = R.prepareMs;
        rep.waitMs = R.waitMs;
        rep.installTick = R.pending.due;
        rep.installed = R.installed;
        rep.lateInstall = R.late;
        rep.preparedGraph = R.preparedGraph;
        if (!trial || (R.paired && (!block || block->finish))) {
            R.prepareMs = R.waitMs = 0.;
            R.installed = R.late = R.preparedGraph = false;
            R.added = R.removed = R.dropped = 0;
            R.fringeMs = 0.;
        }
        const double tStep = now_ms();
        const std::size_t N = R.nodeLattice.size(), P = R.pieces.size(), B = R.ratios.size();
        rep.pieces = static_cast<std::int64_t>(P);
        rep.nodes = static_cast<std::int64_t>(N);
        rep.elements = R.elements;
        rep.splitElements = rep.pieces - rep.elements;
        if (!P) {
            rep.holds.clear();
            for (auto& row : R.contacts) row.active = false;
            rep.contactForces.assign(R.contacts.size(), 0.);
            return;
        }
        // Exactly at rest with nothing applied: the step would return the same zeros (R = I, b = 0, x = 0, z = 0);
        // skip it.
        const bool over = on_field(R) && R.under.size() == 3 * N, part = R.isField && R.share.size() == P;
        const auto link = over ? edge_springs(R) : std::vector<double>{};
        const auto none = [](const std::vector<double>& x) { return std::all_of(x.begin(), x.end(), [](double v) { return v == 0.; }); };
        if ((!over || (none(R.under) && R.pull.empty())) && (!part || (none(R.hat) && none(R.outer))) && !(R.paired && trial) && (!reactions || reactions->empty()) && R.loads.empty() && R.holds.empty() && R.dirichlet.empty() && R.contacts.empty() &&
            ((gravity.x == 0. && gravity.y == 0. && gravity.z == 0.) ||
             std::all_of(R.nodeWeightKg.begin(), R.nodeWeightKg.end(), [](double m) { return m == 0.; })) &&
            std::all_of(R.u.begin(), R.u.end(), [](double v) { return v == 0.; }) &&
            std::all_of(R.v.begin(), R.v.end(), [](double v) { return v == 0.; }) &&
            std::all_of(R.pieces.begin(), R.pieces.end(), [](const Piece& p) {
                return std::all_of(p.z.begin(), p.z.end(), [](double v) { return v == 0.; });
            })) {
            rep.solved = true;
            if (trial) *trial = R.u;
            return;
        }
        rep.solved = true;
        std::vector<double> gamma(B);
        double gsum = 0.;
        for (std::size_t b = 0; b < B && !statics; ++b) {
            gamma[b] = R.taus[b] / (R.taus[b] + dt);
            gsum += gamma[b] * R.ratios[b];
        }
        System S;
        S.pmu.resize(P);
        S.pkappa.resize(P);
        R.rot.resize(P);
        std::vector<double> rhs(3 * N, 0.);
        std::vector<double> softer, spring;   // failure 7: the elements that left the cover
        if (!R.leaving.empty()) lead_back(R, softer, spring);
        // Failure 7: tissue with creep also resists the rate of its shear, so that it slides back over several ticks. An elastic
        // region does where it declares a viscosity.
        const double viscous = ogden || statics ? 0. : B ? (keeps_state(R, params) ? VISCOUS_S / dt : 0.) : R.in->viscositySeconds / dt;
        // Rotations and element forces in parallel (each piece writes its own outputs), scattered in piece order.
        std::vector<double> force(24 * P);
        std::vector<softsolve::Mat24> sectionK;
        if (!scene->sections().empty() && std::any_of(R.pieces.begin(), R.pieces.end(),
                [](const auto& p) { return bool(p.section); })) sectionK.resize(P);
        const auto linearize = [&](const std::vector<double>& at) {
            lane(R).run((P + PIECE_CHUNK - 1) / PIECE_CHUNK, [&](std::size_t t) {
                double local[24];
                std::vector<double> mu_b(B);
                for (std::size_t p = t * PIECE_CHUNK; p < std::min(P, (t + 1) * PIECE_CHUNK); ++p) {
                    const auto& piece = R.pieces[p];
                    gather(R, piece, at, local);
                    R.rot[p] = hex8::rotation(piece.reference(R.ref), local);
                    S.pmu[p] = piece.mu + gsum * piece.mu;
                    S.pkappa[p] = piece.section ? 0. : piece.kappa;
                    for (std::size_t b = 0; b < B; ++b) mu_b[b] = R.ratios[b] * piece.mu;
                    if (!softer.empty()) {
                        S.pmu[p] *= softer[p];
                        S.pkappa[p] *= softer[p];
                        for (auto& x : mu_b) x *= softer[p];
                    }
                    // b_e = -(internal force at u = 0): R K (X - R^T X) + sum_b gamma_b mu_b R Kdev z_b.
                    const double zero[24] = {};
                    double* f = &force[24 * p];
                    const auto& ref = piece.reference(R.ref);
                    if (!sectionK.empty()) hex8::rotated_stiffness(ref, R.rot[p], S.pmu[p], S.pkappa[p], sectionK[p]);
                    hex8::internal_force(ref, R.rot[p], S.pmu[p], S.pkappa[p], zero, static_cast<int>(B), gamma.data(),
                                         mu_b.data(), piece.z.data(), f);
                    for (int k = 0; k < 24; ++k) f[k] = -f[k];
                    if (viscous > 0.) {   // its force at rest is zero: v K (x - R.u)
                        const double v = viscous * S.pmu[p];
                        double last[24], none[24], was[24];
                        gather(R, piece, R.u, last);
                        hex8::internal_force(R.ref, R.rot[p], v, 0., zero, 0, nullptr, nullptr, nullptr, none);
                        hex8::internal_force(R.ref, R.rot[p], v, 0., last, 0, nullptr, nullptr, nullptr, was);
                        for (int k = 0; k < 24; ++k) f[k] += was[k] - none[k];
                        S.pmu[p] += v;
                    }
                    if (!S.spin.empty()) {
                        S.spin[p].build(ref, R.rot[p], local, S.pmu[p], S.pkappa[p]);
                        S.spin[p].add(local, f);   // G (x - at), so the fixed point has exactly the original force
                    }
                }
            });
        };
        if (!ogden && !statics && keeps_state(R, params)) {
            // Failure 7: turn the elements a third of a step late. About the last tick alone, strongly turned tissue
            // under a still tool swung between two answers for ever; the fixed point is the same.
            auto at = R.u;
            for (std::size_t i = 0; i < 3 * N; ++i) at[i] -= dt * R.v[i] / 3.;
            linearize(at);
        } else if (!ogden) linearize(R.u);
        if (part) lane(R).run((P + PIECE_CHUNK - 1) / PIECE_CHUNK, [&](std::size_t t) {
            // The cover's share of an element asks for the cover's own displacement (soft_field.hpp).
            for (std::size_t p = t * PIECE_CHUNK; p < std::min(P, (t + 1) * PIECE_CHUNK); ++p) {
                const double s = R.share[p];
                if (!(s > 0.)) continue;
                const double zero[24] = {};
                double at[24], there[24], here[24];
                gather(R, R.pieces[p], R.hat, at);
                hex8::internal_force(R.ref, R.rot[p], S.pmu[p], S.pkappa[p], at, 0, nullptr, nullptr, nullptr, there);
                hex8::internal_force(R.ref, R.rot[p], S.pmu[p], S.pkappa[p], zero, 0, nullptr, nullptr, nullptr, here);
                for (int k = 0; k < 24; ++k) force[24 * p + static_cast<std::size_t>(k)] = (1. - s) * force[24 * p + static_cast<std::size_t>(k)] + s * (there[k] - here[k]);
            }
        });
        for (std::size_t p = 0; p < P; ++p) scatter(R.pieces[p], &force[24 * p], rhs);
        // Field revision 1: the scan is held already (soft_field.hpp).
        const bool pulled = gravity.x != 0. || gravity.y != 0. || gravity.z != 0.;
        std::vector<double> held;
        if (pulled && over) held = cover_load(R, gravity);
        else if (pulled && statics && R.isField && R.load.size() == 3 * N) held = R.load;
        else if (pulled && part) {
            held = R.load;
            for (std::size_t n = 0; n < N; ++n) for (std::size_t i = 0; i < 3; ++i) held[3 * n + i] *= 1. - R.nodeShare[n];
        }
        const double h2 = dt * dt;
        S.supportScale = 1. + gsum;
        // S4: the supports carry no memory, so a dynamic step holds them at the instantaneous factor for ever; the
        // settle uses the same factor (the tick's), so that its field is the quiescent state of the dynamic law.
        if (statics && !unrelaxedSettle)
            for (std::size_t b = 0; b < B; ++b) S.supportScale += R.taus[b] / (R.taus[b] + dt) * R.ratios[b];
        S.diag.assign(N, 0.);
        for (std::size_t n = 0; n < N; ++n) {
            // The settle keeps a proximal inertia term about the last iterate (no velocity) on a pseudo-time that
            // starts at one tick and grows fourfold per pass up to 1 s: it vanishes at the fixed point, keeps the
            // operator the one the solver is built for, and bounds how far a piece held only by contact rows moves in
            // the first passes (g dt^2) before its rows engage.
            const double m = R.nodeMassKg[n] * 1e-3 / (statics ? settleH * settleH : h2);   // N/mm
            S.diag[n] = m + S.supportScale * (over ? link[n] : R.robin[n]);
            if (!spring.empty()) S.diag[n] += S.supportScale * spring[n];
            if (R.isField) S.diag[n] += S.supportScale * R.loose[n];
            const double mine = part ? 1. - R.nodeShare[n] : 1.;
            if (part) for (std::size_t i = 0; i < 3; ++i) {
                double with = S.diag[n] * R.hat[3 * n + i];
                for (std::size_t j = 0; j < 3; ++j) with += S.supportScale * R.slide[n][3 * i + j] * R.hat[3 * n + j];
                rhs[3 * n + i] += (1. - mine) * with + R.outer[3 * n + i] + R.firm[n] * R.u[3 * n + i];
            }
            if (part) S.diag[n] += R.firm[n];
            if (m > 0.)
                for (int i = 0; i < 3; ++i) rhs[3 * n + static_cast<std::size_t>(i)] += mine * m * (R.u[3 * n + static_cast<std::size_t>(i)] + (statics ? 0. : dt * R.v[3 * n + static_cast<std::size_t>(i)]));
            // The body force: the node's effective (buoyant) mass in the world's one gravity vector (kg m/s^2 = N).
            if (held.empty() && R.nodeWeightKg[n] != 0.) {
                rhs[3 * n] += R.nodeWeightKg[n] * gravity.x;
                rhs[3 * n + 1] += R.nodeWeightKg[n] * gravity.y;
                rhs[3 * n + 2] += R.nodeWeightKg[n] * gravity.z;
            }
        }
        for (std::size_t i = 0; i < held.size(); ++i) rhs[i] += held[i];
        // Field revision 1: the far-field springs lead to the field and carry the force of the last tick.
        std::vector<double> edge;
        std::vector<Vec3> through;
        if (over) {
            edge.resize(N);
            for (std::size_t n = 0; n < N; ++n) edge[n] = S.supportScale * (link[n] + (spring.empty() ? 0. : spring[n]));
            through = carried(R, R.pull, edge);
            for (std::size_t n = 0; n < N; ++n) {
                if (!(edge[n] > 0.)) continue;
                through[n] = through[n] + edge[n] * Vec3{R.under[3 * n], R.under[3 * n + 1], R.under[3 * n + 2]};
                rhs[3 * n] += through[n].x; rhs[3 * n + 1] += through[n].y; rhs[3 * n + 2] += through[n].z;
            }
        }
        // S16: the coupling acts as K (u - u_partner); the partner's field enters the right-hand side.
        if (R.paired) {
            if (!block || block->finish) for (const auto& p : R.seam)
                transpose_add(R,p.self,traction(p,R.target.at(&p-R.seam.data())),rhs);
        } else if (R.couplePartner >= 0 && !R.coupleLabel.empty()) {
            coupling_targets(R, regions[static_cast<std::size_t>(R.couplePartner)], nullptr);
            for (std::size_t i = 0; i < rhs.size() && i < R.coupleRhs.size(); ++i) rhs[i] += R.coupleRhs[i];
        } else R.coupleRhs.clear();
        // Loads, holds and contacts.
        std::vector<PointLoad> loads;
        for (const auto& [id, load] : R.loads) loads.push_back(load);
        if (reactions) loads.insert(loads.end(), reactions->begin(), reactions->end());
        std::vector<HoldSpring> holds;
        for (const auto& [id, hold] : R.holds) holds.push_back(hold);
        for (const auto& load : loads) {
            const auto e = embed(R, load.rest);
            S.loadEmb.push_back(e);
            if (e.piece < 0) continue;
            const auto& piece = R.pieces[static_cast<std::size_t>(e.piece)];
            for (int c = 0; c < 8; ++c) {
                const auto n = static_cast<std::size_t>(piece.nodes[static_cast<std::size_t>(c)]);
                rhs[3 * n] += e.w[c] * load.force.x; rhs[3 * n + 1] += e.w[c] * load.force.y; rhs[3 * n + 2] += e.w[c] * load.force.z;
            }
        }
        std::vector<std::uint8_t> anchored(static_cast<std::size_t>(R.componentStatic.size()), 0);
        for (std::size_t c = 0; c < anchored.size(); ++c) anchored[c] = R.componentStatic[c];
        for (const auto& p : R.seam) anchored[R.component[R.pieces[p.self.piece].nodes[0]]] = 1;
        for (const auto& hold : holds) {
            const auto e = embed(R, hold.rest);
            S.holdEmb.push_back(e);
            if (e.piece < 0) continue;
            const auto& piece = R.pieces[static_cast<std::size_t>(e.piece)];
            anchored[static_cast<std::size_t>(R.component[static_cast<std::size_t>(piece.nodes[0])])] = 1;
            const Vec3 pull = hold.target - hold.rest;
            for (int c = 0; c < 8; ++c) {
                const auto n = static_cast<std::size_t>(piece.nodes[static_cast<std::size_t>(c)]);
                rhs[3 * n] += hold.stiffness * e.w[c] * pull.x;
                rhs[3 * n + 1] += hold.stiffness * e.w[c] * pull.y;
                rhs[3 * n + 2] += hold.stiffness * e.w[c] * pull.z;
            }
        }
        auto jaws = statics ? std::vector<Slider>() : sliders(R, S, holds);
        bool slid = false;   // the solves after the first start from its answer, not from the last ticks'
        PieceRange lastContactElement;
        if (!repeatRanges) S.contactEmb.reserve(R.contacts.size());
        S.contactActive.assign(R.contacts.size(), 0);
        for (std::size_t r = 0; r < R.contacts.size(); ++r) {
            S.contactEmb.push_back(witness(R, R.contacts[r].rest, R.contacts[r].source, &lastContactElement));
            S.contactActive[r] = R.contacts[r].active && S.contactEmb.back().piece >= 0;
        }
        // Fixed dofs: Dirichlet rows, then components without any support (held where they are).
        S.fixed.assign(3 * N, 0);
        std::vector<double> x(3 * N);
        for (std::size_t i = 0; i < 3 * N; ++i) x[i] = R.u[i] + dt * R.v[i];   // warm start: the last increment
        std::vector<std::vector<std::size_t>> dirichletDofs;
        for (const auto& [id, row] : R.dirichlet) {
            dirichletDofs.emplace_back();
            for (std::size_t n = 0; n < N; ++n) {
                const Vec3 d = R.nodeRest[n] - row.box.centre;
                bool in = true;
                for (int a = 0; a < 3 && in; ++a) {
                    const double along = physics::dot(d, row.box.axes[static_cast<std::size_t>(a)]);
                    const double h = a == 0 ? row.box.half.x : a == 1 ? row.box.half.y : row.box.half.z;
                    in = std::fabs(along) <= h;
                }
                if (!in) continue;
                // A split creates virtual copies of the eight corners. A grip cannot
                // constrain the far copy across the crack. At a split require one
                // incident piece that still contains its sample at this corner.
                if (params.lawRevision >= 3 && rep.splitElements) {
                    bool retained = false;
                    for (const auto& [slot, c] : R.incident[R.nodeSlot[n]]) {
                        const auto& p = R.pieces[R.pieceIndex[slot]];
                        const auto range = by_gid(R.pieces, p.gid);
                        const auto at = [&, corner = c](int a) { return hex8::CORNER[corner][a] * (R.m - 1); };
                        if (range.second - range.first == 1 || bit(p.bits, local(R, at(0), at(1), at(2)))) {
                            retained = true;
                            break;
                        }
                    }
                    if (!retained) continue;
                }
                anchored[static_cast<std::size_t>(R.component[n])] = 1;
                const double value[3] = {row.displacement.x, row.displacement.y, row.displacement.z};
                for (int i = 0; i < 3; ++i)
                    if ((row.components >> i) & 1u) {
                        S.fixed[3 * n + static_cast<std::size_t>(i)] = 1;
                        x[3 * n + static_cast<std::size_t>(i)] = value[i];
                        dirichletDofs.back().push_back(3 * n + static_cast<std::size_t>(i));
                    }
            }
        }
        const auto supported = anchored;
        std::vector<std::vector<std::size_t>> freeRows(anchored.size());
        std::vector<std::uint8_t> loaded(anchored.size()), carried(anchored.size());
        for (const auto& e : S.loadEmb)
            if (e.piece >= 0) loaded[R.component[R.pieces[e.piece].nodes[0]]] = 1;
        for (std::size_t r = 0; r < R.contacts.size(); ++r) {
            const auto p = S.contactEmb[r].piece;
            if (p < 0) continue;
            const auto c = R.component[R.pieces[p].nodes[0]];
            anchored[c] = 1;
            if (!supported[c] && !loaded[c]) freeRows[c].push_back(r);
        }
        for (std::size_t c = 0; c < freeRows.size(); ++c) {
            if (freeRows[c].empty()) continue;
            const auto& nodes = R.compNodes[c];
            Vec3 shift;
            if (std::any_of(nodes.begin(), nodes.end(), [&](auto n) { return R.nodeMassKg[n] > 0.; }) ||
                !carry(R, S, freeRows[c], shift)) continue;
            carried[c] = 1;
            for (auto r : freeRows[c]) S.contactActive[r] = 0;
            for (auto n : nodes) {
                ++rep.heldNodes;
                const auto i = 3 * n;
                x[i] = R.u[i] + shift.x;
                x[i + 1] = R.u[i + 1] + shift.y;
                x[i + 2] = R.u[i + 2] + shift.z;
                S.fixed[i] = S.fixed[i + 1] = S.fixed[i + 2] = 1;
            }
        }
        // Rigid modes of a resolved free component are regularised by M/dt².
        // Split the gravity kick symmetrically in flight. Contact and held
        // components instead take the full implicit load, including at rest.
        std::vector<Vec3> halfKick;
        if (!statics && !R.mobile.empty()) {
            halfKick.resize(N);
            for (const auto& part : R.pieces) if (R.free_piece(part)) {
                const int c = R.component[part.nodes[0]];
                if (anchored[c]) continue;
                anchored[c] = 1;
                for (auto n : R.compNodes[c]) {
                    const auto f = .5*R.nodeWeightKg[n]*gravity;
                    rhs[3*n] -= f.x; rhs[3*n+1] -= f.y; rhs[3*n+2] -= f.z;
                    halfKick[n] = (1000.*dt/R.nodeMassKg[n])*f;
                }
            }
        }
        // A component with no support at all is held where it is. With mass it also keeps its velocity: a piece just
        // cut free waits, at the position and velocity it was cut at, for the detachment check at the end of the tick
        // to hand it to the rigid family (attach.hpp); a piece the start already had free stays as anatomy.
        std::vector<std::uint8_t> keepVelocity(N, 0);
        for (std::size_t n = 0; n < N; ++n) {
            if (anchored[static_cast<std::size_t>(R.component[n])]) continue;
            keepVelocity[n] = !statics && R.nodeMassKg[n] > 0.;
            ++rep.heldNodes;
            for (int i = 0; i < 3; ++i) {
                S.fixed[3 * n + static_cast<std::size_t>(i)] = 1;
                x[3 * n + static_cast<std::size_t>(i)] = R.u[3 * n + static_cast<std::size_t>(i)];
            }
        }
        for (auto f : S.fixed) rep.fixedDofs += f;
        // The solver's topology (pieces, element and node lattice coordinates, components) when it changed.
        const double tTopo = now_ms();
        solver_topology(R, lane(R));
        rep.topologyMs = now_ms() - tTopo;
        std::vector<M3> nodeMatrix(N);
        for (std::size_t n = 0; n < N; ++n)
            for (int k = 0; k < 9; ++k) nodeMatrix[n][static_cast<std::size_t>(k)] = S.supportScale * R.slide[n][static_cast<std::size_t>(k)];
        if (!R.coupleLabel.empty())
            for (std::size_t n = 0; n < N && n < R.couple.size(); ++n)
                for (int k = 0; k < 9; ++k) nodeMatrix[n][static_cast<std::size_t>(k)] += R.couple[n][static_cast<std::size_t>(k)];
        // Every Newton iterate sees the same beginning-of-tick state, loads and memory.
        // A chord of 1e-3 bounds the false axial strain from a frozen rotation by 5e-7.
        constexpr double rotationTolerance = 1e-3;
        bool frictionApplied = false;
        const bool impact = std::any_of(R.contacts.begin(),R.contacts.end(),[](const auto& c){return bool(c.impact);});
        std::vector<double> bodyShift;
        int maxCorrections = ogden ? std::max(12, params.contactRounds) : 12;
        // A slider can change the local RHS after an apparent convergence.
        // Save it only for a predicted solve with sliding jaws. The retry
        // must start with the entering spring targets and loads.
        bool canRetry = false;
        std::vector<double> enteringRhs;
        const auto slides = [&] {
            if (canRetry && rep.converged && !jaws.empty() && enteringRhs.empty()) enteringRhs = rhs;
            if (!rep.converged || !slide(jaws, R, S, holds, x, rhs)) return false;
            maxCorrections += 12;
            return slid = true;
        };
        std::vector<hex8::StressField> memory, stress;
        std::vector<double> residual, delta;
        double scale = 0.;
        // -dPi/du on free DOFs. Project the contact set directly from the
        // candidate configuration, including when a paired face is newly added.
        const auto evaluate = [&](bool assemble = true, bool restart = false, bool projectHessian = false) {
            const auto start = now_ms();
            const auto kernel = projectHessian ? hex8::ogden<true> : hex8::ogden<false>;
            std::vector<std::uint8_t> bad(P);
            lane(R).run((P + PIECE_CHUNK - 1) / PIECE_CHUNK, [&](std::size_t t) {
                for (auto p = t*PIECE_CHUNK; p < std::min(P, (t+1)*PIECE_CHUNK); ++p) {
                    double u[24];
                    gather(R, R.pieces[p], x, u);
                    bad[p] = !kernel(R.ref, u, S.pmu[p], R.pieces[p].alpha, S.pkappa[p],
                                     memory[p], stress[p], &force[24*p], assemble ? &S.tangent[p] : nullptr);
                }
            });
            rep.setupMs += now_ms() - start;
            if (std::find(bad.begin(), bad.end(), 1) != bad.end()) {
                ++rep.invalidTrials;
                return std::numeric_limits<double>::infinity();
            }
            std::fill(S.contactActive.begin(), S.contactActive.end(), 0);
            residual.resize(x.size());
            apply(R, S, holds, x, residual);
            for (std::size_t p = 0; p < P; ++p) scatter(R.pieces[p], &force[24*p], residual);
            for (std::size_t c = 0; c < R.contacts.size(); ++c) {
                const auto& e = S.contactEmb[c];
                if (e.piece < 0) continue;
                const auto& piece = R.pieces[e.piece];
                const auto& row = R.contacts[c];
                double gap = row.gap;
                for (int k = 0; k < 8; ++k) {
                    const auto i = 3 * piece.nodes[k];
                    gap += e.w[k] * (row.normal.x*x[i] + row.normal.y*x[i+1] + row.normal.z*x[i+2]);
                }
                if (gap >= 0.) continue;
                S.contactActive[c] = 1;
                for (int k = 0; k < 8; ++k) {
                    const auto i = 3 * piece.nodes[k];
                    const double f = e.w[k]*row.stiffness*gap;
                    residual[i] += f*row.normal.x;
                    residual[i+1] += f*row.normal.y;
                    residual[i+2] += f*row.normal.z;
                }
            }
            double norm2 = 0., reactions2 = 0.;
            for (std::size_t i = 0; i < x.size(); ++i) {
                const double r = rhs[i] - residual[i];
                residual[i] = S.fixed[i] ? 0. : r;
                if (S.fixed[i]) reactions2 += r*r;
                else norm2 += r*r;
            }
            if (restart || rep.newtonResiduals.empty()) {
                // Scale by the initial imbalance or the actual forces being
                // balanced (including prescribed reactions on a loaded hold).
                double normF = std::inner_product(force.begin(), force.end(), force.begin(), 0.);
                scale = std::sqrt(std::max({norm2, reactions2, normF}));
            }
            return std::sqrt(norm2);
        };
        bool valid = true, safeguard = false;
        const auto accept = [&](double norm) {
            rep.newtonResiduals.push_back(norm);
            rep.residual = scale > 0. ? norm / scale : norm;
            // Solvers 5 and 6. At full unloading the force used for normalization
            // can itself be roundoff. Keep reporting the true relative residual.
            // 1 fN on the entire free vector is 1e-12 of a millinewton.
            rep.converged = std::isfinite(norm) && (rep.residual <= params.tolerance ||
                                                    (params.solverRevision >= 5 && norm <= 1.e-15));
        };
        const auto last = [&] {
            for (std::size_t i = 0; i < x.size(); ++i) if (!S.fixed[i]) x[i] = R.u[i];
        };
        if (ogden) {
            S.tangent.resize(P);
            memory.resize(P);
            stress.resize(P);
            for (std::size_t p = 0; p < P; ++p) {
                const auto& piece = R.pieces[p];
                S.pmu[p] = piece.mu * (1. + gsum);
                S.pkappa[p] = piece.kappa;
                for (std::size_t b = 0; b < B; ++b)
                    for (int k = 0; k < 72; ++k)
                        memory[p][k/9][k%9] += piece.mu * R.ratios[b] * gamma[b] * piece.z[72*b+k];
            }
            // Retain the velocity predictor for smooth prescribed motion.
            // At contact use the last accepted field, since a row may have
            // switched sides or a cut changed its embedding.
            const bool predict = !statics && R.contacts.empty() && !R.dirichlet.empty();
            canRetry = params.solverRevision >= 5 && predict;
            if (!predict) last();
            double norm = evaluate();
            if (predict && !std::isfinite(norm)) {
                if (canRetry) ++R.tickColdRestarts;
                canRetry = false;
                last();
                norm = evaluate();
            }
            valid = std::isfinite(norm);
            accept(norm);
        }

        // Solver 5. Recoil can make a finite velocity predictor a poor
        // start. Retry once before committing motion, memory or fallback.
        // Keep the failed iterates and counts, but normalize against the
        // new starting field and give it the original correction budget.
        const auto retry = [&] {
            if (!canRetry) return false;
            canRetry = false;
            ++R.tickColdRestarts;
            if (slid) {
                holds.clear();
                for (const auto& [id, hold] : R.holds) holds.push_back(hold);
                jaws = sliders(R, S, holds);
                rhs.swap(enteringRhs);
                slid = false;
            }
            maxCorrections = rep.rotationIterations + std::max(12, params.contactRounds);
            safeguard = false;
            last();
            const double norm = evaluate(true, true);
            valid = std::isfinite(norm);
            accept(norm);
            return true;
        };
        for (;;) {
            if (block && block->finish) {
                x=block->x;
                rep.converged=true;
                break;
            }
            if (ogden && valid && slides()) accept(evaluate());
            if (ogden && (!valid || rep.converged || rep.rotationIterations >= maxCorrections)) {
                if (!rep.converged && retry()) continue;
                break;
            }
            // A stalled elastic solve needs a positive descent metric that
            // retains the large-strain stiffness at a separating edge.
            const bool projected = safeguard && params.solverRevision == 6 && !B;
            if (projected && !std::isfinite(evaluate(true, false, true))) {
                if (retry()) continue;
                break;
            }
            // The Ogden residual already includes the unilateral forces. Its active
            // set is refreshed at each accepted iterate, never in a nested solve.
            // The original linear path retains its pressure predictors.
            std::vector<std::uint8_t> working, last;
            bool useDual = !impact && params.solverRevision == 3 && !fullRounds && !trial && !statics && !R.contacts.empty();
            // Failure 7: an elastic sheet (the dura) pressed on static anatomy flips hundreds of its thousand rows in
            // each of up to thirty rounds. Its first rounds are cheap: each asks whether its set still holds whenever its
            // residual has fallen thirtyfold. They come on top of the rounds that are solved to the tolerance.
            const bool sheet = keeps_state(R, params) && R.ratios.empty() && !ogden && !impact && !useDual;
            constexpr int CHEAP_ROUNDS = 24;
            constexpr double FALLING = .03;
            const int rounds = std::max(1, params.contactRounds) + (sheet ? CHEAP_ROUNDS : 0);
            std::vector<double> motion;
            for (int round = 0; round < rounds; ++round) {
                ContactRound* trace = nullptr;
                if (traceContacts) {
                    trace = &R.trace.rounds.emplace_back();
                    trace->trial = trial != nullptr;
                    trace->statics = statics;
                    trace->correction = rep.rotationIterations;
                    trace->index = round;
                }
                softsolve::Compliance dual;
                std::vector<double> b = ogden ? residual : rhs;
                if (frictionApplied) for (std::size_t c=0; c<R.contacts.size(); ++c) {
                    const auto& e = S.contactEmb[c];
                    const auto drag = R.contacts[c].drag;
                    if (e.piece < 0 || !any_nonzero(drag)) continue;
                    const auto& row = R.contacts[c];
                    if (row.opposite >= 0) {
                        const auto z = witness(R,row.otherRest,row.opposite);
                        for (int j=0; j<8; ++j) {
                            const auto i = 3*R.pieces[z.piece].nodes[j];
                            b[i] -= z.w[j]*drag.x; b[i+1] -= z.w[j]*drag.y; b[i+2] -= z.w[j]*drag.z;
                        }
                    }
                    for (int j=0; j<8; ++j) {
                        const auto n = 3*R.pieces[e.piece].nodes[j];
                        b[n] += e.w[j]*drag.x; b[n+1] += e.w[j]*drag.y; b[n+2] += e.w[j]*drag.z;
                    }
                }
                std::vector<softsolve::Rank> ranks;
                for (std::size_t h = 0; h < holds.size(); ++h) {
                    if (S.holdEmb[h].piece < 0) continue;
                    softsolve::Rank rk;
                    rk.piece = S.holdEmb[h].piece;
                    for (int c = 0; c < 8; ++c) rk.w[c] = S.holdEmb[h].w[c];
                    rk.k = holds[h].stiffness;
                    if (holds[h].slides || holds[h].opens) {
                        const Vec3 axis = holds[h].axis, u = unit(cross(axis, std::fabs(axis.x) < .8 ? Vec3{1., 0., 0.} : Vec3{0., 1., 0.}));
                        rk.directional = true;
                        for (const auto& [n, acts] : {std::pair{axis, !holds[h].opens}, {u, !holds[h].slides}, {cross(axis, u), !holds[h].slides}}) if (acts) {
                            rk.n[0] = n.x; rk.n[1] = n.y; rk.n[2] = n.z;
                            ranks.push_back(rk);
                        }
                        continue;
                    }
                    ranks.push_back(rk);
                }
                if (!R.seam.empty()) seam_ranks(R,ranks);
                softsolve::Values values;
                const auto assemblePressure = [&] {
                    for (std::size_t c = 0; c < R.contacts.size(); ++c) {
                        if (!S.contactActive[c]) continue;
                        const auto& e = S.contactEmb[c];
                        const auto& row = R.contacts[c];
                        const auto& piece = R.pieces[static_cast<std::size_t>(e.piece)];
                        if (!ogden) for (int k = 0; k < 8; ++k) {
                            const auto n = static_cast<std::size_t>(piece.nodes[static_cast<std::size_t>(k)]);
                            const double s = -row.stiffness * row.gap * e.w[k];
                            b[3 * n] += s * row.normal.x; b[3 * n + 1] += s * row.normal.y; b[3 * n + 2] += s * row.normal.z;
                        }
                        softsolve::Rank rk;
                        rk.piece = e.piece;
                        for (int k = 0; k < 8; ++k) rk.w[k] = e.w[k];
                        rk.k = row.stiffness;
                        rk.row = static_cast<std::int32_t>(c);
                        rk.directional = true;
                        rk.n[0] = row.normal.x; rk.n[1] = row.normal.y; rk.n[2] = row.normal.z;
                        ranks.push_back(rk);
                        if (row.opposite >= 0) {
                            const auto z = witness(R,row.otherRest,row.opposite);
                            auto other = rk;
                            other.piece = z.piece;
                            for (int j=0; j<8; ++j) {
                                other.w[j] = z.w[j];
                                const auto i = 3*R.pieces[z.piece].nodes[j];
                                for (int d=0; d<3; ++d) b[i+d] += z.w[j]*rk.k*row.gap*rk.n[d];
                            }
                            ranks.push_back(other);
                            values.pairs.push_back({rk,other});
                        }
                    }
                };
                const bool project = !impact && !useDual && params.contactRevision == 4 && !ogden && !round && !R.contacts.empty();
                if (!project && !useDual) assemblePressure();
                const double tSetup = now_ms();
                if (ogden) {
                    if (!safeguard || projected) values.tangent = &S.tangent;
                    else {
                        // The Hessian of a compressed trial can be indefinite.
                        // Use the undeformed tangent as a positive metric for
                        // one descent direction. The residual and line search
                        // always use the true stress and the same tolerance.
                        std::fill(R.rot.begin(), R.rot.end(), M3{1.,0.,0.,0.,1.,0.,0.,0.,1.});
                    }
                }
                if (!sectionK.empty()) values.tangent = &sectionK;
                values.spin = S.spin.empty() ? nullptr : &S.spin;
                values.rot = &R.rot;
                values.mu = &S.pmu;
                values.kappa = &S.pkappa;
                values.nodeScalar = &S.diag;
                values.nodeMatrix = &nodeMatrix;
                values.ranks = &ranks;
                values.fixed = &S.fixed;
                values.reference = fullRebuild;
                if (auditResidual) values.stats=&rep.factor;
                values.serialCoarseProducts = serialCoarseProducts;
                values.denseProjection = denseProjection;
                values.scalarKernels = scalarKernels;
                values.serialRanks = serialRanks;
                values.fullContactAssembly = fullContactAssembly;
                values.columnSolve = columnSolve;
                values.singleBlocks = singleBlocks;
                values.allComponents = allComponents;
                values.separatePasses = separatePasses;
                values.separateHistory = separateHistory;
                values.powerBounds = powerBounds;
                values.singleGramSchmidt = singleGramSchmidt;
                values.singleCycle = params.solverRevision == 2 && !ogden && !doubleCycle2;
                values.strands = params.strandRevision == 1;
                if (params.solverRevision == 3 && !fullRounds && !statics && !trial) {
                    values.schedule = &R.schedule;
                    values.stats = &rep.factor;
                    values.advance = !round && !rep.rotationIterations && !slid;
                }
                values.previous = &R.u;
                BodyProjection projection;
                if (impact && !ogden && !statics) projection.assemble(R,S,b,values);
                if (!ogden) for (std::size_t c = 0; c < anchored.size(); ++c) {
                    const auto& nodes = R.compNodes[c];
                    if (!supported[c] && !carried[c] && anchored[c] && nodes.size() <= 64 &&
                        std::all_of(nodes.begin(), nodes.end(), [&](auto n) { return R.nodeMassKg[n] == 0.; }))
                        values.floating.push_back(&nodes);
                }
                // S15 measured the crossover on the thin sheet. Fix the
                // threshold in the revision so that replay never reads a clock.
                if (params.solverRevision == 4 && !impact && !trial && !statics && !R.contacts.empty() &&
                    N <= 400 && values.floating.empty()) {
                    values.synchronous = true;
                    values.advance = !round;
                    values.stats = &rep.factor;
                }
                if (useDual) {
                    // Freeze only bilateral terms. Pressure is eliminated in
                    // constraint space, then reassembled for the current solve.
                    if (!round) {
                        R.solver->setup(values,lane(R));
                        values.advance=false;
                        useDual=R.solver->factored() && values.floating.empty();
                        if (useDual) {
                            std::vector<const std::vector<double>*> history;
                            if (!rep.rotationIterations && !slid)
                                for (const auto& h : R.history) history.push_back(&h);
                            const auto free=R.solver->solve(rhs,x,history,params.tolerance,params.maxIterations,lane(R),{},true);
                            rep.historyUsed=free.history;
                            rep.factor.freeIterations+=free.totalIterations;
                            rep.totalIterations+=free.totalIterations;
                            useDual=free.converged;
                        }
                    }
                    if (useDual) {
                        std::vector<softsolve::PressurePoint> points(R.contacts.size());
                        for (std::size_t c=0; c<points.size(); ++c) {
                            const auto& e=S.contactEmb[c];
                            if (e.piece<0) continue;
                            auto& q=points[c];
                            q.piece=e.piece;
                            std::copy_n(e.w,8,q.w);
                            q.k=R.contacts[c].stiffness;
                            q.gap=R.contacts[c].gap;
                            q.normal=R.contacts[c].normal;
                        }
                        useDual=R.solver->project_contact(dual,rep.factor,points,x,S.contactActive,working,last,params.tolerance);
                        if (useDual) values.dual=&dual;
                    }
                    assemblePressure();
                    R.solver->setup(values,lane(R),true);
                } else if (project) {
                    // Only anchored patches: a free fragment must keep its rigid modes.
                    std::vector<softsolve::PressurePoint> points(R.contacts.size());
                    for (std::size_t c = 0; c < points.size(); ++c) {
                        const auto& e = S.contactEmb[c];
                        if (e.piece < 0 || !supported[R.component[R.pieces[e.piece].nodes[0]]]) continue;
                        const auto& row = R.contacts[c];
                        auto& q = points[c];
                        q.piece = e.piece;
                        std::copy_n(e.w, 8, q.w);
                        q.k = row.stiffness;
                        q.gap = row.gap;
                        q.normal = row.normal;
                    }
                    softsolve::PatchInput input{points, rhs, x, S.contactActive, rep.pressureNodes, assemblePressure};
                    R.solver->setup(values, lane(R), false, &input);
                } else R.solver->setup(values, lane(R), (round > 0 || (slid && params.lawRevision == 1)) && !values.schedule && !fullRounds && !fullRebuild);
                rep.setupMs += now_ms() - tSetup;
                if (block) {
                    // Keep the assembled blocks and hierarchy. PCG only needs
                    // the assembled matrices, the free mask and the transfers.
                    block->b=std::move(b);
                    if (block->x.empty()) block->x=std::move(x);
                    block->fixed=std::move(S.fixed);
                    block->contacts=std::move(S.contactEmb);
                    return;
                }
                // The warm start's subspace: the last solutions (first round only; later rounds start from the last).
                std::vector<const std::vector<double>*> history;
                if (!useDual && !ogden && !round && !rep.rotationIterations && !slid)
                    for (const auto& h : R.history) history.push_back(&h);
                // Contact active set: activate penetrating rows, release rows that pull.
                // Failure revision 6: an anatomy row whose sign is wrong by at most FLICKER_MM calls for no further solve.
                // It is corrected with the next real change, or at the next tick, which starts from the field's signs.
                // Not for a fragment, whose own weight is less than such a force, nor for paired faces, which keep their set.
                const bool tolerant = params.failureRevision >= 6 && R.mobile.empty() && !R.sheet;
                const auto update = [&](bool commit) {
                    if (!commit && impact) projection.recover(x,bodyShift);
                    bool changed = false;
                    std::vector<std::size_t> flips;
                    if (commit) {
                        rep.factor.violation = 0.;
                        contact_motion(R, S, x, motion);
                    }
                    for (std::size_t c = 0; c < R.contacts.size(); ++c) {
                        const auto& e = S.contactEmb[c];
                        if (e.piece < 0) continue;
                        const auto& row = R.contacts[c];
                        const auto& piece = R.pieces[static_cast<std::size_t>(e.piece)];
                        const double un = commit && !motion.empty() ? motion[c] : normal_motion(R, row, e, x);
                        const double gap = un + row.gap - opposite(R,row,x) - (bodyShift.empty() ? 0. : bodyShift[c]);
                        if (!supported[R.component[piece.nodes[0]]] &&
                            std::fabs(gap) <= 32 * std::numeric_limits<double>::epsilon() * (std::fabs(un) + std::fabs(row.gap)))
                            continue;
                        if (commit && (row.impact || row.source >= 0)) R.contacts[c].pressure = row.stiffness*std::max(0.,-gap);
                        const bool want = gap < 0.;
                        if (commit) rep.factor.violation=std::max(rep.factor.violation,
                            S.contactActive[c] ? gap : -gap);
                        if (want != static_cast<bool>(S.contactActive[c])) {
                            const bool flicker = tolerant && c >= R.firstAnatomyRow && std::fabs(gap) <= FLICKER_MM;
                            if (!commit) {
                                if (flicker) continue;
                                return true;
                            }
                            if (trace) {
                                trace->changedRows.emplace_back(c,gap);
                                if (want) ++trace->added;
                                else ++trace->removed;
                                if (row.impact) {
                                    ++trace->bodyFlips;
                                    const double scale = std::abs(un)+std::abs(row.gap)+
                                        (bodyShift.empty() ? 0. : std::abs(bodyShift[c]));
                                    if (std::abs(gap) <= 32*std::numeric_limits<double>::epsilon()*scale)
                                        ++trace->roundoffFlips;
                                }
                            }
                            flips.push_back(c);
                            changed = changed || !flicker;
                        }
                    }
                    if (changed) for (auto c : flips) S.contactActive[c] = !S.contactActive[c];
                    return changed;
                };
                std::function<bool()> restart;
                const int predictors = sheet ? CHEAP_ROUNDS : tolerant ? 12 : 6;
                // S8, solver revision 2: every round up to DECIDING_ROUNDS tests its contact set as its residual falls
                // through each decade (MILESTONES) and ends as soon as an iterate disproves it; the next round starts
                // from that iterate. A round whose set survives runs on to the tolerance, and the step ends, as in
                // revision 1, only on a solve converged to the tolerance whose set update(true) leaves unchanged.
                const bool deciding = params.solverRevision == 2 && !ogden && !exactRounds2;
                if (!useDual && !ogden && !fullRounds && !R.contacts.empty() && round + 2 < rounds &&
                    round < (deciding ? DECIDING_ROUNDS : predictors))
                    restart = [&] { return update(false); };
                // Globalise the fully solved Newton steps after the predictor budget is spent.
                const auto from = !useDual && round >= predictors ? x : std::vector<double>{};
                const auto oldShift = !from.empty() ? bodyShift : std::vector<double>{};
                // Inexact Newton: solve for an increment, forcing term falls
                // with the residual. The final nonlinear gate stays at tolerance.
                // A patch gathers several stiff samples at one centroid. Retain an
                // extra digit in the linear residual for these more concentrated loads.
                double tol = params.contactRevision == 4 && !R.contacts.empty()
                                 ? std::min(params.tolerance, 1e-9) : params.tolerance;
                if (sweep) tol = std::min(tol,1e-10);  // resolve small gravity forces even far from the origin
                if (ogden) {
                    delta.assign(x.size(), 0.);
                    tol = std::max(params.tolerance, std::min(rep.residual, .1));
                }
                auto result = R.solver->solve(b, ogden ? delta : x, history, tol, params.maxIterations, lane(R), restart,
                    params.lawRevision >= 4 && !R.dirichlet.empty() && R.contacts.empty(), deciding ? &MILESTONES : nullptr,
                    round < predictors, trace ? &trace->residuals : nullptr, trace ? &trace->cgSteps : nullptr, false, sheet ? FALLING : 0.);
                // A failed linear solve with an unchanged contact set would
                // end the step here. Never retry an intentional pressure
                // predictor (update would change the set), or change a
                // successful step. Keep the same operator and tolerance.
                if (!result.converged && params.failureRevision >= 3 && (params.solverRevision == 1 || params.solverRevision >= 5) &&
                    !ogden && !statics && (!trial || !R.seam.empty()) && !guarded && !sweep && !impact && !reactions && !update(false)) {
                    const auto failed = result;
                    ++R.tickColdRestarts;
                    result = R.solver->solve(b, x, {}, tol, params.maxIterations, lane(R), {}, true, nullptr, false,
                        trace ? &trace->residuals : nullptr, trace ? &trace->cgSteps : nullptr, true);
                    result.iterations += failed.iterations;
                    result.totalIterations += failed.totalIterations;
                    result.projectMs += failed.projectMs;
                    result.cgMs += failed.cgMs;
                }
                if (trace) {
                    trace->initial = result.initialResidual;
                    trace->residual = result.residual;
                    trace->converged = result.converged;
                    trace->iterations = result.iterations;
                    trace->ms = result.cgMs;
                }
                rep.iterations = result.iterations;
                rep.roundIterations.push_back(result.iterations);
                rep.totalIterations += result.totalIterations;
                rep.residual = result.residual;
                rep.converged = result.converged;
                rep.levels = result.levels;
                if (!round && !rep.rotationIterations && !slid) {
                    if (!useDual) rep.historyUsed = result.history;
                    rep.initialResidual = result.initialResidual;
                }
                rep.projectMs += result.projectMs;
                rep.cgMs += result.cgMs;
                ++rep.rounds;
                if (ogden) break;
                double alpha = 1.;
                if (impact) projection.recover(x,bodyShift);
                const bool damped = !from.empty() && result.converged && update(false) &&
                    damp(R,S,b,from,x,oldShift,bodyShift,projection.curvature(from),alpha);
                if (impact) {
                    projection.accept(alpha);
                    if (damped) for (std::size_t i=0; i<bodyShift.size(); ++i)
                        bodyShift[i] = alpha*bodyShift[i] + (1.-alpha)*oldShift[i];
                }
                const bool changedSet = update(true);
                if (trace) {
                    trace->alpha = alpha;
                    trace->violation = rep.factor.violation;
                    for (std::size_t c=0; c<R.contacts.size(); ++c) {
                        const auto& row = R.contacts[c];
                        if (S.contactActive[c]) {
                            ++trace->active;
                            trace->activeRows.push_back(c);
                        }
                        if (!row.impact) continue;
                        trace->projected |= row.impact->projected;
                        if (S.contactActive[c]) ++trace->bodyActive;
                        if (any_nonzero(row.drag)) {
                            ++trace->sliding;
                            if (!S.contactActive[c]) {
                                ++trace->stale;
                                trace->staleN += norm(row.drag);
                            }
                        }
                    }
                }
                // Estimate the Coulomb disk on the normal solution. Reassemble
                // once with an opposing tangential force at each loaded point,
                // capped by the impulse that would arrest that point's slip.
                if (sweep && R.friction > 0.) {
                    // Split the impulse that arrests tangential centre motion
                    // over the support patch in proportion to the normal forces.
                    // Recompute the Coulomb cap after every pressure-set change.
                    std::vector<double> sums(R.compNodes.size());
                    for (const auto& r : R.contacts) if (r.source>=0)
                        sums[R.component[R.pieces[r.source].nodes[0]]] += r.pressure;
                    std::vector<Vec3> arrest(sums.size());
                    for (std::size_t c=0; c<sums.size(); ++c) if (sums[c]>0.) {
                        for (auto n : R.compNodes[c]) {
                            const Vec3 v{R.v[3*n],R.v[3*n+1],R.v[3*n+2]};
                            arrest[c] = arrest[c] - (1e-3*R.nodeMassKg[n]/dt)*v - R.nodeWeightKg[n]*gravity;
                        }
                    }
                    bool repeat = false;
                    for (auto& r : R.contacts) if (r.source>=0) {
                        const auto c = R.component[R.pieces[r.source].nodes[0]];
                        const Vec3 t = arrest[c]-physics::dot(arrest[c],r.normal)*r.normal;
                        Vec3 next;
                        if (r.pressure>0. && norm(t)>0.)
                            next = r.pressure*std::min(R.friction/norm(t),1./sums[c])*t;
                        if (norm(next-r.drag)>params.tolerance*r.stiffness ||
                            (!any_nonzero(next) && any_nonzero(r.drag))) {
                            r.drag = next;
                            repeat = true;
                        }
                    }
                    if (repeat) {
                        frictionApplied = true;
                        rep.converged = false;
                        continue;
                    }
                }
                if (guarded && impact) {
                    // A changed normal set invalidates its old Coulomb disk.
                    // Re-evaluate the tangential loads to the solve tolerance
                    // and never keep a load on a released row.
                    std::map<std::uint32_t,double> sums;
                    for (auto& r : R.contacts) if (r.impact && r.pressure > 0.) sums[r.impact->id] += r.pressure;
                    bool repeat = false;
                    for (auto& r : R.contacts) if (r.impact) {
                        const auto next = r.pressure <= 0. ? Vec3{} : changedSet || damped ? r.drag
                            : (r.pressure*std::min(r.impact->friction,r.stickN/sums.at(r.impact->id)))*r.tangent;
                        if (norm(next-r.drag) > params.tolerance || (!any_nonzero(next) && any_nonzero(r.drag))) {
                            repeat = true;
                            r.drag = next;
                        }
                    }
                    if (repeat) {
                        frictionApplied = true;
                        rep.converged = false;
                        continue;
                    }
                } else if (impact && !frictionApplied && !changedSet && round+1 < params.contactRounds) {
                    frictionApplied = true;
                    std::map<std::uint32_t,double> sums;
                    for (const auto& r : R.contacts) if (r.impact) sums[r.impact->id] += r.pressure;
                    bool sliding = false;
                    for (auto& r : R.contacts) if (r.impact && r.pressure > 0. && r.stickN > 0.) {
                        const double force = r.pressure*std::min(r.impact->friction,r.stickN/sums.at(r.impact->id));
                        if (force > 0.) { r.drag = force*r.tangent; sliding = true; }
                    }
                    if (sliding) continue;
                }
                if (!changedSet && !damped) break;
                // A converged linear solve for a stale active set is not a converged contact step.
                rep.converged = false;
            }
            if (ogden) {
                ++rep.rotationIterations;
                // A failed PCG block can leave a small descending increment in
                // another component. Its positive slope says nothing about
                // the stalled component. Request a safeguarded direction.
                const bool failedDirection = params.solverRevision == 6 && !rep.converged && !safeguard;
                const auto from = x;
                const double slope = std::inner_product(delta.begin(), delta.end(), residual.begin(), 0.);
                rep.converged = false;
                rep.residual = scale > 0. ? rep.newtonResiduals.back() / scale : rep.newtonResiduals.back();
                if (failedDirection || !(slope > 0.) || !std::isfinite(slope)) {
                    if (safeguard) {
                        if (retry()) continue;
                        break;
                    }
                    safeguard = true;
                    continue;
                }
                // A contact kink may raise the residual norm while the potential
                // still decreases. Accept a descending step before the first
                // directional zero, or a reduction of the actual residual.
                bool improved = false;
                for (double step = 1.; step >= 1./4096.; step *= .5) {
                    for (std::size_t i = 0; i < x.size(); ++i) x[i] = from[i] + step*delta[i];
                    // Near quadratic convergence the final force evaluation
                    // needs no Hessian. Always assemble before the next solve.
                    const bool assemble = step == 1. && rep.residual > std::sqrt(params.tolerance);
                    const double norm = evaluate(assemble);
                    if (std::isfinite(norm) && (norm < rep.newtonResiduals.back() ||
                        std::inner_product(delta.begin(), delta.end(), residual.begin(), 0.) >= 0.)) {
                        accept(norm);
                        if (!rep.converged && !assemble) evaluate();
                        improved = true;
                        break;
                    }
                    ++rep.backtracks;
                }
                if (!improved) {
                    x = from;
                    evaluate(false);
                    if (safeguard) {
                        if (retry()) continue;
                        break;
                    }
                }
                safeguard = !improved;
                continue;
            }
            if (params.lawRevision == 1 || statics || !rep.converged) {
                if (slides()) continue;
                break;
            }
            if (params.lawRevision >= 3) R.solvedRot.resize(P);
            std::vector<double> increments((P + PIECE_CHUNK - 1) / PIECE_CHUNK);
            lane(R).run(increments.size(), [&](std::size_t t) {
                double u[24], largest = 0.;
                for (auto p = t * PIECE_CHUNK; p < std::min(P, (t + 1) * PIECE_CHUNK); ++p) {
                    gather(R, R.pieces[p], x, u);
                    const auto next = hex8::rotation(R.pieces[p].reference(R.ref), u);
                    if (params.lawRevision >= 3) R.solvedRot[p] = next;
                    double d = 0.;
                    for (int k = 0; k < 9; ++k) {
                        const double a = next[k] - R.rot[p][k];
                        d += a * a;
                    }
                    largest = std::max(largest, d);
                }
                increments[t] = largest;
            });
            rep.rotationIncrement = std::sqrt(.5 * *std::max_element(increments.begin(), increments.end()));
            if (rep.rotationIncrement <= rotationTolerance) {
                if (slides()) continue;
                break;
            }
            if (rep.rotationIterations == maxCorrections) {
                rep.converged = false;
                break;
            }
            ++rep.rotationIterations;
            S.spin.resize(P);
            for (std::size_t p = 0; p < P; ++p) {
                for (int k = 0; k < 24; ++k) force[24*p+k] = -force[24*p+k];
                scatter(R.pieces[p], &force[24*p], rhs);
            }
            linearize(x);
            for (std::size_t p = 0; p < P; ++p) scatter(R.pieces[p], &force[24*p], rhs);
        }
        if (ogden) {
            if (!valid) x = R.u;
            if (params.lawRevision >= 3) R.solvedRot.resize(P);
            for (std::size_t p = 0; p < P; ++p) {
                double u[24];
                gather(R, R.pieces[p], x, u);
                R.rot[p] = hex8::rotation(R.ref, u);
                if (params.lawRevision >= 3) R.solvedRot[p] = R.rot[p];
            }
        }
        // Reactions (the matrix-free operator: exact, and only needed for the Dirichlet rows).
        if (!R.dirichlet.empty()) {
            std::vector<double> y(3 * N);
            apply(R, S, holds, x, y);
            for (const auto& p : R.seam)
                transpose_add(R,p.self,traction(p,sample_field(R,p.self,x)),y);
            if (ogden && valid)
                for (std::size_t p = 0; p < P; ++p) scatter(R.pieces[p], &force[24*p], y);
            std::vector<double> b = rhs;
            for (std::size_t c = 0; c < R.contacts.size(); ++c) {
                if (!S.contactActive[c]) continue;
                const auto& e = S.contactEmb[c];
                const auto& row = R.contacts[c];
                const auto& piece = R.pieces[static_cast<std::size_t>(e.piece)];
                for (int k = 0; k < 8; ++k) {
                    const auto n = static_cast<std::size_t>(piece.nodes[static_cast<std::size_t>(k)]);
                    const double s = -row.stiffness * row.gap * e.w[k];
                    b[3 * n] += s * row.normal.x; b[3 * n + 1] += s * row.normal.y; b[3 * n + 2] += s * row.normal.z;
                }
                if (row.source >= 0 && any_nonzero(row.drag)) for (int j=0; j<8; ++j) {
                    const auto i = 3*piece.nodes[j];
                    b[i] += e.w[j]*row.drag.x; b[i+1] += e.w[j]*row.drag.y; b[i+2] += e.w[j]*row.drag.z;
                }
                if (row.opposite >= 0) {
                    const auto z = witness(R,row.otherRest,row.opposite);
                    for (int j=0; j<8; ++j) {
                        const auto i = 3*R.pieces[z.piece].nodes[j];
                        const auto v = z.w[j]*((row.stiffness*row.gap)*row.normal-row.drag);
                        b[i] += v.x; b[i+1] += v.y; b[i+2] += v.z;
                    }
                }
            }
            std::size_t index = 0;
            for (const auto& [id, row] : R.dirichlet) {
                Reaction reaction{id, {}};
                for (auto dof : dirichletDofs[index]) {
                    const double f = y[dof] - b[dof];
                    if (dof % 3 == 0) reaction.force.x += f;
                    else if (dof % 3 == 1) reaction.force.y += f;
                    else reaction.force.z += f;
                }
                rep.dirichlet.push_back(reaction);
                ++index;
            }
        }
        for (std::size_t h = 0; h < holds.size(); ++h) {
            Reaction reaction{holds[h].id, {}};
            const auto& e = S.holdEmb[h];
            if (e.piece >= 0) {
                Vec3 d;
                const auto& piece = R.pieces[static_cast<std::size_t>(e.piece)];
                for (int c = 0; c < 8; ++c) {
                    const auto n = static_cast<std::size_t>(piece.nodes[static_cast<std::size_t>(c)]);
                    d.x += e.w[c] * x[3 * n]; d.y += e.w[c] * x[3 * n + 1]; d.z += e.w[c] * x[3 * n + 2];
                }
                reaction.force = passed(holds[h], d);
            }
            rep.holds.push_back(reaction);
        }
        slid_to(jaws, R, S, holds, x);
        for (const auto& g : jaws) rep.slides.push_back(g.out);
        for (std::size_t l = 0; l < loads.size(); ++l)
            rep.loads.push_back({loads[l].id, S.loadEmb[l].piece >= 0 ? loads[l].force : Vec3{}});
        rep.contactForces.assign(R.contacts.size(), 0.);
        for (std::size_t c = 0; c < R.contacts.size(); ++c) {
            R.contacts[c].active = S.contactActive[c] != 0;
            if (!S.contactActive[c]) continue;
            ++rep.activeContacts;
            const auto& e = S.contactEmb[c];
            const auto& row = R.contacts[c];
            const double un = normal_motion(R, row, e, x);
            rep.contactForces[c] = row.stiffness * std::max(0., -(un + row.gap) + opposite(R,row,x) + (bodyShift.empty() ? 0. : bodyShift[c]));
        }
        if (trial) {
            if (!R.seam.empty() && impact && rep.converged) {
                for (const auto& piece : R.pieces) {
                    double u[24];
                    gather(R,piece,x,u);
                    for (const auto& grad : R.ref.gauss) {
                        hex8::M3 f{1.,0.,0.,0.,1.,0.,0.,0.,1.};
                        for (int c=0;c<8;++c) for (int i=0;i<3;++i) for (int j=0;j<3;++j)
                            f[3*i+j]+=u[3*c+i]*grad[3*c+j];
                        if (!(hex8::det3(f)>0.)) rep.converged=false;
                    }
                }
            }
            *trial = std::move(x); rep.stepMs = now_ms() - tStep; return;
        }
        // An impact is provisional until the solve converges without
        // reversing a material element. No velocity or Prony update yet.
        if (guarded || sweep) {
            if (!rep.converged) return;
            if (sweep && !free_rows(R,*sweep,dt,gravity,&x)) { rep.converged = false; return; }
            for (const auto& piece : R.pieces) {
                double u[24];
                gather(R,piece,x,u);
                for (const auto& grad : R.ref.gauss) {
                    hex8::M3 f{1.,0.,0.,0.,1.,0.,0.,0.,1.};
                    for (int c=0; c<8; ++c) for (int i=0; i<3; ++i) for (int j=0; j<3; ++j)
                        f[3*i+j] += u[3*c+i]*grad[3*c+j];
                    if (!(hex8::det3(f)>0.)) { if (sweep) ++rep.invalidTrials; rep.converged = false; return; }
                }
            }
        }
        if (!rep.converged) {
            ++R.unconverged;
            if (params.failureRevision >= 2) {
                rep.stepMs = now_ms() - tStep;
                return;
            }
        }
        for (const auto& g : jaws) if (g.out.solves)
            for (auto h : g.holds) R.holds.at(holds[h].id).target = holds[h].target;
        // Commit: velocity, memories (with the final linearization), displacement.
        for (std::size_t i = 0; i < 3 * N; ++i) {
            if (!keepVelocity[i / 3]) R.v[i] = statics ? 0. : (x[i] - R.u[i]) / dt;
        }
        for (std::size_t n=0; n<halfKick.size(); ++n) {
            R.v[3*n] += halfKick[n].x; R.v[3*n+1] += halfKick[n].y; R.v[3*n+2] += halfKick[n].z;
        }
        if (B && !statics)
            lane(R).run((P + PIECE_CHUNK - 1) / PIECE_CHUNK, [&](std::size_t t) {
                double local[24];
                for (std::size_t pi = t * PIECE_CHUNK; pi < std::min(P, (t + 1) * PIECE_CHUNK); ++pi) {
                    auto& piece = R.pieces[pi];
                    gather(R, piece, x, local);
                    if (ogden) {
                        if (valid) for (std::size_t b = 0; b < B; ++b)
                            hex8::relax(piece.z.data() + b*72, stress[pi], gamma[b]);
                        continue;
                    }
                    hex8::prony_update(R.ref, R.rot[pi], local, static_cast<int>(B), gamma.data(), piece.z.data());
                }
            });
        if (over && !statics) {
            for (std::size_t n = 0; n < N; ++n) through[n] = through[n] - edge[n] * Vec3{x[3 * n], x[3 * n + 1], x[3 * n + 2]};
            keep(R, R.pull, through, &edge);
            R.seen = R.under;
        }
        R.history.insert(R.history.begin(), x);
        if (R.history.size() > HISTORY) R.history.resize(HISTORY);
        R.u = std::move(x);
        double peak = 0.;
        for (std::size_t n = 0; n < N; ++n)
            peak = std::max(peak, std::sqrt(R.u[3 * n] * R.u[3 * n] + R.u[3 * n + 1] * R.u[3 * n + 1] + R.u[3 * n + 2] * R.u[3 * n + 2]));
        rep.maxDisplacementMm = peak;
        if (R.isField) ;   // nothing is read from it cell by cell
        else if (!statics) exposure(R, dt, params.lawRevision >= 3);
        else embeddings(R);
        rep.stepMs = now_ms() - tStep;
    }
