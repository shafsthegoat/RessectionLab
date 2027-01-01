#include "hands.hpp"

#include "grasp.hpp"
#include "contact.hpp"
#include "rigid.hpp"

#include <algorithm>
#include <cmath>
#include <stdexcept>

namespace resectionlab::physics {

namespace {

constexpr std::uint32_t HANDS_ARCHIVE_VERSION = 1;
constexpr double PI = 3.141592653589793;

const char* const KIND_NAMES[] = {"place", "move", "steer", "apply", "hold", "grasp", "release", "withdraw",
                                  "activate", "deactivate", "exchange", "extract", "letGo"};
const char* const STATUS_NAMES[] = {"active", "withdrawn", "done", "partial", "refused", "replaced", "cancelled"};

[[noreturn]] void invalid(const std::string& what) { throw std::invalid_argument("EPISODE_GOAL_INVALID: " + what); }

double checked(double value, const std::string& label, double low, double high) {
    if (!std::isfinite(value) || !(low <= value && value <= high)) invalid(label);
    return value;
}

bool finite(Vec3 v) { return std::isfinite(v.x) && std::isfinite(v.y) && std::isfinite(v.z); }
bool finite(Quat q) { return std::isfinite(q.x) && std::isfinite(q.y) && std::isfinite(q.z) && std::isfinite(q.w); }

void write_numbers(Writer& w, const NumericMap& map) {
    w.u64(map.size());
    for (const auto& [key, value] : map) {
        w.str(key);
        w.f64(value);
    }
}

NumericMap read_numbers(Reader& r) {
    NumericMap map(r.count(16));
    for (auto& entry : map) {
        entry.first = r.str();
        entry.second = r.f64();
    }
    return map;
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

void merge(NumericMap& into, const NumericMap& from) {
    for (const auto& [key, value] : from) {
        auto at = std::lower_bound(into.begin(), into.end(), key,
                                   [](const auto& entry, const std::string& k) { return entry.first < k; });
        if (at != into.end() && at->first == key) at->second = value;
        else into.insert(at, {key, value});
    }
}

GoalEvent event_of(int slot, const Goal& goal) {
    return {slot_name(slot), kind_name(goal.spec.kind), status_name(goal.status), goal.reason, goal.inputSeq,
            goal.endSeq};
}

}  // namespace

const char* slot_name(int slot) { return slot == LEFT ? "left" : "right"; }
const char* kind_name(GoalKind kind) { return KIND_NAMES[static_cast<int>(kind)]; }
const char* status_name(GoalStatus status) { return STATUS_NAMES[static_cast<int>(status)]; }

bool one_tick(GoalKind k) {
    return k == GoalKind::Place || k == GoalKind::Hold || k == GoalKind::Grasp || k == GoalKind::Release ||
           k == GoalKind::Activate || k == GoalKind::Deactivate;
}
bool between_ticks(GoalKind k) { return k == GoalKind::Exchange || k == GoalKind::Extract || k == GoalKind::LetGo; }
bool pose_target(GoalKind k) { return k == GoalKind::Move || k == GoalKind::Steer; }
bool stroke_kind(GoalKind k) { return k == GoalKind::Hold || k == GoalKind::Grasp; }

// A stationary aperture edit is still an ordinary move, without a powered stroke.
// Earlier recordings with tray settings on their pose targets keep their no-op.
static bool jaw_motion(const NumericMap& parameters, double revision) {
    bool edit = false, opening = false;
    for (const auto& [key, value] : parameters) {
        if (key == "jawMotionRevision" && value == revision) edit = true;
        if (key == "jawOpeningMm") opening = true;
    }
    return edit && opening;
}

bool GoalSpec::finger_target() const {
    return (kind == GoalKind::Move || kind == GoalKind::Steer || kind == GoalKind::Grasp || kind == GoalKind::Apply)
        && jaw_motion(parameters, 2.);
}

bool GoalSpec::steering() const {
    return kind == GoalKind::Move || kind == GoalKind::Steer || kind == GoalKind::Withdraw || stroke();
}

bool GoalSpec::steering_v2() const {
    return kind == GoalKind::Move && std::any_of(parameters.begin(), parameters.end(), [](const auto& item) {
        return item.first == "steeringRevision" && item.second == 2.;
    });
}

std::optional<int> GoalSpec::sample_axes() const {
    if (kind != GoalKind::Move && kind != GoalKind::Apply) return std::nullopt;
    bool sampled = false;
    int axes = 3;
    for (const auto& [key, value] : parameters) {
        if (key == "poseSampleRevision") sampled = value == 2.;
        if (key == "poseSampleAxes") axes = value == 3. ? 3 : value == 2. ? 2 : value == 1. ? 1 : 0;
    }
    if (!sampled) return std::nullopt;
    return axes;
}

// --- validation (surgical_episode_loop.validate_goal) ------------------------------------------------------------
GoalSpec validate_goal(const GoalInput& in) {
    GoalSpec g;
    int kind = -1;
    for (int i = 0; i < 13; ++i)
        if (in.kind == KIND_NAMES[i]) kind = i;
    if (kind < 0) invalid("fields or kind");
    g.kind = static_cast<GoalKind>(kind);
    if (in.slot == "left") g.slot = LEFT;
    else if (in.slot == "right") g.slot = RIGHT;
    else invalid("slot");
    if (in.parameters.size() > GOAL_PARAMETER_LIMIT) invalid("parameters");
    for (std::size_t i = 0; i < in.parameters.size(); ++i) {
        const auto& [key, value] = in.parameters[i];
        if (!std::isfinite(value)) invalid("parameter " + key);
        for (std::size_t j = 0; j < i; ++j)
            if (in.parameters[j].first == key) invalid("parameters");
    }
    g.parameters = in.parameters;
    const auto parameter = [&](const char* name, double fallback = 0.) {
        for (const auto& [key, value] : g.parameters) if (key == name) return value;
        return fallback;
    };
    const auto revision = parameter("steeringRevision", 1.);
    if (revision != 1. && revision != 2.) invalid("steeringRevision");
    const auto turnRelease = parameter("turnReleaseRevision", 1.);
    if (turnRelease != 1. && turnRelease != 2.) invalid("turnReleaseRevision");
    if (revision == 2.) {
        // These caps never apply to clicks, withdrawal, velocity, assisted
        // strokes or pivots. A missing axis mask must not grant motion.
        const auto axes = parameter("poseSampleAxes", -1.);
        const auto seq = parameter("poseSampleSeq");
        if (g.kind != GoalKind::Move || in.hasPivot || parameter("poseSampleRevision") != 2. ||
            axes != std::floor(axes) || axes < 0. || axes > 3. ||
            seq != std::floor(seq) || seq < 1. || seq > 9007199254740991. ||
            parameter("poseSampleMaxAgeMs", TRACKED_MAX_AGE_MS) != TRACKED_MAX_AGE_MS ||
            parameter("releasePush") || parameter("pressN") || parameter("stroke") ||
            parameter("trackedReturnRevision") || parameter("steerReleaseRevision"))
            invalid("steeringRevision requires a direct pose sample");
    }
    const bool stroke = stroke_kind(g.kind) && in.hasPose;
    if (g.kind == GoalKind::Place || g.kind == GoalKind::Move || stroke) {
        // A zero orientation cannot be normalised (the Python reference would carry NaN into the pose).
        if (!in.hasPose || !finite(in.pose.position) || !finite(in.pose.quaternion) ||
            (in.pose.quaternion.x == 0. && in.pose.quaternion.y == 0. && in.pose.quaternion.z == 0. &&
             in.pose.quaternion.w == 0.))
            invalid("pose");
        g.hasPose = true;
        g.pose = in.pose;
    } else if (in.hasPose) {
        invalid("only place, move, hold and grasp take a pose");
    }
    if (g.kind == GoalKind::Move || g.kind == GoalKind::Steer || g.kind == GoalKind::Withdraw || stroke) {
        const auto maxSpeed = revision == 2. ? TRACKED_SPEED_MM_PER_S : STEER_MAX_SPEED_MM_PER_S;
        g.speed = checked(in.hasSpeed ? in.speed : maxSpeed, "speed", 0., maxSpeed);
        g.angular = checked(in.hasAngular ? in.angular : STEER_DEFAULT_ANGULAR_DEG_PER_S, "angular speed", 0.,
                            revision == 2. ? TRACKED_ANGULAR_DEG_PER_S : STEER_MAX_ANGULAR_DEG_PER_S);
    }
    if (pose_target(g.kind)) g.apply = in.hasApply && in.apply;
    if (g.kind == GoalKind::Move || stroke) {
        if (in.hasPivot && !finite(in.pivot)) invalid("pivot");
        g.hasPivot = in.hasPivot;
        if (in.hasPivot) g.pivot = in.pivot;
    }
    if (g.kind == GoalKind::Steer) {
        if (!in.hasVelocity || !finite(in.velocity)) invalid("velocity");
        g.velocity = in.velocity;
        if (norm(g.velocity) > g.speed + 1e-9) invalid("velocity above the speed cap");
    }
    if (g.kind == GoalKind::Apply && in.hasSeconds) {
        g.hasSeconds = true;
        g.seconds = checked(in.seconds, "seconds", 0., 3600.);
    }
    if (g.kind == GoalKind::Withdraw)
        g.distance = checked(in.hasDistance ? in.distance : WITHDRAW_DISTANCE_MM, "distance", 0., 250.);
    if (g.kind == GoalKind::Exchange) {
        if (!in.hasInstrument) invalid("instrument");
        g.instrument = in.instrument;
    }
    return g;
}

void GoalSpec::save(Writer& w) const {
    w.u8(static_cast<std::uint8_t>(kind));
    w.u8(static_cast<std::uint8_t>(slot));
    write_numbers(w, parameters);
    w.boolean(hasPose);
    write_pose(w, pose);
    w.f64(speed);
    w.f64(angular);
    w.boolean(apply);
    w.boolean(hasPivot);
    w.vec3(pivot);
    w.vec3(velocity);
    w.boolean(hasSeconds);
    w.f64(seconds);
    w.f64(distance);
    w.str(instrument);
}

void GoalSpec::load(Reader& r) {
    const auto k = r.u8();
    if (k >= 13) throw std::invalid_argument("PHYSICS_ARCHIVE_INVALID: goal kind");
    kind = static_cast<GoalKind>(k);
    const auto s = r.u8();
    if (s > 1) throw std::invalid_argument("PHYSICS_ARCHIVE_INVALID: goal slot");
    slot = s;
    parameters = read_numbers(r);
    hasPose = r.boolean();
    pose = read_pose(r);
    speed = r.f64();
    angular = r.f64();
    apply = r.boolean();
    hasPivot = r.boolean();
    pivot = r.vec3();
    velocity = r.vec3();
    hasSeconds = r.boolean();
    seconds = r.f64();
    distance = r.f64();
    instrument = r.str();
}

// --- steering (surgical_live_loop.steer_pose) --------------------------------------------------------------------
SteerResult steer_pose(const Pose& state, const SteerIntent& intent, double quantum) {
    SteerResult result;
    result.pose = state;
    if (intent.holdPosition) return result;
    const Vec3 p0 = state.position;
    const Quat q0 = unit(state.quaternion);
    Vec3 delta = intent.target.position - p0;
    const double length = norm(delta);
    const double reach = intent.speed * quantum;
    if (length > reach) delta = reach > 0 ? delta * (reach / length) : delta * 0.;
    Vec3 p1 = p0 + delta;
    const double turn = intent.angular * (PI / 180.) * quantum;
    Turn turned;
    if (!intent.hasPivot) {
        turned = turn_toward(q0, intent.target.quaternion, turn);
    } else {
        const Vec3 pivot = intent.pivot;
        const Vec3 current_lever = p0 - pivot;
        Vec3 lever = p1 - pivot;
        const double distance = std::hypot(lever.x, lever.y, lever.z);
        Vec3 axis0 = rotate(q0, {0., 0., 1.});
        if (std::min(distance, std::hypot(current_lever.x, current_lever.y, current_lever.z)) <
                STEER_MIN_PIVOT_DISTANCE_MM ||
            dot(lever, axis0) <= 0) {
            result.blocked = true;
            result.reason = TIP_BEYOND_PIVOT;
            return result;
        }
        axis0 = unit(axis0);
        const Vec3 current_axis = unit(current_lever);
        if (std::atan2(norm(cross(axis0, current_axis)), dot(axis0, current_axis)) > STEER_ANGLE_EPS_RAD) {
            p1 = p0;
            turned = turn_toward(q0, qmul(arc(axis0, current_axis), q0), turn);
        } else {
            const double axial = dot(lever, axis0);
            const double transverse = norm(lever - axis0 * axial);
            if (std::atan2(transverse, axial) > turn) {
                const double start_axial = dot(p0 - pivot, axis0);
                // Shorten the lateral excursion until transverse / axial is tan(turn), keeping the direction.
                const double limit = std::tan(turn);
                const double fraction = limit * start_axial / (transverse - limit * (axial - start_axial));
                p1 = p0 + fraction * delta;
                lever = p1 - pivot;
            }
            turned = turn_toward(q0, qmul(arc(axis0, unit(lever)), q0), turn);
        }
    }
    result.moved = norm(p1 - p0) > STEER_POSITION_EPS_MM || turned.angle > STEER_ANGLE_EPS_RAD;
    if (result.moved) result.pose = {p1, turned.q};
    return result;
}

// --- goals (surgical_episode_loop.Goal) --------------------------------------------------------------------------
Goal::Goal(GoalSpec s, double rate, std::int64_t seq) : spec(std::move(s)), inputSeq(seq) {
    if (spec.hasSeconds) {
        hasLimit = true;
        // Python round(): to nearest, ties to even (the default floating-point rounding mode).
        limit = static_cast<std::uint64_t>(std::max(1., std::nearbyint(spec.seconds * rate)));
    }
}

bool Goal::yields() const {
    const auto k = spec.kind;
    return sampled && (pose_target(k) || one_tick(k) || (k == GoalKind::Apply && !spec.hasSeconds));
}

std::optional<Control> Goal::control(const Hand& hand, double rate, const ToolShape& shape, std::uint64_t now) {
    noEffectReason.clear();
    const double tick = 1. / rate;
    const auto kind = spec.kind;
    Control control;
    control.operation = kind_name(kind);
    control.parameters = spec.parameters;
    // A tracked sample requests one increment unless the goal explicitly
    // opts into steering 2. Identity and duration stay off the instrument.
    const auto sample = spec.sample_axes();
    if (sample) {
        const bool extended = spec.steering_v2();
        if (extended ? !hasLimit || now >= limit || ticks >= TRACKED_MAX_TICKS : ticks != 0) {
            finish(GoalStatus::Done, "SAMPLE_COMPLETE");
            return std::nullopt;
        }
        auto& p = control.parameters;
        p.erase(std::remove_if(p.begin(), p.end(), [](const auto& x) {
            return x.first == "poseSampleRevision" || x.first == "poseSampleAxes" || x.first == "poseSampleSeq";
        }), p.end());
    }
    // ASSUMED: 20 mm/s centre-to-centre (as for ordinary grip closure),
    // i.e. 10 mm/s per symmetric tip even at a stationary pose.
    // The target lives in the recorded goal. Only this tick's request
    // goes to the hand, from the last aperture admitted by contact.
    bool fingers = false;
    if (spec.finger_target()) {
        const double start = hand.aperture(shape);
        double step = 20. * tick;
        for (const auto& [key, value] : spec.parameters)
            if (key == "jawSpeedMmPerSecond" && value > 0.) step = std::min(step, value * tick);
        for (const auto& part : shape.parts) {
            const double scale = std::max(norm(part.a1), norm(part.b1));
            if (scale > 0.) step = std::min(step, tick * STEER_MAX_SPEED_MM_PER_S / scale);
        }
        for (auto& [key, value] : control.parameters) if (key == "jawOpeningMm") {
            const double target = std::clamp(value, shape.minAperture, shape.maxAperture);
            fingers = !ticks || std::abs(target - start) > 1e-9;
            value = std::clamp(target, start - step, start + step);
        }
    }
    if ((one_tick(kind) && !spec.hasPose) || kind == GoalKind::Place) {
        if (ticks) {
            finish(GoalStatus::Done);
            return std::nullopt;
        }
        if (kind == GoalKind::Place) {
            control.hasPath = true;
            control.path = spec.pose;
        }
        return control;
    }
    if (kind == GoalKind::Apply) {
        if (hasLimit && ticks >= limit) {
            finish(GoalStatus::Done);
            return std::nullopt;
        }
        return control;
    }
    if (kind == GoalKind::Withdraw) {
        if (retracted >= spec.distance - 1e-9) {
            if (ticks && status == GoalStatus::Withdrawn) {
                finish(GoalStatus::Done);
                return std::nullopt;
            }
            status = GoalStatus::Withdrawn;
            control.operation = "withdraw";
            control.parameters.clear();
            return control;
        }
        const double step = std::min(spec.speed * tick, spec.distance - retracted);
        retracted += step;
        control.operation = "move";
        control.parameters.clear();
        control.hasPath = true;
        control.path = {hand.position - rotate(unit(hand.quaternion), {0., 0., 1.}) * step, hand.quaternion};
        return control;
    }
    if (kind == GoalKind::Steer) {
        // A press (contact.cpp PRESS) holds the tool on the tissue with no velocity of its own.
        const bool pressing = [&] { for (const auto& [key, x] : spec.parameters) if (key == "pressN" && x > 0.) return true; return false; }();
        if (!any_nonzero(spec.velocity) && !spec.apply && !pressing && !fingers) {
            noEffectReason = "ZERO_STEERING_VELOCITY";
            return std::nullopt;
        }
        control.operation = spec.apply ? "apply" : "move";
        control.hasPath = true;
        control.path = {hand.position + spec.velocity * tick, hand.quaternion};
        return control;
    }
    // move, or a hold or grasp stroke
    SteerIntent intent;
    intent.target = spec.pose;
    if (sample && !(*sample & 1)) intent.target.position = hand.position;
    if (sample && !(*sample & 2)) intent.target.quaternion = hand.quaternion;
    intent.speed = spec.speed;
    intent.angular = spec.angular;
    intent.hasPivot = spec.hasPivot;
    intent.pivot = spec.pivot;
    const auto steered = steer_pose(hand.pose(), intent, tick);
    if (steered.blocked) {
        finish(GoalStatus::Refused, steered.reason);
        return std::nullopt;
    }
    if (stroke_kind(kind)) {
        if (!steered.moved && !ticks) return control;   // at the pose already: in place
        // At the pose, or the jaws took hold: the stroke ends there.
        if (!steered.moved) {
            finish(GoalStatus::Done);
            return std::nullopt;
        }
        control.hasPath = true;
        control.path = steered.pose;
        return control;
    }
    if (!steered.moved) {
        if (fingers || (sample && spec.apply)) {
            if (spec.apply) control.operation = "apply";
            return control;
        }
        if (!ticks && !spec.apply && jaw_motion(spec.parameters, 1.)) return control;
        noEffectReason = "TARGET_ALREADY_REACHED";
        finish(GoalStatus::Done);
        return std::nullopt;
    }
    control.operation = spec.apply ? "apply" : "move";
    control.hasPath = true;
    control.path = steered.pose;
    return control;
}

void Goal::save(Writer& w) const {
    spec.save(w);
    w.i64(inputSeq);
    w.i64(endSeq);
    w.u64(ticks);
    w.u64(sampled);
    w.u8(static_cast<std::uint8_t>(status));
    w.str(noEffectReason);
    w.str(reason);
    w.f64(retracted);
    w.boolean(hasLimit);
    w.u64(limit);
}

void Goal::load(Reader& r) {
    spec.load(r);
    inputSeq = r.i64();
    endSeq = r.i64();
    ticks = r.u64();
    sampled = r.u64();
    const auto s = r.u8();
    if (s >= 7) throw std::invalid_argument("PHYSICS_ARCHIVE_INVALID: goal status");
    status = static_cast<GoalStatus>(s);
    noEffectReason = r.str();
    reason = r.str();
    retracted = r.f64();
    hasLimit = r.boolean();
    limit = r.u64();
}

// --- hands -------------------------------------------------------------------------------------------------------
void Hand::save(Writer& w) const {
    w.str(instrument);
    w.vec3(position);
    w.quat(quaternion);
    w.boolean(inserted);
    w.boolean(active);
    write_numbers(w, parameters);
    w.boolean(goal.has_value());
    if (goal) goal->save(w);
    w.u64(queue.size());
    for (const auto& g : queue) g.save(w);
}

void Hand::load(Reader& r) {
    instrument = r.str();
    position = r.vec3();
    quaternion = r.quat();
    inserted = r.boolean();
    active = r.boolean();
    parameters = read_numbers(r);
    goal.reset();
    if (r.boolean()) {
        goal.emplace();
        goal->load(r);
    }
    queue.assign(r.count(64), Goal());
    for (auto& g : queue) g.load(r);
}

Outcome apply_free(Hand& hand, int slot, const Control& control, bool material) {
    Outcome o;
    o.slot = slot_name(slot);
    o.operation = control.operation;
    o.status = "accepted";
    const auto& op = control.operation;
    if (!material && (op == "hold" || op == "grasp" || op == "release")) {
        o.status = "refused";
        o.reasonCode = NOT_YET_NATIVE;
        return o;
    }
    const Vec3 before = hand.position;
    if (control.hasPath) {
        hand.position = control.path.position;
        hand.quaternion = op == "place" ? unit(control.path.quaternion) : control.path.quaternion;
    }
    if (op == "place") hand.inserted = true;
    else if (op == "activate") hand.active = true;
    else if (op == "deactivate") hand.active = false;
    else if (op == "withdraw") hand.inserted = hand.active = false;
    merge(hand.parameters, control.parameters);
    o.movedMm = norm(hand.position - before);
    return o;
}

void Hands::replace(int slot, HandsOutput& out) {
    auto& h = hand[slot];
    if (!h.goal) return;
    Goal previous = std::move(*h.goal);
    h.goal.reset();
    previous.finish(one_tick(previous.spec.kind) && previous.ticks ? GoalStatus::Done : GoalStatus::Replaced);
    out.events.push_back(event_of(slot, previous));
}

void Hands::take_next(int slot) {
    auto& h = hand[slot];
    if (!h.queue.empty()) {
        h.goal = std::move(h.queue.front());
        h.queue.erase(h.queue.begin());
    }
}

void Hands::end(int slot, HandsOutput& out) {
    auto& h = hand[slot];
    if (h.goal) {
        out.events.push_back(event_of(slot, *h.goal));
        h.goal.reset();
    }
    take_next(slot);   // keep the hand busy while input waits
}

void Hands::run_between_ticks(int slot, World& world, HandsOutput& out) {
    auto& h = hand[slot];
    Goal goal = std::move(*h.goal);
    h.goal.reset();
    Outcome o;
    o.slot = slot_name(slot);
    o.operation = kind_name(goal.spec.kind);
    o.inputSeq = goal.inputSeq;
    goal.sampled += 1;
    if (goal.spec.kind == GoalKind::Exchange && world.scene().instrument(goal.spec.instrument) != nullptr) {
        // The new instrument starts inactive with its own (empty) parameters.
        h.instrument = goal.spec.instrument;
        h.active = false;
        h.parameters.clear();
        if (auto* grasp = world.find<Grasp>()) grasp->exchanged(world, slot);
        goal.ticks += 1;
        goal.finish(GoalStatus::Done);
        o.status = "accepted";
    } else if (goal.spec.kind == GoalKind::LetGo && world.find<Rigid>()) {
        bool handBack = false;
        for (const auto& [key, x] : goal.spec.parameters) handBack |= key == "handBack" && x > 0.;
        auto* grasp = handBack ? world.find<Grasp>() : nullptr;
        if (!grasp || !grasp->leave(world, slot, o.reasonCode)) o.reasonCode = world.find<Rigid>()->let_go(slot);
        o.status = o.reasonCode.empty() ? "accepted" : "refused";
        goal.finish(o.reasonCode.empty() ? GoalStatus::Done : GoalStatus::Refused, o.reasonCode);
    } else if (goal.spec.kind == GoalKind::Extract && world.find<Grasp>()) {
        o.reasonCode = world.find<Grasp>()->extract(world, slot, o);
        o.status = o.reasonCode.empty() ? "accepted" : "refused";
        goal.finish(o.reasonCode.empty() ? GoalStatus::Done : GoalStatus::Refused, o.reasonCode);
    } else {
        o.status = "refused";
        o.reasonCode = goal.spec.kind == GoalKind::Exchange ? "UNKNOWN_INSTRUMENT" : NOT_YET_NATIVE;
        goal.finish(GoalStatus::Refused, o.reasonCode);
    }
    out.outcomes.push_back(o);
    out.events.push_back(event_of(slot, goal));
}

Goal* Hands::promote(int slot, World& world, HandsOutput& out) {
    auto& h = hand[slot];
    while (true) {
        if (h.goal && between_ticks(h.goal->spec.kind)) {
            run_between_ticks(slot, world, out);
            take_next(slot);
            continue;
        }
        if (!h.queue.empty() && (!h.goal || h.goal->yields())) {
            replace(slot, out);
            take_next(slot);
            continue;
        }
        return h.goal ? &*h.goal : nullptr;
    }
}

bool Hands::over_dwell(const GoalSpec& spec) const {
    const auto& h = hand[spec.slot];
    const Goal* tail = !h.queue.empty() ? &h.queue.back() : (h.goal ? &*h.goal : nullptr);
    return pose_target(spec.kind) && spec.apply && tail && !tail->sampled && tail->spec.kind == GoalKind::Apply && !tail->spec.hasSeconds;
}

void Hands::set_goal(const GoalSpec& spec, std::int64_t seq, double rate, World& world, HandsOutput& out) {
    const int slot = spec.slot;
    auto& h = hand[slot];
    Goal fresh(spec, rate, seq);
    if (spec.steering_v2()) {
        // Use the existing archived limit as an absolute world-tick boundary.
        // Waiting in the queue uses the same budget as running in free flight.
        const auto budget = std::min(TRACKED_MAX_TICKS, static_cast<std::uint64_t>(rate * TRACKED_MAX_AGE_MS / 1000.));
        fresh.hasLimit = true;
        fresh.limit = world.clock().ticks + budget;
    }
    Goal* tail = !h.queue.empty() ? &h.queue.back() : (h.goal ? &*h.goal : nullptr);
    if (tail && !tail->sampled && pose_target(spec.kind) &&
        (pose_target(tail->spec.kind) || (spec.overDwell && over_dwell(spec)))) {
        // A stale pose target (or, live, a dwell) that no tick sampled: the newer target takes its place.
        if (!h.queue.empty()) {
            tail->finish(GoalStatus::Replaced);
            out.events.push_back(event_of(slot, *tail));
            h.queue.pop_back();
        } else {
            replace(slot, out);
        }
    }
    // Releasing a moving tool interrupts even a timed application or withdrawal.
    const bool releaseNow = spec.kind == GoalKind::LetGo && h.goal && h.goal->sampled;
    if (!h.queue.empty() || (h.goal && !h.goal->yields() && !releaseNow)) {
        h.queue.push_back(std::move(fresh));   // waits its turn: an unsampled goal is never dropped
        return;
    }
    replace(slot, out);
    h.goal = std::move(fresh);
    if (between_ticks(spec.kind)) run_between_ticks(slot, world, out);
}

bool Hands::cancel_goal(int slot, std::int64_t seq, const std::string& reason, HandsOutput& out) {
    auto& h = hand[slot];
    std::vector<Goal> ended;
    if (h.goal) ended.push_back(std::move(*h.goal));
    h.goal.reset();
    for (auto& g : h.queue) ended.push_back(std::move(g));
    h.queue.clear();
    for (auto& g : ended) {
        g.finish(GoalStatus::Cancelled, reason);
        g.endSeq = seq;
        out.events.push_back(event_of(slot, g));
    }
    return !ended.empty();
}

void Hands::tick(double rate, World& world, HandsOutput& out) {
    const auto& scene = world.scene();
    std::array<std::optional<Control>, 2> controls;
    for (int slot = LEFT; slot <= RIGHT; ++slot) {
        auto& h = hand[slot];
        if (!h.goal && h.queue.empty()) continue;
        Goal* goal = promote(slot, world, out);
        while (goal) {
            goal->sampled += 1;
            auto control = goal->control(h, rate, world.tool_shape(slot), world.clock().ticks);
            if (!control) {
                Outcome o;
                o.slot = slot_name(slot);
                o.operation = kind_name(goal->spec.kind);
                o.inputSeq = goal->inputSeq;
                if (goal->status == GoalStatus::Refused) {
                    o.status = "refused";
                    o.reasonCode = goal->reason == TIP_BEYOND_PIVOT ? "TIP_NOT_BEYOND_PIVOT" : goal->reason;
                    out.outcomes.push_back(o);
                } else if (!goal->noEffectReason.empty()) {
                    o.status = "accepted";
                    o.reasonCode = goal->noEffectReason;
                    out.outcomes.push_back(o);
                }
            }
            if (goal->status != GoalStatus::Active && goal->status != GoalStatus::Withdrawn) {
                const auto kind = goal->spec.kind;
                const auto ran = goal->ticks;
                end(slot, out);
                Goal* head = h.goal ? &*h.goal : nullptr;
                if (!control && one_tick(kind) && ran && head && !between_ticks(head->spec.kind)) {
                    // A one-tick goal whose control ran earlier ends here without one: the next goal takes this tick.
                    goal = head;
                    continue;
                }
            } else if (control) {
                controls[slot] = std::move(control);
            }
            break;
        }
    }
    for (int slot = LEFT; slot <= RIGHT; ++slot) {
        if (!controls[slot]) continue;
        auto& h = hand[slot];
        auto& control = *controls[slot];
        const auto& shape = tool_shape(slot, scene);
        const auto* grasp = world.find<Grasp>();
        // Grasp resolves the outcome at the tool's actual pose, after contact.
        if (scene.material() && shape.maxAperture > 0. &&
            (control.operation == "grasp" || control.operation == "release") &&
            std::none_of(control.parameters.begin(), control.parameters.end(),
                         [](const auto& p){ return p.first == "jawOpeningMm"; })) {
            double opening = control.operation == "grasp" ? shape.minAperture : shape.defaultAperture;
            // Unclamping a wide rigid piece must not close the cups through its faces
            // before the next rigid sweep. An explicit opening remains an operator command.
            if (control.operation == "release" && grasp && grasp->hand(slot).body) {
                const auto& params = scene.instrument(h.instrument)->numbers;
                if (std::any_of(params.begin(), params.end(), [](const auto& p) {
                        return p.first == "cupReleaseRevision" && p.second == 2.;
                    })) opening = std::max(opening, h.aperture(shape));
            }
            control.parameters.emplace_back("jawOpeningMm", opening);
        }
        Outcome o;
        if (control.operation == "move" && shape.maxAperture <= 0. &&
            (jaw_motion(control.parameters, 1.) || jaw_motion(control.parameters, 2.))) {
            o.slot = slot_name(slot);
            o.operation = control.operation;
            o.status = "refused";
            o.reasonCode = "TOOL_HAS_NO_JAWS";
        } else if (grasp && h.instrument.empty() && world.find<Rigid>()->version() >= 5) {
            o.slot = slot_name(slot);
            o.operation = control.operation;
            o.status = "refused";
            o.reasonCode = "EMPTY_HAND";
        } else if (control.operation == "place" && grasp && (grasp->hand(slot).holding() || grasp->attached(slot))
            && world.find<Contact>()->version() >= 6) {
            o.slot = slot_name(slot);
            o.operation = control.operation;
            o.status = "refused";
            o.reasonCode = "MOVE_HELD_TOOL";
        } else {
            // A world can start without priming (including a stiff-only
            // scene). Sweep even the first tracked increment from the
            // inserted pose, before apply_free advances the command.
            if (h.goal && h.goal->spec.steering_v2()) {
                if (auto* contact = world.find<Contact>()) contact->track_inserted(world, slot);
            }
            o = apply_free(h, slot, control, scene.material() != nullptr);
        }
        o.inputSeq = h.goal ? h.goal->inputSeq : -1;
        if (o.status == "refused") {
            h.goal->finish(GoalStatus::Refused, o.reasonCode);
            end(slot, out);
        } else if (h.goal) {
            h.goal->ticks += 1;
        }
        out.outcomes.push_back(o);
    }
}

void Hands::end_finished(HandsOutput& out) {
    for (int slot = LEFT; slot <= RIGHT; ++slot) {
        const auto& g = hand[slot].goal;
        if (g && g->status != GoalStatus::Active && g->status != GoalStatus::Withdrawn) end(slot, out);
    }
}

void Hands::save(Writer& w) const {
    const auto mark = w.begin("hands", HANDS_ARCHIVE_VERSION);
    for (const auto& h : hand) h.save(w);
    w.end(mark);
}

void Hands::load(Reader& r) {
    const auto version = r.begin("hands");
    if (version != HANDS_ARCHIVE_VERSION) throw std::invalid_argument("PHYSICS_ARCHIVE_INVALID: hands version");
    for (auto& h : hand) h.load(r);
    r.end();
}

}  // namespace resectionlab::physics
