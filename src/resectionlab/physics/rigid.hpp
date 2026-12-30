// Resident rigid bodies (R1). RAS+ mm, kg, s. Body-frame inertia in kg mm², world-frame angular momentum
// in kg mm²/s. The public load and report interfaces use SI: 1 N = 1000 kg mm/s², 1 N m = 1e6 kg mm²/s².
// Shapes are local to the centre of mass. A sphere is a capsule of zero segment length.
//
// RELEASE (P3b, archive 5). letGo consumes the last actual pose step, including rotation of the
// centre about the tip. Placement and exchange start at rest. Preserve the assembly, aperture and
// tip offset for display and fluid, with the same capsules and flat cylinders as Contact. Additive
// masses (overlapping parts, composite handles and bore fill ASSUMED), friction .4 and e=0 assumed.
// See docs/simulator-qualification.md, Released instruments and coupled impact.
// Empty Rigid sections were optional. Contact 7 identifies Rigid 7.
// For earlier starts see World::load and the terminal recording section.
// New worlds name their revision even before their first detachment or release.
//
// SOFT (archive 8, bodySoftRevision). 1 is one-way contact with retained
// anatomy (the default). Free bodies do not activate or load Hex8. 2 is
// experimental, and implicit in archives 6 and 7 only. Under revision 2
// the swept body asks Contact for an immediate
// install. Active material supplies unilateral rows, not a second fixed
// collider. The default linear Hex8 solve eliminates a six-DOF mass block
// per body per region. Apply solved normal and Coulomb impulses before
// drifting at the implicit end velocity. Re-evaluate sleeping support.
// Experimental 3 admits the first loaded linear region only, rejects
// unconverged and inverted trials, and keeps continuous collision. A
// converged patch has backing points half a sub-sample pitch behind
// its displaced surface centres (ASSUMED). Detached material, explicit
// and multilayer paths and hand sweeps retain one-way support. This
// mixed model fails the prepared-head qualification. See the P3b table.
//
// TOOLS (P3b, Rigid and Contact archive 7). Each held assembly sweeps the
// actual tip's translation and rotation from the start of this tick. Impacts
// transfer momentum at the witness and feed the opposite impulse to the hand
// spring. Against backing anatomy the tool stops at impact, and continued
// command loads the spring to its cap. A placed tool is static. A tool never
// collides with the body that hand grips. Older archives keep the stationary
// end-pose obstacle. Archive 8, one-way: admit tool motion before tissue
// rows and limit edge motion before removing material. A tool is in
// contact within 1e-6 mm (the anatomy's skin stays 1e-8 mm), and any static obstacle (anatomy, plane, tool) within
// 1e-7 s of conservative advance (a body rotating against it no longer shrinks its steps without end). A body taking more than 64 impulses from static
// obstacles in one collision pass is brought to rest against them for the rest of the tick (S4), and position projections
// stop after 256 in one pass (a body wedged between obstacles keeps its overlap); both are counted in ``stalls``.
//
// WORK BUDGET (S4). A collision pass (two per substep) does at most 32 re-scans before the bodies whose gaps limited
// its last advance are stopped where they stand and at most 128 before every dynamic body is. A stopped body stands
// still for the rest of the tick (velocity and spin zero, no gravity kick, no re-scan or position projection against
// static obstacles; a moving body that strikes it frees it), so the fallback keeps the no-penetration guarantee and a
// wedged body keeps its overlap (counted in ``stalls``; the tick never fails and never does unbounded work). One that jaws
// of grip revision 2 draw along goes on in the next substep if a loose piece had stopped it. A body rotating in multi-point contact
// on a voxel staircase otherwise advances by ever smaller conservative steps. SLEEP: a dynamic body is quiet in a tick
// when it ends it slower than 1e-6 mm/s, or when static obstacles pushed it and it moved less than 1e-3 mm over the
// tick (centre plus rotation times its radius); quiet for 0.05 s it sleeps. A sleeping body wakes when an edit leaves
// nothing within 1e-2 mm of it (the budget may stop a body micrometres above its support). Shape pairs whose gap is
// provably beyond everything a pass compares it with are skipped (a face-axis bound on the box-box gap).
#pragma once

