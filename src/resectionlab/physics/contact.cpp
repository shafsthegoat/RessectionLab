#include "contact.hpp"

#include <algorithm>
#include <chrono>
#include <cmath>
#include <limits>
#include <stdexcept>
#include <tuple>

#include "cutting.hpp"
#include "grasp.hpp"
#include "pool.hpp"
#include "soft.hpp"
#include "rigid.hpp"
#include "stay.hpp"
#include "tools.hpp"

namespace resectionlab::physics {

namespace {

constexpr double INF = std::numeric_limits<double>::infinity();
constexpr double SWEEP_CHUNK_MM = 1.;   // travel of the farthest tool point per gathered chunk of the sweep
constexpr double CULL_EPS_MM = 1e-6;    // S7: roundoff allowance of the sweep's exact culling bound
constexpr double FACE_MM = .3;   // half the width of the face a bone surface sample stands for (its lattice leaves gaps of .18)
// Sub-sample bit masks (s = (a*4 + b)*4 + c): b == 0, b == 3, c == 0, c == 3.
constexpr std::uint64_t B0 = 0x000F000F000F000Full, B3 = B0 << 12;
constexpr std::uint64_t C0 = 0x1111111111111111ull, C3 = C0 << 3;

double now_ms() {
    return std::chrono::duration<double, std::milli>(std::chrono::steady_clock::now().time_since_epoch()).count();
}

[[noreturn]] void invalid(const std::string& what) { throw std::invalid_argument("PHYSICS_CONTACT_INVALID: " + what); }

Vec3 perpendicular(Vec3 d) {
    const Vec3 axis = std::fabs(d.x) < .9 ? Vec3{1., 0., 0.} : Vec3{0., 1., 0.};
    const Vec3 p = cross(d, axis);
    const double n = norm(p);
    return n > 0. ? p * (1. / n) : Vec3{0., 0., 1.};
}

double point_segment(Vec3 p, Vec3 a, Vec3 d) {
    const double dd = dot(d, d);
    const double t = dd > 0. ? std::clamp(dot(p - a, d) / dd, 0., 1.) : 0.;
    return norm(p - a - t * d);
}

double segment_distance(Vec3 a0, Vec3 a1, Vec3 b0, Vec3 b1) {
    const Vec3 u = a1 - a0, v = b1 - b0, w = b0 - a0, n = cross(u, v);
    const double nn = dot(n, n);
    if (nn > 0.) {
        const double s = dot(cross(w, v), n), t = dot(cross(w, u), n);
        if (s >= 0. && s <= nn && t >= 0. && t <= nn) return std::abs(dot(w, n)) / std::sqrt(nn);
    }
    return std::min({point_segment(a0, b0, v), point_segment(a1, b0, v), point_segment(b0, a0, u),
                     point_segment(b1, a0, u)});
}

// The stop's force is given for a tool that moved less than this in the tick, its tissue's push steady to this (Contact::after_families).
constexpr double STOP_STILL_MM = 1e-3, STOP_STEADY_N = 5e-3;

// Whether tool solid ``a`` meets ``b`` at the instrument's tip rather than along its shaft.
bool at_tip(const ToolSolid& a, const ToolSolid& b, const Pose& tool) {
    const Vec3 axis = rotate(tool.quaternion, Vec3{0., 0., 1.});
    Vec3 tip = a.a, top = a.b;
    double dn = dot(tool.position - tip, axis), df = dot(tool.position - top, axis);
    if (dn > df) { std::swap(tip, top); std::swap(dn, df); }
    if (dn > STOP_TIP_MM || df <= STOP_TIP_MM) return df <= STOP_TIP_MM;
    const Vec3 cut = tip + (top - tip) * ((STOP_TIP_MM - dn) / (df - dn));
    return segment_distance(tip, cut, b.a, b.b) <= segment_distance(tip, top, b.a, b.b) + 1e-6;
}

// Closest point on the *other* axis for a named tool contact. Only the
// report uses it. Segment distance and the admission test stay unchanged.
Vec3 other_axis(const ToolSolid& a, const ToolSolid& b) {
    const Vec3 u = a.b - a.a, v = b.b - b.a, w = b.a - a.a, n = cross(u, v);
    const double nn = dot(n, n), s = dot(cross(w, v), n), t = dot(cross(w, u), n);
    if (nn > 0. && s >= 0. && s <= nn && t >= 0. && t <= nn) return b.a + v * (t / nn);
    Vec3 nearest;
    double best = std::numeric_limits<double>::infinity();
    const auto compare = [&](Vec3 p, Vec3 q, Vec3 d, bool from_a) {
        const auto end = q + d * (dot(d,d) > 0. ? std::clamp(dot(p-q,d) / dot(d,d), 0., 1.) : 0.);
        const auto gap = norm(p - end);
        if (gap < best) { best = gap; nearest = from_a ? end : p; }
    };
    compare(a.a, b.a, v, true); compare(a.b, b.a, v, true);
    compare(b.a, a.a, u, false); compare(b.b, a.a, u, false);
    return nearest;
}

// The unit direction from the nearest solid of ``other`` to ``solids`` (zero where the axes meet).
Vec3 tool_normal(const std::vector<ToolSolid>& solids, const std::vector<ToolSolid>& other) {
    double gap = std::numeric_limits<double>::infinity();
    Vec3 apart;
    for (const auto& a : solids)
        for (const auto& b : other) {
            const Vec3 u = a.b - a.a, v = b.b - b.a, w = b.a - a.a, n = cross(u, v);
            const double nn = dot(n, n), s = dot(cross(w, v), n), t = dot(cross(w, u), n);
            Vec3 d;
            if (nn > 0. && s >= 0. && s <= nn && t >= 0. && t <= nn) d = n * (-dot(w, n) / nn);
            else {
                double best = std::numeric_limits<double>::infinity();
                const auto from = [&](Vec3 p, Vec3 q, Vec3 axis, double sign) {
                    const double l = dot(axis, axis), f = l > 0. ? std::clamp(dot(p - q, axis) / l, 0., 1.) : 0.;
                    const Vec3 e = p - (q + axis * f);
                    if (norm(e) < best) { best = norm(e); d = e * sign; }
                };
                from(a.a, b.a, v, 1.); from(a.b, b.a, v, 1.); from(b.a, a.a, u, -1.); from(b.b, a.a, u, -1.);
            }
            const double g = norm(d) - a.radius - b.radius;
            if (g < gap) { gap = g; apart = d; }
        }
    return norm(apart) > 1e-9 ? unit(apart) : Vec3{};
}

double angle_between(Quat a, Quat b) {
    const double d = std::fabs(dot(unit(a), unit(b)));
    return 2. * std::acos(std::min(1., d));
}

// The sine of the half turn is the magnitude of the vector part of
// a * conjugate(b). Group antisymmetric pairs so equal rotations give
// zero even when dot(unit(q),unit(q)) rounds below one.
double lean_angle(Quat a, Quat b) {
    const Vec3 u{a.x, a.y, a.z}, v{b.x, b.y, b.z};
    return 2. * std::atan2(norm((u * b.w - v * a.w) - cross(u, v)), std::abs(dot(a, b)));
}

bool same(const Pose& a, const Pose& b) {
    return a.position.x == b.position.x && a.position.y == b.position.y && a.position.z == b.position.z &&
           a.quaternion.x == b.quaternion.x && a.quaternion.y == b.quaternion.y && a.quaternion.z == b.quaternion.z &&
           a.quaternion.w == b.quaternion.w;
}

double number(const NumericMap& map, const char* key, double fallback) {
    for (const auto& [k, v] : map)
        if (k == key) return v;
    return fallback;
}

// The bounding capsule of a solid (a tube's: its axis and outer radius).
struct Cover {
    Vec3 a, b;
    double radius;
};

double reach_of(const std::vector<ToolSolid>& solids, Vec3 origin) {
    double reach = 0.;
    for (const auto& s : solids)
        reach = std::max({reach, norm(s.a - origin) + s.radius, norm(s.b - origin) + s.radius});
    return reach;
}

// The instruments left in the field, as obstacles.
std::vector<ToolSolid> parked_solids(const Scene& scene, const Grasp* grasp) {
    std::vector<ToolSolid> out;
    if (grasp) for (const auto& p : grasp->placed()) if (!p.attached)
        for (auto s : tool_solids(scene.instrument(p.instrument)->shape, p.pose, p.aperture)) { s.placed = true; out.push_back(s); }
    return out;
}

double min_radius(const std::vector<ToolSolid>& solids) {
    double r = INF;
    for (const auto& s : solids) r = std::min(r, s.inner > 0. ? std::min(s.radius - s.inner, s.radius) : s.radius);
    return r;
}

void write_pose(Writer& w, const Pose& p) {
    w.vec3(p.position);
    w.quat(p.quaternion);
}
Pose read_pose(Reader& r) {
    Pose p;
    p.position = r.vec3();
    p.quaternion = r.quat();
    return p;
}

}  // namespace

Coupling coupling_of(const InstrumentEntry* entry) {
    Coupling c;
    if (!entry) return c;
    c.stiffness = number(entry->numbers, "couplingStiffnessNPerMm", c.stiffness);
    c.forceCap = number(entry->numbers, "couplingForceCapN", c.forceCap);
    c.rotStiffness = number(entry->numbers, "couplingRotationalStiffnessNmmPerRad", c.rotStiffness);
    c.torqueCap = number(entry->numbers, "couplingTorqueCapNmm", c.torqueCap);
    if (!(c.stiffness > 0.) || !(c.forceCap >= 0.) || !(c.rotStiffness > 0.) || !(c.torqueCap >= 0.) ||
        !std::isfinite(c.stiffness + c.forceCap + c.rotStiffness + c.torqueCap))
        invalid("coupling of " + entry->id);
    return c;
}

// --- solids ---------------------------------------------------------------------------------------------------------
namespace {
// Only the working pose is shared across samples. A swept test constructs
// intermediate poses, so it still computes its own axis at each station.
struct SolidAxis {
    Vec3 d, unit;
    double dd, length;

