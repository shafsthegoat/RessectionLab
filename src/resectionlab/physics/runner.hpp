// The runner of a native physics world: a mailbox, the tick thread (a std::thread that never runs Python), pacing,
// pause/resume/reset, the command log and frame publication.
//
// Pacing follows the declared catch-up policy of surgical_episode_loop (CATCH_UP_POLICY, run-owed-ticks): tick n is
// due at anchor + n / rateHz on std::chrono::steady_clock; a tick is never shortened, skipped or rescaled; owed ticks
// run back to back without sleeping; a pause freezes simulated time and its resume re-anchors pacing so nothing is
// owed for the pause. Timed input waits for its scheduled boundary. Revision 4 permits an overdue stop
// to end a motion before the next unrun tick.
// An idle runner starts the next tick at once for a fresh input, at most one period before it is due; the ticks
// after it keep the schedule, so simulated time leads the wall by one tick at most. Commands are applied only at tick
// boundaries, and each applied command is logged with the runner revision (ticks run so far) at which it was applied:
// baseline snapshot + command log replays to the same state. ``reset``
// restores the baseline snapshot taken when the runner started (no replay, no rebuild) and keeps running.
//
// Unpaced mode (``real_time`` false) has no thread: ``step(n)`` drains the mailbox and runs a tick n times on the
// calling thread, with exactly the arithmetic of the paced thread.
#pragma once

#include <array>
#include <atomic>
#include <chrono>
#include <condition_variable>
#include <cstdint>
#include <deque>
#include <functional>
#include <future>
#include <map>
#include <memory>
#include <mutex>
#include <optional>
#include <set>
#include <string>
#include <thread>
#include <vector>

#include "grasp.hpp"

