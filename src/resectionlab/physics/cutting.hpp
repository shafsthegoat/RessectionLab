// Material removal and separation as the outcome of force, tool geometry and material parameters (phase 2, unit P2b).
//
// ORDER. Registered after ``Soft``. At the end of a tick (``after_families``, after ``Contact`` read the solved row
// forces) it records each sharp part's load (archived); the ultrasonic face and the failure laws act there on this
// tick's pose and solve. At the start of the next tick (``before_hands``) the edge law clears the kerf from those loads
// at the tool's actual pose, before the hands move: the contact sweep of that tick advances into the kerf and the soft
// solve of that tick already sees it (one tick of latency, never more, and no overload of uncut tissue meanwhile).
//
// PARAMETERS. Per label, from the scene's label table (numbers; the provenance of each stays with the Python builder,
// ``physics_world.CUTTING_PARAMETERS``): ``cuttingToughnessNPerMm`` Gc, ``wedgeResistanceMPa`` sigma_w,
// ``punctureStrengthMPa``, ``fragmentationRelativeRate`` (0 or absent: the ultrasonic face never takes it),
// ``fragmentationKind`` (an integer for the per-kind ledger) and ``vesselWall`` (1: a cut cell is booked as a cut
// vessel). A label without Gc and sigma_w is never cut by an edge; without a puncture strength it never punctures.
// Per instrument (scene entry numbers): ``edgeRadiusMm`` and ``edgeIncludedAngleDeg`` of its sharp parts (defaults
// 0.01 mm and 15 degrees: B2's fixture wedge, not from the literature), and for a tool with an
// exact flat tube ``ultrasonicBaseRateMm3PerSecond``, ``aspirationCapacityMm3PerSecond``, ``ultrasonicStrokeMm``,
// ``suctionDrawMm``, ``defaultAmplitude`` and ``defaultAspiration`` (the hand's ``amplitude``/``aspiration``
// parameters override the last two). The tear strain is the soft region's ``tensileTearStrain``.
//
// 1. SHARP EDGE (parts whose form has the ``sharpEdge`` flag). The blade plane is the part's local X/Z plane (the T1
//    profiles put every edge there; local Y is the thickness). The load direction D is the hand's coupling force when
//    the tool touches static anatomy, else the sum of the tool's soft row forces; its projection on the blade plane is
//    the advance direction a (a load into the blade's flat side cuts nothing). Engaged samples: retained material within
//    the contact band of the part on its leading side (n . a > 0); the engaged edge length L is their extent across a
//    in the blade plane plus one sub-sample. Available line load q = F_a / L, F_a the load along a (stiff: the coupling
//    force; soft: the sum of row forces f n . a of the part's rows). Required line load per label
//    q_req = Gc + sigma_w t, t the blade's thickness at its engaged depth: the wedge of edge radius rho and included
//    angle theta one sub-sample h_s behind the edge, t = 2 rho + 2 h_s tan(theta / 2), at most the part's cover.
//    Labels with q_req <= q are
//    cut: every retained sample of those labels whose (current) position lies within the part's capsule advanced by s
//    along a, plus the stiff tolerance, and ahead of the part's axis, is cleared (a kerf of the part's own thickness,
//    conservative at the sub-sample spacing); s = (F_a - q_req L) / k (k the coupling stiffness: where the driver's
//    spring would balance q_req L), at least the tolerance. The hand then feels q_req L: no plateau, no multiplier.
//    Closing jaws (sharp parts that move with the aperture): when the aperture closes during a tick, each moving edge
//    sweeps from its pose at the old aperture to the new one; the advance direction is that motion in the blade plane,
//    the load the hand's grip (``gripForceN`` on the hand, else the instrument's ``gripForceCapN``, else 1 N), and the
//    same law cuts what lies in the sweep.
// 2. ULTRASONIC FRAGMENTATION (an exact flat tube on a driven hand: active, or an ``apply`` control this tick). Zone
//    ahead of the face: the rim Ri <= r <= Ro, -tol <= z <= s, and the aperture r < Ri, -tol <= z <= s + d, with
//    s = stroke x amplitude, d = draw x aspiration. Capacity per tick C = base x amplitude x dt plus the carried
//    remainder; a sub-sample of relative rate r costs v / r; removal is capped by aspiration capacity x aspiration x dt
//    (also carried). Nearest the face first (z, then r, cell, sub-sample). Nothing without drive or without contact
//    (the carry is then dropped); a rate-zero label is untouched.
// 3. FAILURE UNDER A BLUNT TOOL (soft regions). Puncture: a row whose pressure f / s^2 (s the sub-sample spacing)
//    exceeds the label's puncture strength clears the samples of its cell that lie within the tool solid plus one
//    sub-sample of the row's point (along the tool's face). Tear: an element under a tool (holding a cell of one of
//    this tick's contact rows) whose tensile principal strain exceeds the region's tear strain clears the
//    one-sample-thick slab of its cells through its centre normal to the principal direction. Both are booked as lacerations.
//
// LEDGER (state, archived): lacerated cells with a cause bit each (edge 1, fragmentation 2, puncture 4, tear 8), cut
// vessel cells, removed sub-samples by label, by tool flag and by fragmentation kind. Published as ``injuryV1``
// keyed by cell (U32 rows of 2: cause bits, vessel flag).
//
// No rule names an instrument or a material: the inputs are part flags, tube geometry, numbers and label parameters.
#pragma once

