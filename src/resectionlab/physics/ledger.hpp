// Where every label's material is: a read of the state the other families keep, for inspection between ticks. No
// family calls it, nothing here is state or publication, and it changes nothing.
//
// UNIT. One sub-sample of a source cell (1/64 of a voxel), the smallest amount the grid holds, counted in the rest
// frame, so neither deformation nor a body's motion changes an amount. Counts are integers: the identity
// start = attached + looseInside + extractedOutside + aspirated + inTransit + unresolved is exact or wrong.
//
// TWO SOURCES. What is still represented comes from the grid's masks; what left the grid comes from the running
// counters (grid, grasp and cutting). ``identityResidual`` is their disagreement.
//
// CONNECTED. Static material is split into face-connected fragments of retained sub-samples: within one bond group (a
// soft region, else a material class) and across a tie not yet released, plus the static bonds. The reader makes them
// itself on every call; the detachment law's own lists (which forget a held piece after one tick) are not read. A
// fragment is ANCHORED when it reaches the grid's edge or holds more than half of what is still there of a time-zero
// component, and, if it lies wholly beyond the skull, only when it did so at rest. A piece a rigid body carries is
// anchored only by a hinge or bond. Known limit: an isolated bond group whose larger part is cut away while still
// within the skull reads as attached until it is outside.
//
// PLACES. attached: anchored material, and a start flap the caller declares attached. looseInside / extractedOutside:
// a separated piece wholly within, or wholly beyond, the intact skull, where its body or the soft mesh has put it;
// extractedOutside also holds what ``extract`` took out. aspirated: what the CUSA took. inTransit: a separated piece a
// hand holds, and one lying across the skull. unresolved: everything else (the reasons below), never dropped:
//   cutByOtherLaw      a sharp edge, burr, fracture, puncture, tear or peel cleared it: no instrument took it away
//   unbooked           cleared outside the cutting and grasp counters (debris of a freed component, a scripted clear)
//   splitUnknown       the CUSA took from this label, but its share among the labels of one fragmentation kind was not
//                      kept (several labels of the kind also lost material another way)
//   anchorUnknown      a fragment of a time-zero component none of whose fragments is anchored
//   noSkull            a separated piece in a scene without rest bone: inside or outside cannot be told
//   undeclaredStartBody a start flap or parked bone nobody declared attached or extracted
//
// INSIDE THE SKULL. A point beyond the rest bone's box is outside. Within it, seen from the centroid of the rest bone,
// a point is outside only when rest bone lies between the two and none lies beyond the point. Removed, drilled and
// parked bone is still rest bone, so an opening is closed by the bone that was there, whatever its shape. Where the
// rule is unsure it says inside: down an open neck as far as the box, under facial bone, and in front of an outer wall
// seen past an inner ridge.
#pragma once

#include <array>
#include <cstdint>
#include <map>
#include <string>
#include <vector>

#include "grid.hpp"
#include "world.hpp"

namespace resectionlab::physics {

enum class Place : int { Attached = 0, LooseInside, ExtractedOutside, Aspirated, InTransit, Unresolved };
constexpr int PLACES = 6;
constexpr const char* PLACE_NAMES[PLACES] = {"attached", "looseInside", "extractedOutside", "aspirated", "inTransit",
                                             "unresolved"};
enum class Side : std::uint8_t { Unknown = 0, Inside = 1, Outside = 2 };

class IntactSkull {
public:
    explicit IntactSkull(const World& world);
    Side side(Vec3 point) const;
    std::int64_t cells() const { return count_; }
    Vec3 centre() const { return centre_; }   // RAS mm

private:
    bool meets(Vec3 from, Vec3 direction, double until) const;
    const Scene* scene_;
    std::vector<std::uint8_t> bone_;
    std::int64_t count_ = 0, low_[3] = {}, high_[3] = {};    // the rest bone's box, in cells
    Vec3 centre_, voxelCentre_;
};

struct LabelLedger {
    std::uint64_t rest = 0, start = 0;       // sub-samples at rest and when this world began (the preparation between)
    std::array<std::uint64_t, PLACES> at{};
    std::int64_t identityResidual = 0;       // start - sum(at)
};

struct LedgerBody {
    std::uint32_t id = 0;
    std::uint64_t samples = 0;
    std::string state;                       // attached, held, inside, outside, crossing, unknown
};

struct LedgerPiece {
    std::int64_t cell = -1;                  // its lowest node's cell
    std::uint64_t samples = 0;
    std::string state;                       // held, inside, outside, crossing, unknown, anchorUnknown
};

struct MaterialLedger {
    std::map<std::uint16_t, LabelLedger> labels;
    std::vector<LedgerPiece> pieces;         // static material that is not anchored
    // By reason, then label: the unresolved reasons above, and held and crossing (both inTransit).
    std::map<std::string, std::map<std::uint16_t, std::uint64_t>> reasons;
    std::map<std::int32_t, std::uint64_t> unsplitByKind;    // CUSA sub-samples of a kind whose label split is unknown
    std::uint64_t aspiratedTotal = 0;                        // every sub-sample the CUSA took, split or not
    std::vector<LedgerBody> bodies;
    std::vector<std::uint16_t> labelsWithoutDensity;         // their freed pieces stay in the grid and read as attached
    // The requested cells only: present sub-samples by place, and ``removed`` (start - present; its route is kept per
    // label, not per cell).
    struct Target { std::uint64_t start = 0, removed = 0; std::array<std::uint64_t, PLACES> at{}; };
    std::map<std::uint16_t, Target> target;
    std::int64_t skullCells = 0;
    Vec3 skullCentre;
};

// ``startBodies``: true for a start body id that was taken out (a parked bone flap), false for one still attached.
MaterialLedger material_ledger(World& world, const std::map<std::uint32_t, bool>& startBodies = {},
                               const std::vector<std::int64_t>& targetCells = {});

}  // namespace resectionlab::physics