namespace resectionlab::physics {

constexpr double OVERRUN_MS = 25.;
constexpr std::size_t TICK_MS_RING = 4096;

struct Command {
    enum class Kind : std::uint8_t { SetGoal, CancelGoal, Pause, Resume, Reset, Stop };
    Kind kind = Kind::Pause;
    GoalSpec goal;      // SetGoal
    int slot = LEFT;    // CancelGoal
    std::string reason; // CancelGoal
    std::int64_t expiredInputSeq = 0;  // internal sample expiry reuses its own input sequence
};
const char* command_name(Command::Kind kind);

struct LoggedCommand {
    std::uint64_t revision = 0;   // runner ticks before the command was applied
    std::int64_t inputSeq = 0;
    Command command;
};

// What stops a tool (POSE slot codes, docs/episode-stream-contract.md). ``Vessel``: a vein or an artery is not known. ``Tissue``: stiff
// anatomy without a class of its own here (brain outside the computed region, falx). ``HeldTool``: an instrument placed to hold tissue.
// ``ContactLimit`` and ``LooseBody`` (a free piece) have no place on the tool.
enum class StopBody : std::uint8_t {
    None, Bone, Dura, FoldedDura, FoldedScalp, Vein, Artery, OtherTool, HeldTool, ContactLimit, Vessel, Scalp, Tissue, LooseBody
};
struct HandView {
    std::string slot, instrument;
    Vec3 position;
    Quat quaternion;
    bool inserted = false, active = false;
    bool hasGoal = false;
    std::string goalKind, goalStatus;
    std::int64_t goalInputSeq = -1;
    std::uint64_t queued = 0;
    std::string holding, heldMaterial, gripReason;
    std::uint32_t heldBody = 0;
    std::uint8_t gripContents = 0;  // jaws: bit 0 attached material, bit 1 free body, both for a layered pinch
    std::uint64_t placedId = 0;
    Vec3 reaction;
    double aperture = 0.;
    ToolRows distal;
    // Contact (phase 2): ``position``/``quaternion`` are the tool's actual pose; the hand's command, the hand's force
    // on the tool (= the tool's on anatomy, N), whether the tool touches anatomy or the other tool, and whether the
    // hand's force or torque cap held the command this tick.
    Vec3 commandPosition;
    Quat commandQuaternion;
    Vec3 contactForce, rigidReaction;
    bool contact = false, limited = false;
    // What the world pushes back on the tool this tick (N, magnitude; O1, POSE ``reactionN``): the soft solve's reaction
    // plus free bodies' impulse, or, when stiff anatomy or the other tool stops the tool, the hand's force that stop
    // balances. 0 when the tool touches nothing. Under a press the hand's force is the set force; this is the tissue's.
    double tissueReaction = 0.;
    // The same, split (O1, POSE revision 3): the soft solve's reaction plus free bodies' impulse while the tool touches
    // anything, and the hand's force a stop by stiff anatomy or the other tool balances (0 when nothing stops it).
    double softReaction = 0., stopForce = 0.;
    // POSE revision 4 (contact.hpp Stops): what the stiff contacts push with together (N; NaN: UNKNOWN), and the anatomy met at the tip
    // and along the shaft, then the other instrument met there.
    double stiffForce = 0.;
    // Observations at the accepted pose. Negative means no measurement.
    double underMm = -1., tableAngle = -1., footLoad = -1., softLoad = -1.;
    bool footAgainst = false;
    // Current tick only. The surface belongs to the instrument that removed material.
    enum class RotaryLoss { None, Burr, Flute } rotaryLoss = RotaryLoss::None;
    std::uint64_t overloadCount = 0;
    StopBody overloadBody = StopBody::None;
    std::string overloadTool;
    std::array<StopBody, 4> stop{};
    struct Mark { Vec3 point; std::uint16_t label; bool shaft; };
    std::array<std::optional<Mark>, 4> stopPoints{};   // RAS+ mm on the actual instrument, never archived
    // Cutting (unit P2b): what the tool removed this tick, the law that acted (or why a driven law removed nothing) and
    // the engaged edge length of a sharp part.
    std::int64_t removedSubSamples = 0, removedCells = 0;
    std::string cutLaw, cutReason;
    double cutEdgeMm = 0.;
    // Current rotary solve, before publication. These values are transient, like cutEdgeMm.
    double thrustN = 0., feedMmPerSecond = 0.;
};

HandView view_of(const World& world, int slot);

// One published tick: immutable once published, shared by every reader.
struct PlacedView {
    PlacedTool tool;
    ToolRows shape;
};

struct Frame {
    std::uint64_t revision = 0;   // runner ticks so far (monotonic across resets)
    // Display-only clocks. Neither is part of a world snapshot or command log.
    std::uint64_t poseGeometry = 0;
    std::uint32_t poseGeneration = 0;
    std::uint64_t serial = 0;     // publication count: also advances for a control frame (no tick ran)
    bool control = false;         // published by the command batch of a paused runner or a reset, not by a tick
    std::uint64_t worldTicks = 0; // the world clock (returns to the baseline's on reset)
    double simSeconds = 0.;
    std::array<HandView, 2> hands;
    std::vector<PlacedView> placed;
    struct RotaryInjury {
        std::uint64_t revision;
        std::string slot, instrument;
        HandView::RotaryLoss surface;
    };
    std::vector<RotaryInjury> rotaryInjuries;
    std::vector<Outcome> outcomes;
    std::vector<GoalEvent> events;
    std::vector<HoldEnd> holdEnds;
    std::int64_t lastAppliedInputSeq = 0;
    double tickMs = 0.;           // the whole tick: commands are outside, the world tick and its publication inside
    std::int64_t behindTicks = 0;
    double tickStartWall = 0., tickEndWall = 0.;   // steady-clock seconds since the runner started
    bool paused = false;
};

struct Stats {
    std::uint64_t softFallbackTicks = 0, softFallbacks = 0, softRejectedSettles = 0, softColdRestarts = 0;
    std::uint64_t ticks = 0, overruns = 0, commands = 0, resets = 0;
    std::uint64_t worldReads = 0, readDelayedTicks = 0;
    double readMs = 0., readMaxMs = 0., readLateMs = 0.;
    std::int64_t maxBehindTicks = 0;
    std::int32_t solveWorkers = 0;   // soft solve, the stepping thread included; speed only, never state
    double pausedWallSeconds = 0., wallSeconds = 0., simSeconds = 0.;
    double tickMsP50 = 0., tickMsP95 = 0., tickMsMax = 0., tickMsMean = 0.;
    std::uint64_t pythonEntries = 0;   // calls into Python made by the tick thread: none exist; the gate asserts 0
    std::vector<double> recentTickMs;  // the newest ticks' durations, oldest first (at most TICK_MS_RING)
};

// The live episode uses this decision before assigning a command to the native queue.
// A refusal is an episode effect. It never enters the applied-command replay log.
struct InputAdmission {
    static constexpr std::int64_t warnTicks = 4, refuseTicks = 40;
    std::int64_t behindTicks = 0;
    bool blocked = false;
    void observe(std::int64_t ticks) {
        behindTicks = ticks;
        if (ticks < warnTicks) blocked = false;
        if (ticks >= refuseTicks) blocked = true;
    }
};

class Runner {
public:
    // ``prime`` (S4 START-UP): the world's first activation and settle run here, before the baseline is taken and
    // before the first paced tick (``prime_ms`` reports their wall time), so tick 1 is an ordinary tick.
    Runner(std::unique_ptr<World> world, bool real_time, bool measure_latency = false, bool prime = true,
           bool pose_lane = false, int input_admission = 0);
    std::uint32_t projection_revision() const { return projectionRevision_; }
    std::uint32_t moved_body_revision() const { return movedBodyRevision_; }
    double recovery_speed() const { return recoverySpeed_; }
    std::uint32_t body_soft_revision() const { return bodySoftRevision_; }
    std::uint32_t failure_revision() const { return failureRevision_; }
    std::uint32_t sheet_revision() const { return sheetRevision_; }
    double prime_ms() const { return primeMs_; }
    ~Runner();
    Runner(const Runner&) = delete;
    Runner& operator=(const Runner&) = delete;