#include "grid.hpp"

#include <functional>
#include <map>
#include <memory>
#include <set>

namespace resectionlab::physics {

using Tensor = std::array<Vec3, 3>;    // symmetric, row major
constexpr std::uint32_t TOOL_OBSTACLE = 0xfffffff0u;   // + slot: the body id of a hand's tool in impulses
enum class Motion : std::uint8_t { Dynamic, Static, Kinematic };

struct MassProperties { double mass = 0.; Vec3 centre; Tensor inertia{}; };
MassProperties solid_mass_properties(const std::vector<Solid>&, const std::vector<double>& densities);

struct RigidBody {
    std::string instrument;
    double aperture = 0., pointMobility = 0.;  // derived max squared surface speed per twice the rotational energy
    Vec3 localCentre;
    Pose tip() const { return {pose.position - rotate(pose.quaternion, localCentre), pose.quaternion}; }
    std::uint32_t id = 0;
    Motion motion = Motion::Dynamic;
    double mass = 1., restitution = 0., friction = 0.;
    Tensor inertia{{{1,0,0}, {0,1,0}, {0,0,1}}}, inverse{};
    Pose pose;
    Vec3 velocity, momentum;          // linear velocity and angular momentum about the centre
    Vec3 force, torque;               // N, N m, accumulated until the next tick
    std::optional<Pose> target;
    std::vector<Solid> parts;
    std::optional<Vec3> plane;       // outward normal for a static half-space through pose.position
    double radius = 0., rotatingRadius = 0.;  // derived bounds
    double quietSeconds = 0.;
    bool asleep = false, gridSupport = false, softSupport = false;
    std::vector<CellBits> cells;     // retained masks at detachment, ascending source ids
    std::optional<std::array<double,36>> held;   // within a substep: velocity and spin per impulse and moment, its grips included

