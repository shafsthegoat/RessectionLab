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
    bool asleep = false;

    Vec3 omega() const;
    Vec3 apply_inverse(Vec3 v) const;
    void set_omega(Vec3 v);
    double kinetic_j() const;
};

class Rigid final : public Family {
public:
    explicit Rigid(World& world);
    std::string name() const override { return "rigid"; }
    std::uint32_t version() const override { return 1; }
    void save(Writer&) const override;
    void load(Reader&, std::uint32_t) override;
    void after_hands(World&, double dt) override;
    void publish(World&, Publication&, std::uint64_t revision, bool full) override;

    void set_substep(double seconds);
    void add(RigidBody body, Vec3 angularVelocity = {});
    void remove(std::uint32_t id);
    const RigidBody& body(std::uint32_t id) const { return bodies_.at(id); }
    void load_body(std::uint32_t id, Vec3 forceN, Vec3 torqueNm);
    void target(std::uint32_t id, Pose pose);

private:
    World& world_;
    std::uint32_t steps_;
    std::map<std::uint32_t, RigidBody> bodies_;
    using Row = std::array<double, 13>;
    std::map<std::uint32_t, Row> published_;
};

}  // namespace resectionlab::physics
