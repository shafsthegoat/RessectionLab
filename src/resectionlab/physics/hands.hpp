// The two hands of the native physics world, their goals and the per-tick control each goal derives.
//
// The goal vocabulary, its validation, the per-tick control (``Goal::control``), the order of input (replace,
// coalesce, queue: ``Hands::set_goal``/``replace``/``take_next``/``promote``) and the steering law are ports of
// ``surgical_episode_loop`` (validate_goal, Goal, EpisodeLoop.set_goal/_replace/_take_next/_promote, the goal part of
// EpisodeLoop.step) and ``surgical_live_loop.steer_pose``, with the same caps and epsilons. Without anatomy (unit U0)
// a control is applied as free flight (``apply_free``); later units replace that with contact and mechanics.
#pragma once

#include <array>
#include <cstdint>
#include <map>
#include <optional>
#include <string>
#include <vector>

#include "archive.hpp"
#include "math.hpp"
#include "scene.hpp"

namespace resectionlab::physics {

// Declared steering caps (surgical_live_loop): research limits, not measured surgical kinematics.
constexpr double STEER_MAX_SPEED_MM_PER_S = 15.;
constexpr double STEER_MAX_ANGULAR_DEG_PER_S = 60.;
// Steering 2 is confined to direct, tracked pose targets. The other tools,
// jaws, unloading law and ordinary steering keep their own bounds.
constexpr double TRACKED_SPEED_MM_PER_S = 60.;
constexpr double TRACKED_ANGULAR_DEG_PER_S = 240.;
constexpr double TRACKED_MAX_AGE_MS = 120.;
constexpr std::uint64_t TRACKED_MAX_TICKS = 3;
constexpr const char* TRACKED_EXPIRY = "POSE_SAMPLE_EXPIRED";
constexpr double STEER_DEFAULT_ANGULAR_DEG_PER_S = 30.;
constexpr double STEER_MIN_PIVOT_DISTANCE_MM = 2.;
constexpr double STEER_POSITION_EPS_MM = 1e-3;
constexpr double STEER_ANGLE_EPS_RAD = 1e-4;
constexpr double WITHDRAW_DISTANCE_MM = 50.;
constexpr std::size_t GOAL_PARAMETER_LIMIT = 32;
constexpr const char* TIP_BEYOND_PIVOT = "The tip must stay beyond the pivot point.";
constexpr const char* NOT_YET_NATIVE = "NOT_YET_NATIVE";
// PRESS (O1, contact.cpp): a `steer` goal's parameters may carry `pressN` (newtons, > 0; absent or 0: no press, the
// default) and `pressDirX`, `pressDirY`, `pressDirZ` (a RAS direction into the tissue, any length; absent: the tool's
// shaft). While that goal is the hand's active goal, the command's offset from the actual tool along the direction is
// held at min(pressN, cap) / k (the instrument's coupling stiffness k and force cap), so the hand's own spring rests on
// the tissue at the set force; the command follows toward the tissue at most at STEER_MAX_SPEED_MM_PER_S and an offset
// above the set force is released at once. The velocity may be zero (a press in place). Example (setGoal):
//   {kind: "steer", slot: "right", velocityMmPerSecond: [0, 0, 0], parameters: {pressN: 1.5, pressDirX: 0, pressDirY: 0,
//    pressDirZ: -1}}
// A Bring or tool change that should end at a light touch sends that goal after its stand-off move instead of a move
// into the tissue. Goals without `pressN` are unchanged (recordings replay to their digests).
// STROKE (O3, contact.cpp): a `steer` or `move` goal's parameters may carry `stroke` (absent or 0: off, the default). While the
// tool touches tissue or cuts, 1: a steer mostly along the shaft (more than STROKE_AXIAL of it) presses or lifts as any steer, and the
// hand remembers how hard it leaned, held between STROKE_LIGHT_N and STROKE_FIRM_N (nothing once it lifts). Any other steer or
// move draws the tool with that lean along the shaft, so it rides up and down with what it rests on instead of being held at a
// depth, and the hand keeps most of its force for the draw. The goal's own part along the shaft is left out, and a move ends when
// it is there across the shaft. 2 (a blade): and the hand leads the edge. It moves the blade only along its own plane, and turns
// it about its shaft into the direction asked for, as a scalpel is steered: over STROKE_WHEELBASE_MM of travel, never on the spot,
// where its buried edge holds it, and no faster than the hand turns otherwise. 3: the same, but a blade that stands more than
// STROKE_SET_DEG across the line asked for is first set to it, rolled about its shaft between the fingers at STROKE_ROLL_DEG_PER_S
// whatever its travel. Under 2 a stroke square to the last one stood still for .4 s and began with a bend of 2 to 3 mm. A tool whose own cut left it nothing to rest on is still
// drawn, and sinks up to STROKE_SINK_MM to find it; a lift ends that. The numbers are ASSUMED. A goal without the
// parameter is unchanged. 4: 3, but how deep the tool goes is the hand's. Laws 1 to 3 lean on the tool with at least STROKE_LIGHT_N, again every
// tick, so through tissue that asks less the blade goes down until something stops it. Under 4 a draw goes as deep as the goal's own part along the shaft
// takes it, pushing with STROKE_FIRM_N at most. Only a tool that something stiff stopped, bearing STROKE_BORNE_N for STROKE_BORNE_S
// beyond what its edge pays for, is drawn with a lean, the one it was pressed with, and where that support falls away the hand follows for STROKE_SINK_MM
// under its last rest. A lift, or a goal of another kind, ends that. 5 unloads excess axial command on a rising
// support and lets a released move (strokeEnd=1) report a blocked transverse remainder below the heading threshold.
constexpr double STROKE_WHEELBASE_MM = 1.5, STROKE_HEADING_MM = .5, STROKE_ARRIVED_MM = .02, STROKE_AXIAL = .3,
                 STROKE_LIGHT_N = 4., STROKE_FIRM_N = 8., STROKE_TOUCH_N = .5, STROKE_BORNE_N = 6., STROKE_BORNE_S = .1, STROKE_SINK_MM = 1.,
                 STROKE_SET_DEG = 20., STROKE_ROLL_DEG_PER_S = 240.;

constexpr int LEFT = 0, RIGHT = 1;
const char* slot_name(int slot);

struct Pose {
    Vec3 position;
    Quat quaternion;
};

enum class GoalKind : std::uint8_t {
    Place, Move, Steer, Apply, Hold, Grasp, Release, Withdraw, Activate, Deactivate, Exchange, Extract, LetGo
};
enum class GoalStatus : std::uint8_t { Active, Withdrawn, Done, Partial, Refused, Replaced, Cancelled };
const char* kind_name(GoalKind kind);
const char* status_name(GoalStatus status);
bool one_tick(GoalKind kind);       // place, hold, grasp, release, activate, deactivate
bool between_ticks(GoalKind kind);  // exchange, extract
bool pose_target(GoalKind kind);    // move, steer
bool stroke_kind(GoalKind kind);    // hold, grasp

// ``setGoal``'s payload as the binding parsed it (types checked, values not yet).
struct GoalInput {
    std::string kind, slot;
    NumericMap parameters;   // in the payload's order
    bool hasPose = false;
    Pose pose;
    bool hasSpeed = false, hasAngular = false, hasApply = false, hasPivot = false, hasVelocity = false;
    bool hasSeconds = false, hasDistance = false, hasInstrument = false;
    double speed = 0., angular = 0., seconds = 0., distance = 0.;
    bool apply = false;
    Vec3 pivot, velocity;    // hasPivot false: no pivot (absent or None)
    std::string instrument;
};

// A checked goal (validate_goal). Which fields are meaningful follows from the kind (see ``goal fields`` in
// hands.cpp); every field is always initialised so the archive is canonical.
struct GoalSpec {
    GoalKind kind = GoalKind::Place;
    int slot = LEFT;
    NumericMap parameters;
    bool hasPose = false;
    Pose pose;
    double speed = 0., angular = 0.;
    bool apply = false;
    bool hasPivot = false;
    Vec3 pivot;
    Vec3 velocity;
    bool hasSeconds = false;
    double seconds = 0., distance = 0.;
    std::string instrument;
    bool overDwell = false;  // takes the place of an ``apply`` no tick sampled: the runner's note for its log, not archived

