// The whole-field layer under the brain's fine cover (field revision 1).
// Part of soft.cpp, not a standalone header: soft.cpp includes it once, inside struct Soft::Impl, so the family still compiles as one
// unit with the same code and inlining.

    // One displacement field, two resolutions. The field is a second region of the brain's labels on elements four cells
    // wide, in a box that stays where it was declared and only grows. The fine cover keeps contact, cutting and removal.
    // They meet where the cover's far-field springs are (EDGE). Each tick:
    //   1. the field is solved with the forces the cover passed on through its edge in the last tick. Inside the cover it
    //      takes the cover's own displacement, so that what the cover leaves behind is already in it;
    //   2. the cover's far-field springs lead to the field instead of the scan, and carry the force of the last tick, so
    //      they hold nothing back once the two agree.
    // At the fixed point the edge moves with the field and passes on exactly what the outside needs, whatever the springs'
    // stiffness. So nothing is counted twice. Nothing applied: both stay at the scan, to the solve's tolerance.
    // The field is solved beside the rest of the world, between two soft ticks (``field_give``).
    static constexpr int FIELD_CELLS = 4;   // at least, and twice the cover's
    static constexpr double FIELD_HALF_MM = 24.;    // ASSUMED: what the first box reaches beyond the cover's centre
    static constexpr double FIELD_TOLERANCE = 1e-5; // of its solve: within 0.006 um of 1e-11 when pressed, cut and let go
    static constexpr double FIELD_MARGIN_MM = 16.;  // ASSUMED: and how near a side the centre may come before the box grows
    std::vector<Region> fields;                     // none, or the one under ``fieldOver``
    std::shared_ptr<SoftRegionInput> fieldInput;
    std::size_t fieldOver = 0;
    Region make_region(const SoftRegionInput& g) const;
    Region field_region();
    bool on_field(const Region& R) const { return !fields.empty() && fields[0].declared && &R == &regions[fieldOver]; }

    // The field's piece that holds a fine piece's anchor sample, and its element.
    std::int32_t field_piece(const Region& R, const Piece& p, std::array<std::int64_t, 3>& element) const {
        const auto& F = fields[0];
        const auto e = eijk(R, p.gid);
        const int x[3] = {p.anchor / (R.m * R.m), (p.anchor / R.m) % R.m, p.anchor % R.m};
        int t[3];
        for (std::size_t a = 0; a < 3; ++a) {
            const auto s = e[a] * R.m + x[a];
            element[a] = s / F.m;
            t[a] = static_cast<int>(s % F.m);
        }
        const auto [first, last] = by_gid(F.pieces, gid_of(F, element[0], element[1], element[2]));
        for (auto it = first; it != last; ++it)
            if (bit(it->bits, local(F, t[0], t[1], t[2]))) return static_cast<std::int32_t>(it - F.pieces.begin());
        return -1;
    }
    // Corner weights in a field element of a corner of a fine one inside it.
    static void field_weights(const Region& R, const Region& F, const Piece& p, int corner, const std::array<std::int64_t, 3>& element, double w[8]) {
        const auto e = eijk(R, p.gid);
        double t[3];
        for (std::size_t a = 0; a < 3; ++a)
            t[a] = static_cast<double>((e[a] + hex8::CORNER[corner][a]) * R.s) / F.s - static_cast<double>(element[a]);
        hex8::corner_weights(t, w);
    }
    // The field's displacement (or velocity) at every node of the cover.
    void field_at(const Region& R, const std::vector<double>& from, std::vector<double>& out) const {
        const auto& F = fields[0];
        out.assign(3 * R.nodeLattice.size(), 0.);
        std::vector<std::uint8_t> done(R.nodeLattice.size(), 0);
        for (const auto& p : R.pieces) {
            std::array<std::int64_t, 3> element;
            const auto q = field_piece(R, p, element);
            if (q < 0) continue;
            for (int c = 0; c < 8; ++c) {
                const auto n = static_cast<std::size_t>(p.nodes[static_cast<std::size_t>(c)]);
                if (std::exchange(done[n], 1)) continue;
                double w[8];
                field_weights(R, F, p, c, element, w);
                for (int k = 0; k < 8; ++k) {
                    const auto m = static_cast<std::size_t>(F.pieces[static_cast<std::size_t>(q)].nodes[static_cast<std::size_t>(k)]);
                    for (std::size_t i = 0; i < 3; ++i) out[3 * n + i] += w[k] * from[3 * m + i];
                }
            }
        }
    }
    // A part of the field attached to nothing, a fleck the coarse lattice parts from its tissue for example, has no
    // equilibrium under the force that is passed to it. It stays by the scan, on springs as stiff as its own material.
    void hold_loose(Region& R) const {
        R.loose.assign(R.nodeLattice.size(), 0.);
        for (const auto& members : R.compPieces) {
            if (std::any_of(members.begin(), members.end(), [&](auto p) {
                    return R.pieces[static_cast<std::size_t>(p)].farFaces || R.pieces[static_cast<std::size_t>(p)].tiedFaces;
                })) continue;
            for (auto p : members) {
                const auto& piece = R.pieces[static_cast<std::size_t>(p)];
                for (auto n : piece.nodes) R.loose[static_cast<std::size_t>(n)] += piece.mu * R.edgeMax / 8.;
            }
        }
    }

    // The displacement of a rest point: the cover's where it reaches, else the field's.
    Vec3 moved_by(const Region& R, Vec3 rest, const Embedding& e) const {
        if (e.piece >= 0 || !on_field(R)) return displacement(R, e);
        const auto& F = fields[0];
        const auto at = embed(F, rest);
        Vec3 out{};
        if (at.piece >= 0 && shown.size() == 3 * F.nodeLattice.size())
            for (std::size_t c = 0; c < 8; ++c) {
                const double* u = &shown[3 * static_cast<std::size_t>(F.pieces[static_cast<std::size_t>(at.piece)].nodes[c])];
                out = out + at.w[c] * Vec3{u[0], u[1], u[2]};
            }
        return out;
    }
    // The springs of the edge. Without a field they stand for the tissue beyond, so they soften with its distance. Over
    // the field they only link two lattices, and are as stiff as the tissue of one element.
    std::vector<double> edge_springs(const Region& R) const {
        auto k = R.robin;
        if (on_field(R))
            for (std::size_t n = 0; n < k.size(); ++n)
                if (k[n] > 0.) k[n] *= FIELD_LINK * support_distance(R, n) / R.edgeMax;
        return k;
    }
    static constexpr double FIELD_LINK = .3;

    // Forces kept from tick to tick at nodes: through the edge of the cover, and at the rim of a grown field (``NodeForce``). A
    // cut or a fold can part a lattice point and each side then has a force of its own, and nodes are numbered anew with every
    // change of the lattice. So a force is kept with a sample of the material at its node, and goes to the node that sample is
    // at now. What has lost its sample goes to the other nodes of the point that have none, by ``k``. It shrinks with the
    // tissue that carries it: what is left of a point after removal does not take over what the removed part carried. A point
    // without ``k`` passes nothing on.
    static std::int64_t sample_at(const Region& R, std::size_t n) {
        const auto& p = R.pieces[static_cast<std::size_t>(R.nodeRep[n] / 8)];
        return (p.gid * R.m * R.m * R.m + p.anchor) * 8 + R.nodeRep[n] % 8;
    }
    std::int32_t node_of(const Region& R, std::int64_t sample) const {
        const std::int64_t volume = static_cast<std::int64_t>(R.m) * R.m * R.m, at = sample / 8;
        const auto [first, last] = by_gid(R.pieces, at / volume);
        for (auto it = first; it != last; ++it)
            if (bit(it->bits, static_cast<int>(at % volume))) return it->nodes[static_cast<std::size_t>(sample % 8)];
        return -1;
    }
    std::vector<Vec3> carried(const Region& R, const std::vector<Region::NodeForce>& kept, const std::vector<double>& k) const {
        std::vector<Vec3> out(R.nodeLattice.size());
        std::vector<double> firm(out.size(), 0.);
        auto at = kept.begin();
        for (std::size_t n = 0; n < out.size();) {
            auto end = n + 1;
            while (end < out.size() && R.nodeLattice[end] == R.nodeLattice[n]) ++end;
            while (at != kept.end() && at->lattice < R.nodeLattice[n]) ++at;
            Vec3 left{};
            double from = 0.;
            for (; at != kept.end() && at->lattice == R.nodeLattice[n]; ++at) {
                const auto i = end == n + 1 ? static_cast<std::int32_t>(n) : node_of(R, at->sample);
                if (i >= static_cast<std::int32_t>(n) && i < static_cast<std::int32_t>(end) && k[static_cast<std::size_t>(i)] > 0.) {
                    out[static_cast<std::size_t>(i)] = out[static_cast<std::size_t>(i)] + at->force;
                    firm[static_cast<std::size_t>(i)] += at->firm;
                } else {
                    left = left + at->force;
                    from += at->firm;
                }
            }
            double sum = 0., rest = 0.;
            for (auto i = n; i < end; ++i) {
                if (firm[i] > 0.) out[i] = std::min(1., R.nodeFirm[i] / firm[i]) * out[i];
                else if (k[i] > 0.) { sum += k[i]; rest += R.nodeFirm[i]; }
            }
            if (sum > 0. && from > 0.) for (auto i = n; i < end; ++i)
                if (!(firm[i] > 0.)) out[i] = (std::max(k[i], 0.) / sum * std::min(1., rest / from)) * left;
            n = end;
        }
        return out;
    }
    static void keep(const Region& R, std::vector<Region::NodeForce>& kept, const std::vector<Vec3>& force, const std::vector<double>* k = nullptr) {
        kept.clear();
        for (std::size_t n = 0; n < force.size(); ++n)
            if (R.nodeFirm[n] > 0. && (k ? (*k)[n] > 0. : norm(force[n]) > 0.)) kept.push_back({R.nodeLattice[n], sample_at(R, n), R.nodeFirm[n], force[n]});
    }

    // Tissue that comes into the cover starts where the field has it, with the field's velocity and creep.
    struct Covered {
        bool on = false;
        std::vector<std::int64_t> nodes, elements;
    };
    Covered covered(const Region& R) const {
        Covered was;
        if (!(was.on = on_field(R))) return was;
        was.nodes = R.nodeLattice;
        for (const auto& p : R.pieces) was.elements.push_back(p.gid);
        return was;
    }
    void enter_field(Region& R, const Covered& was) const {
        if (!was.on || !on_field(R) || R.pieces.empty()) return;
        const auto& F = fields[0];
        const auto had = [](const std::vector<std::int64_t>& ids, std::int64_t id) { return std::binary_search(ids.begin(), ids.end(), id); };
        std::vector<double> u, v;
        for (auto& p : R.pieces) {
            if (had(was.elements, p.gid) || p.z.empty()) continue;
            std::array<std::int64_t, 3> element;
            const auto q = field_piece(R, p, element);
            if (q < 0) continue;
            const auto& z = F.pieces[static_cast<std::size_t>(q)].z;
            for (int c = 0; c < 8; ++c) {
                double w[8];
                field_weights(R, F, p, c, element, w);
                for (std::size_t b = 0; 24 * b < p.z.size(); ++b)
                    for (std::size_t i = 0; i < 3; ++i) {
                        double sum = 0.;
                        for (std::size_t k = 0; k < 8; ++k) sum += w[k] * z[24 * b + 3 * k + i];
                        p.z[24 * b + 3 * static_cast<std::size_t>(c) + i] = sum;
                    }
            }
        }
        for (std::size_t n = 0; n < R.nodeLattice.size(); ++n) {
            if (had(was.nodes, R.nodeLattice[n])) continue;
            if (u.empty()) {
                field_at(R, F.u, u);
                field_at(R, F.v, v);
            }
            for (std::size_t i = 3 * n; i < 3 * n + 3; ++i) {
                R.u[i] = u[i];
                R.v[i] = v[i];
                for (auto& h : R.history) h[i] = u[i];
            }
        }
    }

    // THE SCAN UNDER ITS OWN WEIGHT. The scan shows tissue that its supports already hold, not tissue without weight. So
    // the field is first solved under its weight alone, and every element keeps that displacement of its corners, behind its
    // creep (Piece::z), as the strain that carries the weight on the scan. What acts after that is the weight less the forces
    // of that strain in the material and the supports that are left: nothing on the scan, and the part of what is cut or
    // removed later. The two cancel only on the lattice they were solved on, so the sum is made there (``load``), and the
    // cover takes its part by mass.
    static double* prior_of(Piece& p) { return p.z.data() + p.z.size() - 24; }
    static const double* prior_of(const Piece& p) { return p.z.data() + p.z.size() - 24; }
    void keep_prior(Region& F, const SoftParameters& params, Vec3 gravity, double dt) {
        auto u = F.u, v = F.v;
        auto history = F.history;
        const bool rest = F.atRest;
        std::vector<std::vector<double>> z;
        for (auto& p : F.pieces) z.push_back(p.z);
        const auto hang = [&] {   // the displacement of the corners under F.load, or under the weight where that is empty
            std::fill(F.u.begin(), F.u.end(), 0.);
            std::fill(F.v.begin(), F.v.end(), 0.);
            for (auto& p : F.pieces) std::fill(p.z.begin(), p.z.end(), 0.);
            F.history.clear();
            F.share.clear();
            settle(F, params, gravity, dt);
        };
        const auto known = [](const Piece& p) { return std::any_of(prior_of(p), prior_of(p) + 24, [](double x) { return x != 0.; }); };
        std::vector<std::uint8_t> old;
        for (const auto& p : F.pieces) old.push_back(known(p));
        const bool first = std::none_of(old.begin(), old.end(), [](auto x) { return x != 0; });
        std::vector<std::vector<double>> prior;
        for (const auto& p : F.pieces) prior.emplace_back(prior_of(p), prior_of(p) + 24);
        F.load.clear();
        hang();
        for (std::size_t p = 0; p < F.pieces.size(); ++p) if (!old[p]) gather(F, F.pieces[p], F.u, prior[p].data());
        for (std::size_t p = 0; p < F.pieces.size(); ++p) std::copy(prior[p].begin(), prior[p].end(), prior_of(F.pieces[p]));
        if (!first) {
            // What has come with a larger box does not meet the rest without a step. The force of that seam is kept and
            // taken off. Inside the old box the load is that of what has been cut, and stays.
            std::fill(F.u.begin(), F.u.end(), 0.);
            auto seam = carried(F, F.rim, F.nodeFirm);
            weigh(F, gravity, dt);
            std::vector<std::uint8_t> fresh(F.nodeLattice.size(), 0);
            for (std::size_t p = 0; p < F.pieces.size(); ++p) if (!old[p]) for (auto n : F.pieces[p].nodes) fresh[static_cast<std::size_t>(n)] = 1;
            for (std::size_t n = 0; n < seam.size(); ++n)
                if (fresh[n] || F.robin[n] > 0.) seam[n] = seam[n] + Vec3{F.load[3 * n], F.load[3 * n + 1], F.load[3 * n + 2]};
            keep(F, F.rim, seam);
        }
        for (std::size_t p = 0; p < z.size(); ++p) {
            F.pieces[p].z = std::move(z[p]);
            std::copy(prior[p].begin(), prior[p].end(), prior_of(F.pieces[p]));
        }
        F.u = std::move(u);
        F.v = std::move(v);
        F.history = std::move(history);
        F.atRest = rest;
        F.settleDue = false;
    }
    // The forces of the strain keep their direction when the tissue turns. Turning with it, they would turn a sliver that
    // hangs on an edge ever further. So the load changes with the material alone.
    void weigh(Region& F, Vec3 gravity, double dt) const {
        double scale = 1.;   // the supports' factor in the settle (soft_step.hpp, S4)
        for (std::size_t b = 0; b < F.ratios.size(); ++b) scale += F.taus[b] / (F.taus[b] + dt) * F.ratios[b];
        const auto N = F.nodeLattice.size();
        F.load.assign(3 * N, 0.);
        std::vector<double> prior(3 * N, 0.);
        for (const auto& p : F.pieces)
            for (int k = 0; k < 24; ++k) prior[3 * static_cast<std::size_t>(p.nodes[static_cast<std::size_t>(k / 3)]) + static_cast<std::size_t>(k % 3)] = prior_of(p)[k];
        for (const auto& p : F.pieces) {
            const double* u = prior_of(p);
            double f[24];
            hex8::internal_force(p.reference(F.ref), hex8::rotation(p.reference(F.ref), u), p.mu, p.section ? 0. : p.kappa, u, 0, nullptr, nullptr, nullptr, f);
            for (int k = 0; k < 24; ++k) f[k] = -f[k];
            scatter(p, f, F.load);
        }
        const auto seam = carried(F, F.rim, F.nodeFirm);
        for (std::size_t n = 0; n < N; ++n) {
            if (F.loose[n] > 0.) {   // it hangs on nothing and stays by the scan
                std::fill_n(&F.load[3 * n], 3, 0.);
                continue;
            }
            const double g[3] = {gravity.x, gravity.y, gravity.z};
            for (std::size_t i = 0; i < 3; ++i) {
                double held = F.robin[n] * prior[3 * n + i];
                for (std::size_t j = 0; j < 3; ++j) held += F.slide[n][3 * i + j] * prior[3 * n + j];
                F.load[3 * n + i] += F.nodeWeightKg[n] * g[i] - scale * held;
            }
            F.load[3 * n] -= seam[n].x; F.load[3 * n + 1] -= seam[n].y; F.load[3 * n + 2] -= seam[n].z;
        }
    }
    std::vector<double> cover_load(const Region& R, Vec3 gravity) const {
        const auto& F = fields[0];
        const auto N = R.nodeLattice.size(), M = F.nodeLattice.size();
        std::vector<double> out(3 * N, 0.);
        struct Place { std::int32_t piece = -1; double w[8]; };
        std::vector<Place> place(N);
        std::vector<double> mass(M, 0.);
        for (const auto& p : R.pieces) {
            std::array<std::int64_t, 3> element;
            const auto q = F.load.size() == 3 * M ? field_piece(R, p, element) : -1;
            if (q < 0) continue;
            for (int c = 0; c < 8; ++c) {
                const auto n = static_cast<std::size_t>(p.nodes[static_cast<std::size_t>(c)]);
                if (place[n].piece >= 0) continue;
                place[n].piece = q;
                field_weights(R, F, p, c, element, place[n].w);
                for (std::size_t k = 0; k < 8; ++k)
                    mass[static_cast<std::size_t>(F.pieces[static_cast<std::size_t>(q)].nodes[k])] += place[n].w[k] * R.nodeMassKg[n];
            }
        }
        for (std::size_t n = 0; n < N; ++n) {
            if (place[n].piece < 0) {
                out[3 * n] = R.nodeWeightKg[n] * gravity.x; out[3 * n + 1] = R.nodeWeightKg[n] * gravity.y; out[3 * n + 2] = R.nodeWeightKg[n] * gravity.z;
                continue;
            }
            for (std::size_t k = 0; k < 8; ++k) {
                const auto m = static_cast<std::size_t>(F.pieces[static_cast<std::size_t>(place[n].piece)].nodes[k]);
                if (!(mass[m] > 0.)) continue;
                const double part = F.nodeShare[m] * place[n].w[k] * R.nodeMassKg[n] / mass[m];
                for (std::size_t i = 0; i < 3; ++i) out[3 * n + i] += part * F.load[3 * m + i];
            }
        }
        return out;
    }

    // Where the field's box is. True when it has to be another: ``F`` then has that box, without its elements.
    bool field_box(const Region& R, Region& F) const {
        if (R.pieces.empty()) return false;
        const double grain = 2. * F.edgeMax;
        double lo[3], hi[3];
        const double c[3] = {R.centre.x, R.centre.y, R.centre.z};
        if (!F.declared) for (int a = 0; a < 3; ++a) {
            const double at = std::round(c[a] / grain) * grain;
            lo[a] = at - FIELD_HALF_MM;
            hi[a] = at + FIELD_HALF_MM;
        } else {
            const double f[3] = {F.centre.x, F.centre.y, F.centre.z}, h[3] = {F.half.x, F.half.y, F.half.z};
            bool grew = false;
            for (int a = 0; a < 3; ++a) {
                lo[a] = f[a] - h[a];
                hi[a] = f[a] + h[a];
                while (c[a] - FIELD_MARGIN_MM < lo[a]) { lo[a] -= grain; grew = true; }
                while (c[a] + FIELD_MARGIN_MM > hi[a]) { hi[a] += grain; grew = true; }
            }
            if (!grew) return false;
        }
        F.declared = true;
        F.centre = {.5 * (lo[0] + hi[0]), .5 * (lo[1] + hi[1]), .5 * (lo[2] + hi[2])};
        F.half = {.5 * (hi[0] - lo[0]), .5 * (hi[1] - lo[1]), .5 * (hi[2] - lo[2])};
        candidates_of(F);
        F.fullCheck = true;
        F.topoValid = false;
        return true;
    }

    // What the cover stands for in the field: the share of each element's stiffness, where its nodes are, and the force it
    // passes on.
    void field_load(const Region& R) {
        auto& F = fields[0];
        const auto P = F.pieces.size(), N = F.nodeLattice.size();
        F.share.assign(P, 0.);
        F.nodeShare.assign(N, 0.);
        F.hat = F.u;
        F.outer.assign(3 * N, 0.);
        F.firm.assign(N, 0.);
        if (R.pieces.empty()) return;
        std::vector<double> softer, spring;
        if (!R.leaving.empty()) lead_back(R, softer, spring);
        auto k = edge_springs(R);
        if (!spring.empty()) for (std::size_t n = 0; n < k.size(); ++n) k[n] += spring[n];
        const auto through = carried(R, R.pull, k);
        // The edge answers a motion of the field with its springs. The field's solve counts on that answer, or a part of
        // it softer than the springs would overshoot, and each tick more. Nothing is left of the term once they agree.
        const double scale = 1. + std::accumulate(R.ratios.begin(), R.ratios.end(), 0.);
        const bool known = R.under.size() == R.u.size();
        std::vector<std::uint8_t> passed(R.nodeLattice.size(), 0);
        std::vector<double> placed(N, 0.);
        const int ratio = F.s / R.s;
        // A corner of a covered element where the cover has no node continues the nearest covered element's motion.
        std::vector<std::pair<double, std::int32_t>> nearest(N, {1e300, -1});
        for (std::size_t i = 0; i < R.pieces.size(); ++i) {
            const auto& p = R.pieces[i];
            std::array<std::int64_t, 3> element;
            const auto q = field_piece(R, p, element);
            if (q < 0) continue;
            const auto& coarse = F.pieces[static_cast<std::size_t>(q)];
            F.share[static_cast<std::size_t>(q)] += (softer.empty() ? 1. : softer[i]) * p.mu * static_cast<double>(p.count);
            const auto e = eijk(R, p.gid);
            for (int c = 0; c < 8; ++c) {
                double d = 0.;
                for (std::size_t a = 0; a < 3; ++a) {
                    const double x = static_cast<double>((element[a] + hex8::CORNER[c][a]) * ratio - e[a]) - .5;
                    d += x * x;
                }
                auto& best = nearest[static_cast<std::size_t>(coarse.nodes[static_cast<std::size_t>(c)])];
                if (d < best.first) best = {d, static_cast<std::int32_t>(i)};
            }
            for (int c = 0; c < 8; ++c) {
                const auto n = static_cast<std::size_t>(p.nodes[static_cast<std::size_t>(c)]);
                // A node of both lattices.
                int corner = 0;
                bool shared = true;
                for (std::size_t a = 0; a < 3; ++a) {
                    const auto at = e[a] + hex8::CORNER[c][a] - element[a] * ratio;
                    shared = shared && (at == 0 || at == ratio);
                    corner = 2 * corner + (at == ratio);
                }
                if (shared) {
                    const auto m = static_cast<std::size_t>(coarse.nodes[static_cast<std::size_t>(corner)]);
                    // Sides that are parted here count by their stiffness.
                    const double firm = p.mu * static_cast<double>(p.count);
                    if (placed[m] == 0.) std::fill_n(&F.hat[3 * m], 3, 0.);
                    for (std::size_t a = 0; a < 3; ++a) F.hat[3 * m + a] += firm * R.u[3 * n + a];
                    placed[m] += firm;
                }
                if (std::exchange(passed[n], 1)) continue;
                Vec3 f = -1. * through[n];
                const double firm = scale * k[n];
                if (known && firm > 0.)
                    f = f + firm * Vec3{R.u[3 * n] - R.under[3 * n], R.u[3 * n + 1] - R.under[3 * n + 1], R.u[3 * n + 2] - R.under[3 * n + 2]};
                if (f.x == 0. && f.y == 0. && f.z == 0. && !(firm > 0.)) continue;
                double w[8];
                field_weights(R, F, p, c, element, w);
                for (int j = 0; j < 8; ++j) {
                    const auto m = static_cast<std::size_t>(coarse.nodes[static_cast<std::size_t>(j)]);
                    F.firm[m] += w[j] * firm;
                    F.outer[3 * m] += w[j] * f.x;
                    F.outer[3 * m + 1] += w[j] * f.y;
                    F.outer[3 * m + 2] += w[j] * f.z;
                }
            }
        }
        for (std::size_t m = 0; m < N; ++m) {
            if (placed[m] > 0.) for (std::size_t a = 0; a < 3; ++a) F.hat[3 * m + a] /= placed[m];
            if (placed[m] > 0. || nearest[m].second < 0) continue;
            const auto& p = R.pieces[static_cast<std::size_t>(nearest[m].second)];
            const auto e = eijk(R, p.gid);
            const auto id = F.nodeLattice[m];
            const std::array<std::int64_t, 3> at{id / (F.NL[2] * F.NL[1]), (id / F.NL[2]) % F.NL[1], id % F.NL[2]};
            double w[8];
            for (int c = 0; c < 8; ++c) {   // affine, from the element's mean gradient
                w[c] = .125;
                for (std::size_t a = 0; a < 3; ++a)
                    w[c] += (hex8::CORNER[c][a] ? .25 : -.25) * (static_cast<double>(at[a] * ratio - e[a]) - .5);
            }
            for (std::size_t i = 0; i < 3; ++i) {
                double sum = 0.;
                for (std::size_t c = 0; c < 8; ++c) sum += w[c] * R.u[3 * static_cast<std::size_t>(p.nodes[c]) + i];
                F.hat[3 * m + i] = sum;
            }
        }
        std::vector<double> whole(N, 0.);
        for (std::size_t q = 0; q < P; ++q) {
            const auto& piece = F.pieces[q];
            const double all = piece.mu * static_cast<double>(piece.count);
            F.share[q] = all > 0. ? std::min(1., F.share[q] / all) : 0.;
            for (auto n : piece.nodes) {
                whole[static_cast<std::size_t>(n)] += static_cast<double>(piece.count);
                F.nodeShare[static_cast<std::size_t>(n)] += F.share[q] * static_cast<double>(piece.count);
            }
        }
        for (std::size_t n = 0; n < N; ++n) F.nodeShare[n] = whole[n] > 0. ? F.nodeShare[n] / whole[n] : 0.;
    }

    // The field's tick runs beside the rest of the world: it starts from what the cover's step leaves at the end of a soft
    // tick, and the next tick begins by waiting for it. The result depends on that order alone, not on the time it takes.
    // Between the two, every reader sees ``shown``, the displacement the last tick used.
    void field_join() const { if (coming.valid()) coming.get(); }
    void grown_join() const { if (growing.valid()) growing.get(); }
    void field_take() {
        if (fields.empty()) return;
        field_join();
        coming = {};
        shown = fields[0].u;
    }
    void field_under(Region& R) const {
        if (!on_field(R)) return;
        field_at(R, fields[0].u, R.under);
        double moved = R.under.size() == R.seen.size() ? 0. : 1.;
        for (std::size_t i = 0; i < R.under.size() && i < R.seen.size(); ++i) moved = std::max(moved, std::fabs(R.under[i] - R.seen[i]));
        if (moved > REST_MM) R.atRest = R.restHeld = false;
    }
    // The box, where it has to be declared, with the strain that carries its weight.
    bool field_open(Region& R, const MaterialGrid& grid, double dt, const SoftParameters& params, Vec3 gravity) {
        auto& F = fields[0];
        if (F.declared) return false;
        F.submerged = R.submerged;
        F.immersed = R.immersed;
        if (!field_box(R, F)) return false;
        sync_region(F, grid);
        keep_prior(F, params, gravity, dt);
        F.load.assign(3 * F.nodeLattice.size(), 0.);
        F.nodeShare.assign(F.nodeLattice.size(), 0.);
        // Without the layer the cover has sagged under the weight that is carried from here on. With nothing on the tissue
        // that is all its displacement is, and its creep would take seconds to forget it.
        if (R.contacts.empty() && R.loads.empty() && R.holds.empty() && R.dirichlet.empty()) {
            std::fill(R.u.begin(), R.u.end(), 0.);
            std::fill(R.v.begin(), R.v.end(), 0.);
            for (auto& p : R.pieces) std::fill(p.z.begin(), p.z.end(), 0.);
            R.history.clear();
        }
        return true;
    }
    // A LARGER BOX. Its elements and the strain that carries their weight take longer than a tick, and the cover is still
    // FIELD_MARGIN_MM from the side. So the larger field is made beside the ticks, from the material of the tick that asked
    // for it, and takes over a fixed number of ticks later with the state the smaller one has by then.
    static constexpr int FIELD_GROWS = 12;   // ticks
    std::vector<Region> larger;              // the one being made
    std::uint32_t grownIn = 0;               // ticks until it takes over, 0 without one
    std::shared_future<void> growing;
    void field_grow(const Region& R, const MaterialGrid& grid, double dt, const SoftParameters& params, Vec3 gravity) {
        const auto& F = fields[0];
        if (!larger.empty() || R.pieces.empty()) return;
        const double near = FIELD_MARGIN_MM;
        const auto out = [&](double c, double at, double half) { return c - near < at - half || c + near > at + half; };
        if (!out(R.centre.x, F.centre.x, F.half.x) && !out(R.centre.y, F.centre.y, F.half.y) && !out(R.centre.z, F.centre.z, F.half.z)) return;
        larger.push_back(F);
        auto& G = larger[0];
        field_box(R, G);
        G.solver = std::make_shared<softsolve::Solver>();
        G.solverTopo = false;
        G.embValid = G.publishedBasis = false;
        // What the smaller box has stays as it is. The rest is read here, before another edit.
        std::vector<std::vector<Piece>> parts(G.candidates.size());
        pool->run((parts.size() + 15) / 16, [&](std::size_t t) {
            for (auto i = 16 * t; i < std::min(parts.size(), 16 * t + 16); ++i) {
                const auto gid = G.candidates[i];
                const auto [first, last] = by_gid(F.pieces, gid);
                parts[i].assign(first, last);
                if (first != last) continue;
                parts[i] = split(G, gid, element_bits(G, grid, gid), parted_faces(G, grid, gid));
                for (auto& p : parts[i]) measure(G, p);
            }
        });
        std::vector<Piece> next;
        for (auto& some : parts) for (auto& p : some) next.push_back(std::move(p));
        G.fullCheck = false;
        G.schedule.invalidate(G.discarded);
        G.restKept = false;
        install(G, grid, std::move(next));
        G.lane = aside.get();
        grownIn = FIELD_GROWS;
        const auto act = [this, params, gravity, dt] {
            keep_prior(larger[0], params, gravity, dt);
            embeddings(larger[0]);
        };
        if (inlineField) act();
        else growing = aside->prepare(act);
    }
    // True when the larger field took over.
    bool field_grown(const MaterialGrid& grid) {
        if (larger.empty() || --grownIn) return false;
        grown_join();
        growing = {};
        auto& F = fields[0];
        auto G = std::move(larger[0]);
        larger.clear();
        if (G.submerged != F.submerged || G.immersed != F.immersed) {
            G.submerged = F.submerged;
            G.immersed = F.immersed;
            for (auto& p : G.pieces) measure(G, p);
            G.topoValid = false;
        }
        if (G.releasedTies.size() != F.releasedTies.size()) {
            G.releasedTies = F.releasedTies;
            G.fullCheck = true;
            G.topoValid = false;
        }
        sync_region(G, grid);
        G.history.assign(F.history.size(), std::vector<double>(G.u.size(), 0.));
        for (auto& p : G.pieces) {
            const auto [first, last] = by_gid(F.pieces, p.gid);
            const auto was = std::find_if(first, last, [&](const Piece& q) { return bit(q.bits, p.anchor); });
            if (was == last) continue;
            p.z = was->z;
            for (std::size_t c = 0; c < 8; ++c) for (std::size_t i = 0; i < 3; ++i) {
                const auto to = 3 * static_cast<std::size_t>(p.nodes[c]) + i, from = 3 * static_cast<std::size_t>(was->nodes[c]) + i;
                G.u[to] = F.u[from];
                G.v[to] = F.v[from];
                for (std::size_t h = 0; h < G.history.size(); ++h) G.history[h][to] = F.history[h][from];
            }
        }
        G.load.assign(G.u.size(), 0.);
        G.nodeShare.assign(G.nodeLattice.size(), 0.);
        G.atRest = G.settleDue = false;
        F = std::move(G);
        return true;
    }
    void field_give(const MaterialGrid& grid, double dt, const SoftParameters& params, Vec3 gravity) {
        if (fields.empty()) return;
        auto& F = fields[0];
        auto& R = regions[fieldOver];
        const double start = now_ms();
        bool changed = field_open(R, grid, dt, params, gravity);
        if (!F.declared) return;
        if (F.submerged != R.submerged || F.immersed != R.immersed) {
            F.submerged = R.submerged;
            F.immersed = R.immersed;
            for (auto& p : F.pieces) measure(F, p);
            F.topoValid = false;
        }
        if (F.releasedTies.size() != R.releasedTies.size()) {   // releases only accumulate
            F.releasedTies = R.releasedTies;
            F.fullCheck = true;
            F.topoValid = false;
        }
        changed = sync_region(F, grid) || changed;
        changed = field_grown(grid) || changed;
        field_grow(R, grid, dt, params, gravity);
        const bool still = R.pieces.empty() || R.atRest;
        const double synced = now_ms();
        field_load(R);
        shown = F.u;
        fieldParts = {synced - start, now_ms() - synced, 0.};
        if (F.atRest && still && !changed) return;
        F.lane = beside.get();
        const auto act = [this, dt, params, still, changed, gravity] {
            auto& F = fields[0];
            const double start = now_ms();
            if (changed) weigh(F, gravity, dt);
            auto own = params;
            own.tolerance = std::max(own.tolerance, FIELD_TOLERANCE);
            step(F, dt, own, gravity);
            double travel = 0.;
            if (F.report.converged) for (double v : F.v) travel = std::max(travel, std::fabs(v) * dt);
            else std::fill(F.v.begin(), F.v.end(), 0.);
            F.atRest = still && F.report.converged && travel <= REST_MM;
            fieldParts[2] = now_ms() - start;
        };
        if (inlineField) act();
        else coming = beside->prepare(act);
    }
    // DRAWING. Beyond the cover the tissue is drawn where the field has it. A micrometre is below anything drawn: a node that
    // has moved less since its tissue was last sent counts as where it was sent, and tissue nearer to the scan than that stays
    // on it. So only the tissue around nodes that moved is looked at again.
    static constexpr double DRAWN_MM = 1e-3;
    template<class Row> struct AroundChange {
        std::vector<std::int64_t> keys;   // ascending, with their rows
        std::vector<Row> rows;
        std::vector<std::int64_t> gone;
    };
    template<class Row> struct Around {   // the display's rows of the field's tissue, on where it has one
        std::vector<std::int64_t> keys, cover;
        std::vector<Row> rows;
        std::vector<std::uint8_t> on, covered;
        std::vector<std::int32_t> first, of;   // the keys of each piece slot
    };
    Around<std::array<double, 3>> deformationAround;
    Around<std::array<std::uint32_t, 4>> pialAround;
    std::vector<std::int32_t> pialTaken;  // the vertices of the pia that a region draws
    std::vector<double> sent;             // where the display has each node
    bool drawn_around() const { return !fields.empty() && fields[0].declared && shown.size() == 3 * fields[0].nodeLattice.size(); }
    // Takes the nodes that moved into ``sent``. Per piece slot, whether one of its nodes did; none for all of them.
    std::vector<std::uint8_t> around_nodes() {
        const auto& F = fields[0];
        if (!F.publishedBasis || sent.size() != shown.size()) {
            sent = shown;
            return {};
        }
        std::vector<std::uint8_t> moved(shown.size() / 3, 0), out(F.pieceIndex.size(), 0);
        for (std::size_t n = 0; n < moved.size(); ++n) {
            const Vec3 d{shown[3 * n] - sent[3 * n], shown[3 * n + 1] - sent[3 * n + 1], shown[3 * n + 2] - sent[3 * n + 2]};
            if (norm(d) < DRAWN_MM) continue;
            moved[n] = 1;
            std::copy_n(&shown[3 * n], 3, &sent[3 * n]);
        }
        for (const auto& p : F.pieces)
            out[static_cast<std::size_t>(p.slot)] = std::any_of(p.nodes.begin(), p.nodes.end(), [&](auto n) { return moved[static_cast<std::size_t>(n)]; });
        return out;
    }
    template<class Row, class Key, class Name, class Draw>
    void around(Around<Row>& A, const std::vector<Key>& ids, const std::vector<Embedding>& places, const std::vector<Key>& cover,
                const std::vector<std::uint8_t>& moved, AroundChange<Row>& change, const Name& name, const Draw& draw) const {
        const auto& F = fields[0];
        const auto N = ids.size();
        std::vector<std::uint8_t> look(N, moved.empty());
        if (moved.empty()) {   // the field's lattice is another: keep the rows by their keys
            Around<Row> was = std::move(A);
            A = {};
            A.on.assign(N, 0);
            A.rows.resize(N);
            std::size_t h = 0;
            for (std::size_t i = 0; i < N; ++i) {
                A.keys.push_back(name(ids[i]));
                for (; h < was.keys.size() && was.keys[h] < A.keys[i]; ++h) if (was.on[h]) change.gone.push_back(was.keys[h]);
                if (h < was.keys.size() && was.keys[h] == A.keys[i]) {
                    A.on[i] = was.on[h];
                    A.rows[i] = was.rows[h++];
                }
            }
            for (; h < was.keys.size(); ++h) if (was.on[h]) change.gone.push_back(was.keys[h]);
            A.first.assign(F.pieceIndex.size() + 1, 0);
            for (const auto& e : places) if (e.piece >= 0) ++A.first[static_cast<std::size_t>(e.piece) + 1];   // none: its tissue was removed
            std::partial_sum(A.first.begin(), A.first.end(), A.first.begin());
            A.of.resize(N);
            auto at = A.first;
            for (std::size_t i = 0; i < N; ++i) if (places[i].piece >= 0) A.of[static_cast<std::size_t>(at[static_cast<std::size_t>(places[i].piece)]++)] = static_cast<std::int32_t>(i);
        } else {
            for (std::size_t q = 0; q < moved.size(); ++q)
                if (moved[q]) for (auto i = A.first[q]; i < A.first[q + 1]; ++i) look[static_cast<std::size_t>(A.of[static_cast<std::size_t>(i)])] = 1;
        }
        const std::vector<std::int64_t> covers(cover.begin(), cover.end());
        if (A.covered.size() != N || A.cover != covers) {
            std::vector<std::uint8_t> now(N, 0);
            for (std::size_t i = 0, c = 0; i < N; ++i) {
                while (c < cover.size() && cover[c] < ids[i]) ++c;
                now[i] = c < cover.size() && cover[c] == ids[i];
                look[i] |= A.covered.size() != N || now[i] != A.covered[i];
            }
            A.covered = std::move(now);
            A.cover = covers;
        }
        constexpr std::size_t CHUNK = 4096;
        std::vector<std::vector<std::int64_t>> came((N + CHUNK - 1) / CHUNK), went(came.size());
        pool->run(came.size(), [&](std::size_t t) {
            for (auto i = CHUNK * t; i < std::min(N, CHUNK * (t + 1)); ++i) {
                if (!look[i]) continue;
                Vec3 d{};
                if (!A.covered[i] && places[i].piece >= 0) for (std::size_t c = 0; c < 8; ++c) {
                    const double* u = &sent[3 * static_cast<std::size_t>(F.pieces[static_cast<std::size_t>(F.pieceIndex[static_cast<std::size_t>(places[i].piece)])].nodes[c])];
                    d = d + places[i].w[c] * Vec3{u[0], u[1], u[2]};
                }
                Row row{};
                if (A.covered[i] || norm(d) < DRAWN_MM || !draw(ids[i], d, row)) {
                    if (std::exchange(A.on[i], 0)) went[t].push_back(static_cast<std::int64_t>(i));
                } else if (!A.on[i] || std::memcmp(&A.rows[i], &row, sizeof row) != 0) {
                    A.on[i] = 1;
                    A.rows[i] = row;
                    came[t].push_back(static_cast<std::int64_t>(i));
                }
            }
        });
        std::vector<std::int64_t> gone;
        change.keys.reserve(N);
        change.rows.reserve(N);
        for (const auto& some : came) for (auto i : some) {
            change.keys.push_back(A.keys[static_cast<std::size_t>(i)]);
            change.rows.push_back(A.rows[static_cast<std::size_t>(i)]);
        }
        for (const auto& some : went) for (auto i : some) gone.push_back(A.keys[static_cast<std::size_t>(i)]);
        std::vector<std::int64_t> all;
        std::set_union(change.gone.begin(), change.gone.end(), gone.begin(), gone.end(), std::back_inserter(all));
        change.gone = std::move(all);
    }
    bool inlineField = false;   // RESECTIONLAB_REFERENCE_PATHS=soft-inline-field: on the tick thread, the same result
    std::vector<double> shown;
    std::array<double, 3> fieldParts{};   // ms: pieces, load, step beside the tick
    std::shared_future<void> coming;
    std::unique_ptr<Pool> aside = std::make_unique<Pool>(2);    // for the larger field
    std::unique_ptr<Pool> beside = std::make_unique<Pool>(3);   // destroyed, with its task, before the field
