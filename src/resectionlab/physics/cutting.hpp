// Material removal and separation as the outcome of force, tool geometry and material parameters (phase 2, unit P2b).
//
// ORDER. Registered after ``Soft``. After the hands move, the contact family calls ``edges`` before its sweep: the edge
// law clears the kerf this tick's command can pay for from the tool's actual pose and hands the contact sweep the pose
// it cut to (the soft solve of the tick already sees the kerf). At the end of a tick (``after_families``) the closing
// jaws, the ultrasonic face and the failure laws act on this tick's pose and solve.
//
// PARAMETERS. Per label, from the scene's label table (numbers; the provenance of each stays with the Python builder,
// ``physics_world.CUTTING_PARAMETERS``): ``cuttingToughnessNPerMm`` Gc, ``wedgeResistanceMPa`` H (absent: 0),
// ``punctureStrengthMPa``, ``fragmentationRelativeRate`` (0 or absent: the ultrasonic face never takes it),
// ``fragmentationKind`` (an integer for the per-kind ledger) and ``vesselWall`` (1: a cut cell is booked as a cut
// vessel). A label without Gc is never cut by an edge; without a puncture strength it never punctures.
// F6c, ``vesselCutRevision`` 1 on a vessel-wall label: the label is a thin-walled tube within its cells, and its edge cost per
// swept area is Gc_wall pi d t / A (``vesselWallCuttingToughnessNPerMm``, t = ``wallThicknessRatio`` x d, d the calibre of
// the label's segments in the scene's fluid input, A = max(h^2, n V / L) the raster's section): severing the raster costs
// the wall's own section, not the solid voxel's (cell-weighted means for a label with segments of several calibres, which
// misprices its thinner and thicker vessels; a vessel label with no segment takes d = h, the grid floor: UNKNOWN).
// Per instrument (scene entry numbers): ``edgeRadiusMm`` and ``edgeIncludedAngleDeg`` of its sharp parts (defaults
// 0.01 mm and 15 degrees: B2's fixture wedge, not from the literature), and for a tool with an
// exact flat tube ``ultrasonicBaseRateMm3PerSecond``, ``aspirationCapacityMm3PerSecond``, ``ultrasonicStrokeMm``,
// ``suctionDrawMm``, ``defaultAmplitude`` and ``defaultAspiration`` (the hand's ``amplitude``/``aspiration``
// parameters override the last two). The tear strain is the soft region's ``tensileTearStrain``.
//
// 1. SHARP EDGE (parts whose form has the ``sharpEdge`` flag): one energy balance on the swept cut area for pushing,
//    slicing and closing jaws. The blade plane is the part's local X/Z plane (normal: local Y, the thickness); the
//    cutting edge is the line of each sharp capsule, cutting on both in-plane sides (the T1 profiles carry no spine).
//    Edge rows: points along each edge (at most half a sub-sample apart) whose probe one capsule radius plus half a
//    sub-sample out along the in-plane normal n lies in retained material (the grid's own lattice, a soft-active
//    sample at its rest position); a row costs c = Gc + H t per unit area, Gc the label's cutting toughness and H t
//    the plastic work of forcing the wedge (thickness t) through a material with indentation hardness H. t is the
//    declared wedge (edge radius rho, included angle theta) at the depth of material on the blade's flanks behind the
//    row, t = 2 rho + 2 depth tan(theta / 2), at most the part's cover. The grid stores the full track, so the
//    effective thickness for pricing and clearance is the cover diameter (at least H per volume). The
//    bevel thickness is reported separately. A label without Gc is a wall (never cut).
//    Moving the edge by a planar displacement d (in-plane translation and rotation about the blade normal) sweeps the
//    area dA = sum over rows of length x max(0, n . motion) and costs W = sum of c dA. The hand drives through its
//    coupling spring (stiffness k, kr; force within the cap): from the command offset D the trial pose takes the
//    displacement that minimises 1/2 |D - d|_K^2 + W(d) (the driver's balance against a rate-independent
//    dissipation): the hand's force f = K (D - d) lies in the set of resistances sum lambda_j c_j l_j n_j
//    (0 <= lambda <= 1), d = 0 when the material resists the whole drive, and f . d = W exactly. A push into the
//    edge is the old line-load form (f = c L); a draw along the blade plane cuts to the depth where c x depth equals
//    the force along the motion; pressing an inclined edge sinks it only while the normal force exceeds c x depth /
//    tan(alpha); motion out of the blade plane is left to the contact family (the flat of the blade cuts nothing).
//    The trial advances in steps of at most half a sub-sample of edge motion (re-probing the material after each),
//    at most ``MAX_ADVANCE_MM`` per tick; a retained sample inside a sharp capsule spends its own label's paid volume
//    (paid area times the cover width). It runs inside the contact stage after the hands move
//    (``edges``), from the cut front (state: the continuous pose up to which the cut is paid, kept while the tool stays
//    within a sub-sample of it) toward this tick's command; on static material the contact sweep then takes the tool to
//    the trial pose in the blade plane (``Contact::set_target``), so the hand feels the law's force without latency.
// 1b. SPLIT (``edgeSplitRevision`` 2 on a knife or scissors; 1 or absent: the kerf above). The same rows, balance, front and areas, but the
//    edge takes no sample. Where it has passed, it cuts the links between the sub-samples on the two sides of its plane
//    (``MaterialGrid::sever``): every link that joins the sides within the sharp capsules' outline, less the contact tolerance.
//    A sample that already has a face on such a cut keeps its side, so a stroke led beside its own cut follows it and leaves no
//    sliver. A spot of up to HOLE_LINKS links that the edge has passed all round is cut with it, unless that would leave a
//    sample loose. Nothing crosses the cut afterwards: not an element, not a tie, not a bond, not a held piece. Its two faces bear on
//    each other (soft_coupling.hpp, lip_rows). To contact the knife is a sheet in its plane with the declared wedge as its
//    thickness, not its round cover. Nothing is removed, so the ledger books the cells and no volume.
//    Closing jaws cut in the plane midway between their two edges, under the energy balance below, where the tissue now is.
//    Scissor closingEdgeRevision 3 is the exception to a two-sided cutting edge: translation, opening and
//    the outer faces are blunt. Only closure cuts with the inside edge outside the blunt toe's cover.
//    Closing jaws (sharp parts that move with the aperture): the aperture closes in steps of half a sub-sample of
//    edge travel; a step is taken while its cost is at most the grip (``gripForceN`` on the hand, else the
//    instrument's ``gripForceCapN``, else 1 N) times the edges' travel; the aperture the edges reached is state.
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
//    A label with a ``bluntRevision`` fails this way only under a sharp or dissecting tool of a hand, or, by tension, in a
//    grip: under any other tool, and under a placed one, the thresholds mark its cells as overloaded (cause 256) and clear
//    nothing, so the room a retractor makes is displaced tissue. Revision 1: the same two thresholds. Revision 2 (every soft
//    label): the row must be past the strength, and so must the pressure over the tool's section (the force of the tool's
//    rows within the pressing part's radius of the row, over that part's pi (R^2 - r^2)); a turning burr clears as a sharp
//    tool does, and tension tears tissue that no blunt tool is on or has overloaded. Absent (older scenes): both clear.
//    With indentationRevision 2 a candidate row carrying no load cannot select an element for the local indentation
//    test or classify its tool as a cutting edge. The separate material tear front and pressure test are unchanged.
//
// LEDGER (state, archived): injured cells with a cause bit each (edge 1, fragmentation 2, puncture 4, tear 8, rotary 16, fracture 32,
// coagulation 64 booked by the fluid family, interface separation 128, overload without removal 256), cut
// vessel cells, removed sub-samples by label, by tool flag and by fragmentation kind. Published as ``injuryV1``
// keyed by cell (U32 rows of 2: cause bits, vessel flag).
//
// No rule names an instrument or a material: the inputs are part flags, tube geometry, numbers and label parameters.
#pragma once

