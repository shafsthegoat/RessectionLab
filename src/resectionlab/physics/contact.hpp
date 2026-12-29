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
// the grid holds them. movedBodyRevision 2 and 3 (archives 13, 14): an exposure body moved off its rest pose (a folded flap, a
// parked bone flap) is a fixed stiff obstacle where it is posed, its retained samples about each posed cell centre (the
// cell's own turn is not followed). It does not bend, slide or get pushed. 1: it stops nothing. Each tick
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
// Revision 2 integrates over exposed sub-cell faces at their physical centres, with their own areas.
// A face perpendicular to the solid axis uses small-sliding normal projection onto the distal profile.
// Oblique faces keep closest-point sliding. Cells with no exposed face keep S5 interior exclusion.
// Revision 4 integrates the signed gap and area on tributary patches of the closest Hex8
// corner. It keeps the original scene surface or the bounded face quadrature for Q2.
// No rule names an instrument or a material: the inputs are the tool's solids (T1 capsules and exact tubes), the
// grid's occupancy and owners, the soft regions and their solve, and the coupling parameters.
#pragma once

#include <array>
#include <cstdint>
#include <limits>
#include <map>
#include <memory>
#include <mutex>
#include <optional>
#include <string>
#include <vector>

#include "bone_surface.hpp"
#include "grid.hpp"
#include "hands.hpp"
#include "world.hpp"

namespace resectionlab::physics {

class Soft;
struct ContactRow;
struct ToolAdmission;
struct ToolPlane;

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
    std::uint32_t lawRevision = 1;      // 1 S5, 2 projected face areas, 3 finite projection, 4 mesh pressure
    std::uint32_t surfaceRevision = 1;  // quadrature under 4: sample centres (1), bounded faces (3)
    double stiffToleranceMm = .05;    // sweep target for stiff penetration (the gate is 0.1 mm)
    double rowMarginMm = .5;          // soft rows for samples closer than this to a tool solid
    double searchMarginMm = 8.;       // rest-frame search radius of soft samples around the tool solids
    double penaltyCoefficient = 25.;  // penalty per area = coefficient * E_inst / sub-sample spacing
    // Rows per hand; above it rows merge per source cell. S5: 16384 (P2a's 1024 merged the rows of a blade inside tissue
    // per cell, means whose membership followed the field: the tissue never came to rest under a still retractor).
    std::int64_t rowBudget = 16384;
    bool autoRegion = true;           // declare the soft regions' active box around a moving tool tip
    Vec3 regionHalfMm{12., 12., 12.};
    double recentreMm = 4.;           // re-declare when the tip leaves the box centre by more (per axis)
    // S5: a still tool keeps each sample's contact plane (normal and offset) while the plane's clearance stays within
    // this of the solid's true clearance (``RESECTIONLAB_REFERENCE_PATHS=contact-p2a-rows``: a fresh plane per tick and
    // P2a's merge above 1024 rows).
    double planeToleranceMm = .01;
    // ASSUMED research range 0–10 mm/s for unloading a blocked or held tool.
    // Zero permits only commanded travel. No measured hand recovery data.
    static constexpr double maxRecoveryMmPerS = 10.;
    double recoveryMmPerS = 2.;
    // How the hand answers the last solve's reaction. 1: the spring's balance, unbounded. 2: its motion in a tick is bounded.
    // 3: also a first touch has a tangent, the lean a goal drops is no travel the tool may catch up,
    // and a tool slides along the other hand's (no friction) instead of standing against it. 4 (a new world): a tool turns,
    // rolls and draws away from all stiff anatomy as from a flap (movedBodyRevision 3). 5: a tool on soft tissue stands where the
    // hand's spring, up to its cap, and the tissue cancel in all three directions, solved with the tissue in the same tick
    // (HeldTool, soft.hpp). Before, it was placed along the last reaction only and jumped from tick to tick across it. Its
    // turn still follows the command. Revision 4's rule stays for a hand that holds, closes on or has just placed something,
    // that an edge law leads, or that works at a loose body.
    std::uint32_t projectionRevision = 1;
};

