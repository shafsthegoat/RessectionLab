// The thin pybind11 binding of the native physics world (``resectionlab._physics_cpp``). The only translation unit
// that includes Python: it converts plain dicts, lists and NumPy arrays into the C++ inputs and copies results back.
// Every call that can block releases the GIL; nothing here accepts a Python callable, so the tick thread never has
// anything to call back into.
#include <cstring>
#include <pybind11/numpy.h>
#include <pybind11/pybind11.h>
#include <pybind11/stl.h>

#include <algorithm>
#include <chrono>
#include <map>
#include <numeric>
#include <set>

#include "contact.hpp"
#include "cutting.hpp"
#include "fluid.hpp"
#include "grid.hpp"
#include "grasp.hpp"
#include "rigid.hpp"
#include "attach.hpp"
#include "pia_table.hpp"
#include "site_index.hpp"
#include "soft.hpp"
#include "stay.hpp"
#include "runner.hpp"
#include "stroke_query.hpp"
#include "wall.hpp"
#include "way_query.hpp"

namespace py = pybind11;
using namespace pybind11::literals;
using namespace resectionlab::physics;

namespace {

[[noreturn]] void goal_invalid(const std::string& what) { throw py::value_error("EPISODE_GOAL_INVALID: " + what); }

bool is_number(py::handle h) {
    return Py_TYPE(h.ptr()) == &PyLong_Type || Py_TYPE(h.ptr()) == &PyFloat_Type;   // as type(v) in (int, float)
}

double number(py::handle h, const std::string& label) {
    if (!is_number(h)) goal_invalid(label);
    return h.cast<double>();
}

// Goal payloads take exactly int or float (as the Python validator); other inputs any float or int subclass
// (NumPy scalars), never a bool.
bool real(py::handle h, bool strict) {
    if (strict) return is_number(h);
    return !py::isinstance<py::bool_>(h) && (py::isinstance<py::float_>(h) || py::isinstance<py::int_>(h));
}

bool numbers(py::handle h, std::size_t n, double* out, bool strict = true) {
    if (!py::isinstance<py::list>(h)) return false;
    auto list = py::reinterpret_borrow<py::list>(h);
    if (list.size() != n) return false;
    for (std::size_t i = 0; i < n; ++i) {
        if (!real(list[i], strict)) return false;
        out[i] = list[i].cast<double>();
    }
    return true;
}

bool parse_pose(py::handle h, Pose& pose, bool strict = true) {
    if (!py::isinstance<py::dict>(h)) return false;
    auto d = py::reinterpret_borrow<py::dict>(h);
    for (auto item : d) {
        const auto key = py::str(item.first).cast<std::string>();
        if (!py::isinstance<py::str>(item.first) || (key != "position" && key != "quaternion")) return false;
    }
    double p[3], q[4];
    if (!d.contains("position") || !d.contains("quaternion") || !numbers(d["position"], 3, p, strict) ||
        !numbers(d["quaternion"], 4, q, strict))
        return false;
    pose.position = {p[0], p[1], p[2]};
    pose.quaternion = {q[0], q[1], q[2], q[3]};
    return true;
}

py::dict pose_dict(const Pose& p) {
    py::dict d;
    d["position"] = std::vector<double>{p.position.x, p.position.y, p.position.z};
    d["quaternion"] = std::vector<double>{p.quaternion.x, p.quaternion.y, p.quaternion.z, p.quaternion.w};
    return d;
}

NumericMap parse_parameters(py::handle h, const std::string& label, bool goal) {
    if (!py::isinstance<py::dict>(h)) {
        if (goal) goal_invalid(label);
        throw py::value_error("PHYSICS_INPUT_INVALID: " + label);
    }
    auto d = py::reinterpret_borrow<py::dict>(h);
    if (goal && d.size() > GOAL_PARAMETER_LIMIT) goal_invalid(label);
    NumericMap map;
    for (auto item : d) {
        const auto key = py::str(item.first).cast<std::string>();
        map.emplace_back(key, number(item.second, "parameter " + key));
    }
    return map;
}

const std::set<std::string> GOAL_FIELDS = {"kind", "slot", "pose", "parameters", "apply", "speedMmPerSecond",
    "angularDegPerSecond", "pivot", "velocityMmPerSecond", "seconds", "distanceMm", "instrument", "overDwell"};

GoalSpec parse_goal(py::handle h) {
    if (!py::isinstance<py::dict>(h)) goal_invalid("fields or kind");
    auto d = py::reinterpret_borrow<py::dict>(h);
    for (auto item : d)
        if (!py::isinstance<py::str>(item.first) || !GOAL_FIELDS.count(item.first.cast<std::string>()))
            goal_invalid("fields or kind");
    GoalInput in;
    if (!d.contains("kind") || !py::isinstance<py::str>(d["kind"])) goal_invalid("fields or kind");
    in.kind = d["kind"].cast<std::string>();
    if (d.contains("slot") && py::isinstance<py::str>(d["slot"])) in.slot = d["slot"].cast<std::string>();
    if (d.contains("parameters")) in.parameters = parse_parameters(d["parameters"], "parameters", true);
    const auto& k = in.kind;
    const bool stroke = (k == "hold" || k == "grasp") && d.contains("pose");
    if (k == "place" || k == "move" || stroke) {
        if (!d.contains("pose") || !parse_pose(d["pose"], in.pose)) goal_invalid("pose");
        in.hasPose = true;
    } else if (d.contains("pose")) {
        in.hasPose = true;   // refused by validate_goal
    }
    if (k == "move" || k == "steer" || k == "withdraw" || stroke) {
        if ((in.hasSpeed = d.contains("speedMmPerSecond"))) in.speed = number(d["speedMmPerSecond"], "speed");
        if ((in.hasAngular = d.contains("angularDegPerSecond")))
            in.angular = number(d["angularDegPerSecond"], "angular speed");
    }
    if ((k == "move" || k == "steer") && d.contains("apply")) {
        if (!py::isinstance<py::bool_>(d["apply"])) goal_invalid("apply");
        in.hasApply = true;
        in.apply = d["apply"].cast<bool>();
    }
    if ((k == "move" || stroke) && d.contains("pivot") && !d["pivot"].is_none()) {
        double p[3];
        if (!py::isinstance<py::list>(d["pivot"]) || py::len(d["pivot"]) != 3) goal_invalid("pivot");
        if (!numbers(d["pivot"], 3, p)) goal_invalid("pivot");
        in.hasPivot = true;
        in.pivot = {p[0], p[1], p[2]};
    }
    if (k == "steer") {
        double v[3];
        if (!d.contains("velocityMmPerSecond") || !numbers(d["velocityMmPerSecond"], 3, v)) goal_invalid("velocity");
        in.hasVelocity = true;
        in.velocity = {v[0], v[1], v[2]};
    }
    if (k == "apply" && d.contains("seconds")) {
        in.hasSeconds = true;
        in.seconds = number(d["seconds"], "seconds");
    }
    if (k == "withdraw" && d.contains("distanceMm")) {
        in.hasDistance = true;
        in.distance = number(d["distanceMm"], "distance");
    }
    if (k == "exchange" && d.contains("instrument")) {
        if (!py::isinstance<py::str>(d["instrument"])) goal_invalid("instrument");
        in.hasInstrument = true;
        in.instrument = d["instrument"].cast<std::string>();
    }
    try {
        GoalSpec goal = validate_goal(in);
        if (d.contains("overDwell")) {
            if (!py::isinstance<py::bool_>(d["overDwell"])) goal_invalid("overDwell");
            goal.overDwell = d["overDwell"].cast<bool>();
        }
        return goal;
    } catch (const std::invalid_argument& error) {
        throw py::value_error(error.what());
    }
}

py::dict numbers_dict(const NumericMap& map) {
    py::dict d;
    for (const auto& [key, value] : map) d[py::str(key)] = value;
    return d;
}

py::dict goal_dict(const GoalSpec& g) {
    py::dict d;
    const auto kind = g.kind;
    d["kind"] = kind_name(kind);
    d["slot"] = slot_name(g.slot);
    d["parameters"] = numbers_dict(g.parameters);
    if (g.hasPose) d["pose"] = pose_dict(g.pose);
    if (g.steering()) {
        d["speedMmPerSecond"] = g.speed;
        d["angularDegPerSecond"] = g.angular;
    }
    if (pose_target(kind)) d["apply"] = g.apply;
    if (kind == GoalKind::Move || g.stroke())
        d["pivot"] = g.hasPivot ? py::object(py::cast(std::vector<double>{g.pivot.x, g.pivot.y, g.pivot.z}))
                                : py::object(py::none());
    if (kind == GoalKind::Steer)
        d["velocityMmPerSecond"] = std::vector<double>{g.velocity.x, g.velocity.y, g.velocity.z};
    if (g.hasSeconds) d["seconds"] = g.seconds;
    if (kind == GoalKind::Withdraw) d["distanceMm"] = g.distance;
    if (kind == GoalKind::Exchange) d["instrument"] = g.instrument;
    if (g.overDwell) d["overDwell"] = true;
    return d;
}

int parse_slot(const std::string& slot) {
    if (slot == "left") return LEFT;
    if (slot == "right") return RIGHT;
    goal_invalid("slot");
}

Command parse_command(py::handle h) {
    if (!py::isinstance<py::dict>(h)) throw py::value_error("PHYSICS_COMMAND_INVALID: a dict is required");
    auto d = py::reinterpret_borrow<py::dict>(h);
    if (!d.contains("command") || !py::isinstance<py::str>(d["command"]))
        throw py::value_error("PHYSICS_COMMAND_INVALID: command");
    const auto name = d["command"].cast<std::string>();
    Command c;
    if (name == "setGoal") {
        c.kind = Command::Kind::SetGoal;
        if (!d.contains("goal")) goal_invalid("fields or kind");
        c.goal = parse_goal(d["goal"]);
    } else if (name == "cancelGoal") {
        c.kind = Command::Kind::CancelGoal;
        if (!d.contains("slot") || !py::isinstance<py::str>(d["slot"])) goal_invalid("slot");
        c.slot = parse_slot(d["slot"].cast<std::string>());
        if (d.contains("reason") && !d["reason"].is_none()) c.reason = py::str(d["reason"]).cast<std::string>();
        if (c.reason == TRACKED_EXPIRY && d.contains("expiredInputSeq")) {
            if ((c.expiredInputSeq = d["expiredInputSeq"].cast<std::int64_t>()) < 1)
                throw py::value_error("PHYSICS_COMMAND_INVALID: expected expired sample input sequence");
        }
    } else if (name == "pause") c.kind = Command::Kind::Pause;
    else if (name == "resume") c.kind = Command::Kind::Resume;
    else if (name == "reset") c.kind = Command::Kind::Reset;
    else if (name == "stop") c.kind = Command::Kind::Stop;
    else throw py::value_error("PHYSICS_COMMAND_INVALID: unknown command " + name);
    return c;
}

py::dict command_dict(const Command& c) {
    py::dict d;
    d["command"] = command_name(c.kind);
    if (c.kind == Command::Kind::SetGoal) d["goal"] = goal_dict(c.goal);
    if (c.kind == Command::Kind::CancelGoal) {
        d["slot"] = slot_name(c.slot);
        if (!c.reason.empty()) d["reason"] = c.reason;
        if (c.expiredInputSeq) d["expiredInputSeq"] = c.expiredInputSeq;
    }
    return d;
}

py::object seq_or_none(std::int64_t seq) { return seq < 0 ? py::object(py::none()) : py::object(py::int_(seq)); }

py::dict outcome_dict(const Outcome& o) {
    py::dict d;
    d["slot"] = o.slot;
    d["operation"] = o.operation;
    d["status"] = o.status;
    d["reasonCode"] = o.reasonCode.empty() ? py::object(py::none()) : py::object(py::str(o.reasonCode));
    d["movedMm"] = o.movedMm;
    d["inputSeq"] = seq_or_none(o.inputSeq);
    d["removedSubSamples"] = o.extractedSamples ? o.extractedSamples : o.removedSubSamples;
    d["removedCells"] = o.extractedSamples ? o.extractedCells : o.removedCells;
    const auto& byLabel = o.extractedSamples ? o.extractedByLabel : o.removedByLabel;
    if (!byLabel.empty()) d["removedByLabel"] = byLabel;
    d["effect"] = o.extractedSamples ? py::object(py::str("extract")) : o.effect.empty() ? py::object(py::none()) : py::object(py::str(o.effect));
    d["effectReason"] = o.effectReason.empty() ? py::object(py::none()) : py::object(py::str(o.effectReason));
    d["aspiratedMm3"] = o.aspiratedMm3;
    d["irrigatedMm3"] = o.irrigatedMm3;
    d["liquidChanged"] = o.liquidChanged;
    if (o.electricalJ > 0.) d["electricalJ"] = o.electricalJ;
    if (o.sample) {
        const auto& s = *o.sample;
        py::dict sample;
        sample["instrument"] = s.instrument;
        sample["tipRasMm"] = std::vector<double>{s.tip.x, s.tip.y, s.tip.z};
        sample["parameters"] = numbers_dict(s.parameters);
        sample["contact"] = s.contact;
        sample["contactClasses"] = s.classes;
        sample["cells"] = s.cells;
        sample["removed"] = s.removed;
        d["tipSample"] = sample;
    }
    return d;
}

py::dict event_dict(const GoalEvent& e) {
    py::dict d;
    d["slot"] = e.slot;
    d["kind"] = e.kind;
    d["status"] = e.status;
    d["reason"] = e.reason.empty() ? py::object(py::none()) : py::object(py::str(e.reason));
    d["inputSeq"] = seq_or_none(e.inputSeq);
    d["endSeq"] = seq_or_none(e.endSeq);
    return d;
}

template<class T, std::size_t N>
py::array_t<T> tool_array(const std::vector<std::array<T, N>>& rows) {
    py::array_t<T> out({py::ssize_t(rows.size()), py::ssize_t(N)});
    static_assert(sizeof(rows[0]) == N * sizeof(T));
    if (!rows.empty()) std::memcpy(out.mutable_data(), rows.data(), out.nbytes());
    return out;
}

py::dict hand_dict(const HandView& v) {
    py::dict d;
    d["slot"] = v.slot;
    d["instrument"] = v.instrument;
    d["position"] = std::vector<double>{v.position.x, v.position.y, v.position.z};
    d["quaternion"] = std::vector<double>{v.quaternion.x, v.quaternion.y, v.quaternion.z, v.quaternion.w};
    d["inserted"] = v.inserted;
    d["active"] = v.active;
    if (v.hasGoal) {
        py::dict g;
        g["kind"] = v.goalKind;
        g["status"] = v.goalStatus;
        g["inputSeq"] = seq_or_none(v.goalInputSeq);
        d["goal"] = g;
    } else {
        d["goal"] = py::none();
    }
    d["holding"] = v.holding.empty() ? py::object(py::none()) : py::object(py::str(v.holding));
    if (v.gripContents) d["gripContents"] = v.gripContents;
    d["heldMaterial"] = v.heldMaterial; d["heldBody"] = v.heldBody; d["placedId"] = v.placedId;
    d["reactionN"] = std::vector<double>{v.reaction.x, v.reaction.y, v.reaction.z};
    d["gripReason"] = v.gripReason;
    d["queued"] = v.queued;
    d["jawOpeningMm"] = v.aperture;
    d["capsules"] = tool_array(v.distal.capsules);
    d["partCodes"] = tool_array(v.distal.codes);
    d["commandPosition"] = std::vector<double>{v.commandPosition.x, v.commandPosition.y, v.commandPosition.z};
    d["commandQuaternion"] = std::vector<double>{v.commandQuaternion.x, v.commandQuaternion.y, v.commandQuaternion.z,
                                                 v.commandQuaternion.w};
    d["contactForceN"] = std::vector<double>{v.contactForce.x, v.contactForce.y, v.contactForce.z};
    d["rigidReactionN"] = std::vector<double>{v.rigidReaction.x, v.rigidReaction.y, v.rigidReaction.z};
    d["contact"] = v.contact;
    d["limited"] = v.limited;
    d["tissueReactionN"] = v.tissueReaction;
    d["softReactionN"] = v.softReaction;
    d["stopForceN"] = v.stopForce;
    if (v.softLoad > 0.) d["softContactN"] = v.softLoad;
    if (v.footLoad > 0.) d["footLoadN"] = v.footLoad;
    if (v.underMm > 0.) d["underEdgeMm"] = v.underMm;
    if (v.footAgainst) d["footAgainstBone"] = true;
    if (v.tableAngle >= 0.) d["tableAngleDeg"] = v.tableAngle;
    if (v.rotaryLoss != HandView::RotaryLoss::None)
        d["rotaryLoss"] = v.rotaryLoss == HandView::RotaryLoss::Burr ? "burr" : "flute";
    if (v.overloadCount) {
        d["overloadCount"] = v.overloadCount;
        d["overloadTool"] = v.overloadTool;
        d["overloadBody"] = int(v.overloadBody);
    }
    d["stiffForceN"] = v.stiffForce;
    d["stopBodies"] = py::make_tuple(int(v.stop[0]), int(v.stop[1]), int(v.stop[2]), int(v.stop[3]));
    if (std::any_of(v.stopPoints.begin(), v.stopPoints.end(), [](const auto& p) { return p.has_value(); })) {
        py::list marks;
        for (const auto& m : v.stopPoints) {
            if (m) marks.append(py::make_tuple(m->point.x, m->point.y, m->point.z, m->label, m->shaft));
            else marks.append(py::none());
        }
        d["stopPoints"] = marks;
    }
    d["removedSubSamples"] = v.removedSubSamples;
    d["removedCells"] = v.removedCells;
    d["cutLaw"] = v.cutLaw.empty() ? py::object(py::none()) : py::object(py::str(v.cutLaw));
    d["cutReason"] = v.cutReason.empty() ? py::object(py::none()) : py::object(py::str(v.cutReason));
    d["cutEdgeMm"] = v.cutEdgeMm;
    d["thrustN"] = v.thrustN;
    d["feedMmPerSecond"] = v.feedMmPerSecond;
    return d;
}

// One field delta as a dict of NumPy copies: keys int64 [n], rows [n, width] of the field's element type, deleted
// int64 [m]. ``type`` is 'u32', 'i32', 'f32' or 'f64'.
py::dict delta_dict(const FieldDelta& f) {
    static const char* const names[] = {"u32", "i32", "f32", "f64"};
    static const char* const formats[] = {"<u4", "<i4", "<f4", "<f8"};
    py::dict d;
    d["name"] = f.name;
    d["type"] = names[static_cast<int>(f.type)];
    d["width"] = f.width;
    d["full"] = f.full;
    d["revision"] = f.revision;
    py::array_t<std::int64_t> keys(static_cast<py::ssize_t>(f.keys.size()));
    std::copy(f.keys.begin(), f.keys.end(), keys.mutable_data());
    d["keys"] = keys;
    py::array rows(py::dtype(formats[static_cast<int>(f.type)]),
                   std::vector<py::ssize_t>{static_cast<py::ssize_t>(f.keys.size()), static_cast<py::ssize_t>(f.width)});
    if (!f.rows.empty()) std::memcpy(rows.mutable_data(), f.rows.data(), f.rows.size());
    d["rows"] = rows;
    py::array_t<std::int64_t> deleted(static_cast<py::ssize_t>(f.deleted.size()));
    std::copy(f.deleted.begin(), f.deleted.end(), deleted.mutable_data());
    d["deleted"] = deleted;
    return d;
}

py::list deltas_list(const std::vector<FieldDelta>& deltas) {
    py::list out;
    for (const auto& delta : deltas) out.append(delta_dict(delta));
    return out;
}

RowType parse_row_type(const std::string& name) {
    if (name == "u32") return RowType::U32;
    if (name == "i32") return RowType::I32;
    if (name == "f32") return RowType::F32;
    if (name == "f64") return RowType::F64;
    throw py::value_error("PUBLICATION_INVALID: row type");
}

// The keys (int64, ascending) and rows ([n, width] of the element type) of a publication call from Python.
struct RowsArgument {
    py::array_t<std::int64_t, py::array::c_style | py::array::forcecast> keys;
    py::array rows;
    std::uint32_t width = 0;
};

RowsArgument parse_rows(RowType type, const py::object& keys, const py::object& rows) {
    static const char* const formats[] = {"<u4", "<i4", "<f4", "<f8"};
    RowsArgument out;
    out.keys = py::array_t<std::int64_t, py::array::c_style | py::array::forcecast>::ensure(keys);
    out.rows = py::array::ensure(py::module_::import("numpy").attr("ascontiguousarray")(
        rows, py::dtype(formats[static_cast<int>(type)])));
    if (!out.keys || !out.rows || out.keys.ndim() != 1 || out.rows.ndim() != 2 ||
        out.rows.shape(0) != out.keys.shape(0) || out.rows.shape(1) < 1)
        throw py::value_error("PUBLICATION_INVALID: keys [n] and rows [n, width]");
    out.width = static_cast<std::uint32_t>(out.rows.shape(1));
    return out;
}

py::dict placed_dict(const PlacedTool& p) {
    py::dict d;
    d["id"] = p.id; d["instrument"] = p.instrument; d["owner"] = slot_name(p.owner);
    d["attached"] = p.attached; d["yielded"] = p.yielded; d["holdingForceN"] = p.limit;
    d["position"] = py::make_tuple(p.pose.position.x, p.pose.position.y, p.pose.position.z);
    d["reactionN"] = py::make_tuple(p.reaction.x, p.reaction.y, p.reaction.z);
    const auto q = p.pose.quaternion;
    d["quaternion"] = py::make_tuple(q.x, q.y, q.z, q.w);
    d["jawOpeningMm"] = p.aperture;
    return d;
}

py::object frame_dict(const std::shared_ptr<const Frame>& f) {
    if (!f) return py::none();
    py::dict d;
    d["revision"] = f->revision;
    d["serial"] = f->serial;
    d["control"] = f->control;
    d["worldTicks"] = f->worldTicks;
    if (f->poseGeneration) {
        d["poseGeneration"] = f->poseGeneration;
        d["poseGeometry"] = f->poseGeometry;
    }
    if (!f->rotaryInjuries.empty()) {
        py::list rows;
        for (const auto& r : f->rotaryInjuries)
            rows.append(py::dict("revision"_a=r.revision, "slot"_a=r.slot, "instrument"_a=r.instrument,
                                 "surface"_a=(r.surface == HandView::RotaryLoss::Burr ? "burr" : "flute")));
        d["rotaryInjuries"] = rows;
    }
    d["simSeconds"] = f->simSeconds;
    py::list hands;
    for (const auto& h : f->hands) hands.append(hand_dict(h));
    d["hands"] = hands;
    py::list placed;
    for (const auto& view : f->placed) {
        auto entry = placed_dict(view.tool);
        entry["capsules"] = tool_array(view.shape.capsules);
        entry["partCodes"] = tool_array(view.shape.codes);
        placed.append(entry);
    }
    d["placed"] = placed;
    py::list outcomes, events;
    for (const auto& o : f->outcomes) outcomes.append(outcome_dict(o));
    for (const auto& e : f->events) events.append(event_dict(e));
    d["outcomes"] = outcomes;
    py::list ended;
    for (const auto& e : f->holdEnds)
        ended.append(py::dict("slot"_a=e.slot, "hold"_a=e.kind, "instrument"_a=e.instrument, "reason"_a=e.reason));
    d["holdEnds"] = ended;
    d["goalEvents"] = events;
    d["lastAppliedInputSeq"] = f->lastAppliedInputSeq;
    d["tickMs"] = f->tickMs;
    d["behindTicks"] = f->behindTicks;
    d["tickStartWall"] = f->tickStartWall;
    d["tickEndWall"] = f->tickEndWall;
    d["paused"] = f->paused;
    return d;
}

py::dict tick_dict(const TickResult& r) {
    py::dict d;
    d["ticks"] = r.ticks;
    d["simSeconds"] = r.simSeconds;
    py::list outcomes, events;
    for (const auto& o : r.outcomes) outcomes.append(outcome_dict(o));
    for (const auto& e : r.events) events.append(event_dict(e));
    d["outcomes"] = outcomes;
    py::list ended;
    for (const auto& e : r.holdEnds)
        ended.append(py::dict("slot"_a=e.slot, "hold"_a=e.kind, "instrument"_a=e.instrument, "reason"_a=e.reason));
    d["holdEnds"] = ended;
    d["goalEvents"] = events;
    return d;
}

std::array<Hand, 2> parse_hands(py::object h) {
    std::array<Hand, 2> hands;
    if (h.is_none()) return hands;
    if (!py::isinstance<py::dict>(h)) throw py::value_error("PHYSICS_INPUT_INVALID: hands");
    auto d = py::reinterpret_borrow<py::dict>(h);
    for (auto item : d) {
        const auto slot_text = py::str(item.first).cast<std::string>();
        if (slot_text != "left" && slot_text != "right") throw py::value_error("PHYSICS_INPUT_INVALID: hand slot");
        auto& hand = hands[slot_text == "left" ? LEFT : RIGHT];
        auto s = py::reinterpret_borrow<py::dict>(item.second);
        if (s.contains("instrument")) hand.instrument = s["instrument"].cast<std::string>();
        double p[3] = {0, 0, 0}, q[4] = {0, 0, 0, 1};
        if (s.contains("position") && !numbers(s["position"], 3, p, false))
            throw py::value_error("PHYSICS_INPUT_INVALID: hand position");
        if (s.contains("quaternion") && !numbers(s["quaternion"], 4, q, false))
            throw py::value_error("PHYSICS_INPUT_INVALID: hand quaternion");
        hand.position = {p[0], p[1], p[2]};
        hand.quaternion = {q[0], q[1], q[2], q[3]};
        if (s.contains("inserted")) hand.inserted = s["inserted"].cast<bool>();
        if (s.contains("active")) hand.active = s["active"].cast<bool>();
        if (s.contains("parameters")) {
            hand.parameters = parse_parameters(s["parameters"], "hand parameters", false);
            std::sort(hand.parameters.begin(), hand.parameters.end());
        }
    }
    return hands;
}

std::unique_ptr<World> make_world(const std::shared_ptr<Scene>& scene, py::object hands, double rate_hz) {
    return build_world(scene, parse_hands(hands), rate_hz);
}

NumericMap sorted_numbers(const py::dict& d, const std::set<std::string>& skip) {
    NumericMap map;
    for (auto item : d) {
        if (!py::isinstance<py::str>(item.first)) continue;
        const auto key = item.first.cast<std::string>();
        if (skip.count(key) || !real(item.second, false)) continue;
        map.emplace_back(key, item.second.cast<double>());
    }
    std::sort(map.begin(), map.end());
    return map;
}

template <class T>
std::vector<T> flat(const py::dict& d, const char* key, std::size_t width = 1) {
    if (!d.contains(key)) return {};
    auto a = py::array_t<T, py::array::c_style | py::array::forcecast>::ensure(d[key]);
    if (!a || (a.size() % static_cast<py::ssize_t>(width)))
        throw py::value_error(std::string("PHYSICS_SCENE_INVALID: material ") + key);
    return std::vector<T>(a.data(), a.data() + a.size());
}

// The material grid's immutable inputs (``physics_world.material_input`` builds them from a Python engine).
std::optional<MaterialSceneInput> parse_material(const py::object& value) {
    if (value.is_none()) return std::nullopt;
    if (!py::isinstance<py::dict>(value)) throw py::value_error("PHYSICS_SCENE_INVALID: material");
    auto d = py::reinterpret_borrow<py::dict>(value);
    MaterialSceneInput m;
    m.subSamplesPerAxis = d["subSamplesPerAxis"].cast<std::int32_t>();
    m.bandMm = d["bandMm"].cast<double>();
    m.pialDistanceQuantumMm = d["pialDistanceQuantumMm"].cast<double>();
    m.law = d["law"].cast<std::string>();
    m.declarationJson = d.contains("declarationJson") ? d["declarationJson"].cast<std::string>() : std::string("{}");
    m.piaCells = flat<std::int64_t>(d, "piaCells");
    m.piaValues = flat<std::int8_t>(d, "piaValues", 64);
    m.startEmptied = flat<std::int64_t>(d, "startEmptied");
    m.startCells = flat<std::int64_t>(d, "startCells");
    m.startMasks = flat<std::uint64_t>(d, "startMasks");
    if (d.contains("startRemovedByLabel")) {
        for (auto item : py::reinterpret_borrow<py::dict>(d["startRemovedByLabel"])) {
            const auto label = item.first.cast<long long>();
            if (label < 1 || label > 65535) throw py::value_error("PHYSICS_SCENE_INVALID: material label");
            m.startRemovedByLabel.emplace_back(static_cast<std::uint16_t>(label), item.second.cast<std::uint64_t>());
        }
        std::sort(m.startRemovedByLabel.begin(), m.startRemovedByLabel.end());
    }
    return m;
}

// The soft-tissue inputs (``physics_world.soft_input`` builds them from a Python engine): regions and pial vertices.
std::optional<SoftSceneInput> parse_soft(const py::object& value) {
    if (value.is_none()) return std::nullopt;
    if (!py::isinstance<py::dict>(value)) throw py::value_error("PHYSICS_SCENE_INVALID: soft");
    auto d = py::reinterpret_borrow<py::dict>(value);
    SoftSceneInput soft;
    for (auto item : py::reinterpret_borrow<py::list>(d["regions"])) {
        auto r = py::reinterpret_borrow<py::dict>(item);
        SoftRegionInput g;
        g.name = r["name"].cast<std::string>();
        for (auto l : r["labels"].cast<std::vector<long long>>()) {
            if (l < 1 || l > 65535) throw py::value_error("PHYSICS_SCENE_INVALID: soft label");
            g.labels.push_back(static_cast<std::uint16_t>(l));
        }
        if (r.contains("materialLaw")) g.materialLaw = r["materialLaw"].cast<std::string>();
        if (r.contains("ogdenAlpha")) g.ogdenAlpha = r["ogdenAlpha"].cast<std::vector<double>>();
        g.youngPa = r["youngPa"].cast<std::vector<double>>();
        if (r.contains("poissonRatio")) g.poissonRatio = r["poissonRatio"].cast<double>();
        if (r.contains("prony"))
            for (auto row : r["prony"].cast<std::vector<std::vector<double>>>()) {
                if (row.size() != 2) throw py::value_error("PHYSICS_SCENE_INVALID: soft prony rows are [ratio, tau]");
                g.prony.emplace_back(row[0], row[1]);
            }
        if (r.contains("robinCoefficient")) g.robinCoefficient = r["robinCoefficient"].cast<double>();
        if (r.contains("slidingPenaltyRatio")) g.slidingPenaltyRatio = r["slidingPenaltyRatio"].cast<double>();
        if (r.contains("slidingLabels"))
            for (auto l : r["slidingLabels"].cast<std::vector<long long>>()) {
                if (l < 1 || l > 65535) throw py::value_error("PHYSICS_SCENE_INVALID: soft sliding label");
                g.slidingLabels.push_back(static_cast<std::uint16_t>(l));
            }
        if (r.contains("cellsPerElement")) g.cellsPerElement = r["cellsPerElement"].cast<std::int32_t>();
        if (r.contains("contusionStrain")) g.contusionStrain = r["contusionStrain"].cast<double>();
        if (r.contains("contusionDoseStrainSeconds")) g.contusionDoseStrainSeconds = r["contusionDoseStrainSeconds"].cast<double>();
        if (r.contains("viscositySeconds")) g.viscositySeconds = r["viscositySeconds"].cast<double>();
        if (r.contains("drawnElements")) g.drawnElements = r["drawnElements"].cast<bool>();
        if (r.contains("tensileTearStrain")) g.tensileTearStrain = r["tensileTearStrain"].cast<double>();
        if (r.contains("immersionDensityKgPerM3")) g.immersionDensityKgPerM3 = r["immersionDensityKgPerM3"].cast<double>();
        if (r.contains("tiedPenaltyRatio")) g.tiedPenaltyRatio = r["tiedPenaltyRatio"].cast<double>();
        if (r.contains("peelRevision")) g.peelRevision = r["peelRevision"].cast<std::uint32_t>();
        if (r.contains("peelEnergyNPerMm")) g.peelEnergyNPerMm = r["peelEnergyNPerMm"].cast<double>();
        if (r.contains("peelStiffnessNPerMm3")) g.peelStiffnessNPerMm3 = r["peelStiffnessNPerMm3"].cast<double>();
        if (r.contains("tiedLabels"))
            for (auto l : r["tiedLabels"].cast<std::vector<long long>>()) {
                if (l < 1 || l > 65535) throw py::value_error("PHYSICS_SCENE_INVALID: soft tied label");
                g.tiedLabels.push_back(static_cast<std::uint16_t>(l));
            }
        if (r.contains("provenanceJson")) g.provenanceJson = r["provenanceJson"].cast<std::string>();
        soft.regions.push_back(std::move(g));
    }
    if (d.contains("contactRevision")) soft.contactRevision = d["contactRevision"].cast<std::uint32_t>();
    if (d.contains("solverRevision")) soft.solverRevision = d["solverRevision"].cast<std::uint32_t>();
    if (d.contains("couplingRevision")) soft.couplingRevision = d["couplingRevision"].cast<std::uint32_t>();
    if (d.contains("couplingNormalNPerMm3")) soft.couplingNormalNPerMm3 = d["couplingNormalNPerMm3"].cast<double>();
    if (d.contains("couplingTangentialNPerMm3")) soft.couplingTangentialNPerMm3 = d["couplingTangentialNPerMm3"].cast<double>();
    if (d.contains("failureRevision")) soft.failureRevision = d["failureRevision"].cast<std::uint32_t>();
    if (d.contains("pialVertices") && !d["pialVertices"].is_none()) {
        auto v = py::array_t<std::uint32_t, py::array::c_style | py::array::forcecast>::ensure(d["pialVertices"]);
        auto x = py::array_t<float, py::array::c_style | py::array::forcecast>::ensure(d["pialIjk"]);
        if (!v || !x || x.size() != 3 * v.size()) throw py::value_error("PHYSICS_SCENE_INVALID: soft pial vertices");
        soft.pial.vertices.assign(v.data(), v.data() + v.size());
        soft.pial.ijk.assign(x.data(), x.data() + x.size());
    }
    return soft;
}

Vec3 vec3_of(const py::dict& d, const char* key);

ToolShape parse_tool(const py::dict& d) {
    ToolShape s;
    s.profileId = d["profileId"].cast<std::string>();
    s.distalCount = d["distalCount"].cast<std::size_t>();
    s.minAperture = d["minAperture"].cast<double>();
    s.maxAperture = d["maxAperture"].cast<double>();
    s.defaultAperture = d["defaultAperture"].cast<double>();
    for (auto part : d["parts"].cast<py::list>()) {
        auto p = py::cast<py::dict>(part);
        s.parts.push_back({vec3_of(p, "a0"), vec3_of(p, "a1"), vec3_of(p, "b0"), vec3_of(p, "b1"),
                           p["radius"].cast<double>(), tool_role(p["role"].cast<std::string>()),
                           tool_form(p["form"].cast<std::string>())});
    }
    auto tube = [&](const char* key) -> std::optional<Tube> {
        if (!d.contains(key)) return std::nullopt;
        auto t = d[key].cast<py::dict>();
        return Tube{vec3_of(t, "start"), vec3_of(t, "end"), t["innerRadius"].cast<double>(),
                    t["outerRadius"].cast<double>(), t["openBore"].cast<bool>()};
    };
    s.flatTube = tube("flatTube");
    s.suctionMouth = tube("suctionMouth");
    return s;
}

py::tuple xyz(Vec3 v) { return py::make_tuple(v.x, v.y, v.z); }

// The way query (way_query.hpp): the request from Python's arguments, and the answer as a dict.
WayRequest way_request(const std::string& slot, std::array<double, 3> start, std::array<double, 3> axis, std::array<double, 4> quaternion,
                       double length, double step, double tool_margin, double block, double touch, bool soft_yields, bool deformed) {
    WayRequest q;
    q.slot = parse_slot(slot);
    q.start = {start[0], start[1], start[2]};
    q.axis = {axis[0], axis[1], axis[2]};
    q.quaternion = {quaternion[0], quaternion[1], quaternion[2], quaternion[3]};
    q.lengthMm = length; q.stepMm = step; q.toolMarginMm = tool_margin; q.blockMm = block; q.touchMm = touch; q.softYields = soft_yields; q.deformed = deformed;
    return q;
}
py::dict way_dict(const WayAnswer& a) {
    py::dict d;
    d["status"] = a.status == WayAnswer::Status::Ok ? "ok" : "refused";
    d["reason"] = a.reason;
    d["clear"] = a.clear;
    d["blockKind"] = a.blockKind.empty() ? py::object(py::none()) : py::object(py::str(a.blockKind));
    d["name"] = a.name; d["label"] = a.label; d["blockedAtMm"] = a.blockedAtMm;
    d["firstSoftMm"] = a.firstSoftMm; d["firstSoftLabel"] = a.firstSoftLabel;
    d["firstStiffMm"] = a.firstStiffMm; d["firstStiffLabel"] = a.firstStiffLabel;
    const auto sample = [&](const std::string& key, const WayAnswer::Witness& hit) {
        if (hit.cell < 0) return;
        d[py::str(key + "Cell")] = hit.cell;
        d[py::str(key + "Ras")] = xyz(hit.ras);
    };
    sample("firstSoft", a.firstSoft);
    sample("firstStiff", a.firstStiff);
    sample("blockedAt", a.block);
    d["maxSoftMm"] = a.maxSoftMm; d["maxStiffMm"] = a.maxStiffMm;
    d["minGapMm"] = std::isinf(a.minGapMm) ? py::object(py::none()) : py::object(py::float_(a.minGapMm));
    d["cells"] = a.cells; d["samples"] = a.samples; d["softSamples"] = a.softSamples; d["steps"] = a.steps; d["ms"] = a.ms;
    d["phaseMs"] = std::vector<double>(a.phaseMs, a.phaseMs + 3);
    return d;
}

void exact_solids(py::dict& d, const ToolShape& shape, const Pose& pose) {
    auto put = [&](const char* key, const Tube& t) {
        py::dict item;
        item["start"] = xyz(t.start); item["end"] = xyz(t.end);
        item["innerRadius"] = t.innerRadius; item["outerRadius"] = t.outerRadius;
        item["openBore"] = t.openBore; item["length"] = t.length();
        d[key] = item;
    };
    if (shape.flatTube) put("flatTube", posed(*shape.flatTube, pose));
    if (shape.suctionMouth) put("suctionMouth", posed(*shape.suctionMouth, pose));
}

py::dict shape_dict(const ToolShape& s) {
    py::dict d;
    d["instrument"] = s.instrument; d["profileId"] = s.profileId; d["distalCount"] = s.distalCount;
    d["minAperture"] = s.minAperture; d["maxAperture"] = s.maxAperture; d["defaultAperture"] = s.defaultAperture;
    py::list parts;
    for (const auto& p : s.parts) {
        py::dict part;
        part["a0"] = xyz(p.a0); part["a1"] = xyz(p.a1); part["b0"] = xyz(p.b0); part["b1"] = xyz(p.b1);
        part["radius"] = p.radius; part["role"] = role_name(p.role); part["form"] = form_name(p.form);
        part["flag"] = flag_name(tool_flag(p.form));
        parts.append(part);
    }
    d["parts"] = parts;
    exact_solids(d, s, Pose{});
    return d;
}

py::dict tool_dict(const ToolShape& shape, const std::vector<Capsule>& parts, const Pose* pose) {
    ToolRows rows;
    rows.assign(shape, parts, parts.size());
    py::dict d;
    d["capsules"] = tool_array(rows.capsules);
    d["partCodes"] = tool_array(rows.codes);
    if (pose) exact_solids(d, shape, *pose);
    return d;
}

Pose tool_pose(const py::dict& d) {
    Pose pose;
    if (!parse_pose(d, pose, false) || !std::isfinite(norm(pose.position)) ||
        !(norm(pose.quaternion) > 0.) || !std::isfinite(norm(pose.quaternion)))
        throw py::value_error("PHYSICS_INPUT_INVALID: tool pose");
    return pose;
}

const ToolShape& shape_of(const Scene& scene, const std::string& name) {
    const auto* t = scene.instrument(name);
    if (!t) throw py::key_error(name);
    return t->shape;
}

// The wet field's inputs (fluid.hpp): {'segments': [{'id', 'kind' (0 UNKNOWN, 1 arterial, 2 venous), 'calibreMm',
// 'lengthMm', 'cells'}], 'vesselLabels': {label: kind}, 'numbers': {key: value}, 'provenanceJson': str}.
std::optional<FluidSceneInput> parse_fluid(const py::object& o) {
    if (o.is_none()) return std::nullopt;
    auto d = o.cast<py::dict>();
    FluidSceneInput f;
    if (d.contains("segments"))
        for (auto item : d["segments"].cast<py::list>()) {
            auto e = item.cast<py::dict>();
            VesselSegmentInput seg;
            seg.id = e["id"].cast<std::string>();
            seg.kind = e["kind"].cast<std::int32_t>();
            seg.calibreMm = e["calibreMm"].cast<double>();
            seg.lengthMm = e["lengthMm"].cast<double>();
            auto cells = py::array_t<std::int64_t, py::array::c_style | py::array::forcecast>::ensure(e["cells"]);
            if (!cells) throw py::value_error("PHYSICS_SCENE_INVALID: fluid segment cells");
            seg.cells.assign(cells.data(), cells.data() + cells.size());
            f.segments.push_back(std::move(seg));
        }
    if (d.contains("vesselLabels")) {
        for (auto item : d["vesselLabels"].cast<py::dict>())
            f.vesselLabels.emplace_back(item.first.cast<std::uint16_t>(), item.second.cast<std::int32_t>());
        std::sort(f.vesselLabels.begin(), f.vesselLabels.end());
    }
    if (d.contains("numbers")) f.numbers = sorted_numbers(d["numbers"].cast<py::dict>(), {});
    if (d.contains("provenanceJson")) f.provenanceJson = d["provenanceJson"].cast<std::string>();
    return f;
}

std::shared_ptr<Scene> make_scene(py::array_t<std::uint16_t, py::array::c_style | py::array::forcecast> labels,
                                  py::array_t<double, py::array::c_style | py::array::forcecast> affine,
                                  py::list regions, py::list instruments, py::object material, py::object soft,
                                  py::object gravity, py::object fluid, py::object profile) {
    if (labels.ndim() != 3) throw py::value_error("PHYSICS_SCENE_INVALID: labels must be 3D");
    if (affine.ndim() != 2 || affine.shape(0) != 4 || affine.shape(1) != 4)
        throw py::value_error("PHYSICS_SCENE_INVALID: affine must be 4x4");
    SceneInput in;
    if (!profile.is_none()) {
        auto& launch = in.profile.emplace();
        launch.name = profile["name"].cast<std::string>();
        launch.values = profile["values"].cast<decltype(launch.values)>();
    }
    if (!gravity.is_none()) {
        const auto g = gravity.cast<std::array<double, 3>>();
        in.gravityRasMPerS2 = Vec3{g[0], g[1], g[2]};
    }
    for (int i = 0; i < 3; ++i) in.shape[i] = labels.shape(i);
    std::copy(affine.data(), affine.data() + 16, in.affine.begin());
    in.labels.assign(labels.data(), labels.data() + labels.size());
    for (auto r : regions) {
        auto d = py::reinterpret_borrow<py::dict>(r);
        LabelEntry entry;
        const auto id = d["id"];
        if (Py_TYPE(id.ptr()) != &PyLong_Type) throw py::value_error("PHYSICS_SCENE_INVALID: region id");
        const auto value = id.cast<long long>();
        if (value < 1 || value > 65535) throw py::value_error("PHYSICS_SCENE_INVALID: region id");
        entry.label = static_cast<std::uint16_t>(value);
        entry.material = d["material"].cast<std::string>();
        entry.properties = sorted_numbers(d, {"id"});
        if (d.contains("section")) {
            const auto s = d["section"].cast<py::dict>();
            if (!s.contains("revision") || Py_TYPE(s["revision"].ptr()) != &PyLong_Type ||
                !s.contains("thicknessMm") || PyBool_Check(s["thicknessMm"].ptr()) ||
                !s.contains("midSurface") || !s.contains("evidence") || !s.contains("source"))
                throw py::value_error("PHYSICS_SCENE_INVALID: section fields");
            entry.section = SectionInput{s["revision"].cast<std::uint32_t>(), s["thicknessMm"].cast<double>(),
                s["midSurface"].cast<std::string>(), s["evidence"].cast<std::string>(), s["source"].cast<std::string>()};
        }
        in.labelTable.push_back(std::move(entry));
    }
    std::sort(in.labelTable.begin(), in.labelTable.end(),
              [](const LabelEntry& a, const LabelEntry& b) { return a.label < b.label; });
    for (auto t : instruments) {
        auto d = py::reinterpret_borrow<py::dict>(t);
        InstrumentEntry tool;
        tool.id = d["id"].cast<std::string>();
        tool.name = d.contains("name") ? d["name"].cast<std::string>() : tool.id;
        tool.radiusMm = d.contains("radiusMm") ? d["radiusMm"].cast<double>() : 1.;
        tool.effect = d.contains("effect") ? d["effect"].cast<std::string>() : std::string();
        tool.numbers = sorted_numbers(d, {"radiusMm"});
        if (d.contains("toolShape")) tool.shape = parse_tool(d["toolShape"].cast<py::dict>());
        in.instruments.push_back(std::move(tool));
    }
    in.material = parse_material(material);
    in.soft = parse_soft(soft);
    // The wet field's inputs: the ``fluid`` argument, else the material input's ``fluid`` entry (a recorded scene's
    // positional inputs carry it there).
    if (fluid.is_none() && !material.is_none() && material.cast<py::dict>().contains("fluid"))
        fluid = material.cast<py::dict>()["fluid"];
    in.fluid = parse_fluid(fluid);
    std::shared_ptr<const Scene> scene;
    {
        py::gil_scoped_release release;
        scene = Scene::build(std::move(in));
    }
    return std::const_pointer_cast<Scene>(scene);
}

py::array_t<double> matrix(const std::array<double, 16>& m) {
    py::array_t<double> a({4, 4});
    std::copy(m.begin(), m.end(), a.mutable_data());
    return a;
}

// --- unit U1 helpers ---
std::int64_t checked_cell(const MaterialGrid& g, std::int64_t cell) {
    if (!g.valid(cell)) throw py::value_error("MATERIAL_QUERY_INVALID: cell " + std::to_string(cell));
    return cell;
}

py::array_t<std::int64_t> as_array(const std::vector<std::int64_t>& v) {
    py::array_t<std::int64_t> a(static_cast<py::ssize_t>(v.size()));
    std::copy(v.begin(), v.end(), a.mutable_data());
    return a;
}

py::tuple cell_bits(const std::vector<CellBits>& v) {
    py::array_t<std::int64_t> cells(static_cast<py::ssize_t>(v.size()));
    py::array_t<std::uint64_t> bits(static_cast<py::ssize_t>(v.size()));
    for (std::size_t i = 0; i < v.size(); ++i) {
        cells.mutable_data()[i] = v[i].cell;
        bits.mutable_data()[i] = v[i].bits;
    }
    return py::make_tuple(cells, bits);
}

py::dict label_counts(const LabelCounts& counts) {
    py::dict d;
    for (const auto& [label, n] : counts) d[py::int_(label)] = n;
    return d;
}

std::uint32_t parse_classes(const MaterialGrid& g, const py::object& classes) {
    if (classes.is_none()) return ~0u;
    return g.classes_mask(classes.cast<std::vector<std::string>>());
}

Vec3 vec3_of(const py::dict& d, const char* key) {
    if (!d.contains(key)) throw py::value_error(std::string("MATERIAL_SOLID_INVALID: ") + key);
    const auto v = d[key].cast<std::array<double, 3>>();
    return {v[0], v[1], v[2]};
}

// {'kind': 'capsule', 'a', 'b', 'radius'} or {'kind': 'box', 'centre', 'axes' (3 unit rows), 'half'} (RAS mm).
Solid parse_solid(py::handle h) {
    if (!py::isinstance<py::dict>(h)) throw py::value_error("MATERIAL_SOLID_INVALID: solid");
    auto d = py::reinterpret_borrow<py::dict>(h);
    const auto kind = d["kind"].cast<std::string>();
    Solid s;
    if (kind == "capsule") {
        s.kind = SolidKind::Capsule;
        s.capsule = {vec3_of(d, "a"), vec3_of(d, "b"), d["radius"].cast<double>()};
    } else if (kind == "box") {
        s.kind = SolidKind::Box;
        s.box.centre = vec3_of(d, "centre");
        s.box.half = vec3_of(d, "half");
        const auto axes = d["axes"].cast<std::array<std::array<double, 3>, 3>>();
        for (int i = 0; i < 3; ++i) s.box.axes[i] = {axes[i][0], axes[i][1], axes[i][2]};
    } else {
        throw py::value_error("MATERIAL_SOLID_INVALID: kind " + kind);
    }
    return s;
}

// The cavity wall (wall.hpp) with the arrays it borrows.
struct CavityWall {
    using Floats = py::array_t<float, py::array::c_style>;
    using Triangles = py::array_t<std::uint32_t, py::array::c_style>;
    using Labels = py::array_t<std::uint16_t, py::array::c_style>;
    Labels labels;
    Triangles triangles;
    wall::VoxelPia pia;
    std::unique_ptr<wall::Wall> wall;