#include <array>
#include <cstdint>
#include <functional>
#include <map>
#include <memory>
#include <set>
#include <string>
#include <vector>

#include "grid.hpp"
#include "thermal.hpp"
#include "world.hpp"

namespace resectionlab::physics {

constexpr const char* FIELD_INJURY = "injuryV1";
constexpr std::uint32_t CAUSE_EDGE = 1, CAUSE_FRAGMENTATION = 2, CAUSE_PUNCTURE = 4, CAUSE_TEAR = 8,
                        CAUSE_ROTARY = 16, CAUSE_BREAK = 32, CAUSE_SEPARATION = 128, CAUSE_OVERLOAD = 256;
constexpr const char* NO_TISSUE_IN_CUTTING_REGION = "NO_TISSUE_IN_CUTTING_REGION";
constexpr const char* BELOW_CUTTING_LOAD = "BELOW_CUTTING_LOAD";
// Cutting v10 (O1): a sharp edge on tissue driven mostly across its own plane (the flat of the blade leads): turn it (Q, E).
constexpr const char* BLADE_FLAT_ACROSS_CUT = "BLADE_FLAT_ACROSS_CUT";

struct CutMaterial {
    double toughness = 0., wedgeMPa = 0., punctureMPa = 0., fragmentation = 0.;
    double energy = 0., feedMPa = 0., exponent = 1., bendingMPa = 0., density = 0., pointMPa = 0.;
    bool scrapeBesideCut = false;
    double scrape = 0., scrapePress = 0.;   // N per mm of front to strip it off the bone, and the press (N) under which a blunt edge glides on it
    std::int32_t kind = -1;
    bool requiresShear = false;  // a plate needs declared strength as well as cutting toughness
    bool edgeCuttable = false, punctures = false, vessel = false, overloads = false, sectionPressure = false;
    int necksTear = 0;   // 1: necks along the lattice part under pull, 2: at any slant (soft.hpp NECKS)
    bool tipOverloads = false;   // a dissecting tip that strains it injures it like any blunt tool: it parts by its interfaces, not by indentation
    bool loadedIndentation = false;
};

struct Rotary {
    double thrust = 0., torque = 0., feed = 0., chip = 0., area = 0.;
    double handJ = 0., spindleJ = 0., workJ = 0., pendingJ = 0.;
    double breakN = 0., fractured = 0.;
};

struct HandCut {
    Rotary rotary;
    // state: the CUSA's carried remainders; the aperture the closing edges reached; the edge law's running totals
    double capacityCarryMm3 = 0., aspirationCarryMm3 = 0.;
    std::string jawInstrument;    // the instrument whose aperture ``jawAperture`` is
    double jawAperture = 0.;
    double areaTotalMm2 = 0., workTotalNmm = 0.;
    // the cut front: the pose up to which the edge law has paid for the cut (continuous; the lattice clears a sample
    // once the front holds it deeper than the contact tolerance), valid while the tool stays within a sub-sample of it
    bool frontValid = false;
    std::string frontInstrument;
    Pose front;
    // Swept volume paid for per label, valid only while continuing the same front.
    std::map<std::uint16_t, double> kerfMm3;
    // reports of the last tick (archived so a restored world reports identically)
    std::string law;              // the law that removed material: sharpEdge, fragmentation, puncture, tear, or ""
    std::string reason;           // why a driven law removed nothing (NO_TISSUE_IN_CUTTING_REGION, BELOW_CUTTING_LOAD)
    std::int64_t removedSubSamples = 0, emptiedCells = 0;
    std::map<std::uint16_t, std::int64_t> removedByLabel;   // removedSubSamples by label; not archived: the tick's outcome carries it
    double edgeLengthMm = 0.;     // the edge rows' length on material
    double lineLoadNPerMm = 0.;   // the hand's force on the edge over that length
    double requiredNPerMm = 0.;   // the cost per area of what was cut (W / dA), else the least cost of the rows
    double advanceMm = 0.;        // the trial's largest edge travel
    double areaMm2 = 0., workNmm = 0., wedgeMm = 0.;
    Vec3 edgeForce;               // N: the hand's force spent on the edge (the material's resistance, reversed)
    void save(Writer& w) const;
    void load(Reader& r, std::uint32_t version);
};

class Cutting : public Family {
public:
    static constexpr std::uint32_t VERSION = 10;
    explicit Cutting(std::shared_ptr<const Scene> scene);