// One solid of a posed tool: a capsule or a flat-ended cylinder (closed, or open with an inner radius; tool_solids
// closes every bore for contact).
struct ToolSolid {
    bool tube = false;
    Vec3 a, b;                        // capsule segment, or tube axis start -> flat distal face
    double radius = 0., inner = 0.;   // inner > 0: open bore
    bool placed = false;              // of an instrument left in the field
};
// Signed clearance of ``p`` from the solid (negative inside) and the solid's outward unit normal toward ``p``.
double clearance(const ToolSolid& s, Vec3 p, Vec3* normal);
std::vector<ToolSolid> tool_solids(const ToolShape& shape, const Pose& pose, double aperture);

// What a tool meets: a stiff cell by its label, in place or of an exposure body moved off rest, or another instrument's solid;
// a free piece or the hand's own limit where it meets none of them.
struct Met {
    enum Kind : std::uint8_t { None, Still, Moved, Tool, PlacedTool, Loose, Limit };
    std::uint16_t label = 0;
    Kind kind = None;
    int solid = -1;                  // index in tool_solids for this tick's tissue probe, never archived
};
using Ends = std::array<Met, 2>;      // at the tip, along the shaft
constexpr double STOP_TIP_MM = 3.;    // met by the tip: within this of it along the shaft (physics_clearance.TIP_MM)
// What a hand's tool met in the last tick. A report, never state: no archive holds it and a restored world has none until it ticks.
struct Stops {
    Ends tissue{}, tool{};            // the vessel, else the deepest stiff anatomy; the nearest other instrument
    bool loose = false;               // a free piece pushed back or blocked it
    bool held = false;                // the sweep ended short of where the hand and the tissue balance
    bool still = false;               // it did not move
    bool uneven = false;              // the edge law or stopped jaws set the pose, not that balance
    double forceN = std::numeric_limits<double>::quiet_NaN();   // by the stiff contacts together (Contact::after_families); NaN: UNKNOWN
};

struct HandContact {
    // state
    bool tracking = false;            // the actual pose is meaningful (an inserted tool)
    std::string instrument;
    Pose actual;
    Vec3 rigidReaction;             // N, tick-average impulse from free bodies on this tool
    Vec3 softForce, softTorque;       // the tissue's reaction on the tool at the last solve (N, N mm about the tip)
    double unloadedAperture = 0.;   // entering separation before compression, mm
    double apertureForceN = 0.;     // derived from the accepted sweep on this tick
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
    Stops stop;                       // not state
    void save(Writer& w) const;
    void load(Reader& r);
};

class Contact : public Family {
    friend class Rigid;
public:
    static constexpr std::uint32_t VERSION = 16;  // 16: the hand and the tissue solved together, 15: a turn or draw away from any stiff contact, 14: a turn away from a moved body, 13: moved exposure bodies, 12: first-touch tangent, 11: bounded overload, 10: admitted working aperture, 9: explicit recovery speed, 8: unloading only, 7: rigid reaction, 6: speed-limited recovery  // 5: solver revision 3  // 4: mesh pressure, 3: surface quadrature, 2: the still tools' contact planes (S5)
    explicit Contact(std::shared_ptr<const Scene> scene);

    std::string name() const override { return "contact"; }
    std::uint32_t version() const override { return params_.projectionRevision == 5 ? 16 : params_.projectionRevision == 4 ? 15 : !moved_.empty() ? 11 + movedRevision_ : params_.projectionRevision == 3 ? 12 : params_.projectionRevision == 2 ? 11 : apertureLaw_ ? 10 : declaredRecovery_ ? 9 : unloadOnly_ ? 8 : bodyReaction_ ? 7 : recover_ ? 6 : factorSolver_ ? 5 : params_.lawRevision == 1 ? 2 : params_.lawRevision == 4 ? 4 : 3; }
    void save(Writer& w) const override;
    void load(Reader& r, std::uint32_t version) override;
    void after_hands(World& world, double dt) override;
    // START-UP (S4): track the inserted solid tools from their commanded pose and declare the automatic soft regions
    // around them, as the first tick would.
    void prime(World& world) override;
    void after_families(World& world, double dt) override;
    // projectionRevision 5: the tools where the soft solve of this tick left them (called by the soft family after it).
    void place_tools(World& world);
    void restored(World& world) override;
    void factor_solver(bool enabled) { factorSolver_ = enabled; }

