#include "tools.hpp"

#include <limits>
#include <stdexcept>

#include "grid.hpp"

namespace resectionlab::physics {
namespace {

using F = ToolFlag;
constexpr const char* roles[] = {"working", "shaft"};
constexpr const char* flags[] = {"blunt", "sharpEdge", "rotaryCutter", "electrode", "jaw", "suction", "irrigation"};
constexpr struct { const char* name; ToolFlag flag; } forms[] = {
    {"shaft", F::Blunt}, {"chuck", F::Blunt}, {"fluted-burr", F::RotaryCutter}, {"side-cutter", F::RotaryCutter},
    {"guard-post", F::Blunt}, {"guard-foot", F::Blunt}, {"blade-heel", F::SharpEdge}, {"blade-point", F::SharpEdge},
    {"aspiration-lumen", F::Suction}, {"flat-annular-tip", F::Suction}, {"suction-lumen", F::Suction},
    {"irrigation-nozzle", F::Irrigation}, {"pivot", F::Blunt}, {"scissor-edge", F::SharpEdge},
    {"blunt-toe", F::Blunt}, {"paddle-strip", F::Blunt}, {"blunt-hook", F::Blunt}, {"probe-tip", F::Blunt},
    {"driver-bit", F::Blunt}, {"insulated-arm", F::Blunt}, {"electrode", F::Electrode}, {"forceps-arm", F::Blunt},
    {"serrated-jaw", F::Jaw}, {"gripping-cup", F::Jaw}, {"fine-jaw", F::Jaw}, {"clip-seat", F::Jaw},
    {"dressing-jaw", F::Jaw}, {"needle-jaw", F::Jaw}, {"proximal-shank", F::Blunt}, {"lever-arm", F::Blunt},
    {"finger-loop", F::Blunt}, {"spring-grip", F::Blunt}, {"angled-neck", F::Blunt}, {"valve-grip", F::Blunt},
    {"motor-handpiece", F::Blunt}, {"ultrasonic-handpiece", F::Blunt}, {"flat-handle", F::Blunt},
    {"pencil-grip", F::Blunt}, {"driver-grip", F::Blunt}
};
static_assert(std::size(forms) == static_cast<unsigned>(Form::Count));

[[noreturn]] void invalid(const std::string& why) { throw std::invalid_argument("PHYSICS_SCENE_INVALID: tool " + why); }
bool finite(Vec3 v) { return std::isfinite(v.x) && std::isfinite(v.y) && std::isfinite(v.z); }

double point_segment(Vec3 p, Vec3 a, Vec3 d) {
    const double dd = dot(d, d);
    const double t = dd ? std::clamp(dot(p - a, d) / dd, 0., 1.) : 0.;
    return norm(p - a - t * d);
}

double segment_distance(const Capsule& a, const Capsule& b) {
    const Vec3 u = a.b - a.a, v = b.b - b.a, w = b.a - a.a, n = cross(u, v);
    const double nn = dot(n, n);
    if (nn > 0.) {
        const double s = dot(cross(w, v), n), t = dot(cross(w, u), n);
        if (s >= 0. && s <= nn && t >= 0. && t <= nn) return std::abs(dot(w, n)) / std::sqrt(nn);
    }
    // Boundary minima include parallel segments and zero-length centre lines (e.g. the burr).
    return std::min({point_segment(a.a, b.a, v), point_segment(a.b, b.a, v),
                     point_segment(b.a, a.a, u), point_segment(b.b, a.a, u)});
}

}  // namespace

Role tool_role(const std::string& name) {
    for (unsigned i = 0; i < std::size(roles); ++i) if (name == roles[i]) return Role(i);
    invalid("role " + name);
}
Form tool_form(const std::string& name) {
    for (unsigned i = 0; i < std::size(forms); ++i) if (name == forms[i].name) return Form(i);
    invalid("form " + name);
}
const char* role_name(Role role) { return roles[static_cast<unsigned>(role)]; }
const char* form_name(Form form) { return forms[static_cast<unsigned>(form)].name; }
ToolFlag tool_flag(Form form) { return forms[static_cast<unsigned>(form)].flag; }
const char* flag_name(ToolFlag flag) { return flags[static_cast<unsigned>(flag)]; }

void ToolShape::validate() const {
    if (distalCount > parts.size()) invalid("distal count");
    if (!(0. <= minAperture && minAperture <= defaultAperture && defaultAperture <= maxAperture &&
          std::isfinite(maxAperture))) invalid("aperture");
    for (const auto& p : parts)
        if (!finite(p.a0) || !finite(p.a1) || !finite(p.b0) || !finite(p.b1) ||
            !(p.radius > 0.) || !std::isfinite(p.radius) || p.role > Role::Shaft || p.form >= Form::Count)
            invalid("part");
    for (const auto& t : {flatTube, suctionMouth})
        if (t && !(finite(t->start) && finite(t->end) && t->length() > 0. && std::isfinite(t->length()) &&
                   t->innerRadius > 0. && t->innerRadius < t->outerRadius && std::isfinite(t->outerRadius)))
            invalid("tube");
}

void ToolShape::save(Writer& w) const {
    const auto mark = w.begin("toolShape", 1);
    w.str(instrument); w.str(profileId);
    w.f64(minAperture); w.f64(maxAperture); w.f64(defaultAperture);
    w.u64(distalCount); w.u64(parts.size());
    for (const auto& p : parts) {
        w.vec3(p.a0); w.vec3(p.a1); w.vec3(p.b0); w.vec3(p.b1); w.f64(p.radius);
        w.str(role_name(p.role)); w.str(form_name(p.form)); w.str(flag_name(tool_flag(p.form)));
    }
    for (const auto& t : {flatTube, suctionMouth}) {
        w.boolean(t.has_value());
        if (t) {
            w.vec3(t->start); w.vec3(t->end); w.f64(t->innerRadius); w.f64(t->outerRadius); w.boolean(t->openBore);
        }
    }
    w.end(mark);
}

std::vector<Capsule> posed(const ToolShape& shape, const Pose& pose, double aperture) {
    const auto q = unit(pose.quaternion);
    std::vector<Capsule> out;
    out.reserve(shape.parts.size());
    for (const auto& p : shape.parts)
        out.push_back({pose.position + rotate(q, p.a0 + aperture * p.a1),
                       pose.position + rotate(q, p.b0 + aperture * p.b1), p.radius});
    return out;
}

Capsule punch_throat(const ToolShape& shape, const Pose& pose, double opening) {
    const ToolPart *ram = nullptr, *shoe = nullptr;
    for (const auto& part : shape.parts) {
        if (part.form == Form::BluntToe) ram = &part;
        if (part.form == Form::GuardFoot) shoe = &part;
    }
    if (!ram || !shoe || !(opening > 0.) || opening > shape.maxAperture ||
        any_nonzero(shoe->b1) || any_nonzero(ram->a1) || std::abs(norm(ram->b1) - 1.) > 1e-9)
        invalid("punch assembly");
    const auto edge = ram->b0 - ram->radius * ram->b1;
    if (norm(edge - (shoe->b0 + shoe->radius * ram->b1)) > 1e-9 || shoe->radius < ram->radius)
        invalid("punch faces");
    const auto q = unit(pose.quaternion);
    return {pose.position + rotate(q, edge + opening * ram->b1),
            pose.position + rotate(q, edge), ram->radius};
}

Tube posed(const Tube& t, const Pose& pose) {
    const auto q = unit(pose.quaternion);
    return {pose.position + rotate(q, t.start), pose.position + rotate(q, t.end), t.innerRadius, t.outerRadius, t.openBore};
}

std::vector<Capsule> swept(const ToolShape& shape, const Pose& start, const Pose& end, double prior, double aperture) {
    const auto a = unit(start.quaternion);
    auto b = unit(end.quaternion);
    // Shortest-arc slerp at 1/2. The chord length is 2*sin(angle/4), accurate even for tiny rotations.
    const double d = dot(a, b);
    if (d < 0.) b = -b;
    if (d == 0.) {
        // At exactly pi, SciPy Slerp canonicalises the relative rotation's first nonzero axis component.
        const auto r = qmul({-a.x, -a.y, -a.z, a.w}, b);
        if ((r.x != 0. ? r.x : r.y != 0. ? r.y : r.z) < 0.) b = -b;
    }
    const double chord = norm(Quat{a.x - b.x, a.y - b.y, a.z - b.z, a.w - b.w});
    const Pose mid{.5 * (start.position + end.position), {a.x + b.x, a.y + b.y, a.z + b.z, a.w + b.w}};
    const double x = .5 * (prior + aperture), translation = .5 * norm(end.position - start.position);
    auto out = posed(shape, mid, x);
    for (std::size_t i = 0; i < out.size(); ++i) {
        const auto& p = shape.parts[i];
        const double reach = std::max(norm(p.a0 + x * p.a1), norm(p.b0 + x * p.b1));
        const double travel = std::max(norm(p.a1), norm(p.b1)) * std::abs(aperture - prior);
        // The distal-only revision used a shared 42 mm reach and quarter-opening inflation on moving parts.
        if (shape.distalCount == shape.parts.size())
            out[i].radius += translation + 42. * chord + (travel ? .25 * std::abs(aperture - prior) : 0.);
        else
            out[i].radius += translation + reach * chord + .5 * travel;
    }
    return out;
}

double tool_distance(const std::vector<Capsule>& left, const std::vector<Capsule>& right) {
    double gap = std::numeric_limits<double>::infinity();
    for (const auto& a : left)
        for (const auto& b : right) gap = std::min(gap, segment_distance(a, b) - a.radius - b.radius);
    return gap;
}

void ToolRows::assign(const ToolShape& shape, const std::vector<Capsule>& parts, std::size_t count) {
    capsules.resize(count);
    codes.resize(count);
    for (std::size_t i = 0; i < count; ++i) {
        const auto& c = parts.at(i);
        const auto& p = shape.parts.at(i);
        capsules[i] = {c.a.x, c.a.y, c.a.z, c.b.x, c.b.y, c.b.z, c.radius};
        codes[i] = {std::uint8_t(p.role), std::uint8_t(p.form)};
    }
}

}  // namespace resectionlab::physics