#include <array>
#include <cstdint>
#include <map>
#include <memory>
#include <string>
#include <vector>

#include "grid.hpp"
#include "world.hpp"

namespace resectionlab::physics {

constexpr const char* FIELD_INJURY = "injuryV1";
constexpr std::uint32_t CAUSE_EDGE = 1, CAUSE_FRAGMENTATION = 2, CAUSE_PUNCTURE = 4, CAUSE_TEAR = 8;
constexpr const char* NO_TISSUE_IN_CUTTING_REGION = "NO_TISSUE_IN_CUTTING_REGION";
constexpr const char* BELOW_CUTTING_LOAD = "BELOW_CUTTING_LOAD";

struct CutMaterial {
    double toughness = 0., wedgeMPa = 0., punctureMPa = 0., fragmentation = 0.;
    std::int32_t kind = -1;
    bool edgeCuttable = false, punctures = false, vessel = false;
};

struct HandCut {
    // state: the CUSA's carried remainders; each sharp part's load at the end of the last tick (N, the load on the
    // anatomy) and whether it came from static anatomy (the coupling force) or from soft rows
    double capacityCarryMm3 = 0., aspirationCarryMm3 = 0.;
    std::vector<Vec3> edgeLoads;
    std::vector<std::uint8_t> edgeStiff;
    std::string jawInstrument;    // the instrument whose aperture ``jawAperture`` is (closing jaws: law 1 on the grip)
    double jawAperture = 0.;
    // reports of the last tick (archived so a restored world reports identically)
    std::string law;              // the law that removed material: sharpEdge, fragmentation, puncture, tear, or ""
    std::string reason;           // why a driven law removed nothing (NO_TISSUE_IN_CUTTING_REGION, BELOW_CUTTING_LOAD)
    std::int64_t removedSubSamples = 0, emptiedCells = 0;
    double edgeLengthMm = 0., lineLoadNPerMm = 0., requiredNPerMm = 0., advanceMm = 0.;
    void save(Writer& w) const;
    void load(Reader& r);
};

class Cutting : public Family {
public:
    static constexpr std::uint32_t VERSION = 1;
    explicit Cutting(std::shared_ptr<const Scene> scene);

    std::string name() const override { return "cutting"; }
    std::uint32_t version() const override { return VERSION; }
    void save(Writer& w) const override;
    void load(Reader& r, std::uint32_t version) override;
    void before_hands(World& world, double dt) override;
    void after_families(World& world, double dt) override;
    void restored(World& world) override;
    void publish(World& world, Publication& out, std::uint64_t revision, bool full) override;

    const HandCut& hand(int slot) const { return hands_.at(static_cast<std::size_t>(slot)); }
    const CutMaterial& material(std::uint16_t label) const { return materials_[label]; }
    double edge_radius(const InstrumentEntry* entry) const;

    // Ledgers.
    const std::map<std::int64_t, std::uint32_t>& lacerated() const { return lacerated_; }
    const std::vector<std::int64_t>& vessel_cut() const { return vesselCut_; }   // ascending
    const std::map<std::uint16_t, std::uint64_t>& removed_by_label() const { return byLabel_; }
    const std::array<std::uint64_t, 8>& removed_by_flag() const { return byFlag_; }   // index = ToolFlag
    const std::map<std::int32_t, std::uint64_t>& removed_by_kind() const { return byKind_; }

    struct Timing {
        double ms = 0., edgeMs = 0., fragmentationMs = 0., failureMs = 0.;
        std::int64_t candidates = 0;
    };
    const Timing& timing() const { return timing_; }

private:
    struct Point {
        std::int64_t cell = 0;
        int sub = 0;
        Vec3 p;                       // current position (deformed for active soft samples)
    };
    // Retained samples of the cells within ``reach`` of the segments (current positions; soft-active cells deformed).
    std::vector<Point> gather(World& world, const std::vector<std::pair<Vec3, Vec3>>& segments, double reach) const;
    void book(World& world, int slot, const std::vector<CellBits>& edits, std::uint32_t cause, int flag);
    void sharp_edges(World& world, int slot);
    void edge_loads(World& world, int slot);
    void closing_jaws(World& world, int slot);
    void fragmentation(World& world, int slot, double dt);
    void failure(World& world);

    std::shared_ptr<const Scene> scene_;
    std::vector<CutMaterial> materials_;   // index = label
    std::array<HandCut, 2> hands_;
    std::map<std::int64_t, std::uint32_t> lacerated_;
    std::vector<std::int64_t> vesselCut_;
    std::map<std::uint16_t, std::uint64_t> byLabel_;
    std::array<std::uint64_t, 8> byFlag_{};
    std::map<std::int32_t, std::uint64_t> byKind_;
    // publication (not state)
    bool published_ = false;
    std::vector<std::int64_t> changed_;
    Timing timing_;
};

}  // namespace resectionlab::physics
