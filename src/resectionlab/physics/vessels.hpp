// Vessels that deform (``vesselRevision`` 1, a scene declaration; unit F2). Without the declaration the family is not
// registered and nothing here runs.
//
// NODES. Every vessel segment is cut into steps of VESSEL_STEP_MM of path along itself; each connected piece of a step is a
// node: a calibre, a rest place, its cells. Neighbouring nodes are joined by an edge. A vein that touches a sinus is joined to
// it where they touch (the sinus entry). The same nodes carry the wall's mechanics and the blood.
//
// WALL (quasi-static, solved once a tick, and only around nodes that move, are touched or lie in moving tissue).
//   axial     tension only, T = E pi d t (l / L - 1): a thin tube that goes slack instead of bearing a push.
//   tether    every node is held to the retained tissue touching it, where that tissue is now, by a spring of the bed's
//             traction modulus times the touching area. A cortical vein is not held to dura or bone. A sinus (venous, calibre at
//             least ``sinusCalibreMm``) lies in dura and bone: it does not move or flatten.
//             The tissue feels a loaded node through ``Soft::set_hold`` (only while it is loaded, so a quiet region may rest).
//   flatten   a tool pressed ``x`` into the tube flattens it. An inextensible thin tube between plates is flat over
//             w = pi x and bears F = (p + p_ring) w L, p the transmural pressure and p_ring = E t^3 / (4 (1 - nu^2) r^3) the
//             ring's own stiffness. Its lumen is then a slot with round ends: height h = d - 2 x, and it passes
//             (h/d)^4 + (16/3)(1 - h/d)(h/d)^3 of the round tube's flow at the same gradient. At x = d/2 - t it is shut; more push moves the vein aside.
//   tear      an edge stretched past its limit parts there (cause TEAR): ``tearStretchEntry`` at a sinus entry,
//             ``tearStretchVein`` or ``tearStretchArtery`` elsewhere. Contact and compression alone never injure.
// What it cannot do: bend or kink, retract its stumps, yield without parting, pulsate, carry blood sideways through its wall.
//
// BLOOD (steady, solved with the wounds' back-pressures at every substep of the fluid family). Vein: the drained territory
// feeds the far ends with the vein's own flow Q(d) = Q_ref (d / d_ref)^n from a source that rises by ``venousStumpRiseMmHg``
// when the vein is shut; the sinus carries what is left of Q(d) at its outlet, at the class pressure of the posture. Artery
// and UNKNOWN: the declared arterial tree beyond every place where the vessel leaves the scene (fluid.hpp section 3). A cut
// through the lumen leaves one stump per side, each with its own place, back-pressure and seal; a nick is one hole and the
// vessel still runs past it. An open lumen whose pressure is below the air's is reported (``airPa``); how much air enters is
// UNKNOWN and not modelled, nor is liquid drawn into the vein. A node is cut through when its retained sub-samples no longer
// join its neighbours; until then what was taken from it is a hole.
#pragma once

#include <array>
#include <cstdint>
#include <map>
#include <memory>
#include <string>
#include <utility>
#include <vector>

#include "contact.hpp"
#include "world.hpp"

namespace resectionlab::physics {

struct Wound;
// Displacement (mm, RAS) of each vessel cell off its rest place, keyed by cell.
constexpr const char* FIELD_VESSELS = "vesselDisplacementV1";

struct VesselAnchor {            // retained tissue touching a node
    std::int32_t region = -1;    // the soft region holding it, or -1 (fixed)
    std::int64_t cell = 0, gid = 0;
    Vec3 rest;
    double stiffness = 0.;       // N/mm
};
struct VesselNode {
    std::int32_t segment = 0, kind = 0;   // kind: 0 UNKNOWN, 1 arterial, 2 venous
    bool sinus = false, floored = false;  // floored: the calibre is the grid's cell, UNKNOWN below it
    Vec3 rest;
    double calibreMm = 0., wallMm = 0.;
    std::vector<std::int64_t> cells;      // ascending
    std::vector<VesselAnchor> anchors;
    std::vector<std::int32_t> edges;
};
struct VesselEdge {
    std::int32_t a = 0, b = 0;            // a node, or for a sinus entry a: the vein, b: the sinus
    Vec3 atB;                             // the end's place relative to node b (zero: its centre; an entry: where they touch)
    double restMm = 0., stiffness = 0., limit = 0.;   // N/mm; stretch ratio at which it parts
    bool entry = false;
};
// One open end of a cut vessel, or one hole in a wall. State.
struct VesselStump {
    std::int32_t wound = 0, node = 0, hole = 0;   // hole: 1 a nick, 0 a cut end
    double areaMm2 = 0.;
    Vec3 position;
    double carry = 0., flowMm3PerS = 0., pressurePa = 0., closedPa = 0., backPa = 0., contactPa = 0.;
    bool sealed = false;
    double sealShare = 0., burstPa = 0., burstShare = 0.;
    std::int32_t bursts = 0;
    double flowLow = 0., flowHigh = 0.;           // over the calibre's range when it is UNKNOWN below the grid
};

class Vessels : public Family {
public:
    static constexpr std::uint32_t VERSION = 1;
    static bool declared(const Scene& scene);
    explicit Vessels(std::shared_ptr<const Scene> scene);
    ~Vessels() override;

