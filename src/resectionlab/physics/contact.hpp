// Contact between instrument solids and anatomy, with the hand as a force-limited driver (phase 2, unit P2a).
//
// THE HAND AS A DRIVER. ``Hand::position``/``quaternion`` is the COMMANDED pose: the goal's steering law integrates it
// unchanged. The tool has its own ACTUAL pose (this family's state). The hand pulls the tool toward the command through
// a translational spring k (N/mm) and a rotational spring kr (N mm/rad), each limited by a cap (N, N mm). Parameters
// come from the instrument's scene entry (``couplingStiffnessNPerMm``, ``couplingForceCapN``,
// ``couplingRotationalStiffnessNmmPerRad``, ``couplingTorqueCapNmm``; assumed-research defaults 2, 10, 1000, 150).
// When the coupling reaches its cap, the command is held at the cap's offset from the tool (it never runs away, so
// releasing responds at once) and the hand's control of the tick is reported partial with ``CONTACT_FORCE_LIMIT``.
//
// STIFF ANATOMY: every retained sub-sample of a static cell (grid owner 0) that is not soft tissue of an active soft
// region (bone, dura, scalp, vessels, soft tissue outside the active set). Cells owned by a moved body are not where
// the grid holds them (a folded flap, a parked bone flap) and are no obstacle until rigid bodies carry them. Each tick
// the tool moves from its actual pose toward its target in substeps of at most min(r_min / 4, 0.1 mm) of the farthest
// tool point's travel; at a substep that would push a sub-sample deeper than the tolerance into a tool solid, the
// motion component into the contact normal is removed (frictionless sliding), else the step is bisected and the sweep
// stops. The other hand's capsules are an obstacle the same way (stop, no sliding).
//
// SOFT TISSUE: retained surface sub-samples (a face neighbour sub-sample is empty, or belongs to a moved body) of
// cells of an active soft region near the tool, at their deformed positions, give one ``ContactRow`` each when within
// ``rowMarginMm`` of a tool solid: normal = the solid's outward normal at the sample, gap = clearance - n . u, penalty
// stiffness = coefficient * E_inst / s * s^2 (E_inst the region's largest instantaneous Young's modulus, s the
// sub-sample spacing): the penalty is ``coefficient`` times stiffer than a slab of tissue one sub-sample thick, so the
// tissue, not the penalty, sets the force. Rows beyond ``rowBudget`` per hand are merged per source cell. After the
// solve (``after_families``) the row forces give the tissue's reaction on the tool; the next tick places the tool
// where the hand's spring balances it along the reaction direction, with the tissue's measured secant stiffness K
// (a damped admittance, gain k / (k + K)), and stops its advance where the reaction reaches the cap.
//
// No rule names an instrument or a material: the inputs are the tool's solids (T1 capsules and exact tubes), the
// grid's occupancy and owners, the soft regions and their solve, and the coupling parameters.
#pragma once

#include <array>
#include <cstdint>
#include <limits>
#include <memory>
#include <optional>
#include <string>
#include <vector>

#include "grid.hpp"
#include "hands.hpp"
#include "world.hpp"

namespace resectionlab::physics {

class Soft;
struct ContactRow;

constexpr const char* CONTACT_FORCE_LIMIT = "CONTACT_FORCE_LIMIT";

struct Coupling {
    double stiffness = 2.;          // N/mm
    double forceCap = 10.;          // N
    double rotStiffness = 1000.;    // N mm / rad
    double torqueCap = 150.;        // N mm
};
// The coupling of an instrument's scene entry (defaults above for absent keys).
Coupling coupling_of(const InstrumentEntry* entry);

struct ContactParameters {
    double stiffToleranceMm = .05;    // sweep target for stiff penetration (the gate is 0.1 mm)
    double rowMarginMm = .5;          // soft rows for samples closer than this to a tool solid
    double searchMarginMm = 8.;       // rest-frame search radius of soft samples around the tool solids
    double penaltyCoefficient = 25.;  // penalty per area = coefficient * E_inst / sub-sample spacing
    std::int64_t rowBudget = 1024;    // rows per hand; above it rows merge per source cell
    bool autoRegion = true;           // declare the soft regions' active box around a moving tool tip
    Vec3 regionHalfMm{12., 12., 12.};
    double recentreMm = 4.;           // re-declare when the tip leaves the box centre by more (per axis)
};

// One solid of a posed tool: a capsule or a flat-ended cylinder (closed, or open with an inner radius; tool_solids
// closes every bore for contact).
struct ToolSolid {
    bool tube = false;
    Vec3 a, b;                        // capsule segment, or tube axis start -> flat distal face
    double radius = 0., inner = 0.;   // inner > 0: open bore
};
// Signed clearance of ``p`` from the solid (negative inside) and the solid's outward unit normal toward ``p``.
double clearance(const ToolSolid& s, Vec3 p, Vec3* normal);
std::vector<ToolSolid> tool_solids(const ToolShape& shape, const Pose& pose, double aperture);

struct HandContact {
    // state
    bool tracking = false;            // the actual pose is meaningful (an inserted tool)
    std::string instrument;
    Pose actual;
    Vec3 softForce, softTorque;       // the tissue's reaction on the tool at the last solve (N, N mm about the tip)
    double stiffnessEstimate = 0.;    // N/mm along the reaction (secant)
    double lastPush = 0.;             // the reaction magnitude at the last solve
    Vec3 lastPosition;                // the tool's position at the last solve
    bool lastPushValid = false;
    std::uint64_t movedTick = 0;      // the clock tick of the tool's last motion (box choice)
    // reports of the last tick (archived so a restored world reports identically)
    Vec3 force, torque;               // the hand's force and torque on the tool = the tool's on anatomy (N, N mm)
    Vec3 offset;                      // command - actual (mm)
    double offsetAngle = 0.;          // rad
    bool contact = false, limited = false, stiff = false, soft = false, tool = false;
    std::uint32_t classes = 0;        // bit per grid material class touched
    double deepestStiffMm = 0.;       // deepest stiff sub-sample penetration at the actual pose
    std::int32_t rows = 0, mergedRows = 0;
    bool budgetHit = false;
    double movedMm = 0.;
    std::int64_t candidates = 0;      // diagnostics of the last tick (not state): soft samples tested
    void save(Writer& w) const;
    void load(Reader& r);
};

class Contact : public Family {
public:
    static constexpr std::uint32_t VERSION = 1;
    explicit Contact(std::shared_ptr<const Scene> scene);