    // Thread safe. Returns the command's input sequence (1, 2, ... per runner). Never blocks on a tick.
    // input_wall: event seconds from this runner's start. Paced goals default to the native receipt time.
    // An unpaced recording uses its logged revisions directly and supplies no wall times.
    // Only the validated episode admission path may mark a motion as unloading.
    // The original wall timestamp still owns tracked sample expiry.
    std::int64_t post(Command command, std::optional<double> input_wall = std::nullopt, bool unloading = false);
    // Development: take the commands of a recorded log, each at the revision and with the sequence it has there, so that
    // two live runs do the same work. Revisions ascend, and none may have passed. A pause may end it.
    void replay(std::vector<LoggedCommand> log);
    int input_admission_revision() const { return priority_unload_ ? 6 : unload_on_debt_ ? 5 : stop_on_debt_ ? 4 : timed_inputs_ ? 2 : 1; }
    InputAdmission input_status(std::optional<double> wall = std::nullopt);
    // Unpaced only: drain + tick, n times (stops early while paused or after stop); returns ticks run.
    std::uint64_t step(std::uint64_t n);
    // Paced: stop the thread and wait for it. Idempotent; the destructor calls it.
    void stop();

    std::shared_ptr<const Frame> frame() const;
    // Blocks until a frame newer than ``after_revision`` exists, the runner stopped, or the timeout passed.
    std::shared_ptr<const Frame> wait_frame(std::uint64_t after_revision, double timeout_s) const;
    // Like ``wait_frame`` but on the publication serial, which a control frame (a command batch applied while paused,
    // or a reset) also advances: a paused runner reports a pause's cancellations and a reset's restored hands.
    std::shared_ptr<const Frame> wait_serial(std::uint64_t after_serial, double timeout_s) const;
    // One atomic publication. If the next tick already staged its rows, wait for its frame as well.
    std::shared_ptr<const Frame> wait_sample(std::uint64_t after_serial, double timeout_s, Publication& rows);
    // Every field change published since the last call, coalesced per field (the newest row of each key); the first
    // call returns each field in full. Thread safe; holds the tick for the time of a pointer swap at most.
    std::vector<FieldDelta> take_fields();
    // The single episode reader drains through its sample, never into
    // a later unit. A sequence gap requires a joint snapshot to resume.
    std::vector<std::shared_ptr<const Frame>> take_poses(std::uint64_t through_serial);

    // State of the world at a tick boundary (paced: taken by the tick thread between ticks).
    std::string snapshot();
    // Runs ``read`` on the world at a tick boundary and returns when it is done (paced: on the tick thread, between two ticks, like a
    // snapshot; otherwise on the caller's). ``read`` must only read: it delays the next tick by its own time. An exception it throws
    // is rethrown here.
    void read_world(const std::function<void(const World&)>& read);
    std::string digest() { return physics::digest(snapshot()); }
    const std::string& baseline() const { return baseline_; }

    std::vector<LoggedCommand> command_log() const;
    Stats stats() const;
    // Independent of the newest-frame mailbox, so even a tick missed by a slow reader is timed.
    using TickTiming = std::map<std::string, double>;
    std::vector<TickTiming> take_timings();
    bool real_time() const { return real_time_; }
    // A caller can observe Pause, remember the current serial, then
    // await Reset. Only acknowledge Pause once its hands and serial
    // are visible. Looking here must not consume the frame's events.
    bool paused() const {
        std::lock_guard<std::mutex> lock(frame_mu_);
        return frame_->paused;
    }
    bool running() const { return running_.load(); }
    std::uint64_t revision() const { return revision_.load(); }
    double rate_hz() const { return rate_; }
    // The OS thread id of the tick thread (macOS pthread_threadid_np, Linux gettid), 0 before it started.
    std::uint64_t tick_thread_id() const { return thread_id_.load(); }

private:
    using clock = std::chrono::steady_clock;
    struct Item {
        std::int64_t seq = 0;
        double input_wall = 0.;
        bool unloading = false;
        std::int64_t cancelledBy = 0;
        std::optional<double> sample_deadline;  // live acquisition + 120 ms, independent of admission policy
        Command command;
        std::shared_ptr<std::promise<std::string>> snapshot;   // internal snapshot request (not logged)
        std::function<void(const World&)> read;                // internal read-only request (not logged)
        std::shared_ptr<std::promise<void>> read_done;
    };

