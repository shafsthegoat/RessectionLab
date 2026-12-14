// Resident rigid bodies (R1). RAS+ mm, kg, s. Body-frame inertia in kg mm², world-frame angular momentum
// in kg mm²/s. The public load and report interfaces use SI: 1 N = 1000 kg mm/s², 1 N m = 1e6 kg mm²/s².
// Shapes are local to the centre of mass. A sphere is a capsule of zero segment length.
#pragma once

#include "grid.hpp"

#include <map>

namespace resectionlab::physics {

using Tensor = std::array<Vec3, 3>;    // symmetric, row major
enum class Motion : std::uint8_t { Dynamic, Static, Kinematic };

struct RigidBody {
    std::uint32_t id = 0;
    Motion motion = Motion::Dynamic;
    double mass = 1., restitution = 0., friction = 0.;
    Tensor inertia{{{1,0,0}, {0,1,0}, {0,0,1}}}, inverse{};
    Pose pose;
    Vec3 velocity, momentum;          // linear velocity and angular momentum about the centre
    Vec3 force, torque;               // N, N m, accumulated until the next tick
    std::optional<Pose> target;
    std::vector<Solid> parts;
    std::optional<Vec3> plane;       // outward normal for a static half-space through pose.position
    double radius = 0., rotatingRadius = 0.;  // derived bounds
    double quietSeconds = 0.;
    bool asleep = false, gridSupport = false;
    std::vector<CellBits> cells;     // retained masks at detachment, ascending source ids

    Vec3 omega() const;
    Vec3 apply_inverse(Vec3 v) const;
    void set_omega(Vec3 v);
    double kinetic_j() const;
};

struct RigidImpulse {
    std::uint32_t a, b;
    Vec3 point, impulseNs;          // impulse on a, b receives its opposite
    bool external;
};

struct Hinge {
    std::uint32_t child = 0, parent = 0;   // parent 0 is the world
    Vec3 anchor, pivot, axis;              // anchor in child frame, pivot and axis in parent frame
    Quat initial;
    double lower = 0., upper = 0., frictionNm = 0.;
    double angle = 0., speed = 0., initialAlpha = 0.;
    Vec3 forceN, torqueNm;                 // tick mean on child, torque about the pivot
};

class Rigid final : public Family {
public:
    explicit Rigid(World& world);
    std::string name() const override { return "rigid"; }
    std::uint32_t version() const override { return 4; }
    void save(Writer&) const override;
    void load(Reader&, std::uint32_t) override;
    void after_hands(World&, double dt) override;
    void publish(World&, Publication&, std::uint64_t revision, bool full) override;

    void set_substep(double seconds);
    void add(RigidBody body, Vec3 angularVelocity = {});
    // Densities in kg/m³ by label. Optional relocated centre in RAS mm. remove() returns the
    // source cells to static ownership; clear the grid masks separately for permanent excision.
    void make_body_from_cells(std::uint32_t id, std::vector<std::int64_t> cells,
                              const std::map<std::uint16_t,double>& densities, std::optional<Vec3> position = {},
                              Vec3 velocity = {}, double restitution = 0., double friction = 0.);
    void add_hinge(std::uint32_t id, std::uint32_t child, Vec3 pivot, Vec3 axis, std::uint32_t parent = 0,
                   double lower = -1e30, double upper = 1e30, double frictionNm = 0.);
    void remove_hinge(std::uint32_t id);
    const Hinge& hinge(std::uint32_t id) const { return hinges_.at(id); }
    void add_plane(std::uint32_t id, Vec3 point, Vec3 normal);
    const std::vector<RigidImpulse>& impulses() const { return impulses_; }
    double deepest() const { return deepest_; }
    void remove(std::uint32_t id);
    const RigidBody& body(std::uint32_t id) const { return bodies_.at(id); }
    void load_body(std::uint32_t id, Vec3 forceN, Vec3 torqueNm);
    void target(std::uint32_t id, Pose pose);
    const auto& bodies() const { return bodies_; }
    bool linked(std::uint32_t id) const {
        for (const auto& [key, joint] : hinges_)
            if (joint.child == id || joint.parent == id) return true;
        return false;
    }
    // The grip owns a free body's kinematic target until release. Preserve its release velocity.
    void set_gripped(std::uint32_t id, bool held) {
        auto& b = bodies_.at(id);
        b.motion = held ? Motion::Kinematic : Motion::Dynamic;
        b.target.reset();
        b.asleep = false;
        b.quietSeconds = 0.;
    }

private:
    struct GridCache {
        bool valid = false;
        std::uint64_t revision = 0;
        std::array<std::int64_t,3> lo{}, hi{};
        RigidBody body;
    };
    std::map<std::uint32_t, GridCache> anatomy_;   // derived, never archived
    RigidBody& anatomy(const RigidBody&, double seconds, const MaterialGrid&);
    std::map<std::uint32_t, Hinge> hinges_;
    void constrain(double duration, bool first = false);
    void align(double h);
    void collide(double seconds);
    double deepest_ = 0.;
    std::vector<RigidImpulse> impulses_;
    World& world_;
    std::uint32_t steps_;
    std::map<std::uint32_t, RigidBody> bodies_;
    using Row = std::array<double, 13>;
    std::map<std::uint32_t, Row> published_;
};

}  // namespace resectionlab::physics
