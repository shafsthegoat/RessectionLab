#include "rigid.hpp"

#include "attach.hpp"
#include "grasp.hpp"
#include "contact.hpp"
#include "soft.hpp"

#include <cstdlib>
#include <functional>
#include <set>

namespace resectionlab::physics {
namespace {

void require(bool ok, const char* why) {
    if (!ok) throw std::invalid_argument(std::string("PHYSICS_RIGID_INVALID: ") + why);
}
bool finite(Vec3 v) { return std::isfinite(dot(v, v)); }
Quat conjugate(Quat q) { return {-q.x, -q.y, -q.z, q.w}; }
double dot4(Quat a, Quat b) { return a.x*b.x + a.y*b.y + a.z*b.z + a.w*b.w; }
constexpr double REST_TICK_MM = 1e-3;
constexpr double WAKE_BAND = 1e-2;      // S4: a sleeping body whose support is farther than this after an edit wakes   // S4: travel of a body in static contact over one tick below which it is quiet
Vec3 mul(const Tensor& t, Vec3 v) { return {dot(t[0], v), dot(t[1], v), dot(t[2], v)}; }

Tensor invert(const Tensor& t) {
    const auto [a, b, c] = t;
    const double det = dot(a, cross(b, c));
    require(a.y == b.x && b.z == c.y && c.x == a.z && a.x > 0 && cross(a,b).z > 0 &&
            det > 0 && std::isfinite(det), "positive definite inertia required");
    return {cross(b,c)*(1./det), cross(c,a)*(1./det), cross(a,b)*(1./det)};
}

Quat exponential(Vec3 rv) {
    const double angle = norm(rv);
    if (!angle) return {};
    const auto v = rv * (std::sin(angle*.5) / angle);
    return {v.x, v.y, v.z, std::cos(angle*.5)};
}

Vec3 logarithm(Quat q) {
    if (q.w < 0) q = -q;
    const Vec3 v{q.x, q.y, q.z};
    const double s = norm(v);
    return s ? v * (2*std::atan2(s, q.w)/s) : Vec3{};
}

// Implicit midpoint Euler top. In body coordinates L1-L0 = h Lmid x I^-1 Lmid, perpendicular to
// both Lmid and omega_mid. The equivalent rotation has angle 2 atan(h |omega_mid|/2). Keeping world
// L as state avoids accumulating momentum drift. Bisect if the midpoint iteration fails to contract.
Quat spin(Quat q, Vec3 L, const Tensor& inv, double h, int depth = 0) {
    if (!any_nonzero(L)) return q;
    const Vec3 initial = rotate(conjugate(q), L);
    Vec3 mid = initial;
    for (int i = 0; i < 16; ++i) {
        const Vec3 w = mul(inv, mid);
        const Vec3 next = initial + (.5*h)*cross(mid, w);
        if (norm(next-mid) <= 2e-15*norm(initial)) {
            const double s = norm(w);
            const double t = i == 0 ? h : 2*std::atan(.5*h*s)/s;
            return unit(qmul(q, exponential(t*w)));
        }
        mid = next;
    }
    require(depth < 12, "angular step too large");
    return spin(spin(q, L, inv, h*.5, depth+1), L, inv, h*.5, depth+1);
}

void drift(RigidBody& b, double h) {
    if (b.motion == Motion::Static || b.asleep) return;
    auto& p = b.pose;
    if (b.motion == Motion::Kinematic) {
        const auto w = b.omega();
        p.position = p.position + h*b.velocity;
        p.quaternion = unit(qmul(exponential(h*w), p.quaternion));
        b.set_omega(w);
        return;
    }
    p.position = p.position + h*b.velocity;
    p.quaternion = spin(p.quaternion, b.momentum, b.inverse, h);
}

// Each gap has a separating axis directed from B to A. Positive is separated. The witness point is
// shared by both impulses (including friction), so their total moment about any origin is zero.
struct Gap {
    double distance;
    Vec3 normal, point;
};

constexpr double skin = 1e-8;   // mm, numerical tolerance at the time of impact

double clamp01(double t) { return std::clamp(t, 0., 1.); }
Vec3 closest(Vec3 point, Vec3 a, Vec3 b) {
    const auto d = b-a;
    return any_nonzero(d) ? a + clamp01(dot(d, point-a)/dot(d,d))*d : a;
}

Gap capsules(const Capsule& a, const Capsule& b) {
    const auto u = a.b-a.a, v = b.b-b.a, delta = b.a-a.a;
    // Minimise the squared distance over the two segment parameters. Boundary minima lie on one
    // of the four edges of the parameter square, including when either segment is a point.
    Vec3 x = a.a, y = closest(x,b.a,b.b);
    auto consider = [&](Vec3 p, Vec3 q) {
        if (dot(p-q,p-q) < dot(x-y,x-y)) { x = p; y = q; }
    };
    consider(a.b, closest(a.b,b.a,b.b));
    consider(closest(b.a,a.a,a.b), b.a);
    consider(closest(b.b,a.a,a.b), b.b);
    const auto axis = cross(u,v);
    if (dot(axis,axis) > 0.) {
        const double s = dot(cross(delta,v),axis)/dot(axis,axis);
        const double t = dot(cross(delta,u),axis)/dot(axis,axis);
        if (s >= 0 && s <= 1 && t >= 0 && t <= 1) consider(a.a + s*u, b.a + t*v);
    }
    const double length = norm(x-y);
    const auto n = length ? (1./length)*(x-y) : Vec3{1,0,0};
    return {length-a.radius-b.radius, n, .5*(x+y+(b.radius-a.radius)*n)};
}

std::array<double,3> halves(const OrientedBox& b) { return {b.half.x,b.half.y,b.half.z}; }

Gap capsule_box(const Capsule& a, const OrientedBox& b) {
    // Along the segment, squared distance to the clamped point is piecewise quadratic. Split
    // exactly at the six face crossings, then minimise each piece, including its endpoints.
    const auto half = halves(b);
    double x[3], d[3], times[8]{0,1};
    int count = 2;
    for (int i = 0; i < 3; ++i) {
        x[i] = dot(b.axes[i], a.a-b.centre);
        d[i] = dot(b.axes[i], a.b-a.a);
        if (d[i]) for (double f : {-half[i],half[i]}) {
            const double t = (f-x[i])/d[i];
            if (t > 0 && t < 1) times[count++] = t;
        }
    }
    std::sort(times,times+count);
    Gap best{1e300,{},{}};
    for (int j = 1; j < count; ++j) {
        const double mid = .5*(times[j-1]+times[j]);
        double slope = 0., curvature = 0.;
        for (int i = 0; i < 3; ++i) {
            const double v = x[i]+mid*d[i];
            if (std::abs(v) <= half[i]) continue;
            slope += d[i]*(x[i]-std::copysign(half[i],v));
            curvature += d[i]*d[i];
        }
        const double t = curvature ? std::clamp(-slope/curvature,times[j-1],times[j]) : mid;
        Vec3 delta{}, nearest{};
        double depth = 1e300;
        for (int i = 0; i < 3; ++i) {
            const double v = x[i]+t*d[i];
            delta = delta + (v-std::clamp(v,-half[i],half[i]))*b.axes[i];
            if (half[i]-std::abs(v) < depth) {
                depth = half[i]-std::abs(v);
                nearest = std::copysign(1.,v)*b.axes[i];
            }
        }
        const double length = norm(delta);
        const auto n = length ? (1./length)*delta : nearest;
        const double gap = (length ? length : -depth)-a.radius;
        if (gap < best.distance) best = {gap,n,a.a+t*(a.b-a.a)-(a.radius+.5*gap)*n};
    }
    return best;
}

// The separation bound uses the exact support distance. For the impulse point, endpoints
// within the same contact band share the reaction. Otherwise roundoff on an oblique grid
// can switch a whole resting face to a corner and inject a spurious moment.
Vec3 support(const OrientedBox& box, Vec3 n, double band) {
    const auto h = halves(box);
    auto p = box.centre;
    for (int i = 0; i < 3; ++i) {
        const double d = dot(n,box.axes[i]);
        if (2*h[i]*std::abs(d) > band) p = p + std::copysign(h[i],d)*box.axes[i];
    }
    return p;
}

Vec3 support(const Solid& s, Vec3 n, double band) {
    if (s.kind == SolidKind::Box) return support(s.box,n,band);
    const auto& c = s.capsule;
    const double d = dot(c.b-c.a,n);
    if (s.kind == SolidKind::Cylinder) {
        const auto axis = unit(c.b-c.a);
        const auto radial = n-dot(n,axis)*axis;
        const auto end = std::abs(d) <= band ? .5*(c.a+c.b) : (d > 0 ? c.b : c.a);
        return norm(radial) < 1e-12 ? end : end + c.radius*unit(radial);
    }
    return c.radius*n + (std::abs(d) <= band ? .5*(c.a+c.b) : (d > 0 ? c.b : c.a));
}

Gap boxes(const OrientedBox& a, const OrientedBox& b) {
    Gap best{-1e300,{},{}};
    auto test = [&](Vec3 n) {
        if (dot(n,n) < 1e-24) return;
        n = unit(n);
        if (dot(n,a.centre-b.centre) < 0) n = -1.*n;
        const auto x = support(a,-1.*n,0.), y = support(b,n,0.);
        const double gap = dot(n,x-y);
        if (gap > best.distance) best = {gap,n,.5*(x+y)};
    };
    for (auto axis : a.axes) test(axis);
    for (auto axis : b.axes) test(axis);
    for (auto u : a.axes) for (auto v : b.axes) test(cross(u,v));
    // Clamp the centre of the smaller face into the overlapping patch. In particular a small
    // box on a large floor has its reaction directly beneath it, independent of the floor centre.
    auto face = [&](const OrientedBox& box, Vec3 p, Vec3 n) {
        auto x = support(box,n,skin);
        const auto h = halves(box);
        for (int i = 0; i < 3; ++i) if (2*h[i]*std::abs(dot(box.axes[i],n)) <= skin)
            x = x + std::clamp(dot(p-x,box.axes[i]),-h[i],h[i])*box.axes[i];
        return x;
    };
    auto p = norm(a.half) <= norm(b.half) ? a.centre : b.centre;
    p = face(a,face(b,p,best.normal),-1.*best.normal);
    best.point = .5*(p+face(b,p,best.normal));
    return best;
}

// A lower bound of what ``boxes`` returns (the largest gap over its fifteen axes), from the six face axes alone, or
// -inf for any other pair of shapes. A pair whose bound exceeds every threshold the collision pass compares the gap
// with contributes nothing and is skipped (S4: the pass's result is the same, its work is not).
double face_gap_bound(const Solid& a, const Solid& b) {
    if (a.kind != SolidKind::Box && b.kind == SolidKind::Box) {
        double bound = -1e300;
        const auto h = halves(b.box);
        for (int k = 0; k < 3; ++k) {
            const auto n = b.box.axes[k];
            const double x = dot(a.capsule.a-b.box.centre,n), y = dot(a.capsule.b-b.box.centre,n);
            bound = std::max(bound,std::max(std::min(x,y),-std::max(x,y))-h[k]-a.capsule.radius);
        }
        return bound;
    }
    if (a.kind != SolidKind::Box || b.kind != SolidKind::Box) return -1e300;
    const auto& A = a.box;
    const auto& B = b.box;
    const auto d = A.centre-B.centre;
    const auto ha = halves(A), hb = halves(B);
    double best = -1e300;
    for (int k = 0; k < 3; ++k) {
        double ra = 0., rb = 0.;
        for (int i = 0; i < 3; ++i) {
            rb += hb[i]*std::abs(dot(A.axes[k],B.axes[i]));
            ra += ha[i]*std::abs(dot(B.axes[k],A.axes[i]));
        }
        best = std::max(best, std::abs(dot(A.axes[k],d))-ha[k]-rb);
        best = std::max(best, std::abs(dot(B.axes[k],d))-hb[k]-ra);
    }
    return best;
}

// The gap of two boxes along the axes of b alone. While b stands still it falls by no more than a's farthest corner moves.
double standing_gap(const OrientedBox& a, const OrientedBox& b) {
    const auto ha = halves(a), hb = halves(b);
    double best = -1e300;
    for (int k = 0; k < 3; ++k) {
        double reach = hb[k];
        for (int i = 0; i < 3; ++i) reach += ha[i]*std::abs(dot(b.axes[k],a.axes[i]));
        best = std::max(best, std::abs(dot(b.axes[k],a.centre-b.centre))-reach);
    }
    return best;
}

// Neighbouring boxes of one body in one larger box with the same axes. A face gap to the larger box is no longer than that to
// any box inside it, so what the bound says of it holds for all of them. Shapes that are not such boxes stand alone, unbounded.
struct Runs {
    static constexpr std::size_t LENGTH = 16;
    static constexpr double ROUNDOFF = 1e-6;   // mm, far above that of the bounds
    struct Run { Solid whole; std::size_t from = 0, to = 0; bool bounded = false; };
    std::vector<Run> fine, coarse;             // of parts, and of runs in ``fine``
    Runs() = default;
    explicit Runs(const std::vector<Solid>& parts) {
        gather(fine,parts.size(),[&](std::size_t i) { return Run{parts[i],i,i+1,square(parts[i])}; });
        gather(coarse,fine.size(),[&](std::size_t i) { return Run{fine[i].whole,i,i+1,fine[i].bounded}; });
    }
    static bool square(const Solid& s) {
        if (s.kind != SolidKind::Box) return false;
        const auto& x = s.box.axes;
        for (int i = 0; i < 3; ++i) for (int j = 0; j <= i; ++j) if (std::abs(dot(x[i],x[j])-(i == j)) > 1e-12) return false;
        return true;
    }
    template <class Item> static void gather(std::vector<Run>& out, std::size_t count, Item item) {
        double lo[3], hi[3];
        std::size_t n = 0;
        for (std::size_t i = 0; i < count; ++i) {
            const auto next = item(i);
            const bool joins = next.bounded && !out.empty() && out.back().bounded && n < LENGTH &&
                same(out.back().whole.box.axes,next.whole.box.axes);
            if (!joins) { out.push_back(next); n = 0; }
            ++n;
            if (!next.bounded) continue;
            auto& run = out.back();
            const auto& b = next.whole.box;
            const auto h = halves(b);
            for (int k = 0; k < 3; ++k) {
                const double c = dot(b.centre,b.axes[k]);
                lo[k] = joins ? std::min(lo[k],c-h[k]) : c-h[k];
                hi[k] = joins ? std::max(hi[k],c+h[k]) : c+h[k];
            }
            run.to = next.to;
            auto& w = run.whole.box;
            w.centre = {};
            for (int k = 0; k < 3; ++k) w.centre = w.centre+.5*(lo[k]+hi[k])*w.axes[k];
            w.half = {.5*(hi[0]-lo[0]),.5*(hi[1]-lo[1]),.5*(hi[2]-lo[2])};
        }
    }
    static bool same(const std::array<Vec3,3>& a, const std::array<Vec3,3>& b) {
        for (int k = 0; k < 3; ++k) if (a[k].x != b[k].x || a[k].y != b[k].y || a[k].z != b[k].z) return false;
        return true;
    }
    // Visits, in order, every run of parts that ``far`` (of a larger box) does not rule out.
    template <class Far, class Visit> void near(Far far, Visit visit) const {
        for (const auto& c : coarse) {
            if (c.bounded && far(c.whole)) continue;
            for (std::size_t i = c.from; i < c.to; ++i) if (!fine[i].bounded || !far(fine[i].whole)) visit(i);
        }
    }
};

Gap round_gap(const Solid& a, const Solid& b) {
    if (a.kind == SolidKind::Box) {
        if (b.kind == SolidKind::Box) return boxes(a.box,b.box);
        auto g = capsule_box(b.capsule,a.box);
        g.normal = -1.*g.normal;
        return g;
    }
    return b.kind == SolidKind::Box ? capsule_box(a.capsule,b.box) : capsules(a.capsule,b.capsule);
}

Gap separation(const Solid& a, const Solid& b) {
    auto g = round_gap(a,b);
    if (a.kind != SolidKind::Cylinder && b.kind != SolidKind::Cylinder) return g;
    // The rounded cover gives a lower bound. Test the flat faces and the
    // cover's separating direction using the actual cylinder supports.
    auto test = [&](Vec3 n) {
        const auto x = support(a,-1.*n,0.), y = support(b,n,0.);
        const double gap = dot(x-y,n);
        if (gap > g.distance) g = {gap,n,a.kind == SolidKind::Cylinder ? x : y};
    };
    test(g.normal);
    for (const auto* s : {&a,&b}) if (s->kind == SolidKind::Cylinder) {
        auto n = unit(s->capsule.b-s->capsule.a);
        test(n); test(-1.*n);
    }
    return g;
}

Solid posed_part(Solid s, Pose p) {
    auto point = [&](Vec3 v) { return p.position + rotate(p.quaternion,v); };
    if (s.kind == SolidKind::Box) {
        s.box.centre = point(s.box.centre);
        for (auto& v : s.box.axes) v = rotate(p.quaternion,v);
    } else {
        s.capsule.a = point(s.capsule.a);
        s.capsule.b = point(s.capsule.b);
    }
    return s;
}

bool dynamic(const RigidBody& b) { return b.motion == Motion::Dynamic; }
Vec3 speed(const RigidBody& b, Vec3 point) {
    return b.velocity + cross(b.omega(),point-b.pose.position);
}
using V6 = std::array<double,6>;   // velocity and spin, or impulse and moment
using M6 = std::array<double,36>;
V6 plus(V6 x, Vec3 a, Vec3 b) { return {x[0]+a.x,x[1]+a.y,x[2]+a.z,x[3]+b.x,x[4]+b.y,x[5]+b.z}; }
V6 times(const M6& m, const V6& x) {
    V6 y{};
    for (int i = 0; i < 6; ++i) for (int j = 0; j < 6; ++j) y[i] += m[6*i+j]*x[j];
    return y;
}
void column(M6& m, int c, Vec3 a, Vec3 b) {
    const double x[] = {a.x,a.y,a.z,b.x,b.y,b.z};
    for (int i = 0; i < 6; ++i) m[6*i+c] += x[i];
}
// Of a symmetric positive matrix, by Gauss-Jordan elimination on its diagonal.
M6 inverted(M6 m) {
    for (int k = 0; k < 6; ++k) {
        const double p = 1./m[7*k];
        m[7*k] = 1.;
        for (int j = 0; j < 6; ++j) m[6*k+j] *= p;
        for (int i = 0; i < 6; ++i) if (i != k) {
            const double f = m[6*i+k];
            m[6*i+k] = 0.;
            for (int j = 0; j < 6; ++j) m[6*i+j] -= f*m[6*k+j];
        }
    }
    return m;
}
Vec3 along(const std::array<double,2>& s, Vec3 n, Vec3 v) { return s[1]*v+((s[0]-s[1])*dot(n,v))*n; }

Vec3 response(const RigidBody& b, Vec3 point, Vec3 impulse) {
    if (!dynamic(b)) return {};
    const auto r = point-b.pose.position;
    if (b.held) {
        const auto u = times(*b.held,plus({},impulse,cross(r,impulse)));
        return Vec3{u[0],u[1],u[2]}+cross(Vec3{u[3],u[4],u[5]},r);
    }
    return (1./b.mass)*impulse + cross(b.apply_inverse(cross(r,impulse)),r);
}
void apply(RigidBody& b, Vec3 point, Vec3 impulse) {
    if (!dynamic(b)) return;
    b.asleep = false;
    if (b.held) {
        const auto u = times(*b.held,plus({},impulse,cross(point-b.pose.position,impulse)));
        b.velocity = b.velocity+Vec3{u[0],u[1],u[2]};
        b.set_omega(b.omega()+Vec3{u[3],u[4],u[5]});
        return;
    }
    b.velocity = b.velocity + (1./b.mass)*impulse;
    b.momentum = b.momentum + cross(point-b.pose.position,impulse);
}

Vec3 impact(RigidBody& a, RigidBody& b, const Gap& g) {
    const auto p = g.point, n = g.normal;
    const auto v = speed(a,p)-speed(b,p);
    const double closing = -dot(v,n);
    if (closing <= 1e-8) return {};
    auto change = [&](Vec3 j) { return response(a,p,j)+response(b,p,j); };
    const double e = dynamic(b) ? std::min(a.restitution,b.restitution) : a.restitution;
    const double mu = dynamic(b) ? std::sqrt(a.friction*b.friction) : a.friction;
    const double kn = dot(n,change(n));
    double normal = (1+e)*closing/kn;
    Vec3 friction{};
    // Project the tangential impulse onto the Coulomb disk, accounting for translation/rotation
    // coupling (the tangential impulse on an eccentric contact can change the normal speed).
    if (mu > 0.) for (int i = 0; i < 16; ++i) {
        const auto u = v + change(normal*n+friction);
        const auto slip = u-dot(u,n)*n;
        if (norm(slip) < 1e-10) break;
        auto next = friction - (dot(slip,slip)/dot(slip,change(slip)))*slip;
        if (norm(next) > mu*normal) next = (mu*normal/norm(next))*next;
        normal = std::max(0., ((1+e)*closing-dot(n,change(next)))/kn);
        friction = next;
    }
    const auto impulse = normal*n + friction;
    apply(a,p,impulse);
    apply(b,p,-1.*impulse);
    return impulse;
}

// Velocity Verlet: half kicks around a linear drift, exact under constant acceleration in free flight.
// During the drift find the earliest safe advance across *all* pairs. No ordering by map iteration
// can make a later collision happen first. Recompute all bounds after every impulse.
void kick(RigidBody& b, Vec3 gravity, double h) {
    if (!dynamic(b) || b.asleep) return;
    b.velocity = b.velocity + (h*1000.)*(gravity+(1./b.mass)*b.force);
    b.momentum = b.momentum + (h*1e6)*b.torque;
}

// Bound motion of any point about the centre using |omega| <= ||I^-1||_F |L|. A centred sphere
// contributes zero even while spinning. The separating plane remains valid until its gap can close.
double rotation_speed(const RigidBody& b) {
    if (!b.rotatingRadius || !any_nonzero(b.momentum)) return 0.;
    // For a slender assembly |L|/I_min is dominated by axial spin, even
    // when tumbling across the shaft. Bound the actual point speed instead,
    // |omega x r|² <= (omega.I.omega) trace([r]x I^-1 [r]x^T).
    if (b.pointMobility > 0.) return std::sqrt(b.pointMobility*std::max(0.,dot(b.momentum,b.omega())));
    double sum = 0;
    for (auto row : b.inverse) sum += dot(row,row);
    return b.rotatingRadius*norm(b.momentum)*std::sqrt(sum);
}

void check_pose(const Pose& p) {
    require(finite(p.position) && std::isfinite(norm(p.quaternion)) && norm(p.quaternion) > 0., "pose");
}

void validate(RigidBody& b) {
    require(b.id && b.mass > 0 && std::isfinite(b.mass) && b.motion <= Motion::Kinematic, "body");
    require(b.restitution >= 0 && b.restitution <= 1 && b.friction >= 0 && std::isfinite(b.friction), "coefficients");
    check_pose(b.pose);
    if (b.target) check_pose(*b.target);
    require(finite(b.velocity) && finite(b.momentum) && finite(b.force) && finite(b.torque), "state");
    if (b.plane) require(b.motion == Motion::Static && std::abs(norm(*b.plane)-1.) < 1e-10, "plane");
    b.inverse = invert(b.inertia);
    b.rotatingRadius = b.radius = b.pointMobility = 0.;
    for (const auto& s : b.parts) {
        if (s.kind == SolidKind::Capsule || s.kind == SolidKind::Cylinder) {
            const auto& c = s.capsule;
            if (!b.instrument.empty()) {
                const double trace = b.inverse[0].x+b.inverse[1].y+b.inverse[2].z;
                for (auto p : {c.a,c.b}) {
                    const double speed = std::sqrt(std::max(0., dot(p,p)*trace-dot(p,mul(b.inverse,p))));
                    // A capsule's support radius does not rotate. The rim of
                    // a flat face does, so include the radius in its bound.
                    const double extra = s.kind == SolidKind::Cylinder ? c.radius*std::sqrt(trace) : 0.;
                    b.pointMobility = std::max(b.pointMobility,(speed+extra)*(speed+extra));
                }
            }
            const double r = std::max(norm(c.a),norm(c.b));
            b.rotatingRadius = std::max(b.rotatingRadius,r+(s.kind == SolidKind::Cylinder ? c.radius : 0.));
            b.radius = std::max(b.radius,r+c.radius);
            require(finite(c.a) && finite(c.b) && c.radius > 0 && std::isfinite(c.radius), "capsule");
        } else {
            const auto& box = s.box;
            b.rotatingRadius = std::max(b.rotatingRadius,norm(box.centre)+norm(box.half));
            b.radius = std::max(b.radius,b.rotatingRadius);
            require(s.kind == SolidKind::Box && finite(box.centre) && finite(box.half) &&
                    box.half.x >= 0 && box.half.y >= 0 && box.half.z >= 0, "box");
            for (int j = 0; j < 3; ++j)
                for (int k = 0; k <= j; ++k)
                    require(std::abs(dot(box.axes[j], box.axes[k]) - (j == k)) < 1e-8, "box axes");
        }
    }
}

}  // namespace

std::optional<double> RigidBody::pad_travel(Capsule sweep, double friction, bool* sticks) const {
    const auto start = rotate(conjugate(pose.quaternion), sweep.a-pose.position);
    const auto delta = rotate(conjugate(pose.quaternion), sweep.b-sweep.a);
    if (!any_nonzero(delta) || cells.empty()) return {};
    // The prefix of the swept ball is a capsule. Unlike the end-point gap its minimum is
    // monotone, including on a thin lip that a fully closed jaw would have passed through.
    auto gap = [&](double t) {
        const Capsule prefix{start,start+t*delta,sweep.radius};
        Gap best{1.e300,{},{}};
        for (const auto& s : parts) {
            const auto g = capsule_box(prefix,s.box);
            if (g.distance < best.distance) best = g;
        }
        return best;
    };
    if (gap(0.).distance < -skin) {
        if (!sticks) return {};
        *sticks = false;
        return 0.;
    }
    if (gap(1.).distance >= -skin) return {};
    double lo = 0., hi = 1.;
    for (int i = 0; i < 32; ++i) {
        const double mid = .5*(lo+hi);
        if (gap(mid).distance < 0.) hi = mid;
        else lo = mid;
    }
    // A closing load outside the friction cone would skate along the face.
    const bool inside = -dot(gap(hi).normal,unit(delta)) >= 1./std::sqrt(1.+friction*friction);
    if (sticks) *sticks = inside;
    else if (!inside) return {};
    return lo;
}

Vec3 RigidBody::apply_inverse(Vec3 v) const {
    const auto q = pose.quaternion;
    return rotate(q, mul(inverse, rotate(conjugate(q), v)));
}
Vec3 RigidBody::omega() const { return apply_inverse(momentum); }
void RigidBody::set_omega(Vec3 v) {
    const auto q = pose.quaternion;
    momentum = rotate(q, mul(inertia, rotate(conjugate(q), v)));
}
double RigidBody::kinetic_j() const {
    return .5e-6*(mass*dot(velocity, velocity) + dot(momentum, omega()));
}

Vec3 GripLimit::cut(Vec3 v, Vec3 n, double scale) const {
    const double a = dot(v,n);
    const Vec3 t = v-a*n;
    const double m = norm(t);
    if (std::abs(a) <= scale*along && m <= scale*across) return v;
    return std::clamp(a,-scale*along,scale*along)*n+(m > scale*across ? scale*across/m : 1.)*t;
}
// Does the impulse ``j`` less ``s`` times ``v`` pass a limit? Then that part of it is the limit, whatever the velocity.
bool GripLimit::settle(Vec3& j, std::array<double,2>& s, Vec3 n, Vec3 v, double scale) const {
    const Vec3 at = j-physics::along(s,n,v);
    const double a = dot(at,n), m = norm(at-a*n);
    const bool one = s[0] > 0. && std::abs(a) > scale*along, two = s[1] > 0. && m > scale*across;
    if (!one && !two) return false;
    const auto limit = cut(at,n,scale);
    const double whole = one ? dot(limit,n) : dot(j,n);
    j = whole*n+(two ? limit-dot(limit,n)*n : j-dot(j,n)*n);
    if (one) s[0] = 0.;
    if (two) s[1] = 0.;
    return true;
}
// Something that stops the body adds ``s`` times ``v`` to the impulse ``j``: as much of ``s`` as keeps the sum in the limits.
void GripLimit::room(Vec3 j, std::array<double,2>& s, Vec3 n, Vec3 v, double scale) const {
    const auto part = [](Vec3 x, Vec3 y, double cap) {
        const double yy = dot(y,y), xy = dot(x,y), spare = std::max(0.,cap*cap-dot(x,x));
        return yy+2.*xy <= spare ? 1. : std::clamp((std::sqrt(xy*xy+yy*spare)-xy)/yy,0.,1.);
    };
    const Vec3 a = dot(j,n)*n, b = dot(v,n)*n;
    s[0] *= part(a,s[0]*b,scale*along);
    s[1] *= part(j-a,s[1]*(v-b),scale*across);
}
// From the patch where it is to where the jaws have it, and the turn from the body's attitude to theirs.
Vec3 GripDrive::lag(const RigidBody& b) const {
    const auto on = rotate(conjugate(unit(relative.quaternion)),at-relative.position);
    return goal.position+rotate(goal.quaternion,at)-(b.pose.position+rotate(b.pose.quaternion,on));
}
Vec3 GripDrive::twist(const RigidBody& b) const {
    return logarithm(qmul(unit(qmul(goal.quaternion,relative.quaternion)),conjugate(b.pose.quaternion)));
}

MassProperties solid_mass_properties(const std::vector<Solid>& parts, const std::vector<double>& densities) {
    require(!parts.empty() && parts.size() == densities.size(), "part densities");
    MassProperties result;
    // Add a symmetric dyad in a fixed multiplication order, including for off-axis parts.
    auto dyad = [&](double scale, Vec3 a) {
        for (int i = 0; i < 3; ++i) {
            const double v = i == 0 ? a.x : i == 1 ? a.y : a.z;
            result.inertia[i] = result.inertia[i] + scale*(a*v);
        }
    };
    auto isotropic = [&](double v) {
        result.inertia[0].x += v; result.inertia[1].y += v; result.inertia[2].z += v;
    };
    std::vector<std::pair<double,Vec3>> centres;
    for (std::size_t i = 0; i < parts.size(); ++i) {
        const auto& s = parts[i];
        const double rho = densities[i]*1e-9;
        require(rho > 0 && std::isfinite(rho), "density");
        double mass;
        Vec3 centre;
        if (s.kind == SolidKind::Box) {
            const auto h = halves(s.box);
            mass = 8*rho*h[0]*h[1]*h[2];
            centre = s.box.centre;
            for (int k = 0; k < 3; ++k) {
                const double v = mass*h[k]*h[k]/3;
                isotropic(v);
                dyad(-v, s.box.axes[k]);
            }
        } else {
            const auto& c = s.capsule;
            const double r = c.radius, length = norm(c.b-c.a);
            const double cylinder = M_PI*r*r*length*rho;
            const double caps = s.kind == SolidKind::Capsule ? (4./3)*M_PI*r*r*r*rho : 0.;
            mass = cylinder+caps;
            centre = .5*(c.a+c.b);
            const double axial = (.5*cylinder+.4*caps)*r*r;
            // Two hemispheres. Their centroids are 3r/8 from the flat faces.
            const double transverse = cylinder*(3*r*r+length*length)/12 +
                caps*(.4*r*r + .375*length*r + .25*length*length);
            isotropic(transverse);
            if (length) dyad(axial-transverse, unit(c.b-c.a));
        }
        require(mass > 0. && std::isfinite(mass), "part mass");
        result.mass += mass;
        result.centre = result.centre + (mass/result.mass)*(centre-result.centre);
        centres.emplace_back(mass, centre);
    }
    for (const auto& [mass, p] : centres) {
        const Vec3 d = p-result.centre;
        isotropic(mass*dot(d,d));
        dyad(-mass, d);
    }
    return result;
}

#include "rigid_yield.hpp"

static std::vector<Solid> assembly(const ToolShape& shape, Pose pose, double aperture) {
    std::vector<Solid> parts;
    for (const auto& t : tool_solids(shape, pose, aperture)) {
        Solid s;
        s.kind = t.tube ? SolidKind::Cylinder : SolidKind::Capsule;
        s.capsule = {t.a, t.b, t.radius};
        parts.push_back(s);
    }
    return parts;
}

void Rigid::before_hands(World& world, double) {
    advanced_ = false;
    pads_ = {};
    drives_.clear();
    softLoad_ = {};
    softOverlap_ = 0.;
    rejected_ = 0;
    checks_.clear();
    loaded_.clear();
    for (const auto& [id,s] : surfaces_) anatomy_.erase(id);
    surfaces_.clear();
    if (revision_ < 5) return;
    for (int slot : {LEFT, RIGHT}) {
        const auto& hand = world.hands().hand[slot];
        start_[slot] = hand.inserted ? Origin{hand.instrument, world.tool_pose(slot)} : Origin{};
    }
}

std::string Rigid::let_go(int slot) {
    auto& h = world_.hands().hand[slot];
    if (h.instrument.empty()) return "EMPTY_HAND";
    const auto& shape = world_.tool_shape(slot);
    RigidBody b;
    b.instrument = h.instrument;
    b.aperture = h.aperture(shape);
    b.parts = assembly(shape, {}, b.aperture);
    if (b.parts.empty()) return "NO_TOOL_GEOMETRY";
    std::vector<double> densities;
    for (const auto& part : shape.parts) {
        if ((shape.flatTube || shape.suctionMouth) && part.role == Role::Working) continue;
        densities.push_back(part.form == Form::MotorHandpiece || part.form == Form::UltrasonicHandpiece ? 4430. : 8000.);
    }
    densities.resize(b.parts.size(), 8000.);
    const auto props = solid_mass_properties(b.parts, densities);
    b.mass = props.mass;
    b.inertia = props.inertia;
    b.localCentre = props.centre;
    b.friction = .4;
    for (auto& part : b.parts) {
        part.capsule.a = part.capsule.a-props.centre;
        part.capsule.b = part.capsule.b-props.centre;
    }
    b.id = 1u << 28;
    while (b.id < TOOL_OBSTACLE && bodies_.count(b.id)) ++b.id;
    if (b.id == TOOL_OBSTACLE) return "NO_BODY_ID";
    const auto tip = world_.tool_pose(slot);
    auto com = [&](Pose p) { return p.position + rotate(p.quaternion, props.centre); };
    b.pose = {com(tip), tip.quaternion};
    const auto& prev = previous_[slot];
    Vec3 omega;
    if (prev.instrument == h.instrument && h.inserted) {
        const double rate = world_.clock().rateHz;
        b.velocity = rate*(b.pose.position-com(prev.pose));
        omega = rate*logarithm(qmul(tip.quaternion,conjugate(prev.pose.quaternion)));
    }
    revision_ = std::max(revision_,5u);
    add(std::move(b), omega);
    if (auto* grip = world_.find<Grasp>()) grip->let_go(world_, slot);
    h.position = tip.position; h.quaternion = tip.quaternion;
    h.instrument.clear(); h.parameters.clear(); h.inserted = h.active = false;
    previous_[slot] = {};
    return {};
}

Rigid::Rigid(World& world) : world_(world) {
    if (const char* paths = std::getenv("RESECTIONLAB_REFERENCE_PATHS")) {
        std::string names = "," + std::string(paths) + ",";
        names.erase(std::remove(names.begin(),names.end(),' '),names.end());
        allPairs_ = names.find(",rigid-instrument-pairs,") != std::string::npos;
        movingPairs_ = names.find(",rigid-moving-pairs,") != std::string::npos;
        freshCavity_ = allPairs_ || names.find(",rigid-fresh-cavity,") != std::string::npos;
        scanHand_ = allPairs_ || names.find(",rigid-hand-parts,") != std::string::npos;
        everyBox_ = allPairs_ || names.find(",rigid-every-box,") != std::string::npos;
    }
    steps_ = static_cast<std::uint32_t>(std::clamp(std::ceil(1000./world.clock().rateHz), 1., 1000000.));
}

void Rigid::set_body_soft_revision(std::uint32_t revision) {
    require(world_.clock().ticks == 0 && revision_ == 8 && bodies_.empty(), "declare bodySoftRevision on a fresh world");
    require(revision >= 1 && revision <= 3, "bodySoftRevision");
    bodySoftRevision_ = revision;
}

void Rigid::set_substep(double seconds) {
    const double n = 1./(seconds*world_.clock().rateHz);
    require(n >= 1 && n <= 1000000 && std::abs(n-std::round(n)) < 1e-9, "substep must divide tick");
    steps_ = static_cast<std::uint32_t>(std::round(n));
}

void Rigid::add(RigidBody b, Vec3 w) {
    validate(b);
    require(finite(w) && !bodies_.count(b.id), "spin or duplicate id");
    require(b.motion == Motion::Dynamic || (!any_nonzero(b.velocity) && !any_nonzero(w)), "use a target");
    b.pose.quaternion = unit(b.pose.quaternion);
    b.set_omega(w);
    bodies_.emplace(b.id, std::move(b));
}

namespace {
using Index = std::array<std::int64_t,3>;

// Partition full cells, and separately the retained sub-samples of partial cells, into disjoint
// cuboids. Growing in k,j,i order preserves every face, hole and thin bridge. No convex hull.
template<class Cells>
void pack(Cells& occupied, const Scene& scene, int n, std::vector<Solid>& parts) {
    const auto& m = scene.affine();
    const auto spacing = scene.spacing();
    const Tensor axes{unit(Vec3{m[0],m[4],m[8]}), unit(Vec3{m[1],m[5],m[9]}), unit(Vec3{m[2],m[6],m[10]})};
    for (int i = 0; i < 3; ++i)
        require(std::abs(dot(axes[i],axes[(i+1)%3])) < 1e-8, "voxel solids require an orthogonal grid");
    while (!occupied.empty()) {
        const Index lo = *occupied.begin();
        Index hi = lo;
        auto visit = [](Index start, Index end, auto fn) {
            for (auto i = start[0]; i <= end[0]; ++i)
                for (auto j = start[1]; j <= end[1]; ++j)
                    for (auto k = start[2]; k <= end[2]; ++k)
                        if (!fn(Index{i,j,k})) return false;
            return true;
        };
        for (int axis = 2; axis >= 0; --axis) {
            for (;;) {
                Index first = lo, last = hi;
                first[axis] = ++last[axis];
                if (!visit(first,last,[&](Index p) { return occupied.count(p); })) break;
                hi = last;
            }
        }
        visit(lo,hi,[&](Index p) { return occupied.erase(p); });
        auto centre = [&](int i) { return (lo[i]+hi[i]+1.)/(2*n)-.5; };
        auto half = [&](int i) { return (hi[i]-lo[i]+1.)/(2*n); };
        Solid part;
        part.kind = SolidKind::Box;
        part.box.centre = scene.to_ras({centre(0),centre(1),centre(2)});
        part.box.axes = axes;
        part.box.half = {spacing.x*half(0),spacing.y*half(1),spacing.z*half(2)};
        parts.push_back(part);
    }
}

// The same lexicographic walk and expansion order as the ordered set.
// A moving shank can repack the same thousands of nearby cells on
// successive collision passes. Use a byte per site in a compact box.
class PackedSites {
    Index origin_, dimensions_;
    std::vector<unsigned char> occupied_;
    std::size_t cursor_ = 0;
    Index current_{};
    std::size_t index(Index p) const {
        return ((p[0]-origin_[0])*dimensions_[1]+p[1]-origin_[1])*dimensions_[2]+p[2]-origin_[2];
    }
public:
    PackedSites(Index lo, Index dimensions, const std::vector<Index>& points)
        : origin_(lo), dimensions_(dimensions), occupied_(dimensions[0]*dimensions[1]*dimensions[2]) {
        for (auto p : points) occupied_[index(p)] = 1;
    }
    bool empty() {
        while (cursor_ < occupied_.size() && !occupied_[cursor_]) ++cursor_;
        return cursor_ == occupied_.size();
    }
    const Index* begin() {
        std::int64_t i = cursor_;
        for (int a = 2; a >= 0; --a) {
            current_[a] = origin_[a]+i%dimensions_[a];
            i /= dimensions_[a];
        }
        return &current_;
    }
    bool count(Index p) const {
        for (int a = 0; a < 3; ++a)
            if (p[a] < origin_[a] || p[a]-origin_[a] >= dimensions_[a]) return false;
        return occupied_[index(p)];
    }
    bool erase(Index p) { occupied_[index(p)] = 0; return true; }
};

void pack_nearby(const Scene& scene, int n, const std::vector<Index>& points, std::vector<Solid>& out,
                 bool compact = true) {
    if (points.empty()) return;
    auto lo = points.front(), hi = lo;
    for (const auto& p : points) for (int j = 0; j < 3; ++j) {
        lo[j] = std::min(lo[j],p[j]);
        hi[j] = std::max(hi[j],p[j]);
    }
    Index size;
    double bytes = 1.;
    for (int j = 0; j < 3; ++j) bytes *= (size[j] = hi[j]-lo[j]+1);
    if (compact && bytes <= 4*1024*1024 && bytes <= 64.*points.size()) {
        PackedSites sites(lo,size,points);
        pack(sites,scene,n,out);
    } else {
        std::set<Index> sparse(points.begin(),points.end());
        pack(sparse,scene,n,out);
    }
}

std::vector<Solid> voxel_parts(const Scene& scene, const MaterialGrid& grid, const std::vector<CellBits>& cells,
                               bool compact = false) {
    std::vector<Index> full, partial;
    full.reserve(cells.size());
    for (auto [cell,mask] : cells) {
        const auto ijk = grid.index(cell);
        if (mask == GRID_FULL) full.push_back(ijk);
        else for (int s = 0; s < GRID_SAMPLES; ++s) if ((mask >> s) & 1u)
            partial.push_back({4*ijk[0]+s/16,4*ijk[1]+(s/4)%4,4*ijk[2]+s%4});
    }
    std::vector<Solid> parts;
    pack_nearby(scene,1,full,parts,compact);
    pack_nearby(scene,GRID_N,partial,parts,compact);
    return parts;
}

// Exact integral of m (|r|² I - r r^T), including the intrinsic second moment of each
// retained cuboid. Accumulate about the centre of mass, never about the scan origin.
Tensor mass_tensor(const std::vector<Solid>& parts, const std::vector<double>& masses, Vec3 centre) {
    double xx = 0., yy = 0., zz = 0., xy = 0., xz = 0., yz = 0.;
    auto add = [&](Vec3 r, double m) {
        xx += m*(r.y*r.y+r.z*r.z);
        yy += m*(r.x*r.x+r.z*r.z);
        zz += m*(r.x*r.x+r.y*r.y);
        xy -= m*r.x*r.y; xz -= m*r.x*r.z; yz -= m*r.y*r.z;
    };
    for (std::size_t i = 0; i < parts.size(); ++i) {
        const auto& b = parts[i].box;
        add(b.centre-centre,masses[i]);
        const auto h = halves(b);
        for (int k = 0; k < 3; ++k) add(h[k]*b.axes[k],masses[i]/3.);
    }
    return {{{xx,xy,xz}, {xy,yy,yz}, {xz,yz,zz}}};
}
}  // namespace

#include "rigid_core.hpp"

void Rigid::make_body_from_cells(std::uint32_t id, std::vector<std::int64_t> cells,
                                 const std::map<std::uint16_t,double>& densities, std::optional<Vec3> position,
                                 Vec3 velocity, double restitution, double friction, Quat orientation,
                                 Vec3 angularVelocity) {
    auto* grid = world_.find<MaterialGrid>();
    require(grid && !cells.empty(), "no grid or empty body");
    std::sort(cells.begin(),cells.end());
    require(std::adjacent_find(cells.begin(),cells.end()) == cells.end(), "duplicate source cell");
    RigidBody b;
    b.id = id;
    b.mass = 0.;
    b.velocity = velocity;
    b.restitution = restitution;
    b.friction = friction;
    std::map<std::uint16_t,std::vector<CellBits>> groups;
    for (auto cell : cells) {
        require(grid->valid(cell) && !grid->owner(cell) && grid->mask(cell), "missing or owned material");
        b.cells.push_back({cell,grid->mask(cell)});
        groups[grid->label(cell)].push_back(b.cells.back());
    }
    Vec3 firstMoment{};
    std::vector<double> masses;
    for (const auto& [label,samples] : groups) {
        require(densities.count(label) && densities.at(label) > 0. && std::isfinite(densities.at(label)), "density");
        for (const auto& s : voxel_parts(world_.scene(),*grid,samples)) {
            const auto h = s.box.half;
            const double mass = 8e-9*h.x*h.y*h.z*densities.at(label);   // mm³ to m³
            masses.push_back(mass);
            firstMoment = firstMoment + mass*s.box.centre;
            b.mass += mass;
            b.parts.push_back(s);
        }
    }
    const auto centre = (1./b.mass)*firstMoment;
    b.inertia = mass_tensor(b.parts,masses,centre);
    b.pose = {position.value_or(centre), unit(orientation)};
    for (auto& s : b.parts) s.box.centre = s.box.centre-centre;
    add(std::move(b), angularVelocity);
    // Claim only after *all* cells, densities, moments, pose and the id passed validation.
    for (auto cell : cells) grid->set_owner(cell,id);
}

// The centre sweeps a segment during a drift. Enclose it and the full rotational radius in voxel
// coordinates. Cache only this exact query: a different path to a pose must never change the partition.
void Rigid::anatomy_box(const RigidBody& a, double h, std::array<std::int64_t,3>& lo,
                        std::array<std::int64_t,3>& hi) const {
    const auto& scene = world_.scene();
    const auto x = scene.to_voxel(a.pose.position);
    const auto y = scene.to_voxel(a.pose.position+h*a.velocity);
    const auto& m = scene.inverse();
    const double start[]{x.x,x.y,x.z}, end[]{y.x,y.y,y.z};
    for (int i = 0; i < 3; ++i) {
        const double r = (a.radius+skin)*norm(Vec3{m[4*i],m[4*i+1],m[4*i+2]})+.5;
        const double limit = scene.shape()[i];
        lo[i] = std::ceil(std::clamp(std::min(start[i],end[i])-r,-1.,limit));
        hi[i] = std::floor(std::clamp(std::max(start[i],end[i])+r,-1.,limit));
    }
}

bool Rigid::grid_supported(const RigidBody& b, const MaterialGrid& grid) {
    if (lumps_.count(b.id) && walls()) return !cells_touched(b.id,WAKE_BAND).empty();
    const auto& floor = anatomy(b,0.,grid);
    // Within WAKE_BAND: the work budget can stop a body a few micrometres above its support.
    for (const auto& x : b.parts) {
        const auto posed = posed_part(x,b.pose);
        for (const auto& y : floor.parts) {
            if (!freshCavity_ && face_gap_bound(posed,y) > WAKE_BAND+1e-9) continue;
            if (separation(posed,y).distance <= WAKE_BAND) return true;
        }
    }
    return false;
}

RigidBody& Rigid::anatomy(const RigidBody& a, double h, const MaterialGrid& grid) {
    const auto& scene = world_.scene();
    const auto* soft = bodySoftRevision_ == 2 ? world_.find<Soft>() : nullptr;
    const auto patch = surfaces_.find(a.id);
    const auto* piece = lumps_.count(a.id) && walls() ? lump(a) : nullptr;   // soft tissue gives way to it (touch)
    auto fixed = [&](std::int64_t cell) {
        if (piece && !wall(*piece,grid.label(cell))) return false;
        if (patch != surfaces_.end() && patch->second.cells.count(cell)) return false;
        return !grid.owner(cell) && !(soft && world_.find<Contact>()->any_soft_active(cell,soft,grid));
    };
    const auto append = [&](std::vector<Solid>& solids) {
        if (patch == surfaces_.end()) return;
        const auto& samples = patch->second.samples;
        solids.insert(solids.end(),samples.begin(),samples.end());
    };
    // Gravity, impact and the zero-time check repeatedly alternate between
    // slightly different envelopes on the same step. Each exact grid query
    // retains its own ordered neighbourhoods. Edits invalidate all.
    const auto recall = [&](GridCache& cached, auto matches) {
        auto& current = static_cast<GridCover&>(cached);
        auto& recent = cached.recent;
        const auto hit = std::find_if(recent.begin(), recent.end(), matches);
        if (hit != recent.end()) std::swap(current,*hit);
        else {
            if (recent.size() < 8) recent.push_back(std::move(current));
            else recent[cached.replace++ % recent.size()] = std::move(current);
            current = {};
        }
    };
    // A long instrument's bounding sphere can enclose most of a head. Cover
    // the actual segments in short boxes, enlarged by the conservative travel
    // bound and rounded out to grid tiles. The key depends only on this pose.
    if (!a.instrument.empty()) {
        auto& cached = anatomy_[a.id];
        const auto& scene = world_.scene();
        const auto& m = scene.inverse();
        std::vector<std::pair<Index, Index>> boxes;
        const double travel = (norm(a.velocity)+rotation_speed(a))*h;
        for (const auto& part : a.parts) {
            const auto c = posed_part(part,a.pose).capsule;
            const int count = std::max(1, static_cast<int>(std::ceil(norm(c.b-c.a)/8.)));
            for (int i = 0; i < count; ++i) {
                const Vec3 p = scene.to_voxel(c.a+((i+.5)/count)*(c.b-c.a));
                const double coords[]{p.x,p.y,p.z};
                Index lo, hi;
                bool intersects = true;
                for (int j = 0; j < 3; ++j) {
                    const double d = (.5*norm(c.b-c.a)/count+c.radius+travel+WAKE_BAND) *
                        norm(Vec3{m[4*j],m[4*j+1],m[4*j+2]})+.5;
                    const double limit = scene.shape()[j];
                    lo[j] = std::clamp(4*std::floor((coords[j]-d)/4.),0.,limit);
                    hi[j] = std::clamp(4*std::ceil((coords[j]+d)/4.),-1.,limit-1.);
                    intersects &= hi[j] >= lo[j];
                }
                if (intersects) boxes.emplace_back(lo,hi);
            }
        }
        // The boxes are independent exact queries of the same grid revision.
        // Drop empty ones from the union key. Otherwise distant shaft motion
        // can force a fresh scan and repack on every conservative advance.
        // Bound storage between queries per instrument, including empty hits.
        if (!allPairs_) {
            if (cached.revision != grid.revision() || cached.stations.size() > 256 ||
                cached.cellCount > 128*1024) {
                cached.stations.clear();
                cached.cellCount = 0;
            }
            boxes.erase(std::remove_if(boxes.begin(),boxes.end(),[&](const auto& box) {
                auto [it,inserted] = cached.stations.try_emplace(box);
                auto& cells = it->second;
                if (inserted) {
                    cells = grid.cells_with_material(box.first,box.second);
                    cells.erase(std::remove_if(cells.begin(),cells.end(),
                        [&](auto cell){ return !fixed(cell); }),cells.end());
                    cached.cellCount += cells.capacity();
                }
                return cells.empty();
            }),boxes.end());
        }
        if (!allPairs_ && cached.valid && cached.revision == grid.revision() && cached.cover != boxes)
            recall(cached, [&](const auto& cover) { return cover.cover == boxes; });
        if (!cached.valid || cached.cover != boxes || cached.revision != grid.revision()) {
            if (cached.valid && cached.revision != grid.revision()) cached.recent.clear();
            cached.body.motion = Motion::Static;
            if (allPairs_) {
                std::set<std::int64_t> cells;
                for (const auto& [lo,hi] : boxes)
                    for (auto cell : grid.cells_with_material(lo,hi)) if (fixed(cell)) cells.insert(cell);
                std::vector<CellBits> samples;
                for (auto cell : cells) samples.push_back({cell,grid.mask(cell)});
                cached.body.parts = voxel_parts(scene,grid,samples);
            } else {
                std::vector<Index> full, partial;
                for (const auto& box : boxes)
                    for (auto cell : cached.stations.at(box)) {
                        const auto mask = grid.mask(cell);
                        const auto ijk = grid.index(cell);
                        if (mask == GRID_FULL) full.push_back(ijk);
                        else for (int s = 0; s < GRID_SAMPLES; ++s) if ((mask >> s) & 1u)
                            partial.push_back({4*ijk[0]+s/16,4*ijk[1]+(s/4)%4,4*ijk[2]+s%4});
                    }
                cached.body.parts.clear();
                pack_nearby(scene,1,full,cached.body.parts);
                pack_nearby(scene,GRID_N,partial,cached.body.parts);
            }
            append(cached.body.parts);
            cached.neighbours.assign(a.parts.size(), {});
            cached.cover = std::move(boxes);
            cached.revision = grid.revision();
            cached.valid = true;
        }
        return cached.body;
    }
    Index lo, hi;
    anatomy_box(a, h, lo, hi);
    auto& cache = anatomy_[a.id];
    if (!freshCavity_ && cache.valid && cache.revision == grid.revision() && (cache.lo != lo || cache.hi != hi))
        recall(cache, [&](const auto& cover) { return cover.lo == lo && cover.hi == hi; });
    if (!cache.valid || cache.lo != lo || cache.hi != hi || cache.revision != grid.revision()) {
        if (cache.valid && cache.revision != grid.revision()) cache.recent.clear();
        std::vector<CellBits> samples;
        const auto* bed = grid.bed(a.id);
        for (auto cell : grid.cells_with_material(lo,hi))
            if (fixed(cell) && !(bed && std::binary_search(bed->begin(),bed->end(),cell))) samples.push_back({cell,grid.mask(cell)});
        cache.body.motion = Motion::Static;
        cache.body.parts = voxel_parts(scene,grid,samples,!freshCavity_);
        append(cache.body.parts);
        cache.neighbours.clear();
        cache.lo = lo; cache.hi = hi;
        cache.revision = grid.revision();
        cache.valid = true;
    }
    return cache.body;
}

void Rigid::remove(std::uint32_t id) {
    require(bodies_.count(id), "unknown body");
    if (auto* grid = world_.find<MaterialGrid>())
    {
        for (auto cell : body(id).cells) if (grid->owner(cell.cell) == id) grid->set_owner(cell.cell,0);
        grid->lay(id,{});
    }
    bodies_.erase(id);
    anatomy_.erase(id);
    surfaces_.erase(id);
    if (yielding_) {
        yielding_->lumps.erase(id);
        yielding_->fixed.erase(id);
        auto& reaches = yielding_->reaches;
        for (auto it = reaches.begin(); it != reaches.end();)
            it = it->first.first == id || it->first.second == id ? reaches.erase(it) : std::next(it);
    }
    for (auto it = hinges_.begin(); it != hinges_.end();) {
        if (it->second.child == id || it->second.parent == id) it = hinges_.erase(it);
        else ++it;
    }
    for (auto& [key,b] : bodies_) { b.asleep = false; b.quietSeconds = 0.; }
}

void Rigid::load_body(std::uint32_t id, Vec3 force, Vec3 torque) {
    auto& b = bodies_.at(id);
    require(b.motion == Motion::Dynamic && finite(force) && finite(torque), "load");
    b.force = b.force + force;
    b.torque = b.torque + torque;
    b.asleep = false;
}

void Rigid::press_pad(int slot, std::uint32_t id, Vec3 point, Vec3 axis, double travel, double limit) {
    auto& b = bodies_.at(id);
    if (advanced_ || !dynamic(b) || !(limit > 0. && travel > 0.)) return;
    pads_[slot] = {id,point,axis,rotate(conjugate(b.pose.quaternion),point-b.pose.position),travel,limit};
    b.asleep = false;
}

void Rigid::target(std::uint32_t id, Pose p) {
    auto& b = bodies_.at(id);
    require(b.motion == Motion::Kinematic, "target requires kinematic body");
    check_pose(p);
    p.quaternion = unit(p.quaternion);
    b.target = p;
}

void Rigid::drive(std::uint32_t id, int slot, const GripDrive& grip) {
    auto& b = bodies_.at(id);
    require(b.motion == Motion::Dynamic && grip.stiffness > 0. && grip.torsion >= 0. && grip.force.along > 0., "grip");
    b.asleep = false;
    b.quietSeconds = 0.;
    drives_[{id,slot}] = grip;
}

// The cells whose static material lies within ``margin`` of the body: of ``among``, the first one alone; of all without it.
std::vector<std::int64_t> Rigid::cells_touched(std::uint32_t id, double margin, const std::vector<std::int64_t>* among) const {
    const auto& a = body(id);
    const auto& grid = *world_.find<MaterialGrid>();
    std::vector<Solid> parts;
    for (const auto& part : a.parts) parts.push_back(posed_part(part,a.pose));
    std::vector<std::int64_t> cells, out;
    if (!among) {
        Index lo, hi;
        anatomy_box(a,0.,lo,hi);
        cells = grid.cells_with_material(lo,hi);
    }
    for (auto cell : among ? *among : cells) {
        if (grid.owner(cell) || !grid.mask(cell)) continue;
        const auto whole = voxel_parts(world_.scene(),grid,{{cell,GRID_FULL}});
        std::vector<Solid> near;
        for (const auto& x : parts) if (face_gap_bound(x,whole.front()) <= margin) near.push_back(x);
        if (near.empty()) continue;
        const auto solids = voxel_parts(world_.scene(),grid,{{cell,grid.mask(cell)}});
        if (std::none_of(solids.begin(),solids.end(),[&](const auto& y) {
                return std::any_of(near.begin(),near.end(),[&](const auto& x) { return separation(x,y).distance <= margin; });
            })) continue;
        out.push_back(cell);
        if (among) break;
    }
    std::sort(out.begin(),out.end());
    return out;
}

bool Rigid::piece_at(Vec3 point) const {
    for (const auto& [id,b] : bodies_) {
        const auto away = point-b.pose.position;
        if (b.cells.empty() || norm(away) > b.radius) continue;
        const auto p = rotate(conjugate(b.pose.quaternion),away);
        for (const auto& s : b.parts) {
            const auto d = p-s.box.centre;
            if (s.kind == SolidKind::Box && std::abs(dot(d,s.box.axes[0])) <= s.box.half.x &&
                std::abs(dot(d,s.box.axes[1])) <= s.box.half.y && std::abs(dot(d,s.box.axes[2])) <= s.box.half.z) return true;
        }
    }
    return false;
}

bool Rigid::touches_tool(int slot, std::uint32_t id) const {
    const auto it = bodies_.find(id);
    const auto& hand = world_.hands().hand[slot];
    if (it == bodies_.end() || !hand.inserted) return false;
    const auto& shape = world_.tool_shape(slot);
    for (const auto& tool : assembly(shape,world_.tool_pose(slot),hand.aperture(shape)))
        for (const auto& part : it->second.parts)
            if (separation(posed_part(part,it->second.pose),tool).distance <= skin) return true;
    return false;
}

// One substep of a grip, ``from`` to ``to`` (fractions of the tick) on the tool's way. Backward Euler, first for the
// turning spring about the centre, then for the spring at the patch: J = h k (e - h v') + h c (w - v'), v' = v + K J.
// ``load``: after the collisions, the spring's force where they left the body.
// By backward Euler the impulse of a spring and damper is what it would be with the body still, less ``s`` times the
// velocity of its patch (``turning`` and the spin likewise). A part of it beyond the limits of the jaws is cut to them and
// follows the velocity no longer. What is left of ``s`` is inertia to whatever strikes the body (RigidBody::held): what stops
// it bears the load that the jaws press it on with. ``s`` is then no more than takes that load to the limits.
void Rigid::pull(RigidBody& b, double from, double to, double dt) {
    const double h = (to-from)*dt;
    const bool still = frozen_.count(b.id) != 0;
    const auto first = drives_.lower_bound({b.id,LEFT}), last = drives_.upper_bound({b.id,RIGHT});
    const auto q = b.pose.quaternion;
    M6 own{};
    for (int c = 0; c < 3; ++c) {
        const Vec3 e{double(c == 0),double(c == 1),double(c == 2)};
        column(own,c,b.mass*e,{});
        column(own,3+c,{},rotate(q,mul(b.inertia,rotate(conjugate(q),e))));
    }
    for (auto it = first; it != last; ++it) {
        auto& g = it->second;
        const auto slot = it->first.second;
        const auto& hand = world_.hands().hand[slot];
        const auto end = world_.tool_pose(slot);
        const auto start = start_[slot].instrument == hand.instrument ? start_[slot].pose : end;
        const auto turn = logarithm(qmul(end.quaternion,conjugate(start.quaternion)));
        const auto tool = [&](double t) -> Pose {
            return {start.position+t*(end.position-start.position), unit(qmul(exponential(t*turn),start.quaternion))};
        };
        const auto was = tool(from);
        g.goal = tool(to);
        g.closing = rotate(g.goal.quaternion,g.axis);
        g.arm = rotate(q,rotate(conjugate(unit(g.relative.quaternion)),g.at-g.relative.position));
        g.pace = (1./h)*(g.goal.position+rotate(g.goal.quaternion,g.at)-(was.position+rotate(was.quaternion,g.at)));
        const double k = 1000.*g.stiffness, kt = 1000.*g.torsion, largest = .5*(b.inertia[0].x+b.inertia[1].y+b.inertia[2].z);
        g.damping = 2.*std::sqrt(k*b.mass);
        const double c = 2.*std::sqrt(kt*largest);
        const auto pull = g.force.cut((h*k)*g.lag(b)+(h*g.damping)*g.pace,g.closing,1000.*h);
        const auto wrench = g.torque.cut((h*kt)*g.twist(b)+(h*c/dt)*turn,g.closing,1000.*h);
        g.impulse = still ? pull : (h*k)*g.lag(b)+(h*g.damping)*g.pace;
        g.moment = still ? wrench : (h*kt)*g.twist(b)+(h*c/dt)*turn;
        g.s.fill(still ? 0. : h*(h*k+g.damping));
        g.turning.fill(still ? 0. : h*(h*kt+c));
    }
    if (still) return;   // the budget stopped it for the rest of the tick
    const auto grips = [&](bool impulses, V6* rhs) {
        auto all = own;
        for (auto it = first; it != last; ++it) {
            const auto& g = it->second;
            for (int c = 0; c < 6; ++c) {
                const Vec3 e{double(c%3 == 0),double(c%3 == 1),double(c%3 == 2)};
                const auto j = along(g.s,g.closing,c < 3 ? e : cross(e,g.arm));
                column(all,c,j,cross(g.arm,j)+(c < 3 ? Vec3{} : along(g.turning,g.closing,e)));
            }
            if (impulses) *rhs = plus(*rhs,g.impulse,cross(g.arm,g.impulse)+g.moment);
        }
        return inverted(all);
    };
    const auto before = times(own,plus({},b.velocity,b.omega()));
    Vec3 v, w;
    for (bool cut = true; cut;) {
        cut = false;
        auto rhs = before;
        const auto inverse = grips(true,&rhs);
        const auto u = times(inverse,rhs);
        v = {u[0],u[1],u[2]}, w = {u[3],u[4],u[5]};
        for (auto it = first; it != last; ++it) {
            auto& g = it->second;
            cut |= g.force.settle(g.impulse,g.s,g.closing,v+cross(w,g.arm),1000.*h);
            cut |= g.torque.settle(g.moment,g.turning,g.closing,w,1000.*h);
        }
    }
    b.velocity = v;
    b.set_omega(w);
    for (auto it = first; it != last; ++it) {
        auto& g = it->second;
        g.speed = v+cross(w,g.arm), g.spin = w;
        g.impulse = g.impulse-along(g.s,g.closing,g.speed), g.moment = g.moment-along(g.turning,g.closing,w);
        g.force.room(g.impulse,g.s,g.closing,g.speed,1000.*h);
        g.torque.room(g.moment,g.turning,g.closing,w,1000.*h);
    }
    b.held = grips(false,nullptr);
}

// After a substep's contacts: what each grip has passed on. What a contact has pressed into it beyond its limits the jaws do
// not bear: the body keeps that part of the velocity.
void Rigid::settle(RigidBody& b, double dt, double h) {
    b.held.reset();
    const auto w = b.omega();
    Vec3 linear, angular;
    for (auto it = drives_.lower_bound({b.id,LEFT}); it != drives_.end() && it->first.first == b.id; ++it) {
        auto& g = it->second;
        const auto v = b.velocity+cross(w,g.arm);
        const auto j = g.impulse-along(g.s,g.closing,v-g.speed), m = g.moment-along(g.turning,g.closing,w-g.spin);
        const auto borne = g.force.cut(j,g.closing,1000.*h), turned = g.torque.cut(m,g.closing,1000.*h);
        linear = linear+(borne-j);
        angular = angular+cross(g.arm,borne-j)+(turned-m);
        g.onToolN = g.onToolN-(.001/dt)*borne;
        g.onToolNmm = g.onToolNmm-(.001/dt)*turned;
        g.lagMm = g.lag(b);
        g.lagRad = g.twist(b);
    }
    if (!any_nonzero(linear) && !any_nonzero(angular)) return;
    b.velocity = b.velocity+(1./b.mass)*linear;
    b.momentum = b.momentum+angular;
}

void Rigid::add_hinge(std::uint32_t id, std::uint32_t child, Vec3 pivot, Vec3 axis, std::uint32_t parent,
                      double lower, double upper, double frictionNm) {
    require(id && !hinges_.count(id) && child != parent && dynamic(body(child)), "hinge bodies");
    require(finite(axis) && any_nonzero(axis) && finite(pivot) && lower <= 0 && upper >= 0 &&
            std::isfinite(lower) && std::isfinite(upper) && frictionNm >= 0 && std::isfinite(frictionNm), "hinge");
    const auto a = body(child).pose, b = parent ? body(parent).pose : Pose{};
    Hinge j;
    j.child = child; j.parent = parent;
    j.anchor = rotate(conjugate(a.quaternion),pivot-a.position);
    j.pivot = rotate(conjugate(b.quaternion),pivot-b.position);
    j.axis = rotate(conjugate(b.quaternion),unit(axis));
    j.initial = qmul(conjugate(b.quaternion),a.quaternion);
    j.lower = lower; j.upper = upper;
    j.frictionNm = frictionNm;
    hinges_.emplace(id,j);
    bodies_.at(child).asleep = false;
}

void Rigid::remove_hinge(std::uint32_t id) {
    bodies_.at(hinges_.at(id).child).asleep = false;
    hinges_.erase(id);
}

namespace {
// Solve both right-hand sides of the 6x6 effective inverse mass at the pivot. The first solution
// locks the joint. The second adds unit relative angular speed along the hinge. Their combination
// imposes zero axial torque for a free hinge, or the friction/limit impulse for a constrained one.
void solve_joint(RigidBody& a, RigidBody& b, Hinge& j, double duration, double rate) {
    const auto n = rotate(b.pose.quaternion,j.axis);
    const auto p = b.pose.position + rotate(b.pose.quaternion,j.pivot);
    const auto v = speed(a,p)-speed(b,p), w = a.omega()-b.omega();
    const double rhs[]{-v.x,-v.y,-v.z,-w.x,-w.y,-w.z};
    const double unitSpeed[]{0,0,0,n.x,n.y,n.z};
    double m[6][8]{};
    const Vec3 basis[]{{1,0,0},{0,1,0},{0,0,1}};
    for (int k = 0; k < 6; ++k) {
        const auto linear = k < 3 ? basis[k] : Vec3{};
        const auto angular = k < 3 ? Vec3{} : basis[k-3];
        Vec3 dv{}, dw{};
        for (auto* body : {&a,&b}) if (dynamic(*body)) {
            const auto r = p-body->pose.position;
            const auto spin = body->apply_inverse(angular+cross(r,linear));
            dv = dv + (1./body->mass)*linear + cross(spin,r);
            dw = dw + spin;
        }
        m[0][k] = dv.x; m[1][k] = dv.y; m[2][k] = dv.z;
        m[3][k] = dw.x; m[4][k] = dw.y; m[5][k] = dw.z;
        m[k][6] = rhs[k]; m[k][7] = unitSpeed[k];
    }
    for (int i = 0; i < 6; ++i) {
        require(m[i][i] > 0., "singular hinge");
        const double inv = 1./m[i][i];
        for (int k = i; k < 8; ++k) m[i][k] *= inv;
        for (int row = 0; row < 6; ++row) if (row != i) {
            const double scale = m[row][i];
            for (int k = i; k < 8; ++k) m[row][k] -= scale*m[i][k];
        }
    }
    const double locked = dot(n, Vec3{m[3][6],m[4][6],m[5][6]});
    const double inertia = dot(n, Vec3{m[3][7],m[4][7],m[5][7]});
    const double limit = duration*j.frictionNm*1e6;
    double omega = (std::clamp(locked,-limit,limit)-locked)/inertia;
    if ((omega < 0 && j.angle <= j.lower) || (omega > 0 && j.angle >= j.upper)) omega = 0.;
    auto component = [&](int i) { return m[i][6]+omega*m[i][7]; };
    const Vec3 f{component(0),component(1),component(2)}, t{component(3),component(4),component(5)};
    apply(a,p,f);
    apply(b,p,-1.*f);
    a.momentum = a.momentum+t;
    if (dynamic(b)) b.momentum = b.momentum-t;
    j.forceN = j.forceN + (.001*rate)*f;
    j.torqueNm = j.torqueNm + (1e-6*rate)*t;
}
}  // namespace

void Rigid::constrain(double duration, bool first) {
    if (hinges_.empty()) return;
    RigidBody ground;
    ground.motion = Motion::Static;
    for (auto& [id,j] : hinges_) {
        auto& a = bodies_.at(j.child);
        auto& b = j.parent ? bodies_.at(j.parent) : ground;
        solve_joint(a,b,j,duration,world_.clock().rateHz);
        const double speed = dot(a.omega()-b.omega(),rotate(b.pose.quaternion,j.axis));
        if (first) j.initialAlpha = (speed-j.speed)/duration;
        j.speed = speed;
    }
}

// Keep the two anchors coincident after finite rotation, sharing the position correction by
// inverse mass. The swing is fixed by the parent, the twist is measured from attachment.
void Rigid::align(double h) {
    for (auto& [id,j] : hinges_) {
        auto& a = bodies_.at(j.child);
        auto* b = j.parent ? &bodies_.at(j.parent) : nullptr;
        const auto pose = b ? b->pose : Pose{};
        j.angle = std::clamp(j.angle+h*j.speed,j.lower,j.upper);
        a.pose.quaternion = unit(qmul(pose.quaternion,qmul(exponential(j.angle*j.axis),j.initial)));
        const auto pivot = pose.position+rotate(pose.quaternion,j.pivot);
        const auto delta = pivot-(a.pose.position+rotate(a.pose.quaternion,j.anchor));
        const double fraction = b && dynamic(*b) ? a.mass/(a.mass+b->mass) : 0.;
        a.pose.position = a.pose.position+(1.-fraction)*delta;
        if (fraction) b->pose.position = b->pose.position-fraction*delta;
    }
}

void Rigid::collide(double remaining) {
    std::map<const RigidBody*,Runs> runs;    // of the bodies here, whose shapes stay as they are for this pass
    const auto runs_of = [&](const RigidBody& b) -> const Runs& {
        const auto it = runs.find(&b);
        return it != runs.end() ? it->second : runs.emplace(&b,Runs(b.parts)).first->second;
    };
    const auto* grid = world_.find<MaterialGrid>();
    constexpr int TOOL_CORRECTIONS = 8;
    constexpr double TOOL_BAND = 1e-6;       // mm
    constexpr double MIN_STEP = 1e-7;        // s: a static obstacle closer than this advance is in contact
    int toolCorrections = 0;
    // A body ping-ponging between resting point contacts with static obstacles (anatomy, a plane, a tool) comes to
    // rest against them: after STALL_IMPULSES such impulses in one call its velocity and spin are set to zero for the
    // rest of the call (an inelastic resting contact; gravity gives it new velocity at the next kick).
    constexpr int STALL_IMPULSES = 64;
    std::map<std::uint32_t, int> staticHits;
    std::map<std::uint32_t,Vec3> backing;
    // A body wedged between obstacles that push it opposite ways: position projections stop after MAX_CORRECTIONS
    // in one call (the overlap then stays and is counted as a stall).
    constexpr int MAX_CORRECTIONS = 256;
    int corrections = 0;
    // WORK BUDGET (S4). Conservative advancement of a body rotating in multi-point contact closes its gaps by a small
    // fraction per step (the rotation bound exceeds the real closing speed), so its steps shrink toward MIN_STEP and a
    // pass could take thousands of re-scans. After PASS_BUDGET collision iterations in one pass, the bodies whose gaps
    // limited the last advance (or touched) are stopped where they are (velocity and spin zero for the rest of the pass,
    // counted in ``stalls``); after PASS_LIMIT every dynamic body is stopped and the pass ends. A stopped body does not
    // move, so the fallback never makes penetration; gravity gives it new velocity at the next kick.
    constexpr int PASS_BUDGET = 32, PASS_LIMIT = 4 * PASS_BUDGET;
    const auto* contact = world_.find<Contact>();
    const double approach = contact && contact->parameters().projectionRevision >= 5
        ? remaining / 4. : 0.;
    std::vector<std::uint32_t> blocked, lastBlocked;
    std::map<std::uint32_t,int> rounds;      // in how many a body has been among those
    std::set<std::uint32_t> barred;
    bool fellBack = false;
    const auto stop = [&](RigidBody& b) {
        if (!dynamic(b) || b.asleep) return;
        b.velocity = {};
        b.momentum = {};
        frozen_.insert(b.id);
    };
    // The final pass at zero remaining time resolves impacts exactly on a substep boundary.
    for (int iteration = 0; ; ++iteration) {
        ++work_.iterations;
        work_.passMax = std::max<std::int64_t>(work_.passMax, iteration + 1);
        // Separation revision 4: only those that keep on using the budget up are stopped, and nothing starts them again in this
        // pass. Each round stops one more, so it ends.
        if (walls() && iteration >= PASS_BUDGET && iteration < 2*PASS_LIMIT) {
            std::vector<std::uint32_t> busy;
            for (auto id : lastBlocked) if (rounds[id] >= PASS_BUDGET/2 && !barred.count(id)) busy.push_back(id);
            if (!busy.empty() && !fellBack) { ++stalls_; fellBack = true; }
            for (auto id : busy) {
                stop(bodies_.at(id));
                if (iteration >= PASS_LIMIT) barred.insert(id);
            }
        } else
        // The tick must not fail and does no unbounded work.
        if (iteration >= PASS_LIMIT) {
            ++stalls_;
            for (auto& [id,b] : bodies_) stop(b);
            break;
        }
        if (!walls() && iteration >= PASS_BUDGET && !lastBlocked.empty()) {
            if (!fellBack) ++stalls_;
            fellBack = true;
            for (auto id : lastBlocked) stop(bodies_.at(id));
        }
        lastBlocked.clear();
        blocked.clear();
        double step = remaining;
        bool changed = false;
        for (auto& entry : bodies_) {
            auto& a = entry.second;
            const auto id = a.id;
            if (!dynamic(a)) continue;
            // A body the budget froze stands still for the rest of the tick: only moving bodies can still meet it.
            const bool still = frozen_.count(id) != 0;
            const double spinA = rotation_speed(a);
            auto pair = [&](RigidBody& b, bool handTool = false, const std::vector<Solid>* core = nullptr) {
                const auto& parts = core ? *core : a.parts;
                const auto other = b.id;
                if (&b == &a || (dynamic(b) && other < id)) return;
                if (still && (!dynamic(b) || frozen_.count(other))) return;
                if (lumps_.count(id) && lumps_.count(other)) return;   // press_pieces
                if (a.asleep && (b.asleep || b.motion == Motion::Static)) return;
                const auto dv = a.velocity-b.velocity;
                const auto dx = a.pose.position-b.pose.position;
                const double reach = a.radius+b.radius+skin+remaining*norm(dv);
                if (other && !b.plane && dot(dx,dx) > reach*reach) return;
                const double angular = spinA+rotation_speed(b);
                // A tool is in contact within TOOL_BAND: conservative advancement toward a capsule the body rotates
                // against can otherwise shrink its steps without end just above the skin.
                const bool tool = other >= TOOL_OBSTACLE;
                // At a multi-point contact the angular speed bound can limit
                // every advance to nanoseconds even as the points roll apart.
                // Ask the ordinary impact law about contacts within one short
                // advance (at most one micron). Only closing points receive
                // impulses. Keep the actual gap for correction and overlap.
                const double near = approach && (!a.cells.empty() || !b.cells.empty())
                    ? std::min(.001, (norm(dv)+angular) * approach) : 0.;
                const double band = std::max(tool ? TOOL_BAND : skin, near);
                // Against a static obstacle an advance shorter than MIN_STEP is contact: a body rotating against
                // it can otherwise shrink its conservative steps without end just above the band.
                const auto stalls = [&](const Gap& g, double closing) {
                    return !dynamic(b) && closing+angular > 0 && g.distance/(closing+angular) < MIN_STEP;
                };
                // The advance one shape pair of this obstacle leaves the pass. One that provably cannot shorten it
                // changes nothing, so the pair that limited the last iteration is asked first.
                double held = remaining;
                const auto hold = [&](const Gap& g) {
                    const double closing = -dot(dv,g.normal), speed = closing+angular;
                    if (g.distance > band && !stalls(g,closing)) return speed > 0. ? g.distance/speed : remaining;
                    return angular > 0. ? .005/(angular+std::max(0.,closing)) : remaining;
                };
                auto& last = limits_[{id,other}];
                // Jaws in the dent they had made in this piece: only what goes deeper than now is contact.
                const auto dents = tool ? dents_.find({id,static_cast<int>(other-TOOL_OBSTACLE)}) : dents_.end();
                const bool bounded = !allPairs_ && !dynamic(b) && !b.plane && dents == dents_.end();
                if (bounded && last.first < parts.size() && last.second < b.parts.size())
                    held = std::min(held,hold(separation(posed_part(parts[last.first],a.pose),posed_part(b.parts[last.second],b.pose))));
                auto visit = [&](Gap g, std::size_t mine = 0, std::size_t theirs = 0) {
                    ++work_.pairTests;
                    if (dents != dents_.end())
                        if (const auto it = dents->second.find({mine,theirs}); it != dents->second.end()) g.distance -= it->second;
                    const double closing = -dot(dv,g.normal);
                    const bool stall = stalls(g,closing);
                    if (const double h = bounded ? hold(g) : remaining; h < held) {
                        held = h;
                        last = {mine,theirs};
                    }
                    if (g.distance > band && !stall) {
                        if (closing+angular > 0 && g.distance/(closing+angular) < remaining) {
                            step = std::min(step,g.distance/(closing+angular));
                            blocked.push_back(id);
                            if (dynamic(b)) blocked.push_back(other);
                        }
                        return;
                    }
                    blocked.push_back(id);
                    if (dynamic(b)) blocked.push_back(other);
                    deepest_ = std::max(deepest_,-g.distance);
                    if (revision_ >= 7 && !dynamic(b) && !tool)
                        backing[id] = g.normal;
                    const auto j = impact(a,b,g);
                    if (any_nonzero(j)) {
                        ++work_.impulses;
                        if (revision_ >= 7 && tool && other < TOOL_OBSTACLE+2) {
                            const auto slot = other-TOOL_OBSTACLE;
                            auto& load = handImpulse_[slot];
                            auto& moment = handMoment_[slot];
                            load = load - .001*j;
                            moment = moment - .001*cross(g.point-b.pose.position,j);
                            const auto& hand = world_.hands().hand[slot];
                            const auto k = coupling_of(world_.scene().instrument(hand.instrument));
                            // A backing surface cannot yield. Stop at the
                            // event, before advancing the tool through the
                            // body, and let the hand spring take the rest.
                            const bool backed = backing.count(id) && dot(backing.at(id),g.normal) < 0.;
                            if (backed || norm(load)*world_.clock().rateHz >= k.forceCap ||
                                norm(moment)*world_.clock().rateHz >= k.torqueCap) {
                                // Projection 3: only the motion into the body ends there. A blade drawn out past a loose
                                // piece resting on the cavity's wall goes on along it instead of standing still.
                                const auto* contact = world_.find<Contact>();
                                const double into = dot(b.velocity,g.normal);
                                if (contact && contact->parameters().projectionRevision >= 3)
                                    b.velocity = b.velocity - std::max(0.,into)*g.normal;
                                else b.velocity = {};
                                b.momentum = {};
                                blockedTool_[slot] = true;
                            }
                        }
                        // Struck by a moving body: no longer standing still.
                        frozen_.erase(id);
                        if (dynamic(b)) frozen_.erase(other);
                        if (!barred.empty()) for (auto* x : {&a,&b}) if (barred.count(x->id)) stop(*x);
                        impulses_.push_back({id,other,g.point,.001*j,!dynamic(b)});
                        changed = true;
                        if (!dynamic(b) && ++staticHits[id] > STALL_IMPULSES) {
                            a.velocity = {};
                            a.momentum = {};
                            ++stalls_;
                            frozen_.insert(id);   // S4: at rest against them for the rest of the tick
                        }
                    }
                    // In sustained rotating contact, bound additional surface travel before resampling.
                    if (angular > 0.) step = std::min(step,.005/(angular+std::max(0.,closing)));
                    // A body squeezed between a tool and anatomy: the tool's projections stop after a bounded number
                    // per pass (the anatomy's always apply), so the two never alternate without end.
                    if (g.distance < -skin && !changed && (!tool || toolCorrections < TOOL_CORRECTIONS) &&
                        corrections < MAX_CORRECTIONS) {
                        toolCorrections += tool;
                        ++work_.corrections;
                        if (++corrections == MAX_CORRECTIONS) ++stalls_;
                        const double ma = 1./a.mass, mb = dynamic(b) ? 1./b.mass : 0.;
                        const auto correction = (-g.distance/(ma+mb))*g.normal;
                        a.pose.position = a.pose.position + ma*correction;
                        b.pose.position = b.pose.position - mb*correction;
                        changed = true;
                    }
                };
                // A shape pair whose gap provably exceeds the contact band, the stall test and the advance this pass
                // can still make changes nothing: skip it (the bound is checked with a margin far above roundoff).
                const double fastest = norm(dv)+angular;
                // Two pieces of many boxes: which runs of the other's come near this run of parts, sought again when either moved.
                const bool many = !everyBox_ && revision_ >= 5 && !core && other && !b.plane && parts.size()*b.parts.size() > 256;
                const Runs* mineRuns = many ? &runs_of(a) : nullptr;
                const Runs* theirs = many ? &runs_of(b) : nullptr;
                std::size_t run = 0;
                std::vector<char> close;
                Vec3 atA, atB;
                const auto away = [](Vec3 x, Vec3 y) { return x.x != y.x || x.y != y.y || x.z != y.z; };
                Runs fixedRuns;              // of an obstacle searched part by part
                std::size_t searches = 0;
                for (const auto& part : parts) {
                    const auto x = posed_part(part,a.pose);
                    const std::size_t mine = &part-parts.data();
                    const double cull = std::max(band, fastest*std::max(held, MIN_STEP)) + 1e-9;
                    if (b.plane) {
                        const auto n = *b.plane;
                        const auto p = support(x,-1.*n,0.);
                        visit({dot(p-b.pose.position,n),n,support(x,-1.*n,skin)});
                    }
                    // A retained anatomical box is already posed. Cache a
                    // neighbourhood of the *round cover* of this part. Its
                    // Hausdorff travel is bounded by the larger endpoint
                    // displacement, including when the tool turns. Keep the
                    // original visit order and exact flat-face checks.
                    constexpr double margin = .5;
                    if ((!other || handTool) && !allPairs_ && !a.instrument.empty() && cull < margin*.5) {
                        // In the opposing tool's own frame its cover is
                        // stationary too, even while the hands are moving.
                        auto& sets = tool ? toolNeighbours_[{id,static_cast<std::size_t>(&b-tools_.data())}]
                                          : anatomy_.at(id).neighbours;
                        if (sets.empty()) sets.resize(parts.size());
                        auto& near = sets[&part-parts.data()];
                        auto relative = x;
                        auto& c = relative.capsule;
                        if (tool) {
                            const auto inverse = conjugate(b.pose.quaternion);
                            c.a = rotate(inverse,c.a-b.pose.position);
                            c.b = rotate(inverse,c.b-b.pose.position);
                        }
                        if (!near.valid || cull+std::max(norm(c.a-near.origin.a),norm(c.b-near.origin.b)) >= margin) {
                            near.origin = c;
                            near.cells.clear();
                            for (std::size_t k = 0; k < b.parts.size(); ++k) {
                                const auto& y = b.parts[k];
                                if (face_gap_bound(relative,y) <= margin && round_gap(relative,y).distance <= margin)
                                    near.cells.push_back(k);
                            }
                            near.valid = true;
                        }
                        work_.culled += b.parts.size()-near.cells.size();
                        for (const auto k : near.cells) {
                            const auto& y = b.parts[k];
                            if (!tool && face_gap_bound(x,y) > cull) { ++work_.culled; continue; }
                            visit(separation(x,tool ? posed_part(y,b.pose) : y),mine,k);
                        }
                    } else if (!allPairs_ && x.kind == SolidKind::Box && cull < margin*.5 &&
                               (!other || (b.motion == Motion::Kinematic &&
                                ((!movingPairs_ && !b.cells.empty()) || (handTool && !scanHand_))))) {
                        // A carried piece has a stationary set of boxes in its own frame. Bound
                        // motion there as for the cavity. Still test survivors in the original
                        // world coordinates and order. An impulse cannot displace a kinematic body.
                        auto& sets = other ? bodyNeighbours_[{id,other}] : anatomy_.at(id).neighbours;
                        if (sets.empty()) sets.resize(parts.size());
                        auto& near = sets[&part-parts.data()];
                        auto box = x.box;
                        if (other) {
                            const auto inverse = conjugate(b.pose.quaternion);
                            box.centre = rotate(inverse,box.centre-b.pose.position);
                            for (auto& axis : box.axes) axis = rotate(inverse,axis);
                        }
                        const auto h = halves(box);
                        double moved = norm(box.centre-near.box.centre);
                        for (int k = 0; k < 3; ++k) moved += h[k]*norm(box.axes[k]-near.box.axes[k]);
                        if (!near.valid || cull+moved >= margin) {
                            near.box = box;
                            near.cells.clear();
                            // Held assemblies move rigidly over this tick too. A capsule outside
                            // a box face by the margin cannot enter before the next rebuild.
                            auto local = x;
                            local.box = box;
                            const auto search = [&](std::size_t from, std::size_t to) {
                                for (std::size_t k = from; k < to; ++k)
                                    if (b.parts[k].kind == SolidKind::Box ? standing_gap(box,b.parts[k].box) <= margin :
                                        face_gap_bound(b.parts[k],local) <= margin)
                                        near.cells.push_back(k);
                            };
                            // Worth sorting them into runs from the third search on.
                            if (++searches == 3 && !everyBox_ && b.parts.size() > 4*Runs::LENGTH) fixedRuns = Runs(b.parts);
                            if (fixedRuns.fine.empty()) search(0,b.parts.size());
                            else fixedRuns.near([&](const Solid& whole) { return standing_gap(box,whole.box) > margin+Runs::ROUNDOFF; },
                                                [&](std::size_t i) { search(fixedRuns.fine[i].from,fixedRuns.fine[i].to); });
                            near.valid = true;
                        }
                        work_.culled += b.parts.size()-near.cells.size();
                        for (const auto k : near.cells) {
                            const auto posed = posed_part(b.parts[k],b.pose);
                            if (posed.kind != SolidKind::Box && face_gap_bound(posed,x) > cull) { ++work_.culled; continue; }
                            if (face_gap_bound(x,posed) > cull) { ++work_.culled; continue; }
                            visit(separation(x,posed),mine,k);
                        }
                    } else for (std::size_t r = 0, from = 0; from < b.parts.size(); ++r) {
                        std::size_t to = b.parts.size();
                        if (many) {
                            if (!r) {
                                const auto last = run;
                                while (mine >= mineRuns->fine[run].to) ++run;
                                const bool next = run != last;
                                if (close.empty() || next || away(atA,a.pose.position) || away(atB,b.pose.position)) {
                                    atA = a.pose.position;
                                    atB = b.pose.position;
                                    close.assign(theirs->fine.size(),0);
                                    const auto& of = mineRuns->fine[run];
                                    const auto here = posed_part(of.whole,a.pose);
                                    theirs->near([&](const Solid& whole) {
                                        return of.bounded && face_gap_bound(here,posed_part(whole,b.pose)) > cull+Runs::ROUNDOFF;
                                    },[&](std::size_t i) { close[i] = 1; });
                                }
                            }
                            const auto& of = theirs->fine[r];
                            to = of.to;
                            // Moved by a pair of this very part: none is ruled out by where it stood.
                            if ((!close[r] && !away(atB,b.pose.position)) ||
                                (of.bounded && face_gap_bound(x,posed_part(of.whole,b.pose)) > cull+Runs::ROUNDOFF)) {
                                work_.culled += to-from;
                                from = to;
                                continue;
                            }
                        }
                        for (; from < to; ++from) {
                        const auto& y = b.parts[from];
                        const auto posed = posed_part(y,b.pose);
                        // A capsule beyond a face of the box, by the same bound with the box second.
                        if (!allPairs_ && x.kind == SolidKind::Box && y.kind != SolidKind::Box && face_gap_bound(posed,x) > cull) {
                            ++work_.culled;
                            continue;
                        }
                        if ((revision_ >= 5 || x.kind == SolidKind::Box) && face_gap_bound(x,posed) > cull) { ++work_.culled; continue; }
                        visit(separation(x,posed),mine,from);
                        }
                    }
                }
            };
            for (auto& second : bodies_) pair(second.second);
            for (auto& tool : tools_) {
                const auto* grasp = world_.find<Grasp>();
                const auto slot = static_cast<int>(tool.id - TOOL_OBSTACLE);
                if (slot <= RIGHT && grasp && grasp->passes(slot,id)) continue;
                pair(tool,true);
            }
            const bool gives = lumps_.count(id) != 0;
            if (grid && !a.asleep && !still && !a.parts.empty() && (!gives || walls())) {
                const auto* core = gives ? &lump(a)->core : nullptr;
                // A long shaft already resting against skull can have a
                // large proposed travel. Resolve immediate contacts before
                // packing the distant grid. Always cover the entire advance.
                const double speed = norm(a.velocity)+spinA;
                const bool probe = revision_ >= 6 && !a.instrument.empty() && remaining*speed > 1.;
                if (probe) pair(anatomy(a,1./speed,*grid));
                if (!probe || (!changed && step*speed > 1.)) pair(anatomy(a,remaining,*grid),false,core);
            }
        }
        std::sort(blocked.begin(), blocked.end());
        blocked.erase(std::unique(blocked.begin(), blocked.end()), blocked.end());
        lastBlocked.swap(blocked);
        if (walls()) for (auto id : lastBlocked) ++rounds[id];
        if (changed) {
            constrain(0.);
            continue;
        }
        if (remaining == 0.) break;
        ++work_.drifts;
        for (auto& [id,b] : bodies_) drift(b,step);
        if (revision_ >= 7) for (auto& t : tools_) drift(t,step);
        align(step);
        remaining -= step;
    }
}

void Rigid::add_plane(std::uint32_t id, Vec3 point, Vec3 normal) {
    require(finite(normal) && any_nonzero(normal), "plane normal");
    RigidBody b;
    b.id = id;
    b.motion = Motion::Static;
    b.pose.position = point;
    b.plane = unit(normal);
    add(std::move(b));
}

// The swept physical envelope asks for immediate activation before the solve.
// A moving child of a joint and a jaw-carried object retain their own constraints.
void Rigid::cover(std::vector<Capsule>& out, double dt) const {
    if (!coupled()) return;
    for (const auto& [id,b] : bodies_) if (dynamic(b) && (!b.asleep || b.softSupport)) {
        if (guarded() && !b.cells.empty()) continue;
        const Vec3 travel = dt*b.velocity + (500.*dt*dt)*world_.gravity();
        const double turn = std::min(2*b.radius,dt*rotation_speed(b));
        for (const auto& s : b.parts) {
            const auto p = posed_part(s,b.pose);
            if (s.kind == SolidKind::Box) {
                out.push_back({p.box.centre,p.box.centre+travel,norm(p.box.half)+turn});
            } else {
                const auto& c = p.capsule;
                // Sample the shorter edge of the swept parallelogram. A
                // body falling past the head keeps a bounded cover at speed.
                auto along = c.b-c.a, across = travel;
                if (norm(along) < norm(across)) std::swap(along,across);
                const int count = std::max(1,int(std::ceil(norm(across)/3.)));
                for (int i = 0; i < count; ++i) {
                    const auto a = c.a+((i+.5)/count)*across;
                    out.push_back({a,a+along,c.radius+turn+.5*norm(across)/count});
                }
            }
        }
    }
}

namespace {
double surface_gap(const std::vector<Solid>& solids, Vec3 p, Vec3& n, std::size_t* nearest = nullptr) {
    double gap = INFINITY;
    for (const auto& solid : solids) {
        Vec3 normal;
        double d;
        if (solid.kind == SolidKind::Box) {
            const auto& box = solid.box;
            Vec3 excess;
            const auto h = halves(box);
            d = -INFINITY;
            for (int i=0; i<3; ++i) {
                const double x = dot(p-box.centre,box.axes[i]);
                if (std::abs(x)-h[i] > d) {
                    d = std::abs(x)-h[i];
                    normal = std::copysign(1.,x)*box.axes[i];
                }
                excess = excess + (x-std::clamp(x,-h[i],h[i]))*box.axes[i];
            }
            if (d > 0.) { d = norm(excess); normal = unit(excess); }
        } else {
            const auto& c = solid.capsule;
            d = clearance({solid.kind == SolidKind::Cylinder,c.a,c.b,c.radius,0.},p,&normal);
        }
        if (d < gap) {
            gap = d; n = normal;
            if (nearest) *nearest = &solid-solids.data();
        }
    }
    return gap;
}
}

void Rigid::press(Soft& soft, int region, double dt, std::vector<ContactRow>& rows) {
    if (!coupled() || bodies_.empty() || advanced_) return;
    const auto& grid = *world_.find<MaterialGrid>();
    const auto& scene = world_.scene();
    const auto& in = soft.region_input(region);
    // No explicit penalty kick, and no second use of the mass block
    // inside the iterative layer interface. Retain continuous collision.
    if (guarded() && (in.ogden() || soft.parameters().lawRevision >= 4)) return;
    const auto& sp = scene.spacing();
    const auto& params = world_.find<Contact>()->parameters();
    const double ds = std::min({sp.x,sp.y,sp.z})/GRID_N;
    double E = *std::max_element(in.youngPa.begin(),in.youngPa.end());
    double inst = 1.;
    for (auto [ratio,tau] : in.prony) inst += ratio;
    const double penalty = params.penaltyCoefficient*inst*E*1e-6*ds;
    const auto& sh = scene.shape();
    const auto retained = [&](std::int64_t i, std::int64_t j, std::int64_t k) -> std::uint64_t {
        if (i<0 || j<0 || k<0 || i>=sh[0] || j>=sh[1] || k>=sh[2]) return 0;
        const auto c = grid.cell_of(i,j,k);
        // Interfaces between two materials transmit stress through the tissue
        // model. Only a face open to the body can receive a direct impact.
        return grid.owner(c) ? 0 : grid.mask(c);
    };
    for (auto& [id,b] : bodies_) if (dynamic(b) && (!b.asleep || b.softSupport)) {
        // Detached cell islands retain their own grid contact. A body
        // already supported in another region has spent its momentum.
        if (guarded() && (!b.cells.empty() || loaded_.count(id))) continue;
        // Use end velocity for the loaded interval. Free bodies still take
        // the exact parabolic step. Test that sweep before admitting rows.
        const Vec3 ballistic = dt*b.velocity + (500.*dt*dt)*(world_.gravity() + b.force*(1./b.mass));
        const auto travel = 2.*ballistic - dt*b.velocity;
        const auto omega = b.omega();
        std::vector<Solid> solids;
        std::vector<std::pair<Vec3,Vec3>> segments;
        double radius = 0.;
        for (const auto& s : b.parts) {
            const auto p = posed_part(s,b.pose);
            solids.push_back(p);
            if (s.kind == SolidKind::Box) {
                segments.emplace_back(p.box.centre,p.box.centre);
                radius = std::max(radius,norm(p.box.half));
            } else {
                segments.emplace_back(p.capsule.a,p.capsule.b);
                radius = std::max(radius,p.capsule.radius);
            }
        }
        std::vector<std::int64_t> cells;
        soft.cells_near(region,segments,radius+std::max(norm(travel),norm(ballistic))+dt*rotation_speed(b)+params.rowMarginMm+
                        .5*norm(Vec3{sp.x,sp.y,sp.z}),cells);
        std::vector<Vec3> rest;
        std::vector<std::int64_t> sites;
        for (auto c : cells) {
            const auto [i,j,k] = grid.index(c);
            const auto m = retained(i,j,k);
            if (!m || !std::binary_search(in.labels.begin(),in.labels.end(),grid.label(c))) continue;
            constexpr std::uint64_t B0=0x000f000f000f000fULL, B3=B0<<12, C0=0x1111111111111111ULL, C3=C0<<3;
            const auto interior = ((m>>16)|(retained(i+1,j,k)<<48)) & ((m<<16)|(retained(i-1,j,k)>>48)) &
                (((m>>4)&~B3)|((retained(i,j+1,k)&B0)<<12)) & (((m<<4)&~B0)|((retained(i,j-1,k)&B3)>>12)) &
                (((m>>1)&~C3)|((retained(i,j,k+1)&C0)<<3)) & (((m<<1)&~C0)|((retained(i,j,k-1)&C3)>>3));
            for (auto bits=m&~interior; bits; bits&=bits-1) {
                rest.push_back(grid.sample_centre(c,__builtin_ctzll(bits)));
                if (guarded()) sites.push_back(c);
            }
        }
        if (rest.empty()) continue;
        auto metric = std::make_shared<ImpactMetric>();
        metric->id = id;
        metric->friction = b.friction;
        const double scale = .001/(dt*dt);
        const auto q = b.pose.quaternion;
        for (int i=0; i<3; ++i) {
            metric->metric[i][i] = b.mass*scale;
            const Vec3 axis{double(i==0),double(i==1),double(i==2)};
            const auto col = scale*rotate(q,mul(b.inertia,rotate(conjugate(q),axis)));
            metric->metric[3][i+3] = col.x; metric->metric[4][i+3] = col.y; metric->metric[5][i+3] = col.z;
        }
        const auto moved = soft.deformed(region,rest);
        // Outside the small-motion band, sample the first supporting
        // tangent of each convex part. Far-side tangents crossed only
        // by the unconstrained prediction cannot all arrest the body.
        const bool sweep = guarded() && norm(travel)+dt*rotation_speed(b)>params.rowMarginMm;
        std::map<std::size_t,std::pair<double,std::size_t>> first;
        std::set<std::int64_t> patch;
        const auto begin = rows.size();
        const auto velocity = b.friction > 0. ? soft.velocity_at(region,rest) : std::vector<Vec3>{};
        for (std::size_t i=0; i<rest.size(); ++i) {
            Vec3 n;
            // Voxel islands inherit the full cuboid boundary of the owned
            // samples. Their neighbours meet there at zero clearance.
            std::size_t part = 0;
            const double gap = surface_gap(solids,moved[i],n,sweep ? &part : nullptr) - (b.cells.empty() ? 0. : .5*ds);
            const Vec3 arm = moved[i]-b.pose.position;
            const double predicted = gap-dot(n,travel+dt*cross(omega,arm));
            if (std::min(gap,gap-dot(n,ballistic+dt*cross(omega,arm))) > params.rowMarginMm || !any_nonzero(n)) continue;
            if (guarded()) patch.insert(sites[i]);
            if (sweep) {
                const double hit = gap <= 0. ? gap : predicted < 0. ? gap/(gap-predicted) : 1.+predicted;
                auto [it,added] = first.try_emplace(part,hit,rows.size());
                if (!added) {
                    if (hit>=it->second.first) continue;
                    it->second.first = hit;
                }
            }
            rows.push_back({rest[i],n,predicted-dot(n,moved[i]-rest[i]),penalty,gap<=0.,metric,arm});
            if (b.friction > 0.) {
                auto& row = rows.back();
                const auto rel = speed(b,moved[i])+1000.*dt*world_.gravity()-velocity[i];
                const auto slip = rel-dot(n,rel)*n;
                if (norm(slip) > 1e-9) {
                    row.tangent = unit(slip);
                    row.stickN = .001*norm(slip)/(dt*dot(row.tangent,response(b,moved[i],row.tangent)));
                }
            }
            if (sweep) {
                const auto j = first.at(part).second;
                if (j != rows.size()-1) {
                    rows[j] = std::move(rows.back());
                    rows.pop_back();
                }
            }
        }
        if (guarded() && rows.size()>begin) {
            for (std::size_t i=0; i<rest.size(); ++i) if (patch.count(sites[i]))
                metric->surface.emplace_back(sites[i],rest[i]);
        }
    }
}

void Rigid::reactions(Soft& soft, int region, double dt, const std::vector<ContactRow>& rows,
                      std::size_t begin, const std::vector<double>& forces) {
    // Read the body unknown that was actually solved. For an unfinished
    // active set the proposed pressures of the NEXT round are not the
    // current step's impulse. Keep the tissue-side sum independent so the
    // momentum check can detect a residual.
    const ImpactMetric* last = nullptr;
    for (std::size_t i=begin; i<rows.size() && i<forces.size(); ++i) {
        const auto& row = rows[i];
        if (!row.impact) continue;
        const auto& m = *row.impact;
        auto& body = bodies_.at(m.id);
        if (m.projected && last != &m) {
            last = &m;
            double w[6]{};
            for (int j=0; j<6; ++j) for (int k=0; k<6; ++k) w[j] += m.metric[j][k]*m.increment[k];
            const Vec3 f{w[0],w[1],w[2]}, moment{w[3],w[4],w[5]};
            if (any_nonzero(f) || any_nonzero(moment)) loaded_.insert(body.id);
            body.force = body.force + f;
            body.torque = body.torque + .001*moment;
            if (guarded() && !m.surface.empty()) {
                // Pressure acts at the represented sample centre. The
                // swept backing is its inner half-pitch face, displaced
                // by the very same Hex8 field. Preserve every uncovered
                // cell and all hard material in the ordinary collider.
                const auto& sp = world_.scene().spacing();
                const double inset = .5*std::min({sp.x,sp.y,sp.z})/GRID_N;
                std::vector<Vec3> rest;
                for (const auto& [cell,p] : m.surface) rest.push_back(p);
                const auto moved = soft.deformed(region,rest);
                auto& patch = surfaces_[m.id];
                anatomy_.erase(m.id);
                for (std::size_t j=0; j<moved.size(); ++j) {
                    Vec3 n;
                    const auto q = body.pose.quaternion;
                    surface_gap(body.parts,rotate(conjugate(q),moved[j]-body.pose.position),n);
                    const auto p = moved[j]+inset*rotate(q,n);
                    patch.samples.push_back({SolidKind::Capsule,{p,p,0.},{}});
                    patch.cells.insert(m.surface[j].first);
                    checks_.push_back({m.id,moved[j]});
                }
            }
        }
        if (!(forces[i] > 0.) && !any_nonzero(row.drag)) continue;
        const auto load = forces[i]*row.normal + row.drag;
        softLoad_ = softLoad_ + load;
        if (!m.projected) {
            loaded_.insert(body.id);
            body.force = body.force - load;
            body.torque = body.torque - .001*cross(row.arm,load);
        }
        checks_.push_back({body.id,soft.contact_position(region,i)});
    }
}

void Rigid::tool_obstacles(World& world) {
    toolNeighbours_.clear();
    bodyNeighbours_.clear();
    tools_.clear();
    dents_.clear();
    handImpulse_ = handMoment_ = {};
    blockedTool_ = {};
    if (revision_ >= 5) if (const auto* grasp = world.find<Grasp>())
        for (const auto& p : grasp->placed()) if (!p.attached) {
            RigidBody obstacle;
            obstacle.motion = Motion::Static;
            obstacle.id = TOOL_OBSTACLE+2;
            obstacle.parts = assembly(world.scene().instrument(p.instrument)->shape, p.pose, p.aperture);
            validate(obstacle);
            tools_.push_back(std::move(obstacle));
        }
    for (int slot = LEFT; slot <= RIGHT; ++slot) {
        RigidBody tool;
        tool.id = TOOL_OBSTACLE + static_cast<std::uint32_t>(slot);
        tool.motion = Motion::Static;
        if (revision_ >= 5) {
            const auto& h = world.hands().hand[slot];
            if (!h.inserted) continue;
            const auto end = world.tool_pose(slot);
            if (revision_ >= 7) {
                tool.motion = Motion::Kinematic;
                tool.pose = previous_[slot].instrument == h.instrument ? start_[slot].pose : end;
                const double hz = world.clock().rateHz;
                tool.velocity = hz*(end.position-tool.pose.position);
                tool.set_omega(hz*logarithm(qmul(end.quaternion,conjugate(tool.pose.quaternion))));
                tool.parts = assembly(world.tool_shape(slot),{},h.aperture(world.tool_shape(slot)));
            } else tool.parts = assembly(world.tool_shape(slot),end,h.aperture(world.tool_shape(slot)));
        } else for (const auto& c : world.posed_tool(slot))
            if (c.radius > 0.) {
                Solid s;
                s.kind = SolidKind::Capsule;
                s.capsule = c;
                tool.parts.push_back(s);
            }
        if (tool.parts.empty()) continue;
        validate(tool);
        // A body the tool reaches wakes (the static obstacle never wakes it in the pair loop).
        for (auto& [id, b] : bodies_) {
            if (!b.asleep || !dynamic(b)) continue;
            bool near = false;
            const double reach = 1e-3 + (norm(tool.velocity)+rotation_speed(tool))/world.clock().rateHz;
            for (const auto& x : b.parts) {
                const auto part = posed_part(x,b.pose);
                for (const auto& y : tool.parts) {
                    const auto held = revision_ >= 7 ? posed_part(y,tool.pose) : y;
                    if (!scanHand_ && face_gap_bound(held,part) > reach+1e-9) continue;
                    if (separation(part,held).distance <= reach) { near = true; break; }
                }
                if (near) break;
            }
            if (near) { b.asleep = false; b.quietSeconds = 0.; }
        }
        if (const auto* grasp = world.find<Grasp>()) for (auto id : grasp->leaving(slot)) {
            const auto it = bodies_.find(id);
            if (it == bodies_.end()) continue;
            auto& dents = dents_[{id,slot}];
            for (std::size_t i = 0; i < it->second.parts.size(); ++i) for (std::size_t j = 0; j < tool.parts.size(); ++j) {
                const auto x = posed_part(it->second.parts[i],it->second.pose), y = posed_part(tool.parts[j],tool.pose);
                if (face_gap_bound(x,y) > 0.) continue;
                if (const double gap = separation(x,y).distance; gap < 0.) dents[{i,j}] = gap;
            }
        }
        tools_.push_back(std::move(tool));
    }
}

void Rigid::react_on_hands(World& world, double dt) {
    auto* contact = world.find<Contact>();
    if (!contact) return;
    for (const auto& tool : tools_) {
        const auto slot = tool.id-TOOL_OBSTACLE;
        if (slot > RIGHT || (!any_nonzero(handImpulse_[slot]) && !blockedTool_[slot])) continue;
        auto& c = contact->hands_[slot];
        auto& h = world.hands().hand[slot];
        const auto k = coupling_of(world.scene().instrument(h.instrument));
        c.contact = c.tool = c.stop.loose = true;
        c.rigidReaction = (1./dt)*handImpulse_[slot];
        if (blockedTool_[slot]) {
            c.actual = tool.pose;
            c.movedMm = norm(c.actual.position-start_[slot].pose.position);
            c.offset = h.position-c.actual.position;
            auto turn = logarithm(qmul(h.quaternion,conjugate(c.actual.quaternion)));
            if (norm(c.offset)*k.stiffness > k.forceCap) {
                c.offset = (k.forceCap/k.stiffness)*unit(c.offset);
                h.position = c.actual.position+c.offset;
                c.limited = true;
            }
            if (norm(turn)*k.rotStiffness > k.torqueCap) {
                turn = (k.torqueCap/k.rotStiffness)*unit(turn);
                h.quaternion = unit(qmul(exponential(turn),c.actual.quaternion));
                c.limited = true;
            }
            c.offsetAngle = norm(turn);
            c.force = k.stiffness*c.offset;
            c.torque = k.rotStiffness*turn;
        } else {
            c.force = c.force-c.rigidReaction;
            c.torque = c.torque-(1./dt)*handMoment_[slot];
        }
        if (norm(c.force) > k.forceCap) { c.force = k.forceCap*unit(c.force); c.limited = true; }
        if (norm(c.torque) > k.torqueCap) { c.torque = k.torqueCap*unit(c.torque); c.limited = true; }
        auto& outcomes = world.pending().outcomes;
        for (auto it=outcomes.rbegin(); it!=outcomes.rend(); ++it) if (it->slot == slot_name(slot)) {
            if (it->status != "refused") {
                it->movedMm = c.movedMm;
                if (c.limited) { it->status = "partial"; it->reasonCode = CONTACT_FORCE_LIMIT; }
            }
            break;
        }
    }
}

// Cutting::edges can irreversibly remove material before the tool's
// final stiff sweep. Admit only the part of the command clear of rigid
// bodies. Project the relative travel onto each initial separating axis.
// The remaining drive is still available to move the body and load the
// hand spring, never to cut through an obstacle in this tick.
Pose Rigid::edge_limit(int slot, Pose command) const {
    if (revision_ < 8 || bodies_.empty()) return command;
    const auto& hand = world_.hands().hand[slot];
    if (!hand.inserted) return command;
    const auto from = world_.tool_pose(slot);
    const auto delta = command.position-from.position;
    const auto turn = logarithm(qmul(command.quaternion,conjugate(from.quaternion)));
    if (!any_nonzero(delta) && !any_nonzero(turn)) return command;
    const auto& shape = world_.tool_shape(slot);
    const auto parts = assembly(shape,from,hand.aperture(shape));
    const auto* grasp = world_.find<Grasp>();
    double fraction = 1.;
    for (const auto& [id,b] : bodies_) {
        if (grasp && (grasp->passes(slot,id) || std::count(grasp->leaving(slot).begin(),grasp->leaving(slot).end(),id))) continue;
        const auto& obstacle = b;
        for (const auto& p : parts) {
            const auto& c = p.capsule;
            const double reach = std::max(norm(c.a-from.position),norm(c.b-from.position))+c.radius;
            auto limit = [&](double gap, Vec3 normal) {
                const auto approach = -dot(normal,delta)+reach*norm(turn)+
                       (dot(normal,obstacle.velocity)+rotation_speed(obstacle))/world_.clock().rateHz;
                if (approach > 0.) fraction = std::min(fraction,clamp01((gap-skin)/approach));
            };
            if (b.plane) limit(dot(support(p,-1.*(*b.plane),0.)-b.pose.position,*b.plane),*b.plane);
            for (const auto& other : b.parts) {
                const auto g = separation(p,posed_part(other,b.pose));
                limit(g.distance,g.normal);
            }
        }
    }
    if (fraction >= 1.) return command;
    return {from.position+fraction*delta,unit(qmul(exponential(fraction*turn),from.quaternion))};
}

bool Rigid::admit_tools(World& world, double dt) {
    if (revision_ < 8 || bodySoftRevision_ == 2 || bodies_.empty() ||
        std::none_of(bodies_.begin(),bodies_.end(),[](const auto& i){ return dynamic(i.second); })) return false;
    // A stationary hand cannot be rolled back. Keep the ordinary family
    // order there so a fixation plate catches its purchase before gravity.
    bool swept = false;
    for (int slot : {LEFT, RIGHT}) {
        const auto& h = world.hands().hand[slot];
        const auto& start = start_[slot];
        if (!h.inserted || start.instrument != h.instrument) continue;
        const auto end = world.tool_pose(slot);
        swept |= any_nonzero(end.position-start.pose.position) ||
                 any_nonzero(logarithm(qmul(end.quaternion,conjugate(start.pose.quaternion))));
    }
    if (!swept) return false;
    if (auto* grasp = world.find<Grasp>()) grasp->prepare_carry(world,dt);
    after_hands(world,dt);
    advanced_ = true;
    return blockedTool_[0] || blockedTool_[1];
}

void Rigid::after_hands(World& world, double dt) {
    if (advanced_) return;
    std::set<std::uint32_t> pressed;           // what touched something in the last tick, below in the last substep
    for (const auto& j : impulses_) pressed.insert({j.a,j.b});
    impulses_.clear();
    deepest_ = 0.;
    stalls_ = 0;
    // Promotion may have let go between before_hands and this hook. Keep the
    // preceding completed interval available until all commands have run.
    if (revision_ >= 5) previous_ = start_;
    if (revision_ >= 5) for (const auto& o : world.pending().outcomes)
        if ((o.operation == "place" || o.operation == "exchange" || o.operation == "letGo") && o.status == "accepted")
            previous_[o.slot == "left" ? LEFT : RIGHT] = {};
    work_ = Work();
    tools_.clear();
    if (bodies_.empty()) return;
    if (bodySoftRevision_ == 2 && world.find<Soft>()) anatomy_.clear();
    tool_obstacles(world);
    auto* grid = world.find<MaterialGrid>();
    lumps_.clear();
    for (const auto& [id,b] : bodies_) if (dynamic(b) && lump(b)) lumps_.insert(id);
    bool active = false;
    for (auto& [id,b] : bodies_) {
        // An edit can take the support from under a sleeping fragment. Recheck on a cold cache
        // as well so restoring a snapshot between the edit and the next tick is equivalent.
        // S4: only an edit inside the body's anatomy box can change the verdict, which is a function of the pose and
        // the material there (established when the body fell asleep, or on a cold cache after a restore).
        if (b.asleep && b.gridSupport && grid) {
            const auto it = supportedAt_.find(id);
            bool check = it == supportedAt_.end();
            if (!check && it->second != grid->revision()) {
                const auto since = grid->changes_since(it->second);
                Index lo, hi;
                anatomy_box(b, 0., lo, hi);
                check = since.overflow || std::any_of(since.cells.begin(), since.cells.end(), [&](std::int64_t cell) {
                    const auto ijk = grid->index(cell);
                    for (int i = 0; i < 3; ++i) if (ijk[i] < lo[i] || ijk[i] > hi[i]) return false;
                    return true;
                });
                if (!check) it->second = grid->revision();
            }
            if (check) {
                if ((!lumps_.count(id) || walls()) && grid_supported(b, *grid)) supportedAt_[id] = grid->revision();
                else { b.asleep = false; b.quietSeconds = 0.; supportedAt_.erase(id); }
            }
        }
        if (b.asleep && b.softSupport) {
            // The tissue still carries the load. Wake if its new reaction
            // would move the body beyond the same quiet-motion bound.
            const double change = norm(world.gravity()+b.force*(1./b.mass))*1000. +
                                  norm(b.apply_inverse(b.torque))*1e6*b.radius;
            if (!loaded_.count(id) || .5*dt*dt*change > REST_TICK_MM) {
                b.asleep = false;
                b.quietSeconds = 0.;
            } else b.force = b.torque = {};
        }
        active |= b.motion != Motion::Static && !b.asleep;
    }
    if (active && walls()) stir();
    const auto audit = [&] {
        for (const auto& [id,p] : checks_) {
            const auto& b = body(id);
            Vec3 n;
            const auto local = rotate(conjugate(b.pose.quaternion),p-b.pose.position);
            softOverlap_ = std::max(softOverlap_,-surface_gap(b.parts,local,n));
        }
    };
    if (!active) { audit(); return; }
    for (auto& [id,b] : bodies_) if (b.motion == Motion::Kinematic) {
        const Pose p = b.target.value_or(b.pose);
        b.velocity = (1./dt)*(p.position-b.pose.position);
        b.set_omega((1./dt)*logarithm(qmul(p.quaternion, conjugate(b.pose.quaternion))));
    }
    for (auto& [id,j] : hinges_) {
        j.forceN = j.torqueNm = {};
        const auto& a = body(j.child);
        j.speed = j.parent ? dot(a.omega()-body(j.parent).omega(),rotate(body(j.parent).pose.quaternion,j.axis))
                           : dot(a.omega(),j.axis);
    }
    // REST (S4): the pose each awake body starts the tick from; a body that moved less than REST_TICK_MM over the tick
    // (centre plus the arc of its farthest point) while static obstacles pushed it is quiet, as is one at rest by speed.
    std::map<std::uint32_t, Pose> start;
    for (const auto& [id,b] : bodies_) if (dynamic(b) && !b.asleep) start.emplace(id, b.pose);
    frozen_.clear();
    const double h = dt/steps_;
    // A gripped body gets its whole kick before the grip acts: held still it has no velocity between substeps. So does a soft
    // piece that touched something in the substep before (for the first one: in the tick before). In flight it keeps the two halves.
    const auto held = [&](std::uint32_t id) {
        const auto it = drives_.lower_bound({id,LEFT});
        return it != drives_.end() && it->first.first == id;
    };
    pressed_.clear();
    const auto whole = [&](std::uint32_t id) { return held(id) || (lumps_.count(id) && pressed.count(id)); };
    const auto* grasp = world.find<Grasp>();
    const bool tireless = grasp && grasp->layered();
    std::map<std::uint32_t,Vec3> stood;   // where a loose piece last stopped a body in jaws
    for (std::uint32_t i = 0; i < steps_; ++i) {
        // A loose piece may hold up one that jaws draw along for a substep, not for the tick, while the hand goes on. It tries
        // again as long as it gains ground.
        // Grip revision 3: so may what it lies on. A plate lifted by one edge stood still on the other for the tick.
        if (tireless || std::any_of(frozen_.begin(), frozen_.end(), [&](auto id) { return !held(id); }))
            for (const auto& [key,g] : drives_) if (frozen_.count(key.first)) {
                const auto at = body(key.first).pose.position;
                const auto last = stood.find(key.first);
                if (last != stood.end() && norm(at-last->second) <= skin) continue;
                stood[key.first] = at;
                frozen_.erase(key.first);
            }
        // The first seated pad can push a loose object before the other pad reaches
        // it. A unilateral drive at the contact point pays for both translation and
        // rotation. The bed, gravity and the other solids still oppose the stroke.
        for (int slot : {LEFT,RIGHT}) {
            auto& pad = pads_[slot];
            if (!pad.body || frozen_.count(pad.body)) continue;
            auto& b = bodies_.at(pad.body);
            if (!dynamic(b)) continue;
            const auto p = b.pose.position + rotate(b.pose.quaternion,pad.local), n = pad.axis;
            const double v = std::min(STEER_MAX_SPEED_MM_PER_S,pad.travel/dt);
            const auto slip = p-pad.point;
            if (dot(n,slip) > v*i*h + skin || norm(slip-dot(n,slip)*n) > skin+v*h) continue;
            const double change = v-dot(n,speed(b,p));
            if (change <= 0.) continue;
            const Vec3 j = std::min(1000.*h*pad.limit, change/dot(n,response(b,p,n)))*n;
            apply(b,p,j);
            handImpulse_[slot] = handImpulse_[slot] - .001*j;
            handMoment_[slot] = handMoment_[slot] - .001*cross(p-world.tool_pose(slot).position,j);
            impulses_.push_back({b.id,TOOL_OBSTACLE+static_cast<std::uint32_t>(slot),p,.001*j,true});
        }
        for (auto& [id,b] : bodies_) if (!frozen_.count(id)) {
            if (!loaded_.count(id)) kick(b,world.gravity(),whole(id) ? h : .5*h);
            else if (!i) kick(b,world.gravity(),dt);
        }
        for (auto& [id,b] : bodies_) if (held(id)) pull(b,double(i)/steps_,double(i+1)/steps_,dt);
        if (!lumps_.empty()) press_pieces(h);
        constrain(.5*h,i == 0);
        collide(h);
        for (auto& [id,b] : bodies_) if (!frozen_.count(id) && !loaded_.count(id) && !whole(id)) kick(b,world.gravity(),.5*h);
        pressed.swap(pressed_);
        pressed_.clear();
        constrain(.5*h);
        collide(0.);
        for (auto& [id,b] : bodies_) if (held(id)) settle(b,dt,h);
    }
    if (walls()) come_to_rest(start,dt);
    for (auto& [id,b] : bodies_) {
        if (dynamic(b) && !b.asleep && !rests(b)) {
            bool stopped = norm(b.velocity)+norm(b.omega())*b.radius < 1e-6;
            if (!stopped && start.count(id)) {
                const auto& p0 = start.at(id);
                const double turn = 2.*std::acos(std::min(1., std::abs(dot4(p0.quaternion, b.pose.quaternion))));
                stopped = norm(b.pose.position-p0.position)+turn*b.radius <= REST_TICK_MM &&
                          (loaded_.count(id) || std::any_of(impulses_.begin(), impulses_.end(),
                                      [&,id=id](const auto& j) {
                                          return (j.a == id && j.external) || (lumps_.count(id) && (j.a == id || j.b == id)); }));
            }
            const bool supported = stopped && (loaded_.count(id) || std::any_of(impulses_.begin(), impulses_.end(),
                [id=id](const auto& j) { return j.a == id || j.b == id; }));
            b.quietSeconds = supported ? b.quietSeconds+dt : 0.;
            if (b.quietSeconds >= .05) {
                b.gridSupport = std::any_of(impulses_.begin(),impulses_.end(),
                    [id=id](const auto& j) { return j.a == id && !j.b; });
                supportedAt_.erase(id);
                // A body resting on the grid sleeps only within WAKE_BAND of it (the check a later edit repeats).
                if (b.gridSupport && grid && !grid_supported(b, *grid)) b.quietSeconds = 0.;
                else {
                    if (b.gridSupport && grid) supportedAt_[id] = grid->revision();
                    b.softSupport = loaded_.count(id);
                    b.asleep = true;
                    b.velocity = b.momentum = {};
                }
            }
        }
        b.force = b.torque = {};
        if (b.target) {
            const auto w = b.omega();
            b.pose = *b.target;
            b.set_omega(w);
            b.target.reset();
        }
    }
    // A piece clear of its bed meets it from then on like anything else.
    if (grid) for (const auto& [id,b] : bodies_) {
        const auto* bed = grid->bed(id);
        if (!bed || b.asleep) continue;
        if (!cells_touched(id,skin,bed).empty()) continue;
        grid->lay(id,{});
        anatomy_.erase(id);
    }
    if (revision_ >= 7) react_on_hands(world,dt);
    audit();
}

std::uint32_t Rigid::omitted_state(Writer& w) const {
    Rigid empty(world_);
    empty.revision_ = 4;
    empty.save(w);
    return empty.version();
}

std::string Rigid::legacy_start(std::uint32_t version) const {
    require(version >= 4 && version <= 7, "omitted rigid version");
    Rigid empty(world_);
    empty.revision_ = version;
    Writer w;
    empty.save(w);
    return w.take();
}

void Rigid::save(Writer& w) const {
    if (revision_ >= 8) w.u32(bodySoftRevision_);
    if (revision_ >= 5) for (const auto& p : previous_) {
        w.str(p.instrument); w.vec3(p.pose.position); w.quat(p.pose.quaternion);
    }
    w.u32(steps_);
    w.f64(deepest_);
    w.u64(impulses_.size());
    for (const auto& j : impulses_) {
        w.u32(j.a); w.u32(j.b); w.vec3(j.point); w.vec3(j.impulseNs); w.boolean(j.external);
    }
    w.u64(hinges_.size());
    for (const auto& [id,j] : hinges_) {
        w.u32(id); w.u32(j.child); w.u32(j.parent);
        w.vec3(j.anchor); w.vec3(j.pivot); w.vec3(j.axis); w.quat(j.initial);
        w.f64(j.lower); w.f64(j.upper); w.f64(j.frictionNm);
        w.f64(j.angle); w.f64(j.speed); w.f64(j.initialAlpha);
        w.vec3(j.forceN); w.vec3(j.torqueNm);
    }
    w.u64(bodies_.size());
    for (const auto& [id,b] : bodies_) {
        w.u32(id);
        if (revision_ >= 5) { w.str(b.instrument); w.f64(b.aperture); w.vec3(b.localCentre); }
        w.u8(static_cast<std::uint8_t>(b.motion));
        w.boolean(b.asleep);
        w.boolean(b.gridSupport);
        if (revision_ >= 6) w.boolean(b.softSupport);
        w.u64(b.cells.size());
        for (auto cell : b.cells) { w.i64(cell.cell); w.u64(cell.bits); }
        w.f64(b.quietSeconds);
        w.boolean(b.plane.has_value());
        if (b.plane) w.vec3(*b.plane);
        w.f64(b.mass); w.f64(b.restitution); w.f64(b.friction);
        for (auto row : b.inertia) w.vec3(row);
        w.vec3(b.pose.position); w.quat(b.pose.quaternion);
        w.vec3(b.velocity); w.vec3(b.momentum);
        w.vec3(b.force); w.vec3(b.torque);
        w.boolean(b.target.has_value());
        if (b.target) { w.vec3(b.target->position); w.quat(b.target->quaternion); }
        w.u64(b.parts.size());
        for (const auto& s : b.parts) {
            w.u8(static_cast<std::uint8_t>(s.kind));
            if (s.kind == SolidKind::Capsule || s.kind == SolidKind::Cylinder) {
                w.vec3(s.capsule.a); w.vec3(s.capsule.b); w.f64(s.capsule.radius);
            } else {
                w.vec3(s.box.centre); w.vec3(s.box.half);
                for (auto axis : s.box.axes) w.vec3(axis);
            }
        }
    }
}

void Rigid::load(Reader& r, std::uint32_t v) {
    require(v >= 4 && v <= 8, "archive version");
    bodySoftRevision_ = v >= 8 ? r.u32() : v >= 6 ? 2 : 1;
    require(bodySoftRevision_ >= 1 && bodySoftRevision_ <= 3, "bodySoftRevision");
    revision_ = v;
    previous_ = {};
    if (v >= 5) for (auto& p : previous_) {
        p.instrument = r.str(); p.pose = {r.vec3(), r.quat()}; check_pose(p.pose);
    }
    steps_ = r.u32();
    require(steps_ && steps_ <= 1000000, "archive steps");
    yielding_.reset();
    deepest_ = r.f64();
    impulses_.resize(r.count(57));
    for (auto& j : impulses_) j = {r.u32(),r.u32(),r.vec3(),r.vec3(),r.boolean()};
    hinges_.clear();
    for (auto n = r.count(212); n; --n) {
        const auto id = r.u32();
        Hinge j;
        j.child = r.u32(); j.parent = r.u32();
        j.anchor = r.vec3(); j.pivot = r.vec3(); j.axis = r.vec3(); j.initial = r.quat();
        j.lower = r.f64(); j.upper = r.f64(); j.frictionNm = r.f64();
        j.angle = r.f64(); j.speed = r.f64(); j.initialAlpha = r.f64();
        j.forceN = r.vec3(); j.torqueNm = r.vec3();
        require(id && j.lower <= j.angle && j.angle <= j.upper && j.frictionNm >= 0 &&
                std::abs(norm(j.axis)-1.) < 1e-10 && hinges_.emplace(id,j).second, "archived hinge");
    }
    bodies_.clear();
    anatomy_.clear();
    surfaces_.clear();
    supportedAt_.clear();
    const auto* grid = world_.find<MaterialGrid>();
    for (auto n = r.count(128); n; --n) {
        RigidBody b;
        b.id = r.u32();
        if (v >= 5) {
            b.instrument = r.str(); b.aperture = r.f64(); b.localCentre = r.vec3();
            require((b.instrument.empty() || world_.scene().instrument(b.instrument)) &&
                    std::isfinite(b.aperture) && finite(b.localCentre), "archive instrument");
        }
        b.motion = static_cast<Motion>(r.u8());
        b.asleep = r.boolean();
        b.gridSupport = r.boolean();
        if (v >= 6) b.softSupport = r.boolean();
        for (auto count = r.count(16); count; --count) {
            CellBits cell{r.i64(),r.u64()};
            require(grid && grid->valid(cell.cell) && grid->owner(cell.cell) == b.id && cell.bits &&
                    (b.cells.empty() || cell.cell > b.cells.back().cell), "archived ownership");
            b.cells.push_back(cell);
        }
        b.quietSeconds = r.f64();
        if (r.boolean()) b.plane = r.vec3();
        b.mass = r.f64(); b.restitution = r.f64(); b.friction = r.f64();
        for (auto& row : b.inertia) row = r.vec3();
        b.pose = {r.vec3(), r.quat()};
        b.velocity = r.vec3(); b.momentum = r.vec3();
        b.force = r.vec3(); b.torque = r.vec3();
        if (r.boolean()) b.target = Pose{r.vec3(), r.quat()};
        b.parts.resize(r.count(57));
        for (auto& s : b.parts) {
            s.kind = static_cast<SolidKind>(r.u8());
            if (s.kind == SolidKind::Capsule || s.kind == SolidKind::Cylinder) {
                s.capsule = {r.vec3(), r.vec3(), r.f64()};
            } else {
                s.box.centre = r.vec3(); s.box.half = r.vec3();
                for (auto& axis : s.box.axes) axis = r.vec3();
            }
        }
        validate(b);
        require(bodies_.emplace(b.id, std::move(b)).second, "duplicate archived id");
    }
    for (const auto& [id,j] : hinges_)
        require(j.child != j.parent && bodies_.count(j.child) && dynamic(body(j.child)) &&
                (!j.parent || bodies_.count(j.parent)), "archived hinge bodies");
}

void Rigid::publish(World& world, Publication& out, std::uint64_t rev, bool full) {
    if (bodies_.empty() && published_.empty()) return;
    std::vector<std::int64_t> keys, removed;
    std::vector<Row> rows;
    std::vector<std::int64_t> released, retired;
    std::vector<std::array<double,5>> tools;
    const auto& catalog = world.scene().instruments();
    for (const auto& [id,b] : bodies_) {
        if (!b.instrument.empty() && (full || !published_.count(id))) {
            const auto i = std::find_if(catalog.begin(),catalog.end(),
                [&name=b.instrument](const auto& t) { return t.id == name; });
            released.push_back(id);
            tools.push_back({double(i-catalog.begin()),b.aperture,b.localCentre.x,b.localCentre.y,b.localCentre.z});
            publishedTools_.insert(id);
        }
        const auto [p,q] = b.pose;
        const auto v = b.velocity, w = b.omega();
        Row row{p.x,p.y,p.z, q.x,q.y,q.z,q.w, v.x,v.y,v.z, w.x,w.y,w.z};
        if (full || !published_.count(id) || row != published_.at(id)) {
            keys.push_back(id);
            rows.push_back(row);
            published_[id] = row;
        }
    }
    for (const auto& [id,row] : published_) if (!bodies_.count(id)) removed.push_back(id);
    for (auto id : removed) {
        published_.erase(id);
        if (publishedTools_.erase(id)) retired.push_back(id);
    }
    if (full && (!released.empty() || !retired.empty()))
        out.replace("releasedInstrumentsV1",RowType::F64,5,released.data(),tools.data(),released.size(),rev);
    else {
        if (!released.empty())
            out.upsert("releasedInstrumentsV1",RowType::F64,5,released.data(),tools.data(),released.size(),rev);
        if (!retired.empty())
            out.erase("releasedInstrumentsV1",RowType::F64,5,retired.data(),retired.size(),rev);
    }
    if (full) out.replace("rigidBodies", RowType::F64, 13, keys.data(), rows.data(), keys.size(), rev);
    else {
        out.upsert("rigidBodies", RowType::F64, 13, keys.data(), rows.data(), keys.size(), rev);
        out.erase("rigidBodies", RowType::F64, 13, removed.data(), removed.size(), rev);
    }
}

}  // namespace resectionlab::physics
