#include "rigid.hpp"

namespace resectionlab::physics {
namespace {

void require(bool ok, const char* why) {
    if (!ok) throw std::invalid_argument(std::string("PHYSICS_RIGID_INVALID: ") + why);
}
bool finite(Vec3 v) { return std::isfinite(dot(v, v)); }
Quat conjugate(Quat q) { return {-q.x, -q.y, -q.z, q.w}; }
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

void advance(RigidBody& b, Vec3 gravity, double h) {
    if (b.motion == Motion::Static || b.asleep) return;
    auto& p = b.pose;
    if (b.motion == Motion::Kinematic) {
        const auto w = b.omega();
        p.position = p.position + h*b.velocity;
        p.quaternion = unit(qmul(exponential(h*w), p.quaternion));
        b.set_omega(w);
        return;
    }
    const Vec3 a = 1000.*(gravity + (1./b.mass)*b.force);
    p.position = p.position + h*(b.velocity + (.5*h)*a);
    b.velocity = b.velocity + h*a;
    const auto dL = (1e6*h)*b.torque;
    p.quaternion = spin(p.quaternion, b.momentum + .5*dL, b.inverse, h);
    b.momentum = b.momentum + dL;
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
    b.inverse = invert(b.inertia);
    for (const auto& s : b.parts) {
        if (s.kind == SolidKind::Capsule) {
            const auto& c = s.capsule;
            require(finite(c.a) && finite(c.b) && c.radius > 0 && std::isfinite(c.radius), "capsule");
        } else {
            const auto& box = s.box;
            require(s.kind == SolidKind::Box && finite(box.centre) && finite(box.half) &&
                    box.half.x >= 0 && box.half.y >= 0 && box.half.z >= 0, "box");
            for (int j = 0; j < 3; ++j)
                for (int k = 0; k <= j; ++k)
                    require(std::abs(dot(box.axes[j], box.axes[k]) - (j == k)) < 1e-8, "box axes");
        }
    }
}

}  // namespace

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

Rigid::Rigid(World& world) : world_(world) {
    steps_ = static_cast<std::uint32_t>(std::clamp(std::ceil(1000./world.clock().rateHz), 1., 1000000.));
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

void Rigid::remove(std::uint32_t id) { require(bodies_.erase(id), "unknown body"); }

void Rigid::load_body(std::uint32_t id, Vec3 force, Vec3 torque) {
    auto& b = bodies_.at(id);
    require(b.motion == Motion::Dynamic && finite(force) && finite(torque), "load");
    b.force = b.force + force;
    b.torque = b.torque + torque;
    b.asleep = false;
}

void Rigid::target(std::uint32_t id, Pose p) {
    auto& b = bodies_.at(id);
    require(b.motion == Motion::Kinematic, "target requires kinematic body");
    check_pose(p);
    p.quaternion = unit(p.quaternion);
    b.target = p;
}

void Rigid::after_hands(World& world, double dt) {
    if (bodies_.empty()) return;
    for (auto& [id,b] : bodies_) if (b.motion == Motion::Kinematic) {
        const Pose p = b.target.value_or(b.pose);
        b.velocity = (1./dt)*(p.position-b.pose.position);
        b.set_omega((1./dt)*logarithm(qmul(p.quaternion, conjugate(b.pose.quaternion))));
    }
    for (std::uint32_t i = 0; i < steps_; ++i)
        for (auto& [id,b] : bodies_) advance(b, world.gravity(), dt/steps_);
    for (auto& [id,b] : bodies_) {
        b.force = b.torque = {};
        if (b.target) {
            const auto w = b.omega();
            b.pose = *b.target;
            b.set_omega(w);
            b.target.reset();
        }
    }
}

void Rigid::save(Writer& w) const {
    w.u32(steps_);
    w.u64(bodies_.size());
    for (const auto& [id,b] : bodies_) {
        w.u32(id);
        w.u8(static_cast<std::uint8_t>(b.motion));
        w.boolean(b.asleep);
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
            if (s.kind == SolidKind::Capsule) {
                w.vec3(s.capsule.a); w.vec3(s.capsule.b); w.f64(s.capsule.radius);
            } else {
                w.vec3(s.box.centre); w.vec3(s.box.half);
                for (auto axis : s.box.axes) w.vec3(axis);
            }
        }
    }
}

void Rigid::load(Reader& r, std::uint32_t v) {
    require(v == version(), "archive version");
    steps_ = r.u32();
    require(steps_ && steps_ <= 1000000, "archive steps");
    bodies_.clear();
    for (auto n = r.count(128); n; --n) {
        RigidBody b;
        b.id = r.u32();
        b.motion = static_cast<Motion>(r.u8());
        b.asleep = r.boolean();
        b.mass = r.f64(); b.restitution = r.f64(); b.friction = r.f64();
        for (auto& row : b.inertia) row = r.vec3();
        b.pose = {r.vec3(), r.quat()};
        b.velocity = r.vec3(); b.momentum = r.vec3();
        b.force = r.vec3(); b.torque = r.vec3();
        if (r.boolean()) b.target = Pose{r.vec3(), r.quat()};
        b.parts.resize(r.count(57));
        for (auto& s : b.parts) {
            s.kind = static_cast<SolidKind>(r.u8());
            if (s.kind == SolidKind::Capsule) {
                s.capsule = {r.vec3(), r.vec3(), r.f64()};
            } else {
                s.box.centre = r.vec3(); s.box.half = r.vec3();
                for (auto& axis : s.box.axes) axis = r.vec3();
            }
        }
        validate(b);
        require(bodies_.emplace(b.id, std::move(b)).second, "duplicate archived id");
    }
}

void Rigid::publish(World&, Publication& out, std::uint64_t rev, bool full) {
    if (bodies_.empty() && published_.empty()) return;
    std::vector<std::int64_t> keys, removed;
    std::vector<Row> rows;
    for (const auto& [id,b] : bodies_) {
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
    for (auto id : removed) published_.erase(id);
    if (full) out.replace("rigidBodies", RowType::F64, 13, keys.data(), rows.data(), keys.size(), rev);
    else {
        out.upsert("rigidBodies", RowType::F64, 13, keys.data(), rows.data(), keys.size(), rev);
        out.erase("rigidBodies", RowType::F64, 13, removed.data(), removed.size(), rev);
    }
}

}  // namespace resectionlab::physics
