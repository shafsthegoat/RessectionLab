// The way query (W3): a straight way of a posed tool, swept against the tissue as it is now.
//
// ``physics_clearance.surface_clearance`` sweeps a tool along a Bring's way against the material grid at REST (soft cells where they were
// cut from), on a restored copy of the world, in Python. A hold, a sag or a neighbour's retraction moves the soft tissue, so a way that
// grid calls clear can be blocked and one it calls blocked can be open. This query answers the same question against the soft family's
// deformed sample positions, the stiff grid, the other hand's tool and every placed instrument, on the tick thread at a tick boundary
// (``Runner::read_world``, like the stroke query): read only, no copy of the world, no Python.
//
// The way runs from ``start`` along ``axis`` for ``lengthMm`` (the tool comes in from outside, so the first contact is the first along it),
// the tool posed at ``quaternion`` throughout, in steps of at most ``stepMm`` (the contact search skin, .5 mm). A sample of the grid is
// "in" a capsule row by the row's radius less the sample's distance from the row's segment; stiff classes are bone, vessel and membrane,
// every other class is soft. The parts more than 70 mm from the tip (the handle) meet stiff samples only, on a way the rest leaves clear. Moved bodies contribute at their posed samples only. Their cells at rest are left out.
#pragma once

#include <cstdint>
#include <string>
#include <vector>

#include "math.hpp"
#include "world.hpp"

namespace resectionlab::physics {

struct WayRequest {
    int slot = RIGHT;
    Vec3 start, axis;              // the tool's position at the outer end of the way, and the way's direction (toward the tissue)
    Quat quaternion;               // the pose's orientation (``quaternion_about(axis, roll)``)
    double lengthMm = 0.;
    double stepMm = .5;
    double toolMarginMm = 1.;      // another tool closer than this blocks (the surface query's ``CLEARANCE_MARGIN_MM``)
    double blockMm = .7;           // stiff (and, unless ``softYields``, soft) material deeper than this blocks (``ROUTE_PENETRATION_MM``)
    double touchMm = .1;           // where a tool is said to touch (``SOFT_TOUCH_MM``)
    bool softYields = false;       // soft material is recorded, not blocking
    bool deformed = true;          // soft samples at their deformed position (the tissue as it is now); false: at rest (the planner's own geometry)
};

struct WayAnswer {
    enum class Status : std::uint8_t { Ok, Refused };
    Status status = Status::Refused;
    std::string reason;
    bool clear = true;
    // The first blocker along the way, as the tool comes in: kind "tool", "stiff" or "soft"; ``blockedAtMm`` is the distance along the way from
    // ``start``; ``name`` is the other instrument's name for a tool, ``label`` the scene label of the cell for material.
    std::string blockKind, name;
    std::uint16_t label = 0;
    double blockedAtMm = -1.;
    // The first touch of soft and of stiff material (depth beyond ``touchMm``), distance along the way, -1 when none; with the deepest reach.
    double firstSoftMm = -1., firstStiffMm = -1.;
    std::uint16_t firstSoftLabel = 0, firstStiffLabel = 0;
    // The winning sample at each reported depth. Observation only, never world state.
    struct Witness { std::int64_t cell = -1; Vec3 ras{}; };
    Witness firstSoft, firstStiff, block;
    double maxSoftMm = 0., maxStiffMm = 0.;
    double minGapMm = 0.;          // smallest gap to another tool over the way (infinity when none)
    // Development counters.
    std::uint64_t cells = 0, samples = 0, softSamples = 0, steps = 0;
    double ms = 0.;
    double phaseMs[3] = {0., 0., 0.};   // gather, deformed positions, sweep
};

WayAnswer way_query(const World& world, const WayRequest& request);

}  // namespace resectionlab::physics