    Vec3 omega() const;
    // Fraction of a round pad's closing stroke to first purchase on this voxel body.
    std::optional<double> pad_travel(Capsule sweep, double friction, bool* sticks = nullptr) const;
    Vec3 apply_inverse(Vec3 v) const;
    void set_omega(Vec3 v);
    double kinetic_j() const;
};

struct RigidImpulse {
    std::uint32_t a, b;
    Vec3 point, impulseNs;          // impulse on a, b receives its opposite
    bool external;
};

struct Hinge {
    std::uint32_t child = 0, parent = 0;   // parent 0 is the world
    Vec3 anchor, pivot, axis;              // anchor in child frame, pivot and axis in parent frame
    Quat initial;
    double lower = 0., upper = 0., frictionNm = 0.;
    double angle = 0., speed = 0., initialAlpha = 0.;
    Vec3 forceN, torqueNm;                 // tick mean on child, torque about the pivot
};

// What jaws can pass on: ``along`` their closing direction and ``across`` it, N (or N mm of a moment about it and across it).
struct GripLimit {
    double along = 0., across = 0.;
    Vec3 cut(Vec3 v, Vec3 n, double scale) const;
    bool settle(Vec3& j, std::array<double,2>& s, Vec3 n, Vec3 v, double scale) const;
    void room(Vec3 j, std::array<double,2>& s, Vec3 n, Vec3 v, double scale) const;
};

// GRIP (grasp.hpp, grip revision 2). Jaws draw a body they hold after their tool: a spring at the patch and one against
// turning, critically damped, implicit in every substep, cut to what the jaws can pass on where it acts. The body stays
// dynamic. A piece that is stopped loads what stops it with what the jaws pass on. Set by the grasp family every tick.
struct GripDrive {
    Pose relative;                    // the body in the tool's frame
    Vec3 at, axis;                    // the middle of the patch and the closing direction in the tool's frame
    double stiffness = 0., torsion = 0.;   // N/mm, N mm/rad
    GripLimit force, torque;
    Vec3 onToolN, onToolNmm;          // the impulses passed on in the last step, per second: mean force and moment on the tool
    Vec3 lagMm, lagRad;               // at its end: from the patch on the body to where the jaws have it, limits or not
    // of one substep
    Pose goal;
    Vec3 closing, arm, pace, speed, spin, impulse, moment;
    std::array<double,2> s{}, turning{};   // along and across
    double damping = 0.;
    Vec3 lag(const RigidBody&) const;
    Vec3 twist(const RigidBody&) const;
};

class Soft;
struct ContactRow;
class Rigid final : public Family {
public:
    explicit Rigid(World& world);
    ~Rigid() override;
    std::string name() const override { return "rigid"; }
    std::uint32_t version() const override { return revision_; }
    std::uint32_t body_soft_revision() const { return bodySoftRevision_; }
    bool coupled() const { return bodySoftRevision_ >= 2; }
    bool guarded() const { return bodySoftRevision_ == 3; }
    void reject_impact() { ++rejected_; }
    int rejected_impacts() const { return rejected_; }
    void set_body_soft_revision(std::uint32_t revision);
    std::string let_go(int slot);
    void before_hands(World&, double) override;
    void cover(std::vector<Capsule>&, double dt) const;
    void press(Soft&, int region, double dt, std::vector<ContactRow>&);
    void reactions(Soft&, int, double, const std::vector<ContactRow>&, std::size_t, const std::vector<double>&);
    Vec3 soft_load() const { return softLoad_; }
    double soft_overlap() const { return softOverlap_; }
    bool loaded_by_soft(std::uint32_t id) const { return loaded_.count(id) != 0; }
    void save(Writer& w) const override;
    std::uint32_t omitted_state(Writer& w) const override;
    std::string legacy_start(std::uint32_t version) const;
    void load(Reader&, std::uint32_t) override;
    void after_hands(World&, double dt) override;
    // One-way bodies resolve once, between the hand's stiff sweep and the tissue rows.
    bool admit_tools(World&, double dt);
    Pose edge_limit(int slot, Pose command) const;
    void publish(World&, Publication&, std::uint64_t revision, bool full) override;

