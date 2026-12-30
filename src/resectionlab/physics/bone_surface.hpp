// The smooth surface of the skull behind its voxels, for tools that slide on it (instrument number ``boneSurfaceRevision`` 2).
//
// The label grid shows bone as cubes. On a slope they make steps one voxel high, and a blade or an elevator drawn along the
// bone stops dead against each one; the scan shows no such steps, and the drawn bone has none. The surface used here is the
// half level of the bone's occupancy smoothed over SIGMA_MM: height(x) is the distance outward of it, normal(x) its outward
// direction. What stands on the wrong side of it moves to it:
//   * a bone sample at the outside of the skull is met on the surface, neither above it (a cube's corner) nor below;
//   * a sample of a covering layer below the surface (the space beside a step) is met just above it, so a blade on the bone
//     parts the layer down to the bone;
//   * a thin layer declared as the bone's cover (label property ``boneCover``: pericranium) has a smooth surface of its own,
//     found the same way from bone and cover together, for whatever slides on it; an edge cuts it like any tissue.
// Only the outer face is smoothed. A vault one or two millimetres thick would fade out of a surface made of the bone alone, so
// what lies inside it counts as solid here: every cell without bone that is nearer, by a way round the bone, to other tissue
// than to a label that lies outside the skull (label property ``outsideBone``). The inner face stays as the labels show it.
// Without such a label both faces are smoothed.
// Where bone has been cut (within REACH cells) the cut itself is the surface and nothing moves.
// Nothing here is state: heights are read from the scene's labels and the grid's edits, and kept per cell.
#pragma once

#include <cstdint>
#include <memory>
#include <mutex>
#include <optional>
#include <unordered_map>
#include <unordered_set>
#include <vector>

#include "grid.hpp"

namespace resectionlab::physics {

class BoneSurface {
public:
    static constexpr double SIGMA_MM = 1.5;
    static constexpr double POST_MM = .6;
    static constexpr double LIMIT_MM = 2.;   // a height is given within this of the surface

    BoneSurface(std::shared_ptr<const Scene> scene, const MaterialGrid& grid);
    static bool declared(const Scene& scene);

    bool hard(std::uint16_t label) const { return hard_[label]; }   // bone
    bool placed(std::uint16_t label) const { return hard_[label] || (cover_ && cover_->hard_[label]); }   // bone or its cover
    double half() const { return half_; }   // of a sample's width, mm
    // How far a rest-frame sample moves; nothing for one that stays. ``face``: the outward normal there of a sample that
    // makes the surface. A tool meets such samples as the flat face they stand for (contact.cpp), not as points: a blade's
    // tip is no wider than the gaps between them and would drop into each and stop. ``post``: how far behind that face the
    // sample is solid, POST_MM or to the middle of thinner bone: a longer one would stand out of the other face.
    Vec3 shift(const MaterialGrid& grid, std::int64_t cell, int sub, Vec3* face = nullptr, double* post = nullptr) const;
    // The height of a rest-frame point; none far from the surface or beside a cut in the bone.
    std::optional<double> height(const MaterialGrid& grid, Vec3 at, Vec3* normal = nullptr) const;
    // Direction only, beside an edit. This never supplies a height, contact or support.
    std::optional<Vec3> cut_normal(const MaterialGrid& grid, Vec3 at) const;

private:
    BoneSurface(std::shared_ptr<const Scene> scene, const MaterialGrid& grid, const BoneSurface* bare);   // of bone and its cover
    struct Node { double mm = 0.; bool known = false; };
    Node node(const MaterialGrid& grid, std::array<std::int64_t, 3> at, bool* edited) const;
    std::optional<double> interpolate(const MaterialGrid& grid, Vec3 at, Vec3* normal, bool* edited) const;
    void refresh(const MaterialGrid& grid) const;
    // Whether what became of an edited cell can change a height: only its first cut does, or its being whole again. ``cut``: those already cut.
    bool tells(const MaterialGrid& grid, std::int64_t cell, std::unordered_set<std::int64_t>& cut) const;
    Vec3 place(const MaterialGrid& grid, std::int64_t cell, int sub, Vec3* face, bool& usedCover) const;   // ``shift`` worked out
    double behind(const MaterialGrid& grid, Vec3 at, Vec3 normal) const;   // the ``post`` of a face
    bool exposed(const MaterialGrid& grid, std::int64_t cell, int sub) const;   // a face with nothing hard beside it

    bool solid(std::int64_t cell, std::uint16_t label) const { return hard_[label] || (inner_ && (*inner_)[static_cast<std::size_t>(cell)]); }
    void find_inner();

    std::shared_ptr<const Scene> scene_;
    std::shared_ptr<const std::vector<std::uint8_t>> inner_;   // by cell; none without a label outside the skull
    std::vector<std::uint8_t> hard_;
    std::unique_ptr<BoneSurface> cover_;   // of bone and cover together, where the scene has a cover
    std::vector<std::pair<std::array<std::int64_t, 3>, double>> kernel_;
    std::int64_t reach_ = 0;
    double half_ = 0.;
    mutable std::mutex lock_;
    mutable std::unordered_map<std::int64_t, Node> nodes_;
    // Whole cells of ``shift``, dropped at any edit of bone or cover.
    bool clearPlacements_ = false, allCoverPlacements_ = false, everyCut_ = false;
    mutable std::unordered_set<std::int64_t> cut_, placedCut_;
    struct Placed {
        std::array<Vec3, 64> move, face;
        std::array<double, 64> post{};
        bool usedCover = false;
    };
    mutable std::mutex placedLock_;
    mutable std::unordered_map<std::int64_t, std::unique_ptr<Placed>> placed_;
    mutable std::uint64_t placedRevision_ = 0;
    mutable std::uint64_t revision_ = 0;
};

}  // namespace resectionlab::physics
