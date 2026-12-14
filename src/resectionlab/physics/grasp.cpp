#include "grasp.hpp"

#include "contact.hpp"
#include "rigid.hpp"
#include "soft.hpp"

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

Outcome* control(World& world, int slot) {
    auto& out = world.pending().outcomes;
    for (auto it = out.rbegin(); it != out.rend(); ++it)
        if (it->slot == slot_name(slot) && it->operation != "exchange" && it->operation != "extract")
            return it->status == "refused" ? nullptr : &*it;
    return nullptr;
}

void finish(Hand& hand, Outcome& outcome, const std::string& reason) {
    if (!reason.empty()) {
        outcome.status = "refused";
        outcome.reasonCode = reason;
    }
    if (hand.goal) hand.goal->finish(outcome.status == "partial" ? GoalStatus::Partial :
        reason.empty() ? GoalStatus::Done : GoalStatus::Refused, outcome.reasonCode);
}

}  // namespace

void Grasp::before_hands(World& world, double) {
    for (int slot : {LEFT, RIGHT}) previous_[slot] = world.hands().hand[slot].aperture(world.tool_shape(slot));
}

std::string Grasp::close(World& world, int slot, double previous) {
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
    const double opened = std::clamp(previous, aperture, shape.maxAperture);
    const auto a = jaws[0]->b0 + opened*jaws[0]->b1, b = jaws[1]->b0 + opened*jaws[1]->b1;
    const double radius = std::min(jaws[0]->radius, jaws[1]->radius);
    const Vec3 direction = any_nonzero(b-a) ? b-a : jaws[1]->b1-jaws[0]->b1;
    if (!any_nonzero(direction)) return "NO_MATERIAL_BETWEEN_JAWS";
    const Vec3 axis = unit(direction), mid = .5*(a+b), centre = global(pose, mid);
    const double half = std::max(radius, .5*norm(b-a));
    const double reach = std::hypot(half, radius);
    auto between = [&](Vec3 p) {
        const Vec3 x = local(pose, p)-mid;
        const double d = dot(x, axis);
        return std::fabs(d) <= half && norm(x-d*axis) <= radius;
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
        lo = std::min(lo, dot(x-mid, axis));
        hi = std::max(hi, dot(x-mid, axis));
        const auto& table = world.scene().label_table();
        const auto label = grid.label(s.cell);
        const auto it = std::lower_bound(table.begin(), table.end(), label,
            [](const LabelEntry& entry, int key){ return entry.label < key; });
        const double mu = number(it->properties, "gripFriction", .5);
        if (g.points.empty() || mu < g.friction) {
            g.material = it->material;
            g.friction = mu;
        }
        g.points.push_back({s.cell, s.sub, s.region, x});
    };
    for (const auto& [id, body] : rigid.bodies()) {
        if (body.cells.empty() || norm(body.pose.position-centre) > body.radius+reach) continue;
        const auto origin = body_origin(body, grid);
        for (const auto& [cell, bits] : body.cells)
            for (int sub = 0; sub < GRID_SAMPLES; ++sub) if ((bits >> sub) & 1 && grid.occupied(cell, sub)) {
                const Vec3 p = global(body.pose, grid.sample_centre(cell, sub)-origin);
                if (between(p)) add({cell, sub, -1, p});
            }
        if (g.points.empty()) continue;
        if (rigid.linked(id)) return "BODY_ATTACHED";
        if (body.motion != Motion::Dynamic) return "BODY_NOT_FREE";
        g.body = id;
        g.relative = {local(pose, body.pose.position), qmul(inverse(unit(pose.quaternion)), body.pose.quaternion)};
        break;
    }
    if (!g.body) for (const auto& sample : candidates(world, centre, reach))
        if (between(sample.position)) add(sample);
    if (g.points.empty()) return "NO_MATERIAL_BETWEEN_JAWS";
    const auto sp = world.scene().spacing();
    const double ds = std::min({sp.x,sp.y,sp.z})/GRID_N;
    g.thickness = hi-lo+ds;
    if (aperture > g.thickness || lo > .5*ds || hi < -.5*ds) return "NO_MATERIAL_BETWEEN_JAWS";
    if (g.body) rigid.set_gripped(g.body, true);
    grips_[slot] = std::move(g);
    return {};
}

void Grasp::release(World& world, int slot, const std::string& reason) {
    auto& g = grips_[slot];
    if (g.body) {
        auto& rigid = *world.find<Rigid>();
        if (rigid.bodies().count(g.body)) rigid.set_gripped(g.body, false);
    }
    for (std::size_t i = 0; i < g.points.size(); ++i)
        if (g.points[i].region >= 0) world.find<Soft>()->remove(g.points[i].region, spring(slot, i));
    g.points.clear();
    g.body = 0;
    g.kind.clear();
    g.reason = reason;
    if (reason.empty()) g = {};
}

