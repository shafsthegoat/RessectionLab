// A STAY: an elastic line from a bite in tissue to an instrument that a hand draws or a self-retaining arm carries
// (grasp.hpp PlacedTool). It holds what it is hooked into against the tissue's own spring, with no hand in the field. The law
// knows a bite, a line and its numbers, not what it retracts.
//
// LINE. Natural length L0 (mm) and axial stiffness EA (N, the pull per unit stretch): tension EA (length - L0) / L0, never a
// push (over at least 3 mm: a shorter line gives as one of 3 mm). It is straight and has no weight. In the hand it is paid
// out so that it pulls ``stayPullN`` (the hand's own ``stayPullN`` where the goal gives one). Parked on the arm it keeps the
// natural length it has at that moment, and so its pull. The bite takes the tension as springs shared evenly by its points (soft.hpp HoldSpring); ``force`` is what the
// tissue really bore in the last solved tick, which differs from the tension while the tissue moves. ``stayMassKg``, the
// hook, adds its weight. The arm bears the tension and gives way above its own limit (grasp.cpp).
//
// COMMANDS of an instrument with ``stayStiffnessN`` (grasp.cpp hands them over; its jaws carry the hook and grip nothing):
//   apply    a bite at the tip. Moving the hand then draws the tissue after it. Again, with the line in the hand: it lets go,
//            and the tissue springs back by itself.
//   hold     the self-retaining arm takes the instrument, as any other, and the line with it: the hand is free.
//   release  off the arm: back into the hand, the line still drawn. In the hand: it lets go.
//
// TRANSFER. Off its arm the line pulled ``stayPullN`` at once, whatever it had pulled there, and the tissue moved though no hand
// did. ``stayTransferRevision`` 2: it keeps its length in the hand, so the hand first bears what the arm bore and the pull changes
// as the hand moves, up to ``stayPullN`` (or what the arm bore, if that was more), from where it is paid out. On the arm again it
// keeps that length. An instrument that carries a line is taken where it stands (place), not released from afar (``ON_ITS_ARM``).
//
// BITE. The retained sub-samples nearest each cell's middle within ``stayBiteRadiusMm`` of the tip, in one connected piece of
// one layer. Each point holds its label's ``stayPurchaseN`` (N that a bite wholly in that label holds; absent: nothing) times
// its share of what the bite gathered, or of half a ball of that radius where the bite gathered less. ``stayBiteRevision`` 2
// takes the tissue nearest the tip, as much as that half ball, from up to 1.5 times the radius. The skin of a scan is rough by a
// millimetre, and under 1 the same bite held 9 to 20 N at places 4 mm apart, for no reason that the operator could see.
//
// ENDS. A line begins no tick with more pull than it and its bite hold. One that asks for more ends with that tick, unless the
// tissue came after it and took away half of the pull or more. One whose bite bore more ends as well: the tissue was moved away
// from it. ``LINE_BROKE`` above ``stayStrengthN``, ``BITE_PULLED_OUT`` above what is left of the bite. ``BITE_CUT_AWAY``: nothing
// is left of it. ``LINE_CUT``: a sharp edge meets the line. ``LINE_DROPPED``: the instrument that held its end is gone.
//
// NOT MODELLED: the hook has no body; the line meets no tool but a sharp edge and wraps round nothing (the arm does not take
// one that runs through hard material, ``LINE_BLOCKED``).
//
// STATE (archived; the family is optional, so a world without a stay writes nothing): the lines, the next id, and the hands'
// apply of the last tick (one press is one bite).
#pragma once

#include <algorithm>
#include <array>
#include <string>
#include <vector>

#include "attach.hpp"

namespace resectionlab::physics {

constexpr const char* FIELD_STAYS = "staysV1";

// A line in the hand comes up to its pull over this length, and a parked line that is shorter gives as one of this length.
constexpr double SHORTEST_MM = 3.;

struct StayLine {
    std::uint32_t id = 0;
    std::string instrument;
    int hand = 0;                 // the hand that has the instrument, or parked it
    std::uint64_t arm = 0;        // the parked instrument that carries the end (PlacedTool::id); 0: the hand has it
    std::vector<Anchor> points;   // of the bite
    std::vector<double> holds;    // N, by point
    Vec3 at, end;                 // the middle of the bite; the instrument's tip
    double stiffness = 0., pull = 0., strength = 0., mass = 0.;
    double slack = 0.;            // L0, mm; 0: the hand pays the line out as it goes
    double give() const { return std::max(slack, SHORTEST_MM) / stiffness; }   // of a parked line, mm per N
    double tension = 0.;
    double asked = 0.;            // derived: the tension that this tick's solve began with
    Vec3 force;                   // N on the tissue, last solved tick
};

struct PlacedTool;

class Stay final : public Family {
public:
    explicit Stay(const Scene& scene) : scene_(scene) {}
    // Whether the scene has such an instrument: held tissue is then solved wherever the tools are.
    static bool declared(const Scene&);
    std::string name() const override { return "stay"; }
    std::uint32_t version() const override { return 1; }
    void save(Writer&) const override;
    void load(Reader&, std::uint32_t version) override;
    void restored(World&) override { published_ = false; }
    void before_hands(World&, double dt) override;
    void after_families(World&, double dt) override;
    void publish(World&, Publication&, std::uint64_t revision, bool full) override;
    // The hand's control this tick (nullptr: none). True when its instrument is one of these and the jaws do nothing.
    bool command(World&, int slot, Outcome*);
    const std::vector<StayLine>& lines() const { return lines_; }
    bool in_hand(int slot) const;
    // The line a parked instrument carries (nullptr: none), and what it pulls that instrument with now (N).
    const StayLine* carried(std::uint64_t placedId) const;
    Vec3 pull_on(World&, const PlacedTool&) const;

private:
    std::string take_bite(World&, int slot, StayLine&) const;
    Vec3 middle(World&, const StayLine&) const;
    bool follow(World&, StayLine&) const;
    void load_tissue(World&, const StayLine&) const;
    void free_tissue(World&, const StayLine&) const;
    void end(World&, std::size_t line, int slot, const char* reason);
    const Scene& scene_;
    std::vector<StayLine> lines_;
    std::uint32_t next_ = 1;
    std::array<bool, 2> pressed_{};
    bool published_ = false;      // derived: a reader has rows to replace
};

}  // namespace resectionlab::physics