    std::string name() const override { return "cutting"; }
    std::uint32_t version() const override { return revision_; }
    void save(Writer& w) const override;
    void load(Reader& r, std::uint32_t version) override;
    void before_hands(World& world, double dt) override;
    // The edge law for both hands on this tick's commands; the contact family calls it before its sweep.
    void edges(World& world);
    // ``bladeRevision`` 2: the sweep asks whether the hand also cuts these samples, which hold the blade up (``lean``: command - tool).
    bool nick(World& world, int slot, const std::vector<Vec3>& points, Vec3 lean);
    void after_families(World& world, double dt) override;
    void restored(World& world) override;
    void publish(World& world, Publication& out, std::uint64_t revision, bool full) override;

    const HandCut& hand(int slot) const { return hands_.at(static_cast<std::size_t>(slot)); }
    void end_stroke(int slot) {
        auto& h = hands_.at(static_cast<std::size_t>(slot));
        h.frontValid = false;
        h.kerfMm3.clear();
    }
    const CutMaterial& material(std::uint16_t label) const { return materials_[label]; }
    double edge_radius(const InstrumentEntry* entry) const;

    Thermal& thermal() { return thermal_; }
    const Thermal& thermal() const { return thermal_; }

    // Ledgers.
    // View only. Keep the most recent directly observed overload and a count so
    // the publication lane can skip frames. Reset on restore, never an input.
    struct Overload {
        std::uint64_t count = 0;
        std::uint16_t label = 0;
        std::string instrument;
    };
    const Overload& overload(int slot) const { return overloads_.at(slot); }
    const std::map<std::int64_t, std::uint32_t>& lacerated() const { return lacerated_; }
    // An external cut between ticks (a scripted fixture): clears the retained samples of ``edits`` and books them as
    // injury by ``cause`` (cut vessel cells included), as the laws of this family do.
    void cut(World& world, const std::vector<CellBits>& edits, std::uint32_t cause);
    // Another family's injury on a cell (the fluid family's coagulation, cause 64): booked and published here.
    void book_injury(std::int64_t cell, std::uint32_t cause) {
        auto& bits = lacerated_[cell];
        if ((bits | cause) == bits) return;
        bits |= cause;
        changed_.push_back(cell);
    }
    const std::vector<std::int64_t>& vessel_cut() const { return vesselCut_; }   // ascending
    const std::map<std::uint16_t, std::uint64_t>& removed_by_label() const { return byLabel_; }
    const std::array<std::uint64_t, 8>& removed_by_flag() const { return byFlag_; }   // index = ToolFlag
    const std::map<std::int32_t, std::uint64_t>& removed_by_kind() const { return byKind_; }