    explicit SolidAxis(const ToolSolid& s) : d(s.b - s.a), dd(dot(d, d)), length(norm(d)) {
        if (s.tube) unit = d * (1. / length);
    }
};

inline double clearance_at(const ToolSolid& s, Vec3 p, Vec3* normal, const SolidAxis* axis) {
    if (!s.tube) {
        const Vec3 d = axis ? axis->d : s.b - s.a;
        const double dd = axis ? axis->dd : dot(d, d);
        const double t = dd > 0. ? std::clamp(dot(p - s.a, d) / dd, 0., 1.) : 0.;
        const Vec3 v = p - (s.a + t * d);
        const double dist = norm(v);
        if (normal) *normal = dist > 1e-12 ? v * (1. / dist) : (dd > 0. ? perpendicular(d * (1. / std::sqrt(dd))) : Vec3{0., 0., 1.});
        return dist - s.radius;
    }
    const Vec3 d = axis ? axis->d : s.b - s.a;
    const double L = axis ? axis->length : norm(d);
    const Vec3 u = axis ? axis->unit : d * (1. / L);
    const Vec3 w = p - s.a;
    const double t = dot(w, u);
    const Vec3 radial = w - t * u;
    const double rho = norm(radial);
    const Vec3 er = rho > 1e-12 ? radial * (1. / rho) : perpendicular(u);
    // Radial distance outside the wall (outer face, or the bore's face when open).
    double dx = rho - s.radius;
    Vec3 nx = er;
    if (s.inner > 0. && s.inner - rho > dx) {
        dx = s.inner - rho;
        nx = -1. * er;
    }
    const double below = -t, beyond = t - L;
    const double dy = std::max(below, beyond);
    const Vec3 ny = beyond >= below ? u : -1. * u;
    double out;
    Vec3 n;
    if (dx > 0. && dy > 0.) {
        out = std::hypot(dx, dy);
        n = (dx * nx + dy * ny) * (1. / out);
    } else if (dx > 0.) {
        out = dx;
        n = nx;
    } else if (dy > 0.) {
        out = dy;
        n = ny;
    } else {
        out = std::max(dx, dy);
        n = dx > dy ? nx : ny;
    }
    if (normal) *normal = n;
    return out;
}

}  // namespace

double clearance(const ToolSolid& s, Vec3 p, Vec3* normal) {
    return clearance_at(s, p, normal, nullptr);
}

std::vector<ToolSolid> tool_solids(const ToolShape& shape, const Pose& pose, double aperture) {
    std::vector<ToolSolid> out;
    const bool exact = shape.flatTube || shape.suctionMouth;
    const auto capsules = posed(shape, pose, aperture);
    for (std::size_t i = 0; i < capsules.size(); ++i) {
        // An exact tube is the working end's geometry: it replaces the working parts' capsule cover.
        if (exact && shape.parts[i].role == Role::Working) continue;
        out.push_back({false, capsules[i].a, capsules[i].b, capsules[i].radius, 0.});
        if (shape.splits() && tool_flag(shape.parts[i].form) == ToolFlag::SharpEdge) {
            out.back().flat = unit(rotate(unit(pose.quaternion), {0., 1., 0.}));
            out.back().edge = shape.splitEdgeMm;
            out.back().slope = shape.splitSlope;
        }
    }
    for (const auto& tube : {shape.flatTube, shape.suctionMouth}) {
        if (!tube) continue;
        // The lumen of an open bore is closed for contact: without aspiration (a later unit) tissue does not enter it,
        // and a sub-sample surface slips around a wall thinner than its spacing.
        const auto t = posed(*tube, pose);
        out.push_back({true, t.start, t.end, t.outerRadius, 0.});
    }
    return out;
}

Lip lip_of(const MaterialGrid& grid, std::int64_t cell, int sub, Vec3 rest, Vec3 flat, double side) {
    std::array<MaterialGrid::Face, 6> cuts;
    Lip out;
    double best = .6;   // ASSUMED: a cut within 53 degrees of the blade's plane is the blade's own
    for (int i = 0, n = grid.cut_faces(cell, sub, cuts); i < n; ++i) {
        const double c = dot(cuts[i].normal, flat);
        // Between two cuts a sample belongs to the one on whose side it stands now.
        const double weight = std::fabs(c) + (c * side >= 0. ? 1. : 0.);
        if (std::fabs(c) < .6 || weight <= best) continue;
        best = weight;
        out = {flat * (c < 0. ? -1. : 1.), dot(rest - cuts[i].at, cuts[i].normal), true, cuts[i].face};
    }
    if (out.edge) return out;
    // Nothing stood on the other side to part it from: a wall of an opening.
    const auto& af = grid.source().affine();
    int axis = 0;
    double most = -1., along = 0.;
    for (int a = 0; a < 3; ++a) {
        const double c = dot(unit(Vec3{af[a], af[4 + a], af[8 + a]}), flat);
        if (std::fabs(c) > most) { most = std::fabs(c); axis = a; along = c; }
    }
    std::int64_t other;
    int there;
    const double to = side < 0. ? 1. : -1.;   // from the sample to the sheet
    if (!grid.next(cell, sub, axis, along * to < 0. ? -1 : 1, &other, &there) || !(grid.mask(other) >> there & 1u) || grid.owner(other))
        out.normal = flat * (side < 0. ? -1. : 1.);
    return out;
}

double sheet_clearance(const ToolSolid& s, Vec3 p, const Lip& lip, double pitch, double slack, Vec3* normal) {
    const Vec3 d = s.b - s.a;
    const double dd = dot(d, d), t = dd > 0. ? std::clamp(dot(p - s.a, d) / dd, 0., 1.) : 0.;
    const Vec3 v = p - (s.a + t * d);
    const double off = dot(v, s.flat);
    const Vec3 in = v - off * s.flat;
    const double reach = norm(in), ahead = reach - s.radius;
    const Vec3 out = reach > 1e-12 ? in * (1. / reach) : perpendicular(s.flat);
    const double half = s.edge + s.slope * std::max(0., -ahead);
    if (lip.normal.x != 0. || lip.normal.y != 0. || lip.normal.z != 0.) {
        if (normal) *normal = lip.normal;
        if (ahead >= 0.) return std::numeric_limits<double>::infinity();
        return dot(v, lip.normal) - lip.rest - (lip.whole ? 0. : half) + slack;
    }
    // Whole tissue in front of the edge. A sheet thinner than the lattice may not slip between two columns of it.
    const double across = std::fabs(off) - std::max(half, .55 * pitch);
    if (across >= 0. || ahead >= 0.) {
        const double a = std::max(0., across), b = std::max(0., ahead), c = std::hypot(a, b);
        if (normal) *normal = c > 1e-12 ? (b / c) * out + (a / c * (off < 0. ? -1. : 1.)) * s.flat : out;
        return c;
    }
    if (normal) *normal = out;   // it stands on the edge
    return ahead;
}

// --- state ----------------------------------------------------------------------------------------------------------
void HandContact::save(Writer& w) const {
    w.boolean(tracking);
    w.str(instrument);
    write_pose(w, actual);
    w.vec3(softForce);
    w.vec3(softTorque);
    w.f64(stiffnessEstimate);
    w.f64(lastPush);
    w.vec3(lastPosition);
    w.boolean(lastPushValid);
    w.u64(movedTick);
    w.vec3(force);
    w.vec3(torque);
    w.vec3(offset);
    w.f64(offsetAngle);
    w.u8(static_cast<std::uint8_t>(contact | limited << 1 | stiff << 2 | soft << 3 | tool << 4 | budgetHit << 5));
    w.u32(classes);
    w.f64(deepestStiffMm);
    w.u32(static_cast<std::uint32_t>(rows));
    w.u32(static_cast<std::uint32_t>(mergedRows));
    w.f64(movedMm);
}

void HandContact::load(Reader& r) {
    tracking = r.boolean();
    instrument = r.str();
    actual = read_pose(r);
    softForce = r.vec3();
    softTorque = r.vec3();
    stiffnessEstimate = r.f64();
    lastPush = r.f64();
    lastPosition = r.vec3();
    lastPushValid = r.boolean();
    movedTick = r.u64();
    force = r.vec3();
    torque = r.vec3();
    offset = r.vec3();
    offsetAngle = r.f64();
    const auto bits = r.u8();
    if (bits >> 6) throw std::invalid_argument("PHYSICS_ARCHIVE_INVALID: contact flags");
    contact = bits & 1;
    limited = bits >> 1 & 1;
    stiff = bits >> 2 & 1;
    soft = bits >> 3 & 1;
    tool = bits >> 4 & 1;
    budgetHit = bits >> 5 & 1;
    classes = r.u32();
    deepestStiffMm = r.f64();
    rows = static_cast<std::int32_t>(r.u32());
    mergedRows = static_cast<std::int32_t>(r.u32());
    movedMm = r.f64();
}

Contact::Contact(std::shared_ptr<const Scene> scene) : scene_(std::move(scene)) {
    if (!scene_ || !scene_->material()) invalid("the contact family needs the material grid");
    factorSolver_ = scene_->soft() && scene_->soft()->solverRevision == 3;
    if (scene_->soft()) params_.lawRevision = scene_->soft()->contactRevision;
    for (const auto& entry : scene_->instruments()) (void)coupling_of(&entry);   // refuse a bad coupling at build
    for (const auto& entry : scene_->instruments()) {
        const auto law = number(entry.numbers,"apertureRevision",1.);
        if (law == 1.) continue;
        if (law != 2. || !(number(entry.numbers,"gripForceCapN",0.) > 0.) ||
            !(number(entry.numbers,"gripStiffnessNPerMm",0.) > 0.)) invalid("aperture declaration");
        apertureLaw_ = true;
    }
    params_.projectionRevision = 4;   // a new world; an archive keeps its own
    if (const char* projection = scene_->setting("RESECTIONLAB_NATIVE_PROJECTION")) {
        for (std::uint32_t r : {1u, 2u, 3u, 5u}) if (std::string(projection) == std::to_string(r)) params_.projectionRevision = r;
    }
    // Read once per world, outside the tick. This execution choice is deliberately absent from the archive.
    if (const char* paths = std::getenv("RESECTIONLAB_REFERENCE_PATHS")) {
        std::string names = "," + std::string(paths) + ",";
        names.erase(std::remove(names.begin(), names.end(), ' '), names.end());
        p2aRows_ = names.find(",contact-p2a-rows,") != std::string::npos;
        freshSweep_ = names.find(",contact-fresh-sweep,") != std::string::npos;
        fullScan_ = names.find(",contact-full-scan,") != std::string::npos;
        fixedScan_ = names.find(",contact-fixed-scan,") != std::string::npos;
        repeatAxes_ = names.find(",contact-repeat-axes,") != std::string::npos;
        copySamples_ = names.find(",contact-copy-samples,") != std::string::npos;
        fullAdmissible_ = names.find(",contact-full-admissible,") != std::string::npos;
        longCover_ = names.find(",contact-long-cover,") != std::string::npos;
        repeatedCoverCells_ = names.find(",contact-repeated-cover-cells,") != std::string::npos;
        allCellSamples_ = names.find(",contact-all-cell-samples,") != std::string::npos;
    }
}

std::size_t Contact::plane_count() const {
    std::size_t n = 0;
    for (const auto& [key, set] : planes_) n += set.planes.size();
    return n;
}

Contact::PlaneSet* Contact::planes_for(std::uint64_t owner, int region) {
    if (p2aRows_) return nullptr;
    return &planes_[{owner, static_cast<std::int32_t>(region)}];
}

void Contact::set_parameters(const ContactParameters& p) {
    if (p.lawRevision < 1 || p.lawRevision > 4 ||
        (p.surfaceRevision != 1 && (p.lawRevision != 4 || p.surfaceRevision != 3))) invalid("law revision");
    if (!(p.stiffToleranceMm > 0. && p.stiffToleranceMm <= .1) || !(p.rowMarginMm >= 0.) || !(p.searchMarginMm > 0.) ||
        !(p.penaltyCoefficient > 0.) || p.rowBudget < 1 || !(p.recentreMm >= 0.) || !(p.regionHalfMm.x > 0.) ||
        !(p.regionHalfMm.y > 0.) || !(p.regionHalfMm.z > 0.) || !(p.planeToleranceMm >= 0.) ||
        !std::isfinite(p.rowMarginMm + p.searchMarginMm + p.penaltyCoefficient + p.recentreMm + p.regionHalfMm.x +
                       p.regionHalfMm.y + p.regionHalfMm.z + p.planeToleranceMm))
        invalid("parameters");
    if (!(p.recoveryMmPerS >= 0. && p.recoveryMmPerS <= ContactParameters::maxRecoveryMmPerS))
        invalid("recoveryMmPerS must be in [0, 10]");
    if (p.projectionRevision < 1 || p.projectionRevision > 5 ||
        (!moved_.empty() && (p.projectionRevision < 3 || (movedRevision_ == 2 && p.projectionRevision > 3)))) invalid("projection revision");
    if (p.projectionRevision >= 2 || p.recoveryMmPerS != params_.recoveryMmPerS) {
        if (!unloadOnly_) invalid("recovery parameter requires the unloading law");
        declaredRecovery_ = true;
    }
    if (p.lawRevision != params_.lawRevision || p.surfaceRevision != params_.surfaceRevision) {
        scans_.clear();
        rowCache_.clear();
        planes_.clear();
    }
    params_ = p;
}

void Contact::set_moved_bodies(std::vector<MovedCell> cells, std::uint32_t revision) {
    if (revision < 2 || revision > 3) invalid("moved body revision");
    movedRevision_ = revision;
    const auto& shape = scene_->shape();
    for (const auto& m : cells)
        if (m.cell < 0 || m.cell >= shape[0] * shape[1] * shape[2] || !std::isfinite(norm(m.centre))) invalid("moved body cell");
    if (!cells.empty() && params_.projectionRevision < 3) invalid("moved bodies need contact projection 3");
    if (!cells.empty() && revision == 2) params_.projectionRevision = 3;   // the first day's law never leaves by lifting
    moved_ = std::move(cells);
    movedGroups_.clear();
    posedCells_.clear();
    posedCells_.reserve(moved_.size());
    for (const auto& cell : moved_) posedCells_.push_back(cell.cell);
    std::sort(posedCells_.begin(), posedCells_.end());
    for (std::size_t i = 0; i < moved_.size();) {
        const std::size_t end = std::min(moved_.size(), i + 64);
        Vec3 sum;
        for (auto k = i; k < end; ++k) sum = sum + moved_[k].centre;
        MovedGroup g{sum * (1. / static_cast<double>(end - i)), 0., end};
        for (; i < end; ++i) g.radius = std::max(g.radius, norm(moved_[i].centre - g.centre));
        movedGroups_.push_back(g);
    }
}

bool Contact::posed_cell(std::int64_t cell) const {
    return std::binary_search(posedCells_.begin(), posedCells_.end(), cell);
}

std::vector<Contact::MovedCell> Contact::moved_near(const std::vector<std::pair<Vec3, Vec3>>& segments,
                                                    const std::vector<double>& radii) const {
    const auto& sp = scene_->spacing();
    const double cell = .87 * std::max({sp.x, sp.y, sp.z});   // half a cell's diagonal
    const auto near = [&](Vec3 p, double more) {
        for (std::size_t i = 0; i < segments.size(); ++i)
            if (point_segment(p, segments[i].first, segments[i].second - segments[i].first) <= radii[i] + cell + more) return true;
        return false;
    };
    std::vector<MovedCell> out;
    std::size_t i = 0;
    for (const auto& g : movedGroups_) {
        if (near(g.centre, g.radius))
            for (auto k = i; k < g.end; ++k)
                if (near(moved_[k].centre, 0.)) out.push_back(moved_[k]);
        i = g.end;
    }
    return out;
}

void Contact::cancel_steer(World& world, int slot) {
    auto& h = world.hands().hand[slot];
    auto& c = hands_[slot];
    if (!h.goal || !h.inserted || !c.tracking || c.instrument != h.instrument) return;
    const auto& spec = h.goal->spec;
    const double revision = number(spec.parameters, "steerReleaseRevision", 1.);
    const bool position = revision == 4. && spec.kind == GoalKind::Move && !spec.apply &&
        !spec.finger_target() && !number(spec.parameters, "poseSampleRevision", 0.);
    if ((!position && (spec.kind != GoalKind::Steer || spec.hasPose)) || spec.hasPivot ||
        (revision != 2. && revision != 3. && revision != 4.) || number(spec.parameters, "pressN", 0.) > 0.) return;
    const auto* grasp = world.find<Grasp>();
    const auto* stay = world.find<Stay>();
    if ((grasp && (grasp->attached(slot) || grasp->hand(slot).holding())) || (stay && stay->in_hand(slot))) return;
    // Key-up can follow the last steer before it samples a tick. Release the translation
    // spring at its current physical endpoint. No change to the tool, finger or tissue pose.
    h.position = c.actual.position;
    c.offset = {};
    // The paid continuous front can be ahead of the tool at the lattice
    // stop. Reusing it as the next stroke's origin turns zero spring travel
    // into a reverse stroke. Existing cuts and bond work stay on the tissue.
    if (revision == 4.) {
        if (auto* cut = world.find<Cutting>()) cut->end_stroke(slot);
        // A translating blade can also be turned aside by contact. Leaving
        // that angular demand in the hand continues to drive the edge.
        h.quaternion = c.actual.quaternion;
        c.offsetAngle = 0.;
    }
    releasing_[slot] = revision >= 3.;
}

Pose Contact::tool_pose(const Hand& hand, int slot) const {
    const auto& c = hands_.at(static_cast<std::size_t>(slot));
    return c.tracking && hand.inserted && c.instrument == hand.instrument ? c.actual : hand.pose();
}

const std::vector<Contact::RowSource>& Contact::row_sources(int region) const {
    static const std::vector<RowSource> none;
    return region >= 0 && static_cast<std::size_t>(region) < sources_.size() ? sources_[static_cast<std::size_t>(region)]
                                                                            : none;
}

void Contact::save(Writer& w) const {
    // A snapshot may fall between cancel_goal and tick. Retain the underlying contact law.
    if (version() == 16) {
        w.u32(base_version());
        for (bool pending : releasing_) w.boolean(pending);
    }
    if (recover_) w.boolean(factorSolver_);
    else if (factorSolver_) w.u32(3);
    if (base_version() >= 3) w.u32(params_.lawRevision);
    if (base_version() >= 4) w.u32(params_.surfaceRevision);
    w.f64(params_.stiffToleranceMm);
    w.f64(params_.rowMarginMm);
    w.f64(params_.searchMarginMm);
    w.f64(params_.penaltyCoefficient);
    w.i64(params_.rowBudget);
    w.boolean(params_.autoRegion);
    w.vec3(params_.regionHalfMm);
    w.f64(params_.recentreMm);
    w.f64(params_.planeToleranceMm);
    if (declaredRecovery_) w.f64(params_.recoveryMmPerS);
    for (const auto& h : hands_) h.save(w);
    if (bodyReaction_) for (const auto& h : hands_) w.vec3(h.rigidReaction);
    if (params_.projectionRevision >= 2) w.boolean(apertureLaw_);
    if (apertureLaw_) for (const auto& h : hands_) w.f64(h.unloadedAperture);
    w.boolean(boxDeclared_);
    w.vec3(boxCentre_);
    w.u64(ownsRows_.size());
    for (auto o : ownsRows_) w.boolean(o);
    w.u64(planes_.size());
    for (const auto& [key, set] : planes_) {
        w.u64(key.first);
        w.u32(static_cast<std::uint32_t>(key.second));
        w.u64(set.solids.size());
        for (const auto& t : set.solids) {
            w.boolean(t.tube);
            w.vec3(t.a);
            w.vec3(t.b);
            w.f64(t.radius);
            w.f64(t.inner);
        }
        w.u64(set.planes.size());
        for (const auto& q : set.planes) {
            w.i64(q.cell);
            w.u32(static_cast<std::uint32_t>(q.sub));
            w.vec3(q.normal);
            w.f64(q.offset);
        }
    }
    if (base_version() < 13) return;
    w.u64(moved_.size());
    for (const auto& m : moved_) {
        w.vec3(m.centre);
        w.i64(m.cell);
    }
}

void Contact::load(Reader& r, std::uint32_t version) {
    releasing_ = {};
    if (version == 16) {
        version = r.u32();
        for (auto& pending : releasing_) pending = r.boolean();
    }
    if (version < 1 || version == 16 || version > VERSION) throw std::invalid_argument("PHYSICS_ARCHIVE_INVALID: contact version");
    ContactParameters p;
    p.projectionRevision = version == 17 ? 5 : version == 15 ? 4 : version >= 12 ? 3 : version == 11 ? 2 : 1;
    declaredRecovery_ = version >= 9;
    unloadOnly_ = version >= 8;
    bodyReaction_ = version >= 7;
    recover_ = version >= 6;
    factorSolver_ = recover_ ? r.boolean() : version == 5;
    if (version == 5 && r.u32() != 3) throw std::invalid_argument("PHYSICS_ARCHIVE_INVALID: contact solver");
    p.lawRevision = version >= 3 ? r.u32() : 1;
    if (version >= 4) p.surfaceRevision = r.u32();
    if (p.lawRevision < 1 || p.lawRevision > 4 ||
        (p.surfaceRevision != 1 && (p.lawRevision != 4 || p.surfaceRevision != 3)) ||
        (version == 3 && (p.lawRevision < 2 || p.lawRevision > 3)) ||
        (version == 4 && (p.lawRevision != 4 || (p.surfaceRevision != 1 && p.surfaceRevision != 3))))
        throw std::invalid_argument("PHYSICS_ARCHIVE_INVALID: contact law revision");
    p.stiffToleranceMm = r.f64();
    p.rowMarginMm = r.f64();
    p.searchMarginMm = r.f64();
    p.penaltyCoefficient = r.f64();
    p.rowBudget = r.i64();
    p.autoRegion = r.boolean();
    p.regionHalfMm = r.vec3();
    p.recentreMm = r.f64();
    if (version >= 2) p.planeToleranceMm = r.f64();
    // A version-1 archive's budget (P2a: 1024) is the retired merge threshold; S5's is the default.
    else p.rowBudget = ContactParameters{}.rowBudget;
    if (declaredRecovery_) {
        p.recoveryMmPerS = r.f64();
        if (!(p.recoveryMmPerS >= 0. && p.recoveryMmPerS <= ContactParameters::maxRecoveryMmPerS))
            throw std::invalid_argument("PHYSICS_ARCHIVE_INVALID: recoveryMmPerS");
    }
    std::array<HandContact, 2> hands;
    for (auto& h : hands) h.load(r);
    if (bodyReaction_) for (auto& h : hands) h.rigidReaction = r.vec3();
    if (apertureLaw_ != (version >= 11 ? r.boolean() : version == 10)) throw std::invalid_argument("PHYSICS_ARCHIVE_INVALID: aperture law");
    if (apertureLaw_) for (auto& h : hands) {
        h.unloadedAperture = r.f64();
        if (!(h.unloadedAperture >= 0. && std::isfinite(h.unloadedAperture)))
            throw std::invalid_argument("PHYSICS_ARCHIVE_INVALID: unloaded aperture");
    }
    const bool declared = r.boolean();
    const Vec3 centre = r.vec3();
    std::vector<bool> owns(r.count(1));
    for (std::size_t i = 0; i < owns.size(); ++i) owns[i] = r.boolean();
    std::map<std::pair<std::uint64_t, std::int32_t>, PlaneSet> planes;
    if (version >= 2) {
        const auto sets = r.count(12);
        for (std::size_t i = 0; i < sets; ++i) {
            const auto owner = r.u64();
            const auto region = static_cast<std::int32_t>(r.u32());
            PlaneSet set;
            set.solids.resize(r.count(57));
            for (auto& t : set.solids) {
                t.tube = r.boolean();
                t.a = r.vec3();
                t.b = r.vec3();
                t.radius = r.f64();
                t.inner = r.f64();
            }
            set.planes.resize(r.count(44));
            for (auto& q : set.planes) {
                q.cell = r.i64();
                q.sub = static_cast<std::int32_t>(r.u32());
                q.normal = r.vec3();
                q.offset = r.f64();
            }
            for (std::size_t k = 1; k < set.planes.size(); ++k)
                if (std::make_pair(set.planes[k - 1].cell, set.planes[k - 1].sub) >= std::make_pair(set.planes[k].cell, set.planes[k].sub))
                    throw std::invalid_argument("PHYSICS_ARCHIVE_INVALID: contact planes");
            planes[{owner, region}] = std::move(set);
        }
    }
    std::vector<MovedCell> moved(version >= 13 ? r.count(32) : 0);
    for (auto& m : moved) {
        m.centre = r.vec3();
        m.cell = r.i64();
    }
    params_ = p;
    set_moved_bodies(std::move(moved), version == 13 ? 2 : 3);
    planes_ = std::move(planes);
    hands_ = hands;
    boxDeclared_ = declared;
    boxCentre_ = centre;
    ownsRows_ = owns;
}

void Contact::restored(World&) {
    targets_ = {};
    scans_.clear();
    rowCache_.clear();
    activeGids_.clear();
    sources_.clear();
    ranges_.clear();
    timing_ = Timing();
}

// --- the tick -------------------------------------------------------------------------------------------------------
bool Contact::soft_active(std::int64_t cell, int region, const Soft& soft, const MaterialGrid& grid) const {
    const auto& in = soft.region_input(region);
    const auto label = grid.label(cell);
    if (!std::binary_search(in.labels.begin(), in.labels.end(), label)) return false;
    const auto& gids = activeGids_[static_cast<std::size_t>(region)];
    if (gids.empty()) return false;
    const auto ijk = grid.index(cell);
    const auto s = static_cast<std::int64_t>(in.cellsPerElement);
    const auto& shape = scene_->shape();
    const std::int64_t Ej = (shape[1] + s - 1) / s, Ek = (shape[2] + s - 1) / s;
    const std::int64_t gid = (ijk[0] / s * Ej + ijk[1] / s) * Ek + ijk[2] / s;
    return std::binary_search(gids.begin(), gids.end(), gid);
}

bool Contact::any_soft_active(std::int64_t cell, const Soft* soft, const MaterialGrid& grid) const {
    if (!soft) return false;
    for (std::size_t r = 0; r < activeGids_.size(); ++r)
        if (soft_active(cell, static_cast<int>(r), *soft, grid)) return true;
    return false;
}

std::vector<std::int64_t> Contact::cells_near(const std::vector<std::pair<Vec3, Vec3>>& segments,
                                              const std::vector<double>& radii, const std::array<std::int64_t, 6>* clip) const {
    const auto& shape = scene_->shape();
    const auto& sp = scene_->spacing();
    const double h = std::min({sp.x, sp.y, sp.z});
    const auto& labels = scene_->labels();
    std::vector<std::int64_t> out;
    std::array<std::int64_t, 3> previousLo{}, previousHi{};
    bool havePrevious = false;
    const auto append = [&](std::int64_t x, std::int64_t y, std::int64_t first, std::int64_t last) {
        const auto base = (x * shape[1] + y) * shape[2];
        for (auto z = first; z <= last; ++z)
            if (labels[static_cast<std::size_t>(base + z)]) out.push_back(base + z);
    };
    for (std::size_t i = 0; i < segments.size(); ++i) {
        const auto [a, b] = segments[i];
        const double r = radii[i];
        const double length = norm(b - a);
        const double stride = std::max(h, r);
        const int steps = static_cast<int>(std::ceil(length / stride));
        const double extent = (r + .5 * stride) / h + 1.;   // voxels around each station
        for (int k = 0; k <= steps; ++k) {
            const Vec3 p = steps ? a + (b - a) * (static_cast<double>(k) / steps) : a;
            const Vec3 v = scene_->to_voxel(p);
            std::array<std::int64_t, 3> lo, hi;
            const double c[3] = {v.x, v.y, v.z};
            bool empty = false;
            for (int ax = 0; ax < 3; ++ax) {
                lo[ax] = std::max<std::int64_t>(clip ? (*clip)[ax] : 0, static_cast<std::int64_t>(std::floor(c[ax] - extent)));
                hi[ax] = std::min<std::int64_t>(clip ? (*clip)[3 + ax] : shape[ax] - 1,
                                                static_cast<std::int64_t>(std::ceil(c[ax] + extent)));
                if (lo[ax] > hi[ax]) empty = true;
            }
            if (empty) continue;
            // An overlapping voxel was already considered in the previous box, even when that box
            // skipped it because it overlapped its own predecessor. Retain the sorted, unique result
            // for overlap with any earlier box.
            for (auto x = lo[0]; x <= hi[0]; ++x) {
                const bool sharedX = havePrevious && x >= previousLo[0] && x <= previousHi[0];
                for (auto y = lo[1]; y <= hi[1]; ++y) {
                    if (sharedX && y >= previousLo[1] && y <= previousHi[1]) {
                        append(x, y, lo[2], std::min(hi[2], previousLo[2] - 1));
                        append(x, y, std::max(lo[2], previousHi[2] + 1), hi[2]);
                    } else {
                        append(x, y, lo[2], hi[2]);
                    }
                }
            }
            previousLo = lo;
            previousHi = hi;
            havePrevious = !repeatedCoverCells_;
        }
    }
    std::sort(out.begin(), out.end());
    out.erase(std::unique(out.begin(), out.end()), out.end());
    return out;
}

const BoneSurface* Contact::bone(const MaterialGrid& grid) const {
    std::call_once(boneOnce_, [&] {
        if (BoneSurface::declared(*scene_)) bone_ = std::make_unique<BoneSurface>(scene_, grid);
    });
    return bone_.get();
}

std::vector<Contact::Sample> Contact::stiff_samples(World& world, const std::vector<ToolSolid>& solids,
                                                    double travel, SweepCover* cover) const {
    // Long slides can visit essentially the same cells for all 64 chunks. Within one hand's
    // sweep neither grid nor active region can change. Gather a skin once, then re-test the
    // exact original distance and solid mask in cell/sub order at *each* chunk.
    if (cover && !solids.empty() && solids.size() <= 32) {
        constexpr double skin = .5;
        const auto& sp = scene_->spacing();
        const double h = std::min({sp.x, sp.y, sp.z});
        const auto& inv = scene_->inverse();
        // cells_near must be a conservative cover for both gathers. The nearest station
        // is at most stride/2 along the axis; allow .375 voxel for the sample offset
        // inside its cell. Keep ample roundoff slack below the box's extra voxel.
        double scale = 0.;
        for (int i = 0; i < 3; ++i)
            scale = std::max(scale, norm(Vec3{inv[4*i], inv[4*i+1], inv[4*i+2]}));
        double radius = 0.;
        bool reuse = cover->axes.size() == solids.size();
        for (std::size_t i = 0; i < solids.size(); ++i) {
            const auto& s = solids[i];
            radius = std::max(radius, s.radius);
            if (reuse) {
                const auto& a = cover->axes[i];
                // Every point at parameter t moves at most the larger endpoint motion.
                reuse = a.radius == s.radius && norm(a.a - s.a) < .9 * skin && norm(a.b - s.b) < .9 * skin;
            }
        }
        const double r = radius + SWEEP_CHUNK_MM + skin + params_.stiffToleranceMm + .25;
        if ((r + .5 * std::max(h, r)) * (scale - 1. / h) < .5) {
            if (!reuse) {
                cover->axes = solids;
                cover->candidates = stiff_samples(world, solids, SWEEP_CHUNK_MM + skin);
            }
            std::vector<Sample> out;
            out.reserve(cover->candidates.size());
            const double margin = travel + params_.stiffToleranceMm + .25 + (bone_ ? FACE_MM : 0.);
            for (const auto& candidate : cover->candidates) {
                std::uint32_t mask = 0;
                for (auto bits = candidate.solids; bits; bits &= bits - 1) {
                    const auto i = __builtin_ctz(bits);
                    const auto& s = solids[i];
                    if (point_segment(candidate.p, s.a, s.b - s.a) <= s.radius + margin) mask |= 1u << i;
                }
                if (mask) out.push_back({candidate.p, candidate.cls, mask, false, candidate.met, candidate.face, candidate.post, candidate.lip, candidate.pitch});   // ``moved`` stays unset here, as recorded worlds have it
            }
            return out;
        }
    }
    const auto& grid = *world.find<MaterialGrid>();
    const auto* soft = world.find<Soft>();
    const auto* smooth = bone(grid);
    const double margin = travel + params_.stiffToleranceMm + .25 + (smooth ? FACE_MM : 0.);
    std::vector<std::pair<Vec3, Vec3>> segments;
    std::vector<double> radii;
    for (const auto& s : solids) {
        segments.emplace_back(s.a, s.b);
        radii.push_back(s.radius + margin);
    }
    // A bone sample may stand up to a step's height from the place of its cube.
    std::vector<double> wide = radii;
    if (smooth) for (auto& r : wide) r += 1.;
    std::vector<Sample> out;
    const ToolSolid* sheet = nullptr;
    for (const auto& s : solids) if (s.sheet()) { sheet = &s; break; }
    const double pitch = std::min({scene_->spacing().x, scene_->spacing().y, scene_->spacing().z}) / GRID_N;
    const auto gather = [&](std::int64_t cell, const Vec3* posed) {
        const auto bits = grid.mask(cell);
        const int cls = grid.material_class(cell);
        const auto label = grid.label(cell);
        for (int sub = 0; sub < GRID_SAMPLES; ++sub) {
            if (!(bits >> sub & 1u)) continue;
            Vec3 p = posed ? grid.posed_sample(cell, sub, *posed) : grid.sample_centre(cell, sub), face;
            double post = 0.;
            if (smooth && !posed && smooth->placed(label)) {
                p = p + smooth->shift(grid, cell, sub, &face, &post);
                p = p + smooth->half() * face;   // the face itself, not the middle of its sample
            }
            std::uint32_t mask = 0;
            for (std::size_t i = 0; i < solids.size(); ++i)
                if (i >= 32 || point_segment(p, segments[i].first, segments[i].second - segments[i].first) <= radii[i])
                    mask |= i >= 32 ? ~0u : 1u << i;
            if (!mask) continue;
            out.push_back({p, cls, mask, posed != nullptr, {label, posed ? Met::Moved : Met::Still}, face, post});
            if (!sheet) continue;
            const double t = std::clamp(dot(p - sheet->a, sheet->b - sheet->a) / std::max(1e-12, dot(sheet->b - sheet->a, sheet->b - sheet->a)), 0., 1.);
            out.back().pitch = pitch;
            out.back().lip = lip_of(grid, cell, sub, grid.sample_centre(cell, sub), sheet->flat,
                                    dot(p - (sheet->a + t * (sheet->b - sheet->a)), sheet->flat));
            out.back().lip.rest = 0.;   // a sample that cannot give way stops the sheet at its own middle
        }
    };
    // The station boxes can contain far more material than the sweep. A rest sample is at
    // most (N-1)/(2N) voxels off centre along each affine column. By the triangle inequality
    // even a skewed cell outside every expanded capsule cannot contribute a sample.
    const auto& spacing = scene_->spacing();
    const double bound = (.5 - .5 / GRID_N) * (spacing.x + spacing.y + spacing.z) + CULL_EPS_MM;
    for (const auto cell : cells_near(segments, wide, nullptr)) {
        if (!allCellSamples_ && solids.size() <= 32) {
            const auto q = grid.index(cell);
            const Vec3 centre = scene_->to_ras({double(q[0]), double(q[1]), double(q[2])});
            bool near = false;
            for (std::size_t i = 0; i < solids.size(); ++i) {
                const auto& s = solids[i];
                if (point_segment(centre, s.a, s.b-s.a) <= wide[i] + bound) { near = true; break; }
            }
            if (!near) continue;
        }
        if (grid.mask(cell) && grid.owner(cell) == 0 && !any_soft_active(cell, soft, grid)) gather(cell, nullptr);
    }
    for (const auto& m : moved_near(segments, radii)) gather(m.cell, &m.centre);
    return out;
}

// The clearance of a sample from the solid. One that makes the smooth bone surface is an upright post under a flat face
// FACE_MM in radius, wide enough that neighbouring posts leave no gap, and ``post`` tall (bone_surface.hpp): the samples
// behind it are solid by themselves. The distance function is 1-Lipschitz like the others.
double Contact::gap(const ToolSolid& solid, const Sample& s, Vec3* normal, double enough) {
    if (solid.sheet() && !(dot(s.face, s.face) > 0.)) return sheet_clearance(solid, s.p, s.lip, s.pitch, s.pitch, normal);
    if (solid.tube || !(dot(s.face, s.face) > 0.)) return clearance(solid, s.p, normal);
    const Vec3 a = solid.a - s.p, d = solid.b - solid.a;
    const double az = dot(a, s.face), dz = dot(d, s.face);
    const Vec3 al = a - az * s.face, dl = d - dz * s.face;
    const double A = dot(dl, dl), B = dot(al, dl), C = dot(al, al);
    const auto above = [&](double t) { return az + t * dz; };
    const auto high = [&](double t) { return std::fabs(above(t) + .5 * s.post) - .5 * s.post - solid.radius; };
    const auto side = [&](double t) { return std::sqrt(std::max(0., C + t * (2. * B + t * A))) - FACE_MM; };
    // Both are convex along the axis: the least of their maximum is where the axis is nearest the post's middle height, abreast
    // of the sample, or where they cross.
    const double level = dz != 0. ? std::clamp((-.5 * s.post - az) / dz, 0., 1.) : 1.;
    const double abreast = A > 1e-12 ? std::clamp(-B / A, 0., 1.) : level;
    // The least height and the least offset along the axis: no point of it has a smaller maximum of the two.
    if (const double least = std::max(high(level), side(abreast)); least >= enough) return least;
    double t = level;
    if (side(level) > high(level)) {
        t = abreast;
        if (side(abreast) < high(abreast)) {
            double in = abreast, out = level;
            for (int k = 0; k < 40 && std::fabs(in - out) > 1e-9; ++k) {
                const double mid = .5 * (in + out);
                (side(mid) < high(mid) ? in : out) = mid;
            }
            t = in;
        }
    }
    if (normal) {
        // A tool on the face is freed along the face, also by its rim: the neighbours go on from there. One far below it came from the side.
        const Vec3 l = al + t * dl;
        const double r = norm(l);
        *normal = above(t) - solid.radius > -FACE_MM ? -1. * s.face : -1. * (r > 1e-12 ? l * (1. / r) : perpendicular(s.face));
    }
    return std::max(high(t), side(t));
}

// How far the solid must rise along a bone face to clear it by ``-allowed``. A tool that comes to a face from beside it is
// inside by little (the way back across the rim) and yet may stand well below its height.
double Contact::rise(const ToolSolid& solid, const Sample& s, double allowed) {
    const auto clear = [&](double up) {
        ToolSolid raised = solid;
        raised.a = raised.a + up * s.face;
        raised.b = raised.b + up * s.face;
        return gap(raised, s, nullptr) >= -allowed;
    };
    constexpr double STEP = .02;
    double high = STEP;
    while (!clear(high) && high < 1.) high += STEP;
    double low = high - STEP;
    for (int k = 0; k < 8; ++k) (clear(.5 * (low + high)) ? high : low) = .5 * (low + high);
    return high;
}

Contact::Probe Contact::probe(const std::vector<ToolSolid>& solids, const std::vector<Sample>& stiff,
                              const std::vector<ToolSolid>* other, const Pose* at) const {
    Probe p;
    Vec3 sum;
    const Vec3 axis = at ? rotate(at->quaternion, Vec3{0., 0., 1.}) : Vec3{};
    const auto* fluid = scene_->fluid();
    for (const auto& s : stiff) {
        double best = INF;
        Vec3 normal;
        const ToolSolid* met = nullptr;
        for (std::size_t i = 0; i < solids.size(); ++i) {
            if (i < 32 && !(s.solids >> i & 1u)) continue;
            const auto& solid = solids[i];
            Vec3 n;
            // Beyond the tolerance only that it is beyond counts.
            const double c = gap(solid, s, &n, fullAdmissible_ ? INF : std::min(best, params_.stiffToleranceMm));
            if (c < best) {
                best = c;
                normal = n;
                met = &solid;
            }
        }
        if (at && best < params_.stiffToleranceMm) {
            const Vec3 d = met->b - met->a;
            const double dd = dot(d, d), t = dd > 0. ? std::clamp(dot(s.p - met->a, d) / dd, 0., 1.) : 0.;
            const std::size_t end = dot(at->position - (met->a + t * d), axis) > STOP_TIP_MM;
            const std::pair<bool, double> rank{fluid && std::any_of(fluid->vesselLabels.begin(), fluid->vesselLabels.end(),
                                                                    [&](const auto& v) { return v.first == s.met.label; }), -best};
            if (p.tissue[end].kind == Met::None || rank > p.tissueRank[end]) {
                p.tissueRank[end] = rank;
                p.tissue[end] = {s.met, s.p};
                p.tissue[end].solid = static_cast<int>(met - solids.data());
            }
        }
        if (best < 0.) {
            if (-best > p.depth) p.moved = s.moved;
            p.depth = std::max(p.depth, -best);
            sum = sum + normal * best;   // -depth * outward normal: the direction that frees the tool
        }
        if (best < params_.stiffToleranceMm && s.cls >= 0) p.classes |= 1u << static_cast<unsigned>(s.cls);
        p.nearest = std::min(p.nearest, best);
    }
    const double n = norm(sum);
    p.normal = n > 0. ? sum * (1. / n) : Vec3{};
    if (other)
        for (const auto& a : solids)
            for (const auto& b : *other) {
                const double gap = segment_distance(a.a, a.b, b.a, b.b) - a.radius - b.radius;
                p.toolGap = std::min(p.toolGap, gap);
                if (!at || !(gap < params_.stiffToleranceMm)) continue;
                const std::size_t end = !at_tip(a, b, *at);
                if (p.tool[end].kind == Met::None || gap < p.endGap[end]) {
                    p.endGap[end] = gap;
                    p.tool[end] = {{0, b.placed ? Met::PlacedTool : Met::Tool, static_cast<int>(&a - solids.data())}, other_axis(a, b)};
                }
            }
    return p;
}

bool Contact::admissible(const std::vector<ToolSolid>& solids, const std::vector<Sample>& stiff,
                         const std::vector<ToolSolid>* other, double allowed, double allowedTool) const {
    for (const auto& s : stiff)
        for (std::size_t i = 0; i < solids.size(); ++i) {
            if (i < 32 && !(s.solids >> i & 1u)) continue;
            if (gap(solids[i], s, nullptr, fullAdmissible_ ? INF : -allowed) < -allowed) return false;
        }
    if (other)
        for (const auto& a : solids)
            for (const auto& b : *other)
                if (segment_distance(a.a, a.b, b.a, b.b) - a.radius - b.radius < allowedTool - 1e-12) return false;
    return true;
}

// Pose is admitted at the old aperture first. Next sweep every moving
// endpoint by less than half a sub-sample, including the two working tips.
// Stiff obstacles and the other tool obey the ordinary motion thresholds.
double Contact::admit_aperture(World& world, int slot, double start, double target, HandContact& c,
                               const std::vector<ToolSolid>* other, std::vector<Sample>& stiff) {
    const auto& shape = world.tool_shape(slot);
    const auto& params = scene_->instrument(c.instrument)->numbers;
    const double ceiling = number(params,"gripForceCapN",0.);
    auto* grasp = world.find<Grasp>();
    // Grip revision 3: a blade that meets something solid pushes its own hand away, against the hand's spring, by as much force
    // as the jaws close with, and the stroke goes on. The other hand stands still. What they press is Grasp's.
    const bool yields = grasp->sweeps(slot);
    const double cap = yields ? grasp->clamp(world,slot) : std::clamp(number(world.hands().hand[slot].parameters,"gripForceN",ceiling),0.,ceiling);
    const double command = target;
    target = std::clamp(target,shape.minAperture,shape.maxAperture);
    const auto sp = scene_->spacing();
    const auto solids = tool_solids(shape,c.actual,start);
    const double step = std::min(.25*min_radius(solids),.5*std::min({sp.x,sp.y,sp.z})/GRID_N);
    double motion = 0.;
    for (const auto& p : shape.parts) motion = std::max({motion,norm(p.a1),norm(p.b1)});
    const double travel = motion*std::abs(target-start);
    const auto hand = world.hands().hand[slot].position;
    const double firm = coupling_of(scene_->instrument(c.instrument)).stiffness;
    stiff = stiff_samples(world,solids,travel+(yields ? cap/firm+norm(hand-c.actual.position) : 0.));
    timing_.stiffSamples += static_cast<std::int64_t>(stiff.size());
    const auto prior = probe(solids,stiff,other);
    const auto deep = [&](const Probe& p) { return p.depth > std::max(params_.stiffToleranceMm,prior.depth); };
    const auto crossed = [&](const Probe& p) { return p.toolGap < std::min(0.,prior.toolGap)-1e-12; };
    const double opened = std::max(c.unloadedAperture,start);
    const auto& goal = world.hands().hand[slot].goal;
    const bool layered = goal && goal->spec.finger_target() && grasp->layered();
    const auto load = target < start && !yields && !layered ? grasp->closing_load(world,slot,opened) : std::function<double(double)>{};
    const int steps = std::max(1,int(std::ceil(travel/step)));
    double admitted = start;
    for (int i=1; i<=steps; ++i) {
        const double x = i==steps ? target : start+(target-start)*double(i)/steps;
        ++timing_.substeps;
        auto trial = probe(tool_solids(shape,c.actual,x),stiff,other,&c.actual);
        auto aside = c.actual;
        for (int turn = 0; yields && turn < 4 && (deep(trial) || crossed(trial)); ++turn) {
            const auto now = tool_solids(shape,aside,x);
            aside.position = aside.position+(crossed(trial) ? (std::min(0.,prior.toolGap)-trial.toolGap+1e-6)*tool_normal(now,*other)
                                                            : (trial.depth-std::max(params_.stiffToleranceMm,prior.depth)+1e-6)*trial.normal);
            if (firm*norm(aside.position-hand) > cap) break;
            const auto moved = probe(tool_solids(shape,aside,x),stiff,other,&aside);
            if (!deep(moved) && !crossed(moved)) c.actual = aside;
            c.stiff |= deep(trial);
            c.tool |= crossed(trial);
            trial = moved;
        }
        if (deep(trial)) { c.stiff = true; c.stop.tissue = trial.tissue; break; }
        if (crossed(trial)) { c.tool = true; c.stop.tool = trial.tool; break; }
        if (load && load(x) > cap) { c.limited = true; break; }
        admitted = x;
    }
    c.unloadedAperture = load ? opened : 0.;
    c.apertureForceN = load ? std::min(cap,load(admitted)) : 0.;
    if (admitted != command) {
        c.limited = c.stop.uneven = true;
        grasp->set_opening(world,slot,admitted);
    }
    return admitted;
}

Pose Contact::sweep(const ToolShape& shape, double aperture, const Pose& from, const Pose& target, const Vec3& held,
                    const std::vector<Sample>& stiff, const std::vector<ToolSolid>* other, HandContact& c,
                    std::int64_t* substeps, bool* stopped, bool unloading) const {
    *stopped = false;
    const auto start_solids = tool_solids(shape, from, aperture);
    const Probe start = probe(start_solids, stiff, other);
    const double allowed = std::max(params_.stiffToleranceMm, start.depth);
    const double allowedTool = std::min(0., start.toolGap);
    const double rmin = min_radius(start_solids);
    const double step = std::min(.25 * rmin, .1);
    const double reach = reach_of(start_solids, from.position);
    const double travel = norm(target.position - from.position) + reach * angle_between(from.quaternion, target.quaternion);
    const int n = std::max(1, static_cast<int>(std::ceil(travel / step)));
    // S7: the same answer as admissible() on every stiff sample, from fewer clearance evaluations. A clearance (the
    // capsule's distance minus its radius, the closed tube's distance function) is 1-Lipschitz in the point, and a pose
    // P is the rigid image G of a reference pose R, so clearance(S_P, p) = clearance(S_R, G^-1 p) >= clearance(S_R, p)
    // - |G^-1 p - p|, with |G^-1 p - p| <= |dx| + theta |p - x_P| <= |dx| + theta (|p - x_R| + |dx|) (dx the change of
    // position, theta the rotation angle, both exact to roundoff). A sample whose slack at R (its least clearance over
    // its solids plus ``allowed``) exceeds that bound by CULL_EPS_MM cannot fail at P and is not evaluated. The reference
    // is the first pose tested and is renewed when more than a quarter of the samples need evaluating.
    struct Cull {
        bool valid = false;
        Vec3 position;
        Quat q;
        std::vector<double> slack, dist;
        std::vector<std::uint32_t> pending;
    } cull;
    const auto rebase = [&](const Pose& pose, const std::vector<ToolSolid>& solids) {
        cull.valid = true;
        cull.position = pose.position;
        cull.q = unit(pose.quaternion);
        cull.slack.resize(stiff.size());
        cull.dist.resize(stiff.size());
        for (std::size_t n = 0; n < stiff.size(); ++n) {
            const auto& s = stiff[n];
            double best = INF;
            for (std::size_t i = 0; i < solids.size(); ++i) {
                if (i < 32 && !(s.solids >> i & 1u)) continue;
                best = std::min(best, gap(solids[i], s, nullptr, -INF));   // a lower bound is as good
            }
            cull.slack[n] = best + allowed;
            cull.dist[n] = norm(s.p - pose.position);
        }
    };
    auto fits = [&](const Pose& pose) {
        // The slide and lift below may turn a substep outwards.
        if (unloading && norm(pose.position-from.position) > norm(target.position-from.position)) return false;
        const auto solids = tool_solids(shape, pose, aperture);
        if (fullAdmissible_ || stiff.size() < 64) return admissible(solids, stiff, other, allowed, allowedTool);
        if (!cull.valid) rebase(pose, solids);
        const Quat q = unit(pose.quaternion);
        const Quat rel = qmul(q, Quat{-cull.q.x, -cull.q.y, -cull.q.z, cull.q.w});
        const double theta = 2. * std::atan2(norm(Vec3{rel.x, rel.y, rel.z}), std::fabs(rel.w));
        const double dx = norm(pose.position - cull.position);
        cull.pending.clear();
        for (std::size_t n = 0; n < stiff.size(); ++n)
            if (!(cull.slack[n] - (dx + theta * (cull.dist[n] + dx)) > CULL_EPS_MM)) cull.pending.push_back(static_cast<std::uint32_t>(n));
        if (4 * cull.pending.size() > stiff.size()) cull.valid = false;   // renew at the next pose; still exact here
        for (const auto n : cull.pending) {
            const auto& s = stiff[n];
            for (std::size_t i = 0; i < solids.size(); ++i) {
                if (i < 32 && !(s.solids >> i & 1u)) continue;
                if (gap(solids[i], s, nullptr, -allowed) < -allowed) return false;
            }
        }
        if (other)
            for (const auto& a : solids)
                for (const auto& b : *other)
                    if (segment_distance(a.a, a.b, b.a, b.b) - a.radius - b.radius < allowedTool - 1e-12) return false;
        return true;
    };
    // The samples that the bound above lets come within ``margin`` of the tool at ``pose``: what a probe of a place it does not
    // fit needs. Pressed on bone a tool is probed there tens of times a tick, among thousands of samples it cannot reach.
    std::vector<Sample> close;
    const auto within = [&](const Pose& pose, double margin) -> const std::vector<Sample>& {
        if (fullAdmissible_ || stiff.size() < 64 || !cull.valid) return stiff;
        const Quat q = unit(pose.quaternion), rel = qmul(q, Quat{-cull.q.x, -cull.q.y, -cull.q.z, cull.q.w});
        const double theta = 2. * std::atan2(norm(Vec3{rel.x, rel.y, rel.z}), std::fabs(rel.w));
        const double dx = norm(pose.position - cull.position);
        close.clear();
        for (std::size_t n = 0; n < stiff.size(); ++n)
            if (!(cull.slack[n] - allowed - (dx + theta * (cull.dist[n] + dx)) > margin + CULL_EPS_MM)) close.push_back(stiff[n]);
        return close;
    };
    auto ok = [&](const Pose& pose, Probe* out) {
        *out = probe(tool_solids(shape, pose, aperture), within(pose, params_.stiffToleranceMm), other, &pose);
        return out->depth <= allowed && out->toolGap >= allowedTool - 1e-12;
    };
    auto between = [&](const Pose& a, double f) {
        Pose p;
        p.position = a.position + (target.position - a.position) * f;
        p.quaternion = turn_toward(a.quaternion, target.quaternion, angle_between(a.quaternion, target.quaternion) * f).q;
        return p;
    };
    Pose cur = from;
    bool diverged = false;
    for (int k = 1; k <= n; ++k) {
        ++*substeps;
        const int remain = n - k + 1;
        const Pose cand = !diverged && k == n ? target : between(cur, 1. / remain);
        if (fits(cand)) {
            cur = cand;
            continue;
        }
        Probe pr;
        ok(cand, &pr);
        diverged = true;
        if (pr.depth > allowed) { c.stiff = true; c.stop.tissue = pr.tissue; }
        if (pr.toolGap < allowedTool - 1e-12) { c.tool = true; c.stop.tool = pr.tool; }
        const bool leaves = dot(cand.position - cur.position, pr.normal) >= 0. || angle_between(cur.quaternion, cand.quaternion) > 1e-9;
        if (((params_.projectionRevision >= 4 && leaves) || (movedRevision_ >= 3 && pr.moved)) && pr.toolGap >= allowedTool - 1e-12 && pr.depth > allowed && any_nonzero(pr.normal)) {
            // Over the sub-samples a turn or a draw that leaves bone, a vessel or a flap first goes microns deeper: lift it out along the
            // normal, at most the skin's depth off the place the hand holds, so that a turn into it still stops. A straight
            // push into bone or a vessel is not lifted.
            const Pose lifted{cand.position + pr.normal * (pr.depth - allowed + .1 * params_.stiffToleranceMm), cand.quaternion};
            if (dot(lifted.position - held, pr.normal) <= params_.stiffToleranceMm && fits(lifted)) {
                cur = lifted;
                continue;
            }
        }
        if (pr.toolGap >= allowedTool - 1e-12 && pr.depth > allowed && any_nonzero(pr.normal)) {
            // Slide: drop the motion into the contact normal, keep the tangential rest (no friction in this unit).
            const Vec3 delta = cand.position - cur.position;
            const double into = dot(delta, pr.normal);
            if (into < 0.) {
                const Vec3 tangential = delta - into * pr.normal;
                const Pose turned{cur.position + tangential, cand.quaternion};
                if (fits(turned)) {
                    cur = turned;
                    continue;
                }
                const Pose straight{cur.position + tangential, cur.quaternion};
                if (fits(straight)) {
                    cur = straight;
                    continue;
                }
                // Over the sub-sample lattice a tangential step can go slightly deeper: lift it out along the normal.
                Probe over;
                ok(straight, &over);
                if (over.toolGap >= allowedTool - 1e-12 && any_nonzero(over.normal) && over.depth - allowed < .5 * step) {
                    const Pose lifted{straight.position + over.normal * (over.depth - allowed + .1 * params_.stiffToleranceMm),
                                      cur.quaternion};
                    if (fits(lifted)) {
                        cur = lifted;
                        continue;
                    }
                }
            }
        }
        if (bone_ && pr.toolGap >= allowedTool - 1e-12 && pr.depth > allowed) {
            // Two faces at once, the bone under a blade and the lip beside it: the averaged normal above lies along neither,
            // and sliding by it stops where the corner itself is open. The nearest motion every touching face allows
            // (Hildreth's method, a few rounds as new faces are met), as long as it goes on beside the way out of them. The faces of one plane lie a
            // few hundredths of a millimetre apart, and those of two slopes up to half a sample, so the step may rise by that much as it passes from one to the next.
            const Vec3 delta = cand.position - cur.position;
            std::vector<std::pair<Vec3, double>> faces;   // freeing direction, how far the step must go that way
            Pose along{cand.position, cand.quaternion};
            bool slid = false;
            for (int round = 0; round < 6 && !slid; ++round) {
                const auto placed = tool_solids(shape, along, aperture);
                for (const auto& s : within(along, 0.))
                    for (std::size_t i = 0; i < placed.size(); ++i) {
                        if (i < 32 && !(s.solids >> i & 1u)) continue;
                        Vec3 n;
                        const double g = gap(placed[i], s, &n, fullAdmissible_ ? INF : -allowed);
                        if (!(g < -allowed)) continue;
                        const double need = any_nonzero(s.face) && dot(n, s.face) < -.999 ? std::max(-allowed - g, rise(placed[i], s, allowed)) : -allowed - g;
                        faces.emplace_back(-1. * n, need + 1e-4 - dot(along.position - cand.position, n));
                    }
                if (faces.size() > 256) break;
                std::vector<double> load(faces.size(), 0.);
                Vec3 x;
                for (int sweep = 0; sweep < 60; ++sweep)
                    for (std::size_t j = 0; j < faces.size(); ++j) {
                        const double next = std::max(0., load[j] + faces[j].second - dot(x, faces[j].first));
                        x = x + (next - load[j]) * faces[j].first;
                        load[j] = next;
                    }
                along.position = cand.position + x;
                const Vec3 step_ = delta + x;
                // What is left of the step beside the way out: a push straight at the faces has nothing left and stops there.
                const double out = dot(x, x);
                const Vec3 beside = out > 0. ? delta - (dot(delta, x) / out) * x : delta;
                if (!(dot(step_, beside) > 1e-3 * norm(step_) * norm(delta)) || norm(step_) > norm(delta) * (1. + 1e-9) + std::max(params_.stiffToleranceMm, bone_->half())) break;
                slid = fits(along);
            }
            if (slid) { cur = along; continue; }
        }
        if (params_.projectionRevision >= 3 && other && pr.toolGap < allowedTool - 1e-12 && pr.depth <= allowed) {
            // Along the other hand's tool the same slide: a cutter goes on down a retractor's blade, a blade leaves past a shaft.
            const Vec3 n = tool_normal(tool_solids(shape, cand, aperture), *other), delta = cand.position - cur.position;
            const double into = dot(delta, n);
            bool slid = false;
            if (into < 0.) for (const Quat& q : {cand.quaternion, cur.quaternion}) {
                Pose along{cur.position + delta - n * into, q};
                Probe over;
                ok(along, &over);
                const double lift = allowedTool - over.toolGap;
                if (lift > .5 * step) continue;
                if (lift > 0.) along.position = along.position + n * (lift + 1e-9);
                if ((slid = fits(along))) { cur = along; break; }
            }
            if (slid) continue;
        }
        // Blocked: the farthest admissible fraction of this substep, then stop.
        double lo = 0., hi = 1.;
        const Pose base = cur;
        for (int it = 0; it < 8; ++it) {
            const double mid = .5 * (lo + hi);
            Pose p;
            p.position = base.position + (cand.position - base.position) * mid;
            p.quaternion = turn_toward(base.quaternion, cand.quaternion, angle_between(base.quaternion, cand.quaternion) * mid).q;
            if (fits(p)) {
                lo = mid;
                cur = p;
            } else {
                hi = mid;
            }
        }
        *stopped = true;
        break;
    }
    return cur;
}

void Contact::follow(World& world) {
    auto* soft = world.find<Soft>();
    if (!params_.autoRegion || !soft || !soft->region_count()) return;
    constexpr double lookAheadTicks = 8.;
    std::vector<Capsule> tools, ahead;
    Vec3 tip, lead;
    bool placed = false;
    double farthest = -1.;
    for (int slot = LEFT; slot <= RIGHT; ++slot) {
        const auto& h = world.hands().hand[static_cast<std::size_t>(slot)];
        const auto& c = hands_[static_cast<std::size_t>(slot)];
        if (!h.inserted || !c.tracking || c.instrument != h.instrument) continue;
        const auto& shape = world.tool_shape(slot);
        for (const auto& pose : {c.actual, h.pose()})
            for (const auto& s : tool_solids(shape, pose, h.aperture(shape)))
                tools.push_back({s.a, s.b, s.radius});
        // The previous command is the actual pose plus its archived elastic offset.
        // A stationary spring deflection is not a velocity.
        const auto delta = h.position - (c.actual.position + c.offset);
        const double travel = norm(delta);
        const double cap = 15. / world.clock().rateHz;
        const auto advance = travel > 0. ? delta * (lookAheadTicks * std::min(1., cap / travel)) : Vec3{};
        if (travel > 0.)
            for (const auto& s : tool_solids(shape, h.pose(), h.aperture(shape)))
                ahead.push_back({s.a + advance, s.b + advance, s.radius});
        placed |= c.movedTick == world.clock().ticks + 1;
        const double moved = norm(h.position - c.actual.position);
        if (moved >= farthest) {
            farthest = moved;
            tip = h.position;
            // Keep the extrapolated centre inside the recenter band even if the hand stops.
            lead = norm(advance) > .5 * params_.recentreMm
                ? advance * (.5 * params_.recentreMm / norm(advance)) : advance;
        }
    }
    if (const auto* grasp = world.find<Grasp>()) for (const auto& p : grasp->placed()) if (!p.attached) {
        const auto& shape = scene_->instrument(p.instrument)->shape;
        for (const auto& s : tool_solids(shape, p.pose, p.aperture)) tools.push_back({s.a, s.b, s.radius});
        if (farthest < 0.) tip = p.pose.position;
    }
    const auto held = tools.size();
    if (auto* rigid = world.find<Rigid>()) rigid->cover(tools,1./world.clock().rateHz);
    const bool movingBody = tools.size() > held;
    if (movingBody && !held) tip = tools.front().a;
    if (tools.empty()) return;
    // Keep the snapped support box, extending it along both shafts even while the box stays still.
    if (!boxDeclared_ || (farthest > 0. && (std::fabs(tip.x - boxCentre_.x) > params_.recentreMm ||
        std::fabs(tip.y - boxCentre_.y) > params_.recentreMm || std::fabs(tip.z - boxCentre_.z) > params_.recentreMm))) {
        const double s = soft->region_input(0).cellsPerElement;
        const Vec3 v = scene_->to_voxel(tip + lead);
        const Vec3 snapped{std::round((v.x + .5) / s) * s - .5, std::round((v.y + .5) / s) * s - .5,
                           std::round((v.z + .5) / s) * s - .5};
        boxCentre_ = scene_->to_ras(snapped);
        boxDeclared_ = true;
    }
    const bool swept = movingBody && world.find<Rigid>()->guarded();
    if (soft->follow(*world.find<MaterialGrid>(), boxCentre_, params_.regionHalfMm, tools, farthest > 0., ahead,
                     placed || (movingBody && !swept), swept))
        ++timing_.regionDeclares;
}

// Surface pressure lives on a mesh node's tributary patch within one connected
// piece. Split at material-cell boundaries (puncture has a cell owner), around
// corners of the obstacle (opposing normals may not cancel), and wherever one
// plane cannot represent the unloaded profile. Interior exclusion stays pointwise.
// Thus a thin embedded tool cannot be hidden by an average over its two sides.
static void pressure_rows(const Soft& soft, int region, std::vector<ContactRow>& rows,
                          std::vector<Contact::RowSource>& sources, const std::vector<bool>& interior,
                          double sampleArea, double planeTolerance) {
    struct Patch {
        double area = 0., intercept = 0., stiffness = 0., minimum = INF;
        Vec3 normal, rest;
        std::vector<std::size_t> members;
    };
    using Key = std::tuple<std::int64_t, int, int, int>;
    std::map<Key, Patch> patches;
    std::vector<ContactRow> reduced;
    std::vector<Contact::RowSource> origin;
    auto keep = [&](std::size_t i) {
        reduced.push_back(rows[i]);
        origin.push_back(sources[i]);
    };
    for (std::size_t i = 0; i < rows.size(); ++i) {
        if (interior[i]) { keep(i); continue; }
        const auto& row = rows[i];
        const auto& src = sources[i];
        const auto [piece, node] = soft.contact_support(region, row.rest);
        if (piece < 0) { keep(i); continue; }
        const double v[] = {row.normal.x, row.normal.y, row.normal.z};
        int axis = 0;
        for (int d = 1; d < 3; ++d) if (std::abs(v[d]) > std::abs(v[axis])) axis = d;
        const int face = 2 * axis + (v[axis] < 0.);
        auto& p = patches[{src.cell, piece, node, face}];
        const double area = src.area > 0. ? src.area : sampleArea;
        p.area += area;
        const double g = row.gap + dot(row.normal, src.world - row.rest);
        p.intercept += area * row.gap;
        p.minimum = std::min(p.minimum, g);
        p.stiffness += row.stiffness;
        p.normal = p.normal + area * row.normal;
        p.rest = p.rest + area * row.rest;
        p.members.push_back(i);
    }
    for (const auto& [key, p] : patches) {
        if (p.members.size() == 1) { keep(p.members.front()); continue; }
        const Vec3 rest = p.rest * (1. / p.area);
        const Vec3 normal = unit(p.normal);
        const double gap = p.intercept / p.area;
        const auto u = soft.displacement_at(region, {rest}).front();
        // Support must not switch whenever a quadrature point crosses zero
        // pressure. Compare the unloaded profile, independent of the current
        // iterate. Reject a centroid across a cut, or a linearization hiding
        // more than the soft overlap gate at entry (audit the solved field too).
        const bool resolved = std::all_of(p.members.begin(), p.members.end(), [&](auto i) {
            return std::abs(rows[i].gap - gap) <= planeTolerance && dot(normal, rows[i].normal) > 0.;
        });
        constexpr double toleranceMm = .1;
        const double initial = gap + dot(normal, u);
        if (!resolved || initial - p.minimum > toleranceMm ||
            soft.contact_support(region, rest).first != std::get<1>(key)) {
            for (auto i : p.members) keep(i);
            continue;
        }
        // One-point quadrature for displacement: use the same trilinear
        // shape at the area centroid for virtual work and the gap.
        reduced.push_back({rest, normal, gap, p.stiffness, initial < 0.});
        origin.push_back({sources[p.members.front()].slot, std::get<0>(key), rest + u, normal, 0, p.area});
    }
    rows.swap(reduced);
    sources.swap(origin);
}

// Distance along a material face normal to the advancing side of a
// capsule. In the plane of the normal and the shaft the cross section
// is a stadium. Maximise its height along the segment, including both
// spherical caps. There is no projection outside the actual footprint.
static bool face_gap(const ToolSolid& s, Vec3 p, Vec3 normal, double& gap) {
    const Vec3 d = s.b - s.a, q = p - s.a;
    const double rise = dot(normal, d), height = dot(normal, q);
    const Vec3 run = d - rise * normal;
    const double span = norm(run);
    if (span < 1e-12) return false;
    const double x = dot(q, run) / span;
    const Vec3 across = q - height * normal - (x / span) * run;
    const double radius2 = s.radius * s.radius - dot(across, across);
    if (radius2 <= 0.) return false;
    const double station = std::clamp(x + std::sqrt(radius2) * rise / norm(d), 0., span);
    const double disc = radius2 - (x - station) * (x - station);
    if (disc < 0.) return false;
    gap = height - rise * station / span - std::sqrt(disc);
    return true;
}

void Contact::soft_rows(World& world, int slot, int region, std::vector<ContactRow>& rows,
                        std::vector<RowSource>& sources, HandContact& c, const std::vector<ToolSolid>& solids,
                        PlaneSet* planes, std::uint64_t ownerKey) const {
    const auto& grid = *world.find<MaterialGrid>();
    const auto& soft = *world.find<Soft>();
    // At the admitted pose the second leg of motion is an aperture sweep.
    // Reconstruct its start from Grasp's before_hands sample, including
    // stationary fingers. Placed tools do not inherit their owner's goal.
    std::vector<ToolSolid> prior;
    const auto& hand = world.hands().hand[slot];
    const auto& shape = world.tool_shape(slot);
    const bool finger = ownerKey == static_cast<std::uint64_t>(slot) && shape.maxAperture > 0. &&
                        !shape.flatTube && !shape.suctionMouth && number(hand.parameters, "jawMotionRevision", 0.) == 2.;
    const auto surfaceRevision = finger ? 3u : params_.lawRevision == 4 ? params_.surfaceRevision : params_.lawRevision;
    if (finger && hand.goal && hand.goal->spec.finger_target()) {
        if (const auto* grip = world.find<Grasp>()) {
            const double end = hand.aperture(shape), start = grip->prior_opening(slot, shape, end);
            if (start != end) prior = tool_solids(shape, c.actual, start);
        }
    }
    double sweptMm = 0.;
    for (std::size_t i = 0; i < prior.size(); ++i)
        sweptMm = std::max({sweptMm, norm(solids[i].a-prior[i].a), norm(solids[i].b-prior[i].b)});
    const auto equal = [](const ToolSolid& x, const ToolSolid& y) {
        return x.tube == y.tube && x.a.x == y.a.x && x.a.y == y.a.y && x.a.z == y.a.z && x.b.x == y.b.x &&
               x.b.y == y.b.y && x.b.z == y.b.z && x.radius == y.radius && x.inner == y.inner &&
               x.flat.x == y.flat.x && x.flat.y == y.flat.y && x.flat.z == y.flat.z;
    };
    const auto same_solids = [&](const std::vector<ToolSolid>& a) {
        return a.size() == solids.size() && std::equal(solids.begin(), solids.end(), a.begin(), equal);
    };
    // S5: the last rows of this owner, when nothing they depend on changed and they were a fixed point.
    const std::vector<double> parameters{params_.rowMarginMm, params_.searchMarginMm, params_.penaltyCoefficient,
                                         double(p2aRows_ ? 1024 : params_.rowBudget), params_.planeToleranceMm,
                                         planes ? 1. : 0., finger ? 1. : 0.};
    auto& cache = rowCache_[{ownerKey, static_cast<std::int32_t>(region)}];
    const auto& field = soft.field(region);
    if (prior.empty() && cache.valid && cache.gridRevision == grid.revision() && same_solids(cache.solids) &&
        cache.gids == activeGids_[static_cast<std::size_t>(region)] && cache.parameters == parameters && cache.field == field) {
        for (auto w : cache.where) {
            w.slot = slot;
            sources.push_back(w);
        }
        rows.insert(rows.end(), cache.rows.begin(), cache.rows.end());
        c.rows += static_cast<std::int32_t>(cache.rows.size());
        c.mergedRows += cache.merged;
        c.budgetHit = c.budgetHit || cache.budgetHit;
        c.candidates += cache.candidates;
        timing_.reusedRows += static_cast<std::int64_t>(cache.rows.size());
        return;
    }
    cache.valid = false;
    const std::int32_t mergedBefore = c.mergedRows;
    const bool budgetBefore = c.budgetHit;
    const std::int64_t candidatesBefore = c.candidates;
    // The planes of a tool whose solids changed are not this tool's surface any more.
    std::vector<Plane> kept;
    if (planes) {
        if (same_solids(planes->solids)) kept.swap(planes->planes);
        planes->planes.clear();
        planes->solids = solids;
    }
    if (solids.empty() || activeGids_[static_cast<std::size_t>(region)].empty()) return;
    const auto& in = soft.region_input(region);
    double young = 0.;
    for (double e : in.youngPa) young = std::max(young, e);
    double instantaneous = 1.;
    for (const auto& [ratio, tau] : in.prony) instantaneous += ratio;
    const auto& sp = scene_->spacing();
    const double ds = std::min({sp.x, sp.y, sp.z}) / GRID_N;
    const double stiffness = params_.penaltyCoefficient * young * instantaneous * 1e-6 * ds;   // N/mm per sample
    const double cell_reach = .5 * norm(Vec3{sp.x, sp.y, sp.z});
    std::vector<std::pair<Vec3, Vec3>> segments;
    std::vector<double> radii;
    for (const auto& s : solids) {
        segments.emplace_back(s.a, s.b);
        radii.push_back(s.radius + params_.searchMarginMm);
    }
    // One rest-space candidate set per live owner and region. The fixed-scan
    // reference also caches occupancy and needs journal invalidation below.
    auto& scan = scans_[{ownerKey, static_cast<std::int32_t>(region)}];
    const auto& shp = scene_->shape();
    auto retained = [&](std::int64_t i, std::int64_t j, std::int64_t k) -> std::uint64_t {
        if (i < 0 || j < 0 || k < 0 || i >= shp[0] || j >= shp[1] || k >= shp[2]) return 0;
        const auto cell = grid.cell_of(i, j, k);
        return grid.owner(cell) ? 0 : grid.mask(cell);
    };
    // Only the cells of the active elements' bounding box can hold active soft tissue.
    const auto& gids = activeGids_[static_cast<std::size_t>(region)];
    const std::int64_t es = in.cellsPerElement, Ej = (shp[1] + es - 1) / es, Ek = (shp[2] + es - 1) / es;
    std::array<std::int64_t, 6> clip{shp[0], shp[1], shp[2], -1, -1, -1};
    for (const auto gid : gids) {
        const std::int64_t e[3] = {gid / (Ej * Ek), (gid / Ek) % Ej, gid % Ek};
        for (int ax = 0; ax < 3; ++ax) {
            clip[static_cast<std::size_t>(ax)] = std::min(clip[static_cast<std::size_t>(ax)], e[ax] * es);
            clip[static_cast<std::size_t>(3 + ax)] = std::max(clip[static_cast<std::size_t>(3 + ax)],
                                                              std::min(shp[static_cast<std::size_t>(ax)] - 1, e[ax] * es + es - 1));
        }
    }
    const double reach = params_.rowMarginMm + cell_reach + .5;
    const bool coherent = !fixedScan_ && !fullScan_;
    // Keep a padded superset of rest centres, with immutable labels but no
    // assumptions about the active pieces, material masks or owners. Check
    // those live only for centres within reach of the current deformed tool.
    double required = params_.searchMarginMm + cell_reach;
    bool reuse;
    const bool mobile = soft.has_mobile(region);
    if (coherent || mobile) {
        // A Hex8 displacement is a convex combination of nodal displacements
        // (or zero outside). Capsules enclose tubes as well. The numeric guard
        // only enlarges the candidate set, never the contact thresholds.
        double maximum2 = 0.;
        for (std::size_t i = 0; i < field.size(); i += 3) {
            const Vec3 u{field[i], field[i + 1], field[i + 2]};
            maximum2 = std::max(maximum2, dot(u, u));
        }
        required = (mobile ? reach + std::sqrt(maximum2)
                           : std::min(required, reach + std::sqrt(maximum2))) + CULL_EPS_MM;
        // The second, per-cell rest-space filter needs the same bound as
        // the scan. A carried component can be far outside the tool margin.
        if (mobile) for (std::size_t i=0; i<solids.size(); ++i)
            radii[i] = solids[i].radius + required - cell_reach;
    }
    if (coherent) {
        reuse = scan.valid && scan.solids.size() == solids.size();
        for (int axis = 0; reuse && axis < 3; ++axis)
            reuse = scan.clip[axis] <= clip[axis] && scan.clip[axis + 3] >= clip[axis + 3];
        // The same parameter along two segments moves by at most the larger
        // endpoint displacement. Compare to the original scan, not the last pose.
        for (std::size_t n = 0; reuse && n < solids.size(); ++n) {
            const auto& a = scan.solids[n];
            const auto& b = solids[n];
            const double motion = std::max(norm(a.a - b.a), norm(a.b - b.b));
            reuse = motion + b.radius + required + CULL_EPS_MM <= a.radius + scan.search;
        }
    } else {
        reuse = scan.valid && scan.search == params_.searchMarginMm && scan.clip == clip &&
                same_solids(scan.solids) && scan.gids == gids;
    }
    if (mobile && !coherent) reuse = false;
    if (surfaceRevision >= 2 && scan.faces.size() != scan.cells.size()) reuse = false;
    if (!coherent && reuse && scan.gridRevision != grid.revision()) {
        const auto since = grid.changes_since(scan.gridRevision);
        if (since.overflow) reuse = false;
        for (std::size_t n = 0; reuse && n < since.cells.size(); ++n) {
            const auto [i, j, k] = grid.index(since.cells[n]);
            reuse = !(i >= clip[0] - 1 && i <= clip[3] + 1 && j >= clip[1] - 1 && j <= clip[4] + 1 && k >= clip[2] - 1 &&
                      k <= clip[5] + 1);
        }
    }
    if (!reuse) {
        // Reuse storage on adjacent sweeps. The owner is erased on departure.
        scan.valid = false;
        scan.cells.clear();
        scan.centres.clear();
        scan.surface.clear();
        scan.retained.clear();
        scan.faces.clear();
        scan.solids = solids;
        if (!coherent) scan.gids = gids;
        scan.clip = clip;
        scan.search = coherent ? required + SWEEP_CHUNK_MM : params_.searchMarginMm;
    }
    scan.gridRevision = grid.revision();
    auto& cells = scan.cells;
    auto& surface = scan.surface;
    auto& retainedBits = scan.retained;
    auto set_masks = [&](std::size_t n, std::int64_t i, std::int64_t j, std::int64_t k, std::uint64_t m) {
        const std::uint64_t pa = (m >> 16) | ((retained(i + 1, j, k) & 0xFFFFull) << 48);
        const std::uint64_t ma = (m << 16) | (retained(i - 1, j, k) >> 48);
        const std::uint64_t pb = ((m >> 4) & ~B3) | ((retained(i, j + 1, k) & B0) << 12);
        const std::uint64_t mb = ((m << 4) & ~B0) | ((retained(i, j - 1, k) & B3) >> 12);
        const std::uint64_t pc = ((m >> 1) & ~C3) | ((retained(i, j, k + 1) & C0) << 3);
        const std::uint64_t mc = ((m << 1) & ~C0) | ((retained(i, j, k - 1) & C3) >> 3);
        std::array<std::uint64_t, 6> open = {m & ~ma, m & ~pa, m & ~mb, m & ~pb, m & ~mc, m & ~pc};
        if (!grid.cuts().empty()) {   // the two faces of a cut are surface
            const auto own = grid.cut(grid.cell_of(i, j, k));
            const auto below = [&](std::int64_t a, std::int64_t b, std::int64_t c, std::size_t axis) {
                return a < 0 || b < 0 || c < 0 ? 0ull : grid.cut(grid.cell_of(a, b, c))[axis];
            };
            open[1] |= m & own[0];
            open[3] |= m & own[1];
            open[5] |= m & own[2];
            open[0] |= m & ((own[0] & ~OUTER_LINKS[0]) << 16 | below(i - 1, j, k, 0) >> 48);
            open[2] |= m & ((own[1] & ~OUTER_LINKS[1]) << 4 | (below(i, j - 1, k, 1) & B3) >> 12);
            open[4] |= m & ((own[2] & ~OUTER_LINKS[2]) << 1 | (below(i, j, k - 1, 2) & C3) >> 3);
        }
        surface[n] = open[0] | open[1] | open[2] | open[3] | open[4] | open[5];
        if (surfaceRevision >= 2) scan.faces[n] = open;
    };
    const auto& labels = scene_->labels();
    // S7: only cells inside the index-space box of the capsules' reach can pass the test below. A cell centre within
    // radius + cell_reach of a segment lies in that segment's RAS box grown by the same amount; the voxel box of its
    // eight corners (the affine is linear) holds it, and one more cell absorbs rounding. The same cells are visited in
    // the same order, so the scan is unchanged; an edit inside the elements' box no longer rescans all of it.
    auto box = clip;
    if (!reuse && !fullScan_) {
        double lo[3] = {INF, INF, INF}, hi[3] = {-INF, -INF, -INF};
        for (std::size_t n = 0; n < segments.size(); ++n) {
            const double r = coherent ? solids[n].radius + scan.search : radii[n] + cell_reach;
            const auto& [a, b] = segments[n];
            const double mn[3] = {std::min(a.x, b.x) - r, std::min(a.y, b.y) - r, std::min(a.z, b.z) - r};
            const double mx[3] = {std::max(a.x, b.x) + r, std::max(a.y, b.y) + r, std::max(a.z, b.z) + r};
            for (int corner = 0; corner < 8; ++corner) {
                const Vec3 v = scene_->to_voxel({corner & 4 ? mx[0] : mn[0], corner & 2 ? mx[1] : mn[1], corner & 1 ? mx[2] : mn[2]});
                const double c[3] = {v.x, v.y, v.z};
                for (int ax = 0; ax < 3; ++ax) {
                    lo[ax] = std::min(lo[ax], c[ax]);
                    hi[ax] = std::max(hi[ax], c[ax]);
                }
            }
        }
        for (int ax = 0; ax < 3; ++ax) {
            const auto a = static_cast<std::size_t>(ax), z = static_cast<std::size_t>(3 + ax);
            if (!(std::isfinite(lo[ax]) && std::isfinite(hi[ax]))) continue;   // keep the whole box
            const double from = std::floor(lo[ax]) - 1., to = std::ceil(hi[ax]) + 1.;
            if (from > static_cast<double>(box[a])) box[a] = from > static_cast<double>(box[z]) ? box[z] + 1 : static_cast<std::int64_t>(from);
            if (to < static_cast<double>(box[z])) box[z] = to < static_cast<double>(box[a]) ? box[a] - 1 : static_cast<std::int64_t>(to);
        }
    }
    if (!reuse)
    for (std::int64_t i = box[0]; i <= box[3]; ++i)
        for (std::int64_t j = box[1]; j <= box[4]; ++j)
            for (std::int64_t k = box[2]; k <= box[5]; ++k) {
        const std::int64_t cell = (i * shp[1] + j) * shp[2] + k;
        if (!std::binary_search(in.labels.begin(), in.labels.end(), labels[static_cast<std::size_t>(cell)])) continue;
        const Vec3 centre = scene_->to_ras({static_cast<double>(i), static_cast<double>(j), static_cast<double>(k)});
        bool near = false;
        for (std::size_t n = 0; n < segments.size() && !near; ++n)
            near = point_segment(centre, segments[n].first, segments[n].second - segments[n].first) <=
                   (coherent ? solids[n].radius + scan.search : radii[n] + cell_reach);
        if (!near) continue;
        if (coherent) {
            cells.push_back(cell);
            scan.centres.push_back(centre);
            continue;
        }
        const auto m = grid.mask(cell);
        if (!m || grid.owner(cell) != 0 || !soft_active(cell, region, soft, grid)) continue;
        cells.push_back(cell);
        surface.emplace_back();
        retainedBits.push_back(m);
        if (surfaceRevision >= 2) scan.faces.emplace_back();
        set_masks(cells.size() - 1, i, j, k, m);
            }
    if (coherent && !reuse) {
        surface.resize(cells.size());
        if (surfaceRevision >= 2) scan.faces.resize(cells.size());
    }
    scan.valid = true;
    if (cells.empty()) return;
    // Cell filter at the deformed cell centres, then every surface sample of the cells that can reach the tool. S5: in
    // fixed chunks on the soft family's workers (each chunk writes its own entries; the rows are assembled in order
    // afterwards), so the result does not depend on the worker count or the task order.
    if (scan.centres.size() != cells.size()) {
        scan.centres.resize(cells.size());
        for (std::size_t n = 0; n < cells.size(); ++n) {
            const auto [i, j, k] = grid.index(cells[n]);
            scan.centres[n] = scene_->to_ras({static_cast<double>(i), static_cast<double>(j), static_cast<double>(k)});
        }
    }
    const auto& centres = scan.centres;
    auto& pool = soft.pool();
    static constexpr std::size_t CHUNK = 256;
    const auto tasks = [](std::size_t n) { return (n + CHUNK - 1) / CHUNK; };
    const auto deform = [&](const Vec3* src, Vec3* dst, std::size_t count) {
        if (copySamples_) {
            const auto moved = soft.deformed(region, std::vector<Vec3>(src, src + count));
            std::copy(moved.begin(), moved.end(), dst);
        } else {
            soft.deform_into(region, src, dst, count);
        }
    };
    std::vector<SolidAxis> axes;
    if (!repeatAxes_) {
        axes.reserve(solids.size());
        for (const auto& s : solids) axes.emplace_back(s);
    }
    std::vector<std::uint64_t> take(cells.size(), 0);
    pool.run(tasks(cells.size()), [&](std::size_t t) {
        const std::size_t b = t * CHUNK, e = std::min(cells.size(), b + CHUNK);
        Vec3 moved[CHUNK], middle[CHUNK];
        const bool thin = !scene_->sections().empty();
        if (thin) for (std::size_t n = b; n < e; ++n) {
            const auto* section = scene_->section(cells[n]);
            middle[n - b] = section ? centres[n] + section->shift : centres[n];
        }
        deform(thin ? middle : centres.data() + b, moved, e - b);
        for (std::size_t n = b; n < e; ++n) {
            double best = INF;
            if (repeatAxes_) {
                for (const auto& s : solids) best = std::min(best, clearance(s, moved[n - b], nullptr));
            } else for (std::size_t k = 0; k < solids.size(); ++k) {
                best = std::min(best, clearance_at(solids[k], moved[n - b], nullptr, &axes[k]));
                // No later minimum can change either decision for this cell.
                if (best <= reach && best < cell_reach + .5) break;
            }
            if (thin) best -= norm(middle[n - b] - centres[n]);
            if (best > reach) continue;
            std::uint64_t bits;
            if (coherent) {
                // Reapply the exact rest-space predicate and read all seven
                // current cells. Each task owns its own mask and take entries.
                bool near = false;
                for (std::size_t a = 0; a < segments.size() && !near; ++a)
                    near = point_segment(centres[n], segments[a].first, segments[a].second - segments[a].first) <=
                           radii[a] + cell_reach;
                if (!near) continue;
                const auto cell = cells[n];
                const auto m = grid.mask(cell);
                if (!m || grid.owner(cell) != 0 || !soft_active(cell, region, soft, grid)) continue;
                const auto [i, j, k] = grid.index(cell);
                set_masks(n, i, j, k, m);
                bits = m;
            } else bits = retainedBits[n];
            // A cell the tool may overlap offers every retained sub-sample, so material the tool has gone past the
            // surface of still pushes back (a thin blade or wall the surface sub-samples slipped around does not tunnel).
            take[n] = best < cell_reach + .5 && (surfaceRevision == 1 || !surface[n])
                      ? bits : surface[n];
        }
    });
    std::vector<Vec3> rest;
    std::vector<std::int64_t> owner;
    std::vector<std::int32_t> subs;
    std::vector<double> areas;
    std::vector<Vec3> inward;
    const auto& af = scene_->affine();
    Vec3 edge[3];
    double area[3];
    Vec3 faceNormal[3];
    for (int i = 0; i < 3; ++i) edge[i] = Vec3{af[i], af[4+i], af[8+i]} * (1. / GRID_N);
    for (int i = 0; i < 3; ++i) {
        const auto a = cross(edge[(i + 1) % 3], edge[(i + 2) % 3]);
        area[i] = norm(a);
        faceNormal[i] = unit(a) * (dot(a, edge[i]) > 0. ? 1. : -1.);
    }
    std::vector<std::uint8_t> inner;   // an interior sub-sample: a row only while it lies inside the tool
    if (!copySamples_) {
        std::size_t count = 0;
        for (std::size_t n = 0; n < take.size(); ++n) {
            if (!take[n]) continue;
            if (surfaceRevision >= 2 && surface[n]) {
                for (auto face : scan.faces[n]) count += __builtin_popcountll(face & take[n]);
            } else count += __builtin_popcountll(take[n]);
        }
        rest.reserve(count);
        owner.reserve(count);
        subs.reserve(count);
        inner.reserve(count);
        if (surfaceRevision >= 2) {
            areas.reserve(count);
            inward.reserve(count);
        }
    }
    for (std::size_t n = 0; n < cells.size(); ++n) {
        const std::uint64_t bits = take[n];
        if (!bits) continue;
        const auto* section = scene_->section(cells[n]);
        grid.for_each_sample(cells[n], bits, [&](int sub, Vec3 centre) {
            if (surfaceRevision >= 2 && surface[n]) {
                for (int f = 0; f < 6; ++f) {
                    if (!(scan.faces[n][f] >> sub & 1u)) continue;
                    const double fill = section ? section->clip(sub).fill : 1.;
                    const bool end = section && f/2 == section->axis;
                    const double distance = (f % 2 ? .5 : -.5) * (end ? fill : 1.);
                    rest.push_back(centre + edge[f / 2] * distance);
                    owner.push_back(cells[n]);
                    subs.push_back(6 * sub + f);
                    areas.push_back(area[f / 2] * (end ? 1. : fill));
                    inward.push_back(faceNormal[f / 2] * (f % 2 ? -1. : 1.));
                    inner.push_back(false);
                }
                return;
            }
            // Interior samples are eligible only while inside (S5 anti-tunnelling).
            if (surfaceRevision >= 2) {
                rest.push_back(centre);
                owner.push_back(cells[n]);
                subs.push_back(6 * sub);
                areas.push_back(ds * ds);
                inward.push_back({});
                inner.push_back(true);
            } else {
                auto restPoint = centre;
                if (section) {
                    // The section's two physical faces, including a fractional end layer.
                    const auto q = section->clip(sub);
                    const int a = section->axis;
                    const double depth = ((sub >> (4-2*a) & 3)-1.5)*.25 + q.shift;
                    const auto i = grid.index(cells[n]);
                    const auto c = scene_->to_ras({double(i[0]),double(i[1]),double(i[2])});
                    const double mid = section->offset - (dot(restPoint-c,section->normal) /
                                       dot(edge[a]*4.,section->normal) - depth);
                    if (std::abs(depth-mid) + .125*q.fill >= section->half - 1.e-10)
                        restPoint = restPoint + edge[a] * (depth > mid ? .5*q.fill : -.5*q.fill);
                }
                rest.push_back(restPoint);
                owner.push_back(cells[n]);
                subs.push_back(sub);
                inner.push_back(!(surface[n] >> sub & 1u));
            }
        });
    }
    c.candidates += static_cast<std::int64_t>(rest.size());
    if (rest.empty()) return;
    // Per sample: its deformed position, its clearance and normal (the nearest solid, or the kept plane that still
    // matches it: S5) and that plane.
    const std::size_t S = rest.size();
    std::vector<Vec3> deformed(S), normals(S);
    std::vector<double> clear(S);
    std::vector<std::int32_t> keptAt(S, -1);
    pool.run(tasks(S), [&](std::size_t t) {
        const std::size_t b = t * CHUNK, e = std::min(S, b + CHUNK);
        deform(rest.data() + b, deformed.data() + b, e - b);
        auto it = kept.begin();
        for (std::size_t n = b; n < e; ++n) {
            double best = INF;
            Vec3 normal;
            for (const auto& s : solids) {
                Vec3 nn;
                double cl;
                // Small-sliding projection on a face normal to a solid's axis. Integrate
                // the axial gap over the footprint, free of tangential tractions. A
                // point near the rim stays on the face even on a deep first step.
                // Revision 3 bounds this projection at the other end of the
                // solid. A reversed handle segment can share the footprint
                // while lying entirely behind the working tip.
                const auto* axis = repeatAxes_ ? nullptr : &axes[&s - solids.data()];
                if (s.sheet()) {
                    // The cover first: only what it holds asks how it stands to the cut.
                    cl = clearance_at(s, deformed[n], &nn, axis);
                    if (cl < best && cl < params_.rowMarginMm) {
                        const int sub = surfaceRevision >= 2 ? subs[n] / 6 : subs[n];
                        const double t = std::clamp(dot(deformed[n] - s.a, s.b - s.a) / std::max(1e-12, dot(s.b - s.a, s.b - s.a)), 0., 1.);
                        auto lip = lip_of(grid, owner[n], sub, rest[n], s.flat, dot(deformed[n] - (s.a + t * (s.b - s.a)), s.flat));
                        if (lip.edge) {
                            std::int64_t other;
                            int there;
                            lip.whole = grid.next(owner[n], sub, lip.face / 2, lip.face % 2 ? 1 : -1, &other, &there) &&
                                        soft.one_piece(region, grid.sample_centre(owner[n], sub), grid.sample_centre(other, there));
                        }
                        cl = sheet_clearance(s, deformed[n], lip, ds, 0., &nn);
                    }
                    if (cl < best) { best = cl; normal = nn; }
                    continue;
                }
                if (!inward.empty() && !inner[n] && dot(inward[n], axis ? axis->d : s.b - s.a) >
                    (1. - 1e-12) * (axis ? axis->length : norm(s.b - s.a)) &&
                    (surfaceRevision == 2 || dot(deformed[n] - s.a, inward[n]) >= 0.)) {
                    nn = inward[n];
                    const auto d = rest[n] - s.b;
                    const auto radial = d - dot(d, nn) * nn;
                    const auto disc = s.radius * s.radius - dot(radial, radial);
                    if (disc < 0.) continue;
                    cl = dot(deformed[n] - s.b, nn) - (s.tube ? 0. : std::sqrt(disc));
                } else cl = clearance_at(s, deformed[n], &nn, axis);
                if (!prior.empty() && !s.tube && cl < sweptMm) {
                    const auto& old = prior[&s - solids.data()];
                    const Vec3 a = s.a - old.a, b = s.b - old.b;
                    if (any_nonzero(a) || any_nonzero(b)) {
                        // A segment's closest point moves affinely at a
                        // fixed station. Find the entry side before the jaw
                        // can cross a retained sample, then advance that
                        // plane through the rest of this tick's stroke.
                        const double step = std::min(.25 * s.radius, .5 * ds);
                        const int count = std::max(1, int(std::ceil(sweptMm / step)));
                        for (int j = 0; j < count; ++j) {
                            const double f = double(j) / count;
                            ToolSolid at = old;
                            at.a = old.a + f*a;
                            at.b = old.b + f*b;
                            Vec3 before;
                            const double gap = clearance(at, deformed[n], &before);
                            if (gap > (1.-f)*sweptMm) break;
                            if (gap > step) continue;
                            const Vec3 axis = at.b - at.a;
                            const double t = std::clamp(dot(deformed[n] - at.a, axis) /
                                                         std::max(1e-20, dot(axis, axis)), 0., 1.);
                            const double advance = (1.-f) * dot(before, (1.-t)*a + t*b);
                            if (advance > 0. && gap < advance) {
                                nn = before;
                                cl = gap - advance;
                                break;
                            }
                        }
                    }
                }
                // For a spreading jaw, the bearing face is the exposed
                // material surface. A radial row at the end of a rounded
                // jaw can instead drag the lip tangentially round the tip.
                // Preserve the swept side and keep the same quadrature
                // on subsequent ticks while the instrument rests there.
                if (finger && !inner[n] && cl < params_.rowMarginMm && dot(nn, inward[n]) > 0.) {
                    const auto& part = shape.parts[&s - solids.data()];
                    if (dot(rotate(c.actual.quaternion, part.a1 + part.b1), inward[n]) > 0. &&
                        face_gap(s, deformed[n], inward[n], cl)) nn = inward[n];
                }
                if (cl < best) {
                    best = cl;
                    normal = nn;
                }
            }
            if (!kept.empty()) {
                const auto key = std::make_pair(owner[n], subs[n]);
                // Both lists ascend by (cell, sub). Seek once per parallel chunk,
                // then walk only the saved planes within this chunk's key range.
                const auto less = [](const Plane& q, const auto& k) { return std::make_pair(q.cell, q.sub) < k; };
                if (n == b || copySamples_) it = std::lower_bound(kept.begin(), kept.end(), key, less);
                else while (it != kept.end() && less(*it, key)) ++it;
                if (it != kept.end() && it->cell == key.first && it->sub == key.second) {
                    const double along = dot(it->normal, deformed[n]) - it->offset;
                    if (std::fabs(along - best) <= params_.planeToleranceMm) {
                        keptAt[n] = static_cast<std::int32_t>(it - kept.begin());
                        best = along;
                    }
                }
            }
            clear[n] = best;
            normals[n] = normal;
        }
    });
    std::vector<bool> interior;
    std::vector<ContactRow> mine;
    std::vector<RowSource> where;
    for (std::size_t n = 0; n < S; ++n) {
        const double best = clear[n];
        const Plane* plane = keptAt[n] >= 0 ? &kept[static_cast<std::size_t>(keptAt[n])] : nullptr;
        const Vec3 normal = normals[n];
        if (!(best < (inner[n] ? 0. : params_.rowMarginMm))) continue;
        ContactRow row;
        row.rest = rest[n];
        row.normal = plane ? plane->normal : unit(normal);
        row.gap = best - dot(row.normal, deformed[n] - rest[n]);
        row.stiffness = areas.empty() ? stiffness : stiffness * areas[n] / (ds * ds);
        row.active = best < 0.;
        if (params_.lawRevision == 4) interior.push_back(inner[n]);
        mine.push_back(row);
        where.push_back({slot, owner[n], deformed[n], row.normal, 0, areas.empty() ? 0. : areas[n],
                         static_cast<int>(surfaceRevision >= 2 ? subs[n]/6 : subs[n]), inner[n] != 0});
        if (planes)
            planes->planes.push_back({owner[n], subs[n], row.normal, plane ? plane->offset : dot(row.normal, deformed[n]) - best});
    }
    if (params_.lawRevision == 4) {
        const auto before = mine.size();
        pressure_rows(soft, region, mine, where, interior, ds * ds, params_.planeToleranceMm);
        c.mergedRows += static_cast<std::int32_t>(before - mine.size());
    }
    const std::int64_t budget = p2aRows_ ? 1024 : params_.rowBudget;
    if (static_cast<std::int64_t>(mine.size()) > budget) {
        // Merge per source cell (rows are grouped by cell): one row at the mean point, summed stiffness.
        c.budgetHit = true;
        std::vector<ContactRow> merged;
        std::vector<RowSource> mergedWhere;
        for (std::size_t a = 0; a < mine.size();) {
            std::size_t b = a;
            ContactRow row;
            Vec3 normal, at;
            double gap = 0., patch = 0.;
            while (b < mine.size() && where[b].cell == where[a].cell) {
                row.rest = row.rest + mine[b].rest;
                normal = normal + mine[b].normal;
                at = at + where[b].world;
                gap += mine[b].gap + dot(mine[b].normal, where[b].world - mine[b].rest);   // the clearance
                patch += where[b].area;
                row.stiffness += mine[b].stiffness;
                row.active = row.active || mine[b].active;
                ++b;
            }
            const double count = static_cast<double>(b - a);
            row.rest = row.rest * (1. / count);
            at = at * (1. / count);
            row.normal = any_nonzero(normal) ? unit(normal) : mine[a].normal;
            row.gap = gap / count - dot(row.normal, at - row.rest);
            merged.push_back(row);
            mergedWhere.push_back({slot, where[a].cell, at, row.normal, 0, patch});
            a = b;
        }
        c.mergedRows += static_cast<std::int32_t>(mine.size() - merged.size());
        mine.swap(merged);
        where.swap(mergedWhere);
        if (static_cast<std::int64_t>(mine.size()) > budget) {   // still above: keep the deepest
            std::vector<std::size_t> order(mine.size());
            for (std::size_t n = 0; n < order.size(); ++n) order[n] = n;
            auto clearance_of = [&](std::size_t n) { return mine[n].gap + dot(mine[n].normal, where[n].world - mine[n].rest); };
            std::stable_sort(order.begin(), order.end(), [&](std::size_t x, std::size_t y) { return clearance_of(x) < clearance_of(y); });
            order.resize(static_cast<std::size_t>(budget));
            std::sort(order.begin(), order.end());
            std::vector<ContactRow> kept;
            std::vector<RowSource> keptWhere;
            for (auto n : order) {
                kept.push_back(mine[n]);
                keptWhere.push_back(where[n]);
            }
            mine.swap(kept);
            where.swap(keptWhere);
        }
    }
    c.rows += static_cast<std::int32_t>(mine.size());
    rows.insert(rows.end(), mine.begin(), mine.end());
    sources.insert(sources.end(), where.begin(), where.end());
    // A fixed point: every plane given was kept unchanged and no other was made (or no planes at all).
    const bool fixed = !planes || (planes->planes.size() == kept.size() &&
                                   std::equal(kept.begin(), kept.end(), planes->planes.begin(), [](const Plane& x, const Plane& y) {
                                       return x.cell == y.cell && x.sub == y.sub && x.normal.x == y.normal.x &&
                                              x.normal.y == y.normal.y && x.normal.z == y.normal.z && x.offset == y.offset;
                                   }));
    if (fixed && prior.empty()) {
        cache.valid = true;
        cache.solids = solids;
        cache.gids = activeGids_[static_cast<std::size_t>(region)];
        cache.gridRevision = grid.revision();
        cache.field = field;
        cache.parameters = parameters;
        cache.rows = mine;
        cache.where = where;
        cache.merged = c.mergedRows - mergedBefore;
        cache.budgetHit = c.budgetHit && !budgetBefore;
        cache.candidates = c.candidates - candidatesBefore;
    }
}

void Contact::track_inserted(World& world, int slot) {
    const auto& h = world.hands().hand[slot];
    auto& c = hands_[slot];
    if (!h.inserted || (c.tracking && c.instrument == h.instrument)) return;
    const auto& shape = world.tool_shape(slot);
    if (shape.parts.empty() && !shape.flatTube && !shape.suctionMouth) return;
    c = HandContact();
    c.tracking = true;
    c.instrument = h.instrument;
    c.actual = h.pose();
    c.movedTick = world.clock().ticks + 1;
}

void Contact::prime(World& world) {
    if (!world.find<MaterialGrid>() || !world.find<Soft>()) return;
    for (int slot = LEFT; slot <= RIGHT; ++slot) track_inserted(world, slot);
    follow(world);
}

void Contact::after_hands(World& world, double dt) {
    const double t0 = now_ms();
    timing_ = Timing();
    auto* grid = world.find<MaterialGrid>();
    auto* soft = world.find<Soft>();
    if (!grid) return;
    auto* grasp = world.find<Grasp>();
    factorSolver_ = soft && soft->parameters().solverRevision == 3;
    if (soft && (params_.lawRevision == 4) != (soft->parameters().contactRevision == 4))
        invalid("inconsistent mesh contact revision");
    unloading_ = {};
    if (grasp) grasp->prepare_contact(world, dt);
    auto& hands = world.hands();
    const std::uint64_t tick = world.clock().ticks + 1;
    auto& outcomes = world.pending().outcomes;
    // Hands that are not tracked, changed instrument or were placed this tick take their command as their pose.
    std::array<bool, 2> placed{false, false};
    for (const auto& o : outcomes)
        if (o.operation == "place" && o.status != "refused") placed[o.slot == "left" ? 0 : 1] = true;
    for (int slot = LEFT; slot <= RIGHT; ++slot) {
        auto& h = hands.hand[static_cast<std::size_t>(slot)];
        auto& c = hands_[static_cast<std::size_t>(slot)];
        const auto& shape = world.tool_shape(slot);
        const bool solid = !shape.parts.empty() || shape.flatTube || shape.suctionMouth;
        if (!h.inserted || !solid || !c.tracking || c.instrument != h.instrument || placed[static_cast<std::size_t>(slot)]) {
            const bool track = h.inserted && solid;
            c = HandContact();
            c.tracking = track;
            c.instrument = h.instrument;
            c.actual = h.pose();
            c.movedTick = tick;
        }
    }
    for (int slot = LEFT; slot <= RIGHT; ++slot) {
        auto& h = hands.hand[static_cast<std::size_t>(slot)];
        const auto& c = hands_[static_cast<std::size_t>(slot)];
        if (!c.tracking || placed[static_cast<std::size_t>(slot)]) continue;
        // PRESS (O1, a steer goal's ``pressN``): a light, steady press. The command's offset from the actual tool along
        // the press direction is held at pressN / k, so the hand's own capped spring rests on the tissue at that force while the
        // steer's other motion draws the tool; toward the tissue the command advances at most at the hand's steering
        // cap (15 mm/s), and an offset above the set force is released at once. No new force source: the spring and its
        // cap are the hand's. A goal without the parameter (every recording before O1) is unchanged.
        const Coupling k = coupling_of(scene_->instrument(h.instrument));
        if (h.goal && h.goal->spec.kind == GoalKind::Steer && h.goal->status == GoalStatus::Active) {
            const double press = std::min(number(h.goal->spec.parameters, "pressN", 0.), k.forceCap);
            if (press > 0. && k.stiffness > 0.) {
                // The direction the hand presses: the goal's (``pressDirX/Y/Z``, the operator's view into the field), else
                // the tool's shaft.
                const Vec3 given{number(h.goal->spec.parameters, "pressDirX", 0.), number(h.goal->spec.parameters, "pressDirY", 0.),
                                 number(h.goal->spec.parameters, "pressDirZ", 0.)};
                const Vec3 axis = norm(given) > 1e-9 ? unit(given) : rotate(unit(h.quaternion), {0., 0., 1.});
                const double offset = dot(h.position - c.actual.position, axis);
                double delta = press / k.stiffness - offset;
                if (delta > 0.) delta = std::min(delta, STEER_MAX_SPEED_MM_PER_S * dt);
                h.position = h.position + axis * delta;
            }
        }
    }
    // STROKE (O3, hands.hpp): a hand that draws a tool over or through tissue.
    for (int slot = LEFT; slot <= RIGHT; ++slot) {
        auto& h = hands.hand[static_cast<std::size_t>(slot)];
        const auto& c = hands_[static_cast<std::size_t>(slot)];
        if (!c.tracking || placed[static_cast<std::size_t>(slot)] || !h.goal || h.goal->status != GoalStatus::Active) continue;
        const auto kind = h.goal->spec.kind;
        const double law = number(h.goal->spec.parameters, "stroke", 0.);
        // Law 4: a hand sent elsewhere by any other goal no longer leans on what it left.
        if (law <= 0. && number(h.parameters, "strokeRests", 0.) > 0.)
            std::find_if(h.parameters.begin(), h.parameters.end(), [](const auto& row) { return row.first == "strokeRests"; })->second = 0.;
        const Coupling k = coupling_of(scene_->instrument(h.instrument));
        if ((kind != GoalKind::Steer && kind != GoalKind::Move) || law <= 0. || h.goal->spec.hasPivot) continue;
        const Vec3 from = c.actual.position + c.offset;            // the command of the last tick
        const Vec3 shaft = unit(rotate(unit(h.quaternion), {0., 0., 1.}));
        const Vec3 asked = kind == GoalKind::Move ? h.goal->spec.pose.position - from : h.position - from;
        const auto keep = [&](const char* key, double value) {
            const auto at = std::lower_bound(h.parameters.begin(), h.parameters.end(), key,
                                             [](const auto& row, const char* name) { return row.first < name; });
            if (at != h.parameters.end() && at->first == key) at->second = value;
            else h.parameters.emplace(at, key, value);
        };
        const Vec3 across = asked - shaft * dot(asked, shaft);
        const bool byHand = law >= 4.;
        const auto* cutting = world.find<Cutting>();
        if (byHand && k.stiffness > 0.) {
            // How deep the tool goes is the hand's. It leans only on what stopped it: what is stiff to it and has borne STROKE_BORNE_N for STROKE_BORNE_S.
            // What the edge pays for its cut is not borne by anything.
            const double leans = k.stiffness * dot(c.offset, shaft), along = dot(asked, shaft);
            const double borne = c.stiff ? leans - (cutting ? std::max(0., dot(cutting->hand(slot).edgeForce, shaft)) : 0.) : 0.;
            const bool pushes = along > STROKE_AXIAL * norm(asked);
            const double rests = number(h.parameters, "strokeRests", 0.);   // 1: stopped, 2: and drawn along the support since
            bool on = false;
            if (along < -STROKE_AXIAL * norm(asked)) { keep("strokeRests", 0.); keep("strokeBorneS", 0.); }
            else if (pushes || !(rests > 0.)) {
                const double held = borne >= STROKE_BORNE_N ? number(h.parameters, "strokeBorneS", 0.) + dt : 0.;
                keep("strokeBorneS", held);
                if ((on = held > STROKE_BORNE_S - .5 * dt)) keep("strokeRests", 1.);
            } else if ((on = borne > (rests < 2. ? STROKE_TOUCH_N : .5 * k.stiffness * number(h.parameters, "strokeLeanMm", 0.)))) keep("strokeRests", 2.);
            if (on) {
                if (rests < 2. || pushes) keep("strokeLeanMm", std::min(leans, STROKE_FIRM_N) / k.stiffness);   // what the press ended with
                keep("strokeRestX", c.actual.position.x); keep("strokeRestY", c.actual.position.y); keep("strokeRestZ", c.actual.position.z);
            }
        }
        if (c.contact || (cutting && cutting->hand(slot).frontValid)) keep("strokeSinkMm", STROKE_SINK_MM);
        else if (!(number(h.parameters, "strokeSinkMm", 0.) > 0.)) continue;
        // Pressing while drawing: the stroke goes on, drawn firmly.
        const bool firm = kind == GoalKind::Steer && dot(asked, shaft) > STROKE_AXIAL * norm(asked) && norm(across) > STROKE_AXIAL * norm(asked);
        if (byHand) {
            if (kind == GoalKind::Steer && !firm && std::fabs(dot(asked, shaft)) > STROKE_AXIAL * norm(asked)) continue;   // presses or lifts: an ordinary steer
        } else if (firm && k.stiffness > 0.) keep("strokeLeanMm", STROKE_FIRM_N / k.stiffness);
        else if (kind == GoalKind::Steer && std::fabs(dot(asked, shaft)) > STROKE_AXIAL * norm(asked)) {
            // The hand presses or lifts: an ordinary steer. What it leans on now is what the next stroke is drawn with.
            const double newtons = std::clamp(k.stiffness * dot(c.offset, shaft), STROKE_LIGHT_N, STROKE_FIRM_N);
            keep("strokeLeanMm", dot(asked, shaft) > 0. && k.stiffness > 0. ? newtons / k.stiffness : 0.);
            if (dot(asked, shaft) < 0.) keep("strokeSinkMm", 0.);
            continue;
        }
        const double left = norm(across), speed = kind == GoalKind::Move ? h.goal->spec.speed : left / dt;
        Vec3 step = left > 0. ? across * (std::min(speed * dt, left) / left) : Vec3{};
        if (law >= 2. && left > 0. && (kind == GoalKind::Steer || left >= STROKE_HEADING_MM)) {
            const Vec3 edge = rotate(unit(h.quaternion), {1., 0., 0.}), flat = rotate(unit(h.quaternion), {0., 1., 0.});
            double off = std::atan2(dot(across, flat), dot(across, edge));
            if (off > .5 * M_PI) off -= M_PI;
            if (off <= -.5 * M_PI) off += M_PI;
            const bool set = law >= 3. && std::fabs(off) > STROKE_SET_DEG * M_PI / 180.;
            if (!set) off *= std::min(1., norm(step) / STROKE_WHEELBASE_MM);
            const double most = (set ? STROKE_ROLL_DEG_PER_S : STEER_MAX_ANGULAR_DEG_PER_S) * M_PI / 180. * dt;
            const double turn = std::clamp(off, -most, most);
            h.quaternion = unit(qmul({shaft.x * std::sin(.5 * turn), shaft.y * std::sin(.5 * turn), shaft.z * std::sin(.5 * turn), std::cos(.5 * turn)},
                                     unit(h.quaternion)));
            if (kind == GoalKind::Move) h.goal->spec.pose.quaternion = h.quaternion;   // the stroke turns the blade, not the goal
        }
        if (law >= 2.) {
            const Vec3 flat = rotate(unit(c.actual.quaternion), {0., 1., 0.});
            step = step - flat * dot(step, flat);
        }
        // The drawn tool rides up and down with what it rests on. Where its own cut left it nothing to rest on it sinks to the next tissue.
        if (byHand) {
            h.position = from + step;
            const double most = STEER_MAX_SPEED_MM_PER_S * dt, ahead = dot(h.position - c.actual.position, shaft);
            const auto newtons = [&](double n) { return k.stiffness > 0. ? n / k.stiffness : 0.; };
            double down = kind == GoalKind::Steer ? dot(asked, shaft) : 0.;                             // as deep as the hand is sent
            if (firm) {
                // On a rise the resisting surface can move the tip back toward the hand.
                // Simply stopping the feed still winds the axial spring up on every step.
                // Unload the excess command offset, never advance faster than requested.
                const double room = newtons(STROKE_FIRM_N) - ahead;
                down = std::min(down, law >= 5. ? std::max(-most, room) : std::max(0., room));
            }
            else if (number(h.parameters, "strokeRests", 0.) > 0.) {
                // The support may fall away, or what is being cut lift the blade off it: the hand leans on, no deeper than STROKE_SINK_MM under the last rest.
                const Vec3 rest{number(h.parameters, "strokeRestX", 0.), number(h.parameters, "strokeRestY", 0.), number(h.parameters, "strokeRestZ", 0.)};
                const double sunk = dot(c.actual.position - rest, shaft);
                down = std::min(std::min(number(h.parameters, "strokeLeanMm", 0.), STROKE_SINK_MM - sunk) - ahead, most);
            } else if (c.stiff) down = std::min(down, newtons(STROKE_LIGHT_N) - ahead);                 // what is stiff and rises lifts a hand that did not press on it
            h.position = h.position + shaft * down;
            if (!c.contact && !(cutting && cutting->hand(slot).frontValid)) keep("strokeSinkMm", number(h.parameters, "strokeSinkMm", 0.) - norm(step));   // out in the open it is steered as any tool
            if (kind == GoalKind::Move && left < STROKE_ARRIVED_MM) h.goal->finish(GoalStatus::Done);
            else if (law >= 5. && kind == GoalKind::Move && left < STROKE_HEADING_MM &&
                     number(h.goal->spec.parameters, "strokeEnd", 0.) == 1. && norm(step) < 1e-6)
                h.goal->finish(GoalStatus::Partial, BLADE_FLAT_ACROSS_CUT);
            continue;
        }
        const double lean = number(h.parameters, "strokeLeanMm", k.stiffness > 0. ? STROKE_LIGHT_N / k.stiffness : 0.);
        h.position = from + step;
        const double miss = lean - dot(h.position - c.actual.position, shaft);
        const double down = std::min(miss, STEER_MAX_SPEED_MM_PER_S * dt);
        h.position = h.position + shaft * down;
        if (!c.contact) keep("strokeSinkMm", number(h.parameters, "strokeSinkMm", 0.) - std::max(0., down));
        if (kind == GoalKind::Move && left < STROKE_ARRIVED_MM) h.goal->finish(GoalStatus::Done);
    }
    // RELEASE (a goal's ``releasePush``): the hand may lean on what stops the tool, its command up to the cap's offset beyond
    // it. A goal that starts by pulling against that lean drops the opposed part in its first tick, so the tool leaves at once
    // instead of after the command has walked back to it. The rest of the lean stays, and so does the pull of a held load. A
    // goal without the parameter (every earlier recording) is unchanged.
    for (int slot = LEFT; slot <= RIGHT; ++slot) {
        auto& h = hands.hand[static_cast<std::size_t>(slot)];
        auto& c = hands_[static_cast<std::size_t>(slot)];
        if (!c.tracking || placed[static_cast<std::size_t>(slot)] || !(c.stiff || c.tool || c.limited) || !h.goal ||
            h.goal->ticks != 1 || !(number(h.goal->spec.parameters, "releasePush", 0.) > 0.) ||
            (grasp && (grasp->attached(slot) || grasp->hand(slot).holding()))) continue;
        const auto touched = [&] {
            const auto solids = tool_solids(world.tool_shape(slot), c.actual, h.aperture(world.tool_shape(slot)));
            return probe(solids, stiff_samples(world, solids, 0.), nullptr);
        };
        const bool turns = c.offsetAngle > 1e-8 && h.goal->spec.hasPose && !h.goal->spec.hasPivot && (h.goal->spec.sample_axes().value_or(3) & 2);
        const bool stiff = turns && (params_.projectionRevision >= 4 ? c.stiff : movedRevision_ >= 3 && !moved_.empty() && touched().moved);
        // ``turnReleaseRevision`` 2, declared on the goal: the same against another instrument, which held a turn to the side until the
        // command had walked around the old lean and then let it go at once. A turn on into it still winds up to the cap.
        if (stiff || (turns && c.tool && number(h.goal->spec.parameters, "turnReleaseRevision", 1.) == 2.)) {
            // Against stiff anatomy or a flap the lean of the turn keeps only its part along the turn now asked for. A turn does not slide, so the
            // shaft would not leave it any other way, nor roll on it.
            const auto turn = [&](Quat q) {
                const Quat d = qmul(unit(q), Quat{-c.actual.quaternion.x, -c.actual.quaternion.y, -c.actual.quaternion.z, c.actual.quaternion.w});
                return Vec3{d.x, d.y, d.z} * (d.w < 0. ? -2. : 2.);
            };
            const Vec3 asked = turn(h.goal->spec.pose.quaternion);
            c.offsetAngle = norm(asked) > 1e-9 ? std::clamp(dot(turn(h.quaternion), unit(asked)), 0., stiff ? c.offsetAngle : INF) : 0.;
            h.quaternion = turn_toward(c.actual.quaternion, h.goal->spec.pose.quaternion, c.offsetAngle).q;
        }
        const Vec3 motion = h.position - (c.actual.position + c.offset);
        if (!any_nonzero(motion)) continue;
        const Vec3 way = unit(motion);
        double drop = std::min(0., dot(c.offset, way));
        // A tracked hand names where it wants the tool. Dropping more of the lean than the way left to that pose carries the
        // command past it, and the next pose of the same retreat then drives the tool forward again (``trackedReturnRevision``
        // 2, declared on the goal). A pose farther off than the lean, and every goal without the declaration, drops all of it.
        if (h.goal->spec.hasPose && number(h.goal->spec.parameters, "trackedReturnRevision", 1.) == 2.)
            drop = std::max(drop, std::min(0., dot(h.position - h.goal->spec.pose.position, way)));
        const Vec3 lean = way * drop;
        h.position = h.position - lean;
        if (params_.projectionRevision >= 3) c.offset = c.offset - lean;   // dropped, not travelled: the rest of the lean unloads slowly
    }
    // The cutting family's edge law on this tick's commands: the kerf they pay for, and where the tool goes.
    if (auto* cutting = world.find<Cutting>()) cutting->edges(world);
    const double tFollow = now_ms();
    follow(world);
    timing_.followMs = now_ms() - tFollow;
    // The soft regions' active elements (after a re-declared box), for the stiff/soft classification.
    activeGids_.clear();
    const auto parked = parked_solids(*scene_, grasp);
    const bool tracking = hands_[0].tracking || hands_[1].tracking || !parked.empty();
    auto* rigid = world.find<Rigid>();
    if (soft && (tracking || (rigid && rigid->coupled() && !rigid->bodies().empty()))) {
        // A manual region also needs to see grid edits before the stiff/soft classification.
        const double tSync = now_ms();
        soft->sync(world);
        for (std::size_t r = 0; r < soft->region_count(); ++r) activeGids_.push_back(soft->active(static_cast<int>(r)));
        timing_.syncMs = now_ms() - tSync;
    }
    std::array<double,2> entering{};
    std::array<std::vector<ToolSolid>, 2> posedSolids;
    for (int slot = LEFT; slot <= RIGHT; ++slot) {
        const auto& h = hands.hand[static_cast<std::size_t>(slot)];
        const auto& c = hands_[static_cast<std::size_t>(slot)];
        if (!c.tracking) continue;
        const auto& shape = world.tool_shape(slot);
        entering[slot] = h.aperture(shape);
        if (grasp && ((h.goal && h.goal->spec.finger_target()) ||
                      (grasp->layered() ? grasp->sweeps(slot) :
                      apertureLaw_ && number(scene_->instrument(h.instrument)->numbers,"apertureRevision",1.) == 2.))) {
            const auto start = grasp->prior_opening(slot,shape,entering[slot]);
            entering[slot] = std::clamp(start,shape.minAperture,shape.maxAperture);
        }
        posedSolids[slot] = tool_solids(shape,c.actual,entering[slot]);
    }
    const double tStiff = now_ms();
    for (int slot = LEFT; slot <= RIGHT; ++slot) {
        auto& h = hands.hand[static_cast<std::size_t>(slot)];
        auto& c = hands_[static_cast<std::size_t>(slot)];
        if (!c.tracking) continue;
        const auto& shape = world.tool_shape(slot);
        double aperture = entering[slot];
        const Coupling k = coupling_of(scene_->instrument(h.instrument));
        const Pose command = h.pose();
        // The admittance along the tissue's reaction (the last solve's): where the hand's spring balances it.
        Pose target = command;
        const auto reaction = bodyReaction_ ? c.softForce+c.rigidReaction : c.softForce;
        c.rigidReaction = {};
        const double push = norm(reaction);
        bool projected = false, overloaded = false;
        auto& edge = targets_[static_cast<std::size_t>(slot)];
        if (grasp && grasp->attached(slot)) target = grasp->attached(slot)->pose;
        else if (edge && !placed[static_cast<std::size_t>(slot)]) target = *edge;   // where the edge law cut to
        else if (push > 0.) {
            const Vec3 d = reaction * (-1. / push);   // into the tissue
            const double K = c.stiffnessEstimate;
            const double a0 = dot(c.actual.position, d), cc = dot(command.position, d);
            double a = (k.stiffness * cc + K * a0 - push) / (k.stiffness + K);
            if (k.stiffness * (cc - a) > k.forceCap && K > 0.) a = std::min(a, a0 + (k.forceCap - push) / K);
            target.position = command.position + d * (a - cc);
            if (params_.projectionRevision >= 5 && c.soft && K > 0. && !h.goal) {
                // Changing the direction of a reaction used to discard the entire
                // tangential offset each tick. Retain the same scalar balance and
                // cap along d, but solve the perpendicular spring implicitly too.
                const Vec3 offset = c.actual.position - command.position;
                target.position = target.position + (offset - d * dot(offset, d)) * (K / (k.stiffness + K));
            }
            // Contact 11. A stale pressure and an unknown or small
            // tangent can suggest tens of mm of recoil, before the hand's
            // force cap is applied. Beyond the force envelope admit
            // commanded travel plus passive recovery. Below the cap the
            // responding hand can still yield at its maximum steering
            // speed. This affects only the soft/body admittance, never
            // insertion, ordinary free flight or the cutting edge.
            if (params_.projectionRevision >= 2) {
                projected = true;
                const Vec3 motion = target.position-c.actual.position;
                const double travel = norm(command.position-(c.actual.position+c.offset));
                const double passive = travel + params_.recoveryMmPerS*dt;
                const bool excess = push > k.forceCap || k.stiffness*std::abs(a-cc) > k.forceCap;
                const double step = excess ? passive : std::max(passive,STEER_MAX_SPEED_MM_PER_S*dt);
                if (norm(motion) > step) {
                    target.position = c.actual.position + step*unit(motion);
                    overloaded = excess;
                }
            }
        }
        const Pose from = c.actual;
        // Contact archive 6. Unload a deflected spring at finite hand speed, even when
        // there is no longer a goal. A fresh command may still travel its steered step.
        // Rotation alone cannot unload a translational spring. In
        // particular acos(dot(q,q)) can be non-zero by round-off on
        // placement. Bound both coordinates while carrying a hold.
        const bool holding = bodyReaction_ && grasp && grasp->hand(slot).holding();
        if (unloadOnly_) {
            // Archive 8. Only limit the return of a spring deflected by an
            // obstacle. The ordinary tissue admittance keeps its own response.
            // A powered front can leave spring travel in air after separation.
            // Power-off removes the front constraint, not the stored deflection.
            const bool coast = number(scene_->instrument(h.instrument)->numbers,"rotaryUnloadRevision",1.) == 2.;
            if (!edge && ((c.contact && (c.stiff || c.tool || holding)) || (coast && any_nonzero(c.offset)))) {
                const double step = norm(command.position - (from.position + c.offset)) + params_.recoveryMmPerS*dt;
                const Vec3 travel = target.position - from.position;
                if (dot(travel,c.offset) > 0. && norm(travel) > step) {
                    target.position = from.position + step*unit(travel);
                    unloading_[slot] = true;
                }
                if (c.offsetAngle > 1e-8) {
                    const auto turn = turn_toward(from.quaternion, target.quaternion,
                                                  STEER_MAX_ANGULAR_DEG_PER_S*M_PI/180.*dt);
                    unloading_[slot] |= turn.angle > STEER_MAX_ANGULAR_DEG_PER_S*M_PI/180.*dt;
                    target.quaternion = turn.q;
                }
            }
        } else if (recover_ && (norm(c.offset) > 0. || c.offsetAngle > 0. || holding)) {
            const double travel = norm(target.position - from.position);
            const double step = std::min(STEER_MAX_SPEED_MM_PER_S * dt,
                std::max(2. * dt, norm(command.position - (from.position + c.offset))));
            if (travel > step && (!bodyReaction_ || holding || any_nonzero(c.offset)))
                target.position = from.position + (target.position - from.position) * (step / travel);
            if (c.offsetAngle > 0. || holding)
                target.quaternion = turn_toward(from.quaternion, target.quaternion,
                                                 STEER_MAX_ANGULAR_DEG_PER_S * M_PI / 180. * dt).q;
        }
        c.force = c.torque = c.offset = Vec3{};
        c.offsetAngle = 0.;
        c.limited = overloaded;
        c.contact = c.stiff = c.soft = c.tool = c.budgetHit = false;
        c.classes = 0;
        c.stop = {};
        c.stop.uneven = edge && !(grasp && grasp->attached(slot)) && !placed[static_cast<std::size_t>(slot)];
        c.deepestStiffMm = 0.;
        c.rows = c.mergedRows = 0;
        c.candidates = 0;
        const int other = 1 - slot;
        const auto* otherSolids = hands_[static_cast<std::size_t>(other)].tracking ? &posedSolids[static_cast<std::size_t>(other)] : nullptr;
        auto obstacles = parked;
        if (!parked.empty()) {
            if (otherSolids) obstacles.insert(obstacles.end(), otherSolids->begin(), otherSolids->end());
            otherSolids = &obstacles;
        }
        // The sweep in chunks of at most SWEEP_CHUNK_MM of travel, each with the stiff samples its motion can reach:
        // a command held far ahead of a blocked tool does not gather the material of its whole offset.
        std::vector<Sample> stiff;
        SweepCover cover;
        int nicks = 0;
        auto* cutting_ = world.find<Cutting>();
        Pose cur = from;
        for (int chunk = 0; chunk < 64; ++chunk) {
            const auto solids = tool_solids(shape, cur, aperture);
            const double reach = reach_of(solids, cur.position);
            const double travel = norm(target.position - cur.position) + reach * angle_between(cur.quaternion, target.quaternion);
            Pose goal = target;
            if (travel > SWEEP_CHUNK_MM) {
                const double f = SWEEP_CHUNK_MM / travel;
                goal.position = cur.position + (target.position - cur.position) * f;
                goal.quaternion = turn_toward(cur.quaternion, target.quaternion,
                                              angle_between(cur.quaternion, target.quaternion) * f).q;
            }
            // Ordinary one-chunk motions pay no skin cost. S7: every later chunk of the sweep reads the cover, also
            // when less than a chunk of travel remains (a tool sliding near its target); its filter is exact for any
            // travel up to a chunk, so the samples are the same.
            stiff = stiff_samples(world, solids, std::min(travel, SWEEP_CHUNK_MM),
                                  !freshSweep_ && chunk && (!longCover_ || travel > SWEEP_CHUNK_MM) ? &cover : nullptr);
            timing_.stiffSamples += static_cast<std::int64_t>(stiff.size());
            if (same(cur, goal) && stiff.empty() && !otherSolids) break;
            bool stopped = false;
            const Pose next = sweep(shape, aperture, cur, goal, target.position, stiff, otherSolids, c, &timing_.substeps, &stopped, unloading_[slot]);
            // Among moved bodies a chunk that gains under 2 % of what it asked for ends the tick's sweep: a shaft whose
            // turn a flap blocks crept by microns through all 64 chunks (18 ms).
            const double asked = moved_.empty() ? 0. : .02 * std::min(travel, SWEEP_CHUNK_MM);
            const bool progressed = !same(next, cur) &&
                norm(next.position - cur.position) + reach * angle_between(next.quaternion, cur.quaternion) >= asked;
            cur = next;
            // ``bladeRevision`` 2: a scrap beside the blade that the paid cut did not name, met as bone turns the blade aside, is
            // cut too when the hand has the force left (Cutting::nick), and the sweep goes on.
            if (nicks < 8 && (stopped || !progressed) && !same(cur, target)) {
                Pose ahead = target;
                const double far = norm(target.position - cur.position);
                if (far > .1) ahead.position = cur.position + (target.position - cur.position) * (.1 / far);
                ahead.quaternion = cur.quaternion;
                const auto met = tool_solids(shape, ahead, aperture);
                std::vector<Vec3> scraps;
                for (const auto& s : stiff) {
                    if (any_nonzero(s.face)) continue;
                    for (std::size_t i = 0; i < met.size(); ++i)
                        if (i < shape.parts.size() && gap(met[i], s, nullptr) < -params_.stiffToleranceMm &&
                            tool_flag(shape.parts[i].form) == ToolFlag::SharpEdge) { scraps.push_back(s.p); break; }
                }
                if (!scraps.empty() && cutting_ && cutting_->nick(world, slot, scraps, command.position - cur.position)) {
                    ++nicks;
                    cover = SweepCover();
                    continue;
                }
            }
            if (stopped || same(cur, target) || !progressed) break;
            if (params_.projectionRevision >= 5 && travel <= SWEEP_CHUNK_MM) {
                // A constrained slide can gain only roundoff, or alternate between
                // two faces without getting closer. Keep the admissible motion
                // already made. Never retry that projection 64 times in this tick.
                const double remaining = norm(target.position - cur.position) + reach * angle_between(cur.quaternion, target.quaternion);
                if (travel - remaining <= .02 * travel) break;
            }
        }
        // A reaction from the preceding solve can carry the tip clear
        // of soft tissue, too. Do not store a deflected hand in air.
        // Mark this after the sweep so its stiff checks remain intact.
        unloading_[slot] |= projected;
        c.actual = c.stop.swept = cur;
        c.stop.held = !same(cur, target);
        c.apertureForceN = 0.;
        if (aperture != h.aperture(shape)) {
            aperture = admit_aperture(world,slot,aperture,h.aperture(shape),c,otherSolids,stiff);
            if (aperture != entering[slot]) c.movedTick = tick;
        }
        posedSolids[static_cast<std::size_t>(slot)] = tool_solids(shape, c.actual, aperture);
        const Probe final = probe(posedSolids[static_cast<std::size_t>(slot)], stiff, nullptr, &c.actual);
        c.deepestStiffMm = std::max(0., final.depth);
        c.classes |= final.classes;
        if (final.nearest < params_.stiffToleranceMm) c.stiff = true;
        if (final.nearest < params_.stiffToleranceMm) c.stop.tissue = final.tissue;   // else what blocked the sweep: it stands clear
        c.movedMm = norm(c.actual.position - from.position);
        c.stop.still = c.movedMm + reach_of(posedSolids[static_cast<std::size_t>(slot)], c.actual.position) *
                                       angle_between(c.actual.quaternion, from.quaternion) <= STOP_STILL_MM;
        if (!same(c.actual, from)) c.movedTick = tick;
        // The coupling: the hand's force and torque on the tool, capped; the command is held at the cap's offset.
        Vec3 offset = command.position - c.actual.position;
        const double length = norm(offset);
        if (k.stiffness * length > k.forceCap) {
            offset = offset * (k.forceCap / (k.stiffness * length));
            h.position = c.actual.position + offset;
            c.limited = true;
        }
        // Only the angular spring at stiff contact changes. Keep the sweep,
        // free motion and the archived hand's coupling law identical.
        const auto spring_angle = c.stiff && number(scene_->instrument(h.instrument)->numbers, "handRollRevision", 1.) == 2.
            ? lean_angle : angle_between;
        double angle = spring_angle(command.quaternion, c.actual.quaternion);
        if (k.rotStiffness * angle > k.torqueCap) {
            h.quaternion = turn_toward(c.actual.quaternion, command.quaternion, k.torqueCap / k.rotStiffness).q;
            angle = spring_angle(h.quaternion, c.actual.quaternion);
            c.limited = true;
        }
        c.offset = offset;
        c.offsetAngle = angle;
        c.force = offset * k.stiffness;
        if (angle > 0.) {
            // The rotation taking the tool to the command, as an axis (world frame) times the angle.
            Quat rel = qmul(unit(h.quaternion), Quat{-c.actual.quaternion.x, -c.actual.quaternion.y,
                                                       -c.actual.quaternion.z, c.actual.quaternion.w});
            if (rel.w < 0.) rel = -rel;
            const Vec3 axis{rel.x, rel.y, rel.z};
            if (any_nonzero(axis)) c.torque = unit(axis) * (k.rotStiffness * angle);
        }
        c.contact = c.stiff || c.tool || c.apertureForceN > 0.;
        // The hand's outcome of this tick: the tool's own motion, and the cap when it bit.
        for (auto it = outcomes.rbegin(); it != outcomes.rend(); ++it) {
            if (it->slot != slot_name(slot)) continue;
            if (it->status == "refused") break;
            if (c.contact || c.limited || !same(c.actual, command)) it->movedMm = c.movedMm;
            if (c.limited) {
                it->status = "partial";
                it->reasonCode = CONTACT_FORCE_LIMIT;
            }
            break;
        }
    }
    // A body backed by anatomy can shorten the stiff sweep. Finish
    // that motion before creating a single soft row at either tip.
    if (rigid && tracking && rigid->admit_tools(world,dt)) {
        for (int slot : {LEFT, RIGHT}) if (hands_[slot].tracking) {
            const auto& shape = world.tool_shape(slot);
            posedSolids[slot] = tool_solids(shape,hands_[slot].actual,hands.hand[slot].aperture(shape));
        }
    }
    if (grasp && soft && (soft->free_soft() || grasp->whole_jaw())) for (int slot : {LEFT,RIGHT}) {
        if (hands_[slot].tracking && grasp->seat_jaws(world,slot)) {
            const auto& shape = world.tool_shape(slot);
            posedSolids[slot] = tool_solids(shape,hands_[slot].actual,hands.hand[slot].aperture(shape));
        }
    }
    name_instruments(posedSolids, parked, grasp);
    timing_.stiffMs = now_ms() - tStiff;
    // Soft rows of both hands, region by region (left rows first).
    const double tSoft = now_ms();
    if (soft && (tracking || std::find(ownsRows_.begin(), ownsRows_.end(), true) != ownsRows_.end())) {
        while (activeGids_.size() < soft->region_count()) activeGids_.emplace_back();
        sources_.assign(soft->region_count(), {});
        ranges_.assign(soft->region_count(), {0, 0, 0});
        if (ownsRows_.size() != soft->region_count()) ownsRows_.assign(soft->region_count(), false);
        for (std::size_t r = 0; r < soft->region_count(); ++r) {
            std::vector<ContactRow> rows;
            for (int slot = LEFT; slot <= RIGHT; ++slot) {
                ranges_[r][static_cast<std::size_t>(slot)] = rows.size();
                auto& c = hands_[static_cast<std::size_t>(slot)];
                if (c.tracking)
                    soft_rows(world, slot, static_cast<int>(r), rows, sources_[r], c, posedSolids[slot],
                              planes_for(static_cast<std::uint64_t>(slot), static_cast<int>(r)), static_cast<std::uint64_t>(slot));
            }
            ranges_[r][2] = rows.size();
            if (grasp) for (const auto& p : grasp->placed()) if (!p.attached) {
                const auto begin = rows.size();
                HandContact extra;
                soft_rows(world, p.owner, static_cast<int>(r), rows, sources_[r], extra,
                          tool_solids(scene_->instrument(p.instrument)->shape, p.pose, p.aperture),
                          planes_for(2 + p.id, static_cast<int>(r)), 2 + p.id);
                for (auto i = begin; i < rows.size(); ++i) sources_[r][i].placedId = p.id;
            }
            if (!rows.empty() || ownsRows_[r]) {
                soft->set_contacts(static_cast<int>(r), rows);
                ownsRows_[r] = !rows.empty();
            }
        }
        for (const auto& c : hands_) timing_.softCandidates += c.candidates;
    }
    // The planes of owners that made no rows this tick (a hand that left, a parked tool picked up) go with them.
    for (auto it = planes_.begin(); it != planes_.end();) {
        const auto owner = it->first.first;
        bool live = false;
        if (owner < 2) live = soft && hands_[static_cast<std::size_t>(owner)].tracking;
        else if (grasp && soft)
            for (const auto& p : grasp->placed()) live = live || (!p.attached && 2 + p.id == owner);
        it = live ? std::next(it) : planes_.erase(it);
    }
    for (auto it = scans_.begin(); it != scans_.end();) {
        const auto owner = it->first.first;
        bool live = false;
        if (owner < 2) live = soft && hands_[static_cast<std::size_t>(owner)].tracking;
        else if (grasp && soft)
            for (const auto& p : grasp->placed()) live = live || (!p.attached && 2 + p.id == owner);
        it = live ? std::next(it) : scans_.erase(it);
    }
    for (auto it = rowCache_.begin(); it != rowCache_.end();)
        it = scans_.count(it->first) ? std::next(it) : rowCache_.erase(it);
    timing_.softMs = now_ms() - tSoft;
    targets_ = {};
    timing_.ms = now_ms() - t0;
}

// The instruments each tool stands against, loaded or not, where both hands ended (``c.tool`` is state and stays what the sweep found).
void Contact::name_instruments(const std::array<std::vector<ToolSolid>, 2>& posed, const std::vector<ToolSolid>& parked, const Grasp* grasp) {
    for (int slot : {LEFT, RIGHT}) {
        const int other = 1 - slot;
        if (!hands_[slot].tracking || (parked.empty() && !hands_[other].tracking)) continue;
        auto obstacles = parked;
        if (hands_[other].tracking) obstacles.insert(obstacles.end(), posed[other].begin(), posed[other].end());
        const Probe rest = probe(posed[slot], {}, &obstacles, &hands_[slot].actual);
        auto& met = hands_[slot].stop.tool;
        if (rest.toolGap < params_.stiffToleranceMm) met = rest.tool;
        for (auto& m : met) if (m.kind == Met::Tool && grasp && grasp->attached(other)) m.kind = Met::PlacedTool;
    }
}

void Contact::after_families(World& world, double) {
    const double t0 = now_ms();
    auto* soft = world.find<Soft>();
    const auto* grid = world.find<MaterialGrid>();
    const auto* grasp = world.find<Grasp>();
    const auto* rigid = world.find<Rigid>();
    // The sweep does not see free pieces. Where one stopped the tool short of the sweep's end (Rigid moved it back), what the sweep
    // named was not reached: take the names where the tool stands.
    std::array<std::vector<ToolSolid>, 2> posed;
    std::array<bool, 2> back{};
    for (int slot : {LEFT, RIGHT}) {
        auto& c = hands_[slot];
        if (!c.tracking) continue;
        posed[slot] = tool_solids(world.tool_shape(slot), c.actual, world.hands().hand[slot].aperture(world.tool_shape(slot)));
        if (!(back[slot] = rigid && c.stop.loose && !same(c.stop.swept, c.actual))) continue;
        c.stop.tool = {};
        c.stop.tissue = probe(posed[slot], stiff_samples(world, posed[slot], 0.), nullptr, &c.actual).tissue;
    }
    if (back[LEFT] || back[RIGHT]) name_instruments(posed, parked_solids(*scene_, grasp), grasp);
    std::array<Vec3, 2> force{}, torque{};
    std::array<double, 2> peak{};
    std::array<StopWitness, 2> soft_point{};
    std::array<std::uint32_t, 2> classes{0, 0};
    if (soft && grid)
        for (std::size_t r = 0; r < ranges_.size() && r < soft->region_count(); ++r) {
            if (ranges_[r][2] == 0) continue;
            const auto& report = soft->report(static_cast<int>(r));
            if (report.contactForces.size() != sources_[r].size()) continue;   // the rows were replaced by someone else
            for (int slot = LEFT; slot <= RIGHT; ++slot) {
                const auto& c = hands_[static_cast<std::size_t>(slot)];
                const auto end = slot == LEFT ? ranges_[r][1] : ranges_[r][2];
                // The normals are those of the rows set this tick (kept by the soft family in row order).
                for (auto i = ranges_[r][static_cast<std::size_t>(slot)]; i < end; ++i) {
                    const double f = report.contactForces[i];
                    if (!(f > 0.)) continue;
                    auto& src = sources_[r][i];
                    if (params_.lawRevision == 4) src.world = soft->contact_position(static_cast<int>(r), i);
                    if (f > peak[slot]) {
                        peak[slot] = f;
                        soft_point[slot] = {{grid->label(src.cell), Met::Limit}, src.world};
                    }
                    const Vec3 on_tool = src.normal * (-f);
                    force[static_cast<std::size_t>(slot)] = force[static_cast<std::size_t>(slot)] + on_tool;
                    torque[static_cast<std::size_t>(slot)] =
                        torque[static_cast<std::size_t>(slot)] + cross(src.world - c.actual.position, on_tool);
                    const int cls = grid->material_class(src.cell);
                    if (cls >= 0) classes[static_cast<std::size_t>(slot)] |= 1u << static_cast<unsigned>(cls);
                }
            }
        }
    for (int slot = LEFT; slot <= RIGHT; ++slot) {
        auto& c = hands_[static_cast<std::size_t>(slot)];
        const auto s = static_cast<std::size_t>(slot);
        const double change = norm(force[s] - c.softForce);
        c.softForce = force[s];
        c.softTorque = torque[s];
        const double push = norm(force[s]);
        if (push > 0.) {
            c.soft = c.contact = true;
            c.classes |= classes[s];
            const Vec3 d = force[s] * (-1. / push);
            if (c.lastPushValid) {
                // The secant along the current reaction direction.
                const double da = dot(c.actual.position - c.lastPosition, d);
                if (params_.projectionRevision >= 5 && !world.hands().hand[s].goal) {
                    const double travel = norm(c.actual.position - c.lastPosition);
                    if (travel > 1e-4) c.stiffnessEstimate = change / travel;
                } else if (std::fabs(da) > 1e-4) {
                    const double K = (push - c.lastPush) / da;
                    if (K > 0. && std::isfinite(K)) c.stiffnessEstimate = K;
                }
            }
            c.lastPush = push;
            c.lastPushValid = true;
        } else {
            // Projection 3: a tool in air is a measured point too (no push, here), so the first touch has a tangent. Without
            // one the balance threw a cutter back out of the tissue squeezed between it and a retractor, 2 mm every other tick.
            c.stiffnessEstimate = 0.;
            c.lastPush = 0.;
            c.lastPushValid = params_.projectionRevision >= 3;
        }
        if (releasing_[s]) {
            releasing_[s] = false;
            // The first passive recoil can wind the spring straight back up. Yield through
            // that solve only, keeping the actual pose, soft reaction and next input intact.
            auto& hand = world.hands().hand[s];
            if (!hand.goal && hand.inserted && c.tracking && hand.instrument == c.instrument) {
                hand.position = c.actual.position;
                c.offset = c.force = {};
            }
        }
        if (unloading_[slot] && !c.contact) {
            // A spring unloaded over an edge has no reaction in air. Continue
            // steering from the admitted pose, without a stored jump next tick.
            auto& hand = world.hands().hand[slot];
            hand.position = c.actual.position;
            hand.quaternion = c.actual.quaternion;
            c.offset = c.force = c.torque = {};
            c.offsetAngle = 0.;
            c.limited = false;
        }
        c.lastPosition = c.actual.position;
        // End an in-place finger request when contact has arrested it.
        // Do not retry it forever or stop an independent pose/press stroke.
        auto& h = world.hands().hand[slot];
        if (grasp && h.goal && h.goal->status == GoalStatus::Active && h.goal->spec.kind == GoalKind::Move &&
            h.goal->spec.finger_target() && !h.goal->spec.apply && (c.limited || grasp->hand(slot).holding())) {
            const auto& spec = h.goal->spec;
            const auto& shape = world.tool_shape(slot);
            const double end = h.aperture(shape), start = grasp->prior_opening(slot, shape, end);
            if (std::abs(end - start) < 1e-9 && std::abs(number(spec.parameters, "jawOpeningMm", end) - end) > 1e-9 &&
                norm(spec.pose.position - h.position) <= STEER_POSITION_EPS_MM &&
                turn_toward(h.quaternion, spec.pose.quaternion, 0.).angle <= STEER_ANGLE_EPS_RAD)
                h.goal->finish(GoalStatus::Partial, CONTACT_FORCE_LIMIT);
        }
        // What the stiff contacts push with, together. Contact is a motion constraint without a force of its own: a tool that got where
        // hand and tissue balance is pushed by nothing else, and one held short of it AND still carries the rest of the balance on
        // them. In every other case (moving along, the tissue's push still changing, a free piece's, an edge's, jaws', a placing
        // arm's share) the rest holds something else too and the force is UNKNOWN. So it is where they hold a turn: the force that
        // answers the hand's torque acts at a lever the engine does not solve for, and the spring's stretch does not contain it.
        auto& stop = c.stop;
        const auto named = [](const Ends& e) { return e[0].kind != Met::None || e[1].kind != Met::None; };
        const bool stiff = named(stop.tissue) || named(stop.tool);
        if (!stiff) stop.forceN = 0.;
        else if (!stop.loose && !stop.uneven && !(grasp && grasp->attached(slot))) {
            const bool turned = reach_of(posed[s], c.actual.position) * c.offsetAngle > STOP_STILL_MM;
            if (!stop.held) stop.forceN = 0.;
            else if (stop.still && !turned && change <= STOP_STEADY_N) stop.forceN = norm(c.force + c.softForce);
        }
        if (stop.loose && rigid) {
            std::array<bool, 2> at{};
            std::array<std::optional<Vec3>, 2> points;
            const Vec3 axis = rotate(c.actual.quaternion, Vec3{0., 0., 1.});
            for (const auto& j : rigid->impulses())
                if (j.b == TOOL_OBSTACLE + static_cast<std::uint32_t>(slot)) {
                    const int end = dot(c.actual.position - j.point, axis) > STOP_TIP_MM;
                    at[end] = true;
                    points[end] = j.point;
                }
            at[0] = at[0] || !at[1];
            // The piece that stopped the tool goes before anatomy at the same end; one only pushed along does not.
            for (int end : {0, 1}) if (at[end] && (back[s] || stop.tissue[end].kind == Met::None)) stop.tissue[end] = {{0, Met::Loose}, points[end]};
        } else if (!stiff && c.limited) {
            if (peak[s] > 0.) stop.tissue[0] = soft_point[s];
            else stop.tissue[0].kind = Met::Limit;
        }
    }
    timing_.reactionMs = now_ms() - t0;
    timing_.ms += timing_.reactionMs;
}

}  // namespace resectionlab::physics
