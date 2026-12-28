// Phase-averaged mechanistic cutting in RAS mm, N, s. The sampling lattice records occupancy.
// Cutting force is integrated on the engaged flutes, independent of how many centres crossed this tick.
//
// The instrument's ``rotaryRevision`` selects the thrust law (one law; tools differ only by geometry numbers):
// 1 (P4a, kept for recorded scenes): thrust = sum z Kf h0 (h/h0)^p dL, the chip area's radial width dL
//   with no projection of the edge force onto the feed.
// 2 (Q3): the edge's normal force K h dL acts along the cutting profile's normal and only its component along the
//   feed is thrust: thrust = sum z Kf h0 (h/h0)^p dL (n_profile . feed). The profile is the tool's radius profile at
//   its end: a ball (normal of the round envelope, n . axis = cos theta, which integrates to pi R / 4 on a full
//   plunge) or, with ``pointAngleDeg`` > 0, a conical point of half angle kappa (n . axis = sin kappa: a twist drill's
//   lips give Kf f R sin kappa per revolution). A drill point with a chisel edge (``pointAreaMm2`` > 0, the projected
//   area of its web) adds the indentation thrust H A (n_axis . feed) of the label's ``indentationHardnessMPa`` while
//   material is under its apex; that term does not depend on feed or speed. A burr has no chisel edge (area 0).
//   Removal still follows the capsule envelope; the point profile enters the force only.
// 3: the same projected thrust, with finite spring recovery during powered feed. Only the cylindrical span
//   of a side flute is sharp. Its rounded ends and the rest of the assembly remain solids in contact.
#include "cutting.hpp"
#include "contact.hpp"

#include <algorithm>
#include <cmath>
#include <stdexcept>