    struct Timing {
        double ms = 0., edgeMs = 0., fragmentationMs = 0., failureMs = 0.;
        double heatMs = 0.;  // included in failureMs, excludes publication
        std::int64_t candidates = 0;
    };
    const Timing& timing() const { return timing_; }

private:
    std::uint32_t revision_ = VERSION;  // v6: local tension; v7: interface work; v8: grip gauge; v9: blunt split;
                                        // v10 (O1): the blade's flat across the cut is said (BLADE_FLAT_ACROSS_CUT)
    // One directed bond per retained sample and outward face. Fraction of its fracture work already supplied.
    std::map<std::int64_t, double> peeled_;
    std::map<std::pair<std::uint16_t, std::uint16_t>, double> interfaces_;
    std::vector<bool> parting_;   // by label: it comes off some other one
    bool scrapes_ = false;            // the scene declares a layer that a pressed blunt edge strips off the bone
    bool globalPad_ = false;          // RESECTIONLAB_REFERENCE_PATHS=cutting-global-pad: the gather's former global pad
    bool fullStrainViews_ = false;
    bool allStrains_ = false;   // reference (S8): the failure test computes every piece's strain
    bool serialFront_ = false, serialGather_ = false;
    bool fineBuckets_ = false;    // cutting-fine-buckets: original 5 x 5 x 5 moving-sample search
    bool kerfRescan_ = false;     // cutting-kerf-rescan: every step measures every reachable sample; hashed sample search
    bool wholeGather_ = false;    // cutting-whole-gather: a blunt edge asks every sample around it, not only those at a parting layer
    bool perRowPuncture_ = false;
    bool fullBridgeFlood_ = false;
    struct EdgeProbe;  // inverse map shared by translating blades and closing jaws
    struct Point {
        std::int64_t cell = 0;
        int sub = 0;
        Vec3 p;                       // current position (deformed for active soft samples)
        bool soft = false;            // in an active soft region
    };
    // Retained samples of the cells within ``reach`` of the segments (current positions; soft-active cells deformed).
    // ``only``: the cells asked for; none: all.
    std::vector<Point> gather(World& world, const std::vector<std::pair<Vec3, Vec3>>& segments, double reach, const std::function<bool(std::int64_t)>& only = {}) const;
    void book(World& world, int slot, const std::vector<CellBits>& edits, std::uint32_t cause, int flag);
    // The retained static sample at ``q`` on the grid's own lattice (rest frame): its cell and sub-sample, or false.
    bool lookup(const MaterialGrid& grid, Vec3 q, std::int64_t* cell, int* sub) const;
    static std::vector<CellBits> edits_of(std::vector<std::pair<std::int64_t, int>> taken);
    void jaw_bite(World& world, int slot, const InstrumentEntry& entry);
    void rotary(World& world, int slot);
    void sharp_edges(World& world, int slot);
    struct Joined { CutLink link; Vec3 middle; double area = 0.; bool cut = false, hole = false; };
    std::vector<Joined> joined_across(const MaterialGrid& grid, const std::vector<Point>& points, double hs, Vec3 origin,
                                      Vec3 flatNormal, Vec3 e1, Vec3 e2) const;
    bool fill_holes(const MaterialGrid& grid, std::vector<Joined>& joined, std::map<std::uint16_t, double>& paid, double spare, double hs,
                    double& area, double& work, std::vector<CutLink>& severed) const;
    static bool parted(const MaterialGrid& grid, const EdgeProbe& probe, std::int64_t cell, int sub, Vec3 q, Vec3 flat, double hs,
                       std::array<MaterialGrid::Face, 6>& faces);
    void part(World& world, int slot, std::vector<CutLink> links);
    void unravel(World& world, std::vector<std::pair<std::int64_t, int>>& thin);
    void blunt_edges(World& world, int slot);
    bool scrape(World& world, int slot);
    void closing_jaws(World& world, int slot);
    void fragmentation(World& world, int slot, double dt);
    void failure(World& world);
    void bridges(World& world);
    struct Neck {
        int axis;
        std::set<std::int64_t> section, island;
    };
    std::vector<Neck> necks_;  // derived from retained geometry
    std::uint64_t bridgeRevision_ = ~std::uint64_t(0);

    std::shared_ptr<const Scene> scene_;
    std::vector<CutMaterial> materials_;   // index = label
    std::array<HandCut, 2> hands_;
    std::array<Overload,2> overloads_{};
    std::map<std::int64_t, std::uint32_t> lacerated_;
    std::vector<std::int64_t> vesselCut_;
    std::map<std::uint16_t, std::uint64_t> byLabel_;
    std::array<std::uint64_t, 8> byFlag_{};
    std::map<std::int32_t, std::uint64_t> byKind_;
    // publication (not state)
    bool published_ = false;
    std::vector<std::int64_t> changed_;
    Timing timing_;
    Thermal thermal_;
};

}  // namespace resectionlab::physics
