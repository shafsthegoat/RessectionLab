// Phase 2c. Attachments live in the world, never in a goal. Contact has already placed the tool when
// these constraints are submitted. The soft and rigid families solve them in that same tick.
//
// ASSUMED (scene instrument numbers, N and mm): gripForceCapN 1, gripStiffnessNPerMm 0.1 across the whole patch (revision 1
// and apertureRevision 2), jawClosingSpeedMmPerSecond 20 (revision 2), and gripFriction 0.5 of every label. No measured
// closing force of these forceps and no friction of steel on brain or tumour was found (searched 2026-12-27). For scale
// only: forces of bipolar forceps on cadaver brain while dissecting peaked at 1.35 N, most stayed below 0.3 N (PMID
// 25862106), and those are loads on the tool, not between its jaws. gripForceN on the hand can reduce the cap. The weakest
// interface sets the Coulomb limit. Revision 1: slip releases.
// Tensile failure uses each soft region's own threshold. A zero threshold disables that law.
//
// GRIP REVISION 2 (opt-in, archive 7). The jaws hold the material between them along their whole length, in any layer:
// friction and tear strain are the held label's and region's own. Revision 1 holds what lies between the two tip discs.
// They close at their speed, push the air out from between them and press the material until its own stiffness bears their
// force (Grasp::press): an incompressible Ogden block of the region's modulus with the exponent -19.0 of human cortex (Budday
// et al. 2017, Table 7, all modes together), ASSUMED for every other tissue. That opening is the hand's. Only what both jaws
// press is held. The force they then close with, at most the clamp, sets every limit, and the shear of the pressed block is
// the stiffness of the grip. A patch that loses a part is pressed on again in that tick.
// A grasp with a stroke reaches ahead with open jaws. They close where it ends, or where bone, a tool or the limit of the
// hand stops it, and open again when nothing is between them. Revision 1 shuts them first and drives them in shut.
// Held soft tissue whose last attachment goes becomes a rigid body in that tick (attach.hpp) and the grip passes to it.
// Other pieces that lie between the jaws with it keep them apart until they have dropped out: it is held against that stack.
// A held body stays dynamic: the grip draws it (rigid.hpp GripDrive) with the same patch stiffness, so bone, tissue and
// other tools stop it. Revision 1 moves it as a kinematic body through all of them. What no soft region holds (bone) does
// not give way between the jaws and yields as the hand does (contact.hpp Coupling). An instrument stays kinematic.
// Jaws pass on no more than limit_of (grasp.cpp): the clamp C along the closing direction, across it C times the friction of
// one face (and never a shear beyond the faces' reach), about it the friction couple of the patch, tilting it C times its
// mean radius. The solves apply them, soft.hpp HoldLimit for tissue and GripDrive for a body, so nothing is moved by more
// than that. Beyond them the jaws slide on what they hold, sample by sample out of their faces, until they hold nothing:
// GRIP_SLIP. A stretch that asks more than C along the closing direction opens them: CLAMP_FORCE_LIMIT. Only the uncoupled
// soft step does this. The paired block solve of couplingRevision 3 takes the springs without limits, and the grip gives way
// after it.
// The jaws stand in the dent they press into a held body, whose shape stays its own. Let go, they may leave that dent but come
// no deeper: every pair of shapes touches again at the depth it has at the start of the tick.
#pragma once

#include <functional>
#include <map>
#include <set>

#include "attach.hpp"