    void loop();
    bool take_disengagement(std::vector<Item>& items, double boundary);
    void take_ready(std::vector<Item>& items);   // caller holds mail_mu_
    void take_replayed(std::vector<Item>& items);
    bool apply(std::vector<Item>& items);   // returns true on stop
    void run_tick();
    void expire_samples(double now);
    void answer_read(Item& item);
    void timed_read(const std::function<void(const World&)>& read, bool paced);
    clock::time_point due() const;
    clock::duration period() const;
    void publish(std::shared_ptr<Frame> frame);
    void publish_control();
    void publish_fields(std::uint64_t revision, bool full);
    double since_start(clock::time_point t) const;

    std::unique_ptr<World> world_;
    const bool real_time_;
    const bool pose_lane_;
    std::uint32_t pose_generation_ = 0;
    std::uint64_t pose_geometry_ = 0;
    std::deque<std::shared_ptr<const Frame>> poses_;    // under frame_mu_
    double rate_ = DEFAULT_RATE_HZ;   // constant: a restore refuses another rate
    bool dwell_waits_ = false;        // RESECTIONLAB_REFERENCE_PATHS=native-dwell-waits: a move or steer waits behind an unsampled dwell
    std::uint64_t baselineRejectedSettles_ = 0;
    std::uint32_t projectionRevision_ = 1, movedBodyRevision_ = 1;
    double recoverySpeed_ = -1.;    // absent before Contact 8
    std::uint32_t bodySoftRevision_ = 1, sheetRevision_ = 1, failureRevision_ = 0;
    double primeMs_ = 0.;
    std::string baseline_;

    mutable std::mutex mail_mu_;
    std::condition_variable mail_cv_;
    std::deque<Item> mail_;
    std::deque<LoggedCommand> replay_;   // under mail_mu_
    std::int64_t next_seq_ = 0;

    mutable std::mutex frame_mu_;
    mutable std::condition_variable frame_cv_;
    std::shared_ptr<const Frame> frame_;
    mutable std::uint64_t delivered_ = 0;   // the newest serial a reader has been handed (under frame_mu_)
    bool stopped_ = false;   // under frame_mu_

    Publication fields_;     // pending for the reader, under frame_mu_
    std::uint64_t fields_revision_ = 0;  // newest tick merged into fields_, possibly still publishing its frame
    Publication staging_;    // the tick thread's own (no lock)

    mutable std::mutex log_mu_;   // command log and stats
    std::vector<LoggedCommand> log_;
    struct LiveSample {
        std::uint64_t revision;
        std::int64_t seq;
        int slot;
        double deadline;
    };
    std::vector<LiveSample> live_samples_;  // tick thread only, including a queued sample
    Stats stats_;
    InputAdmission admission_;  // under log_mu_, updated on every tick and at mailbox entry
    std::optional<double> paused_at_;
    const bool measure_latency_;
    std::vector<TickTiming> timings_;
    std::vector<double> ring_;
    std::size_t ring_next_ = 0;

    // Tick-thread state (or caller-thread state in unpaced mode).
    clock::time_point start_, anchor_, pause_start_;
    std::uint64_t anchor_revision_ = 0;
    bool on_schedule_ = false;  // RESECTIONLAB_REFERENCE_PATHS=native-tick-on-schedule: no tick starts before it is due
    bool timed_inputs_ = true;  // native-input-immediate restores application at the next mailbox drain
    bool stop_on_debt_ = false;
    bool unload_on_debt_ = false;
    bool priority_unload_ = false;
    // A later input may have stopped one hand while the other still waits
    // for its own boundary. The published watermark covers a contiguous prefix.
    std::set<std::int64_t> applied_ahead_;
    std::vector<GoalEvent> skipped_goals_;
    bool fresh_ = false;        // a goal no tick has answered; a dwell alone asks for nothing new and may be about to be replaced
    double pendingReadMs_ = 0., pendingReadLateMs_ = 0.;
    std::mutex offline_mu_;   // unpaced reads and stepping, and reads after a stop, share the caller-owned world
    std::int64_t last_applied_ = 0;
    std::uint64_t serial_ = 0;   // the tick thread's (or the stepping caller's) publication count

    std::atomic<bool> paused_{false}, running_{false};
    std::atomic<std::uint64_t> revision_{0}, thread_id_{0};
    std::thread thread_;
};

}  // namespace resectionlab::physics
