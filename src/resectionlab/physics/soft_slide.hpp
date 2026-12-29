// Jaws that slide on the tissue they hold: the limits of a group of hold springs (HoldLimit), applied in the step.
// Part of soft.cpp, not a standalone header: soft.cpp includes it once, inside struct Soft::Impl, so the family still compiles as one
// unit with the same code and inlining.

    // The step is solved without limits first: that is what the jaws would have to pass on. Where their friction, or their
    // clamp along the axis, does not carry it, the springs of the group stop acting in those directions and load the tissue
    // with the limit instead, evenly over the patch and with the moment that goes with it (Coulomb: a sliding face has a load
    // and no stiffness). The step is solved again with that. Friction and clamp give way one after the other, so a step has
    // at most two more solves, and one within its limits is what it was without them.
    struct Slider {
        HoldLimit limit;
        std::vector<std::size_t> holds;       // of the step's list
        std::vector<Vec3> arms;               // from the middle of the patch
        bool slides = false, opens = false;
        HoldSlide out;
    };

    // What a hold gives the tissue at ``d`` from its rest point.
    static Vec3 resisted(const HoldSpring& h, Vec3 s) {
        const double a = physics::dot(s, h.axis);
        return h.stiffness * ((h.opens ? 0. : a) * h.axis + (h.slides ? 0. : 1.) * (s - a * h.axis));
    }
    static Vec3 passed(const HoldSpring& h, Vec3 d) {
        const Vec3 s = h.target - (h.rest + d);
        return h.slides || h.opens ? h.load + resisted(h, s) : s * h.stiffness;
    }

    static Vec3 displaced(const Region& R, const Embedding& e, const std::vector<double>& x) {
        Vec3 d;
        const auto& piece = R.pieces[static_cast<std::size_t>(e.piece)];
        for (int c = 0; c < 8; ++c) {
            const auto n = 3 * static_cast<std::size_t>(piece.nodes[static_cast<std::size_t>(c)]);
            d = d + e.w[c] * Vec3{x[n], x[n + 1], x[n + 2]};
        }
        return d;
    }

    static std::vector<Slider> sliders(const Region& R, const System& S, const std::vector<HoldSpring>& holds) {
        std::map<int, Slider> groups;
        for (std::size_t h = 0; h < holds.size(); ++h) {
            const auto it = holds[h].limit < 0 || S.holdEmb[h].piece < 0 ? R.limits.end() : R.limits.find(holds[h].limit);
            if (it == R.limits.end()) continue;
            auto& g = groups[it->first];
            g.limit = it->second;
            g.out.limit = it->first;
            g.holds.push_back(h);
        }
        std::vector<Slider> out;
        for (auto& [id, g] : groups) {
            Vec3 middle;
            for (auto h : g.holds) middle = middle + (1. / g.holds.size()) * holds[h].target;
            for (auto h : g.holds) g.arms.push_back(holds[h].target - middle);
            out.push_back(std::move(g));
        }
        return out;
    }

    // True: a limit was passed at ``x``. ``holds`` and ``rhs`` have the loads there, and the step has to be solved again.
    static bool slide(std::vector<Slider>& all, const Region& R, const System& S, std::vector<HoldSpring>& holds,
                      const std::vector<double>& x, std::vector<double>& rhs) {
        const auto past = [](double value, double limit) { return value > limit * (1. + 1e-9) + 1e-12; };
        bool again = false;
        for (auto& g : all) {
            const Vec3 axis = g.limit.axis, u = unit(cross(axis, std::fabs(axis.x) < .8 ? Vec3{1., 0., 0.} : Vec3{0., 1., 0.})),
                       v = cross(axis, u);
            Vec3 shear, tilt;
            double press = 0., twist = 0., polar = 0., uu = 0., uv = 0., vv = 0.;
            for (std::size_t i = 0; i < g.holds.size(); ++i) {
                const Vec3 f = passed(holds[g.holds[i]], displaced(R, S.holdEmb[g.holds[i]], x)), r = g.arms[i];
                const double a = physics::dot(axis, f), ru = physics::dot(r, u), rv = physics::dot(r, v);
                shear = shear + (f - a * axis);
                press += a;
                twist += physics::dot(axis, cross(r, f));
                tilt = tilt + (a * rv) * u - (a * ru) * v;
                uu += ru * ru; uv += ru * rv; vv += rv * rv;
            }
            polar = uu + vv;
            if (!g.out.solves) g.out.force = shear + press * axis, g.out.moment = twist * axis + tilt;
            const bool slides = !g.slides && (past(physics::norm(shear), g.limit.across) || past(std::fabs(twist), g.limit.twist));
            const bool opens = !g.opens && (past(std::fabs(press), g.limit.along) || past(physics::norm(tilt), g.limit.tilt));
            if (!slides && !opens) continue;
            again = true;
            ++g.out.solves;
            g.slides |= slides;
            g.opens |= opens;
            shear = std::min(1., g.limit.across / std::max(physics::norm(shear), 1e-300)) * shear;
            twist = std::clamp(twist, -g.limit.twist, g.limit.twist);
            press = std::clamp(press, -g.limit.along, g.limit.along);
            tilt = std::min(1., g.limit.tilt / std::max(physics::norm(tilt), 1e-300)) * tilt;
            // The gradient of the pressure over the patch that tilts it: its second moments, kept regular on a line of samples.
            const double keep = 1e-9 * polar + 1e-300, a = uu + keep, c = vv + keep, det = a * c - uv * uv;
            const double pu = -physics::dot(tilt, v), pv = physics::dot(tilt, u);
            const double gu = (c * pu - uv * pv) / det, gv = (a * pv - uv * pu) / det;
            if (std::getenv("C5SLIDE")) {
                const auto i=g.holds.front(); const auto& e=S.holdEmb[i]; auto& p=R.pieces[e.piece];
                std::fprintf(stderr,"SLIDE piece=%d gid=%lld bits=%llx rest=%.10g,%.10g,%.10g count=%zu opens=%d slides=%d polar=%.12g uu=%.12g uv=%.12g vv=%.12g keep=%.12g det=%.12g pu=%.12g pv=%.12g gu=%.12g gv=%.12g press=%.12g\n",e.piece,(long long)p.gid,(unsigned long long)p.bits.front(),holds[i].rest.x,holds[i].rest.y,holds[i].rest.z,g.holds.size(),int(opens),int(slides),polar,uu,uv,vv,keep,det,pu,pv,gu,gv,press);
            }
            const double even = 1. / g.holds.size();
            for (std::size_t i = 0; i < g.holds.size(); ++i) {
                auto& hold = holds[g.holds[i]];
                const Vec3 before = passed(hold, {}), r = g.arms[i];
                hold.axis = axis;
                if (slides) hold.load = hold.load + even * shear + (polar > 0. ? twist / polar : 0.) * cross(axis, r);
                if (opens) hold.load = hold.load + (even * press + gu * physics::dot(r, u) + gv * physics::dot(r, v)) * axis;
                hold.slides |= slides;
                hold.opens |= opens;
                const Vec3 f = passed(hold, {}) - before;
                const auto& e = S.holdEmb[g.holds[i]];
                const auto& piece = R.pieces[static_cast<std::size_t>(e.piece)];
                for (int k = 0; k < 8; ++k) {
                    const auto n = 3 * static_cast<std::size_t>(piece.nodes[static_cast<std::size_t>(k)]);
                    rhs[n] += e.w[k] * f.x; rhs[n + 1] += e.w[k] * f.y; rhs[n + 2] += e.w[k] * f.z;
                }
            }
        }
        return again;
    }

    // A group that has slid holds the tissue from now on where its springs carry what it passed on.
    static void slid_to(std::vector<Slider>& all, const Region& R, const System& S, std::vector<HoldSpring>& holds, const std::vector<double>& x) {
        for (auto& g : all) if (g.out.solves) for (auto h : g.holds) {
            auto& hold = holds[h];
            const Vec3 d = displaced(R, S.holdEmb[h], x), target = hold.rest + d + (1. / hold.stiffness) * passed(hold, d);
            g.out.back.emplace_back(hold.id, hold.target - target);
            hold.target = target;
            hold.slides = hold.opens = false;
        }
    }