void Grasp::constrain(World& world, int slot, double dt) {
    auto& g = grips_[slot];
    const auto pose = world.tool_pose(slot);
    const auto& grid = *world.find<MaterialGrid>();
    g.reaction = {};
    for (const auto& p : g.points) if (!grid.occupied(p.cell, p.sub) || grid.owner(p.cell) != g.body) {
        release(world, slot, "GRIPPED_MATERIAL_LOST");
        return;
    }
    if (g.body) {
        auto& rigid = *world.find<Rigid>();
        const auto& b = rigid.body(g.body);
        const Pose target{global(pose, g.relative.position), unit(qmul(pose.quaternion, g.relative.quaternion))};
        const Vec3 velocity = (1./dt)*(target.position-b.pose.position);
        g.reaction = b.force + b.mass*(world.gravity() - (.001/dt)*(velocity-b.velocity));
        rigid.target(g.body, target);
        return;
    }
    const double stiffness = g.stiffness / g.points.size();
    for (std::size_t i = 0; i < g.points.size(); ++i) {
        const auto& p = g.points[i];
        const auto rest = grid.sample_centre(p.cell, p.sub), target = global(pose, p.local);
        if (p.region < 0) g.reaction = g.reaction + stiffness*(rest-target);
        else world.find<Soft>()->set_hold(p.region, {spring(slot, i), rest, target, stiffness});
    }
}

const PlacedTool* Grasp::attached(int slot) const {
    for (const auto& p : placed_) if (p.attached && p.owner == slot) return &p;
    return nullptr;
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
        const bool exchange = std::any_of(world.pending().outcomes.begin(), world.pending().outcomes.end(),
            [slot](const Outcome& x){ return x.slot == slot_name(slot) && x.operation == "exchange" && x.status == "accepted"; });
        for (auto& p : placed_) if (p.attached && p.owner == slot && h.instrument != p.instrument) {
            p.attached = false;
            if (!o || o->operation != "place") h.inserted = false;
        }
        if (exchange || (o && o->operation == "place")) {
            for (auto& p : placed_) {
                if (p.attached || p.instrument != h.instrument) continue;
                const auto& params = world.scene().instrument(p.instrument)->numbers;
                if (norm(h.position-p.pose.position) > number(params, "pickupRadiusMm", 3.)) continue;
                p.owner = slot;
                p.attached = true;
                h.inserted = true;
                h.position = p.pose.position;
                h.quaternion = p.pose.quaternion;
                if (world.tool_shape(slot).maxAperture > 0.) h.parameters = {{"jawOpeningMm", p.aperture}};
                break;
            }
        }
        auto it = std::find_if(placed_.begin(), placed_.end(), [slot](const auto& p) {
            return p.attached && p.owner == slot;
        });
        if (it == placed_.end() && o && o->operation == "release" && !grips_[slot].holding())
            it = std::find_if(placed_.begin(), placed_.end(), [slot](const auto& p){ return p.owner == slot; });
        if (it == placed_.end()) continue;
        if (o && o->operation == "release") {
            if (it->attached) h.inserted = h.active = false;
            placed_.erase(it);
        } else if (o && (o->operation == "move" || o->operation == "place" || o->operation == "withdraw" ||
                         o->operation == "grasp" || (o->operation == "apply" && o->movedMm > 0.))) {
            placed_.erase(it);
        } else {
            h.position = it->pose.position;
            h.quaternion = it->pose.quaternion;
        }
    }
}