    bool stroke() const { return stroke_kind(kind) && hasPose; }
    bool steering() const;    // carries speed and angular caps
    bool finger_target() const;
    bool steering_v2() const;
    // Tracked pose, revision 2. Bit 0 translates and bit 1 rotates.
    std::optional<int> sample_axes() const;
    void save(Writer& w) const;
    void load(Reader& r);
};

// Throws std::invalid_argument("EPISODE_GOAL_INVALID: ...") as the Python validate_goal raises ValueError.
GoalSpec validate_goal(const GoalInput& input);

struct Control {
    std::string operation;   // place, move, apply, withdraw, hold, grasp, release, activate, deactivate
    bool hasPath = false;
    Pose path;
    NumericMap parameters;
};

struct Hand;

struct Goal {
    GoalSpec spec;
    std::int64_t inputSeq = -1;   // the setGoal's mailbox sequence (-1: none)
    std::int64_t endSeq = -1;     // the cancelGoal's sequence that ended it
    std::uint64_t ticks = 0, sampled = 0;
    GoalStatus status = GoalStatus::Active;
    std::string noEffectReason, reason;
    double retracted = 0.;
    bool hasLimit = false;
    std::uint64_t limit = 0;

    Goal() = default;
    Goal(GoalSpec s, double rate, std::int64_t seq);
    void finish(GoalStatus s, const std::string& why = std::string()) { status = s; reason = why; }
    bool yields() const;
    std::optional<Control> control(const Hand& hand, double rate, const ToolShape& shape, std::uint64_t now);
    void save(Writer& w) const;
    void load(Reader& r);
};

struct Hand {
    std::string instrument;
    Vec3 position;
    Quat quaternion;
    bool inserted = false, active = false;
    NumericMap parameters;   // sorted by key
    std::optional<Goal> goal;
    std::vector<Goal> queue;   // goals waiting their turn, in mailbox order

