// The native physics world: the shared immutable scene, the clock, the hands and the registered families.
//
// ``World::tick`` advances exactly one period of 1 / rateHz simulated seconds in a fixed staged order:
//   (1) commands, applied by the caller (``set_goal``/``cancel_goal``) at the tick boundary before ``tick``;
//   (2) hands, left then right (``Family::before_hands`` runs just before, ``Family::after_hands`` just after);
//   (3) families in registration order;
//   (4) the clock.
// No variable dt, no skipped stage. The world never touches Python and never reads a wall clock.
//
// Registering a family (later units): derive from ``Family``, give it a stable ``name()`` and ``version()``, implement
// ``save``/``load`` of all its mutable state (the archive section around it is written by the world), and add it
// with ``World::add_family`` before the first tick (the family list is part of the archive layout, so a snapshot only
// restores into a world with the same families in the same order). ``build_world`` is where a family is registered,
// in the fixed order of the tick. A family publishes what changed through ``publish`` (publication.hpp): typed keyed
// rows written on the tick thread at the end of the tick; ``full`` asks for the whole field (the first publication
// and the one after a restore). What a family remembers about what it has published is not state: never archive it.
#pragma once

#include <cstdint>
#include <functional>
#include <memory>
#include <string>
#include <vector>

#include "archive.hpp"
#include "hands.hpp"
#include "publication.hpp"
#include "scene.hpp"

namespace resectionlab::physics {

constexpr const char* WORLD_SCHEMA = "resectionlab.physics-world.v1";
constexpr std::uint32_t ARCHIVE_FORMAT = 1;
constexpr double DEFAULT_RATE_HZ = 40.;

class World;

class Family {
public:
    virtual ~Family() = default;
    virtual std::string name() const = 0;
    virtual std::uint32_t version() const = 0;
    virtual void save(Writer& w) const = 0;
    // An omitted optional section has the original registration layout,
    // even if the current family now needs an explicit version at rest.
    virtual std::uint32_t omitted_state(Writer& w) const { save(w); return version(); }
    virtual void load(Reader& r, std::uint32_t version) = 0;
    virtual void before_hands(World&, double /*dt*/) {}
    virtual void after_hands(World&, double /*dt*/) {}
    // Called after every family's ``after_hands`` (a family that reads another's result of the same tick).
    virtual void after_families(World&, double /*dt*/) {}
    // Called after ``load`` replaced the family's state (a restore or a reset): drop every derived cache.
    virtual void restored(World&) {}
    // START-UP (S4): bring the state to where the first tick would start from (activation and settle of the soft
    // regions around inserted tools) without advancing the clock; ``World::prime``, before a runner takes its baseline.
    virtual void prime(World&) {}
    virtual void publish(World&, Publication& /*out*/, std::uint64_t /*revision*/, bool /*full*/) {}
};

struct Clock {
    std::uint64_t ticks = 0;
    double rateHz = DEFAULT_RATE_HZ;
    double seconds() const { return static_cast<double>(ticks) / rateHz; }
};

struct TickResult {
    std::uint64_t ticks = 0;      // the clock after the tick
    double simSeconds = 0.;
    std::vector<Outcome> outcomes;
    std::vector<GoalEvent> events;
    std::vector<HoldEnd> holdEnds;
};

class World {
public:
    World(std::shared_ptr<const Scene> scene, const std::array<Hand, 2>& hands, double rate_hz = DEFAULT_RATE_HZ);

    // ``optional``: a family registered after archives without it were written. Its section is left out of a snapshot
    // while its state equals its state at registration, and an archive without the section restores that state.
    void add_family(std::unique_ptr<Family> family, bool optional = false);

    // Commands (stage 1). They take effect at once; their outcomes and goal events join the next tick's result.
    void set_goal(const GoalSpec& goal, std::int64_t input_seq);
    bool cancel_goal(int slot, std::int64_t input_seq, const std::string& reason);

    // Optional runner observer after each hook (nullptr for the hands). No timing enters the state.
    using StageObserver = std::function<void(const Family*)>;
    TickResult tick(const StageObserver& completed = {});
    // The outcomes and goal events of commands applied since the last tick, handed out without ticking (a paused
    // runner reports a pause's cancellations at once). The clock does not move.
    TickResult flush();

    std::string snapshot() const;
    // START-UP (S4): every family's ``prime`` in tick order (the clock does not advance).
    void prime() { for (auto& family : families_) family->prime(*this); }
    void restore(const std::string& bytes, std::uint32_t omittedRigid = 0);   // all or nothing: a refused archive leaves the world as it was
    std::string digest() const { return physics::digest(snapshot()); }

    const Scene& scene() const { return *scene_; }
    const std::shared_ptr<const Scene>& scene_ptr() const { return scene_; }
    Vec3 gravity() const { return scene_->gravity(); }
    const Clock& clock() const { return clock_; }
    const Hands& hands() const { return hands_; }
    Hands& hands() { return hands_; }
    const ToolShape& tool_shape(int slot) const { return hands_.tool_shape(slot, *scene_); }
    // The tool's actual pose: the contact family's when it has one, else the hand's (commanded) pose.
    Pose tool_pose(int slot) const;
    std::vector<Capsule> posed_tool(int slot) const;
    // The outcomes and goal events this tick has produced so far (a family may annotate its hand's outcome).
    HandsOutput& pending() { return pending_; }
    // Stage what changed since the last publication into ``out`` (tick thread, end of the tick).
    void publish(Publication& out, std::uint64_t revision, bool full);
    // The registered family of this type, or nullptr.
    template <class T>
    T* find() {
        for (auto& family : families_)
            if (auto* typed = dynamic_cast<T*>(family.get())) return typed;
        return nullptr;
    }
    template <class T>
    const T* find() const {
        for (const auto& family : families_)
            if (const auto* typed = dynamic_cast<const T*>(family.get())) return typed;
        return nullptr;
    }

private:
    void load(const std::string& bytes, std::uint32_t omittedRigid);

    std::shared_ptr<const Scene> scene_;
    Clock clock_;
    Hands hands_;
    std::vector<std::unique_ptr<Family>> families_;
    std::vector<std::string> initial_;   // per family: its state at registration (optional families only)
    std::vector<std::uint32_t> omittedVersion_;  // zero means a required family
    HandsOutput pending_;   // command results waiting for the next tick's result (not state)
};

// The world of a scene with every family the scene has data for, registered in the fixed tick order.
std::unique_ptr<World> build_world(std::shared_ptr<const Scene> scene, const std::array<Hand, 2>& hands,
                                   double rate_hz = DEFAULT_RATE_HZ);

}  // namespace resectionlab::physics
