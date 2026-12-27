// The stroke query behind the Sandbox's Space key (unit Q1b): ``physics_clearance.choose_stroke`` on the live world.
//
// Read only: it takes the world by const reference, owns no state and writes nothing, so a runner may run it on the tick thread between two
// ticks (a mailbox request, like a snapshot) and answer from the state at that tick boundary without copying the world. It reads the hands,
// the material grid, the soft family, the grasp family and the contact parameters.
//
// What Python decides stays in Python, so that the numbers that reach the answer are NumPy's: the candidate axes of the stroke (``approaches``,
// ``quaternion_about``) are computed by the caller from the hand's pose as the caller last saw it and passed in with that pose. When the hand's
// pose at the boundary is not that pose (bit for bit) the answer is ``Stale`` and carries the pose, and the caller asks again.
// What the query computes (the samples of the capsule around the stroke, the first sample in the path of each axis, the feed along it
// against the other tools and the stiff anatomy) it computes with the operations, in the order, of ``choose_stroke_reference``:
// no fused multiply-add (the physics build forbids it), NumPy's einsum order for the point's depth along the axis (``p1*a1 + fma(p2, a2,
// p0*a0)``, found by experiment and checked against the reference on every captured query) and its sequential sums for norms and dots.
#pragma once

#include <cstdint>
#include <optional>
#include <string>
#include <vector>

#include "math.hpp"
#include "world.hpp"

namespace resectionlab::physics {

struct StrokeCandidate {
    Vec3 axis;          // toward the tissue
    Quat quaternion;    // ``quaternion_about(axis, hand quaternion)``
    double tiltDeg = 0.;
};

struct StrokeRequest {
    int slot = RIGHT;
    std::string instrument;
    Vec3 position, shaft;       // the hand's tool pose as the caller read it, and its shaft axis (``shaft_axis(quaternion)``)
    Quat quaternion;
    std::optional<double> amplitude, aspiration;   // the caller's settings over the hand's own
    std::vector<StrokeCandidate> candidates;       // in the order they are tried; axes excluded by the corridor are not here
};

struct StrokeAnswer {
    enum class Status : std::uint8_t { Stroke, Refused, Stale, Ambiguous };
    Status status = Status::Refused;
    std::string reason;
    std::size_t chosen = 0;
    double firstMm = 0., travelMm = 0.;
    std::string limit;           // empty: the feed ran to its limit
    Vec3 position;               // the hand's tool pose at the boundary (a stale answer, and ``start`` of a stroke)
    Quat quaternion;
    std::string instrument;
    // Development counters: cells in the capsule and built, points built, stiff gathers, sweep steps, native milliseconds.
    std::uint64_t cells = 0, builtCells = 0, points = 0, gathers = 0, steps = 0, axesTried = 0;
    double ms = 0.;
    double phaseMs[5] = {0., 0., 0., 0., 0.};   // set up, the capsule, axes (cells found, points tested), sweep, stiff gathers within it
};

StrokeAnswer stroke_query(const World& world, const StrokeRequest& request);

}  // namespace resectionlab::physics