    void set_substep(double seconds);
    void add(RigidBody body, Vec3 angularVelocity = {});
    // Densities in kg/m³ by label. Optional relocated centre in RAS mm. remove() returns the
    // source cells to static ownership; clear the grid masks separately for permanent excision.
    void make_body_from_cells(std::uint32_t id, std::vector<std::int64_t> cells,
                              const std::map<std::uint16_t,double>& densities, std::optional<Vec3> position = {},
                              Vec3 velocity = {}, double restitution = 0., double friction = 0., Quat orientation = {},
                              Vec3 angularVelocity = {});
    void add_hinge(std::uint32_t id, std::uint32_t child, Vec3 pivot, Vec3 axis, std::uint32_t parent = 0,
                   double lower = -1e30, double upper = 1e30, double frictionNm = 0.);
    void remove_hinge(std::uint32_t id);
    const Hinge& hinge(std::uint32_t id) const { return hinges_.at(id); }
    void add_plane(std::uint32_t id, Vec3 point, Vec3 normal);
    const std::vector<RigidImpulse>& impulses() const { return impulses_; }
    double deepest() const { return deepest_; }
    // Resting-contact stalls of the last tick (a body brought to rest after 64 impulses from static obstacles in one
    // collision pass; derived, not archived).
    std::int64_t stalls() const { return stalls_; }
    // Work of the last tick (derived, not archived): collision iterations (re-scans), drifts (conservative advances),
    // shape-pair tests and the most iterations of one collision pass.
    struct Work { std::int64_t iterations = 0, drifts = 0, pairTests = 0, passMax = 0, impulses = 0, corrections = 0, culled = 0,
                                lookups = 0, searches = 0; };   // samples of loose tissue looked at (rigid_core.hpp)
    const Work& work() const { return work_; }
    void remove(std::uint32_t id);
    const RigidBody& body(std::uint32_t id) const { return bodies_.at(id); }
    void load_body(std::uint32_t id, Vec3 forceN, Vec3 torqueNm);
    void press_pad(int slot, std::uint32_t id, Vec3 point, Vec3 axis, double travel, double limit);
    void target(std::uint32_t id, Pose pose);
    const auto& bodies() const { return bodies_; }
    bool linked(std::uint32_t id) const {
        for (const auto& [key, joint] : hinges_)
            if (joint.child == id || joint.parent == id) return true;
        return false;
    }
    void drive(std::uint32_t id, int slot, const GripDrive& grip);
    const GripDrive* driven(std::uint32_t id, int slot) const {
        const auto it = drives_.find({id, slot});
        return it == drives_.end() ? nullptr : &it->second;
    }
    bool stepped() const { return advanced_; }
    bool touches_tool(int slot, std::uint32_t id) const;
    // The static cells (ascending) within ``margin`` of a body where it stands, overlapped ones included.
    std::vector<std::int64_t> cells_touched(std::uint32_t id, double margin, const std::vector<std::int64_t>* among = nullptr) const;
    // Separation revision 4: is the whole of it outside the grid? Then it is held where it is, out of the field.
    bool beyond(const RigidBody&) const;
    // Does a body of the scene's own material cover this point?
    bool piece_at(Vec3 point) const;
    bool yields(std::uint32_t id) { return lump(bodies_.at(id)) != nullptr; }
    // Grip revision 1: the grip owns a free body's kinematic target until release. Preserve its release velocity.
    void set_gripped(std::uint32_t id, bool held) {
        auto& b = bodies_.at(id);
        b.motion = held ? Motion::Kinematic : Motion::Dynamic;
        b.target.reset();
        b.asleep = false;
        b.quietSeconds = 0.;
    }

private:
    std::uint32_t revision_ = 8, bodySoftRevision_ = 1;
    std::set<std::uint32_t> loaded_;
    Vec3 softLoad_;
    double softOverlap_ = 0.;
    int rejected_ = 0;
    std::vector<std::pair<std::uint32_t,Vec3>> checks_;
    struct Origin { std::string instrument; Pose pose; };
    std::array<Origin, 2> previous_, start_;  // start_ is local to this tick
    bool advanced_ = false, allPairs_ = false, movingPairs_ = false;
    bool freshCavity_ = false;
    bool scanHand_ = false;
    bool everyBox_ = false;
    struct Pad {
        std::uint32_t body = 0;
        Vec3 point, axis, local;
        double travel = 0., limit = 0.;
    };
    std::array<Pad,2> pads_{};
    struct Neighbours {
        Capsule origin;
        OrientedBox box;   // of a tissue piece's part
        bool valid = false;
        std::vector<std::size_t> cells;
    };
    // Within a tick only. Keys in tool order for this same pair of assemblies.
    std::map<std::pair<std::uint32_t,std::size_t>, std::vector<Neighbours>> toolNeighbours_;
    std::map<std::pair<std::uint32_t,std::uint32_t>, std::vector<Neighbours>> bodyNeighbours_;
    std::map<std::pair<std::uint32_t,std::uint32_t>, std::pair<std::size_t,std::size_t>> limits_;   // the shape pair that last limited two bodies (derived: any pair serves)
    struct GridCover {
        bool valid = false;
        std::uint64_t revision = 0;
        std::array<std::int64_t,3> lo{}, hi{};
        std::vector<std::pair<std::array<std::int64_t,3>,std::array<std::int64_t,3>>> cover;
        RigidBody body;
        std::vector<Neighbours> neighbours;
    };
    struct GridCache : GridCover {
        std::vector<GridCover> recent;
        std::size_t replace = 0;
        // A displaced shaft often changes only its boxes outside material.
        using Cell = std::array<std::int64_t,3>;
        std::map<std::pair<Cell, Cell>, std::vector<std::int64_t>> stations;
        std::size_t cellCount = 0;
    };
    struct Surface {
        std::set<std::int64_t> cells;
        std::vector<Solid> samples;
    };
    std::map<std::uint32_t,Surface> surfaces_;
    std::map<std::uint32_t, GridCache> anatomy_;   // derived, never archived
    std::vector<RigidBody> tools_;                  // this tick's tool obstacles (derived from the hands, never archived)
    std::array<Vec3,2> handImpulse_, handMoment_;
    std::array<bool,2> blockedTool_;
    void tool_obstacles(World& world);
    void react_on_hands(World&, double);
    RigidBody& anatomy(const RigidBody&, double seconds, const MaterialGrid&);
    void anatomy_box(const RigidBody&, double seconds, std::array<std::int64_t,3>& lo, std::array<std::int64_t,3>& hi) const;
    bool grid_supported(const RigidBody&, const MaterialGrid&);
    std::map<std::uint32_t, std::uint64_t> supportedAt_;   // derived: grid revision of each sleeping body's support check
    std::map<std::uint32_t, Hinge> hinges_;
    void constrain(double duration, bool first = false);
    void align(double h);
    void collide(double seconds);
    double deepest_ = 0.;
    std::int64_t stalls_ = 0;
    Work work_;
    std::map<std::pair<std::uint32_t,int>, GripDrive> drives_;   // this tick's grips (derived, never archived)
    void pull(RigidBody&, double from, double to, double dt);
    void settle(RigidBody&, double dt, double h);
    // How deep jaws that have let a piece go stand in it at the start of the tick, by body, slot and shape pair (derived).
    std::map<std::pair<std::uint32_t,int>, std::map<std::pair<std::size_t,std::size_t>,double>> dents_;
    // A piece of soft tissue gives way where it touches (rigid_yield.hpp).
    struct Yielding;
    struct Lump;
    struct Hit;
    struct Reach;
    std::unique_ptr<Yielding> yielding_;   // derived
    std::set<std::uint32_t> lumps_, pressed_;   // this tick's pieces that do; those of them that touched something in this substep
    const Lump* lump(const RigidBody&);
    void press_flat(RigidBody&, RigidBody* other, double h);
    void press_pieces(double h);
    void bear(RigidBody&, RigidBody* other, std::vector<Hit>&, double total, double h);
    // Separation revision 4: bone is a wall to such a piece (rigid_core.hpp).
    bool walls() const { return law_ >= 4; }
    std::uint32_t law_ = 0;                // the separation revision that ``yielding_`` was made for
    bool wall(const Lump&, std::uint16_t label) const;
    void carve(Lump&) const;
    static void gathered(const std::vector<Hit>&, std::array<double,36>& hold);
    const Reach& reach(std::pair<std::uint32_t,std::uint32_t> key, std::uint64_t revision, const Pose& relative, double radius,
                       const std::function<void(std::vector<std::pair<Vec3,double>>&)>& seek);
    struct Meeting;
    Meeting meet(RigidBody&, RigidBody* other);
    void touch(RigidBody&, RigidBody* other, double h);
    bool touching(RigidBody&, RigidBody&, double band);
    void stir();
    bool rests(const RigidBody&) const;
    void come_to_rest(const std::map<std::uint32_t,Pose>& start, double dt);
    void lean(RigidBody&, double h);
    std::set<std::uint32_t> frozen_;   // bodies the work budget stopped for the rest of this tick (derived)
    std::vector<RigidImpulse> impulses_;
    World& world_;
    std::uint32_t steps_;
    std::map<std::uint32_t, RigidBody> bodies_;
    using Row = std::array<double, 13>;
    std::map<std::uint32_t, Row> published_;
    std::set<std::uint32_t> publishedTools_;  // metadata follows the same lifetime as rigidBodies
};

}  // namespace resectionlab::physics
