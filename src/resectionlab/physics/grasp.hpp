// Phase 2c. Attachments live in the world, never in a goal. Contact has already placed the tool when
// these constraints are submitted. The soft and rigid families solve them in that same tick.
//
// Research assumptions (scene instrument numbers, N and mm): gripForceCapN 1, gripStiffnessNPerMm
// 0.1 across the whole patch. gripForceN on the hand can reduce that cap. Per-label gripFriction
// defaults to 0.5. The weakest interface sets the Coulomb limit. Slip releases without creep.
// Tensile failure uses each soft region's own threshold. A zero threshold disables that law.
#pragma once

#include <functional>
#include <map>
#include <set>

#include "attach.hpp"

namespace resectionlab::physics {

// A retained sub-sample where it now is (region -1: outside the solve, where the scan has it).
struct NearSample {
    std::int64_t cell;
    int sub, region;
    Vec3 position;
};
// The retained, unowned material within ``radius`` mm of ``centre``, by ascending cell.
std::vector<NearSample> near_samples(World&, Vec3 centre, double radius);

struct GripPoint {
    std::int64_t cell;
    int sub, region;                 // -1 region: fixed anatomy or a body
    Vec3 local;                      // material point in the tool's frame at acquisition
};

struct Grip {
    std::string kind, instrument, material, reason;
    Vec3 reaction, axis;             // force on tool in RAS N, closing direction in tool coordinates
    double thickness = 0., stiffness = 0., clamp = 0., friction = 0., tangential = 0.;
    // Assumed research defaults: maxVacuumKPa 40, sealLeakFraction .1, sealGapMm .6 sample
    // spacings, suctionStiffnessNPerMm EA/a. A broken seal requires cycling the drive.
    double vacuumLimit = 0., leak = 0., punch = 0.;
    double strain = 0., tearLimit = 0.;
    std::uint32_t body = 0;
    Pose relative;
    std::vector<GripPoint> points;
    bool holding() const { return !kind.empty(); }
};

// An arm carries a tool independently of either hand. The archived id survives handoff.
// holdingForceN (5 N), armMobilityMmPerNs (100 mm/(N s)) and pickupRadiusMm (3 mm)
// are assumed research instrument numbers. Overload yields along the reaction at up to the steering cap.
// One that carries a line (stay.hpp) slides on to 95 % of its limit once it slips and then stands (ASSUMED: sliding friction
// is below static). Stopping at the limit itself, it crept for minutes with the tissue it holds behind it.
constexpr double ARM_SLIDES_AT = .95;
struct PlacedTool {
    std::uint64_t id = 0;
    std::string instrument;
    int owner = 0;
    bool attached = true, yielded = false;
    Pose pose;
    double aperture = 0., limit = 0.;
    Vec3 reaction;
};

struct PlacedClamp {
    std::uint64_t id;
    Anchor a, b;
    Vec3 centre, axis;
    double radius, force;
};

class Grasp final : public Family {
public:
    explicit Grasp(const Scene& scene) : scene_(scene) {}
    std::string name() const override { return "grasp"; }
    std::uint32_t version() const override { return revision_; }
    double clamp_pressure_pa(Vec3 at) const;
    const auto& clamps() const { return clamps_; }
    void save(Writer&) const override;
    void load(Reader&, std::uint32_t) override;
    void before_hands(World&, double) override;
    void after_hands(World&, double) override;
    void after_families(World&, double) override;
    const Grip& hand(int slot) const { return grips_.at(slot); }
    std::string extract(World&, int slot, Outcome&);
    const auto& extracted() const { return extracted_; }
    void let_go(World&, int slot);
    void exchanged(World&, int slot);
    // The hand opens (``letGo`` with ``handBack``): a mounted instrument stays on its arm, one that holds tissue aside stays in
    // the hand (``reason``). False: neither, the tool is dropped as before.
    bool leave(World&, int slot, std::string& reason);
    void prepare_carry(World&, double dt);
    void prepare_contact(World&, double dt);
    // P3c. Limit jaw travel on captured free material before contact assembles
    // its rows. Grip load includes the same hand's pressure on that component.
    bool seat_jaws(World&, int slot);
    double prior_opening(int slot, const ToolShape& shape, double fallback) const {
        return previousShape_[slot] == &shape ? previous_[slot] : fallback;
    }
    std::function<double(double)> closing_load(World&, int slot, double opened) const;
    void set_opening(World&, int slot, double aperture);
    const auto& placed() const { return placed_; }
    const PlacedTool* attached(int slot) const;
    std::uint64_t tears() const { return tears_; }
    // The distributed spring patch uses the element strain for both release and damage.
    bool loaded(int region, std::int64_t gid) const { return loaded_.count({region, gid}) != 0; }

private:
    std::set<std::pair<int, std::int64_t>> loaded_;  // this solve, including the breaking tick
    std::uint32_t revision_ = 5;
    std::vector<PlacedClamp> clamps_;
    void close_devices(World&);
    bool deploy(World&, int slot, Outcome&);
    void release(World&, int slot, const std::string& reason, const char* ending = "RELEASED");
    std::string close(World&, int slot, double previous, bool bodiesOnly = false);
    void suction(World&, int slot);
    void constrain(World&, int slot, double dt);
    bool pick_up(World&, int slot);
    const Scene& scene_;
    std::array<Grip, 2> grips_;
    std::uint64_t tears_ = 0, nextId_ = 1;
    std::vector<PlacedTool> placed_;
    std::map<std::uint16_t, std::uint64_t> extracted_;  // sub-samples by label
    std::array<std::uint32_t, 2> carried_{};
    std::array<const ToolShape*,2> previousShape_{};
    std::array<double, 2> previous_{};  // scratch for this tick only
};

}  // namespace resectionlab::physics