    const ContactParameters& parameters() const { return params_; }
    void set_parameters(const ContactParameters& p);
    const HandContact& hand(int slot) const { return hands_.at(static_cast<std::size_t>(slot)); }
    // The tool's actual pose (the command when the hand is not tracked).
    Pose tool_pose(const Hand& hand, int slot) const;
    // The source cells of the exposure bodies moved off rest, at their posed centres (fresh world). movedBodyRevision 3 also
    // lets a turn leave them; 2 is the law's first day.
    struct MovedCell { Vec3 centre; std::int64_t cell = 0; };
    void set_moved_bodies(std::vector<MovedCell> cells, std::uint32_t revision = 3);
    // Those with a sample that can lie within ``radii[i]`` of segment i.
    std::vector<MovedCell> moved_near(const std::vector<std::pair<Vec3, Vec3>>& segments, const std::vector<double>& radii) const;
    std::uint32_t moved_body_revision() const { return moved_.empty() ? 1 : movedRevision_; }
    // Diagnostics of the last tick (not state): Contact family wall time (ms), the rows per hand, the stiff samples
    // considered and the substeps run.
    struct Timing {
        double ms = 0., stiffMs = 0., softMs = 0., reactionMs = 0.;
        double followMs = 0., syncMs = 0.;   // S5: the soft regions' box decision and their sync with the grid
        std::int64_t reusedRows = 0;         // S5: rows reused unchanged from the last tick (no gather)
        std::int64_t stiffSamples = 0, substeps = 0, softCandidates = 0, regionDeclares = 0;
        std::int64_t heldStops = 0, heldAside = 0;   // projection 5: surfaces met in the balance; tools without one that converged
        std::int64_t heldPasses = 0, heldApart = 0;  // solves of all the regions a tool presses on; tools not in balance with all of them
    };
    const Timing& timing() const { return timing_; }
    // The rows this family set on a region at the last tick, with the hand of each (diagnostics, not state).
    struct RowSource {
        int slot = 0;
        std::int64_t cell = 0;
        Vec3 world;                   // the sample's deformed position when the row was made
        Vec3 normal;                  // the row's normal
        std::uint64_t placedId = 0;   // a self-retained tool after exchange, slot is its last owner
        double area = 0.;             // mm² of the quadrature patch (0 in the legacy point law)
        int sub = -1;                 // source sub-sample (-1 on a merged row)
        bool interior = false;
    };
    const std::vector<RowSource>& row_sources(int region) const;
    // This tick's target of a hand's tool in place of its command (the cutting family's edge law, set by ``edges``
    // in this stage and consumed by this tick's sweep; not state: no snapshot is taken inside a tick).
    void set_target(int slot, const Pose& target) { targets_.at(static_cast<std::size_t>(slot)) = target; }