namespace resectionlab::physics {

struct GripPoint {
    std::int64_t cell;
    int sub, region;                 // -1 region: fixed anatomy or the held body, -2: another piece between the jaws with it
    Vec3 local;                      // material point in the tool's frame at acquisition
    double shift = 0.;               // mm along the closing direction from there to where the jaws have pressed it
};

struct Grip {
    std::string kind, instrument, material, reason;
    Vec3 reaction, axis;             // force on tool in RAS N, closing direction in tool coordinates
    double thickness = 0., stiffness = 0., clamp = 0., friction = 0., tangential = 0.;
    // Assumed research defaults: maxVacuumKPa 40, sealLeakFraction .1, sealGapMm .6 sample
    // spacings, suctionStiffnessNPerMm EA/a. A broken seal requires cycling the drive.
    double vacuumLimit = 0., leak = 0., punch = 0.;
    double strain = 0., tearLimit = 0.;
    // Revision 2, of the last step. ``reaction`` is what the jaws passed on. ``demand`` is what they would have had to pass on
    // to hold without sliding. ``moment`` (N mm) goes with the reaction: about the closing direction and tilting the patch.
    Vec3 demand, moment;
    double lag = 0., slid = 0.;      // mm: the stretch between jaws and material, and how far they slid on it in the step
    double asked = 0., bears = 0.;   // the opening commanded, and the force on each jaw at ``thickness``, the one they have
    bool closing = false;            // this tick: they do not bear their whole force yet and go on
    std::uint32_t body = 0;
    Pose relative;
    std::vector<GripPoint> points, beside;   // held; between the jaws, but not pressed by both of them
    bool holding() const { return !kind.empty(); }
    Vec3 at(const GripPoint& p) const { return p.local+p.shift*axis; }
};

// An arm carries a tool independently of either hand. The archived id survives handoff.
// holdingForceN (5 N), armMobilityMmPerNs (100 mm/(N s)) and pickupRadiusMm (3 mm)
// are assumed research instrument numbers. Overload yields along the reaction at up to the steering cap.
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
    void set_grip_revision(std::uint32_t revision);
    std::uint32_t grip_revision() const { return revision_ >= 6 ? 2 : 1; }
    bool whole_jaw() const { return revision_ >= 6; }
    // The jaws of ``slot`` do not collide with the body they hold. From one they have let go they may leave the dent they stand
    // in, but come no deeper (Rigid::dents_).
    bool passes(int slot, std::uint32_t body) const { return body && grips_[slot].body == body; }
    const std::vector<std::uint32_t>& leaving(int slot) const { return leaving_[slot]; }
    // Which of the pieces that have just come free (retained samples by source cell) goes with each hand's jaws: the one with
    // most of the patch between them, unless attached tissue has more. -1: none, the jaws keep the attached rest.
    std::array<int, 2> takers(const std::vector<const std::map<std::int64_t, std::uint64_t>*>& pieces) const;
    bool sucks(const std::map<std::int64_t, std::uint64_t>& bits) const;
    // The grip of each hand that ``takes`` the new body passes to it. Out of the other hand's jaws its samples go.
    void hand_over(World&, std::uint32_t body, std::array<bool, 2> takes);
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
    bool reaching(World&, int slot) const;
    void release(World&, int slot, const std::string& reason, const char* ending = "RELEASED");
    void weakest(Grip&, const MaterialGrid&) const;
    void keep(World&, int slot, const std::function<bool(const GripPoint&)>& ours);
    void slide(World&, int slot, Vec3 back, Vec3 turn, Vec3 at);
    void faces(World&, int slot);
    void press(World&, int slot, Grip&, double next) const;
    bool stacked(World&, int slot, Grip&) const;
    bool pinches(const Grip& g) const { return whole_jaw() && g.kind == "jaw" && !admitted(g) && !(g.body && g.points.empty()); }
    double closing_speed(const std::string& instrument) const;
    double clamp(World&, int slot) const;
    std::string close(World&, int slot, double previous, bool bodiesOnly = false);
    // The contact step's pressure stops the jaws on this patch (apertureRevision 2), not the patch's own size.
    bool admitted(const Grip&) const;
    void suction(World&, int slot);
    void constrain(World&, int slot, double dt);
    bool pick_up(World&, int slot);
    const Scene& scene_;
    std::array<Grip, 2> grips_;
    std::array<bool, 2> reaching_{}, closing_{};   // this tick only
    std::array<double, 2> asked_{};            // and the opening commanded in it
    std::array<double, 2> opened_{};           // revision 2: the opening from which closing jaws have started, 0: they do not close
    std::array<std::vector<std::uint32_t>, 2> leaving_;   // revision 2: the bodies each hand let go of and has not cleared
    std::uint64_t tears_ = 0, nextId_ = 1;
    std::vector<PlacedTool> placed_;
    std::map<std::uint16_t, std::uint64_t> extracted_;  // sub-samples by label
    std::array<std::uint32_t, 2> carried_{};
    std::array<const ToolShape*,2> previousShape_{};
    std::array<double, 2> previous_{};  // scratch for this tick only
};

}  // namespace resectionlab::physics