    double aperture(const ToolShape& shape) const {
        if (shape.maxAperture == 0.) return 0.;
        for (const auto& [key, value] : parameters)
            if (key == "jawOpeningMm") return value;
        return shape.defaultAperture;
    }
    Pose pose() const { return {position, quaternion}; }
    void save(Writer& w) const;
    void load(Reader& r);
};

// One hand's result for a tick: a control that ran, a goal that ended without one, or a between-ticks action.
// Transient publication data; the publisher can receive several ticks together.
struct TipSample {
    std::string instrument;
    Vec3 tip;
    NumericMap parameters;
    std::uint32_t classes = 0;
    bool contact = false;
    std::vector<std::int64_t> cells, removed;
};

struct Outcome {
    std::string slot, operation, status, reasonCode;   // status: accepted, partial or refused
    double movedMm = 0.;
    std::int64_t inputSeq = -1;
    // What the tool removed this tick (cutting.hpp): sub-samples, emptied cells, the law that acted, or why a driven
    // law removed nothing.
    std::int64_t removedSubSamples = 0, removedCells = 0;
    std::map<std::uint16_t, std::int64_t> removedByLabel, extractedByLabel;   // the sub-samples of each count by label
    std::string effect, effectReason;
    // A between-ticks extraction precedes the next cutting report.
    std::int64_t extractedSamples = 0, extractedCells = 0;
    // What the tool did to the liquid this tick (fluid.hpp): aspirated and irrigated volume, and whether it changed.
    double aspiratedMm3 = 0., irrigatedMm3 = 0.;
    double electricalJ = 0.;  // this input's heat, not the cumulative liquid ledger
    bool liquidChanged = false;
    std::optional<TipSample> sample = std::nullopt;
};

// A goal that ended (done, partial, refused, replaced or cancelled).
struct GoalEvent {
    std::string slot, kind, status, reason;
    std::int64_t inputSeq = -1, endSeq = -1;
};

struct HoldEnd {
    std::string slot, kind, instrument, reason;
};

struct HandsOutput {
    std::vector<Outcome> outcomes;
    std::vector<GoalEvent> events;
    std::vector<HoldEnd> holdEnds;
};

struct SteerIntent {
    Pose target;
    double speed = 0., angular = 0.;
    bool hasPivot = false;
    Vec3 pivot;
    bool holdPosition = false;
};

struct SteerResult {
    Pose pose;
    bool moved = false;
    bool blocked = false;
    std::string reason;
};

// surgical_live_loop.steer_pose: the pose one quantum asks for, moved toward the target within the caps.
SteerResult steer_pose(const Pose& state, const SteerIntent& intent, double quantum);

class World;

class Hands {
public:
    std::array<Hand, 2> hand;

    const ToolShape& tool_shape(int slot, const Scene& scene) const {
        const auto* entry = scene.instrument(hand.at(slot).instrument);
        static const ToolShape empty;
        return entry ? entry->shape : empty;
    }
    std::vector<Capsule> posed_tool(int slot, const Scene& scene) const;

    // Commands, applied at a tick boundary. A goal for a hand runs at once, waits behind the current goal or
    // replaces an unsampled pose target (see surgical_episode_loop, *Order of input*).
    void set_goal(const GoalSpec& spec, std::int64_t seq, double rate, World& world, HandsOutput& out);
    // The live rule behind ``overDwell``: a move or steer with the device on, right behind an open-ended apply no tick sampled.
    bool over_dwell(const GoalSpec& spec) const;
    bool cancel_goal(int slot, std::int64_t seq, const std::string& reason, HandsOutput& out);

    // Stage 2 of the tick: every hand's goal gives at most one control (sampled left then right), then the controls
    // are applied left then right.
    void tick(double rate, World& world, HandsOutput& out);
    // After the families: goals that finished leave their hand and the next waiting goal takes it.
    void end_finished(HandsOutput& out);

    void save(Writer& w) const;
    void load(Reader& r);

private:
    Goal* promote(int slot, World& world, HandsOutput& out);
    void replace(int slot, HandsOutput& out);
    void take_next(int slot);
    void end(int slot, HandsOutput& out);
    void run_between_ticks(int slot, World& world, HandsOutput& out);
};

// Free flight of one control on a hand (no anatomy): the accepted pose, flags and parameters.
Outcome apply_free(Hand& hand, int slot, const Control& control, bool material = false);

}  // namespace resectionlab::physics