    // S5, CONTACT PLANES. A row is the tool's tangent plane at the sample's deformed position. While the tool's solids
    // are unchanged (a placed or resting instrument), a sample keeps the plane of its last row as long as that plane's
    // clearance at the sample's current deformed position stays within ``planeToleranceMm`` of the true clearance:
    // a row on a sample deep inside a thin solid (a retractor blade in tissue) no longer swings its normal with every
    // micrometre of tangential motion (which kept the tissue in a contact limit cycle that never rested), and a resting
    // field under a still tool gets the same rows tick after tick. A plane that drifts beyond the tolerance, a sample
    // without a plane and every row of a tool whose solids changed are made fresh, as before. State (archived).
    struct Plane {
        std::int64_t cell = 0;
        std::int32_t sub = 0;
        Vec3 normal;
        double offset = 0.;           // the solid's surface: n . x - offset is the plane's clearance of x
    };
    struct PlaneSet {
        std::vector<ToolSolid> solids;   // the solids the planes were taken from
        std::vector<Plane> planes;       // by (cell, sub)
    };
    std::size_t plane_count() const;

public:
    const BoneSurface* bone(const MaterialGrid& grid) const;

private:
    struct Sample {
        Vec3 p;
        int cls = -1;
        std::uint32_t solids = 0;     // bit per tool solid whose swept cover holds the sample
        bool moved = false;           // of an exposure body moved off rest
        Met met;
        Vec3 face;                    // of a sample that makes the smooth bone surface: its outward normal, else zero
        double post = 0.;             // and how far behind its face it is solid
    };
    // ``enough``: a clearance no less than this need not be exact; a lower bound that reaches it is returned, without a normal.
    static double gap(const ToolSolid& solid, const Sample& s, Vec3* normal, double enough = INFINITY, Vec3* slope = nullptr);
    static double rise(const ToolSolid& solid, const Sample& s, double allowed);
    struct Probe {
        double depth = 0.;            // deepest stiff penetration (mm, >= 0)
        double nearest = std::numeric_limits<double>::infinity();   // smallest stiff clearance
        Vec3 normal;                  // the direction that frees the tool (unit, or zero)
        double toolGap = std::numeric_limits<double>::infinity();   // clearance to the other hand's solids
        std::uint32_t classes = 0;
        bool moved = false;           // the deepest sample is a moved body's
        // Asked with the tool's pose: what lies within the tolerance at each end, a vessel before other anatomy, then the deepest.
        Ends tissue{}, tool{};
        std::array<std::pair<bool, double>, 2> tissueRank{};
        std::array<double, 2> endGap{};
    };
    bool soft_active(std::int64_t cell, int region, const Soft& soft, const MaterialGrid& grid) const;
    bool any_soft_active(std::int64_t cell, const Soft* soft, const MaterialGrid& grid) const;
    std::vector<std::int64_t> cells_near(const std::vector<std::pair<Vec3, Vec3>>& segments,
                                         const std::vector<double>& radii, const std::array<std::int64_t, 6>* clip) const;
    struct SweepCover {
        std::vector<ToolSolid> axes;
        std::vector<Sample> candidates;
    };
    bool freshSweep_ = false;  // reference: gather the grid again for every chunk
    bool fullScan_ = false;    // reference (S7): scan every cell of the active elements' box for soft rows
    bool fixedScan_ = false;   // reference: gather active masks before filtering deformed centres
    bool copySamples_ = false;
    bool fullAdmissible_ = false;   // reference (S7): test every stiff sample at every pose of a sweep
    bool longCover_ = false;   // reference (S6): the sweep cover only while more than a chunk of travel remains
    bool repeatedCoverCells_ = false;  // reference: read every station box in the cell cover
    bool allCellSamples_ = false;      // reference: expand even cells beyond every sweep radius
    // The smooth skull the tools slide on, null unless the scene declares it (bone_surface.hpp).
    mutable std::once_flag boneOnce_;
    mutable std::unique_ptr<BoneSurface> bone_;
    std::vector<Sample> stiff_samples(World& world, const std::vector<ToolSolid>& solids, double travel,
                                      SweepCover* cover = nullptr) const;
    Probe probe(const std::vector<ToolSolid>& solids, const std::vector<Sample>& stiff,
                const std::vector<ToolSolid>* other, const Pose* at = nullptr) const;
    // Whether no sample lies deeper than ``allowed`` and the other tool is no closer than ``allowedTool`` (early exit).
    bool admissible(const std::vector<ToolSolid>& solids, const std::vector<Sample>& stiff,
                    const std::vector<ToolSolid>* other, double allowed, double allowedTool) const;
    double admit_aperture(World&, int slot, double start, double target, HandContact&,
                          const std::vector<ToolSolid>* other, std::vector<Sample>& stiff);
    Pose sweep(const ToolShape& shape, double aperture, const Pose& from, const Pose& target, const Vec3& held,
               const std::vector<Sample>& stiff, const std::vector<ToolSolid>* other, HandContact& c,
               std::int64_t* substeps, bool* stopped, bool unloading) const;
    void follow(World& world);
    // The rest of a hand's stage once its tool's place is known: what it touches there, and the hand's spring to its command.
    void finish_hand(World& world, int slot, double aperture, const std::vector<Sample>& stiff, bool final);
    void meet_tools(World& world, int slot);
    // projectionRevision 5: how far a tool may go from its provisional place, by the bound on its travel and today's sweep.
    ToolAdmission admit_tool(World& world, int slot, const Vec3& moved);
    void gather_stiff(World& world, int slot, double way);
    std::vector<ToolPlane> stiff_planes(World& world, int slot, const Vec3& place, double within) const;
    void hold_tools(World& world, const std::vector<std::vector<ContactRow>>& rows);
    bool at_loose_body(const World& world, int slot) const;
    void soft_rows(World& world, int slot, int region, std::vector<ContactRow>& rows, std::vector<RowSource>& sources,
                   HandContact& c, const std::vector<ToolSolid>& solids, PlaneSet* planes, std::uint64_t ownerKey) const;
    PlaneSet* planes_for(std::uint64_t owner, int region);

