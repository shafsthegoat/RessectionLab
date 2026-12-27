#include "grasp.hpp"

#include "contact.hpp"
#include "rigid.hpp"
#include "soft.hpp"

#include <limits>
#include <set>

namespace resectionlab::physics {
namespace {

double number(const NumericMap& values, const char* key, double fallback) {
    for (const auto& [name, value] : values) if (name == key) return std::max(0., value);
    return fallback;
}

Quat inverse(Quat q) { return {-q.x, -q.y, -q.z, q.w}; }
Vec3 local(Pose pose, Vec3 p) { return rotate(inverse(unit(pose.quaternion)), p - pose.position); }
Vec3 global(Pose pose, Vec3 p) { return pose.position + rotate(unit(pose.quaternion), p); }

// Negative constraint ids, interleaved by hand, reserved for the resident grips.
std::int64_t spring(int slot, std::size_t i) { return -1 - slot - 2 * static_cast<std::int64_t>(i); }

std::int64_t element(const MaterialGrid& grid, const Scene& scene, std::int64_t cell, int edge) {
    const auto [i,j,k] = grid.index(cell);
    const auto& shape = scene.shape();
    return (i/edge * ((shape[1]+edge-1)/edge) + j/edge) * ((shape[2]+edge-1)/edge) + k/edge;
}

struct Sample {
    std::int64_t cell;
    int sub, region;
    Vec3 position;
};

// Bound the rest-space search by the last displacement, including material pulled above the old surface.
// Invert at the centre for the deformed patch. Verify individual sample centres by forward mapping, even
// where rest_of cannot invert a fold or starts outside the mesh.
std::vector<Sample> candidates(World& world, Vec3 centre, double radius) {
    const auto& grid = *world.find<MaterialGrid>();
    auto* soft = world.find<Soft>();
    std::vector<std::vector<std::int64_t>> active;
    double reach = radius;
    if (soft) for (int r = 0; r < static_cast<int>(soft->region_count()); ++r) {
        active.push_back(soft->active(r));
        std::vector<std::uint8_t> ok;
        const auto rest = soft->rest_of(r, {centre}, &ok);
        if (ok[0]) reach = std::max(reach, radius + norm(centre - rest[0]));
        std::vector<Vec3> displacement;
        soft->nodes(r, nullptr, nullptr, &displacement, nullptr);
        for (auto u : displacement) reach = std::max(reach, radius + norm(u));
    }
    Solid search;
    search.capsule = {centre, centre, reach};
    std::vector<Sample> samples;
    std::vector<std::vector<Vec3>> rest(active.size());
    for (const auto& [cell, bits] : grid.samples_inside(search)) {
        if (grid.owner(cell)) continue;
        int region = -1;
        for (int r = 0; r < static_cast<int>(active.size()); ++r) {
            const auto& in = soft->region_input(r);
            if (std::binary_search(in.labels.begin(), in.labels.end(), grid.label(cell)) &&
                std::binary_search(active[r].begin(), active[r].end(), element(grid, world.scene(), cell, in.cellsPerElement))) {
                region = r;
                break;
            }
        }
        for (int sub = 0; sub < GRID_SAMPLES; ++sub) if ((bits >> sub) & 1) {
            const auto p = grid.sample_centre(cell, sub);
            samples.push_back({cell, sub, region, p});
            if (region >= 0) rest[region].push_back(p);
        }
    }
    for (int r = 0; r < static_cast<int>(active.size()); ++r) {
        const auto moved = soft->deformed(r, rest[r]);
        std::size_t n = 0;
        for (auto& s : samples) if (s.region == r) s.position = moved[n++];
    }
    return samples;
}

// Recover the translation from source to body coordinates from the two volume centroids. This works
// for relocated bodies and unequal densities because *both* centroids use volume, independent of mass.
Vec3 body_origin(const RigidBody& b, const MaterialGrid& grid) {
    Vec3 source, centred;
    double count = 0., volume = 0.;
    for (const auto& [cell, bits] : b.cells)
        for (int sub = 0; sub < GRID_SAMPLES; ++sub) if ((bits >> sub) & 1) {
            source = source + grid.sample_centre(cell, sub);
            ++count;
        }
    for (const auto& part : b.parts) {
        const auto h = part.box.half;
        const double v = h.x*h.y*h.z;
        centred = centred + v*part.box.centre;
        volume += v;
    }
    return (1./count)*source - (1./volume)*centred;
}

void set_aperture(Hand& hand, double aperture) {
    auto it = std::lower_bound(hand.parameters.begin(), hand.parameters.end(), "jawOpeningMm",
        [](const auto& x, const char* key) { return x.first < key; });
    if (it != hand.parameters.end() && it->first == "jawOpeningMm") it->second = aperture;
    else hand.parameters.insert(it, {"jawOpeningMm", aperture});
}

Outcome* control(World& world, int slot) {
    auto& out = world.pending().outcomes;
    for (auto it = out.rbegin(); it != out.rend(); ++it)
        if (it->slot == slot_name(slot) && it->operation != "exchange" && it->operation != "extract")
            return it->status == "refused" ? nullptr : &*it;
    return nullptr;
}

std::ptrdiff_t held_in(const Grip& g, const std::map<std::int64_t, std::uint64_t>& bits) {
    return std::count_if(g.points.begin(), g.points.end(), [&](const auto& p) {
        const auto it = bits.find(p.cell);
        return it != bits.end() && ((it->second >> p.sub) & 1u);
    });
}

void finish(Hand& hand, Outcome& outcome, const std::string& reason) {
    if (!reason.empty()) {
        outcome.status = "refused";
        outcome.reasonCode = reason;
    }
    if (hand.goal) hand.goal->finish(outcome.status == "partial" ? GoalStatus::Partial :
        reason.empty() ? GoalStatus::Done : GoalStatus::Refused, outcome.reasonCode);
}

// The line between two jaws from their roots to their tips (it does not depend on their opening) and the reach of their faces
// from it, in the tool's frame.
struct Faces {
    Vec3 root, run;
    double radius = 0.;
    double station(Vec3 x) const { return any_nonzero(run) ? std::clamp(dot(x-root, run)/dot(run, run), 0., 1.) : 1.; }
    bool cover(Vec3 x, Vec3 axis) const {
        const auto off = x-(root+station(x)*run);
        return norm(off-dot(off, axis)*axis) <= radius+1e-9;
    }
};

Faces faces_of(const ToolShape& shape) {
    const ToolPart* jaws[2]{};
    int n = 0;
    for (const auto& part : shape.parts) if (tool_flag(part.form) == ToolFlag::Jaw && n < 2) jaws[n++] = &part;
    if (n < 2) return {};
    const auto &a = *jaws[0], &b = *jaws[1];
    const double wide = shape.maxAperture;
    const Vec3 root = .5*(a.a0+wide*a.a1+b.a0+wide*b.a1), tip = .5*(a.b0+wide*a.b1+b.b0+wide*b.b1);
    return {root, tip-root, std::min(a.radius, b.radius)};
}

// The held patch in the tool's frame: its middle, and the mean distance and mean square distance from there across the closing
// direction.
struct Patch { Vec3 at; double arm = 0., square = 0.; };

Patch patch_of(const Grip& g) {
    Patch out;
    if (g.points.empty()) return out;
    const double part = 1./g.points.size();
    for (const auto& p : g.points) out.at = out.at + part*g.at(p);
    for (const auto& p : g.points) {
        const auto r = g.at(p)-out.at;
        const auto across = r-dot(r, g.axis)*g.axis;
        out.arm += part*norm(across);
        out.square += part*dot(across, across);
    }
    return out;
}

// What the jaws can pass on. Along the closing direction: their clamping force. Across it: friction on it, of one face alone, for
// a pull along the closing direction can unload the other, and no more than shears the material as far as the faces ``reach``:
// beyond that it is not between them. About it: the friction couple of an even pressure, less what the
// shear of the last step uses (the friction limit surface as an ellipse, Howe and Cutkosky 1996). Tilting: the pressure moved
// to the mean radius of the patch.
HoldLimit limit_of(const Grip& g, const Patch& patch, double reach) {
    const double shear = std::min(g.friction*g.clamp, g.stiffness*reach), used = shear > 0. ? std::min(1., g.tangential/shear) : 1.;
    HoldLimit out;
    out.axis = g.axis;
    out.along = g.clamp;
    out.across = shear;
    out.twist = shear*patch.arm*std::sqrt(1.-used*used);
    out.tilt = g.clamp*patch.arm;
    return out;
}

void write_point(Writer& w, const GripPoint& p) {
    w.i64(p.cell); w.u32(p.sub); w.i64(p.region); w.vec3(p.local);
}

GripPoint read_point(Reader& r, const Scene& scene) {
    GripPoint p;
    p.cell = r.i64(); p.sub = static_cast<int>(r.u32()); p.region = static_cast<int>(r.i64()); p.local = r.vec3();
    if (p.cell < 0 || static_cast<std::size_t>(p.cell) >= scene.labels().size() || p.sub < 0 || p.sub >= GRID_SAMPLES ||
        p.region < -2 || (p.region >= 0 && (!scene.soft() || static_cast<std::size_t>(p.region) >= scene.soft()->regions.size())))
        throw std::invalid_argument("PHYSICS_ARCHIVE_INVALID: grip point");
    return p;
}

}  // namespace

void Grasp::before_hands(World& world, double) {
    carried_ = {};
    for (int slot : {LEFT, RIGHT}) {
        const auto& hand = world.hands().hand[slot];
        previousShape_[slot] = &world.tool_shape(slot);
        previous_[slot] = hand.aperture(*previousShape_[slot]);
    }
}

void Grasp::set_opening(World& world, int slot, double aperture) {
    set_aperture(world.hands().hand[slot],aperture);
}

// The face-to-face gap at each station of a pair of blunt working parts.
// Intersect the retained, deformed material with the open pair only once.
// The aperture sweep can then test that same patch at every substep.
std::function<double(double)> Grasp::closing_load(World& world, int slot, double opened) const {
    const auto& shape = world.tool_shape(slot);
    const auto& hand = world.hands().hand[slot];
    const auto& numbers = scene_.instrument(hand.instrument)->numbers;
    const double k = number(numbers, "gripStiffnessNPerMm", 0.);
    const auto pose = world.tool_pose(slot);
    const ToolPart* part[2]{};
    int n = 0;
    for (const auto& p : shape.parts) {
        const auto flag = tool_flag(p.form);
        if (flag != ToolFlag::Jaw && flag != ToolFlag::Electrode) continue;
        if (n == 2) return {};
        part[n++] = &p;
    }
    if (n != 2) return {};
    const auto& a = *part[0];
    const auto& b = *part[1];
    const auto ar = a.a0 + opened*a.a1, br = b.a0 + opened*b.a1;
    const auto at = a.b0 + opened*a.b1, bt = b.b0 + opened*b.b1;
    const auto root = .5*(ar+br), tip = .5*(at+bt), mid = .5*(root+tip), span = tip-root;
    const double radius = std::min(a.radius,b.radius), radii = a.radius+b.radius;
    const double reach = std::max({norm(ar-mid),norm(br-mid),norm(at-mid),norm(bt-mid)}) + radius;
    const auto sp = scene_.spacing();
    const double ds = std::min({sp.x,sp.y,sp.z})/GRID_N;
    const int count = std::max(1,int(std::ceil(norm(span)/ds)));
    struct Slice {
        Vec3 base, slope;
        double lo = 0., hi = 0., width = 0., area = 0.;
        int samples = 0;
    };
    std::vector<Slice> patch(count+1);
    for (int i=0; i<=count; ++i) {
        auto& s = patch[i];
        const double t = double(i)/count;
        s.base = (1.-t)*(b.a0-a.a0)+t*(b.b0-a.b0);
        s.slope = (1.-t)*(b.a1-a.a1)+t*(b.b1-a.b1);
    }
    for (const auto& sample : candidates(world,global(pose,mid),reach)) {
        const auto x = local(pose,sample.position)-root;
        const double t = any_nonzero(span) ? std::clamp(dot(x,span)/dot(span,span),0.,1.) : 0.;
        auto& s = patch[std::lround(t*count)];
        const auto extent = s.base + opened*s.slope;
        const double w = norm(extent)-radii;
        if (!(w > 0.)) continue;
        const auto axis = unit(extent);
        const auto offset = x-t*span;
        const double d = dot(offset,axis);
        if (std::abs(d) > .5*w || norm(offset-d*axis) > radius) continue;
        s.lo = s.samples ? std::min(s.lo,d) : d;
        s.hi = s.samples ? std::max(s.hi,d) : d;
        ++s.samples;
    }
    double area = 0.;
    for (auto& s : patch) if (s.samples) {
        s.width = std::min(norm(s.base+opened*s.slope)-radii,s.hi-s.lo+ds);
        s.area = s.samples/s.width;  // retained volume / width, common voxel volume cancels
        area += s.area;
    }
    if (!area) return {};
    // ASSUMED incompressible uniaxial squeeze. Energy per patch is
    // k*w^2*(lambda^2 + 2/lambda - 3)/6, so the small-compression
    // slope of the complete patch is its declared grip stiffness k.
    return [patch=std::move(patch),k,area,radii](double aperture) {
        double force = 0.;
        for (const auto& s : patch) if (s.samples) {
            const double gap = norm(s.base+aperture*s.slope)-radii;
            if (gap >= s.width) continue;
            if (gap <= 0.) return std::numeric_limits<double>::infinity();
            const double ratio = gap/s.width;
            force += k*(s.area/area)*s.width*(1./(ratio*ratio)-ratio)/3.;
        }
        return force;
    };
}

std::string Grasp::close(World& world, int slot, double previous, bool bodiesOnly) {
    const auto& h = world.hands().hand[slot];
    const auto& shape = world.tool_shape(slot);
    const auto& grid = *world.find<MaterialGrid>();
    auto& rigid = *world.find<Rigid>();
    const auto pose = world.tool_pose(slot);
    const ToolPart* jaws[2]{};
    int n = 0;
    for (const auto& part : shape.parts)
        if (tool_flag(part.form) == ToolFlag::Jaw && n < 2) jaws[n++] = &part;
    if (n < 2) return "UNSUPPORTED_OPERATION_FOR_TOOL";
    if (!h.inserted) return "TOOL_NOT_INSERTED";

    // The swept gap between the two facing tip discs, never the shaft or a predeclared grip site.
    const double aperture = std::clamp(h.aperture(shape), shape.minAperture, shape.maxAperture);
    if ((whole_jaw() || aperture > shape.minAperture) && aperture >= previous) return "JAWS_NOT_CLOSING";
    const double opened = std::clamp(previous, aperture, shape.maxAperture);
    const auto a = jaws[0]->b0 + opened*jaws[0]->b1, b = jaws[1]->b0 + opened*jaws[1]->b1;
    const double radius = std::min(jaws[0]->radius, jaws[1]->radius);
    const Vec3 direction = any_nonzero(b-a) ? b-a : jaws[1]->b1-jaws[0]->b1;
    if (!any_nonzero(direction)) return "NO_MATERIAL_BETWEEN_JAWS";
    const Vec3 axis = unit(direction), mid = .5*(a+b), centre = global(pose, mid);
    const double half = std::max(radius, .5*norm(b-a));
    const double reach = std::hypot(half, radius);
    // Revision 2: the gap between the jaws at every station from their roots to their tips, as closing_load sees it.
    const bool whole = whole_jaw(), pinch = whole && number(scene_.instrument(h.instrument)->numbers, "apertureRevision", 1.) != 2.;
    const auto ar = jaws[0]->a0 + opened*jaws[0]->a1, br = jaws[1]->a0 + opened*jaws[1]->a1;
    const Vec3 root = whole ? .5*(ar+br) : mid, run = mid-root, middle = .5*(root+mid);
    const double searched = whole ? std::hypot(std::max(half, .5*norm(br-ar)), radius)+.5*norm(run) : reach;
    const Faces along{root, run, radius};
    auto between = [&](Vec3 p) {
        const Vec3 l = local(pose, p);
        const double t = whole ? along.station(l) : 1.;
        const double gap = whole ? std::max(radius, .5*norm((1.-t)*(br-ar)+t*(b-a))) : half;
        const Vec3 x = whole ? l-(root+t*run) : l-mid;
        const double d = dot(x, axis);
        return std::fabs(d) <= gap && norm(x-d*axis) <= radius;
    };
    Grip g;
    g.instrument = h.instrument;
    g.kind = "jaw";
    g.axis = axis;
    const auto& params = world.scene().instrument(h.instrument)->numbers;
    g.stiffness = number(params, "gripStiffnessNPerMm", .1);
    const double cap = number(params, "gripForceCapN", 1.);
    g.clamp = std::min(cap, number(h.parameters, "gripForceN", cap));
    if (!(g.clamp > 0. && g.stiffness > 0.)) return "NO_CLAMP_FORCE";
    double lo = half, hi = -half;
    auto add = [&](const Sample& s) {
        const Vec3 x = local(pose, s.position);
        const Vec3 line = whole ? root+along.station(x)*run : mid;
        lo = std::min(lo, dot(x-line, axis));
        hi = std::max(hi, dot(x-line, axis));
        g.points.push_back({s.cell, s.sub, s.region, x});
    };
    for (const auto& [id, body] : rigid.bodies()) {
        if (norm(body.pose.position-centre) > body.radius+std::max(reach, searched)+norm(run)) continue;
        if (!body.instrument.empty()) {
            // A released assembly has no grid cells. Intersect the jaw sweep with
            // each cylindrical shank, including the two spherical end caps.
            if (body.motion != Motion::Dynamic) continue;
            const Vec3 line = rotate(pose.quaternion, axis);
            for (const auto& part : body.parts) {
                const auto& c = part.capsule;
                const Vec3 a = global(body.pose, c.a), d = global(body.pose, c.b)-a;
                const Vec3 p = a + (any_nonzero(d) ? std::clamp(dot(centre-a,d)/dot(d,d), 0., 1.) : 0.)*d;
                const Vec3 delta = p-centre;
                const double offset = dot(line,delta);
                if (norm(delta-line*offset) > radius+c.radius || std::abs(offset) > c.radius ||
                    c.radius+std::abs(offset) > half || aperture > 2*c.radius) continue;
                g.body = id;
                g.material = "instrument";
                g.thickness = 2*c.radius;
                g.friction = body.friction;
                g.relative = {local(pose, body.pose.position), qmul(inverse(unit(pose.quaternion)), body.pose.quaternion)};
                rigid.set_gripped(id, true);
                grips_[slot] = std::move(g);
                return {};
            }
            continue;
        }
        if (body.cells.empty()) continue;
        const auto origin = body_origin(body, grid);
        for (const auto& [cell, bits] : body.cells)
            for (int sub = 0; sub < GRID_SAMPLES; ++sub) if ((bits >> sub) & 1 && grid.occupied(cell, sub)) {
                const Vec3 p = global(body.pose, grid.sample_centre(cell, sub)-origin);
                if (between(p)) add({cell, sub, -1, p});
            }
        if (g.points.empty()) continue;
        if (pinch) {
            press(world, slot, g, aperture);
            if (g.points.empty()) { g.beside.clear(); continue; }
        }
        if (rigid.linked(id)) return "BODY_ATTACHED";
        if (body.motion != Motion::Dynamic) return "BODY_NOT_FREE";
        g.body = id;
        g.relative = {local(pose, body.pose.position), qmul(inverse(unit(pose.quaternion)), body.pose.quaternion)};
        break;
    }
    if (!g.body && bodiesOnly) return "NO_MATERIAL_BETWEEN_JAWS";
    if (!g.body && pinch && !grips_[slot].beside.empty()) {
        // The jaws are closing on this tissue. They push it before they hold it: its thickness is the one it had between them open.
        g.beside = grips_[slot].beside;
        g.beside.erase(std::remove_if(g.beside.begin(), g.beside.end(), [&](const auto& p) {
            return !grid.occupied(p.cell, p.sub) || grid.owner(p.cell); }), g.beside.end());
    } else if (!g.body) for (const auto& sample : candidates(world, whole ? global(pose, middle) : centre, searched))
        if (between(sample.position)) add(sample);
    if (!g.body && pinch) press(world, slot, g, aperture);
    if (g.points.empty()) {
        if (pinch && closing_[slot]) grips_[slot].beside = std::move(g.beside);
        return "NO_MATERIAL_BETWEEN_JAWS";
    }
    weakest(g, grid);
    const auto sp = world.scene().spacing();
    const double ds = std::min({sp.x,sp.y,sp.z})/GRID_N;
    if (pinch) {
        g.asked = closing_[slot] ? asked_[slot] : aperture;
        set_aperture(world.hands().hand[slot], g.thickness);
        grips_[slot] = std::move(g);
        return {};
    }
    g.thickness = hi-lo+ds;
    // With pressure admission the hand reports centre-line distance.
    // Compare the two inside faces, then retain that same seated distance.
    const bool seated = admitted(g);
    if (seated) g.thickness += jaws[0]->radius+jaws[1]->radius;
    const auto cups = number(params,"cupSeatRevision",1.);
    const bool centred = lo <= .5*ds && hi >= -.5*ds;
    if ((!g.body || cups != 3.) && (aperture > g.thickness || !centred)) return "NO_MATERIAL_BETWEEN_JAWS";
    if (seated) g.thickness = aperture;
    if (g.body && (cups == 2. || cups == 3.)) {
        // Rigid purchase requires both cups on opposed faces of this same free piece. Stop
        // at the first cup's contact. Allow half a sample of uncertainty at the other cup.
        double seat[2]{aperture,aperture};
        bool sticks[2]{};
        bool hit[2]{};
        for (int i : {0,1}) {
            const auto& j = *jaws[i];
            const auto start = global(pose,j.b0+opened*j.b1), end = global(pose,j.b0+aperture*j.b1);
            const auto travel = rigid.body(g.body).pad_travel({start,end,j.radius},g.friction,
                                                          cups == 3. ? &sticks[i] : nullptr);
            if (!travel) {
                if (cups == 2.) return "NO_MATERIAL_BETWEEN_JAWS";
                continue;
            }
            hit[i] = true;
            seat[i] = opened + *travel*(aperture-opened);
        }
        g.thickness = std::max(seat[0],seat[1]);
        if (cups == 3.) {
            if (!hit[0] && !hit[1]) return "NO_MATERIAL_BETWEEN_JAWS";
            set_aperture(world.hands().hand[slot],g.thickness);
            const int first = seat[0] > seat[1] ? 0 : 1;
            const auto& j = *jaws[first];
            const auto difference = norm(j.b1)*std::abs(seat[0]-seat[1]);
            if (!centred || !sticks[0] || !sticks[1] || difference > .5*ds) {
                if (sticks[first] && difference > .5*ds) {
                    const auto n = rotate(pose.quaternion,-1.*unit(j.b1));
                    const auto p = global(pose,j.b0+g.thickness*j.b1) + j.radius*n;
                    rigid.press_pad(slot,g.body,p,n,.5*difference,g.clamp);
                }
                return "NO_MATERIAL_BETWEEN_JAWS";
            }
        }
        for (int i : {0,1}) if ((g.thickness-seat[i])*norm(jaws[i]->b1) > .5*ds)
            return "NO_MATERIAL_BETWEEN_JAWS";
        set_aperture(world.hands().hand[slot],g.thickness);
    }
    if (g.body) { if (!whole) rigid.set_gripped(g.body, true); }
    else if (const auto* soft = world.find<Soft>(); !whole && !seated && soft && soft->free_soft()) {
        // Aperture drives jaw centre lines. Stop their inside faces at the
        // measured patch, without exceeding the sweep that captured it.
        const auto slope = dot(jaws[1]->b1-jaws[0]->b1,axis);
        if (slope>0. && std::all_of(g.points.begin(),g.points.end(),[&](const auto& point) {
            return point.region >= 0 && soft->mobile_component(point.region,grid.sample_centre(point.cell,point.sub)) >= 0;
        })) {
            const auto base = dot(jaws[1]->b0-jaws[0]->b0,axis);
            g.thickness = std::clamp((g.thickness+jaws[0]->radius+jaws[1]->radius-base)/slope,aperture,opened);
            set_aperture(world.hands().hand[slot],g.thickness);
        }
    }
    grips_[slot] = std::move(g);
    return {};
}

void Grasp::release(World& world, int slot, const std::string& reason, const char* ending) {
    auto& g = grips_[slot];
    if (g.holding()) world.pending().holdEnds.push_back({slot_name(slot), g.kind, g.instrument,
                                                        reason.empty() ? ending : reason});
    if (g.body) {
        auto& rigid = *world.find<Rigid>();
        if (rigid.bodies().count(g.body)) {
            rigid.set_gripped(g.body, false);
            if (revision_ >= 6 && rigid.body(g.body).instrument.empty()) leaving_[slot].push_back(g.body);
        }
    }
    for (std::size_t i = 0; i < g.points.size(); ++i)
        if (g.points[i].region >= 0) world.find<Soft>()->remove(g.points[i].region, spring(slot, i));
    g.points.clear();
    g.body = 0;
    g.kind.clear();
    g.reason = reason;
    if (reason.empty()) g = {};
}

void Grasp::set_grip_revision(std::uint32_t revision) {
    if (revision < 1 || revision > 2) throw std::invalid_argument("PHYSICS_GRASP_INVALID: grip revision");
    if (grip_revision() == revision) return;
    for (int slot : {LEFT, RIGHT}) if (grips_[slot].holding() || opened_[slot] > 0. || !leaving_[slot].empty())
        throw std::invalid_argument("PHYSICS_GRASP_INVALID: a hand holds, closes or still stands in what it let go");
    revision_ = revision == 2 ? 7 : 5;
}

bool Grasp::sucks(const std::map<std::int64_t, std::uint64_t>& bits) const {
    return std::any_of(grips_.begin(), grips_.end(), [&](const Grip& g) { return g.kind != "jaw" && held_in(g, bits); });
}

std::array<int, 2> Grasp::takers(const std::vector<const std::map<std::int64_t, std::uint64_t>*>& pieces) const {
    std::array<int, 2> out{-1, -1};
    for (int slot : {LEFT, RIGHT}) {
        const auto& g = grips_[slot];
        if (g.kind != "jaw" || g.body) continue;
        auto rest = static_cast<std::ptrdiff_t>(g.points.size()), most = std::ptrdiff_t(0);
        for (std::size_t i = 0; i < pieces.size(); ++i) {
            const auto n = held_in(g, *pieces[i]);
            rest -= n;
            if (n > most) most = n, out[slot] = static_cast<int>(i);
        }
        if (most < rest) out[slot] = -1;
    }
    return out;
}

double Grasp::closing_speed(const std::string& instrument) const {
    return number(scene_.instrument(instrument)->numbers, "jawClosingSpeedMmPerSecond", 20.);
}

double Grasp::clamp(World& world, int slot) const {
    const auto& h = world.hands().hand[slot];
    const double cap = number(scene_.instrument(h.instrument)->numbers, "gripForceCapN", 1.);
    return std::min(cap, number(h.parameters, "gripForceN", cap));
}

// The jaws close to the opening ``next``, or until what stands between them bears their force. At each station from their roots
// to their tips they push the air out (a gap of two sample spacings) and then press the material together, an incompressible
// one-term Ogden block between two plates with the shear modulus E/3 of its soft region (grasp.hpp has the source of the
// exponent). What no soft region holds does not give way. What both jaws press is held, the rest waits ``beside``.
// Pulled across the closing direction, such a block under the force F shears between the faces that hold it: from its
// middle to them 4 F l^2/(H (1-l^3)) N/mm, l its thickness over the free one H (small shear on a large strain, any
// isotropic incompressible material). That is the patch's stiffness.
void Grasp::press(World& world, int slot, Grip& g, double next) const {
    struct Station {
        double slope, base, line;                        // the gap between the faces is slope*opening+base, its middle at line
        std::vector<std::pair<double, int>> points;      // where along the closing direction, which
        std::vector<double> stacked;                     // the same without the air
        double solid = 0., soft = 0., shear = 0., face = 0.;   // mm, deformable share, Pa, mm2
        double gap(double opening) const { return slope*opening+base; }
        double thinned(double opening) const { return (gap(opening)-(1.-soft)*solid)/(soft*solid); }
    };
    const auto& shape = world.tool_shape(slot);
    const auto& grid = *world.find<MaterialGrid>();
    const auto* scene = scene_.soft();
    const ToolPart* jaws[2]{};
    int n = 0;
    for (const auto& part : shape.parts) if (tool_flag(part.form) == ToolFlag::Jaw && n < 2) jaws[n++] = &part;
    const auto &a = *jaws[0], &b = *jaws[1];
    const auto faces = faces_of(shape);
    const auto sp = scene_.spacing();
    const double ds = std::min({sp.x,sp.y,sp.z})/GRID_N, volume = std::fabs(sp.x*sp.y*sp.z)/GRID_SAMPLES;
    const int last = std::max(1, int(std::lround(norm(faces.run)/(2.*ds))));
    std::vector<Station> stations(last+1);
    for (int i = 0; i <= last; ++i) {
        const double t = double(i)/last;
        stations[i].slope = dot((1.-t)*(b.a1-a.a1)+t*(b.b1-a.b1), g.axis);
        stations[i].base = dot((1.-t)*(b.a0-a.a0)+t*(b.b0-a.b0), g.axis)-a.radius-b.radius;
        stations[i].line = dot(faces.root+t*faces.run, g.axis);
    }
    const auto held = std::exchange(g.points, {});
    auto all = held;
    all.insert(all.end(), g.beside.begin(), g.beside.end());
    g.beside.clear();
    std::sort(all.begin(), all.end(), [](const auto& p, const auto& q) { return std::tie(p.cell, p.sub) < std::tie(q.cell, q.sub); });
    for (std::size_t i = 0; i < all.size(); ++i)
        stations[std::lround(faces.station(all[i].local)*last)].points.emplace_back(dot(all[i].local, g.axis), int(i));
    for (auto& s : stations) if (!s.points.empty()) {
        std::sort(s.points.begin(), s.points.end());
        for (std::size_t i = 0; i < s.points.size(); ++i) {
            const double step = i ? s.points[i].first-s.points[i-1].first : 0.;
            s.stacked.push_back(i ? s.stacked.back()+(step > 2.*ds ? ds : step) : .5*ds);
            const auto label = grid.label(all[s.points[i].second].cell);
            if (scene) for (const auto& r : scene->regions) {
                const auto it = std::lower_bound(r.labels.begin(), r.labels.end(), label);
                if (it == r.labels.end() || *it != label) continue;
                s.shear += r.youngPa[it-r.labels.begin()]/3.;
                s.soft += 1.;
                break;
            }
        }
        if (s.soft > 0.) s.shear /= s.soft;
        s.soft /= s.points.size();
        s.solid = s.stacked.back()+.5*ds;
        s.face = s.points.size()*volume/s.solid;
    }
    const auto block = [](const Station& s, double thin) {
        constexpr double alpha = -19.;
        return 1e-6*s.face*s.shear*(2./alpha)*(std::pow(thin, -.5*alpha-1.)-std::pow(thin, alpha-1.));
    };
    const auto bears = [&](double opening) {
        double force = 0.;
        for (const auto& s : stations) if (s.gap(opening) < s.solid) {
            const double thin = s.soft > 0. ? s.thinned(opening) : 0.;
            if (thin < .01) return HUGE_VAL;
            force += block(s, thin);
        }
        return force;
    };
    const double force = clamp(world, slot);
    g.thickness = next;
    g.bears = std::max(1e-12, bears(next));
    if (g.bears > force) {
        double least = next, most = shape.maxAperture;
        for (int i = 0; i < 50; ++i) {
            const double middle = .5*(least+most);
            (bears(middle) > force ? least : most) = middle;
        }
        g.thickness = most;
        g.bears = force;
    }
    std::vector<char> pressed(all.size(), 0);
    g.stiffness = 0.;
    for (const auto& s : stations) {
        const double gap = s.gap(g.thickness);
        const bool both = s.slope > 0. && gap < s.solid+1e-6;
        if (both && s.soft > 0.) {
            const double thin = std::min(s.thinned(g.thickness), 1.-1e-6);
            g.stiffness += 4.*block(s, thin)*thin*thin/(s.soft*s.solid*(1.-thin*thin*thin));
        } else if (both) g.stiffness += coupling_of(scene_.instrument(g.instrument)).stiffness;
        for (std::size_t i = 0; i < s.points.size(); ++i) {
            const auto [at, which] = s.points[i];
            pressed[which] = both;
            all[which].shift = both ? s.line+gap*(s.stacked[i]/s.solid-.5)-at : 0.;
        }
    }
    for (std::size_t i = 0; i < all.size(); ++i) (pressed[i] && all[i].region != -2 ? g.points : g.beside).push_back(all[i]);
    // The springs are numbered by the points: only a patch that is another one gets new ones.
    if (held.size() != g.points.size() || !std::equal(held.begin(), held.end(), g.points.begin(), [](const auto& p, const auto& q) {
            return p.cell == q.cell && p.sub == q.sub && p.region == q.region; }))
        for (std::size_t i = 0; i < held.size(); ++i)
            if (held[i].region >= 0) world.find<Soft>()->remove(held[i].region, spring(slot, i));
}

// The weakest interface between the jaws names the material and sets the friction.
void Grasp::weakest(Grip& g, const MaterialGrid& grid) const {
    const auto& table = scene_.label_table();
    g.friction = std::numeric_limits<double>::infinity();
    for (const auto& p : g.points) {
        const auto it = std::lower_bound(table.begin(), table.end(), grid.label(p.cell),
            [](const LabelEntry& entry, int key){ return entry.label < key; });
        const double mu = number(it->properties, "gripFriction", .5);
        if (!(mu < g.friction)) continue;
        g.material = it->material;
        g.friction = mu;
    }
}

// The samples that are not ``ours`` leave the grip. The jaws are on the patch that is left within the tick.
void Grasp::keep(World& world, int slot, const std::function<bool(const GripPoint&)>& ours) {
    auto& g = grips_[slot];
    for (std::size_t i = 0; i < g.points.size(); ++i)
        if (g.points[i].region >= 0) world.find<Soft>()->remove(g.points[i].region, spring(slot, i));
    for (auto* points : {&g.points, &g.beside})
        points->erase(std::remove_if(points->begin(), points->end(), [&](const auto& p) { return !ours(p); }), points->end());
    if (pinches(g) && !(g.points.empty() && g.beside.empty())) {
        press(world, slot, g, g.asked);
        set_aperture(world.hands().hand[slot], g.thickness);
    }
    if (!g.points.empty()) weakest(g, *world.find<MaterialGrid>());
}

// The jaws go ``back`` on a body or on fixed anatomy (RAS mm) and turn on it about ``at`` (rad).
void Grasp::slide(World& world, int slot, Vec3 back, Vec3 turn, Vec3 at) {
    auto& g = grips_[slot];
    if (!any_nonzero(back) && !any_nonzero(turn)) return;
    const auto pose = world.tool_pose(slot);
    const auto to = inverse(unit(pose.quaternion));
    const auto by = rotate(to, back), about = local(pose, at);
    const auto angle = rotate(to, turn);
    const auto turned = any_nonzero(angle) ? unit(Quat{-.5*angle.x, -.5*angle.y, -.5*angle.z, 1.}) : Quat{};
    const auto moved = [&](Vec3 x) { return about+rotate(turned, x-about)-by; };
    for (auto* points : {&g.points, &g.beside}) for (auto& p : *points) if (p.region < 0) p.local = moved(p.local);
    if (g.body) g.relative = {moved(g.relative.position), unit(qmul(turned, g.relative.quaternion))};
    g.slid = norm(back);
    faces(world, slot);
}

// Out of the jaws' faces a sample is no longer held.
void Grasp::faces(World& world, int slot) {
    const auto& g = grips_[slot];
    const auto jaws = faces_of(world.tool_shape(slot));
    const auto ours = [&](const GripPoint& p) { return jaws.cover(p.local, g.axis); };
    if (!std::all_of(g.points.begin(), g.points.end(), ours)) keep(world, slot, ours);
}

// A piece has come free. The jaws go with it (``takes``) or let it go. Of the others that lie between them with it they keep the
// samples: that stack holds them apart until it has come apart.
void Grasp::hand_over(World& world, std::uint32_t id, std::array<bool, 2> takes) {
    const auto& grid = *world.find<MaterialGrid>();
    const auto& body = world.find<Rigid>()->body(id);
    const auto origin = body_origin(body, grid);
    for (int slot : {LEFT, RIGHT}) {
        auto& g = grips_[slot];
        const auto its = [&](const GripPoint& p) { return grid.owner(p.cell) == id && grid.occupied(p.cell, p.sub); };
        if (g.kind != "jaw" || (std::none_of(g.points.begin(), g.points.end(), its) && std::none_of(g.beside.begin(), g.beside.end(), its))) continue;
        const auto pose = world.tool_pose(slot);
        for (std::size_t i = 0; i < g.points.size(); ++i)
            if (g.points[i].region >= 0) world.find<Soft>()->remove(g.points[i].region, spring(slot, i));
        for (auto* points : {&g.points, &g.beside}) for (auto& p : *points) if (its(p))
            p = {p.cell, p.sub, takes[slot] ? -1 : -2, local(pose, global(body.pose, grid.sample_centre(p.cell, p.sub)-origin))};
        if (takes[slot]) {
            g.body = id;
            g.relative = {local(pose, body.pose.position), qmul(inverse(unit(pose.quaternion)), body.pose.quaternion)};
            g.strain = g.tearLimit = 0.;
        } else leaving_[slot].push_back(id);
        if (pinches(g)) {
            const auto others = std::stable_partition(g.points.begin(), g.points.end(), [](const auto& p) { return p.region != -2; });
            g.beside.insert(g.beside.end(), others, g.points.end());
            g.points.erase(others, g.points.end());
        }
        keep(world, slot, [&](const auto& p) { return p.region == -2 ? pinches(g) : grid.owner(p.cell) == g.body; });
    }
}

// The other pieces between the jaws where they are now. False: some have left, and the jaws close on the rest.
bool Grasp::stacked(World& world, int slot, Grip& g) const {
    const auto& grid = *world.find<MaterialGrid>();
    const auto& bodies = world.find<Rigid>()->bodies();
    const auto jaws = faces_of(world.tool_shape(slot));
    const auto pose = world.tool_pose(slot);
    std::map<std::uint32_t, Vec3> origin;
    const auto before = g.beside.size();
    g.beside.erase(std::remove_if(g.beside.begin(), g.beside.end(), [&](auto& p) {
        if (p.region != -2) return false;
        const auto body = bodies.find(grid.owner(p.cell));
        if (body == bodies.end() || !grid.occupied(p.cell, p.sub)) return true;
        const auto at = origin.try_emplace(body->first);
        if (at.second) at.first->second = body_origin(body->second, grid);
        p.local = local(pose, global(body->second.pose, grid.sample_centre(p.cell, p.sub)-at.first->second));
        return !jaws.cover(p.local, g.axis);
    }), g.beside.end());
    return g.beside.size() == before;
}

// When a free body can stop a hand, the one-way rigid step runs before
// the tissue rows. Give it the carried bodies' targets at that same time.
void Grasp::prepare_carry(World& world, double dt) {
    for (int slot : {LEFT, RIGHT}) {
        const auto& hand = world.hands().hand[slot];
        const auto* o = control(world,slot);
        // The swept jaw gap captures the shank before collision with
        // the closed jaws. Tissue grips wait for the admitted pose.
        if (!grips_[slot].holding() && o && (o->operation == "grasp" ||
            hand.aperture(world.tool_shape(slot)) < previous_[slot]))
            close(world,slot,previous_[slot],true);
        if (!grips_[slot].body) continue;
        if ((o && o->operation == "release") || !hand.inserted ||
            hand.aperture(world.tool_shape(slot)) > grips_[slot].thickness) continue;
        constrain(world,slot,dt);
        carried_[slot] = grips_[slot].body;
    }
}

bool Grasp::admitted(const Grip& g) const {
    return !g.body && number(scene_.instrument(g.instrument)->numbers,"apertureRevision",1.) == 2.;
}

bool Grasp::seat_jaws(World& world, int slot) {
    if (!whole_jaw() && !world.find<Soft>()->free_soft()) return false;
    const auto* o = control(world,slot);
    auto& h = world.hands().hand[slot];
    if (!o || !h.inserted || (o->operation != "grasp" && o->operation != "apply")) return false;
    const auto* entry = scene_.instrument(h.instrument);
    if (o->operation == "apply" && (!entry || entry->effect != "grasp")) return false;
    const auto opening = h.aperture(world.tool_shape(slot));
    if (opening >= previous_[slot]) return false;
    const auto& g = grips_[slot];
    const auto& soft = *world.find<Soft>();
    if (!g.holding()) {
        if (whole_jaw()) close(world,slot,previous_[slot]);
        else for (int r=0; r<int(soft.region_count()); ++r) if (soft.has_mobile(r)) {
            close(world,slot,previous_[slot]);
            break;
        }
    } else if (!whole_jaw() && g.kind == "jaw" && !g.body && !g.points.empty()) {
        const auto& p = g.points.front();
        if (p.region >= 0 && soft.mobile_component(p.region,world.find<MaterialGrid>()->sample_centre(p.cell,p.sub)) >= 0)
            set_aperture(h,g.thickness);
    }
    return opening != h.aperture(world.tool_shape(slot));
}

void Grasp::constrain(World& world, int slot, double dt) {
    auto& g = grips_[slot];
    const auto pose = world.tool_pose(slot);
    const auto& grid = *world.find<MaterialGrid>();
    g.reaction = g.demand = g.moment = {};
    g.slid = 0.;
    const auto ours = [&](const GripPoint& p) { return grid.occupied(p.cell, p.sub) && (grid.owner(p.cell) == g.body || p.region == -2); };
    if (!std::all_of(g.points.begin(), g.points.end(), ours) || (g.points.empty() && !g.beside.empty())) {
        const bool parts = whole_jaw() && g.kind == "jaw";
        if (parts) keep(world, slot, ours);
        if (!parts || g.points.empty()) {
            release(world, slot, "GRIPPED_MATERIAL_LOST");
            return;
        }
    }
    if (g.body) {
        auto& rigid = *world.find<Rigid>();
        const auto& b = rigid.body(g.body);
        // A move can carry the same closed-jaw request as the grasp stroke.
        if (!g.points.empty() && number(scene_.instrument(g.instrument)->numbers,"cupSeatRevision",1.) >= 2.)
            set_aperture(world.hands().hand[slot],g.thickness);
        const Pose target{global(pose, g.relative.position), unit(qmul(pose.quaternion, g.relative.quaternion))};
        if (revision_ >= 6 && b.instrument.empty()) {
            const auto patch = patch_of(g);
            Pose held = g.relative;                      // the jaws bring the piece to the middle between them
            for (const auto& p : g.points) held.position = held.position+(p.shift/g.points.size())*g.axis;
            GripDrive drive;
            drive.relative = held;
            drive.at = patch.at;
            drive.axis = g.axis;
            drive.stiffness = g.stiffness;
            drive.torsion = g.stiffness*patch.square;
            const auto limit = limit_of(g, patch, faces_of(world.tool_shape(slot)).radius);
            drive.force = {limit.along, limit.across};
            drive.torque = {limit.twist, limit.tilt};
            rigid.drive(g.body, slot, drive);
            return;
        }
        const Vec3 velocity = (1./dt)*(target.position-b.pose.position);
        g.reaction = b.force + b.mass*(world.gravity() - (.001/dt)*(velocity-b.velocity));
        rigid.target(g.body, target);
        return;
    }
    const double stiffness = g.stiffness / g.points.size();
    // Jaws pass on no more than their limits. Each region solves its own part of the patch and gets that part of them. Fixed
    // anatomy does not move: there the springs are cut here.
    const bool limited = whole_jaw() && g.kind == "jaw";
    if (limited) {
        const auto patch = patch_of(g);
        const auto whole = limit_of(g, patch, faces_of(world.tool_shape(slot)).radius);
        std::map<int, std::size_t> share;
        for (const auto& p : g.points) ++share[p.region];
        for (const auto& [region, n] : share) {
            const double part = double(n)/g.points.size();
            const HoldLimit limit{rotate(unit(pose.quaternion), g.axis), part*whole.along, part*whole.across, part*whole.twist, part*whole.tilt};
            if (region >= 0) { world.find<Soft>()->set_hold_limit(region, slot, limit); continue; }
            Vec3 asked;
            for (const auto& p : g.points) if (p.region < 0) asked = asked + stiffness*(global(pose, g.at(p))-grid.sample_centre(p.cell, p.sub));
            const auto borne = GripLimit{limit.along, limit.across}.cut(asked, limit.axis, 1.);
            g.demand = g.demand-asked;
            if (any_nonzero(asked-borne)) slide(world, slot, (1./(stiffness*n))*(asked-borne), {}, global(pose, patch.at));
        }
    }
    for (std::size_t i = 0; i < g.points.size(); ++i) {
        const auto& p = g.points[i];
        const auto rest = grid.sample_centre(p.cell, p.sub), target = global(pose, g.at(p));
        if (p.region < 0) g.reaction = g.reaction + stiffness*(rest-target);
        else world.find<Soft>()->set_hold(p.region, {spring(slot, i), rest, target, stiffness, limited ? slot : -1});
    }
}

const PlacedTool* Grasp::attached(int slot) const {
    for (const auto& p : placed_) if (p.attached && p.owner == slot) return &p;
    return nullptr;
}

bool Grasp::pick_up(World& world, int slot) {
    auto& h = world.hands().hand[slot];
    if (attached(slot)) return false;
    for (auto& p : placed_) {
        if (p.attached || p.instrument != h.instrument) continue;
        const auto& params = scene_.instrument(p.instrument)->numbers;
        if (norm(h.position-p.pose.position) > number(params, "pickupRadiusMm", 3.)) continue;
        p.owner = slot;
        p.attached = true;
        h.inserted = true;
        h.position = p.pose.position;
        h.quaternion = p.pose.quaternion;
        if (world.tool_shape(slot).maxAperture > 0.) set_aperture(h, p.aperture);
        return true;
    }
    return false;
}

void Grasp::let_go(World& world, int slot) {
    release(world, slot, {}, "INSTRUMENT_RELEASED");
    for (auto it = placed_.begin(); it != placed_.end(); ++it) if (it->attached && it->owner == slot) {
        world.pending().holdEnds.push_back({slot_name(slot), "placed", it->instrument, "INSTRUMENT_RELEASED"});
        placed_.erase(it);
        break;
    }
}

// Letting go of a mounted instrument leaves it on its arm, as a change of instrument does. A dropped tool does not load
// tissue, so one that still holds tissue aside (over 5 mN) is not dropped: the hand draws it back first.
bool Grasp::leave(World& world, int slot, std::string& reason) {
    for (auto& p : placed_) if (p.attached && p.owner == slot) {
        auto& h = world.hands().hand[slot];
        world.pending().holdEnds.push_back({slot_name(slot), "placed", p.instrument, "INSTRUMENT_RELEASED"});
        p.attached = false;
        h.position = p.pose.position;
        h.quaternion = p.pose.quaternion;
        h.instrument.clear();
        h.parameters.clear();
        h.inserted = h.active = false;
        return true;
    }
    const auto* contact = world.find<Contact>();
    if (!contact || !world.hands().hand[slot].inserted || norm(contact->hand(slot).softForce) <= .005) return false;
    reason = "HOLDS_TISSUE_ASIDE";
    return true;
}

// Exchange runs between ticks, including when the runner next publishes a paused control frame.
void Grasp::exchanged(World& world, int slot) {
    auto& h = world.hands().hand[slot];
    release(world, slot, {}, "INSTRUMENT_CHANGED");
    for (auto& p : placed_) if (p.attached && p.owner == slot) {
        world.pending().holdEnds.push_back({slot_name(slot), "placed", p.instrument, "INSTRUMENT_CHANGED"});
        p.attached = false;
        h.inserted = false;
    }
    pick_up(world, slot);
}

// The hand's contact is that of the last completed tick.
bool Grasp::reaching(World& world, int slot) const {
    const auto& h = world.hands().hand[slot];
    const auto* o = control(world, slot);
    if (!whole_jaw() || grips_[slot].holding() || !o || o->operation != "grasp" || !h.goal->spec.stroke() || !(o->movedMm > 0.)) return false;
    const auto& c = world.find<Contact>()->hand(slot);
    return !c.limited && !c.stiff && !c.tool && norm(h.goal->spec.pose.position-h.position) > STEER_POSITION_EPS_MM;
}

// Resolve the command before Contact gathers solids. A new tool starts out of the field when the
// previous one was left in it. Steering a selected, mounted tool takes it back into the hand.
void Grasp::prepare_contact(World& world, double dt) {
    for (auto& p : placed_) {
        const auto& params = world.scene().instrument(p.instrument)->numbers;
        const double load = norm(p.reaction);
        p.yielded = load > p.limit;
        if (p.yielded) {
            const double speed = (load-p.limit)*number(params, "armMobilityMmPerNs", 100.);
            p.pose.position = p.pose.position + (dt*std::min(speed, STEER_MAX_SPEED_MM_PER_S)/load)*p.reaction;
        }
    }
    for (int slot : {LEFT, RIGHT}) {
        auto& h = world.hands().hand[slot];
        auto* o = control(world, slot);
        reaching_[slot] = reaching(world, slot);
        if (reaching_[slot]) set_aperture(h, previous_[slot]);
        // Revision 2: the jaws close at their speed, and what they hold keeps them apart, before the hand's sweep and the
        // tissue rows see them.
        auto& g = grips_[slot];
        const double asked = asked_[slot] = h.aperture(world.tool_shape(slot));
        const bool closes = whole_jaw() && !g.holding() && !reaching_[slot] && o && (o->operation == "grasp" || o->operation == "apply") &&
                            asked < previous_[slot] && faces_of(world.tool_shape(slot)).radius > 0.;
        if (!closes) opened_[slot] = 0., g.beside.resize(g.holding() ? g.beside.size() : 0);
        else if (!(opened_[slot] > 0.)) opened_[slot] = previous_[slot];
        const double next = previous_[slot]-dt*(closes || g.holding() ? closing_speed(h.instrument) : 0.);
        closing_[slot] = closes && asked < next;
        if (closing_[slot]) set_aperture(h, next);
        if (pinches(g) && g.instrument == h.instrument && asked <= g.thickness) {
            if (asked < g.thickness) g.asked = asked;
            press(world, slot, g, stacked(world, slot, g) ? std::max(g.asked, g.thickness-dt*closing_speed(g.instrument)) : g.asked);
            set_aperture(h, g.thickness);
        }
        if (o && o->operation == "place" && pick_up(world, slot)) continue;
        auto it = std::find_if(placed_.begin(), placed_.end(), [slot](const auto& p) {
            return p.attached && p.owner == slot;
        });
        if (it == placed_.end() && o && o->operation == "release" && !grips_[slot].holding())
            it = std::find_if(placed_.begin(), placed_.end(), [slot](const auto& p){ return p.owner == slot; });
        if (it == placed_.end()) {
            if (o && o->operation == "release" && !grips_[slot].holding()) finish(h, *o, "NOT_HOLDING");
            continue;
        }
        if (o && o->operation == "release") {
            // A goal that declares ``handBack`` gives the instrument back to the hand where it stands, still loaded, and the
            // hand draws it away: taken out of the world in this tick, a loaded blade let the tissue spring back 3 mm at
            // once. One left on its arm, with another instrument in the hand, stays while it carries load. A goal without
            // the parameter (every earlier recording) is unchanged.
            const bool handBack = h.goal && number(h.goal->spec.parameters, "handBack", 0.) > 0.;
            if (handBack && !it->attached && norm(it->reaction) > 1e-3) {
                finish(h, *o, "ON_ITS_ARM");
                continue;
            }
            if (it->attached && handBack) {
                h.position = it->pose.position;
                h.quaternion = it->pose.quaternion;
            } else if (it->attached) h.inserted = h.active = false;
            world.pending().holdEnds.push_back({slot_name(slot), "placed", it->instrument,
                                                "RELEASED"});
            placed_.erase(it);
        } else if (o && (o->operation == "move" || o->operation == "place" || o->operation == "withdraw" ||
                         o->operation == "grasp" || (o->operation == "apply" && o->movedMm > 0.))) {
            world.pending().holdEnds.push_back({slot_name(slot), "placed", it->instrument,
                                                o->operation == "withdraw" ? "WITHDRAWN" : "PICKED_UP"});
            placed_.erase(it);
        } else {
            h.position = it->pose.position;
            h.quaternion = it->pose.quaternion;
        }
    }
}

// Neighbour in the 4^3 sub-lattice, across source-cell boundaries as necessary.
static bool neighbour(const MaterialGrid& grid, const Scene& scene, std::int64_t& cell, int& sub, int axis, int sign) {
    const int stride = axis == 0 ? 16 : axis == 1 ? 4 : 1;
    const int offset = (sub / stride) % GRID_N + sign;
    sub += sign*stride;
    if (offset < 0 || offset >= GRID_N) {
        auto ijk = grid.index(cell);
        ijk[axis] += sign;
        if (ijk[axis] < 0 || ijk[axis] >= scene.shape()[axis]) return false;
        cell = grid.cell_of(ijk[0], ijk[1], ijk[2]);
        sub -= sign*stride*GRID_N;
    }
    return !grid.owner(cell) && grid.occupied(cell, sub);
}

// Extraction is a between-ticks transaction. Prove disconnection on the retained sub-lattice,
// then require the complete object to clear one face of the remaining anatomy's voxel bounds.
// This conservative exterior test never treats an internal cavity as outside.
std::string Grasp::extract(World& world, int slot, Outcome& outcome) {
    const auto& g = grips_[slot];
    if (!g.holding()) return attached(slot) ? "STILL_ATTACHED" : "NOT_GRASPING";
    if (g.instrument != world.hands().hand[slot].instrument) return "NOT_GRASPING";
    auto& grid = *world.find<MaterialGrid>();
    auto& rigid = *world.find<Rigid>();
    const auto& scene = world.scene();
    std::vector<CellBits> edits;
    std::vector<Vec3> points;
    if (g.body) {
        if (!rigid.bodies().count(g.body) || rigid.linked(g.body)) return "STILL_ATTACHED";
        const auto& b = rigid.body(g.body);
        if (!b.instrument.empty()) return "RELEASE_INSTRUMENT_WITH_JAWS";
        edits = b.cells;
        for (const auto& part : b.parts) {
            const auto& box = part.box;
            for (int i : {-1,1}) for (int j : {-1,1}) for (int k : {-1,1})
                points.push_back(global(b.pose, box.centre + (i*box.half.x)*box.axes[0] +
                    (j*box.half.y)*box.axes[1] + (k*box.half.z)*box.axes[2]));
        }
    } else {
        auto* soft = world.find<Soft>();
        const int region = g.points.front().region;
        if (!soft || region < 0) return "STILL_ATTACHED";
        soft->sync(world);
        const auto& in = soft->region_input(region);
        const auto active = soft->active(region);
        std::map<std::int64_t, std::uint64_t> seen;
        std::vector<std::pair<std::int64_t,int>> pending;
        auto visit = [&](std::int64_t cell, int sub) {
            auto& bits = seen[cell];
            const auto bit = std::uint64_t(1) << sub;
            if (!(bits & bit)) pending.emplace_back(cell, sub);
            bits |= bit;
        };
        bool mobile = soft->has_mobile(region);
        for (const auto& p : g.points) {
            if (p.region != region || grid.owner(p.cell) || !grid.occupied(p.cell, p.sub)) return "STILL_ATTACHED";
            mobile = mobile && soft->mobile_component(region,grid.sample_centre(p.cell,p.sub)) >= 0;
            visit(p.cell, p.sub);
        }
        for (std::size_t i = 0; i < pending.size(); ++i) {
            const auto [cell, sub] = pending[i];
            if (!std::binary_search(in.labels.begin(), in.labels.end(), grid.label(cell)) ||
                !std::binary_search(active.begin(), active.end(), element(grid, scene, cell, in.cellsPerElement)))
                return "STILL_ATTACHED";
            points.push_back(grid.sample_centre(cell, sub));
            for (int axis = 0; axis < 3; ++axis) for (int sign : {-1,1}) {
                auto c = cell;
                int s = sub;
                if (!neighbour(grid, scene, c, s, axis, sign) ||
                    (c != cell && (grid.parted(sign > 0 ? cell : c) >> axis & 1u))) continue;
                // Reuse the detachment bond rule. A floor touching the piece in
                // its reference configuration is not part of the lifted sample.
                if (mobile && !std::binary_search(in.labels.begin(),in.labels.end(),grid.label(c))) {
                    if (!soft->tie_released(region,cell) &&
                        std::binary_search(in.tiedLabels.begin(),in.tiedLabels.end(),grid.label(c)))
                        return "STILL_ATTACHED";
                    continue;
                }
                visit(c,s);
            }
        }
        for (const auto& p : grips_[1-slot].points)
            if (seen.count(p.cell) && ((seen.at(p.cell) >> p.sub) & 1)) return "OTHER_HAND_HOLDING";
        for (const auto& [cell, bits] : seen) edits.push_back({cell, bits});
        points = soft->deformed(region, points);
    }
    std::array<double,3> lo{INFINITY,INFINITY,INFINITY}, hi{-INFINITY,-INFINITY,-INFINITY};
    const double pad = g.body ? 0. : .5/GRID_N;
    for (const auto p : points) {
        const auto v = scene.to_voxel(p);
        const double xyz[]{v.x,v.y,v.z};
        for (int d = 0; d < 3; ++d) {
            lo[d] = std::min(lo[d], xyz[d]-pad);
            hi[d] = std::max(hi[d], xyz[d]+pad);
        }
    }
    std::array<bool,3> negative{true,true,true}, positive{true,true,true};
    bool remains = false;
    std::size_t next = 0;
    for (std::int64_t c = 0; c < grid.cell_count(); ++c) {
        if (!grid.label(c) || grid.owner(c)) continue;
        while (next < edits.size() && edits[next].cell < c) ++next;
        const auto removed = next < edits.size() && edits[next].cell == c ? edits[next].bits : 0;
        if (!(grid.mask(c) & ~removed)) continue;
        remains = true;
        const auto ijk = grid.index(c);
        for (int d = 0; d < 3; ++d) {
            negative[d] &= hi[d] <= ijk[d]-.5;
            positive[d] &= lo[d] >= ijk[d]+.5;
        }
    }
    if (!remains || points.empty()) return "EXTERIOR_UNKNOWN";
    if (std::none_of(negative.begin(), negative.end(), [](bool x){ return x; }) &&
        std::none_of(positive.begin(), positive.end(), [](bool x){ return x; })) return "INSIDE_EXTERIOR";
    const auto body = g.body;
    release(world, slot, {}, "EXTRACTED");
    if (body) rigid.remove(body);
    const auto empty = grid.emptied().size();
    for (const auto& [label, count] : grid.clear_cells(edits)) {
        extracted_[label] += count;
        outcome.extractedSamples += count;
        outcome.extractedByLabel[label] += static_cast<std::int64_t>(count);
    }
    outcome.extractedCells = grid.emptied().size()-empty;
    return {};
}

void Grasp::suction(World& world, int slot) {
    const auto& hand = world.hands().hand[slot];
    const auto& shape = world.tool_shape(slot);
    auto& g = grips_[slot];
    if (!shape.suctionMouth || !hand.inserted || attached(slot) || !hand.active ||
        std::none_of(shape.parts.begin(), shape.parts.end(), [](const auto& p){ return tool_flag(p.form) == ToolFlag::Suction; })) {
        if (g.kind == "suction" || g.reason == "MOUTH_UNSEALED" || g.reason == "SEAL_BROKEN") release(world, slot, {}, "SUCTION_OFF");
        return;
    }
    const double aspiration = std::min(1., number(hand.parameters, "aspiration", 0.));
    const auto& scene = world.scene();
    const auto& params = scene.instrument(hand.instrument)->numbers;
    const auto pose = world.tool_pose(slot);
    const auto mouth = posed(*shape.suctionMouth, pose);
    const double a = mouth.innerRadius, area = M_PI*a*a;
    const double limit = .001*number(params, "maxVacuumKPa", 40.)*aspiration*area;
    if (limit <= 0.) {
        release(world, slot, {}, "SUCTION_OFF");
        return;
    }
    if (g.kind == "suction") {
        g.vacuumLimit = limit;
        return;
    }
    if (g.holding() || g.reason == "SEAL_BROKEN") return;
    const auto& grid = *world.find<MaterialGrid>();
    const auto axis = unit(mouth.end-mouth.start);
    const auto out = scene.to_voxel(mouth.end-axis) - scene.to_voxel(mouth.end);
    const double steps[] = {out.x, out.y, out.z};
    int face = 0;
    for (int i : {1,2}) if (std::fabs(steps[i]) > std::fabs(steps[face])) face = i;
    const auto sp = scene.spacing();
    const double ds = std::min({sp.x, sp.y, sp.z}) / GRID_N;
    const double gap = number(params, "sealGapMm", .6*ds);
    const double rim = .5*(a+mouth.outerRadius);
    const Vec3 u = unit(cross(axis, std::fabs(axis.x) < .8 ? Vec3{1,0,0} : Vec3{0,1,0}));
    const Vec3 v = cross(axis, u);
    // Count equally spaced arc samples on the exact rim. A retained face sample covers its own
    // projected footprint (half a sub-sample diagonal), only within the declared axial gap.
    constexpr int arcs = 64;
    std::array<Vec3, arcs> ring;
    std::array<bool, arcs> covered{};
    for (int i = 0; i < arcs; ++i) {
        const double t = 2*M_PI*i/arcs;
        ring[i] = rim*(std::cos(t)*u + std::sin(t)*v);
    }
    Grip seal;
    double young = 0., reduced = 0.;
    for (const auto& s : candidates(world, mouth.end, mouth.outerRadius+gap+ds)) {
        if (s.region < 0) continue;
        const auto delta = s.position-mouth.end;
        const double z = dot(delta, axis);
        if (std::fabs(z) > gap) continue;
        auto cell = s.cell;
        int sub = s.sub;
        if (neighbour(grid, scene, cell, sub, face, steps[face] > 0. ? 1 : -1)) continue;
        const auto radial = delta-z*axis;
        for (int i = 0; i < arcs; ++i) if (norm(radial-ring[i]) <= std::sqrt(.5)*ds) covered[i] = true;
        if (norm(radial) > a) continue;
        const auto& in = world.find<Soft>()->region_input(s.region);
        const auto label = grid.label(s.cell);
        const auto j = std::lower_bound(in.labels.begin(), in.labels.end(), label)-in.labels.begin();
        const double E = in.youngPa[j]*1e-6;
        young += E;
        reduced += E/(1.-in.poissonRatio*in.poissonRatio);
        if (seal.points.empty()) seal.material = grid.material_classes().at(grid.material_class(s.cell));
        seal.points.push_back({s.cell, s.sub, s.region, local(pose, s.position)});
    }
    seal.leak = std::count(covered.begin(), covered.end(), false)/double(arcs);
    if (seal.points.empty() || seal.leak > number(params, "sealLeakFraction", .1)) {
        g = {};
        g.reason = "MOUTH_UNSEALED";
        g.leak = seal.leak;
        return;
    }
    seal.kind = "suction";
    seal.instrument = hand.instrument;
    seal.vacuumLimit = limit;
    seal.axis = unit(shape.suctionMouth->end-shape.suctionMouth->start);
    // A compliant layer one aperture radius thick (EA/a). Independent half-space comparison.
    seal.stiffness = number(params, "suctionStiffnessNPerMm", area*young/(a*seal.points.size()));
    seal.punch = 2*a*reduced/seal.points.size();
    g = std::move(seal);
}

// A placed jaw follows the two material points, not the applier. The pressure
// footprint is the finite cylinder between its opposing circular contact pads.
double Grasp::clamp_pressure_pa(Vec3 at) const {
    double pressure = 0.;
    for (const auto& c : clamps_) {
        const auto d = at-c.centre;
        const double half = norm(c.axis);
        if (half <= 0.) continue;
        const auto n = unit(c.axis);
        if (std::abs(dot(d,n)) <= half && norm(cross(d,n)) <= c.radius)
            pressure += 1.e6*c.force/(M_PI*c.radius*c.radius);
    }
    return pressure;
}

void Grasp::close_devices(World& world) {
    for (auto it = clamps_.begin(); it != clamps_.end();) {
        auto& c = *it;
        const bool keep = c.a.retained(world) && c.b.retained(world);
        if (keep) {
            const auto x = c.a.point(world), y = c.b.point(world);
            c.centre = .5*(x+y);
            c.axis = .5*(y-x);
        }
        for (int i = 0; i < 2; ++i) {
            const auto& p = i ? c.b : c.a;
            if (p.region < 0) continue;
            const auto id = (1LL<<40) + 2*std::int64_t(c.id) + i;
            if (!keep) world.find<Soft>()->remove(p.region, id);
            else world.find<Soft>()->set_hold(p.region, {id, world.find<MaterialGrid>()->sample_centre(p.cell,p.sub),
                c.centre, c.force/std::max(.1, norm(c.axis))});
        }
        if (!keep) it = clamps_.erase(it);
        else ++it;
    }
}

bool Grasp::deploy(World& w, int slot, Outcome& o) {
    auto& h = w.hands().hand[slot];
    const auto* tool = scene_.instrument(h.instrument);
    if (!tool || !h.inserted) return false;
    const auto& params = tool->numbers;
    const double plate = number(params, "plateStrengthN", 0.), thread = number(params, "threadStrengthN", 0.);
    const double clamp = number(params, "clipForceN", 0.), pad = number(params, "padRadiusMm", 0.);
    if (!(plate || thread || clamp || pad)) return false;
    auto fail = [&](const char* reason) { finish(h,o,reason); return true; };
    auto placed = [&](const char* kind) { o.effect = kind; finish(h,o,{}); return true; };
    if (grips_[slot].holding()) return fail("JAWS_OCCUPIED");
    auto& rigid = *w.find<Rigid>();
    const auto& grid = *w.find<MaterialGrid>();
    const auto pose = w.tool_pose(slot);
    const Vec3 x = pose.position;
    const double reach = plate ? number(params,"plateReachMm",0.) : thread ? number(params,"biteReachMm",0.) :
                         clamp ? number(params,"clipRadiusMm",0.) : pad;
    auto accepts = [&](std::int64_t cell, const char* key) {
        for (const auto& row : scene_.label_table())
            if (row.label == grid.label(cell)) return number(row.properties,key,0.) > 0.;
        return false;
    };
    const auto sites = candidates(w,x,reach);
    if (plate) {
        Bond bond;
        double fixed = reach, free = reach;
        for (const auto& p : sites) if (norm(p.position-x) < fixed && accepts(p.cell,"platePurchase")) {
            fixed = norm(p.position-x);
            bond.a = {p.cell,p.sub,-1};
        }
        if (bond.a.cell < 0) return fail("NO_FIXED_PURCHASE");
        for (const auto& [id,b] : rigid.bodies()) {
            if (b.motion != Motion::Dynamic || b.cells.empty() || rigid.linked(id) ||
                norm(b.pose.position-x) > b.radius+reach) continue;
            const auto origin = body_origin(b,grid);
            for (const auto& [cell,bits] : b.cells) if (accepts(cell,"platePurchase"))
                for (int s = 0; s < GRID_SAMPLES; ++s) if ((bits >> s) & 1u) {
                    const double d = norm(global(b.pose,grid.sample_centre(cell,s)-origin)-x);
                    if (d < free) { free = d; bond.body = id; bond.b = {cell,s,-1}; }
                }
        }
        if (!bond.body) return fail("NO_FREE_PURCHASE");
        bond.strength = plate;
        w.find<Attach>()->join(w,bond,x);
        return placed("fixation");
    }
    if (pad) {
        if (std::none_of(sites.begin(),sites.end(),[&](const auto& s){return norm(s.position-x) <= pad;}))
            return fail("NO_COVERED_SURFACE");
        RigidBody b;
        b.id = 0x60000000;
        while (rigid.bodies().count(b.id)) ++b.id;
        const double t = number(params,"padThicknessMm",.4);
        b.mass = number(params,"padMassKg",1.e-6);
        b.pose = pose;
        Solid part;
        part.kind = SolidKind::Box;
        part.box.half = {pad,pad,.5*t};
        b.parts.push_back(part);
        const double i = b.mass*(4.*pad*pad+t*t)/12.;
        b.inertia = {{{i,0,0},{0,i,0},{0,0,b.mass*2.*pad*pad/3.}}};
        b.friction = .5;
        rigid.add(b);
        return placed("dressing");
    }
    // Find opposed purchases along the jaw axis. For a thread the intervening
    // gap must be open; for a clip a free edge must be inside the jaws.
    Anchor ends[2];
    double best[2] = {reach,reach};
    const double half = .5*std::min(h.aperture(tool->shape),2.*reach);
    for (const auto& p : sites) {
        if (norm(p.position-x) > reach || (thread && p.region < 0) ||
            !accepts(p.cell,thread ? "threadPurchase" : "clipPurchase")) continue;
        const Vec3 u = local(pose,p.position);
        const int side = u.x > 0.;
        const double d = norm(u-Vec3{(side ? 1 : -1)*half,0,0});
        if (d < best[side]) {
            best[side] = d;
            ends[side] = {p.cell,p.sub,p.region};
        }
    }
    if (ends[0].cell < 0 || ends[1].cell < 0) return fail("NO_OPPOSED_PURCHASE");
    const Vec3 a = ends[0].point(w), b = ends[1].point(w);
    const auto sp = scene_.spacing();
    const double ds = std::min({sp.x,sp.y,sp.z})/GRID_N;
    if (thread) {
        const Vec3 mid = .5*(a+b);
        if (norm(a-b) < 2.*ds || std::any_of(sites.begin(),sites.end(),[&](const auto& p) {
                return norm(mid-p.position) <= .5*norm(Vec3{sp.x,sp.y,sp.z})/GRID_N + 1e-8;
            })) return fail("NO_OPEN_MARGIN");
        Bond bond;
        bond.a = ends[0]; bond.b = ends[1]; bond.strength = thread;
        bond.stiffness = number(params,"threadStiffnessNPerMm",.1);
        bond.slack = .5*norm(a-b);
        if (bond.slack*bond.stiffness > thread) return fail("THREAD_OVERLOAD");
        w.find<Attach>()->join(w,bond,mid);
        return placed("suture");
    }
    // A planar surface has just one exposed axis. Require a second exposed
    // direction on at least one jaw sample (an edge, including a cut edge).
    if (!ends[0].on_edge(w) && !ends[1].on_edge(w)) return fail("NO_FREE_EDGE");
    clamps_.push_back({nextId_++,ends[0],ends[1],.5*(a+b),.5*(b-a),reach,clamp});
    return placed("clip");
}

void Grasp::after_hands(World& world, double dt) {
    const bool held[] = {grips_[LEFT].holding(), grips_[RIGHT].holding()};
    for (int slot : {LEFT, RIGHT}) {
        auto& h = world.hands().hand[slot];
        auto& g = grips_[slot];
        auto* o = control(world, slot);
        const auto aperture = h.aperture(world.tool_shape(slot));
        if (revision_ >= 5 && o && o->operation == "apply" && deploy(world,slot,*o)) continue;
        if (g.holding() && (!h.inserted || h.instrument != g.instrument ||
                            (g.kind == "jaw" && aperture > g.thickness)))
            release(world, slot, {}, !h.inserted ? "TOOL_NOT_INSERTED" :
                    h.instrument != g.instrument ? "INSTRUMENT_CHANGED" : "JAWS_OPENED");
        if (o && o->operation == "release") {
            if (g.kind == "suction") h.active = false;
            release(world, slot, {});
            finish(h, *o, {});
            continue;
        }
        if (o && o->operation == "hold") {
            const auto& c = world.find<Contact>()->hand(slot);
            if (!c.tracking) {
                finish(h, *o, h.inserted ? "NO_TOOL_GEOMETRY" : "TOOL_NOT_INSERTED");
                continue;
            }
            const auto& spec = h.goal->spec;
            if (spec.stroke() && !c.limited && !c.stiff && !c.tool &&
                ((spec.speed > 0. && norm(spec.pose.position-h.position) > STEER_POSITION_EPS_MM) ||
                 (spec.angular > 0. && turn_toward(h.quaternion, spec.pose.quaternion, 0.).angle > STEER_ANGLE_EPS_RAD)))
                continue;
            if (spec.stroke() && !c.limited && (c.stiff || c.tool) && norm(c.offset) > STEER_POSITION_EPS_MM) {
                o->status = "partial";
                o->reasonCode = "TOOL_CONTACT";
            }
            if (!attached(slot)) {
                const auto& params = world.scene().instrument(h.instrument)->numbers;
                placed_.push_back({nextId_++, h.instrument, slot, true, false, c.actual, aperture,
                                   number(params, "holdingForceN", 5.), {}});
                h.position = c.actual.position;
                h.quaternion = c.actual.quaternion;
            }
            if (g.holding()) release(world, slot, {});
            h.active = false;
            finish(h, *o, {});
            continue;
        }
        suction(world, slot);
        const bool grasp = o && o->operation == "grasp";
        if (reaching_[slot]) continue;
        if (!g.holding() && (grasp || (o && aperture < previous_[slot]))) {
            const auto reason = close(world, slot, previous_[slot]);
            // Space closes the jaws but is not a retained grasp request.
            // Publish the actual miss without ending the stroke or changing the grip.
            if (o && o->operation == "apply" && !reason.empty()) {
                const auto* entry = scene_.instrument(h.instrument);
                if (entry && entry->effect == "grasp") o->effectReason = reason;
            }
            if (closing_[slot] && reason == "NO_MATERIAL_BETWEEN_JAWS") {
                if (grasp) h.goal->ticks = 0;            // the jaws are still on their way: the goal lasts until they arrive
                else o->effectReason.clear();
                continue;
            }
            if (grasp && !reason.empty()) {
                if (opened_[slot] > 0.) set_aperture(h, opened_[slot]);
                const auto& spec = h.goal->spec;
                if (reason == "NO_MATERIAL_BETWEEN_JAWS" && spec.stroke() && o->reasonCode.empty() &&
                    norm(spec.pose.position-h.position) > STEER_POSITION_EPS_MM && o->movedMm > 0.) continue;
                finish(h, *o, o->status == "partial" ? "" : reason);
                continue;
            }
        }
        if (o && o->operation == "apply" && h.inserted && !g.holding() && o->effectReason.empty()) {
            const auto* entry = scene_.instrument(h.instrument);
            if (entry && entry->effect == "grasp")
                o->effectReason = aperture <= entry->shape.minAperture && !world.find<Contact>()->hand(slot).contact
                    ? "NO_MATERIAL_BETWEEN_JAWS" : "JAWS_NOT_CLOSING";
        }
        if (g.kind == "jaw") {
            g.clamp = clamp(world, slot);
            if (!g.clamp) release(world, slot, "NO_CLAMP_FORCE");
            else if (pinches(g)) {
                g.closing = g.bears < g.clamp && g.asked < g.thickness;
                g.clamp = std::min(g.clamp, g.bears);
            }
        }
        if (g.holding()) {
            // A body taken after the rigid step is drawn from the next one.
            if (!g.body || (carried_[slot] != g.body && !(revision_ >= 6 && world.find<Rigid>()->stepped()))) constrain(world, slot, dt);
            if (grasp) finish(h, *o, {});
        }
    }
    // A free piece that only the hold kept is a body before the tissue is solved (attach.cpp before_hands).
    auto* attach = world.find<Attach>();
    if (attach && attach->waiting() && (whole_jaw() || attach->separates()) &&
        ((held[LEFT] && !grips_[LEFT].holding()) || (held[RIGHT] && !grips_[RIGHT].holding()))) attach->check(world);
}

void Grasp::after_families(World& world, double) {
    loaded_.clear();
    close_devices(world);
    const auto* soft = world.find<Soft>();
    const auto* contact = world.find<Contact>();
    for (auto& p : placed_) {
        p.reaction = p.attached ? contact->hand(p.owner).softForce : Vec3{};
        if (!p.attached && soft) for (int r = 0; r < static_cast<int>(soft->region_count()); ++r) {
            const auto& sources = contact->row_sources(r);
            const auto& forces = soft->report(r).contactForces;
            for (std::size_t i = 0; i < std::min(sources.size(), forces.size()); ++i)
                if (sources[i].placedId == p.id) p.reaction = p.reaction - forces[i]*sources[i].normal;
        }
    }
    for (int slot : {LEFT, RIGHT}) {
        auto& g = grips_[slot];
        auto& gone = leaving_[slot];
        gone.erase(std::remove_if(gone.begin(), gone.end(), [&](auto id) {
            return id == g.body || !world.find<Rigid>()->touches_tool(slot, id); }), gone.end());
        if (!g.holding()) continue;
        const auto* drive = g.body ? world.find<Rigid>()->driven(g.body, slot) : nullptr;
        if (drive) {
            g.reaction = drive->onToolN;
            g.moment = drive->onToolNmm;
            // What the lag asks for beyond the limits the jaws do not hold: they slide on the piece until it asks for no more.
            const auto axis = rotate(unit(world.tool_pose(slot).quaternion), g.axis);
            const auto pull = drive->stiffness*drive->lagMm, turn = drive->torsion*drive->lagRad;
            const auto held = drive->force.cut(pull, axis, 1.), turned = drive->torque.cut(turn, axis, 1.);
            g.demand = -1.*pull;
            g.lag = norm(held)/drive->stiffness;
            const auto back = (1./drive->stiffness)*(pull-held);
            slide(world, slot, back-dot(back, axis)*axis, drive->torsion > 0. ? (1./drive->torsion)*(turn-turned) : Vec3{},
                  global(world.tool_pose(slot), drive->at));
        }
        const auto pose = world.tool_pose(slot);
        const auto middle = global(pose, patch_of(g).at);
        const auto axis = rotate(unit(pose.quaternion), g.axis);
        bool slides = false;
        g.strain = 0.;
        bool torn = false;
        if (soft) for (int r = 0; r < static_cast<int>(soft->region_count()); ++r) {
            const auto& in = soft->region_input(r);
            std::set<std::int64_t> elements;
            for (const auto& p : g.points) if (p.region == r)
                elements.insert(element(*world.find<MaterialGrid>(), world.scene(), p.cell, in.cellsPerElement));
            if (elements.empty()) continue;
            for (auto gid : elements) loaded_.emplace(r, gid);
            for (const auto& f : soft->report(r).holds) {
                if (f.id > spring(slot, 0) || f.id < spring(slot, g.points.size()-1)) continue;
                if ((-1-f.id)%2 != slot) continue;
                g.reaction = g.reaction - f.force;
                if (!whole_jaw()) continue;
                const auto arm = global(pose, g.at(g.points[(-1-slot-f.id)/2]))-middle;
                g.moment = g.moment - cross(arm-dot(arm, axis)*axis, f.force);
            }
            if (whole_jaw() && g.kind == "jaw") for (const auto& way : soft->report(r).slides) if (way.limit == slot) {
                g.demand = g.demand-way.force;
                for (const auto& [id, back] : way.back) {   // along the closing direction the jaws press it back
                    const auto across = back-dot(back, axis)*axis;
                    auto& p = g.points[(-1-slot-id)/2].local;
                    p = p-rotate(inverse(unit(pose.quaternion)), across);
                    g.slid = std::max(g.slid, norm(across));
                    slides = true;
                }
            }
            if (g.kind == "jaw" && contact && soft->has_mobile(r)) {
                // Internal squeeze cancels in the net grip load. Do not count a
                // shaft touching the bed, a parked tool or the opposite hand.
                std::set<int> held;
                const auto* grid = world.find<MaterialGrid>();
                for (const auto& p : g.points) if (p.region == r) {
                    const int c = soft->mobile_component(r,grid->sample_centre(p.cell,p.sub));
                    if (c >= 0) held.insert(c);
                }
                const auto& sources = contact->row_sources(r);
                const auto& forces = soft->report(r).contactForces;
                for (std::size_t i=0; i<std::min(sources.size(),forces.size()); ++i)
                    if (sources[i].slot == slot && !sources[i].placedId && forces[i] > 0. &&
                        held.count(soft->mobile_contact(r,i)))
                        g.reaction = g.reaction - forces[i]*sources[i].normal;
            }
            if (in.tensileTearStrain > 0.) for (const auto& e : soft->strains(r)) {
                if (!elements.count(e.gid)) continue;
                if (e.tensile > g.strain) {
                    g.strain = e.tensile;
                    g.tearLimit = in.tensileTearStrain;
                }
                torn |= e.tensile > in.tensileTearStrain;
            }
        }
        if (slides) faces(world, slot);
        const double normal = dot(axis, g.reaction);
        g.tangential = norm(g.reaction - normal*axis);
        std::string reason;
        const auto* attach = world.find<Attach>();
        if (torn && !(g.kind == "jaw" && attach && attach->separates())) {   // there the bed parts, the jaws keep what they hold
            ++tears_;  // The cutting family evaluates the same strains and makes the edit after us.
            reason = "GRIP_TEAR";
        } else if (g.kind == "suction") {
            if (norm(g.reaction) > g.vacuumLimit) reason = "SEAL_BROKEN";
        } else if (whole_jaw() && !(g.body && !drive && !world.find<Rigid>()->body(g.body).instrument.empty())) {
            // What the jaws passed on is within their limits. They have lost hold when they have slid off, or when their
            // stretch asks more along the closing direction than keeps them shut.
            if (!g.body) g.lag = norm(g.reaction)/g.stiffness;
            if (g.points.empty()) reason = "GRIP_SLIP";
            else if (std::fabs(dot(axis, g.demand)) > g.clamp && !g.closing) reason = "CLAMP_FORCE_LIMIT";
        } else if (g.tangential > g.friction*g.clamp) reason = "GRIP_SLIP";
        else if (std::fabs(normal) > g.clamp) reason = "CLAMP_FORCE_LIMIT";
        if (!reason.empty()) {
            release(world, slot, reason);
            if (auto* o = control(world, slot)) {
                o->status = "partial";
                o->reasonCode = reason;
                if (auto& goal = world.hands().hand[slot].goal) goal->finish(GoalStatus::Partial, reason);
            }
        }
    }
}

void Grasp::save(Writer& w) const {
    w.u64(extracted_.size());
    for (const auto& [label, count] : extracted_) { w.u32(label); w.u64(count); }
    w.u64(tears_); w.u64(nextId_);
    w.u64(placed_.size());
    for (const auto& p : placed_) {
        w.u64(p.id); w.str(p.instrument); w.u8(p.owner); w.boolean(p.attached); w.boolean(p.yielded);
        w.vec3(p.pose.position); w.quat(p.pose.quaternion); w.f64(p.aperture); w.f64(p.limit); w.vec3(p.reaction);
    }
    for (const auto& g : grips_) {
        w.str(g.kind); w.str(g.instrument); w.str(g.material); w.str(g.reason);
        w.vec3(g.reaction); w.vec3(g.axis);
        w.f64(g.thickness); w.f64(g.stiffness); w.f64(g.clamp); w.f64(g.friction); w.f64(g.tangential);
        w.f64(g.vacuumLimit); w.f64(g.leak); w.f64(g.punch);
        w.f64(g.strain); w.f64(g.tearLimit);
        w.u32(g.body); w.vec3(g.relative.position); w.quat(g.relative.quaternion);
        w.u64(g.points.size());
        for (const auto& p : g.points) write_point(w, p);
    }
    if (revision_ >= 6) for (int slot : {LEFT, RIGHT}) {
        const auto& g = grips_[slot];
        w.f64(opened_[slot]); w.f64(g.asked); w.f64(g.bears);
        for (const auto& p : g.points) w.f64(p.shift);
        w.u64(g.beside.size());
        for (const auto& p : g.beside) write_point(w, p);
        w.u64(leaving_[slot].size());
        for (auto id : leaving_[slot]) w.u32(id);
    }
    if (revision_ >= 5) {
        w.u64(clamps_.size());
        for (const auto& c : clamps_) {
            w.u64(c.id); c.a.save(w); c.b.save(w); w.vec3(c.centre); w.vec3(c.axis); w.f64(c.radius); w.f64(c.force);
        }
    }
}

void Grasp::load(Reader& r, std::uint32_t v) {
    if (v < 4 || v > 7 || v == 6) throw std::invalid_argument("PHYSICS_ARCHIVE_INVALID: grasp version");
    revision_ = v;
    clamps_.clear();
    extracted_.clear();
    for (auto n = r.count(12); n; --n) {
        const auto label = r.u32();
        extracted_[label] = r.u64();
    }
    tears_ = r.u64(); nextId_ = r.u64();
    placed_.resize(r.count(115));
    for (auto& p : placed_) {
        p.id = r.u64(); p.instrument = r.str(); p.owner = r.u8(); p.attached = r.boolean(); p.yielded = r.boolean();
        p.pose = {r.vec3(), r.quat()}; p.aperture = r.f64(); p.limit = r.f64(); p.reaction = r.vec3();
        if (p.owner > RIGHT || !p.id || p.id >= nextId_ || !scene_.instrument(p.instrument) ||
            !(p.limit >= 0.) || !(norm(p.pose.quaternion) > 0.) || !std::isfinite(norm(p.pose.position)))
            throw std::invalid_argument("PHYSICS_ARCHIVE_INVALID: arm");
    }
    for (auto& g : grips_) {
        g.kind = r.str(); g.instrument = r.str(); g.material = r.str(); g.reason = r.str();
        g.reaction = r.vec3(); g.axis = r.vec3();
        g.thickness = r.f64(); g.stiffness = r.f64(); g.clamp = r.f64(); g.friction = r.f64(); g.tangential = r.f64();
        g.vacuumLimit = r.f64(); g.leak = r.f64(); g.punch = r.f64();
        g.strain = r.f64(); g.tearLimit = r.f64();
        g.body = r.u32(); g.relative = {r.vec3(), r.quat()};
        g.points.resize(r.count(44));
        if (g.holding() != (!g.points.empty() || g.body != 0) || (g.holding() && !scene_.instrument(g.instrument)) ||
            (g.holding() && g.kind != "jaw" && g.kind != "suction"))
            throw std::invalid_argument("PHYSICS_ARCHIVE_INVALID: grip");
        for (auto& p : g.points) p = read_point(r, scene_);
    }
    leaving_ = {};
    opened_ = {};
    if (v >= 6) for (int slot : {LEFT, RIGHT}) {
        auto& g = grips_[slot];
        opened_[slot] = r.f64(); g.asked = r.f64(); g.bears = r.f64();
        for (auto& p : g.points) p.shift = r.f64();
        g.beside.resize(r.count(44));
        for (auto& p : g.beside) p = read_point(r, scene_);
        leaving_[slot].resize(r.count(4));
        for (auto& id : leaving_[slot]) id = r.u32();
    }
    if (v >= 5) {
        clamps_.resize(r.count(112));
        for (auto& c : clamps_) {
            c.id = r.u64(); c.a.load(r,scene_); c.b.load(r,scene_);
            c.centre = r.vec3(); c.axis = r.vec3(); c.radius = r.f64(); c.force = r.f64();
            if (!c.id || c.id >= nextId_ || !(c.radius > 0.) || !(c.force > 0.))
                throw std::invalid_argument("PHYSICS_ARCHIVE_INVALID: clamp");
        }
    }
}

}  // namespace resectionlab::physics
