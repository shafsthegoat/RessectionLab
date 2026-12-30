// Rest detection, trial rejection, fallback and settling.
// Part of soft.cpp, not a standalone header: soft.cpp includes it once, inside struct Soft::Impl, so the family still compiles as one
// unit with the same code and inlining.

    // Static equilibrium under the body force: fixed-point passes of the static step with the rotations lagged, until
    // the largest change of a nodal displacement is at most 1e-6 of the largest displacement (or 1e-9 mm), at most
    // SETTLE_PASSES. Velocities end at zero; the region is then at rest until something acts on it.
    // S8, solver revision 2: the rounds that may end early, and the relative residuals at which they test their set.
    static constexpr int DECIDING_ROUNDS = 16;
    static inline const std::vector<double> MILESTONES{1e-3};
    static constexpr int SETTLE_PASSES = 32;
    static constexpr double SETTLE_FLOOR_MM = 1e-9;   // below the solve's noise on a stiff layer's micrometre sag
    // REST (S4): tool rows that do not act leave a resting region at rest. A row acts when its warm-start flag is set
    // or when the resting field already violates it (n . u(X) + gap < 0); rows outside the active pieces are ignored,
    // as the step ignores them. A pure function of the state (u and the rows), so a restore reproduces it.
    bool rows_quiet(const Region& R) const {
        if (wakeRows) return R.contacts.empty();   // reference: any row wakes the region (before S4)
        for (const auto& row : R.contacts) {
            if (row.active) return false;
            const auto e = embed(R, row.rest);
            if (e.piece < 0) continue;
            if (row.gap + physics::dot(row.normal, displacement(R, e)) < 0.) return false;
        }
        return true;
    }

    // S5: the forces of the rows a region rests under, from the resting field (the step's formula at its solution).
    void rest_forces(Region& R) const {
        auto& rep = R.report;
        rep.activeContacts = 0;
        for (std::size_t c = 0; c < R.contacts.size(); ++c) {
            const auto& row = R.contacts[c];
            if (!row.active) continue;
            const auto e = embed(R, row.rest);
            if (e.piece < 0) continue;
            ++rep.activeContacts;
            const auto& piece = R.pieces[static_cast<std::size_t>(e.piece)];
            double un = 0.;
            for (int k = 0; k < 8; ++k) {
                const auto n = static_cast<std::size_t>(piece.nodes[static_cast<std::size_t>(k)]);
                un += e.w[k] * (row.normal.x * R.u[3 * n] + row.normal.y * R.u[3 * n + 1] + row.normal.z * R.u[3 * n + 2]);
            }
            rep.contactForces[c] = row.stiffness * std::max(0., -(un + row.gap));
        }
    }

    // ENTRY (attach.hpp). Flood unsupported components before the dynamic step.
    // A resolved free component retains its piece keys. Only a transfer to a
    // voxel body changes the grid and requires an immediate resync.
    bool adopt_free(World& world, Region& R, int index) const {
        auto* attach = world.find<Attach>();
        auto previous = std::move(R.pins);
        R.pins.clear();
        R.mobile.clear();
        if (!attach || R.pieces.empty()) return false;
        bool any = false;
        const auto& sh = scene->shape();
        // Prescribed displacements and hold springs support a component as well (a clamped or held piece is no fragment).
        std::vector<std::uint8_t> held(R.compPieces.size(), 0);
        for (const auto& [id, row] : R.dirichlet)
            for (std::size_t n = 0; n < R.nodeLattice.size(); ++n) {
                const Vec3 d = R.nodeRest[n] - row.box.centre;
                bool in = true;
                for (int a = 0; a < 3 && in; ++a) {
                    const double along = physics::dot(d, row.box.axes[static_cast<std::size_t>(a)]);
                    const double h = a == 0 ? row.box.half.x : a == 1 ? row.box.half.y : row.box.half.z;
                    in = std::fabs(along) <= h;
                }
                if (in) held[static_cast<std::size_t>(R.component[n])] = 1;
            }
        if (!world.find<Soft>()->free_soft()) for (const auto& [id, hold] : R.holds) {
            const auto e = embed(R, hold.rest);
            if (e.piece >= 0)
                held[static_cast<std::size_t>(R.component[static_cast<std::size_t>(R.pieces[static_cast<std::size_t>(e.piece)].nodes[0])])] = 1;
        }
        for (std::size_t c = 0; c < R.compPieces.size(); ++c) {
            const auto& members = R.compPieces[c];
            bool supported = held[c] != 0;
            double mass = 0.;
            for (auto p : members) {
                const auto& P = R.pieces[static_cast<std::size_t>(p)];
                supported = supported || P.farFaces || P.tiedFaces;
                mass += P.massKg;
            }
            if (supported || !(mass > 0.)) continue;
            std::map<std::int64_t, std::uint64_t> bits;
            for (auto p : members) {
                const auto& P = R.pieces[static_cast<std::size_t>(p)];
                const auto e = eijk(R, P.gid);
                for (int x = 0; x < R.m; ++x)
                    for (int y = 0; y < R.m; ++y)
                        for (int z = 0; z < R.m; ++z) {
                            if (!bit(P.bits, local(R, x, y, z))) continue;
                            const std::int64_t i = e[0] * R.s + x / 4, j = e[1] * R.s + y / 4, k = e[2] * R.s + z / 4;
                            if (i >= sh[0] || j >= sh[1] || k >= sh[2]) continue;
                            bits[cell_of(i, j, k)] |= std::uint64_t(1) << (((x % 4) << 4) | ((y % 4) << 2) | (z % 4));
                        }
            }
            bool mobile = false;
            any = attach->adopt(world, index, bits, mobile) || any;
            if (mobile) for (auto p : members) {
                const auto& part = R.pieces[p];
                R.mobile.emplace(part.gid,part.anchor);
                R.pins.insert(part.gid);
            }
        }
        if (R.pins != previous) {
            R.pending = {};
            R.atRest = false;
        }
        return any;
    }

    // A region rests on what is below it unless its fluid carries it whole (S5: a partly drained brain bears on its dura).
    static bool bears(const Region& R) { return !R.submerged || R.immersed < 1.; }

    static constexpr double REST_MM = 1e-5;
    // ASSUMED: the largest travel of a held layer's (failure 10: any elastic layer's) two-state contact flicker taken as rest. A few contact points of a folded
    // hinge change their partner every tick, 0.03 mm each way, about a place that does not move.
    static constexpr double HELD_FLICKER_MM = .05;
    static constexpr double HELD_STILL_MM = .002;
    static constexpr double FLICKER_MM = 1e-4;   // S4: the largest travel of a two-state active-set flicker taken as rest   // a quiet step moving no node farther than this returns the region to rest
    static constexpr double STILL_MM = 1e-3;     // failure 6: a sheet no farther than this from the scan sits as scanned
    // Only multi-step transactions need copies. The ordinary step tests
    // convergence before committing x, v, memories, history and exposure.
    struct Checkpoint {
        std::vector<double> u, v;
        std::vector<std::vector<double>> history, memory;
        std::map<std::int64_t, Region::Face> pairs;
        ExposureLedger ledger;
        Checkpoint(const Region& R, bool dynamic) : u(R.u), v(R.v), history(R.history), pairs(R.pairs) {
            if (dynamic) {
                ledger = R.exposure;
                if (!R.ratios.empty()) for (const auto& piece : R.pieces) memory.push_back(piece.z);
            }
        }
        void undo(Region& R, bool dynamic) {
            R.u.swap(u);
            R.v.swap(v);
            R.history.swap(history);
            R.pairs.swap(pairs);
            if (dynamic) {
                R.exposure = std::move(ledger);
                for (std::size_t p=0; p<memory.size(); ++p) R.pieces[p].z.swap(memory[p]);
            }
        }
    };

    // Maxwell update at fixed strain. A static settle uses gamma=0 (long hold).
    void relax_fixed(Region& R, const std::vector<double>& gamma) {
        lane(R).run((R.pieces.size() + PIECE_CHUNK - 1) / PIECE_CHUNK, [&](std::size_t t) {
            double local[24];
            for (std::size_t p = t * PIECE_CHUNK; p < std::min(R.pieces.size(), (t + 1) * PIECE_CHUNK); ++p) {
                auto& piece = R.pieces[p];
                gather(R, piece, R.u, local);
                if (R.in->ogden()) {
                    hex8::StressField stress;
                    double f[24];
                    if (hex8::ogden(R.ref, local, piece.mu, piece.alpha, piece.kappa, {}, stress, f, nullptr))
                        for (std::size_t b = 0; b < R.ratios.size(); ++b)
                            hex8::relax(piece.z.data() + b*72, stress, gamma[b]);
                    continue;
                }
                hex8::prony_update(R.ref, hex8::rotation(R.ref, local), local, static_cast<int>(R.ratios.size()),
                                   gamma.data(), piece.z.data());
            }
        });
    }

    static void reject_trial(Region& R) {
        R.trialPairs.clear();
        R.overstretched.clear();
        R.atRest = R.restHeld = R.restAdopt = false;
        R.anatomyActive = 0;
        R.anatomyForceN = R.anatomyPenetrationMm = 0.;
        for (auto& row : R.contacts) {
            row.active = false;
            row.pressure = 0.;
            row.drag = {};
            if (row.impact) row.impact->increment = {};
        }
        auto& rep = R.report;
        rep.converged = false;
        rep.contactForces.assign(R.contacts.size(), 0.);
        rep.activeContacts = rep.anatomyActive = 0;
        rep.anatomyForceN = rep.anatomyPenetrationMm = rep.layerForceN = 0.;
        rep.holds.clear();
        rep.loads.clear();
        rep.dirichlet.clear();
        rep.maxDisplacementMm = 0.;
        for (std::size_t i=0; i<R.u.size(); i+=3)
            rep.maxDisplacementMm = std::max(rep.maxDisplacementMm,norm(Vec3{R.u[i],R.u[i+1],R.u[i+2]}));
    }

    // A fully inelastic numerical stop for dt. The constraint does no work
    // at the fixed field. Advance passive time even if the last half failed.
    void fallback(Region& R, double dt, bool heldReaction = false) {
        reject_trial(R);
        // Failure revision 4: the rows keep the reaction of the held (entering) field, a deterministic function of the
        // archived state, instead of none. Body impact rows keep revision 3's cleared increment.
        if (heldReaction) {
            auto& rep = R.report;
            rep.contactForces.assign(R.contacts.size(), 0.);
            for (std::size_t c = 0; c < R.contacts.size(); ++c) {
                auto& row = R.contacts[c];
                if (row.impact) continue;
                const auto e = witness(R, row.rest, row.source);
                if (e.piece < 0) continue;
                const double clearance = row.gap + physics::dot(row.normal, displacement(R, e)) - opposite(R, row, R.u);
                row.active = clearance < 0.;
                if (row.active) {
                    rep.contactForces[c] = -row.stiffness * clearance;
                    ++rep.activeContacts;
                }
            }
        }
        ++R.fallbackTicks;
        R.report.fallback = true;
        std::fill(R.v.begin(),R.v.end(),0.);
        R.rot.resize(R.pieces.size());
        for (std::size_t p=0; p<R.pieces.size(); ++p) {
            double u[24];
            gather(R,R.pieces[p],R.u,u);
            R.rot[p] = hex8::rotation(R.pieces[p].reference(R.ref),u);
        }
        if (!R.ratios.empty()) {
            std::vector<double> gamma;
            for (double tau : R.taus) gamma.push_back(tau/(tau+dt));
            relax_fixed(R,gamma);
        }
        exposure(R,dt,false);
    }

    void settle(Region& R, const SoftParameters& params, Vec3 gravity, double dt, const MaterialGrid* grid = nullptr) {
        const double start = now_ms();
        R.settleDue = false;
        R.settlePasses = 0;
        R.settleMaxMm = 0.;
        R.settleStalledMm = 0.;
        double lastChange = std::numeric_limits<double>::infinity();
        if (R.pieces.empty() || (gravity.x == 0. && gravity.y == 0. && gravity.z == 0.)) return;
        // A region without weight has nothing to settle (its rest is the scan's geometry).
        if (!R.topoValid || R.nodeWeightKg.size() != R.nodeLattice.size()) return;
        if (std::all_of(R.nodeWeightKg.begin(), R.nodeWeightKg.end(), [](double w) { return w == 0.; })) return;
        // S4: the settle is the state long held under the body force and the supports (prescribed displacements
        // included); loads, holds and tool rows act from now on, through the dynamics. They wait aside.
        std::map<std::int64_t, PointLoad> loads;
        std::map<std::int64_t, HoldSpring> holds;
        std::vector<ContactRow> rows;
        if (!unrelaxedSettle) {
            loads.swap(R.loads);
            holds.swap(R.holds);
            rows.swap(R.contacts);
        }
        std::unique_ptr<Checkpoint> beforeSettle;
        if (params.failureRevision >= 2) beforeSettle = std::make_unique<Checkpoint>(R,false);
        bool equilibrium = false;
        for (int pass = 0; pass < SETTLE_PASSES; ++pass) {
            const auto before = R.u;
            const auto external = R.contacts.size();
            if (grid && bears(R)) anatomy_rows(R, *grid, dt, params);   // a region in air settles onto what is below it
            step(R, dt, params, gravity, true, std::min(1., dt * std::pow(4., pass)));
            finish_anatomy(R, external);
            ++R.settlePasses;
            if (beforeSettle && !R.report.converged) break;
            double change = 0., peak = 0.;
            for (std::size_t i = 0; i < R.u.size(); ++i) {
                change = std::max(change, std::fabs(R.u[i] - before[i]));
                peak = std::max(peak, std::fabs(R.u[i]));
            }
            if (change <= std::max(1e-6 * peak, SETTLE_FLOOR_MM)) {
                equilibrium = true;
                break;
            }
            // No progress on the last pass (a contact row at zero clearance flickering between two linearisations):
            // stop and report it; the flicker is the size of ``change``.
            if (pass > 1 && change >= .99 * lastChange) {
                R.settleStalledMm = change;
                break;
            }
            lastChange = change;
        }
        // Failure revision 4: every pass converged and the last moved the field by at most FLICKER_MM without progress
        // (a row at zero clearance alternating between linearisations): rest, as revision 1 had it.
        const bool flicker = params.failureRevision == 4 && R.report.converged && R.settleStalledMm > 0. &&
                             R.settleStalledMm <= FLICKER_MM;
        R.tickStallAccepted = R.tickStallAccepted || flicker;
        if (beforeSettle && !equilibrium && !flicker) {
            // Failed static initialization never establishes rest. Discard
            // every pass and solve a single proximal gravity problem from
            // the entering geometry. Its inertia term uses one tick, as in
            // the first pass. This bounds unsupported sag before contact
            // engages. No physical time, history relaxation or dose here.
            beforeSettle->undo(R,false);
            ++R.rejectedSettles;
            R.tickSettleRejected = R.awakeAfterRejection = true;
            reject_trial(R);
            const auto external = R.contacts.size();
            if (grid && bears(R)) anatomy_rows(R, *grid, dt, params);
            step(R,dt,params,gravity,true,dt,nullptr,nullptr,true);
            finish_anatomy(R,external);
            if (!R.report.converged) reject_trial(R);
            R.settleMaxMm = R.report.maxDisplacementMm;
            if (!unrelaxedSettle) {
                R.loads.swap(loads);
                R.holds.swap(holds);
                R.contacts.swap(rows);
            }
            R.settleMs = now_ms()-start;
            return;
        }
        R.settleMaxMm = R.report.maxDisplacementMm;
        if (!unrelaxedSettle) {
            R.loads.swap(loads);
            R.holds.swap(holds);
            R.contacts.swap(rows);
        }
        // S4: the settled field is the state the tissue has long held under its weight, so its Maxwell branches are
        // fully relaxed (branch stress mu_b Kdev (d - z_b) zero: z_b = d at the settled displacement, with the
        // rotations the next step lags). The first dynamic step from the settle is then its equilibrium; before, the
        // memories stayed at zero and that step rebounded (0.043 mm on the PTNT_9458 brain, then a 20 s relaxation).
        // RESECTIONLAB_REFERENCE_PATHS=soft-unrelaxed-settle keeps the memories as they were.
        if (!unrelaxedSettle && !R.ratios.empty()) relax_fixed(R,std::vector<double>(R.ratios.size(),0.));
        // The passes' solutions are near-duplicates; the rank-revealing warm start (soft_solver.cpp) drops the
        // directions that are only roundoff. The single Gram-Schmidt reference keeps the settled solution alone.
        if (singleGramSchmidt && !R.history.empty()) R.history.resize(1);
        R.atRest = R.mobile.empty() && (!R.in->ogden() || R.report.converged);
        R.restHeld = false;
        R.settleMs = now_ms() - start;
    }