    std::string name() const override { return "vessels"; }
    std::uint32_t version() const override { return VERSION; }
    void save(Writer& w) const override;
    void load(Reader& r, std::uint32_t version) override;
    void restored(World&) override { reset(); }
    void after_families(World& world, double dt) override;
    void publish(World&, Publication& out, std::uint64_t revision, bool full) override;

    // --- the wall ---
    // A cell whose vessel yields: no rigid obstacle and no fixed target of an edge. Its samples stand at rest + shift.
    bool yields(std::int64_t cell) const;
    Vec3 shift(std::int64_t cell) const;
    // Yielding cells that may lie within ``reach`` of a segment now (their centres), appended.
    void cells_near(Vec3 a, Vec3 b, double reach, std::vector<std::int64_t>& out) const;
    const std::vector<VesselNode>& nodes() const { return nodes_; }
    const std::vector<VesselEdge>& edges() const { return edges_; }
    Vec3 displacement(std::size_t node) const { return u_[node]; }
    double stretch(std::size_t edge) const;
    double lumen(std::size_t edge) const;                 // the flow share its flattening leaves, 0..1
    bool torn(std::size_t edge) const { return torn_[edge] != 0; }
    Vec3 force(int slot) const { return force_[static_cast<std::size_t>(slot)]; }   // on the hand's tool, N

    // --- the blood ---
    double calibre(const Wound& w) const;                 // of the node most of the wound lies in
    // The stumps of the wounds as they are cut now (kept with their seals and carry while they last).
    std::vector<VesselStump>& stumps(World& world, const std::vector<Wound>& wounds);
    const std::vector<VesselStump>& read_stumps() const { return stumps_; }
    void solve();                                         // flows of the stumps from their back-pressures
    // The dose that decides a stump's seal: its least heated end cell.
    double end_dose(World& world, const VesselStump& s, const Wound& w, const std::map<std::int64_t, double>& damage) const;
    double class_pressure_pa(std::int32_t kind) const;    // of the posture, at the site

    double flow_through(std::size_t edge) const;          // mm^3/s in an edge with every opening shut (a report)

    struct Timing { double ms = 0.; std::int32_t active = 0, newton = 0, cg = 0, substeps = 0, reduced = 0; };
    const Timing& timing() const { return timing_; }

private:
    // A component's network reduced to a few of its nodes: exact elimination of every other node.
    struct Net {
        std::vector<std::int32_t> nodes;                  // ascending
        std::vector<double> g, b;                         // dense conductances (row major, ground included) and inflows
    };
    void build();
    void reset();                                         // drops everything derived
    void build_ends();
    double number(const char* key) const;
    double through_flow(double calibreMm) const;          // m^3/s
    std::vector<ToolSolid> solids_of(const World& world, int slot, const Pose& pose) const;
    void settle(World& world, const std::vector<std::int32_t>& active, const std::vector<ToolSolid>& solids, const std::vector<int>& slots);
    void tear(World& world);
    void hold_tissue(World& world, const std::vector<std::int32_t>& active);
    void cut_through(World& world);                       // which nodes and edges the grid's edits have parted
    Net reduce(std::int32_t component, std::vector<std::int32_t> nodes, double scale) const;
    Vec3 at(std::int32_t node) const { return nodes_[static_cast<std::size_t>(node)].rest + u_[static_cast<std::size_t>(node)]; }

    std::shared_ptr<const Scene> scene_;
    // immutable, from the scene
    std::vector<VesselNode> nodes_;
    std::vector<VesselEdge> edges_;
    struct Place { std::int32_t node; std::int32_t edge; double t; };   // cell -> node, and how far toward the edge's other node
    std::map<std::int64_t, Place> cells_;
    struct End { std::int32_t node; double pa, conductance; };          // m^3/(s Pa)
    std::vector<std::int32_t> component_;
    std::vector<std::vector<End>> ends_;                                // per component
    std::vector<std::vector<std::int32_t>> members_;                    // per component, ascending

    // state
    std::vector<Vec3> u_;                                 // displacement per node
    std::vector<std::uint8_t> torn_;
    std::vector<double> flat_;                            // two per edge: the flattening x/(d/2) in each half
    std::vector<VesselStump> stumps_;
    std::map<std::int64_t, Vec3> holds_;                  // hold id -> its target, on the soft family
    std::array<bool, 2> tracked_{};
    std::array<Pose, 2> pose_;
    std::array<Vec3, 2> force_{};

    // derived
    std::vector<Vec3> bed_;                               // the anchors' mean displacement
    std::vector<double> bedK_;
    std::vector<std::vector<std::int64_t>> activeGids_;
    std::vector<std::pair<std::int32_t, std::int32_t>> live_;   // (node, anchor) in active elements
    std::vector<std::uint8_t> moving_;                    // node displaced or in moving tissue last tick
    std::uint64_t gridRevision_ = ~std::uint64_t(0);
    std::vector<std::uint8_t> gone_, parted_;             // per node: cut through; per edge: nothing joins its ends any more
    std::map<std::pair<std::int32_t, int>, Net> nets_;    // per component with stumps and calibre scale
    std::vector<double> netFlat_;                         // the flattening the nets were made for
    std::size_t stumpCells_ = 0;                          // the wounds the stumps were read from (0: read them again)
    std::vector<std::int64_t> published_;
    std::vector<double> publishedRows_;
    Timing timing_;
};

}  // namespace resectionlab::physics