// Neighbour in the 4^3 sub-lattice, across source-cell boundaries as necessary.
bool neighbour(const MaterialGrid& grid, const Scene& scene, std::int64_t& cell, int& sub, int axis, int sign) {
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

void Grasp::suction(World& world, int slot) {
    const auto& hand = world.hands().hand[slot];
    const auto& shape = world.tool_shape(slot);
    auto& g = grips_[slot];
    if (!shape.suctionMouth || !hand.inserted || attached(slot) || !hand.active ||
        std::none_of(shape.parts.begin(), shape.parts.end(), [](const auto& p){ return tool_flag(p.form) == ToolFlag::Suction; })) {
        if (g.kind == "suction" || g.reason == "MOUTH_UNSEALED" || g.reason == "SEAL_BROKEN") release(world, slot, {});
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
        release(world, slot, {});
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

void Grasp::after_hands(World& world, double dt) {
    for (int slot : {LEFT, RIGHT}) {
        auto& h = world.hands().hand[slot];
        auto& g = grips_[slot];
        auto* o = control(world, slot);
        const auto aperture = h.aperture(world.tool_shape(slot));
        if (g.holding() && (!h.inserted || h.instrument != g.instrument || aperture > g.thickness))
            release(world, slot, {});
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
            if (spec.stroke() && !c.limited && !c.stiff &&
                (norm(spec.pose.position-h.position) > STEER_POSITION_EPS_MM ||
                 turn_toward(h.quaternion, spec.pose.quaternion, 0.).angle > STEER_ANGLE_EPS_RAD) &&
                (spec.speed > 0. || o->movedMm > 0.)) continue;
            if (!attached(slot)) {
                const auto& params = world.scene().instrument(h.instrument)->numbers;
                placed_.push_back({nextId_++, h.instrument, slot, true, false, c.actual, aperture,
                                   number(params, "holdingForceN", 5.), {}});
                h.position = c.actual.position;
                h.quaternion = c.actual.quaternion;
            }
            if (g.holding()) release(world, slot, {});
            finish(h, *o, {});
            continue;
        }
        suction(world, slot);
        const bool grasp = o && o->operation == "grasp";
        if (!g.holding() && (grasp || (o && aperture < previous_[slot]))) {
            const auto reason = close(world, slot, previous_[slot]);
            if (grasp && !reason.empty()) {
                const auto& spec = h.goal->spec;
                if (reason == "NO_MATERIAL_BETWEEN_JAWS" && spec.stroke() && o->reasonCode.empty() &&
                    norm(spec.pose.position-h.position) > STEER_POSITION_EPS_MM && o->movedMm > 0.) continue;
                finish(h, *o, o->status == "partial" ? "" : reason);
                continue;
            }
        }
        if (g.holding()) {
            constrain(world, slot, dt);
            if (grasp) finish(h, *o, {});
        }
    }
}

void Grasp::after_families(World& world, double) {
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
        if (!g.holding()) continue;
        g.strain = 0.;
        bool torn = false;
        if (soft) for (int r = 0; r < static_cast<int>(soft->region_count()); ++r) {
            const auto& in = soft->region_input(r);
            std::set<std::int64_t> elements;
            for (const auto& p : g.points) if (p.region == r)
                elements.insert(element(*world.find<MaterialGrid>(), world.scene(), p.cell, in.cellsPerElement));
            if (elements.empty()) continue;
            for (const auto& f : soft->report(r).holds) {
                if (f.id > spring(slot, 0) || f.id < spring(slot, g.points.size()-1)) continue;
                if ((-1-f.id)%2 == slot) g.reaction = g.reaction - f.force;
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
        const auto axis = rotate(unit(world.tool_pose(slot).quaternion), g.axis);
        const double normal = dot(axis, g.reaction);
        g.tangential = norm(g.reaction - normal*axis);
        std::string reason;
        if (torn) {
            ++tears_;  // The cutting family evaluates the same strains and makes the edit after us.
            reason = "GRIP_TEAR";
        } else if (g.kind == "suction") {
            if (norm(g.reaction) > g.vacuumLimit) reason = "SEAL_BROKEN";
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
        for (const auto& p : g.points) {
            w.i64(p.cell); w.u32(p.sub); w.i64(p.region); w.vec3(p.local);
        }
    }
}

void Grasp::load(Reader& r, std::uint32_t v) {
    if (v != version()) throw std::invalid_argument("PHYSICS_ARCHIVE_INVALID: grasp version");
    tears_ = r.u64(); nextId_ = r.u64();
    placed_.resize(r.count(115));
    for (auto& p : placed_) {
        p.id = r.u64(); p.instrument = r.str(); p.owner = r.u8(); p.attached = r.boolean(); p.yielded = r.boolean();
        p.pose = {r.vec3(), r.quat()}; p.aperture = r.f64(); p.limit = r.f64(); p.reaction = r.vec3();
        if (p.owner > RIGHT || !p.id || p.id >= nextId_) throw std::invalid_argument("PHYSICS_ARCHIVE_INVALID: arm");
    }
    for (auto& g : grips_) {
        g.kind = r.str(); g.instrument = r.str(); g.material = r.str(); g.reason = r.str();
        g.reaction = r.vec3(); g.axis = r.vec3();
        g.thickness = r.f64(); g.stiffness = r.f64(); g.clamp = r.f64(); g.friction = r.f64(); g.tangential = r.f64();
        g.vacuumLimit = r.f64(); g.leak = r.f64(); g.punch = r.f64();
        g.strain = r.f64(); g.tearLimit = r.f64();
        g.body = r.u32(); g.relative = {r.vec3(), r.quat()};
        g.points.resize(r.count(44));
        for (auto& p : g.points) {
            p.cell = r.i64(); p.sub = static_cast<int>(r.u32()); p.region = static_cast<int>(r.i64()); p.local = r.vec3();
            if (p.cell < 0 || p.sub < 0 || p.sub >= GRID_SAMPLES || p.region < -1)
                throw std::invalid_argument("PHYSICS_ARCHIVE_INVALID: grip point");
        }
    }
}

}  // namespace resectionlab::physics