    CavityWall(Labels l, const std::array<std::array<double, 4>, 3>& affine, double quantumMm, std::vector<int> pial, std::vector<int> brain,
               const std::vector<std::pair<int, int>>& tissues, const Floats& positions, const Floats& normals, Triangles t)
        : labels(std::move(l)), triangles(std::move(t)) {
        const auto columns = [](const py::array& a) { return a.ndim() == 2 && a.shape(1) == 3 && a.shape(0) > 0; };
        if (labels.ndim() != 3 || !columns(positions) || !columns(normals) || !columns(triangles) || normals.shape(0) != positions.shape(0) ||
            *std::max_element(triangles.data(), triangles.data() + triangles.size()) >= static_cast<std::uint32_t>(positions.shape(0)))
            throw py::value_error("PHYSICS_SCENE_INVALID: cavity wall arrays");
        wall::WallScene s;
        for (int a = 0; a < 3; ++a) s.shape[a] = static_cast<int>(labels.shape(a));
        pia = wall::voxel_pia(affine, positions.data(), normals.data(), static_cast<std::size_t>(positions.shape(0)));
        s.spacing = pia.spacing;
        s.quantum = quantumMm;
        s.labels = labels.data();
        s.pialLabels = std::move(pial);
        s.brainLabels = std::move(brain);
        for (const auto& [label, tissue] : tissues) s.tissues.push_back({label, tissue});
        s.positions = pia.positions.data();
        s.normals = pia.normals.data();
        s.triangles = triangles.data();
        s.vertices = static_cast<std::size_t>(positions.shape(0));
        s.faces = static_cast<std::size_t>(triangles.shape(0));
        py::gil_scoped_release release;
        wall = std::make_unique<wall::Wall>(s);
    }
    using Keys = py::array_t<std::int32_t, py::array::c_style | py::array::forcecast>;
    py::bytes build(const Keys& keys, const Triangles& rows, const Keys& dropped) {
        if (rows.ndim() != 2 || rows.shape(1) != static_cast<py::ssize_t>(wall::ROW_WORDS) || rows.shape(0) != keys.size())
            throw py::value_error("PHYSICS_INPUT_INVALID: wall rows");
        std::vector<std::uint8_t> record;
        {
            py::gil_scoped_release release;
            wall->stage(keys.data(), rows.data(), static_cast<std::size_t>(keys.size()), dropped.data(), static_cast<std::size_t>(dropped.size()));
            record = wall::wall_record(wall->build());
        }
        return py::bytes(reinterpret_cast<const char*>(record.data()), record.size());
    }
};

}  // namespace