    std::string name() const override { return "contact"; }
    std::uint32_t version() const override { return VERSION; }
    void save(Writer& w) const override;
    void load(Reader& r, std::uint32_t version) override;
    void after_hands(World& world, double dt) override;
    // START-UP (S4): track the inserted solid tools from their commanded pose and declare the automatic soft regions
    // around them, as the first tick would.
    void prime(World& world) override;
    void after_families(World& world, double dt) override;
    void restored(World& world) override;

    const ContactParameters& parameters() const { return params_; }
    void set_parameters(const ContactParameters& p);
    const HandContact& hand(int slot) const { return hands_.at(static_cast<std::size_t>(slot)); }
    // The tool's actual pose (the command when the hand is not tracked).
    Pose tool_pose(const Hand& hand, int slot) const;
    // Diagnostics of the last tick (not state): Contact family wall time (ms), the rows per hand, the stiff samples
    // considered and the substeps run.
    struct Timing {
        double ms = 0., stiffMs = 0., softMs = 0., reactionMs = 0.;
        std::int64_t stiffSamples = 0, substeps = 0, softCandidates = 0, regionDeclares = 0;
    };
    const Timing& timing() const { return timing_; }
    // The rows this family set on a region at the last tick, with the hand of each (diagnostics, not state).
    struct RowSource {
        int slot = 0;
        std::int64_t cell = 0;
        Vec3 world;                   // the sample's deformed position when the row was made
        Vec3 normal;                  // the row's normal
        std::uint64_t placedId = 0;   // a self-retained tool after exchange, slot is its last owner
    };
    const std::vector<RowSource>& row_sources(int region) const;
    // This tick's target of a hand's tool in place of its command (the cutting family's edge law, set by ``edges``
    // in this stage and consumed by this tick's sweep; not state: no snapshot is taken inside a tick).
    void set_target(int slot, const Pose& target) { targets_.at(static_cast<std::size_t>(slot)) = target; }

private:
    struct Sample {
        Vec3 p;
        int cls = -1;
        std::uint32_t solids = 0;     // bit per tool solid whose swept cover holds the sample
    };
    struct Probe {
        double depth = 0.;            // deepest stiff penetration (mm, >= 0)
        double nearest = std::numeric_limits<double>::infinity();   // smallest stiff clearance
        Vec3 normal;                  // the direction that frees the tool (unit, or zero)
        double toolGap = std::numeric_limits<double>::infinity();   // clearance to the other hand's solids
        std::uint32_t classes = 0;
    };
    bool soft_active(std::int64_t cell, int region, const Soft& soft, const MaterialGrid& grid) const;
    bool any_soft_active(std::int64_t cell, const Soft* soft, const MaterialGrid& grid) const;
    std::vector<std::int64_t> cells_near(const std::vector<std::pair<Vec3, Vec3>>& segments,
                                         const std::vector<double>& radii, const std::array<std::int64_t, 6>* clip) const;
    std::vector<Sample> stiff_samples(World& world, const std::vector<ToolSolid>& solids, double travel) const;
    Probe probe(const std::vector<ToolSolid>& solids, const std::vector<Sample>& stiff,
                const std::vector<ToolSolid>* other) const;
    // Whether no sample lies deeper than ``allowed`` and the other tool is no closer than ``allowedTool`` (early exit).
    bool admissible(const std::vector<ToolSolid>& solids, const std::vector<Sample>& stiff,
                    const std::vector<ToolSolid>* other, double allowed, double allowedTool) const;
    Pose sweep(const ToolShape& shape, double aperture, const Pose& from, const Pose& target,
               const std::vector<Sample>& stiff, const std::vector<ToolSolid>* other, HandContact& c,
               std::int64_t* substeps, bool* stopped) const;
    void follow(World& world);
    void soft_rows(World& world, int slot, int region, std::vector<ContactRow>& rows, std::vector<RowSource>& sources,
                   HandContact& c, const std::vector<ToolSolid>& solids) const;

    std::shared_ptr<const Scene> scene_;
    ContactParameters params_;
    std::array<HandContact, 2> hands_;
    bool boxDeclared_ = false;        // state: the box this family declared
    Vec3 boxCentre_;
    std::vector<bool> ownsRows_;      // state: per region, this family set the region's contact rows last tick
    std::array<std::optional<Pose>, 2> targets_;   // this tick only (set_target)
    // derived per tick (not state)
    std::vector<std::vector<std::int64_t>> activeGids_;   // per region, sorted
    std::vector<std::vector<RowSource>> sources_;
    std::vector<std::array<std::size_t, 3>> ranges_;      // per region: [left begin, right begin, end)
    Timing timing_;
};

}  // namespace resectionlab::physics