    std::shared_ptr<const Scene> scene_;
    std::uint32_t movedRevision_ = 3;
    std::vector<MovedCell> moved_;                                        // state
    struct MovedGroup { Vec3 centre; double radius; std::size_t end; };   // derived: a ball about each run of 64
    std::vector<MovedGroup> movedGroups_;
    bool apertureLaw_ = false;
    bool declaredRecovery_ = true;
    bool factorSolver_ = false, recover_ = true, bodyReaction_ = true, unloadOnly_ = true;
    std::array<bool,2> unloading_{};  // current tick only
    // Of this tick: a hand on its way from the sweep to its tool's final place.
    struct Balance {
        bool eligible = false, held = false;    // the revision applies; the tool is solved with the tissue
        bool pushed = false, still = false, deflected = false, overloaded = false, clipped = false;
        Pose from, command, start;              // the last tick's place, the command, the provisional place
        Vec3 lean;                              // the entering offset
        double travel = 0., most = 0.;          // the command's step, the most the tool may move from ``from``, mm
        double unload = 0.;                     // the same while a stiff stop lets go of a deflected tool
        bool gathered = false;
        std::vector<Sample> stiff;
        double reach = 0.;
    };
    std::array<Balance,2> balance_;
    std::vector<ToolSolid> parked_;
    std::array<std::vector<ToolSolid>,2> posed_;
    ContactParameters params_;
    std::array<HandContact, 2> hands_;
    bool boxDeclared_ = false;        // state: the box this family declared
    Vec3 boxCentre_;
    std::vector<bool> ownsRows_;      // state: per region, this family set the region's contact rows last tick
    // state: the contact planes per (owner, region); owner = slot (0, 1) for a hand's tool, 2 + id for a parked tool
    std::map<std::pair<std::uint64_t, std::int32_t>, PlaneSet> planes_;
    bool p2aRows_ = false;            // reference path (execution choice, never archived)
    // derived (not state): last rest-space scan of each owner's tool
    struct ScanCache {
        bool valid = false;
        std::vector<ToolSolid> solids;
        std::vector<std::int64_t> gids;
        std::array<std::int64_t, 6> clip{};
        double search = 0.;
        std::uint64_t gridRevision = 0;
        std::vector<std::int64_t> cells;
        std::vector<std::uint64_t> surface, retained;
        std::vector<std::array<std::uint64_t, 6>> faces;
        std::vector<Vec3> centres;    // the cells' rest centres (RAS)
    };
    mutable std::map<std::pair<std::uint64_t, std::int32_t>, ScanCache> scans_;
    // derived (not state): the last rows of each owner and region, reused while their inputs are unchanged (the tool's
    // solids, the active elements, the grid, the region's displacements, the parameters) and the gather that made them
    // was a fixed point of the kept planes (it kept every plane it was given, bit for bit): a recomputation then gives
    // the same rows, so a restored world that recomputes them agrees (S5).
    struct RowCache {
        bool valid = false;
        std::vector<ToolSolid> solids;
        std::vector<std::int64_t> gids;
        std::uint64_t gridRevision = 0;
        std::vector<double> field;
        std::vector<double> parameters;
        std::vector<ContactRow> rows;
        std::vector<RowSource> where;
        std::int32_t merged = 0;
        bool budgetHit = false;
        std::int64_t candidates = 0;
    };
    mutable std::map<std::pair<std::uint64_t, std::int32_t>, RowCache> rowCache_;
    std::array<std::optional<Pose>, 2> targets_;   // this tick only (set_target)
    // derived per tick (not state)
    std::vector<std::vector<std::int64_t>> activeGids_;   // per region, sorted
    std::vector<std::vector<RowSource>> sources_;
    std::vector<std::array<std::size_t, 3>> ranges_;      // per region: [left begin, right begin, end)
    mutable Timing timing_;   // diagnostics (the row gather counts its reuse)
};

}  // namespace resectionlab::physics