PYBIND11_MODULE(_physics_cpp, m) {
    m.doc() = "Resident native physics world (unit U0: world, clock, hands, tick thread, snapshot).";
    m.attr("SCHEMA") = WORLD_SCHEMA;
    m.attr("ARCHIVE_FORMAT") = ARCHIVE_FORMAT;
    m.attr("DEFAULT_RATE_HZ") = DEFAULT_RATE_HZ;
    m.attr("OVERRUN_MS") = OVERRUN_MS;

    py::register_exception_translator([](std::exception_ptr p) {
        try {
            if (p) std::rethrow_exception(p);
        } catch (const std::invalid_argument& e) {
            PyErr_SetString(PyExc_ValueError, e.what());
        }
    });

    py::list forms;
    for (unsigned i = 0; i < static_cast<unsigned>(Form::Count); ++i) forms.append(form_name(Form(i)));
    m.attr("TOOL_FORMS") = py::tuple(forms);
    m.attr("TOOL_ROLES") = py::make_tuple(role_name(Role::Working), role_name(Role::Shaft));

    using SiteColumns = py::array_t<std::int64_t, py::array::c_style | py::array::forcecast>;
    py::class_<SiteIndex>(m, "SiteIndex")
        .def(py::init([](py::array_t<float, py::array::c_style | py::array::forcecast> ijk,
                         py::array_t<std::uint32_t, py::array::c_style | py::array::forcecast> faces,
                         SiteColumns flap, int nx, int ny) {
            if (ijk.ndim() != 2 || ijk.shape(1) != 3 || faces.ndim() != 2 || faces.shape(1) != 3 ||
                flap.ndim() != 2 || flap.shape(1) != 2) throw py::value_error("Invalid site geometry");
            py::gil_scoped_release release;
            return SiteIndex(ijk.data(), ijk.shape(0), faces.data(), faces.shape(0), flap.data(), flap.shape(0), nx, ny);
        }))
        .def("pairs", [](const SiteIndex& index, py::array_t<double, py::array::c_style | py::array::forcecast> origins,
                         SiteColumns offsets, double halfWidth, bool firstOnly) {
            if (origins.ndim() != 2 || origins.shape(1) != 3 || offsets.ndim() != 2 || offsets.shape(1) != 2)
                throw py::value_error("Invalid site rays");
            std::vector<SiteIndex::Pair> pairs;
            {
                py::gil_scoped_release release;
                pairs = index.pairs(origins.data(), origins.shape(0), offsets.data(), offsets.shape(0), halfWidth, firstOnly);
            }
            return tool_array(pairs);
        });

    py::class_<Scene, std::shared_ptr<Scene>>(m, "Scene")
        .def(py::init(&make_scene), py::arg("labels"), py::arg("affine"), py::arg("regions"), py::arg("instruments"),
             py::arg("material") = py::none(), py::arg("soft") = py::none(), py::arg("gravityRasMPerS2") = py::none(),
             py::arg("fluid") = py::none(), py::arg("profile") = py::none())
        .def_property_readonly("section_fits", [](const Scene& s) {
            py::dict out;
            for (const auto& [label, f] : s.section_fits())
                out[py::int_(label)] = py::dict("planes"_a = f.planes, "partedPieces"_a = f.parted, "movedPlanes"_a = f.moved,
                    "piecesLeft"_a = f.left, "largestShiftMm"_a = f.largestShiftMm, "volumeMm3"_a = f.volumeMm3,
                    "volumeChangeMm3"_a = f.movedVolumeMm3);
            return out;
        })
        .def("section_surface", [](const Scene& s, std::uint16_t label) {
            std::vector<std::int64_t> cells;
            for (const auto& [cell, fit] : s.sections())
                if (s.labels()[cell] == label && fit.bits) cells.push_back(cell);
            std::sort(cells.begin(), cells.end());
            py::array_t<double> xyz({py::ssize_t(cells.size()), py::ssize_t(6)});
            for (std::size_t i = 0; i < cells.size(); ++i) {
                const auto& f = *s.section(cells[i]);
                const double row[] = {f.point.x,f.point.y,f.point.z,f.normal.x,f.normal.y,f.normal.z};
                std::copy(row, row+6, xyz.mutable_data()+6*i);
            }
            return py::make_tuple(as_array(cells), xyz);
        }, py::arg("label"))
        .def_property_readonly("gravityKnown", &Scene::gravityKnown)
        .def_property_readonly("gravityRasMPerS2", [](const Scene& s) { return xyz(s.gravity()); })
        .def_property_readonly("has_material", [](const Scene& s) { return s.material() != nullptr; })
        .def_property_readonly("shape", [](const Scene& s) { return py::make_tuple(s.shape()[0], s.shape()[1], s.shape()[2]); })
        .def_property_readonly("affine", [](const Scene& s) { return matrix(s.affine()); })
        .def_property_readonly("inverse", [](const Scene& s) { return matrix(s.inverse()); })
        .def_property_readonly("spacing", [](const Scene& s) {
            return std::vector<double>{s.spacing().x, s.spacing().y, s.spacing().z};
        })
        .def_property_readonly("labels", [](const Scene& s) {
            py::array_t<std::uint16_t> a({s.shape()[0], s.shape()[1], s.shape()[2]});
            std::copy(s.labels().begin(), s.labels().end(), a.mutable_data());
            return a;
        })
        .def_property_readonly("label_table", [](const Scene& s) {
            py::list out;
            for (const auto& e : s.label_table()) {
                py::dict d;
                d["label"] = e.label;
                d["material"] = e.material;
                d["properties"] = numbers_dict(e.properties);
                out.append(d);
            }
            return out;
        })
        .def_property_readonly("instruments", [](const Scene& s) {
            py::list out;
            for (const auto& t : s.instruments()) {
                py::dict d;
                d["id"] = t.id;
                d["name"] = t.name;
                d["radiusMm"] = t.radiusMm;
                d["effect"] = t.effect;
                d["numbers"] = numbers_dict(t.numbers);
                out.append(d);
            }
            return out;
        })
        .def("tool_shape", [](const Scene& s, const std::string& name) { return shape_dict(shape_of(s, name)); })
        .def("posed_tool", [](const Scene& s, const std::string& name, py::dict pose, double aperture) {
            const auto& shape = shape_of(s, name);
            const auto p = tool_pose(pose);
            return tool_dict(shape, posed(shape, p, aperture), &p);
        })
        .def("swept_tool", [](const Scene& s, const std::string& name, py::dict a, py::dict b, double x0, double x1) {
            const auto& shape = shape_of(s, name);
            return tool_dict(shape, swept(shape, tool_pose(a), tool_pose(b), x0, x1), nullptr);
        })
        .def_property_readonly("digest", &Scene::digest)
        .def_property_readonly("profile_digest", &Scene::profile_digest);

    // The field store of the runner, exposed for tests of its merge rules and of the stream encoder.
    py::class_<Publication>(m, "Publication")
        .def(py::init<>())
        .def("upsert", [](Publication& p, const std::string& name, const std::string& type, py::object keys,
                          py::object rows, std::uint64_t revision) {
                 const RowType t = parse_row_type(type);
                 auto a = parse_rows(t, keys, rows);
                 p.upsert(name, t, a.width, a.keys.data(), a.rows.data(), static_cast<std::size_t>(a.keys.size()),
                          revision);
             }, py::arg("name"), py::arg("type"), py::arg("keys"), py::arg("rows"), py::arg("revision") = 0)
        .def("replace", [](Publication& p, const std::string& name, const std::string& type, py::object keys,
                           py::object rows, std::uint64_t revision) {
                 const RowType t = parse_row_type(type);
                 auto a = parse_rows(t, keys, rows);
                 p.replace(name, t, a.width, a.keys.data(), a.rows.data(), static_cast<std::size_t>(a.keys.size()),
                           revision);
             }, py::arg("name"), py::arg("type"), py::arg("keys"), py::arg("rows"), py::arg("revision") = 0)
        .def("erase", [](Publication& p, const std::string& name, const std::string& type, std::uint32_t width,
                         py::array_t<std::int64_t, py::array::c_style | py::array::forcecast> keys,
                         std::uint64_t revision) {
                 p.erase(name, parse_row_type(type), width, keys.data(), static_cast<std::size_t>(keys.size()),
                         revision);
             }, py::arg("name"), py::arg("type"), py::arg("width"), py::arg("keys"), py::arg("revision") = 0)
        .def("merge", [](Publication& p, Publication& newer) { p.merge(newer); })
        .def("take", [](Publication& p) { return deltas_list(p.take()); });

    py::class_<World>(m, "World")
        .def(py::init(&make_world), py::arg("scene"), py::arg("hands") = py::none(),
             py::arg("rate_hz") = DEFAULT_RATE_HZ)
        .def("set_goal", [](World& w, py::handle goal, std::int64_t seq) { w.set_goal(parse_goal(goal), seq); },
             py::arg("goal"), py::arg("input_seq") = -1)
        .def("cancel_goal", [](World& w, const std::string& slot, std::int64_t seq, const std::string& reason) {
                 return w.cancel_goal(parse_slot(slot), seq, reason);
             }, py::arg("slot"), py::arg("input_seq") = -1, py::arg("reason") = "")
        .def("tick", [](World& w) {
            TickResult r;
            {
                py::gil_scoped_release release;
                r = w.tick();
            }
            return tick_dict(r);
        })
        // Development timing (scripts/native_tick_trace.py --replay): one tick timed by stage as the runner times it
        // (milliseconds per family over all its hooks, the hands, and the publication into ``out`` when given).
        .def("prime", &World::prime, py::call_guard<py::gil_scoped_release>())
        .def("tick_timed", [](World& w, Publication* out, std::uint64_t revision, bool full) {
            TickResult r;
            std::map<std::string, double> ms;
            {
                py::gil_scoped_release release;
                using clock = std::chrono::steady_clock;
                const auto t0 = clock::now();
                auto previous = t0;
                r = w.tick([&](const Family* family) {
                    const auto now = clock::now();
                    ms[family ? family->name() : "hands"] += std::chrono::duration<double, std::milli>(now - previous).count();
                    previous = now;
                });
                if (out) {
                    w.publish(*out, revision, full);
                    ms["publish"] = std::chrono::duration<double, std::milli>(clock::now() - previous).count();
                }
                ms["tickMs"] = std::chrono::duration<double, std::milli>(clock::now() - t0).count();
            }
            return py::make_tuple(tick_dict(r), ms);
        }, py::arg("publication") = nullptr, py::arg("revision") = 0, py::arg("full") = false)
        .def("tool_shape", [](const World& w, const std::string& slot) {
            return shape_dict(w.tool_shape(parse_slot(slot)));
        })
        .def("way_query", [](const World& w, const std::string& slot, std::array<double, 3> start, std::array<double, 3> axis, std::array<double, 4> quaternion,
                             double length, double step, double tool_margin, double block, double touch, bool soft_yields, bool deformed) {
            return way_dict(way_query(w, way_request(slot, start, axis, quaternion, length, step, tool_margin, block, touch, soft_yields, deformed)));
        }, py::arg("slot"), py::arg("start"), py::arg("axis"), py::arg("quaternion"), py::arg("length"), py::arg("step") = .5, py::arg("tool_margin") = 1.,
           py::arg("block") = .7, py::arg("touch") = .1, py::arg("soft_yields") = false, py::arg("deformed") = true)
        .def("way_query_snapshot", [](const World& w, const std::string& slot, std::array<double, 3> start, std::array<double, 3> axis, std::array<double, 4> quaternion,
                             double length, double step, double tool_margin, double block, double touch, bool soft_yields, bool deformed) {
            // The bridge holds view_lock on a private restored world throughout this read.
            const auto request = way_request(slot, start, axis, quaternion, length, step, tool_margin, block, touch, soft_yields, deformed);
            WayAnswer answer;
            {
                py::gil_scoped_release release;
                answer = way_query(w, request);
            }
            return way_dict(answer);
        }, py::arg("slot"), py::arg("start"), py::arg("axis"), py::arg("quaternion"), py::arg("length"), py::arg("step") = .5, py::arg("tool_margin") = 1.,
           py::arg("block") = .7, py::arg("touch") = .1, py::arg("soft_yields") = false, py::arg("deformed") = true)
        .def("posed_tool", [](const World& w, const std::string& slot) {
            const auto i = parse_slot(slot);
            const auto pose = w.tool_pose(i);
            return tool_dict(w.tool_shape(i), w.posed_tool(i), &pose);
        })
        .def("tool_distance", [](const World& w) { return tool_distance(w.posed_tool(LEFT), w.posed_tool(RIGHT)); })
        .def("hands", [](const World& w) {
            py::list out;
            for (int slot = LEFT; slot <= RIGHT; ++slot) {
                const auto& h = w.hands().hand[slot];
                auto d = hand_dict(view_of(w, slot));
                d["parameters"] = numbers_dict(h.parameters);
                d["queue"] = [&] {
                    py::list q;
                    for (const auto& g : h.queue) q.append(py::make_tuple(kind_name(g.spec.kind), seq_or_none(g.inputSeq)));
                    return q;
                }();
                out.append(d);
            }
            return out;
        })
        .def("snapshot", [](const World& w) {
            std::string bytes;
            {
                py::gil_scoped_release release;
                bytes = w.snapshot();
            }
            return py::bytes(bytes);
        })
        .def("restore", [](World& w, py::bytes data, std::uint32_t omittedRigid) {
            std::string bytes = data;
            py::gil_scoped_release release;
            w.restore(bytes, omittedRigid);
        }, py::arg("data"), py::arg("omitted_rigid") = 0)
        .def("digest", [](const World& w) {
            py::gil_scoped_release release;
            return w.digest();
        })
        .def_property_readonly("ticks", [](const World& w) { return w.clock().ticks; })
        .def_property_readonly("sim_seconds", [](const World& w) { return w.clock().seconds(); })
        .def_property_readonly("rate_hz", [](const World& w) { return w.clock().rateHz; })
        .def_property_readonly("scene_digest", [](const World& w) { return w.scene().digest(); });

    // --- R1: rigid bodies. Shapes in local coordinates, pose at the centre of mass. ---
    {
        using Triple = std::array<double, 3>;
        const auto vec = [](Triple v) { return Vec3{v[0], v[1], v[2]}; };
        m.def("solid_mass_properties", [](py::list parts, std::vector<double> densities) {
            std::vector<Solid> solids;
            for (auto item : parts) solids.push_back(parse_solid(item));
            const auto props = solid_mass_properties(solids, densities);
            py::list tensor;
            for (auto row : props.inertia) tensor.append(xyz(row));
            return py::make_tuple(props.mass, xyz(props.centre), tensor);
        });
        py::class_<Rigid>(m, "Rigid")
            .def_property_readonly("body_soft_revision", &Rigid::body_soft_revision)
            .def("set_body_soft_revision", &Rigid::set_body_soft_revision)
            .def("instruments", [](const Rigid& r) {
                py::dict instruments;
                for (const auto& [id, b] : r.bodies()) if (!b.instrument.empty())
                    instruments[py::int_(id)] = b.instrument;
                return instruments;
            })
            .def("set_substep", &Rigid::set_substep)
            .def("add", [vec](Rigid& r, std::uint32_t id, double mass, std::array<Triple,3> inertia,
                              py::list parts, Triple position, std::array<double,4> quaternion, Triple velocity,
                              Triple omega, double restitution, double friction, const std::string& motion) {
                RigidBody b;
                b.id = id;
                b.mass = mass;
                for (int i = 0; i < 3; ++i) b.inertia[i] = vec(inertia[i]);
                if (motion == "static") b.motion = Motion::Static;
                else if (motion == "kinematic") b.motion = Motion::Kinematic;
                else if (motion != "dynamic") throw py::value_error("unknown motion");
                b.pose = {vec(position), {quaternion[0], quaternion[1], quaternion[2], quaternion[3]}};
                b.velocity = vec(velocity);
                b.restitution = restitution;
                b.friction = friction;
                for (auto item : parts) {
                    auto d = item.cast<py::dict>();
                    if (d["kind"].cast<std::string>() == "sphere") {
                        const auto c = vec3_of(d, "centre");
                        Solid sphere;
                        sphere.capsule = {c, c, d["radius"].cast<double>()};
                        b.parts.push_back(sphere);
                    } else b.parts.push_back(parse_solid(d));
                }
                r.add(std::move(b), vec(omega));
            }, py::arg("id"), py::arg("mass"), py::arg("inertia"), py::arg("parts"),
               py::arg("position") = Triple{}, py::arg("quaternion") = std::array<double,4>{0,0,0,1},
               py::arg("velocity") = Triple{}, py::arg("omega") = Triple{}, py::arg("restitution") = 0.,
               py::arg("friction") = 0., py::arg("motion") = "dynamic")
            .def("make_body_from_cells", [vec](Rigid& r, std::uint32_t id, std::vector<std::int64_t> cells,
                    const std::map<std::uint16_t,double>& densities, std::optional<Triple> position,
                    Triple velocity, double restitution, double friction) {
                py::gil_scoped_release release;
                r.make_body_from_cells(id,std::move(cells),densities,position ? std::optional<Vec3>(vec(*position))
                                                                              : std::nullopt,
                                       vec(velocity),restitution,friction);
            }, py::arg("id"), py::arg("cells"), py::arg("densities"), py::arg("position") = py::none(),
               py::arg("velocity") = Triple{}, py::arg("restitution") = 0., py::arg("friction") = 0.)
            .def("add_hinge", [vec](Rigid& r, std::uint32_t id, std::uint32_t child, Triple pivot, Triple axis,
                                    std::uint32_t parent, double lower, double upper, double friction) {
                r.add_hinge(id,child,vec(pivot),vec(axis),parent,lower,upper,friction);
            }, py::arg("id"), py::arg("child"), py::arg("pivot"), py::arg("axis"), py::arg("parent") = 0,
               py::arg("lower") = -1e30, py::arg("upper") = 1e30, py::arg("frictionNm") = 0.)
            .def("remove_hinge", &Rigid::remove_hinge)
            .def("hinge", [](const Rigid& r, std::uint32_t id) {
                const auto& j = r.hinge(id);
                return py::dict(py::arg("angle")=j.angle, py::arg("speed")=j.speed,
                                py::arg("initialAlpha")=j.initialAlpha, py::arg("forceN")=xyz(j.forceN),
                                py::arg("torqueNm")=xyz(j.torqueNm));
            })
            .def("plane", [vec](Rigid& r, std::uint32_t id, Triple point, Triple normal) {
                r.add_plane(id, vec(point), vec(normal));
            })
            .def("contacts", [](const Rigid& r) {
                py::list impulses;
                for (const auto& j : r.impulses())
                    impulses.append(py::dict(py::arg("a")=j.a, py::arg("b")=j.b, py::arg("point")=xyz(j.point),
                                             py::arg("impulseNs")=xyz(j.impulseNs), py::arg("external")=j.external));
                return py::dict("softLoadN"_a=xyz(r.soft_load()), "softOverlapMm"_a=r.soft_overlap(),
                                "rejectedImpacts"_a=r.rejected_impacts(),
                                py::arg("deepestMm")=r.deepest(), py::arg("impulses")=impulses, py::arg("stalls")=r.stalls());
            })
            .def("work", [](const Rigid& r) {
                // The last tick's collision work (derived, not archived; S4 work budget).
                const auto& k = r.work();
                return py::dict(py::arg("iterations")=k.iterations, py::arg("drifts")=k.drifts,
                                py::arg("pairTests")=k.pairTests, py::arg("passMax")=k.passMax,
                                py::arg("impulses")=k.impulses, py::arg("corrections")=k.corrections,
                                py::arg("culled")=k.culled, py::arg("lookups")=k.lookups, py::arg("searches")=k.searches);
            })
            .def("remove", &Rigid::remove)
            .def("load", [vec](Rigid& r, std::uint32_t id, Triple f, Triple t) { r.load_body(id, vec(f), vec(t)); },
                 py::arg("id"), py::arg("forceN") = Triple{}, py::arg("torqueNm") = Triple{})
            .def("target", [](Rigid& r, std::uint32_t id, py::dict pose) { r.target(id, tool_pose(pose)); })
            .def("state", [](const Rigid& r, std::uint32_t id) {
                const auto& b = r.body(id);
                auto d = pose_dict(b.pose);
                d["mass"] = b.mass;
                py::list inertia;
                for (auto row : b.inertia) inertia.append(xyz(row));
                d["inertia"] = inertia;
                d["velocity"] = xyz(b.velocity);
                d["omega"] = xyz(b.omega());
                d["momentumKgMS"] = xyz((.001*b.mass)*b.velocity);
                d["angularMomentumKgM2S"] = xyz(1e-6*b.momentum);
                d["kineticJ"] = b.kinetic_j();
                d["asleep"] = b.asleep;
                d["sourceCells"] = b.cells.size();
                d["parts"] = b.parts.size();
                return d;
            });
        auto world_class = py::reinterpret_borrow<py::class_<World>>(m.attr("World"));
        world_class.def_property_readonly("rigid", [](World& w) { return w.find<Rigid>(); },
                                          py::return_value_policy::reference_internal);
    }

    // --- unit P3a: detachment of material cut free (attach.hpp) ---
    {
        py::class_<Attach>(m, "Attach")
            .def("bonds", [](const Attach& a) {
                py::list result;
                for (const auto& b : a.bonds()) {
                    py::dict d;
                    d["id"] = b.id; d["body"] = b.body; d["strengthN"] = b.strength; d["loadN"] = b.load;
                    result.append(d);
                }
                return result;
            })
            .def_property_readonly("parameters", [](const Attach& a) {
                const auto& p = a.parameters();
                py::dict d;
                d["farSamples"] = p.farSamples; d["farMm"] = p.farMm; d["debrisSamples"] = p.debrisSamples; d["supportRevision"] = p.supportRevision;
                if (p.supportRevision == 6) {
                    d["vesselLabels"] = p.vesselLabels;
                    d["tiedLabels"] = p.tiedLabels;
                }
                d["separationRevision"] = p.separationRevision;
                d["friction"] = p.friction;
                return d;
            })
            .def("set_parameters", [](Attach& a, py::dict d) {
                auto p = a.parameters();
                for (auto item : d) {
                    const auto key = item.first.cast<std::string>();
                    if (key == "farSamples") p.farSamples = item.second.cast<std::int64_t>();
                    else if (key == "farMm") p.farMm = item.second.cast<double>();
                    else if (key == "debrisSamples") p.debrisSamples = item.second.cast<std::int64_t>();
                    else if (key == "supportRevision") p.supportRevision = item.second.cast<std::uint32_t>();
                    else if (key == "vesselLabels") p.vesselLabels = item.second.cast<std::vector<std::uint16_t>>();
                    else if (key == "tiedLabels") p.tiedLabels = item.second.cast<std::vector<std::uint16_t>>();
                    else if (key == "separationRevision") p.separationRevision = item.second.cast<std::uint32_t>();
                    else if (key == "friction") p.friction = item.second.cast<double>();
                    else throw py::value_error("PHYSICS_ATTACH_INVALID: unknown parameter " + key);
                }
                a.set_parameters(p);
            }, py::arg("parameters"))
            .def("check", [](Attach& a, World& w) {
                py::gil_scoped_release release;
                a.check(w);
            }, py::arg("world"))
            .def("detachments", [](const Attach& a) {
                py::list out;
                for (const auto& x : a.detachments()) {
                    py::dict d;
                    d["body"] = x.body; d["tick"] = x.tick; d["group"] = x.group; d["soft"] = x.soft;
                    d["samples"] = x.samples; d["cells"] = x.cells; d["debris"] = x.debris; d["massKg"] = x.massKg;
                    d["velocity"] = py::make_tuple(x.velocity.x, x.velocity.y, x.velocity.z);
                    d["entered"] = x.entered;
                    out.append(d);
                }
                return out;
            })
            .def("crumbs", [](const Attach& a) {
                // Loose crumbs [(cell, label, sub-samples)], and the sub-samples suction has taken by label.
                py::list loose;
                for (const auto& [cell, labels] : a.crumbs()) for (const auto& [label, n] : labels) loose.append(py::make_tuple(cell, label, n));
                py::dict taken;
                for (const auto& [label, n] : a.crumbs_aspirated()) taken[py::int_(label)] = n;
                return py::make_tuple(loose, taken);
            })
            .def("start_islands", [](const Attach& a, World& w) {   // [(cell, island, samples as bits)]
                py::list out;
                for (const auto& [cell, i] : a.islands(*w.find<MaterialGrid>())) out.append(py::make_tuple(cell, i.id, i.bits));
                return out;
            }, py::arg("world"))
            .def("report", [](const Attach& a) {
                const auto& r = a.report();
                py::dict d;
                d["seeds"] = r.seeds; d["localComponents"] = r.localComponents; d["floods"] = r.floods;
                d["floodedSamples"] = r.floodedSamples; d["freed"] = r.freed; d["debrisSamples"] = r.debrisSamples;
                d["unweighted"] = r.unweighted; d["held"] = r.held; d["preexisting"] = r.preexisting; d["ms"] = r.ms;
                d["entering"] = r.entering; d["adopted"] = r.adopted; d["shared"] = r.shared; d["adoptMs"] = r.adoptMs;
                d["parted"] = r.parted;
                return d;
            });
        auto world_class = py::reinterpret_borrow<py::class_<World>>(m.attr("World"));
        world_class.def_property_readonly("attach", [](World& w) { return w.find<Attach>(); },
                                          py::return_value_policy::reference_internal);
    }

    // --- unit U1: the material grid of a World (tests and tools; the runner's world is reached through its fields) ---
    constexpr int contiguous = py::array::c_style | py::array::forcecast;
    m.def("pia_table", [](py::array_t<std::uint16_t, contiguous> labels, py::array_t<double, contiguous> affine,
                          std::vector<std::uint16_t> regions, py::array_t<double, contiguous> triangles,
                          py::array_t<bool, contiguous> trusted, py::array_t<std::int64_t, contiguous> order,
                          int leafSize, int orientation, double extent, double limit, double clamp, double quantum,
                          int workers) {
        if (labels.ndim() != 3 || affine.ndim() != 2 || affine.shape(0) != 4 || affine.shape(1) != 4 ||
            triangles.ndim() != 3 || triangles.shape(1) != 3 || triangles.shape(2) != 3 ||
            trusted.ndim() != 1 || trusted.size() != triangles.shape(0) ||
            order.ndim() != 1 || order.size() != trusted.size())
            throw py::value_error("PHYSICS_SCENE_INVALID: pia array shape");
        PiaInput input{labels.data(), {labels.shape(0), labels.shape(1), labels.shape(2)}, affine.data(),
                       std::move(regions), triangles.data(), trusted.data(), static_cast<std::size_t>(trusted.size()),
                       order.data(), leafSize, orientation, extent, limit, clamp, quantum};
        MaterialSceneInput out;
        {
            py::gil_scoped_release release;
            build_pia_table(input, workers, out);
        }
        py::array_t<std::int8_t> values({py::ssize_t(out.piaCells.size()), py::ssize_t(GRID_SAMPLES)});
        std::copy(out.piaValues.begin(), out.piaValues.end(), values.mutable_data());
        return py::make_tuple(as_array(out.piaCells), values);
    });

    py::class_<CavityWall>(m, "CavityWall")
        .def(py::init<CavityWall::Labels, const std::array<std::array<double, 4>, 3>&, double, std::vector<int>, std::vector<int>, const std::vector<std::pair<int, int>>&,
                      const CavityWall::Floats&, const CavityWall::Floats&, CavityWall::Triangles>(),
             "labels"_a, "affine"_a, "quantumMm"_a, "pialLabels"_a, "brainLabels"_a, "tissues"_a, "positions"_a, "normals"_a, "triangles"_a)
        .def_static("fits", &wall::Wall::fits, "shape"_a)
        .def("build", &CavityWall::build, "keys"_a, "rows"_a, "dropped"_a)
        .def("restart", [](CavityWall& w) { w.wall->restart(); });

    py::class_<MaterialGrid>(m, "MaterialGrid")
        .def_property_readonly("revision", &MaterialGrid::revision)
        .def_property_readonly("material_classes", &MaterialGrid::material_classes)
        .def("classes_mask", &MaterialGrid::classes_mask, py::arg("names"))
        .def("mask", [](const MaterialGrid& g, py::array_t<std::int64_t, py::array::c_style | py::array::forcecast> cells) {
            py::array_t<std::uint64_t> out(cells.size());
            for (py::ssize_t i = 0; i < cells.size(); ++i) out.mutable_data()[i] = g.mask(checked_cell(g, cells.data()[i]));
            return out;
        }, py::arg("cells"))
        .def("rest_mask", [](const MaterialGrid& g, py::array_t<std::int64_t, py::array::c_style | py::array::forcecast> cells) {
            py::array_t<std::uint64_t> out(cells.size());
            for (py::ssize_t i = 0; i < cells.size(); ++i)
                out.mutable_data()[i] = g.rest_mask(checked_cell(g, cells.data()[i]));
            return out;
        }, py::arg("cells"))
        .def("occupied", [](const MaterialGrid& g, std::int64_t cell, int sub) {
            if (sub < 0 || sub >= GRID_SAMPLES) throw py::value_error("MATERIAL_QUERY_INVALID: sub-sample");
            return g.occupied(checked_cell(g, cell), sub);
        }, py::arg("cell"), py::arg("sub"))
        .def("solid_fraction", [](const MaterialGrid& g, std::int64_t cell) { return g.solid_fraction(checked_cell(g, cell)); },
             py::arg("cell"))
        .def("material_class", [](const MaterialGrid& g, std::int64_t cell) { return g.material_class(checked_cell(g, cell)); },
             py::arg("cell"))
        .def("sample_centre", [](const MaterialGrid& g, std::int64_t cell, int sub) {
            if (sub < 0 || sub >= GRID_SAMPLES) throw py::value_error("MATERIAL_QUERY_INVALID: sub-sample");
            const Vec3 p = g.sample_centre(checked_cell(g, cell), sub);
            return std::vector<double>{p.x, p.y, p.z};
        }, py::arg("cell"), py::arg("sub"))
        .def("cells_with_material", [](const MaterialGrid& g, std::array<std::int64_t, 3> lo, std::array<std::int64_t, 3> hi) {
            return as_array(g.cells_with_material(lo, hi));
        }, py::arg("lo"), py::arg("hi"))
        .def("nearest", [](const MaterialGrid& g, std::array<double, 3> p, double radius, py::object classes) {
            const auto found = g.nearest({p[0], p[1], p[2]}, radius, parse_classes(g, classes));
            if (!found) return py::object(py::none());
            return py::object(py::make_tuple(found->cell, found->sub, found->distanceMm));
        }, py::arg("point"), py::arg("radius"), py::arg("classes") = py::none())
        .def("samples_inside", [](const MaterialGrid& g, py::handle solid, py::object classes) {
            const Solid s = parse_solid(solid);
            const auto c = parse_classes(g, classes);
            std::vector<CellBits> found;
            {
                py::gil_scoped_release release;
                found = g.samples_inside(s, c);
            }
            return cell_bits(found);
        }, py::arg("solid"), py::arg("classes") = py::none())
        .def("clear", [](MaterialGrid& g, std::int64_t cell, std::uint64_t bits) {
            return label_counts(g.clear(checked_cell(g, cell), bits));
        }, py::arg("cell"), py::arg("bits"))
        .def("clear_cells", [](MaterialGrid& g, py::array_t<std::int64_t, py::array::c_style | py::array::forcecast> cells,
                               py::array_t<std::uint64_t, py::array::c_style | py::array::forcecast> bits, py::object solid) {
            if (cells.size() != bits.size()) throw py::value_error("MATERIAL_EDIT_INVALID: one mask per cell");
            std::vector<CellBits> edits(static_cast<std::size_t>(cells.size()));
            for (py::ssize_t i = 0; i < cells.size(); ++i) edits[i] = {checked_cell(g, cells.data()[i]), bits.data()[i]};
            return label_counts(solid.is_none() ? g.clear_cells(edits) : g.clear_cells(edits, parse_solid(solid)));
        }, py::arg("cells"), py::arg("bits"), py::arg("solid") = py::none())
        .def_property_readonly("uncut_quantum", &MaterialGrid::uncut_quantum)
        .def("clear_solid", [](MaterialGrid& g, py::handle solid, py::object classes) {
            const Solid s = parse_solid(solid);
            const auto c = parse_classes(g, classes);
            LabelCounts counts;
            {
                py::gil_scoped_release release;
                counts = g.clear_solid(s, c);
            }
            return label_counts(counts);
        }, py::arg("solid"), py::arg("classes") = py::none())
        .def("set_owner", [](MaterialGrid& g, std::int64_t cell, std::uint32_t body) { g.set_owner(checked_cell(g, cell), body); },
             py::arg("cell"), py::arg("body"))
        .def("owner", [](const MaterialGrid& g, std::int64_t cell) { return g.owner(checked_cell(g, cell)); }, py::arg("cell"))
        .def("part", [](MaterialGrid& g, const std::vector<std::pair<std::int64_t, int>>& faces) {
            std::vector<CellFace> list;
            for (const auto& [cell, axis] : faces) list.push_back({cell, axis});
            return g.part(list);
        }, py::arg("faces"))
        // (cell, sub-sample, axis, where along the link 0..1, unit normal towards the upper sample)
        .def("sever", [](MaterialGrid& g, const std::vector<std::tuple<std::int64_t, int, int, double, std::array<double, 3>>>& links) {
            std::vector<CutLink> list;
            for (const auto& [cell, sub, axis, at, n] : links) {
                CutLink l{checked_cell(g, cell), sub, axis, static_cast<std::uint8_t>(std::lround(255. * std::clamp(at, 0., 1.))), {}};
                for (std::size_t i = 0; i < 3; ++i) l.normal[i] = static_cast<std::int8_t>(std::lround(127. * std::clamp(n[i], -1., 1.)));
                list.push_back(l);
            }
            return g.sever(list);
        }, py::arg("links"))
        .def("cuts", [](const MaterialGrid& g) {
            py::list out;
            for (const auto& [cell, cut] : g.cuts()) for (const auto& [key, where] : cut.where)
                out.append(py::make_tuple(cell, key % GRID_SAMPLES, key / GRID_SAMPLES, where.first / 255.,
                    std::array<double, 3>{where.second[0] / 127., where.second[1] / 127., where.second[2] / 127.}));
            return out;
        })
        .def("parted", [](const MaterialGrid& g, std::int64_t cell) { return g.parted(checked_cell(g, cell)); }, py::arg("cell"))
        .def("removed_cells", [](const MaterialGrid& g) { return as_array(g.emptied()); })
        .def("section_volumes", [](const MaterialGrid& g) {
            py::dict d;
            for (const auto& [l, v] : g.section_volumes())
                d[py::int_(l)] = py::dict("restMm3"_a=v[0], "retainedMm3"_a=v[1], "removedMm3"_a=v[2]);
            return d;
        })
        .def("removed_by_label", [](const MaterialGrid& g) {
            py::dict d;
            const auto& v = g.removed_by_label();
            for (std::size_t l = 0; l < v.size(); ++l)
                if (v[l]) d[py::int_(l)] = v[l];
            return d;
        })
        .def_property_readonly("removed_sub_samples", &MaterialGrid::removed_sub_samples)
        .def("edited", [](const MaterialGrid& g) { return cell_bits(g.edited()); })
        .def("changes_since", [](const MaterialGrid& g, std::uint64_t revision) {
            const auto since = g.changes_since(revision);
            return py::make_tuple(as_array(since.cells), since.overflow);
        }, py::arg("revision"))
        .def("set_journal_limit", &MaterialGrid::set_journal_limit, py::arg("entries"))
        .def("band", [](const MaterialGrid& g) { return as_array(g.band()); })
        .def("wall_rows", [](const MaterialGrid& g, py::object cells) {
            std::vector<std::int64_t> keys;
            if (cells.is_none()) {
                py::gil_scoped_release release;
                keys = g.wall_keys();
            } else {
                auto a = py::array_t<std::int64_t, py::array::c_style | py::array::forcecast>::ensure(cells);
                if (!a) throw py::value_error("MATERIAL_QUERY_INVALID: cells");
                keys.assign(a.data(), a.data() + a.size());
                for (auto cell : keys) checked_cell(g, cell);
            }
            py::array_t<std::uint32_t> rows({static_cast<py::ssize_t>(keys.size()), static_cast<py::ssize_t>(WALL_WIDTH)});
            {
                py::gil_scoped_release release;
                g.wall_rows(keys.data(), keys.size(), rows.mutable_data());
            }
            return py::make_tuple(as_array(keys), rows);
        }, py::arg("cells") = py::none())
        .def("wall_declaration", [](const MaterialGrid& g, const World& w) {
            const auto& in = g.input();
            py::dict d = py::module_::import("json").attr("loads")(in.declarationJson);
            const auto& s = w.scene();
            d["materialBoundary"] = in.law;
            d["shape"] = std::vector<std::int64_t>{s.shape()[0], s.shape()[1], s.shape()[2]};
            d["affine"] = py::module_::import("numpy").attr("asarray")(matrix(s.affine())).attr("tolist")();
            d["subSamplesPerAxis"] = in.subSamplesPerAxis;
            d["pialDistanceQuantumMm"] = in.pialDistanceQuantumMm;
            d["bandMm"] = in.bandMm;
            d["wallLayout"] = "material-mask-v1";
            d["wallRowWords"] = WALL_WIDTH;
            return d;
        }, py::arg("world"));

    {
        auto world_class = py::reinterpret_borrow<py::class_<World>>(m.attr("World"));
        world_class
            .def_property_readonly("grid", [](World& w) { return w.find<MaterialGrid>(); },
                                   py::return_value_policy::reference_internal)
            .def("publish", [](World& w, Publication& out, std::uint64_t revision, bool full) {
                py::gil_scoped_release release;
                w.publish(out, revision, full);
            }, py::arg("publication"), py::arg("revision"), py::arg("full") = false);
    }

    // --- unit U2: soft tissue (the family of a World, and the Hex8 kernel for the parity tests) ---
    {
        using Points = py::array_t<double, py::array::c_style | py::array::forcecast>;
        const auto points_of = [](const Points& a) {
            if (a.ndim() != 2 || a.shape(1) != 3) throw py::value_error("PHYSICS_SOFT_INVALID: points must be (n, 3)");
            std::vector<Vec3> out(static_cast<std::size_t>(a.shape(0)));
            for (std::size_t i = 0; i < out.size(); ++i) out[i] = {a.data()[3 * i], a.data()[3 * i + 1], a.data()[3 * i + 2]};
            return out;
        };
        const auto map_points = [](const Soft& s, int region, const Points& rest, bool positions) {
            if (rest.ndim() != 2 || rest.shape(1) != 3) throw py::value_error("PHYSICS_SOFT_INVALID: points must be (n, 3)");
            py::array_t<double> out({rest.shape(0), py::ssize_t(3)});
            s.map_points(region, rest.data(), out.mutable_data(), static_cast<std::size_t>(rest.shape(0)), positions);
            return out;
        };
        const auto points_array = [](const std::vector<Vec3>& v) {
            py::array_t<double> a({static_cast<py::ssize_t>(v.size()), py::ssize_t(3)});
            for (std::size_t i = 0; i < v.size(); ++i) {
                a.mutable_data()[3 * i] = v[i].x;
                a.mutable_data()[3 * i + 1] = v[i].y;
                a.mutable_data()[3 * i + 2] = v[i].z;
            }
            return a;
        };
        const auto vec_of = [](py::handle h, const char* what) {
            py::array_t<double, py::array::c_style | py::array::forcecast> a;
            try {
                a = py::array_t<double, py::array::c_style | py::array::forcecast>::ensure(h);
            } catch (const py::error_already_set&) {
            }
            if (!a || a.size() != 3 || py::isinstance<py::bool_>(h)) throw py::value_error(std::string("PHYSICS_SOFT_INVALID: ") + what);
            return Vec3{a.data()[0], a.data()[1], a.data()[2]};
        };
        const auto region_of = [](const Soft& s, py::handle region) {
            if (py::isinstance<py::str>(region)) {
                const int index = s.region_index(region.cast<std::string>());
                if (index < 0) throw py::value_error("PHYSICS_SOFT_INVALID: no region " + region.cast<std::string>());
                return index;
            }
            return region.cast<int>();
        };
        const auto vec_tuple = [](const Vec3& v) { return py::make_tuple(v.x, v.y, v.z); };
        py::class_<Soft>(m, "Soft")
            .def_property_readonly("regions", [](const Soft& s) {
                py::list out;
                for (std::size_t r = 0; r < s.region_count(); ++r) out.append(s.region_input(static_cast<int>(r)).name);
                return out;
            })
            .def("region_input", [region_of](const Soft& s, py::handle region) {
                const auto& g = s.region_input(region_of(s, region));
                py::dict d;
                d["name"] = g.name;
                d["labels"] = g.labels;
                d["youngPa"] = g.youngPa;
                d["materialLaw"] = g.materialLaw;
                if (g.ogden()) d["ogdenAlpha"] = g.ogdenAlpha;
                d["poissonRatio"] = g.poissonRatio;
                py::list prony;
                for (const auto& [ratio, tau] : g.prony) prony.append(py::make_tuple(ratio, tau));
                d["prony"] = prony;
                d["robinCoefficient"] = g.robinCoefficient;
                d["slidingPenaltyRatio"] = g.slidingPenaltyRatio;
                d["slidingLabels"] = g.slidingLabels;
                d["cellsPerElement"] = g.cellsPerElement;
                d["contusionStrain"] = g.contusionStrain;
                d["contusionDoseStrainSeconds"] = g.contusionDoseStrainSeconds;
                d["tensileTearStrain"] = g.tensileTearStrain;
                if (g.viscositySeconds > 0.) d["viscositySeconds"] = g.viscositySeconds;
                d["immersionDensityKgPerM3"] = g.immersionDensityKgPerM3;
                d["tiedPenaltyRatio"] = g.tiedPenaltyRatio;
                d["tiedLabels"] = g.tiedLabels;
                if (g.peelRevision == 2) {
                    d["peelRevision"] = g.peelRevision;
                    d["peelEnergyNPerMm"] = g.peelEnergyNPerMm;
                    d["peelStiffnessNPerMm3"] = g.peelStiffnessNPerMm3;
                }
                d["provenanceJson"] = g.provenanceJson;
                return d;
            }, py::arg("region"))
            .def_property_readonly("parameters", [](const Soft& s) {
                const auto& p = s.parameters();
                py::dict d;
                d["tolerance"] = p.tolerance;
                d["maxIterations"] = p.maxIterations;
                d["contactRounds"] = p.contactRounds;
                d["lawRevision"] = p.lawRevision;
                d["solverRevision"] = p.solverRevision;
                d["fieldRevision"] = p.fieldRevision;
                d["strandRevision"] = p.strandRevision;
                d["sheetRevision"] = p.sheetRevision;
                d["couplingRevision"] = p.couplingRevision;
                d["couplingNormalNPerMm3"] = p.couplingNormalNPerMm3;
                d["couplingTangentialNPerMm3"] = p.couplingTangentialNPerMm3;
                d["failureRevision"] = p.failureRevision;
                d["contactRevision"] = p.contactRevision;
                d["maxElements"] = p.maxElements;
                d["workers"] = p.workers;
                d["permuteTasks"] = p.permuteTasks;
                return d;
            })
            .def("set_parameters", [](Soft& s, py::dict d) {
                SoftParameters p = s.parameters();
                for (auto item : d) {
                    const auto key = item.first.cast<std::string>();
                    if (key == "gravity")
                        throw py::value_error("PHYSICS_SOFT_INVALID: gravity is the world's one vector (the scene posture)");
                    else if (key == "tolerance") p.tolerance = item.second.cast<double>();
                    else if (key == "maxIterations") p.maxIterations = item.second.cast<std::int32_t>();
                    else if (key == "lawRevision") p.lawRevision = item.second.cast<std::uint32_t>();
                    else if (key == "contactRevision" && item.second.cast<std::uint32_t>() == p.contactRevision) continue;
                    else if (key == "failureRevision") p.failureRevision = item.second.cast<std::uint32_t>();
                    else if (key == "sheetRevision") p.sheetRevision = item.second.cast<std::uint32_t>();
                    else if (key == "couplingRevision") p.couplingRevision = item.second.cast<std::uint32_t>();
                    else if (key == "couplingNormalNPerMm3") p.couplingNormalNPerMm3 = item.second.cast<double>();
                    else if (key == "couplingTangentialNPerMm3") p.couplingTangentialNPerMm3 = item.second.cast<double>();
                    else if (key == "solverRevision") p.solverRevision = item.second.cast<std::uint32_t>();
                    else if (key == "fieldRevision") p.fieldRevision = item.second.cast<std::uint32_t>();
                    else if (key == "strandRevision") p.strandRevision = item.second.cast<std::uint32_t>();
                    else if (key == "contactRounds") p.contactRounds = item.second.cast<std::int32_t>();
                    else if (key == "maxElements") p.maxElements = item.second.cast<std::int64_t>();
                    else if (key == "workers") p.workers = item.second.cast<std::int32_t>();
                    else if (key == "permuteTasks") p.permuteTasks = item.second.cast<bool>();
                    else throw py::value_error("PHYSICS_SOFT_INVALID: unknown parameter " + key);
                }
                s.set_parameters(p);
            }, py::arg("parameters"))
            .def("set_density", [region_of](Soft& s, py::handle region, std::vector<double> density) {
                s.set_density(region_of(s, region), density);
            }, py::arg("region"), py::arg("density"))
            .def("density", [region_of](const Soft& s, py::handle region) { return s.density(region_of(s, region)); },
                 py::arg("region"))
            .def("set_submerged", [region_of](Soft& s, py::handle region, bool submerged) {
                s.set_submerged(region_of(s, region), submerged);
            }, py::arg("region"), py::arg("submerged"))
            .def("submerged", [region_of](const Soft& s, py::handle region) { return s.submerged(region_of(s, region)); },
                 py::arg("region"))
            .def("set_submerged_fraction", [region_of](Soft& s, py::handle region, double fraction) {
                s.set_submerged_fraction(region_of(s, region), fraction);
            }, py::arg("region"), py::arg("fraction"))
            .def("submerged_fraction", [region_of](const Soft& s, py::handle region) {
                return s.submerged_fraction(region_of(s, region));
            }, py::arg("region"))
            .def("declare", [region_of, vec_of](Soft& s, py::handle region, py::handle centre, py::handle half) {
                s.declare(region_of(s, region), vec_of(centre, "centre"), vec_of(half, "half widths"));
            }, py::arg("region"), py::arg("centre"), py::arg("half"))
            .def("clear_active", [region_of](Soft& s, py::handle region) { s.clear_active(region_of(s, region)); },
                 py::arg("region"))
            .def("active", [region_of](const Soft& s, py::handle region) { return as_array(s.active(region_of(s, region))); },
                 py::arg("region"))
            .def("set_load", [region_of, vec_of](Soft& s, py::handle region, std::int64_t id, py::handle rest, py::handle force) {
                s.set_load(region_of(s, region), PointLoad{id, vec_of(rest, "load position"), vec_of(force, "load force")});
            }, py::arg("region"), py::arg("id"), py::arg("rest"), py::arg("force"))
            .def("set_hold", [region_of, vec_of](Soft& s, py::handle region, std::int64_t id, py::handle rest, py::handle target,
                                                 double stiffness) {
                s.set_hold(region_of(s, region), HoldSpring{id, vec_of(rest, "hold position"), vec_of(target, "hold target"), stiffness});
            }, py::arg("region"), py::arg("id"), py::arg("rest"), py::arg("target"), py::arg("stiffness"))
            .def("set_dirichlet", [region_of, vec_of](Soft& s, py::handle region, std::int64_t id, py::handle centre,
                                                      py::handle half, py::handle displacement, std::uint32_t components,
                                                      py::object axes) {
                DirichletRow row;
                row.id = id;
                row.box.centre = vec_of(centre, "Dirichlet centre");
                row.box.half = vec_of(half, "Dirichlet half widths");
                if (!axes.is_none()) {
                    auto list = py::reinterpret_borrow<py::sequence>(axes);
                    for (int a = 0; a < 3; ++a) row.box.axes[static_cast<std::size_t>(a)] = vec_of(list[static_cast<std::size_t>(a)], "Dirichlet axes");
                }
                row.components = components;
                row.displacement = vec_of(displacement, "Dirichlet displacement");
                s.set_dirichlet(region_of(s, region), row);
            }, py::arg("region"), py::arg("id"), py::arg("centre"), py::arg("half"), py::arg("displacement"),
               py::arg("components") = 7u, py::arg("axes") = py::none())
            .def("tie_released", [region_of](const Soft& s, py::handle region, std::int64_t cell) {
                return s.tie_released(region_of(s, region), cell);
            }, py::arg("region"), py::arg("cell"))
            .def("release_ties", [region_of, vec_of](Soft& s, py::handle region, py::handle centre, py::handle half,
                                                     py::object axes) {
                OrientedBox box;
                box.centre = vec_of(centre, "release centre");
                box.half = vec_of(half, "release half widths");
                if (!axes.is_none()) {
                    auto list = py::reinterpret_borrow<py::sequence>(axes);
                    for (int a = 0; a < 3; ++a) box.axes[static_cast<std::size_t>(a)] = vec_of(list[static_cast<std::size_t>(a)], "release axes");
                }
                s.release_ties(region_of(s, region), box);
            }, py::arg("region"), py::arg("centre"), py::arg("half"), py::arg("axes") = py::none())
            .def("remove", [region_of](Soft& s, py::handle region, std::int64_t id) { return s.remove(region_of(s, region), id); },
                 py::arg("region"), py::arg("id"))
            .def("set_contacts", [region_of, points_of](Soft& s, py::handle region, Points rest, Points normal,
                                                        std::vector<double> gap, std::vector<double> stiffness) {
                const auto r = points_of(rest), n = points_of(normal);
                if (n.size() != r.size() || gap.size() != r.size() || stiffness.size() != r.size())
                    throw py::value_error("PHYSICS_SOFT_INVALID: contact rows need equal lengths");
                std::vector<ContactRow> rows(r.size());
                for (std::size_t i = 0; i < rows.size(); ++i) rows[i] = ContactRow{r[i], n[i], gap[i], stiffness[i], false};
                s.set_contacts(region_of(s, region), rows);
            }, py::arg("region"), py::arg("rest"), py::arg("normal"), py::arg("gap"), py::arg("stiffness"))
            .def("sync", [](Soft& s, World& w) {
                py::gil_scoped_release release;
                s.sync(w);
            }, py::arg("world"))
            .def("settle", [region_of](Soft& s, World& w, py::handle region) {
                const int index = region_of(s, region);
                py::gil_scoped_release release;
                s.settle(w, index);
            }, py::arg("world"), py::arg("region"))
            .def("velocity_at", [region_of, points_of, points_array](const Soft& s, py::handle region, Points rest) {
                return points_array(s.velocity_at(region_of(s, region), points_of(rest)));
            }, py::arg("region"), py::arg("rest"))
            .def("field", [points_array](const Soft& s) {
                const auto f = s.field();
                py::dict d;
                d["rest"] = points_array(f.rest); d["u"] = points_array(f.u); d["ms"] = f.ms; d["share"] = f.share; d["atRest"] = f.atRest;
                d["parts"] = f.parts;
                d["elements"] = f.report.elements; d["pieces"] = f.report.pieces; d["iterations"] = f.report.iterations; d["rounds"] = f.report.rounds;
                d["converged"] = f.report.converged; d["setupMs"] = f.report.setupMs; d["cgMs"] = f.report.cgMs; d["stepMs"] = f.report.stepMs;
                return d;
            })
            .def("displacement_at", [region_of, map_points](const Soft& s, py::handle region, Points rest) {
                return map_points(s, region_of(s, region), rest, false);
            }, py::arg("region"), py::arg("rest"))
            .def("deformed", [region_of, map_points](const Soft& s, py::handle region, Points rest) {
                return map_points(s, region_of(s, region), rest, true);
            }, py::arg("region"), py::arg("rest"))
            .def("rest_of", [region_of, points_of, points_array](const Soft& s, py::handle region, Points world, int iterations,
                                                                double tolerance) {
                std::vector<std::uint8_t> ok;
                const auto rest = s.rest_of(region_of(s, region), points_of(world), &ok, iterations, tolerance);
                py::array_t<bool> good(static_cast<py::ssize_t>(ok.size()));
                for (std::size_t i = 0; i < ok.size(); ++i) good.mutable_data()[i] = ok[i] != 0;
                return py::make_tuple(points_array(rest), good);
            }, py::arg("region"), py::arg("world"), py::arg("iterations") = 32, py::arg("tolerance") = 1e-9)
            .def("strains", [region_of](const Soft& s, py::handle region) {
                const auto rows = s.strains(region_of(s, region));
                const auto n = static_cast<py::ssize_t>(rows.size());
                py::array_t<std::int64_t> gid(n), anchor(n);
                py::array_t<double> strain({n, py::ssize_t(3), py::ssize_t(3)}), tensile(n), compressive(n), shear(n);
                for (std::size_t i = 0; i < rows.size(); ++i) {
                    gid.mutable_data()[i] = rows[i].gid;
                    anchor.mutable_data()[i] = rows[i].anchor;
                    for (int k = 0; k < 9; ++k) strain.mutable_data()[9 * i + static_cast<std::size_t>(k)] = rows[i].strain[static_cast<std::size_t>(k)];
                    tensile.mutable_data()[i] = rows[i].tensile;
                    compressive.mutable_data()[i] = rows[i].compressive;
                    shear.mutable_data()[i] = rows[i].shear;
                }
                py::dict d;
                d["gid"] = gid; d["anchor"] = anchor; d["strain"] = strain;
                d["tensile"] = tensile; d["compressive"] = compressive; d["shear"] = shear;
                return d;
            }, py::arg("region"))
            .def("trace_contacts", &Soft::trace_contacts)
            .def("watch_reads", &Soft::watch_reads, py::arg("on"))
            .def_property_readonly("reads", [](const Soft& s) {
                const auto r = s.reads();
                return py::dict("count"_a = r.count, "outsideMaterial"_a = r.outside, "worstVoxels"_a = r.worst, "worstCell"_a = r.cell);
            })
            .def("contact_trace", [region_of, vec_tuple](const Soft& s, py::handle region) {
                const auto& t = s.contact_trace(region_of(s,region));
                py::list rounds;
                for (const auto& r : t.rounds) {
                    py::dict d;
                    d["trial"] = r.trial; d["statics"] = r.statics; d["correction"] = r.correction;
                    d["round"] = r.index; d["cg"] = r.iterations; d["cgMs"] = r.ms;
                    d["initial"] = r.initial; d["residual"] = r.residual; d["history"] = r.residuals;
                    d["cgConverged"] = r.converged; d["projected"] = r.projected;
                    d["active"] = r.active; d["added"] = r.added; d["removed"] = r.removed;
                    d["changedRows"] = r.changedRows;
                    d["activeRows"] = r.activeRows; d["cgSteps"] = r.cgSteps;
                    d["bodyActive"] = r.bodyActive; d["bodyFlips"] = r.bodyFlips;
                    d["roundoffFlips"] = r.roundoffFlips; d["alpha"] = r.alpha;
                    d["violationMm"] = r.violation; d["dragRows"] = r.sliding;
                    d["staleRows"] = r.stale; d["staleN"] = r.staleN;
                    rounds.append(std::move(d));
                }
                py::dict bodies;
                for (const auto& [id,b] : t.bodies) {
                    py::dict d;
                    d["rows"] = b.rows; d["loaded"] = b.loaded; d["projected"] = b.projected;
                    d["penaltyNPerMm"] = b.penalty; d["massNPerMm"] = b.massTerm;
                    d["minGapMm"] = b.minGap;
                    d["tissueN"] = vec_tuple(b.tissueN); d["bodyN"] = vec_tuple(b.bodyN);
                    d["peakN"] = b.peakN;
                    d["peakRest"] = vec_tuple(b.peakRest); d["peakMoved"] = vec_tuple(b.peakMoved);
                    bodies[py::int_(id)] = std::move(d);
                }
                return py::dict(py::arg("rounds")=rounds, py::arg("bodies")=bodies, py::arg("fullScans")=t.full,
                                py::arg("edits")=t.edits, py::arg("atRest")=t.atRest,
                                py::arg("scanMs")=t.scanMs, py::arg("pressMs")=t.pressMs);
            })
            .def("report", [region_of, vec_tuple](const Soft& s, py::handle region) {
                const auto& r = s.report(region_of(s, region));
                const auto reactions = [&](const std::vector<Reaction>& rows) {
                    py::dict d;
                    for (const auto& row : rows) d[py::int_(row.id)] = vec_tuple(row.force);
                    return d;
                };
                py::dict d;
                d["region"] = r.region; d["solved"] = r.solved; d["converged"] = r.converged;
                d["iterations"] = r.iterations; d["totalIterations"] = r.totalIterations; d["residual"] = r.residual;
                d["rounds"] = r.rounds; d["topologyChanged"] = r.topologyChanged; d["elements"] = r.elements;
                d["workingRows"] = r.factor.working;
                d["constraintSolves"] = r.factor.projections;
                d["pgsSweeps"] = r.factor.sweeps;
                d["freeIterations"] = r.factor.freeIterations;
                d["complianceMs"] = r.factor.contactMs;
                d["trueResidual"] = r.factor.trueResidual;
                d["complementarityMm"] = r.factor.violation;
                d["factorMs"] = r.factor.ms;
                d["factorBytes"] = r.factor.bytes;
                d["factorWaitMs"] = r.factor.waitMs;
                d["factorWaits"] = r.factor.waits;
                d["factorDiscarded"] = r.factor.discarded;
                d["factorLaunches"] = r.factor.launches;
                d["roundIterations"] = r.roundIterations;
                d["layerRows"] = r.layerRows;
                d["layerForceN"] = r.layerForceN;
                d["layerIterations"] = r.layerIterations;
                d["layerPenetrationMm"] = r.layerPenetrationMm;
                d["layerResidualMm"] = r.layerResidualMm;
                d["materialLaw"] = r.materialLaw;
                d["newtonResiduals"] = r.newtonResiduals;
                d["invalidTrials"] = r.invalidTrials;
                d["trialIterations"] = r.trialIterations;
                d["trialRounds"] = r.trialRounds;
                d["backtracks"] = r.backtracks;
                d["rotationIterations"] = r.rotationIterations;
                d["rotationIncrement"] = r.rotationIncrement;
                d["fringeAdded"] = r.fringeAdded; d["fringeRemoved"] = r.fringeRemoved;
                d["budgetDropped"] = r.budgetDropped;
                d["installTick"] = r.installTick; d["installed"] = r.installed;
                d["lateInstall"] = r.lateInstall; d["preparedGraph"] = r.preparedGraph;
                d["pieces"] = r.pieces; d["nodes"] = r.nodes; d["splitElements"] = r.splitElements;
                d["heldNodes"] = r.heldNodes; d["fixedDofs"] = r.fixedDofs; d["maxDisplacementMm"] = r.maxDisplacementMm;
                d["settlePasses"] = r.settlePasses; d["settleMaxMm"] = r.settleMaxMm; d["settleMs"] = r.settleMs; d["settleStalledMm"] = r.settleStalledMm;
                d["anatomyRows"] = r.anatomyRows; d["anatomyActive"] = r.anatomyActive;
                d["anatomyPenetrationMm"] = r.anatomyPenetrationMm; d["anatomyForceN"] = r.anatomyForceN;
                d["anatomyMs"] = r.anatomyMs;
                d["coldRestarts"] = r.coldRestarts; d["settleRejected"] = r.settleRejected;
                d["settleStallAccepted"] = r.settleStallAccepted; d["awakeAfterRejectedSettle"] = r.awakeAfterRejectedSettle;
                d["couplingResidualN"] = r.couplingResidualN;
                d["couplingFaces"] = r.couplingFaces;
                d["jointRounds"] = r.jointRounds;
                d["couplingNodes"] = r.couplingNodes; d["couplingForceN"] = r.couplingForceN;
                d["couplingTravelMm"] = r.couplingTravelMm; d["couplingWake"] = r.couplingWake; d["couplingMs"] = r.couplingMs;
                d["holds"] = reactions(r.holds); d["loads"] = reactions(r.loads); d["dirichlet"] = reactions(r.dirichlet);
                d["contactForces"] = r.contactForces; d["activeContacts"] = r.activeContacts;
                d["pressureNodes"] = r.pressureNodes;
                d["levels"] = r.levels; d["historyUsed"] = r.historyUsed; d["initialResidual"] = r.initialResidual;
                py::dict ms;
                ms["topology"] = r.topologyMs; ms["setup"] = r.setupMs; ms["project"] = r.projectMs; ms["cg"] = r.cgMs;
                ms["step"] = r.stepMs; ms["fringe"] = r.fringeMs;
                ms["prepare"] = r.prepareMs; ms["wait"] = r.waitMs;
                d["ms"] = ms;
                d["unconvergedTicks"] = s.unconverged_ticks(region_of(s, region));
                d["fallback"] = r.fallback;
                d["fallbackTicks"] = s.fallback_ticks(region_of(s, region));
                d["rejectedSettles"] = s.rejected_settles(region_of(s, region));
                return d;
            }, py::arg("region"))
            .def("exposure", [region_of](const Soft& s, py::handle region) {
                const auto& e = s.exposure(region_of(s, region));
                py::dict dose;
                for (const auto& [cell, value] : e.doseStrainSeconds) dose[py::int_(cell)] = value;
                py::dict d;
                d["peakTensile"] = e.peakTensile; d["peakCompressive"] = e.peakCompressive; d["peakShear"] = e.peakShear;
                d["doseStrainSeconds"] = dose; d["contused"] = e.contused;
                return d;
            }, py::arg("region"))
            .def("nodes", [region_of, points_array](const Soft& s, py::handle region) {
                std::vector<std::int64_t> lattice;
                std::vector<Vec3> rest, u, v;
                s.nodes(region_of(s, region), &lattice, &rest, &u, &v);
                py::dict d;
                d["lattice"] = as_array(lattice); d["rest"] = points_array(rest); d["u"] = points_array(u); d["v"] = points_array(v);
                return d;
            }, py::arg("region"))
            .def("pieces", [region_of](const Soft& s, py::handle region) {
                const auto rows = s.pieces(region_of(s, region));
                const auto n = static_cast<py::ssize_t>(rows.size());
                py::array_t<std::int64_t> gid(n), anchor(n), samples(n);
                py::array_t<std::int32_t> nodes({n, py::ssize_t(8)});
                py::array_t<double> stiffness(n), mu(n), kappa(n);
                for (std::size_t i = 0; i < rows.size(); ++i) {
                    gid.mutable_data()[i] = rows[i].gid; anchor.mutable_data()[i] = rows[i].anchor;
                    samples.mutable_data()[i] = rows[i].samples; stiffness.mutable_data()[i] = rows[i].stiffness;
                    mu.mutable_data()[i] = rows[i].mu; kappa.mutable_data()[i] = rows[i].kappa;
                    for (int c = 0; c < 8; ++c) nodes.mutable_data()[8 * i + static_cast<std::size_t>(c)] = rows[i].nodes[static_cast<std::size_t>(c)];
                }
                py::dict d;
                d["gid"] = gid; d["anchor"] = anchor; d["samples"] = samples; d["stiffness"] = stiffness;
                d["mu"] = mu; d["kappa"] = kappa; d["nodes"] = nodes;
                return d;
            }, py::arg("region"))
            .def("supports", [region_of](const Soft& s, py::handle region) {
                std::vector<double> robin;
                std::vector<hex8::M3> slide;
                s.supports(region_of(s, region), &robin, &slide);
                py::array_t<double> r(static_cast<py::ssize_t>(robin.size()));
                std::copy(robin.begin(), robin.end(), r.mutable_data());
                py::array_t<double> m({static_cast<py::ssize_t>(slide.size()), py::ssize_t(3), py::ssize_t(3)});
                for (std::size_t i = 0; i < slide.size(); ++i) std::copy(slide[i].begin(), slide[i].end(), m.mutable_data() + 9 * i);
                py::dict d;
                d["robin"] = r;
                d["sliding"] = m;
                return d;
            }, py::arg("region"));

        auto world_class = py::reinterpret_borrow<py::class_<World>>(m.attr("World"));
        world_class.def_property_readonly("soft", [](World& w) { return w.find<Soft>(); },
                                          py::return_value_policy::reference_internal);

        // P2c: resident material attachments and their last load, including the breaking tick.
        py::class_<Grasp>(m, "Grasp")
            .def_property_readonly("clamp_count", [](const Grasp& g){ return g.clamps().size(); })
            .def_property_readonly("grip_revision", &Grasp::grip_revision)
            .def("set_grip_revision", &Grasp::set_grip_revision)
            .def("hand", [vec_tuple](const Grasp& a, const std::string& slot) {
                const auto& g = a.hand(parse_slot(slot));
                py::dict d;
                d["holding"] = g.holding(); d["kind"] = g.kind; d["instrument"] = g.instrument;
                d["material"] = g.material; d["body"] = g.body; d["reason"] = g.reason;
                d["reactionN"] = vec_tuple(g.reaction); d["samples"] = g.points.size();
                d["thicknessMm"] = g.thickness; d["stiffnessNPerMm"] = g.stiffness;
                d["clampN"] = g.clamp; d["friction"] = g.friction; d["tangentialN"] = g.tangential;
                d["demandN"] = vec_tuple(g.demand); d["momentNmm"] = vec_tuple(g.moment); d["lagMm"] = g.lag; d["bearsN"] = g.bears; d["slidMm"] = g.slid;
                d["vacuumLimitN"] = g.vacuumLimit; d["leakFraction"] = g.leak;
                d["flatPunchNPerMm"] = g.punch;
                d["flatPunchRatio"] = g.punch > 0. ? g.stiffness/g.punch : 0.;
                d["tensileStrain"] = g.strain; d["tearStrain"] = g.tearLimit;
                if (!g.layers.empty()) {
                    py::list layers;
                    for (const auto& l : g.layers) {
                        py::dict x;
                        x["body"] = l.body; x["material"] = l.material; x["clampN"] = l.share*g.clamp; x["friction"] = l.friction;
                        x["stiffnessNPerMm"] = l.stiffness; x["tangentialN"] = l.tangential;
                        x["reactionN"] = vec_tuple(l.reaction); x["demandN"] = vec_tuple(l.demand);
                        layers.append(x);
                    }
                    d["layers"] = layers;
                }
                if (const auto* p = a.attached(parse_slot(slot))) {
                    d["holding"] = true; d["kind"] = "placed"; d["instrument"] = p->instrument;
                    d["reactionN"] = vec_tuple(p->reaction); d["placedId"] = p->id;
                }
                return d;
            })
            .def("placed", [](const Grasp& a) {
                py::list out;
                for (const auto& p : a.placed()) out.append(placed_dict(p));
                return out;
            })
            .def_property_readonly("extracted", &Grasp::extracted)
            .def_property_readonly("tears", &Grasp::tears);
        world_class.def_property_readonly("grasp", [](World& w) { return w.find<Grasp>(); },
                                          py::return_value_policy::reference_internal);
        world_class.def("stays", [vec_tuple](const World& w) {
            py::list out;
            if (const auto* stay = w.find<Stay>()) for (const auto& l : stay->lines()) {
                py::dict d;
                d["id"] = l.id; d["instrument"] = l.instrument; d["placedId"] = l.arm;
                d["hand"] = l.arm ? py::none().cast<py::object>() : py::str(slot_name(l.hand)).cast<py::object>();
                d["bite"] = vec_tuple(l.at); d["end"] = vec_tuple(l.end); d["points"] = l.points.size();
                d["holdsN"] = std::accumulate(l.holds.begin(), l.holds.end(), 0.);
                d["tensionN"] = l.tension; d["forceN"] = vec_tuple(l.force); d["slackMm"] = l.slack;
                out.append(d);
            }
            return out;
        });

        // --- unit P2a: contact between tools and anatomy, and the hand as a force-limited driver ---
        py::class_<Contact>(m, "Contact")
            .def("parameters", [vec_tuple](const Contact& c) {
                const auto& p = c.parameters();
                py::dict d;
                d["stiffToleranceMm"] = p.stiffToleranceMm; d["rowMarginMm"] = p.rowMarginMm;
                d["searchMarginMm"] = p.searchMarginMm; d["penaltyCoefficient"] = p.penaltyCoefficient;
                d["lawRevision"] = p.lawRevision;
                if (p.lawRevision == 4) d["surfaceRevision"] = p.surfaceRevision;
                d["rowBudget"] = p.rowBudget; d["autoRegion"] = p.autoRegion;
                d["regionHalfMm"] = vec_tuple(p.regionHalfMm); d["recentreMm"] = p.recentreMm;
                d["planeToleranceMm"] = p.planeToleranceMm;
                if (c.version() >= 8) {
                    d["recoveryMmPerS"] = p.recoveryMmPerS;
                    d["projectionRevision"] = p.projectionRevision;
                }
                return d;
            })
            .def_property_readonly("moved_body_revision", &Contact::moved_body_revision)
            .def("set_moved_bodies", [](Contact& c, py::array_t<double, py::array::c_style | py::array::forcecast> centres,
                                        py::array_t<std::int64_t, py::array::c_style | py::array::forcecast> cells, std::uint32_t revision) {
                if (centres.ndim() != 2 || centres.shape(1) != 3 || centres.shape(0) != cells.size())
                    throw py::value_error("PHYSICS_CONTACT_INVALID: one posed centre per cell");
                std::vector<Contact::MovedCell> moved;
                for (py::ssize_t i = 0; i < cells.size(); ++i)
                    moved.push_back({{centres.at(i, 0), centres.at(i, 1), centres.at(i, 2)}, cells.data()[i]});
                c.set_moved_bodies(std::move(moved), revision);
            }, py::arg("centres"), py::arg("cells"), py::arg("revision") = 3)
            // Replay diagnostics. Return just the surface correction used by Cutting::gather,
            // independent of any displacement of the soft region that contains a sample.
            .def("surface_shifts", [](const Contact& c, const MaterialGrid& grid, const std::vector<std::int64_t>& ids) {
                const auto* surface = c.bone(grid);
                py::array_t<double> out({static_cast<py::ssize_t>(ids.size()), py::ssize_t(3)});
                auto v = out.mutable_unchecked<2>();
                for (std::size_t i = 0; i < ids.size(); ++i) {
                    const auto id = ids[i];
                    if (id < 0 || id / GRID_SAMPLES >= grid.cell_count()) throw py::value_error("invalid sample id");
                    const Vec3 d = surface ? surface->shift(grid, id / GRID_SAMPLES, id % GRID_SAMPLES) : Vec3{};
                    v(i, 0) = d.x; v(i, 1) = d.y; v(i, 2) = d.z;
                }
                return out;
            }, py::arg("grid"), py::arg("ids"))
            // The moved bodies' retained samples within ``reach`` of the segment (points, source cells), for the Python queries.
            .def("moved_samples", [](const Contact& c, const MaterialGrid& grid, std::array<double, 3> a, std::array<double, 3> b, double reach) {
                std::vector<double> points;
                std::vector<std::int64_t> cells;
                const ToolSolid solid{false, {a[0], a[1], a[2]}, {b[0], b[1], b[2]}, reach, 0.};
                for (const auto& m : c.moved_near({{solid.a, solid.b}}, {reach}))
                    for (std::uint64_t rest = grid.mask(m.cell); rest; rest &= rest - 1) {
                        const Vec3 p = grid.posed_sample(m.cell, __builtin_ctzll(rest), m.centre);
                        if (clearance(solid, p, nullptr) > 0.) continue;
                        points.insert(points.end(), {p.x, p.y, p.z});
                        cells.push_back(m.cell);
                    }
                const auto n = static_cast<py::ssize_t>(cells.size());
                return py::make_tuple(py::array_t<double>({n, py::ssize_t(3)}, points.data()), as_array(cells));
            }, py::arg("grid"), py::arg("a"), py::arg("b"), py::arg("reach"))
            .def("set_parameters", [vec_of](Contact& c, py::dict d) {
                auto p = c.parameters();
                for (auto item : d) {
                    const auto key = item.first.cast<std::string>();
                    if (key == "stiffToleranceMm") p.stiffToleranceMm = item.second.cast<double>();
                    else if (key == "rowMarginMm") p.rowMarginMm = item.second.cast<double>();
                    else if (key == "searchMarginMm") p.searchMarginMm = item.second.cast<double>();
                    else if (key == "penaltyCoefficient") p.penaltyCoefficient = item.second.cast<double>();
                    else if (key == "lawRevision") p.lawRevision = item.second.cast<std::uint32_t>();
                    else if (key == "surfaceRevision" && item.second.cast<std::uint32_t>() == p.surfaceRevision) continue;
                    else if (key == "rowBudget") p.rowBudget = item.second.cast<std::int64_t>();
                    else if (key == "autoRegion") p.autoRegion = item.second.cast<bool>();
                    else if (key == "regionHalfMm") p.regionHalfMm = vec_of(item.second, "region half widths");
                    else if (key == "recentreMm") p.recentreMm = item.second.cast<double>();
                    else if (key == "projectionRevision") p.projectionRevision = item.second.cast<std::uint32_t>();
                    else if (key == "recoveryMmPerS") p.recoveryMmPerS = item.second.cast<double>();
                    else if (key == "planeToleranceMm") p.planeToleranceMm = item.second.cast<double>();
                    else throw py::value_error("PHYSICS_CONTACT_INVALID: unknown parameter " + key);
                }
                if ((c.parameters().lawRevision == 4) != (p.lawRevision == 4))
                    throw py::value_error("use World.set_contact_revision to change the mesh contact law");
                c.set_parameters(p);
            })
            .def("tissue_solids", [](const Contact& c, const std::string& slot) {
                const auto& tissue = c.hand(parse_slot(slot)).stop.tissue;
                return py::make_tuple(tissue[0].solid, tissue[1].solid);
            }, py::arg("slot"), "Last stiff tissue probe's solid indices at tip and shaft, -1 if absent.")
            .def("hand", [vec_tuple](const Contact& c, const std::string& slot) {
                const auto& h = c.hand(parse_slot(slot));
                py::dict d;
                d["tracking"] = h.tracking;
                d["instrument"] = h.instrument;
                d["position"] = vec_tuple(h.actual.position);
                d["quaternion"] = py::make_tuple(h.actual.quaternion.x, h.actual.quaternion.y, h.actual.quaternion.z,
                                                 h.actual.quaternion.w);
                d["forceN"] = vec_tuple(h.force);
                d["torqueNmm"] = vec_tuple(h.torque);
                d["rigidReactionN"] = vec_tuple(h.rigidReaction);
                d["softForceN"] = vec_tuple(h.softForce);
                d["softTorqueNmm"] = vec_tuple(h.softTorque);
                d["offsetMm"] = vec_tuple(h.offset);
                d["offsetRad"] = h.offsetAngle;
                d["stiffnessEstimateNPerMm"] = h.stiffnessEstimate;
                d["contact"] = h.contact; d["limited"] = h.limited; d["stiff"] = h.stiff; d["soft"] = h.soft;
                d["tool"] = h.tool;
                d["classes"] = h.classes;
                d["deepestStiffMm"] = h.deepestStiffMm;
                d["apertureForceN"] = h.apertureForceN;
                d["rows"] = h.rows; d["mergedRows"] = h.mergedRows; d["budgetHit"] = h.budgetHit;
                d["movedMm"] = h.movedMm;
                d["softCandidates"] = h.candidates;
                return d;
            }, py::arg("slot"))
            .def("timing", [](const Contact& c) {
                const auto& t = c.timing();
                py::dict d;
                d["ms"] = t.ms; d["stiffMs"] = t.stiffMs; d["softMs"] = t.softMs; d["reactionMs"] = t.reactionMs;
                d["followMs"] = t.followMs; d["syncMs"] = t.syncMs; d["reusedRows"] = t.reusedRows;
                d["stiffSamples"] = t.stiffSamples; d["substeps"] = t.substeps; d["softCandidates"] = t.softCandidates;
                d["regionDeclares"] = t.regionDeclares;
                d["planes"] = c.plane_count();
                return d;
            })
            .def("row_origins", [](const Contact& c, int region) {
                std::vector<std::array<std::int64_t,5>> out;
                for (const auto& r : c.row_sources(region))
                    out.push_back({r.slot,static_cast<std::int64_t>(r.placedId),r.cell,r.sub,r.interior});
                return out;
            }, py::arg("region") = 0)
            .def("row_sources", [](const Contact& c, int region) {
                const auto& rows = c.row_sources(region);
                py::array_t<double> world({py::ssize_t(rows.size()), py::ssize_t(3)});
                py::array_t<double> normal({py::ssize_t(rows.size()), py::ssize_t(3)});
                py::array_t<std::int64_t> cells(py::ssize_t(rows.size())), slots(py::ssize_t(rows.size()));
                for (std::size_t i = 0; i < rows.size(); ++i) {
                    const auto& r = rows[i];
                    double* w = world.mutable_data() + 3 * i;
                    w[0] = r.world.x; w[1] = r.world.y; w[2] = r.world.z;
                    double* n = normal.mutable_data() + 3 * i;
                    n[0] = r.normal.x; n[1] = r.normal.y; n[2] = r.normal.z;
                    cells.mutable_data()[i] = r.cell;
                    slots.mutable_data()[i] = r.slot;
                }
                py::dict d;
                d["world"] = world; d["normal"] = normal; d["cell"] = cells; d["slot"] = slots;
                return d;
            }, py::arg("region") = 0);
        world_class.def("soft_penetration_mm", [](const World& w) {
            const auto* soft = w.find<Soft>();
            if (!soft) throw py::value_error("no soft family");
            return soft->tool_penetration(w);
        });
        // Independent diagnostic, outside the tick. Time the actual thermal writer
        // against an empty publication without disturbing the stream's state.
        world_class.def("time_temperature_publication", [](const World& w) {
            const auto* cutting = w.find<Cutting>();
            if (!cutting) throw py::value_error("no cutting family");
            Publication scratch;
            const auto& thermal = cutting->thermal();
            const auto start = std::chrono::steady_clock::now();
            thermal.publish(w.scene(), scratch, w.clock().ticks);
            const auto ms = std::chrono::duration<double, std::milli>(std::chrono::steady_clock::now() - start);
            return py::make_tuple(thermal.cells.size(), ms.count());
        });
        // Change both archive declarations together, also on a restored zero-tick recording.
        world_class.def("set_solver_revision", [](World& w, std::uint32_t revision) {
            auto* soft = w.find<Soft>();
            if (!soft) throw py::value_error("no soft family");
            auto p = soft->parameters();
            p.solverRevision = revision;
            soft->set_parameters(p);
            if (auto* contact = w.find<Contact>()) contact->factor_solver(revision == 3);
        });
        world_class.def("set_contact_revision", [](World& w, std::uint32_t revision, std::uint32_t surface) {
            auto* contact = w.find<Contact>();
            auto* soft = w.find<Soft>();
            if (!contact) throw py::value_error("no contact family");
            auto p = contact->parameters();
            p.lawRevision = revision;
            p.surfaceRevision = surface;
            contact->set_parameters(p);
            if (soft) {
                auto q = soft->parameters();
                q.contactRevision = revision == 4 ? 4 : 1;
                soft->set_parameters(q);
            }
        }, py::arg("revision"), py::arg("surface") = 1);
        world_class.def_property_readonly("contact", [](World& w) { return w.find<Contact>(); },
                                          py::return_value_policy::reference_internal);
        // Unit P2b: the cutting family (cutting.hpp).
        py::class_<Cutting>(m, "Cutting")
            .def("hand", [](const Cutting& c, const std::string& slot) {
                const auto& h = c.hand(parse_slot(slot));
                py::dict d;
                d["law"] = h.law.empty() ? py::object(py::none()) : py::object(py::str(h.law));
                d["reason"] = h.reason.empty() ? py::object(py::none()) : py::object(py::str(h.reason));
                d["removedSubSamples"] = h.removedSubSamples;
                d["emptiedCells"] = h.emptiedCells;
                d["edgeLengthMm"] = h.edgeLengthMm;
                d["lineLoadNPerMm"] = h.lineLoadNPerMm;
                d["requiredNPerMm"] = h.requiredNPerMm;
                d["advanceMm"] = h.advanceMm;
                d["areaMm2"] = h.areaMm2;
                d["workNmm"] = h.workNmm;
                const auto& s = h.rotary;
                d["thrustN"] = s.thrust; d["torqueNmm"] = s.torque;
                d["feedMmPerSecond"] = s.feed; d["chipMm"] = s.chip;
                d["engagementMm2"] = s.area; d["rotaryWorkJ"] = s.workJ;
                d["spindleJ"] = s.spindleJ; d["handJ"] = s.handJ;
                d["breakN"] = s.breakN; d["fractured"] = s.fractured;
                d["wedgeMm"] = h.wedgeMm;
                d["edgeForceN"] = std::vector<double>{h.edgeForce.x, h.edgeForce.y, h.edgeForce.z};
                d["areaTotalMm2"] = h.areaTotalMm2;
                d["workTotalNmm"] = h.workTotalNmm;
                d["jawAperture"] = h.jawAperture;
                d["capacityCarryMm3"] = h.capacityCarryMm3;
                d["aspirationCarryMm3"] = h.aspirationCarryMm3;
                return d;
            }, py::arg("slot"))
            .def("material", [](const Cutting& c, int label) {
                if (label < 0 || label > 65535) throw py::value_error("PHYSICS_CUTTING_INVALID: label");
                const auto& m = c.material(static_cast<std::uint16_t>(label));
                py::dict d;
                d["cuttingToughnessNPerMm"] = m.toughness; d["wedgeResistanceMPa"] = m.wedgeMPa;
                d["punctureStrengthMPa"] = m.punctureMPa; d["fragmentationRelativeRate"] = m.fragmentation;
                d["fragmentationKind"] = m.kind; d["edgeCuttable"] = m.edgeCuttable; d["punctures"] = m.punctures;
                d["vesselWall"] = m.vessel;
                return d;
            })
            .def("heat", [](const Cutting& c) {
                const auto& t = c.thermal();
                double stored = 0.;
                for (const auto& [cell, row] : t.cells) stored += row.joules;
                py::dict d;
                d["workJ"] = t.work; d["chipsJ"] = t.chips; d["cooledJ"] = t.cooled;
                d["conductedOutJ"] = t.outflow; d["storedJ"] = stored; d["peakC"] = t.peak;
                d["peakDegreeSeconds"] = t.peakDose; d["peakSeconds47"] = t.peakSeconds47;
                return d;
            })
            .def("ledger", [](const Cutting& c) {
                py::dict d, lac, label, flag, kind;
                for (const auto& [cell, cause] : c.lacerated()) lac[py::int_(cell)] = cause;
                for (const auto& [l, n] : c.removed_by_label()) label[py::int_(l)] = n;
                for (unsigned f = 0; f < 7; ++f) flag[py::str(flag_name(static_cast<ToolFlag>(f)))] = c.removed_by_flag()[f];
                for (const auto& [k, n] : c.removed_by_kind()) kind[py::int_(k)] = n;
                d["lacerated"] = lac;
                d["vesselCut"] = c.vessel_cut();
                d["removedByLabel"] = label;
                d["removedByFlag"] = flag;
                d["removedByKind"] = kind;
                return d;
            })
            .def("timing", [](const Cutting& c) {
                const auto& t = c.timing();
                py::dict d;
                d["ms"] = t.ms; d["edgeMs"] = t.edgeMs; d["fragmentationMs"] = t.fragmentationMs;
                d["failureMs"] = t.failureMs; d["candidates"] = t.candidates;
                d["heatMs"] = t.heatMs;
                return d;
            });
        world_class.def("external_cut", [](World& w, py::object cells, py::object bits, std::uint32_t cause) {
            auto c = py::array_t<std::int64_t, py::array::c_style | py::array::forcecast>::ensure(cells);
            auto b = py::array_t<std::uint64_t, py::array::c_style | py::array::forcecast>::ensure(bits);
            if (!c || !b || c.size() != b.size()) throw py::value_error("PHYSICS_CUTTING_INVALID: cut");
            std::vector<CellBits> edits;
            for (py::ssize_t i = 0; i < c.size(); ++i) edits.push_back({c.data()[i], b.data()[i]});
            w.find<Cutting>()->cut(w, edits, cause);
        }, py::arg("cells"), py::arg("bits"), py::arg("cause") = CAUSE_EDGE);
        world_class.def("heat_pulse", [](World& w, std::int64_t cell, double joules) {
            const auto* grid = w.find<MaterialGrid>();
            if (!grid || !grid->valid(cell) || !grid->mask(cell) || !std::isfinite(joules) || !(joules > 0.))
                throw py::value_error("PHYSICS_THERMAL_INVALID: pulse");
            w.find<Cutting>()->thermal().pulse(cell, joules);
        });
        world_class.def_property_readonly("cutting", [](World& w) { return w.find<Cutting>(); },
                                          py::return_value_policy::reference_internal);
        // Unit P5a: the wet field (fluid.hpp).
        auto quanta_dict = [](const Quanta& q, double mm3) {
            py::dict d;
            d["blood"] = double(q[BLOOD]) * mm3;
            d["irrigant"] = double(q[IRRIGANT]) * mm3;
            d["csf"] = double(q[CSF]) * mm3;
            return d;
        };
        auto box_of = [](py::handle h) {
            const auto b = h.cast<std::array<std::int64_t, 6>>();
            return b;
        };
        auto species_of = [](const std::string& name) {
            if (name == "blood") return BLOOD;
            if (name == "irrigant") return IRRIGANT;
            if (name == "csf") return CSF;
            throw py::value_error("PHYSICS_FLUID_INVALID: species " + name);
        };
        py::class_<Fluid>(m, "Fluid")
            .def("declare", [box_of](Fluid& f, py::handle box) { f.declare(box_of(box)); }, py::arg("box"))
            .def("region", [](Fluid& f, const World& w) { return f.region(w); })
            .def("add", [species_of](Fluid& f, World& w, py::object cells, py::object mm3, const std::string& species) {
                auto c = py::array_t<std::int64_t, py::array::c_style | py::array::forcecast>::ensure(cells);
                auto v = py::array_t<double, py::array::c_style | py::array::forcecast>::ensure(mm3);
                if (!c || !v || c.size() != v.size()) throw py::value_error("PHYSICS_FLUID_INVALID: add");
                std::vector<std::int64_t> cv(c.data(), c.data() + c.size()), q(static_cast<std::size_t>(c.size()));
                for (py::ssize_t i = 0; i < v.size(); ++i)
                    q[static_cast<std::size_t>(i)] = static_cast<std::int64_t>(std::llround(v.data()[i] / f.quantum_mm3()));
                return double(f.add(w, cv, q, species_of(species))) * f.quantum_mm3();
            }, py::arg("world"), py::arg("cells"), py::arg("mm3"), py::arg("species") = "irrigant")
            .def("fill_below", [box_of, species_of](Fluid& f, World& w, py::handle box, double level, const std::string& species) {
                return double(f.fill_below(w, box_of(box), level, species_of(species))) * f.quantum_mm3();
            }, py::arg("world"), py::arg("box"), py::arg("level"), py::arg("species") = "csf")
            .def("withdraw", [](Fluid& f, World& w, std::array<double, 3> p, double radius, double mm3, bool spill) {
                return f.withdraw(w, {p[0], p[1], p[2]}, radius, mm3, spill);
            }, py::arg("world"), py::arg("point"), py::arg("radius"), py::arg("mm3"), py::arg("spill") = false)
            .def("set_vessel_pressure", [](Fluid& f, std::int32_t segment, py::object mmhg) {
                f.set_vessel_pressure_override(segment, mmhg.is_none() ? std::nan("") : mmhg.cast<double>() * MMHG_PA);
            }, py::arg("segment"), py::arg("mmHg"))
            .def("add_damage", [](Fluid& f, std::vector<std::int64_t> cells, double omega) { f.add_damage(cells, omega); })
            .def("set_substeps", &Fluid::set_substeps)
            .def("set_refinement", &Fluid::set_refinement)
            .def("min_quanta", &Fluid::min_quanta)
            .def_property_readonly("quantum_mm3", &Fluid::quantum_mm3)
            .def("liquid", [](const Fluid& f) {
                const auto n = static_cast<py::ssize_t>(f.liquid().size());
                py::array_t<std::int64_t> cells(n);
                py::array_t<double> mm3({n, static_cast<py::ssize_t>(SPECIES)});
                py::ssize_t i = 0;
                for (const auto& [cell, q] : f.liquid()) {
                    cells.mutable_data()[i] = cell;
                    for (int s = 0; s < SPECIES; ++s) mm3.mutable_data()[i * SPECIES + s] = double(q[s]) * f.quantum_mm3();
                    ++i;
                }
                return py::make_tuple(cells, mm3);
            })
            .def("quanta", [](const Fluid& f) {
                py::dict d;
                for (const auto& [cell, q] : f.liquid()) d[py::int_(cell)] = py::make_tuple(q[0], q[1], q[2]);
                return d;
            })
            .def("ledger", [quanta_dict](const Fluid& f) {
                const auto& l = f.ledger();
                const double q = f.quantum_mm3();
                py::dict d;
                d["declared"] = quanta_dict(l.declared, q);
                d["irrigated"] = quanta_dict(l.irrigated, q);
                d["bled"] = quanta_dict(l.bled, q);
                d["aspirated"] = quanta_dict(l.aspirated, q);
                d["spilled"] = quanta_dict(l.spilled, q);
                d["held"] = quanta_dict(f.held(), q);
                std::int64_t residual = 0, added = 0, aspirated = 0, spilled = 0, held = 0;
                const auto add = l.added(), h = f.held();
                for (int s = 0; s < SPECIES; ++s) {
                    residual += h[s] - (add[s] - l.aspirated[s] - l.spilled[s]);
                    added += add[s]; aspirated += l.aspirated[s]; spilled += l.spilled[s]; held += h[s];
                }
                d["residualQuanta"] = residual;
                d["addedQuanta"] = added; d["aspiratedQuanta"] = aspirated; d["spilledQuanta"] = spilled;
                d["heldQuanta"] = held;
                d["addedMm3"] = double(added) * q; d["aspiratedMm3"] = double(aspirated) * q;
                d["spilledMm3"] = double(spilled) * q; d["heldMm3"] = double(held) * q;
                d["electricalJ"] = f.electrical_joules();
                return d;
            })
            .def("capacity", [](const Fluid& f, const World& w, std::int64_t cell) {
                return double(f.capacity(w, cell)) * f.quantum_mm3();
            })
            .def("head", [](const Fluid& f, const World& w, std::int64_t cell) { return f.head(w, cell); })
            .def("segments", [](const Fluid& f) {
                py::list out;
                for (const auto& s : f.segments()) {
                    py::dict d;
                    d["id"] = s.id; d["kind"] = s.kind; d["calibreMm"] = s.calibreMm; d["lengthMm"] = s.lengthMm;
                    out.append(d);
                }
                return out;
            })
            .def("wounds", [](const Fluid& f) {
                py::list out;
                for (const auto& w : f.wounds()) {
                    py::dict d;
                    d["id"] = w.id; d["segment"] = w.segment; d["cells"] = w.cells;
                    d["rest"] = std::vector<double>{w.rest.x, w.rest.y, w.rest.z};
                    d["position"] = std::vector<double>{w.position.x, w.position.y, w.position.z};
                    d["openingMm2"] = w.openingMm2;
                    d["outflowMm3"] = double(w.outflowQuanta) * f.quantum_mm3();
                    d["outflowQuanta"] = w.outflowQuanta;
                    d["flowMm3PerS"] = w.flowMm3PerS;
                    d["vesselMmHg"] = w.vesselPa / MMHG_PA; d["backMmHg"] = w.backPa / MMHG_PA;
                    d["contactMmHg"] = w.contactPa / MMHG_PA; d["burstMmHg"] = w.burstPa / MMHG_PA;
                    d["sealed"] = w.sealed; d["sealShare"] = w.sealShare; d["burstShare"] = w.burstShare;
                    d["bursts"] = w.bursts; d["openedSeconds"] = w.openedSeconds;
                    d["flowLowMm3PerS"] = w.flowLowMm3PerS; d["flowHighMm3PerS"] = w.flowHighMm3PerS;
                    d["calibreUnknown"] = w.calibreUnknown;
                    out.append(d);
                }
                return out;
            })
            .def("damage", [](const Fluid& f) {
                py::dict d;
                for (const auto& [cell, omega] : f.damage()) d[py::int_(cell)] = omega;
                return d;
            })
            .def("hand", [](const Fluid& f, const std::string& slot) {
                const auto& h = f.hand(parse_slot(slot));
                py::dict d;
                d["aspiratedMm3"] = h.aspiratedMm3; d["irrigatedMm3"] = h.irrigatedMm3;
                d["suctionFlowMm3PerS"] = h.suctionFlowMm3PerS; d["submergedShare"] = h.submergedShare;
                d["vacuumPa"] = h.vacuumPa; d["electricalJ"] = h.electricalJ; d["electrodePowerW"] = h.electrodePowerW;
                d["electrodeCells"] = h.electrodeCells;
                return d;
            })
            .def("number", [](const Fluid& f, const std::string& key) { return f.number(key.c_str()); })
            .def("vessel_pressure_mmhg", [](const Fluid& f, const World& w, std::int32_t segment) {
                return f.vessel_pressure(w, segment, {}) / MMHG_PA;
            })
            .def("submerged_fraction", [](const Fluid& f, World& w, int region) { return f.submerged_fraction(w, region); })
            .def_property_readonly("at_rest", &Fluid::at_rest)
            .def("set_trace", &Fluid::set_trace)
            .def("set_steady_revision", &Fluid::set_steady_revision)
            .def("set_solve_revision", &Fluid::set_solve_revision)
            .def_property_readonly("solve_revision", &Fluid::solve_revision)
            .def_property_readonly("steady_revision", &Fluid::steady_revision)
            .def_property_readonly("steady_hold", &Fluid::steady_hold)
            .def_property_readonly("steady_ticks", &Fluid::steady_ticks)
            .def_property_readonly("steady_why", &Fluid::steady_why)
            .def_property_readonly("steady_wake", &Fluid::steady_wake)
            .def("step_trace", [](const Fluid& f) {
                py::list out;
                for (const auto& t : f.step_trace()) {
                    py::dict d;
                    d["substep"] = t.substep; d["nodes"] = t.nodes; d["coupled"] = t.coupled; d["saturated"] = t.saturated;
                    d["picards"] = t.picards; d["iterations"] = t.iterations; d["iterationsAllWarm"] = t.iterationsAllWarm;
                    d["faces"] = t.faces; d["activeFaces"] = t.activeFaces; d["nodesChanged"] = t.nodesChanged;
                    d["nodesSolutionMoved"] = t.nodesSolutionMoved; d["toleranceMmS"] = t.toleranceMmS;
                    d["initialResidual"] = t.initialResidual; d["initialResidualAllWarm"] = t.initialResidualAllWarm;
                    d["solutionMovedMax"] = t.solutionMovedMax; d["sourceQuanta"] = t.sourceQuanta;
                    d["movedQuanta"] = t.movedQuanta; d["spilledQuanta"] = t.spilledQuanta;
                    d["facesChanged"] = t.facesChanged; d["facesNew"] = t.facesNew; d["facesFlipped"] = t.facesFlipped;
                    d["saturationFlips"] = t.saturationFlips; d["volumeChanged"] = t.volumeChanged; d["kfRelMax"] = t.kfRelMax;
                    d["passIterations"] = std::vector<int>(t.passIterations, t.passIterations + 4);
                    d["passSwitched"] = std::vector<int>(t.passSwitched, t.passSwitched + 4);
                    d["passResidual"] = std::vector<double>(t.passResidual, t.passResidual + 4);
                    py::list worst;
                    for (const auto& w : t.worst) {
                        py::dict e;
                        e["cell"] = w.cell; e["saturated"] = w.saturated; e["vol"] = w.vol; e["cap"] = w.cap; e["phi0"] = w.phi0;
                        e["warm"] = w.warm; e["x"] = w.x; e["residual"] = w.residual; e["diag"] = w.diag; e["rhs"] = w.rhs;
                        worst.append(e);
                    }
                    d["worst"] = worst;
                    out.append(d);
                }
                return out;
            })
            .def("timing", [](const Fluid& f) {
                const auto& t = f.timing();
                py::dict d;
                d["ms"] = t.ms; d["solveMs"] = t.solveMs; d["limiterMs"] = t.limiterMs; d["sourcesMs"] = t.sourcesMs;
                d["nodes"] = t.nodes; d["substeps"] = t.substeps; d["iterations"] = t.iterations;
                d["movedQuanta"] = t.movedQuanta; d["skipped"] = t.skipped; d["steady"] = t.steady;
                d["limiterPasses"] = t.limiterPasses; d["assemblyMs"] = t.assemblyMs; d["wet"] = t.wet;
                d["coupled"] = t.coupled; d["fallSweeps"] = t.fallSweeps; d["fallQuanta"] = t.fallQuanta;
                d["fallMs"] = t.fallMs; d["deformMs"] = t.deformMs; d["coupleMs"] = t.coupleMs;
                d["supplyVisits"] = t.supplyVisits;
                d["openWoundsMs"] = t.openWoundsMs; d["coagulationMs"] = t.coagulationMs; d["positionsMs"] = t.positionsMs;
                d["factorMs"] = t.factorMs; d["cgMs"] = t.cgMs; d["graphMs"] = t.graphMs;
                d["displacementMs"] = t.displacementMs; d["publishMs"] = t.publishMs;
                return d;
            });
        world_class.def_property_readonly("fluid", [](World& w) { return w.find<Fluid>(); },
                                          py::return_value_policy::reference_internal);
        m.def("tool_solids", [](const Scene& scene, const std::string& instrument, py::dict pose, double aperture) {
            const auto* entry = scene.instrument(instrument);
            if (!entry) throw py::value_error("PHYSICS_CONTACT_INVALID: no instrument " + instrument);
            py::list out;
            for (const auto& s : tool_solids(entry->shape, tool_pose(pose), aperture)) {
                py::dict d;
                d["tube"] = s.tube;
                d["a"] = py::make_tuple(s.a.x, s.a.y, s.a.z);
                d["b"] = py::make_tuple(s.b.x, s.b.y, s.b.z);
                d["radius"] = s.radius;
                d["inner"] = s.inner;
                out.append(d);
            }
            return out;
        }, py::arg("scene"), py::arg("instrument"), py::arg("pose"), py::arg("aperture") = 0.);

        // The Hex8 kernel (hex8.hpp) on one element, for the parity tests against the Python reference.
        using Array = py::array_t<double, py::array::c_style | py::array::forcecast>;
        const auto m3_of = [](const Array& a) {
            if (a.size() != 9) throw py::value_error("PHYSICS_SOFT_INVALID: a 3x3 matrix");
            hex8::M3 out{};
            std::copy(a.data(), a.data() + 9, out.begin());
            return out;
        };
        const auto m3_array = [](const hex8::M3& v) {
            py::array_t<double> a({py::ssize_t(3), py::ssize_t(3)});
            std::copy(v.begin(), v.end(), a.mutable_data());
            return a;
        };
        const auto corners_of = [](const Array& a, const char* what) {
            if (a.size() != 24) throw py::value_error(std::string("PHYSICS_SOFT_INVALID: (8, 3) ") + what);
            std::array<double, 24> out{};
            std::copy(a.data(), a.data() + 24, out.begin());
            return out;
        };
        const auto corners_array = [](const double* v) {
            py::array_t<double> a({py::ssize_t(8), py::ssize_t(3)});
            std::copy(v, v + 24, a.mutable_data());
            return a;
        };
        m.def("hex8_reference", [m3_of](Array edges) {
            const auto ref = hex8::make_reference(m3_of(edges));
            py::array_t<double> kdev({py::ssize_t(24), py::ssize_t(24)}), kvol({py::ssize_t(24), py::ssize_t(24)});
            std::copy(ref.kdev.begin(), ref.kdev.end(), kdev.mutable_data());
            for (int i = 0; i < 24; ++i)
                for (int j = 0; j < 24; ++j)
                    kvol.mutable_data()[24 * i + j] = ref.volume * ref.div[static_cast<std::size_t>(i)] * ref.div[static_cast<std::size_t>(j)];
            py::dict d;
            d["kdev"] = kdev; d["kvol"] = kvol; d["volume"] = ref.volume;
            py::array_t<double> div({py::ssize_t(8), py::ssize_t(3)}), rest({py::ssize_t(8), py::ssize_t(3)});
            std::copy(ref.div.begin(), ref.div.end(), div.mutable_data());
            std::copy(ref.rest.begin(), ref.rest.end(), rest.mutable_data());
            d["centre"] = div; d["rest"] = rest;
            return d;
        }, py::arg("edges"));
        m.def("hex8_ogden", [m3_of, corners_of, corners_array](Array edges, Array u, double mu, double alpha,
                                                                  double bulk, Array history) {
            hex8::StressField memory{}, stress;
            if (history.size() != 72 || !std::isfinite(alpha) || alpha == 0.) throw py::value_error("invalid Ogden input");
            for (int q = 0; q < 8; ++q) std::copy_n(history.data() + 9*q, 9, memory[q].begin());
            double force[24];
            hex8::Tangent k;
            if (!hex8::ogden(hex8::make_reference(m3_of(edges)), corners_of(u, "u").data(), mu, alpha,
                             bulk, memory, stress, force, &k)) throw py::value_error("invalid deformation");
            py::array_t<double> tangent({py::ssize_t(24), py::ssize_t(24)});
            std::copy(k.begin(), k.end(), tangent.mutable_data());
            return py::make_tuple(corners_array(force), tangent);
        });
        m.def("hex8_polar", [m3_of, m3_array](Array f) { return m3_array(hex8::polar(m3_of(f))); }, py::arg("f"));
        m.def("hex8_rotation", [m3_of, m3_array, corners_of](Array edges, Array u) {
            const auto ref = hex8::make_reference(m3_of(edges));
            const auto ul = corners_of(u, "u");
            return m3_array(hex8::rotation(ref, ul.data()));
        }, py::arg("edges"), py::arg("u"));
        m.def("hex8_apply", [m3_of, corners_of, corners_array](Array edges, Array rot, double mu, double kappa, Array x) {
            const auto ref = hex8::make_reference(m3_of(edges));
            const auto xl = corners_of(x, "x");
            double y[24];
            hex8::apply(ref, m3_of(rot), mu, kappa, xl.data(), y);
            return corners_array(y);
        }, py::arg("edges"), py::arg("rot"), py::arg("mu"), py::arg("kappa"), py::arg("x"));
        m.def("hex8_force", [m3_of, corners_of, corners_array](Array edges, Array rot, double mu_eff, double kappa, Array u,
                                                              std::vector<double> gamma, std::vector<double> mu_b, Array z) {
            const auto ref = hex8::make_reference(m3_of(edges));
            const auto ul = corners_of(u, "u");
            if (gamma.size() != mu_b.size() || static_cast<std::size_t>(z.size()) != 24 * gamma.size())
                throw py::value_error("PHYSICS_SOFT_INVALID: branches");
            double f[24];
            hex8::internal_force(ref, m3_of(rot), mu_eff, kappa, ul.data(), static_cast<int>(gamma.size()), gamma.data(),
                                 mu_b.data(), z.data(), f);
            return corners_array(f);
        }, py::arg("edges"), py::arg("rot"), py::arg("mu_eff"), py::arg("kappa"), py::arg("u"), py::arg("gamma"),
           py::arg("mu_b"), py::arg("z"));
        m.def("hex8_prony", [m3_of, corners_of](Array edges, Array rot, Array u, std::vector<double> gamma, Array z) {
            const auto ref = hex8::make_reference(m3_of(edges));
            const auto ul = corners_of(u, "u");
            if (static_cast<std::size_t>(z.size()) != 24 * gamma.size()) throw py::value_error("PHYSICS_SOFT_INVALID: branches");
            std::vector<double> out(z.data(), z.data() + z.size());
            hex8::prony_update(ref, m3_of(rot), ul.data(), static_cast<int>(gamma.size()), gamma.data(), out.data());
            py::array_t<double> a({static_cast<py::ssize_t>(gamma.size()), py::ssize_t(8), py::ssize_t(3)});
            std::copy(out.begin(), out.end(), a.mutable_data());
            return a;
        }, py::arg("edges"), py::arg("rot"), py::arg("u"), py::arg("gamma"), py::arg("z"));
        m.def("hex8_strain", [m3_of, m3_array, corners_of](Array edges, Array rot, Array u) {
            const auto ref = hex8::make_reference(m3_of(edges));
            const auto ul = corners_of(u, "u");
            return m3_array(hex8::strain(ref, m3_of(rot), ul.data()));
        }, py::arg("edges"), py::arg("rot"), py::arg("u"));
    }

    py::class_<Runner>(m, "Runner")
        .def(py::init([](const std::shared_ptr<Scene>& scene, py::object hands, double rate_hz, bool real_time,
                         py::object snapshot, bool measure_latency, bool prime, bool pose_lane, int input_admission) {
                 auto world = make_world(scene, hands, rate_hz);
                 if (!snapshot.is_none()) world->restore(snapshot.cast<std::string>());
                 py::gil_scoped_release release;
                 return std::make_unique<Runner>(std::move(world), real_time, measure_latency, prime, pose_lane, input_admission);
             }), py::arg("scene"), py::arg("hands") = py::none(), py::arg("rate_hz") = DEFAULT_RATE_HZ,
             py::arg("real_time") = true, py::arg("snapshot") = py::none(), py::arg("measure_latency") = false,
             py::arg("prime") = true, py::arg("pose_lane") = false, py::arg("input_admission") = 0)
        .def_property_readonly("prime_ms", &Runner::prime_ms)
        .def_property_readonly("body_soft_revision", &Runner::body_soft_revision)
        .def_property_readonly("contact_parameters", [](const Runner& r) {
            py::dict d;
            if (r.recovery_speed() >= 0.) {
                d["projectionRevision"] = r.projection_revision();
                d["movedBodyRevision"] = r.moved_body_revision();
                d["recoveryMmPerS"] = r.recovery_speed();
                d["recoveryRangeMmPerS"] = py::make_tuple(0., ContactParameters::maxRecoveryMmPerS);
                d["recoveryProvenance"] = "ASSUMED: research sensitivity range, hand unloading rate not measured";
            }
            return d;
        })
        .def_property_readonly("sheet_revision", &Runner::sheet_revision)
        .def_property_readonly("failure_revision", &Runner::failure_revision)
        .def("take_timings", &Runner::take_timings)
        .def_property_readonly("input_admission_revision", &Runner::input_admission_revision)
        .def("input_status", [](Runner& r, std::optional<double> wall) {
            const auto status = r.input_status(wall);
            return py::dict("behindTicks"_a=status.behindTicks, "blocked"_a=status.blocked,
                            "warnTicks"_a=InputAdmission::warnTicks, "refuseTicks"_a=InputAdmission::refuseTicks);
        }, py::arg("wall") = py::none())
        .def("post", [](Runner& r, py::handle command, std::optional<double> input_wall, bool unloading) {
            Command c = parse_command(command);
            py::gil_scoped_release release;
            return r.post(std::move(c), input_wall, unloading);
        }, py::arg("command"), py::arg("input_wall") = py::none(), py::arg("unloading") = false)
        .def("replay", [](Runner& r, const py::list& log) {
            std::vector<LoggedCommand> rows;
            for (const auto& row : log) {
                const auto t = py::cast<py::sequence>(row);
                rows.push_back({t[0].cast<std::uint64_t>(), t[1].cast<std::int64_t>(), parse_command(t[2])});
            }
            py::gil_scoped_release release;
            r.replay(std::move(rows));
        }, py::arg("log"))
        .def("step", &Runner::step, py::arg("n") = 1, py::call_guard<py::gil_scoped_release>())
        .def("stop", &Runner::stop, py::call_guard<py::gil_scoped_release>())
        .def("frame", [](const Runner& r) { return frame_dict(r.frame()); })
        .def("take_poses", [](Runner& r, std::uint64_t through) {
            py::list poses;
            for (const auto& pose : r.take_poses(through)) poses.append(frame_dict(pose));
            return poses;
        })
        .def("wait_sample", [](Runner& r, std::uint64_t after, double timeout_s) -> py::object {
            std::shared_ptr<const Frame> f;
            Publication rows;
            std::vector<FieldDelta> deltas;
            {
                py::gil_scoped_release release;
                f = r.wait_sample(after, timeout_s, rows);
                if (f) deltas = rows.take();
            }
            if (!f) return py::none();
            return py::make_tuple(frame_dict(f), deltas_list(deltas));
        }, py::arg("after_serial"), py::arg("timeout_s") = 1.)
        .def("take_fields", [](Runner& r) {
            std::vector<FieldDelta> deltas;
            {
                py::gil_scoped_release release;
                deltas = r.take_fields();
            }
            return deltas_list(deltas);
        })
        .def("wait_frame", [](const Runner& r, std::uint64_t after, double timeout_s) {
            std::shared_ptr<const Frame> f;
            {
                py::gil_scoped_release release;
                f = r.wait_frame(after, timeout_s);
            }
            return frame_dict(f);
        }, py::arg("after_revision"), py::arg("timeout_s") = 1.)
        .def("wait_serial", [](const Runner& r, std::uint64_t after, double timeout_s) {
            std::shared_ptr<const Frame> f;
            {
                py::gil_scoped_release release;
                f = r.wait_serial(after, timeout_s);
            }
            return frame_dict(f);
        }, py::arg("after_serial"), py::arg("timeout_s") = 1.)
        .def("snapshot", [](Runner& r) {
            std::string bytes;
            {
                py::gil_scoped_release release;
                bytes = r.snapshot();
            }
            return py::bytes(bytes);
        })
        // The stroke query (stroke_query.hpp) on the tick thread at a tick boundary: ``axes`` (n, 3), ``quaternions`` (n, 4), ``tilts`` (n).
        // With ``goal`` (a move) a clear stroke is also started at that boundary: the goal is posted with the chosen pose, ``travelMm``
        // deep when ``feed`` is set, else a quarter of a millimetre past the first sample, ``inputSeq`` is its sequence and ``end`` its tip. It is an
        // ordinary goal of the command log. Nothing is posted for any other answer.
        .def("stroke_query", [](Runner& r, const std::string& slot, const std::string& instrument, std::array<double, 3> position,
                                std::array<double, 4> quaternion, std::array<double, 3> shaft, std::optional<double> amplitude,
                                std::optional<double> aspiration,
                                py::array_t<double, py::array::c_style | py::array::forcecast> axes,
                                py::array_t<double, py::array::c_style | py::array::forcecast> quaternions,
                                py::array_t<double, py::array::c_style | py::array::forcecast> tilts, py::object goal, bool feed) {
            StrokeRequest q;
            q.slot = parse_slot(slot);
            q.instrument = instrument;
            q.position = {position[0], position[1], position[2]};
            q.quaternion = {quaternion[0], quaternion[1], quaternion[2], quaternion[3]};
            q.shaft = {shaft[0], shaft[1], shaft[2]};
            q.amplitude = amplitude;
            q.aspiration = aspiration;
            if (axes.ndim() != 2 || axes.shape(1) != 3 || quaternions.ndim() != 2 || quaternions.shape(1) != 4 ||
                quaternions.shape(0) != axes.shape(0) || tilts.size() != axes.shape(0))
                throw py::value_error("STROKE_QUERY_INVALID: axes (n, 3), quaternions (n, 4), tilts (n)");
            for (py::ssize_t i = 0; i < axes.shape(0); ++i) {
                const double* a = axes.data() + 3 * i;
                const double* o = quaternions.data() + 4 * i;
                q.candidates.push_back({{a[0], a[1], a[2]}, {o[0], o[1], o[2], o[3]}, tilts.data()[i]});
            }
            std::optional<Command> command;
            if (!goal.is_none()) {
                command.emplace();
                command->kind = Command::Kind::SetGoal;
                command->goal = parse_goal(goal);
                if (command->goal.kind != GoalKind::Move) goal_invalid("stroke");
            }
            StrokeAnswer a;
            std::optional<std::int64_t> posted;
            Vec3 end;
            {
                py::gil_scoped_release release;
                r.read_world([&](const World& w) {
                    a = stroke_query(w, q);
                    if (!command || a.status != StrokeAnswer::Status::Stroke) return;
                    const auto& chosen = q.candidates[a.chosen];
                    const double travel = feed ? a.travelMm : std::min(a.travelMm, a.firstMm + .25);
                    command->goal.pose = {a.position + travel * chosen.axis, chosen.quaternion};
                    end = command->goal.pose.position;
                    // This is the continuation of the stroke already checked at this boundary.
                    posted = r.post(std::move(*command), 0.);
                });
            }
            static const char* const status[] = {"stroke", "refused", "stale", "ambiguous"};
            py::dict d;
            d["status"] = status[static_cast<int>(a.status)];
            d["reason"] = a.reason;
            d["chosen"] = a.chosen; d["firstMm"] = a.firstMm; d["travelMm"] = a.travelMm;
            d["limit"] = a.limit.empty() ? py::object(py::none()) : py::object(py::str(a.limit));
            d["instrument"] = a.instrument;
            d["position"] = xyz(a.position);
            d["quaternion"] = py::make_tuple(a.quaternion.x, a.quaternion.y, a.quaternion.z, a.quaternion.w);
            d["cells"] = a.cells; d["builtCells"] = a.builtCells; d["points"] = a.points; d["gathers"] = a.gathers;
            d["steps"] = a.steps; d["axesTried"] = a.axesTried; d["ms"] = a.ms;
            d["phaseMs"] = std::vector<double>(a.phaseMs, a.phaseMs + 5);
            if (posted) {
                d["inputSeq"] = *posted;
                d["end"] = xyz(end);
            }
            return d;
        }, py::arg("slot"), py::arg("instrument"), py::arg("position"), py::arg("quaternion"), py::arg("shaft"), py::arg("amplitude"),
           py::arg("aspiration"), py::arg("axes"), py::arg("quaternions"), py::arg("tilts"), py::arg("goal") = py::none(), py::arg("feed") = false)
        // The way query (way_query.hpp) on the tick thread at a tick boundary.
        .def("way_query", [](Runner& r, const std::string& slot, std::array<double, 3> start, std::array<double, 3> axis, std::array<double, 4> quaternion,
                             double length, double step, double tool_margin, double block, double touch, bool soft_yields, bool deformed) {
            const WayRequest q = way_request(slot, start, axis, quaternion, length, step, tool_margin, block, touch, soft_yields, deformed);
            WayAnswer a;
            {
                py::gil_scoped_release release;
                r.read_world([&](const World& w) { a = way_query(w, q); });
            }
            return way_dict(a);
        }, py::arg("slot"), py::arg("start"), py::arg("axis"), py::arg("quaternion"), py::arg("length"), py::arg("step") = .5, py::arg("tool_margin") = 1.,
           py::arg("block") = .7, py::arg("touch") = .1, py::arg("soft_yields") = false, py::arg("deformed") = true)
        .def("digest", &Runner::digest, py::call_guard<py::gil_scoped_release>())
        .def("baseline", [](const Runner& r) { return py::bytes(r.baseline()); })
        .def("command_log", [](const Runner& r) {
            py::list out;
            for (const auto& entry : r.command_log())
                out.append(py::make_tuple(entry.revision, entry.inputSeq, command_dict(entry.command)));
            return out;
        })
        .def("stats", [](const Runner& r) {
            const Stats s = r.stats();
            py::dict d;
            d["ticks"] = s.ticks;
            d["primeMs"] = r.prime_ms();
            d["overruns"] = s.overruns;
            d["worldReads"] = s.worldReads;
            d["readMs"] = s.readMs;
            d["readMaxMs"] = s.readMaxMs;
            d["readDelayedTicks"] = s.readDelayedTicks;
            d["readLateMs"] = s.readLateMs;
            d["softFallbackTicks"] = s.softFallbackTicks;
            d["softFallbacks"] = s.softFallbacks;
            d["softColdRestarts"] = s.softColdRestarts;
            d["softRejectedSettles"] = s.softRejectedSettles;
            d["commands"] = s.commands;
            d["resets"] = s.resets;
            d["maxBehindTicks"] = s.maxBehindTicks;
            d["solveWorkers"] = s.solveWorkers;
            d["pausedWallSeconds"] = s.pausedWallSeconds;
            d["wallSeconds"] = s.wallSeconds;
            d["simSeconds"] = s.simSeconds;
            d["tickMs"] = py::dict(py::arg("p50") = s.tickMsP50, py::arg("p95") = s.tickMsP95,
                                   py::arg("max") = s.tickMsMax, py::arg("mean") = s.tickMsMean);
            d["recentTickMs"] = s.recentTickMs;
            d["pythonEntries"] = s.pythonEntries;
            d["overrunMs"] = OVERRUN_MS;
            return d;
        })
        .def_property_readonly("real_time", &Runner::real_time)
        .def_property_readonly("paused", &Runner::paused)
        .def_property_readonly("running", &Runner::running)
        .def_property_readonly("revision", &Runner::revision)
        .def_property_readonly("rate_hz", &Runner::rate_hz)
        .def_property_readonly("tick_thread_id", &Runner::tick_thread_id)
        .def("__enter__", [](Runner& r) -> Runner& { return r; }, py::return_value_policy::reference)
        .def("__exit__", [](Runner& r, py::args) {
            py::gil_scoped_release release;
            r.stop();
        });

    m.def("validate_goal", [](py::handle goal) { return goal_dict(parse_goal(goal)); }, py::arg("goal"));
    m.def("steer_pose", [](py::handle state, py::handle intent, double quantum) {
        Pose s;
        if (!parse_pose(state, s, false)) throw py::value_error("PHYSICS_INPUT_INVALID: state");
        if (!py::isinstance<py::dict>(intent)) throw py::value_error("PHYSICS_INPUT_INVALID: intent");
        auto d = py::reinterpret_borrow<py::dict>(intent);
        SteerIntent in;
        in.holdPosition = d.contains("holdPosition") && d["holdPosition"].cast<bool>();
        if (!in.holdPosition) {
            if (!d.contains("target") || !parse_pose(d["target"], in.target, false))
                throw py::value_error("PHYSICS_INPUT_INVALID: target");
            in.speed = d["speedMmPerSecond"].cast<double>();
            in.angular = d["angularDegPerSecond"].cast<double>();
            if (d.contains("pivot") && !d["pivot"].is_none()) {
                double p[3];
                if (!numbers(d["pivot"], 3, p, false)) throw py::value_error("PHYSICS_INPUT_INVALID: pivot");
                in.hasPivot = true;
                in.pivot = {p[0], p[1], p[2]};
            }
        }
        const auto r = steer_pose(s, in, quantum);
        return py::make_tuple(r.blocked ? py::object(py::none()) : py::object(pose_dict(r.pose)), r.moved,
                              r.blocked ? py::object(py::str(r.reason)) : py::object(py::none()));
    }, py::arg("state"), py::arg("intent"), py::arg("quantum"));
}