namespace resectionlab::physics {
namespace {

double value(const NumericMap& p, const char* key) {
    for (const auto& [name, x] : p) if (name == key) return x;
    return 0.;
}

struct Engagement {
    // Integral of projected area and its first inverse radial moment (effective edge length).
    double area = 0., length = 0.;
    double thrustLength = 0.;   // revision 2: sum of dL (n_profile . feed)
    double point = 0.;          // revision 2: chisel area under material times (axis . feed), mm^2
};

// At radius r an element sweeps circumference 2 pi r. Its angle-averaged chip area on one
// flute is dA_projected / (2 pi r) times feed per tooth. For a full axial cut the effective
// length integrates to R. For a side flute engaged over half its circumference it is L/pi.
// kappa: half angle of a conical point (radians, 0: the round envelope's own normal is the profile).
template<class Probe>
void integrate(const Capsule& cap, Vec3 axis, Vec3 dir, double h, double kappa, bool flankOnly, bool flatBurr, Probe probe) {
    const double R = cap.radius, L = norm(cap.b - cap.a);
    const Vec3 e = unit(cross(axis, std::fabs(axis.z) < .9 ? Vec3{0,0,1} : Vec3{1,0,0}));
    const Vec3 f = cross(axis, e);
    const int az = std::max(32, int(std::ceil(2. * M_PI * R / h)));
    const int rows = std::max(12, int(std::ceil(.5 * M_PI * R / h)));
    const int slices = int(std::ceil(L / h));
    for (int j = 0; j < az; ++j) {
        const double phi = (j + .5) * 2. * M_PI / az;
        const Vec3 radial = e * std::cos(phi) + f * std::sin(phi);
        auto sample = [&](Vec3 p, Vec3 n, Vec3 profile, double ds, double r) {
            const double width = ds * dot(n, dir) / az;
            if (width > 0.) probe(p, n, width, 2. * M_PI * r * width, std::max(0., dot(profile, dir)));
        };
        for (int i = 0; i < slices; ++i)
            sample(cap.a + (cap.b - cap.a) * ((i + .5) / slices) + radial * R, radial, radial, L / slices, R);
        if (flankOnly) continue;
        if (flatBurr) {
            // End-cutting cylinder. Discretise the circular face in equal radial
            // strips. Each edge length dr carries a projected area 2 pi r dr.
            // The rear shoulder is blunt, so no second cutting face on retraction.
            const double dr = R / rows;
            for (int i = 0; i < rows; ++i) {
                const double r = (i + .5) * dr;
                sample(cap.b + radial * r, axis, axis, dr, r);
            }
            continue;
        }
        // Round envelope of the working part, including the end caps of legacy side edges.
        for (int i = 0; i < rows; ++i) {
            const double step = .5 * M_PI / rows, theta = (i + .5) * step;
            for (int sign : {-1, 1}) {
                const Vec3 n = radial * std::sin(theta) + axis * (sign * std::cos(theta));
                const Vec3 profile = kappa > 0. ? radial * std::cos(kappa) + axis * (sign * std::sin(kappa)) : n;
                sample((sign > 0 ? cap.b : cap.a) + R * n, n, profile, R * step, R * std::sin(theta));
            }
        }
    }
}

}  // namespace

void Cutting::rotary(World& world, int slot) {
    const auto& hand = world.hands().hand[slot];
    if (!hand.inserted) return;
    const auto* entry = scene_->instrument(hand.instrument);
    const double revision = entry ? value(entry->numbers, "rotaryRevision") : 0.;
    if (revision != 1. && revision != 2. && revision != 3.) return;
    const bool projected = revision >= 2.;
    const double pointDeg = projected ? value(entry->numbers, "pointAngleDeg") : 0.;
    const double kappa = pointDeg > 0. && pointDeg < 180. ? .5 * pointDeg * M_PI / 180. : 0.;
    const double pointArea = projected ? std::max(0., value(entry->numbers, "pointAreaMm2")) : 0.;
    bool driven = hand.active;
    for (const auto& o : world.pending().outcomes)
        if (o.slot == slot_name(slot) && o.operation == "apply" && o.status != "refused") driven = true;
    auto& report = hands_[slot];
    auto& s = report.rotary;
    auto* contact = world.find<Contact>();
    const auto& grid = *world.find<MaterialGrid>();
    if (!driven || !contact || !contact->hand(slot).tracking) { s.pendingJ = 0.; return; }
    if (report.frontInstrument != hand.instrument) s.pendingJ = 0.;
    const auto& shape = world.tool_shape(slot);
    const auto& from = contact->hand(slot).actual;
    const double dt = 1. / world.clock().rateHz;
    const auto& sp = scene_->spacing();
    const double h = std::min({sp.x, sp.y, sp.z}) / GRID_N;
    const double volume = sp.x * sp.y * sp.z / GRID_SAMPLES;
    const auto k = coupling_of(entry);
    const double hz = value(entry->numbers, "spindleRpm") / 60.;
    const double z = value(entry->numbers, "fluteCount");
    const double omega = 2. * M_PI * hz;
    const double power = std::min(value(entry->numbers, "motorPowerW"),
                                  .001 * omega * value(entry->numbers, "stallTorqueNmm"));
    const bool yielding = revision == 3. && value(entry->numbers, "rotaryContactRevision") == 2.;
    const bool flatBurr = yielding && value(entry->numbers, "burrFaceRevision") == 2.;
    const Vec3 command = hand.position - from.position;
    Vec3 drive = command;
    // A paid front replaces the ordinary contact target. Include the previous
    // solve's reaction in that balance too. Along the reaction normal solve
    // k (command - d) = push + K d, with K the contact secant. Tangential
    // motion still pays cutting work. Bound recoil by the same recovery speed.
    const auto& last = contact->hand(slot);
    if (yielding && any_nonzero(last.softForce)) {
        const double push = norm(last.softForce);
        const Vec3 into = last.softForce * (-1. / push);
        const double normal = dot(command, into);
        const double step = norm(command - last.offset) + contact->parameters().recoveryMmPerS * dt;
        const double balance = (std::min(k.forceCap, k.stiffness * normal) - push) /
                               (k.stiffness + last.stiffnessEstimate);
        drive = command + into * (std::max(-step, balance) - normal);
    }
    const double gap = norm(drive);
    if (gap < 1e-10) return;
    const Vec3 dir = drive * (1. / gap);
    const auto caps = posed(shape, from, hand.aperture(shape));
    std::map<std::uint16_t, Engagement> engagement;
    std::vector<std::size_t> edges;
    std::vector<std::pair<Vec3, Vec3>> segments;
    double radius = 0.;
    double travel = std::min(gap, STEER_MAX_SPEED_MM_PER_S * dt);
    // The cutting front is admitted before contact. While the hand unloads, only its new
    // command and the declared passive recovery can advance that front, even at breakthrough.
    const auto offset = contact->hand(slot).offset;
    if (revision == 3. && dot(drive, offset) > 0.)
        travel = std::min(travel, norm(command - offset) + contact->parameters().recoveryMmPerS * dt);
    for (std::size_t i = 0; i < caps.size(); ++i) {
        if (tool_flag(shape.parts[i].form) != ToolFlag::RotaryCutter) continue;
        const auto& cap = caps[i];
        const bool side = shape.parts[i].form == Form::SideCutter;
        const Vec3 axis = side || flatBurr ? unit(cap.b - cap.a) : rotate(from.quaternion, {0,0,1});
        const auto feed = side ? dir - axis * dot(axis, dir) : dir;
        if (norm(feed) < 1e-9 || (flatBurr && dot(dir, axis) < -1. + 1e-12)) continue;
        edges.push_back(i);
        radius = std::max(radius, cap.radius);
        segments.emplace_back(cap.a, cap.b);
        integrate(cap, axis, feed, h, kappa, side && revision == 3., flatBurr, [&](Vec3 p, Vec3 n, double length, double area, double along) {
            std::int64_t cell;
            int sub;
            // Look past a half sample for the uncut side, including a first encounter in this tick.
            if (!lookup(grid, p + n * (.55 * h), &cell, &sub) &&
                !lookup(grid, p + dir * travel, &cell, &sub)) return;
            auto& e = engagement[grid.label(cell)];
            e.length += length;
            e.area += area;
            e.thrustLength += length * along;
        });
        // The chisel edge at the apex indents whatever lies under it, against the feed's axial component.
        const double axial = dot(axis, dir);
        if (pointArea > 0. && !side && axial > 0.) {
            const Vec3 apex = cap.b + axis * cap.radius;
            std::int64_t cell;
            int sub;
            if (lookup(grid, apex + axis * (.55 * h), &cell, &sub) || lookup(grid, apex + dir * travel, &cell, &sub))
                engagement[grid.label(cell)].point += pointArea * axial;
        }
    }
    if (edges.empty()) return;
    const auto unloaded = [&] {
        if (revision == 3. && travel < gap)
            contact->set_target(slot, {from.position + dir * travel, hand.quaternion});
    };
    const auto points = gather(world, segments, radius + travel + 2. * h);
    timing_.candidates += points.size();
    if (points.empty()) return unloaded();
    double cost = 0.;  // N mm/mm = 1000 u A
    for (const auto& [label, e] : engagement) {
        const auto& m = materials_[label];
        if (!(m.energy > 0.)) continue;
        cost += 1000. * m.energy * e.area;
        s.area += e.area;
    }
    // Sum Kf(h) times uncut chip area over z teeth. h0 = .05 mm/tooth, Kf varies as
    // (h/h0)^(p-1). The hand pays F ds, the spindle pays the remainder, so Kc = 1000 u
    // minus the feed contribution per unit volume. No double charging of thrust work.
    auto thrust = [&](double v) {
        double force = 0.;
        const double chip = v / (hz * z);
        for (const auto& [label, e] : engagement) {
            const auto& m = materials_[label];
            if (!(m.energy > 0.)) continue;
            force += (projected ? e.thrustLength : e.length) * z * m.feedMPa * .05 * std::pow(chip / .05, m.exponent);
            if (projected) force += m.pointMPa * e.point;
        }
        return std::min(force, cost);
    };
    if (!(hz > 0. && power > 0. && z > 0.)) {
        if (cost > 0.) contact->set_target(slot, from);
        report.reason = BELOW_CUTTING_LOAD;
        return;
    }
    double lo = 0., hi = travel;
    if (cost > 0.) {
        for (int j = 0; j < 40; ++j) {
            const double d = .5 * (lo + hi);
            const double force = thrust(d / dt);
            if (force <= std::min(k.forceCap, k.stiffness * (gap - d)) &&
                (cost - force) * d <= power * 1000. * dt) lo = d;
            else hi = d;
        }
    } else lo = travel;
    // Revision 2: a point term that the hand cannot overcome holds the tool; the reaction is the hand's push.
    const double force = projected ? std::min({thrust(lo / dt), k.forceCap, k.stiffness * (gap - lo)}) : thrust(lo / dt);
    // A sub-sample crossing books a whole chip. Under a small motor cap stop *before*
    // an unpaid slice, carrying only work spent partway through that slice.
    double work = 0.;
    std::vector<std::pair<std::int64_t, int>> taken;
    const int steps = std::max(1, int(std::ceil(lo / (.5 * h))));
    std::vector<bool> cleared(points.size());
    double reached = 0.;
    for (int j = 1; j <= steps; ++j) {
        const double d = lo * j / steps;
        const Vec3 shift = dir * d;
        const auto before = taken.size();
        const double prior = work;
        bool wall = false;
        for (std::size_t n = 0; n < points.size(); ++n) {
            if (cleared[n]) continue;
            const auto& pt = points[n];
            for (auto i : edges) {
                const auto& cap = caps[i];
                const bool flankOnly = revision == 3. && shape.parts[i].form == Form::SideCutter;
                const ToolSolid solid{flankOnly || flatBurr, cap.a, cap.b, cap.radius};
                // On withdrawal a retained centre behind the rear plane
                // meets the shoulder in contact. It is outside the cutting span.
                if (flatBurr && dot(pt.p - cap.a, cap.b - cap.a) < 0.) continue;
                if (clearance(solid, pt.p - shift, nullptr) > 0.) continue;
                const auto& m = materials_[grid.label(pt.cell)];
                if (!(m.energy > 0.)) { wall = true; break; }
                // Give a live compliant surface its contact solve before deciding
                // whether it failed. Pre-clearing its predicted sweep would erase
                // every row that could carry pressure. Cutting::failure still
                // applies powered puncture and tear at the admitted pose.
                if (yielding && pt.soft && m.sectionPressure && m.punctures) continue;
                work += m.energy * volume;
                taken.emplace_back(pt.cell, pt.sub);
                cleared[n] = true;
                break;
            }
        }
        if (wall || work > s.pendingJ + power * dt + .001 * force * d) {
            taken.resize(before);
            work = prior;
            s.pendingJ = wall ? 0. : std::max(0., s.pendingJ + power * dt - work);
            break;
        }
        reached = d;
        if (j == steps) s.pendingJ = 0.;
    }
    if (cost <= 0. && taken.empty() && reached == travel) return unloaded();
    s.thrust = force;
    s.feed = reached / dt;
    s.chip = s.feed / (hz * z);
    s.torque = (cost - force) * s.feed / omega;
    s.handJ = std::min(work, .001 * force * reached);
    s.spindleJ = work - s.handJ;
    s.workJ += work;
    report.advanceMm = reached;
    report.front = {from.position + dir * reached, hand.quaternion};
    report.frontInstrument = hand.instrument;
    report.frontValid = true;
    contact->set_target(slot, report.front);
    // Last lamina as a simply supported strip of span and width D. Central loading:
    // M = F D/4, Z = D t²/6. Break out only the central portion thinner than tcrit.
    for (auto i : edges) {
        if (shape.parts[i].form == Form::SideCutter || force <= 0.) continue;
        const Vec3 axis = rotate(from.quaternion, {0., 0., 1.});
        const double load = force * dot(axis, dir);
        if (load <= 0.) continue;
        const auto& cap = caps[i];
        const Vec3 apex = cap.b + dir * reached + (flatBurr ? 0. : cap.radius) * axis;
        std::int64_t cell;
        int sub;
        if (!lookup(grid, apex + .5 * h * axis, &cell, &sub)) continue;
        const auto label = grid.label(cell);
        const double strength = materials_[label].bendingMPa;
        if (strength <= 0.) continue;
        const double critical = std::sqrt(1.5 * load / strength);
        double thickness = h;
        while (thickness <= critical && lookup(grid, apex + (thickness + .5 * h) * axis, &cell, &sub)
               && grid.label(cell) == label) thickness += h;
        if (thickness > critical) continue;
        std::vector<std::pair<std::int64_t, int>> broken;
        for (const auto& pt : points) {
            if (grid.label(pt.cell) != label) continue;
            const Vec3 delta = pt.p - apex;
            const double depth = dot(delta, axis);
            const double r = norm(delta - axis * depth);
            if (r >= cap.radius || depth < 0. || depth > thickness) continue;
            if (flatBurr) {
                // A thin centre cannot break out a thicker shelf beside it.
                double local = h;
                const Vec3 face = pt.p - axis * depth;
                while (local <= critical && lookup(grid, face + (local + .5 * h) * axis, &cell, &sub)
                       && grid.label(cell) == label) local += h;
                if (local <= critical) broken.emplace_back(pt.cell, pt.sub);
            } else if (thickness + cap.radius - std::sqrt(cap.radius * cap.radius - r * r) <= critical)
                broken.emplace_back(pt.cell, pt.sub);
        }
        if (!broken.empty()) {
            s.breakN = strength * 2. / 3. * thickness * thickness;
            s.fractured += broken.size();
            book(world, slot, edits_of(std::move(broken)), CAUSE_BREAK, static_cast<int>(ToolFlag::RotaryCutter));
        }
    }
    if (taken.empty()) {
        report.reason = BELOW_CUTTING_LOAD;
        return;
    }
    report.law = "rotaryCutter";
    const auto edits = edits_of(std::move(taken));
    book(world, slot, edits, CAUSE_ROTARY, static_cast<int>(ToolFlag::RotaryCutter));
    const double fraction = std::clamp(value(entry->numbers, "heatFraction"), 0., 1.);
    for (const auto& edit : edits) {
        const auto energy = materials_[grid.label(edit.cell)].energy * volume * __builtin_popcountll(edit.bits);
        thermal_.deposit(*scene_, grid, edit.cell, energy, fraction);
    }
}

}  // namespace resectionlab::physics
