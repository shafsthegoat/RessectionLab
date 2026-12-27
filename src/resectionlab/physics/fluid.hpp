// The wet field (phase 5, unit P5a): liquid in open space, suction and irrigation, bleeding from a vessel network
// that answers to pressure, wound size, back-pressure and treatment, coagulation by electrical heat with a seal
// strength, and the liquid around the brain.
//
// ORDER. Registered after every family that changes geometry (grid, cutting, rigid, detachment): ``after_hands``
// deposits the electrical heat of the tick into the conducted temperature field (cutting's ``Thermal``, advanced in the
// cutting family's ``after_families``); ``after_families`` then moves the liquid on this tick's geometry, adds and
// removes it at the tools and wounds, integrates the thermal damage and decides the seals.
//
// 1. LIQUID IN OPEN SPACE. A cell's capacity is its open sub-samples (those the grid does not retain; a cell owned by a
//    moved body is open) less the union of posed solids in solidDisplacementRevision 1, times QUANTA_PER_SAMPLE
//    integer quanta. Hand tools, parked tools and rigid bodies occupy sub-sample centres at their actual poses.
//    Liquid displaced by a change of mask finds room through connected faces before transport. Soft tissue
//    displaced across a face of a liquid cell changes the capacity
//    by the face's open area times the normal displacement. Volumes are integer quanta per species (blood, irrigant,
//    cerebrospinal fluid): conservation is exact. Liquid lives in the TRACKED REGION: the declared box joined with the
//    box of every grid edit grown by ``regionMarginMm`` (the opening, followed as it grows); sparse (only cells
//    holding liquid are stored). Elevation is e(x) = -g^.x along the world's one gravity vector (patient frame,
//    never the camera); without a posture there is no gravity and the liquid stays where it is put.
//    The liquid of a cell fills its open sub-samples from its lowest one: its surface lies at floor + f (ceil - floor)
//    (f = volume / capacity; floor and ceil the lowest and highest open sub-sample faces along gravity). Transport is
//    the diffusion-wave law: between face neighbours a flux Q = K (Phi_i - Phi_j) of the hydraulic heads Phi, with K
//    the viscous (Hagen-Poiseuille) conductance of the face's open cross-section A as a square duct of length L (the
//    centre distance): K = rho g A^2 w / (28.45 mu L), mu and rho of the upstream cell's mixture, w = c^2 + (1 - c^2)
//    f_up^2 the wetted share of the face (c = |n.g^|: a face across gravity passes its full area, a face along the
//    floor the wetted depth squared). A cell full of liquid under a cell holding liquid is saturated: its head is not
//    its surface but the head the incompressible body gives it (no storage); every other cell stores S = capacity /
//    (ceil - floor) mm^3 per mm of head. Each substep solves the backward-Euler system
//    S/h (Phi' - Phi) + sum K (Phi' - Phi_n') = 0 (K lagged, upwind) by conjugate gradients preconditioned with an
//    incomplete Cholesky factor (no fill: exact for the bipartite face graph), over the nodes a conducting face couples
//    (a node without one is solved by a division), then moves trunc(h K (Phi'_i - Phi'_j)) quanta across each face; a
//    limiter shrinks fluxes until no cell is negative or over capacity (each face's integer applied to both sides:
//    exact). The system is the wet cells and their open in-region face neighbours, built once per active tick from the
//    state and grown as liquid reaches new cells, so the cost follows the wet set, not the region.
//    FALL ROUTING: support starts on a closed or partly solid floor, or across a drain beside a full floor cell,
//    and climbs open faces in contact with supported liquid (full to the saturation tolerance also counts).
//    Only supported saturated columns and their wet downstream jets transmit pressure. Unsupported liquid over an air gap
//    (the surface of the cell below lies under its floor) falls through the face along the axis nearest gravity by
//    explicit upwind sweeps of the same flux, Q = K_f (Phi_upper - Phi_lower) (a downward exit from the region spills):
//    each sweep visits those faces from the lowest up and moves min(V_upper, the room up to the upper floor,
//    trunc(Q h_s / q)) quanta, so a quantum moves at most one cell per sweep and no cell goes negative or over capacity
//    (conservative and monotone at any sweep length); n = ceil(max Q h / V_cell) sweeps per substep, at most
//    ``maxFallSweeps``. Those faces are not in the implicit solve. STABILITY: backward Euler on the M-matrix is
//    unconditionally stable and monotone; the substep follows the largest velocity of the solve's faces,
//    h = min(tick, CFL x L / v) (the previous substep's v, CFL = ``frontCfl``, declared 1), at most ``maxSubsteps``:
//    the lagged upwind law lets liquid enter at most one dry cell per substep, and the drain of a pool through an
//    orifice needs it (falling liquid does not count: it is routed).
//    A film thinner than ``retainedFilmMm`` on a cell's floor does not spread sideways, and a contact line advances
//    sideways onto a dry cell only from a film at least twice that thick (surface tension holds it; declared), so a
//    drained surface comes to rest instead of creeping for ever.
//    A face to an open cell outside the region (the region boundary, or liquid running off the head) is a sink at
//    that cell's floor: what crosses it is SPILLED. Rest is detected exactly: a substep that moves no quantum with no
//    source, sink, edit or deformation is a fixed point, and the family skips ticks until one of those changes. A wound is a
//    source only while it flows (F7): an open wound whose flow is zero (tamponaded, exhausted, its supply cut) does not keep
//    the field awake. The tick still evaluates every wound's pressures and flow (a zero step of the bleeding pass), so what a
//    sleeping wound reports is what it reported when the field ran; reference path ``fluid-wounds-awake`` is the old rule.
//    SOLVE REVISION (``fluidSolveRevision`` 1, F7; 0 keeps the paragraph above, reference path ``fluid-cold-start``). The pass that
//    finds the cells a substep fills past their capacity (below) switches them to conduits, which takes three solves (27, 32
//    and 33 CG iterations on the 2,862-node pool of the recorded session) and costs 185 iterations a tick. The same systems are
//    solved to the same residual tolerance in fewer iterations: the first pass starts from the better of the level and the
//    previous substep's heads, and the cells the last substep switched are switched from the start. A carried switch is kept
//    only if the solved head of its cell reaches the cell's ceiling (the cell would have filled); otherwise the canonical
//    sequence from the unswitched system runs. 185 -> 24 iterations a tick on that pool.
//    STEADY HOLD (``fluidSteadyRevision`` 1, F7, opt-in; 0 keeps the paragraph above, reference path ``fluid-no-hold``). The state
//    of a pool that is full and spills what bleeds into it is not a fixed point: integer flux truncation moves 500 to 600 cells by
//    0.16 to 0.3 % of a cell every tick (and the source cell, which takes 0.96 of its volume per substep, alternates between two
//    systems), so rest cannot be detected exactly. After an ENTRY WINDOW of STEADY_TICKS (40) consecutive ticks on which no tool,
//    body or cut changed, no hand drove liquid and every wound kept its cells, outlet cell and flow (0.1 % from tick to tick), the
//    liquid at the end of the window is compared with the liquid at its START (not tick to tick: a slow fill or drain moves under
//    any per-tick limit): every cell, in every species, moved by at most 500 quanta (the recorded pool drifts about 150), and every
//    connected pool gained or lost at most the larger of 2,000 quanta and a thousandth of what bled in during the window. A
//    trickle into a wide cavity, a pool draining while another fills and blood washing irrigant out of a pool fail it; a failed
//    window is followed by another that starts where it ended. Then the pool is CARRIED: no transport runs, the wounds still bleed
//    (flow, carry and ledger as in an awake tick) and what bleeds in is booked as spilled in the same substep, so the integer
//    ledger stays exact and the held volume constant (per species steadiness makes the spill of the bleeding species exact:
//    what enters is what leaves). A hold lasts at most HOLD_TICKS_MAX (800 ticks, 20 s) and is re-entered through a window, which
//    bounds what the entry test cannot see. Any of the conditions failing, or ``rest_`` being cleared by an edit, a tool, a
//    deformation beyond 1/128 of a cell's volume at a wet face (while held the tissue wall may move into the pool by up to that
//    much before it wakes it) or a cut, ends the hold on that tick, which solves from the carried field. The hold flag, the quiet
//    count, the ticks held and the window's liquid are archived (fluid version 5; a version 4 archive restores with the hold it carried, counting its 800 ticks from the restore).
// 2. SUCTION AND IRRIGATION. A driven hand (active, or an ``apply`` this tick) whose tool has a suction mouth
//    (``suctionMouth`` or the exact flat tube) and a part with the ``suction`` flag draws liquid at
//    Q = E3/E2's pressure-flow law dP = R_v Q + R_k Q^2 (R_v = 128 mu L / (pi d^4), R_k = K 8 rho / (pi^2 d^4)) with the
//    vacuum dP = ``maxVacuumKPa`` x ``aspiration`` (hand, else the instrument's ``defaultAspiration``), the bore d the
//    mouth's inner diameter and L the instrument's ``suctionTubeLengthMm`` (else the mouth's length); the mouth draws
//    air above the liquid, so the liquid flow is Q times the submerged share of a sphere of the mouth's radius about
//    the mouth centre below the local surface. It takes from the cells nearest the mouth. A hand with an
//    ``irrigation`` part adds irrigant at its nozzle at ``irrigationMlPerMin`` (hand), else ``irrigation`` (0..1) x the
//    instrument's ``irrigationMaxMlPerMin``. Both run per substep with exact carried remainders.
// 3. BLEEDING. Segments come from the scene (``FluidSceneInput``); a vessel label without segments gives one segment
//    per 6-connected component of its cells (calibre: one cell, the grid floor). Class pressure: arterial or venous
//    (UNKNOWN takes the arterial pressure by declaration: an unidentified vessel is treated as able to bleed like an
//    artery), minus rho_blood g h with h the site's height above the heart along gravity. A WOUND opens where the
//    cutting family's injury ledger books cut vessel cells: cells of one segment within ``woundJoinMm`` of an open wound
//    join it. Opening area: the cut cells' cleared sub-samples times the sub-sample face area, at most the lumen
//    (a nick is smaller than a transection). Outflow solves dP = R_v Q + R_k Q^2 with R_v the segment's own length and
//    calibre and R_k the orifice of the opening, dP = vessel pressure - back-pressure; back-pressure is the liquid
//    standing over the wound (rho g depth) plus the contact pressure of a tool pressing within one sub-sample of it
//    (the contact family's force over the touching part's cross-section). Blood enters the liquid at the wound's
//    CURRENT position (the soft family's displacement of its rest point). Clotting is off unless ``clotHalfTimeS`` > 0
//    (assumed-research): the conductance then halves every half time.
//    SUPPLY (``bleedingSupplyRevision`` 1, F6; 0 keeps the law above). A wound bleeds what its supply delivers. The
//    segment's graph is its cells joined through their 26 neighbours (centre distances in mm); a cell on a face of the
//    scene grid is where the vessel leaves the scene. The cells of every wound of the segment are taken out of the
//    graph. Each side of a wound is a stump, fed when it reaches such a cell, along the shortest centreline path L,
//    and unfed otherwise (no collateral: ASSUMED). A segment with no such cell is a fragment whose feeder the graph
//    does not show (connectivity UNKNOWN): one stump with L = 0. A fed stump has R = 128 mu L / (pi d^4) + R_beyond in
//    series with the orifice R_k = K rho / (2 A^2), where R_beyond = P_ref / Q_ref (d_ref / d)^n is the unseen tree
//    beyond the graph: the measured cut flow Q_ref of an artery of calibre d_ref at P_ref (``supplyReference*``),
//    scaled to the calibre by minimum work (``supplyCalibreExponent``). A transection (the opening reaches the lumen)
//    bleeds from every fed stump through its own lumen; a nick is one orifice of its opening fed by the stumps in
//    parallel. The stumps are derived from the wounds' cells and the scene, rebuilt when a wound's cells change, never
//    per tick and never archived. A wound left alone bleeds until it is sealed, tamponaded or the world is reset:
//    no spontaneous clotting is modelled (no opened primary source for a clotting time at a cut small vessel).
//    NETWORK (``bleedingSupplyRevision`` 2, F6e; 1 keeps the paragraph above). The wounds of a segment share its feeders.
//    Inlets are the connected groups of the segment's face cells, each fed through ONE unseen tree; the group nearest the
//    segment's first wound is proximal (full conductance), every other one feeds at ``supplyRetrogradeFraction`` (ASSUMED,
//    0..1) of it; a fragment has one unseen feeder. Only transected or sealed wounds block their cells (a nick leaves the
//    vessel open). Source, trees, Poiseuille side paths and orifices form one Kirchhoff network per segment, solved each
//    substep from every wound's back-pressure (orifices linearised, damped fixed point); rebuilt when a wound's cells,
//    transection or seal change. A calibre at the grid floor is UNKNOWN below it: the wound also reports its flow at
//    ``floorCalibreLowFraction`` and ``floorCalibreHighFraction`` of it (derived, not archived).
// 4. COAGULATION. A driven hand with ``electrode`` parts whose tips are within ``electrodeMaxGapMm`` with retained
//    tissue between them deposits ``electrodePowerW`` (hand, else instrument, else the declared default) into the
//    cells between the tips by retained sub-samples, only into cells below ``desiccationC`` (water boils: dried tissue
//    takes no current); the thermal damage integral Omega = int A exp(-Ea / R T) dt of every heated cell coagulates it
//    at Omega >= 1 (booked in the injury ledger, cause COAGULATION). A wound whose cells all hold damage is sealed with
//    the seal share phi = 1 - exp(-min Omega) of strength S = ``sealStrengthNPerMm`` x phi (Laplace: the seal bursts at
//    P = S / r of the vessel radius); a seal holds while the vessel pressure is below that, else it bursts and the
//    wound bleeds until more dose raises phi above its value at the burst. Heat on an intact vessel seals nothing.
//    STUMPS (``sealStumpRevision`` 1, opt-in; 0 seals a transection from either side). A transection bleeds from each of its
//    stumps (the segment's cells touching the wound that hold material and that no transection has taken, grouped through 26
//    neighbours; past other cuts where nothing else touches it), so min Omega also runs over them, each at its most dosed cell.
//    One sealed stump alone does not reduce the flow (the model holds one seal per wound). It rules only wounds that open the
//    whole lumen: a nick keeps the rule above.
//    CONTACT ELECTRODES (``electrodeRevision`` 1, opt-in; 0 heats only tissue on the straight line between the tips, so tips
//    resting on a surface or bridging a cut deliver nothing). Current passes when both tips touch tissue or liquid; the
//    declared power is spread as sigma |E|^2 of two opposite point sources over tissue and liquid within a gap of the tips,
//    with declared conductivities; the rest of the declared power is reported as lost (``electrodeLostW``: the share that falls
//    on liquid, and what tissue near ``desiccationC`` cannot take; a remainder, no model of steam). LIMITS: no check that the
//    matter between the tips conducts, so two dry islands parted by air still take the full power; the power is the declared
//    one whatever the impedance; tips in contact with each other (a short) carry no field and deliver nothing.
// 5. THE BRAIN'S LIQUID. ``submerged_fraction`` reports, for a soft region, the share of its surface faces open to the
//    tracked region that liquid covers. S5, the brain follows its fluid: after a tick that changed the liquid or the
//    grid, every soft region that declares an immersion fluid takes that share as its immersed fraction
//    (``Soft::set_submerged_fraction``: body force (rho - f rho_fluid) V g, through the dynamic step) once its
//    surroundings have held liquid and the start declared CSF (``coupled``, state); a start with no labelled CSF space
//    never couples (irrigant in its cavity included) and keeps its declared buoyancy. The share is followed to 1e-3 (and exactly to and from zero), so it changes smoothly as it drains.
//
// LEDGER (state): per species, quanta added (by source: declared, irrigation, bleeding), aspirated and spilled; held =
// added - aspirated - spilled exactly. Publication (tick thread, changed rows): ``fluid`` keyed by cell (F64 width 1,
// mm^3), ``fluidSpeciesV1`` (F64 width 3, mm^3 blood, irrigant, CSF), ``woundsV1`` keyed by wound id (F64 width 12; written
// when its content changed, F7), ``fluidLedgerV1`` keyed 0 (F64 width 12) and ``coagulationV1`` keyed by cell (F64 width 1,
// Omega; a row is written again when its dose moved by 1/1000 since it was last written, or crossed 1, F7).
//
// No rule names an instrument or a material: part flags, tube geometry, labels' declared classes and numbers.
#pragma once

#include <array>
#include <cstdint>
#include <map>
#include <memory>
#include <set>
#include <string>
#include <unordered_map>
#include <vector>

#include "grid.hpp"
#include "world.hpp"

namespace resectionlab::physics {

constexpr const char* FIELD_FLUID = "fluid";
constexpr const char* FIELD_FLUID_SPECIES = "fluidSpeciesV1";
constexpr const char* FIELD_WOUNDS = "woundsV1";
constexpr const char* FIELD_FLUID_LEDGER = "fluidLedgerV1";
constexpr const char* FIELD_COAGULATION = "coagulationV1";
constexpr std::uint32_t WOUND_WIDTH = 12, LEDGER_WIDTH = 12;
constexpr int SPECIES = 3;
constexpr int BLOOD = 0, IRRIGANT = 1, CSF = 2;
constexpr std::int64_t QUANTA_PER_SAMPLE = 1000;
constexpr double MMHG_PA = 133.322387415;
constexpr std::uint32_t CAUSE_COAGULATION = 64;

using Quanta = std::array<std::int64_t, SPECIES>;

struct FluidLedger {
    Quanta declared{}, irrigated{}, bled{}, aspirated{}, spilled{};
    Quanta added() const {
        Quanta out{};
        for (int s = 0; s < SPECIES; ++s) out[s] = declared[s] + irrigated[s] + bled[s];
        return out;
    }
};

struct Segment {
    std::string id;
    std::int32_t kind = 0;   // 0 UNKNOWN, 1 arterial, 2 venous
    double calibreMm = 1., lengthMm = 1.;
};

struct Wound {
    std::int32_t id = 0, segment = -1;
    std::vector<std::int64_t> cells;   // ascending: the cut vessel cells of this wound
    Vec3 rest;                         // rest-frame centre of the cut cells
    double openingMm2 = 0.;
    std::int64_t outflowQuanta = 0;    // blood that entered the liquid through this wound
    double carry = 0.;                 // fractional quanta carried
    double openedSeconds = 0.;
    bool sealed = false;
    double sealShare = 0., burstShare = -1.;   // phi now, phi at the last burst (-1: never burst)
    std::int32_t bursts = 0;
    // last tick's report (archived so a restored world reports identically)
    Vec3 position;
    double flowMm3PerS = 0., vesselPa = 0., backPa = 0., contactPa = 0., burstPa = 0.;
    // bleedingSupplyRevision 2 (derived each tick, not archived): the flow at the low and high end of the calibre range when
    // the segment's calibre is the grid floor (UNKNOWN below it), else equal to the flow; and whether it is floored.
    double flowLowMm3PerS = 0., flowHighMm3PerS = 0.;
    bool calibreUnknown = false;
    void save(Writer& w) const;
    void load(Reader& r);
};

struct FluidHand {
    double irrigationCarry = 0., suctionCarry = 0.;
    // last tick's report
    double aspiratedMm3 = 0., irrigatedMm3 = 0., suctionFlowMm3PerS = 0., submergedShare = 0., vacuumPa = 0.;
    double electricalJ = 0., electrodePowerW = 0.;
    std::int32_t electrodeCells = 0;
    double electrodeLostW = 0.;   // electrodeRevision 1: the declared power that did not heat tissue (last tick's report)
};

class Fluid : public Family {
public:
    static constexpr std::uint32_t VERSION = 6;   // 6: the electrodes' lost power (electrodeRevision 1), 5: the hold's entry window (F7), 4: the steady hold and solve revision (F7), 3: the tissue intrusion (S8), 2: the soft regions coupled to their liquid (S5)
    explicit Fluid(std::shared_ptr<const Scene> scene);
    ~Fluid() override;

    std::string name() const override { return "fluid"; }
    // S8: an archive whose tissue intrusion is empty keeps version 2 (and its bytes); a restore then starts the next
    // tick from the intrusion the uninterrupted run carries, so it changes nothing that tick would not change.
    // F7: a world that declares ``fluidSteadyRevision`` 1 archives its steady record (version 5); every other world keeps its bytes.
    // A world that declares ``electrodeRevision`` 1 archives the lost power it reported (version 6).
    std::uint32_t version() const override {
        return electrodeRevision_ == 1 ? VERSION : steadyRevision_ >= 1 || solveRevision_ >= 1 ? 5 : intrusion_.empty() ? 2 : 3;
    }
    void save(Writer& w) const override;
    void load(Reader& r, std::uint32_t version) override;
    void after_hands(World& world, double dt) override;
    void after_families(World& world, double dt) override;
    void restored(World& world) override;
    void publish(World& world, Publication& out, std::uint64_t revision, bool full) override;

    // --- between ticks (tests, scene set-up) ---
    void declare(const std::array<std::int64_t, 6>& box);   // inclusive voxel index box, or an empty box (lo > hi)
    const std::array<std::int64_t, 6>& declared() const { return declared_; }
    std::array<std::int64_t, 6> region(const World& world);
    // Add liquid of a species to cells (booked as declared), clipped to each cell's free capacity; returns quanta added.
    std::int64_t add(World& world, const std::vector<std::int64_t>& cells, const std::vector<std::int64_t>& quanta,
                     int species);
    // Fill every open cell of the inclusive voxel box below elevation ``level`` (mm along -g) with a species.
    std::int64_t fill_below(World& world, const std::array<std::int64_t, 6>& box, double level, int species);
    // Remove up to ``mm3`` nearest ``point`` (within ``radius``), booked as aspirated (spilled when ``spill``).
    double withdraw(World& world, Vec3 point, double radius, double mm3, bool spill);
    void set_vessel_pressure_override(std::int32_t segment, double pa);   // NaN clears; tests of seal bursting
    // Raise the thermal damage of cells by ``omega`` (tests that start from a known dose).
    void add_damage(const std::vector<std::int64_t>& cells, double omega);

    // --- queries ---
    const std::map<std::int64_t, Quanta>& liquid() const { return liquid_; }
    const FluidLedger& ledger() const { return ledger_; }
    Quanta held() const;
    double quantum_mm3() const { return quantum_mm3_; }
    std::int64_t capacity(const World& world, std::int64_t cell) const;   // quanta, rest geometry (no deformation)
    double head(const World& world, std::int64_t cell) const;   // the cell's surface (its floor when dry), mm
    double surface_over(World& world, std::int64_t cell) const;   // the surface of the liquid standing over it, mm
    const std::vector<Segment>& segments() const { return segments_; }
    const std::vector<Wound>& wounds() const { return wounds_; }
    const std::map<std::int64_t, double>& damage() const { return damage_; }
    const FluidHand& hand(int slot) const { return hands_.at(static_cast<std::size_t>(slot)); }
    double number(const char* key) const;
    double vessel_pressure(const World& world, std::int32_t segment, Vec3 at) const;   // Pa
    double submerged_fraction(World& world, int soft_region) const;
    double electrical_joules() const { return electricalJ_; }
    bool at_rest() const { return rest_; }
    // F7: ``fluidSteadyRevision`` (scene number; 0 the transport solves every tick a wound flows) and the steady record.
    int steady_revision() const { return steadyRevision_; }
    void set_steady_revision(int revision);   // 0 or 1; leaves the hold
    int solve_revision() const { return solveRevision_; }   // F7: ``fluidSolveRevision`` 1 starts the solve from the previous heads of every node
    void set_solve_revision(int revision);
    bool steady_hold() const { return steadyHold_; }
    std::uint32_t steady_ticks() const { return steadyTicks_; }
    std::uint32_t held_ticks() const { return heldTicks_; }
    int steady_why() const { return steadyWhy_; }
    int steady_wake() const { return steadyWake_; }

    struct Timing {
        double ms = 0., solveMs = 0., limiterMs = 0., sourcesMs = 0., assemblyMs = 0., fallMs = 0., deformMs = 0.;
        // assemblyMs includes fallMs; solveMs includes factorMs and cgMs. Publication follows ms.
        double graphMs = 0., factorMs = 0., cgMs = 0., displacementMs = 0., publishMs = 0.;
        double coupleMs = 0.;   // S5: the soft regions' immersion from their liquid
        double openWoundsMs = 0., coagulationMs = 0., positionsMs = 0.;   // F7 item 4: the tick's head, before any transport
        std::int64_t nodes = 0, substeps = 0, iterations = 0, movedQuanta = 0, limiterPasses = 0, wet = 0;
        std::int64_t coupled = 0, fallSweeps = 0, fallQuanta = 0;
        std::int64_t supplyVisits = 0;   // F6f: cells the bleeding supply network's labels settled or tested this tick
        bool skipped = false;
        bool steady = false;   // F7: the pool was carried (no transport) while its wounds' supply kept flowing
    };
    const Timing& timing() const { return timing_; }

    // F7 diagnostics (tests and measurements only; off by default, no effect on the state): one record per substep of the tick.
    struct StepTrace {
        std::int32_t substep = 0, nodes = 0, coupled = 0, saturated = 0, picards = 0, iterations = 0, iterationsAllWarm = 0;
        std::int32_t faces = 0, activeFaces = 0, nodesChanged = 0, nodesSolutionMoved = 0;
        double toleranceMmS = 0., initialResidual = 0., initialResidualAllWarm = 0., solutionMovedMax = 0.;
        std::int64_t sourceQuanta = 0, movedQuanta = 0, spilledQuanta = 0;
        std::int32_t facesChanged = 0, facesNew = 0, facesFlipped = 0, saturationFlips = 0, volumeChanged = 0;
        double kfRelMax = 0.;
        std::int32_t passIterations[4] = {0, 0, 0, 0}, passSwitched[4] = {0, 0, 0, 0};
        double passResidual[4] = {0., 0., 0., 0.};
        struct Worst { std::int64_t cell = -1; std::int32_t saturated = 0; std::int64_t vol = 0, cap = 0; double phi0 = 0., warm = 0., x = 0., residual = 0., diag = 0., rhs = 0.; };
        std::vector<Worst> worst;   // the five nodes of largest residual from the all-warm start
    };
    void set_trace(bool on) { traceOn_ = on; trace_.clear(); }
    const std::vector<StepTrace>& step_trace() const { return trace_; }

    // Tests: force a substep count (0: the adaptive rule), or refine the adaptive rule by an integer factor.
    void set_substeps(int n) { forcedSubsteps_ = n; }
    void set_refinement(int k) { refinement_ = std::max(1, k); }
    std::int64_t min_quanta() const {
        std::int64_t m = 0;
        for (const auto& [cell, q] : liquid_)
            for (auto x : q) m = std::min(m, x);
        return m;
    }

private:
    struct Geometry;
    struct System;   // the tick's transport system (derived, rebuilt every active tick from the state)
    std::int64_t cap(const MaterialGrid& grid, std::int64_t cell) const;   // capacity with the grid in hand
    void build_segments();
    void supply(World& world);   // bleedingSupplyRevision 1: each wound's fed stumps from the segment graph
    double supplied_flow(const Wound& w, std::size_t index, double dp_pa) const;
    void network(World& world);  // bleedingSupplyRevision 2: the wounds of each segment as one resistance network
    void network_flows(const std::vector<double>& back);   // solves it: each wound's flow (and its calibre range)
    void update_region(World& world);
    bool in_region(const std::array<std::int64_t, 3>& ijk) const;
    void deposit(World& world, std::int64_t cell, const Quanta& q);
    std::int64_t open_cell_near(World& world, Vec3 point) const;
    void settle_excess(World& world, std::int64_t cell);
    Quanta take(std::int64_t cell, std::int64_t amount);
    struct Sink {
        std::int64_t cell = -1, demand = 0;
        int slot = 0;
        Vec3 at;
    };
    void mark(std::int64_t cell);   // a cell's liquid changed outside the transport step
    void begin_system(World& world);
    std::int32_t node(const MaterialGrid& grid, std::int64_t cell, Quanta* held = nullptr);
    void expand(const MaterialGrid& grid, std::int32_t i);
    void sync_system(const MaterialGrid& grid, const std::vector<Sink>& sinks);
    void end_system();
    bool fall(const MaterialGrid& grid, double h);
    bool step(World& world, double h, double* velocity, std::vector<Sink>* sinks);
    void draw(World& world, const Sink& sink, bool* changed);   // a sink served directly (no transport)
    void sources(World& world, double h, bool* changed);
    bool drives_liquid(World& world, int slot) const;
    void suction(World& world, int slot, double h, std::vector<Sink>* sinks);
    void irrigation(World& world, int slot, double h, bool* changed);
    void bleeding(World& world, double h, bool* changed);
    void open_wounds(World& world);
    void electrodes(World& world, double dt);
    void contact_electrodes(World& world, int slot, const std::vector<Vec3>& tips, double radius, double power, double dt);
    double least_stump_dose(const MaterialGrid& grid, const Wound& w) const;
    void coagulation(World& world, double dt);
    void deformation(World& world, std::vector<std::int64_t>* displaced);
    void solids(World& world, std::vector<std::int64_t>* displaced);
    void draw_objects(const MaterialGrid& grid) const;   // the masks a dry field left undrawn
    std::uint64_t open_mask(const MaterialGrid& grid, std::int64_t cell) const;
    void annotate(World& world);

    std::shared_ptr<const Scene> scene_;
    const FluidSceneInput* input_ = nullptr;
    std::shared_ptr<const Geometry> geo_;   // the open space's geometry under the scene's gravity (immutable)
    bool displacement_ = false;   // scene declaration solidDisplacementRevision 1 (F4)
    std::int64_t pad_ = 0;                  // the region margin in cells
    double quantum_mm3_ = 0.;   // mm^3 per quantum

    // immutable, derived from the scene
    std::vector<Segment> segments_;
    std::unordered_map<std::int64_t, std::int32_t> segmentOf_;   // vessel cell -> segment
    std::vector<std::vector<std::int64_t>> segmentCells_;        // per segment, ascending
    int supplyRevision_ = 0;                                     // bleedingSupplyRevision (scene, F6)
    // Derived from the wounds' cells and the scene (never state): per wound, the centreline path (mm) of each fed stump
    // to where the vessel leaves the scene (0 for a fragment fed only through the tree beyond the graph) and the number
    // of stumps that reach no supply. Rebuilt when a wound's cells change or after a restore.
    struct Supply { std::vector<double> paths; std::int32_t unfed = 0; bool fragment = false; };
    // Revision 2: per segment with wounds, the inlet groups (connected sets of the segment's cells on a face of the scene, each
    // fed through one unseen tree; the proximal one fully, the others by ``supplyRetrogradeFraction``) and, per wound, its
    // fed sides (inlet group, centreline path mm) and whether it is a transection (one orifice per side) or a nick (one).
    struct Side { std::int32_t group = -1; double pathMm = 0.; };
    struct NetWound { std::size_t wound = 0; std::vector<Side> sides; bool transection = false; };
    struct Net { std::int32_t segment = -1; std::vector<double> treeFraction; std::vector<NetWound> wounds; };
    std::vector<Net> nets_;
    // F6f. A wound's sides are read from inlet labels over its segment's cells: per cell the shortest centreline path to an
    // inlet in integer nanometres and the inlet group it starts from, ordered as (path, group) so that every cell's label is
    // unique (ties go to the lower group). The labels are kept between updates and repaired outward from the cells a change
    // removes (network_repair); the full rebuild (network_rebuild, reference path ``fluid-supply-rebuild``) recomputes
    // every wound's labels; both give the same labels, hence the same bytes.
    struct Label { std::int64_t d; std::int32_t s; };   // s: inlet group; -1 unreached; -2 off the graph
    struct Step { int di, dj, dk; std::int64_t offset, units; };
    struct SegmentGraph {   // immutable per segment: adjacency (26-neighbourhood) and inlet groups
        std::vector<std::int32_t> start, adj;
        std::vector<std::int64_t> units;
        std::vector<std::int32_t> group;
        std::int32_t groups = 0;
        std::vector<std::uint8_t> mark;   // scratch of the repair, all zero between calls
    };
    struct Forest {   // per segment, derived (never state): rebuilt after a load or restore
        std::vector<Label> base;                            // the cells less those of blocked (transected or sealed) wounds
        std::map<std::size_t, std::vector<Label>> nick;     // per open nick: the base less its own cells
        std::map<std::size_t, std::vector<std::int64_t>> cells;   // per wound, the cells applied
        std::map<std::size_t, std::uint8_t> state;          // per wound, the transection | seal << 1 state applied
    };
    const std::vector<Step>& steps();
    SegmentGraph& segment_graph(std::int32_t segment);
    void network_float(const std::vector<std::uint8_t>& transected);     // supplyPathRevision 0 (F6e)
    void network_rebuild(const std::vector<std::uint8_t>& transected);
    void network_repair(const std::vector<std::uint8_t>& transected);
    std::int64_t label_field(const SegmentGraph& g, std::vector<Label>& L);
    std::int64_t repair(SegmentGraph& g, std::vector<Label>& L, const std::vector<std::int32_t>& removed);
    template <class Neighbours>
    void add_net_wound(Net& net, std::size_t i, bool transection, const std::vector<std::size_t>& own,
                       const std::vector<std::int32_t>& group, const std::vector<Label>& L, Neighbours&& neighbours) const;
    void finish_net(Net& net, std::int32_t groups) const;
    void fragment_net(Net& net, const std::vector<std::size_t>& list, const std::vector<std::uint8_t>& transected) const;
    int electrodeRevision_ = 0, sealStumpRevision_ = 0;   // scene declarations (section 4; 0: the laws of the recordings)
    int supplyPathRevision_ = 0;                     // scene declaration (F6f): 0 float paths rebuilt (F6e), 1 exact labels
    bool supplyRebuild_ = false;                     // reference path fluid-supply-rebuild (F6f)
    std::vector<Step> steps_;
    std::map<std::int32_t, SegmentGraph> graphs_;    // immutable, built on a segment's first wound
    std::map<std::int32_t, Forest> forests_;
    bool forestValid_ = false;                       // reset by load and restore
    std::vector<std::uint8_t> transected_;   // per wound, the transection (1) and seal (2) state the networks were built for
    std::vector<Supply> supply_;
    bool supplyValid_ = false;

    // state
    std::array<std::int64_t, 6> declared_{0, -1, 0, -1, 0, -1};
    std::map<std::int64_t, Quanta> liquid_;
    FluidLedger ledger_;
    std::array<FluidHand, 2> hands_;
    std::vector<Wound> wounds_;
    std::map<std::int64_t, double> damage_;   // thermal damage Omega per heated cell
    std::set<std::int64_t> coagulated_;
    std::map<std::int32_t, double> pressureOverride_;
    // The heads the last moving substep of a tick solved for the cells holding liquid (mm): the next solve's starting
    // point for saturated cells, kept in the state like the soft family's recent solutions (a restored world solves from
    // the same start). Not updated by a tick that moved nothing, so rest is an exact fixed point.
    std::vector<std::pair<std::int64_t, double>> heads_;   // ascending by cell
    double electricalJ_ = 0.;
    double velocity_ = 0.;   // the largest face velocity of the last substep (mm/s): the next tick's substep
    std::vector<std::uint8_t> coupled_;   // per soft region: its surroundings have held liquid (S5)

    // derived (not state)
    std::unique_ptr<System> sys_;
    std::vector<std::int64_t> touched_;   // cells whose liquid changed outside the step since the last sync
    std::uint64_t liquidEpoch_ = 0;       // counts changes of the liquid (the deformation pass's input)
    std::uint64_t coupledEpoch_ = ~std::uint64_t(0), coupledRevision_ = ~std::uint64_t(0);   // the last coupling's inputs
    void couple_immersion(World& world);
    bool traceOn_ = false;
    std::vector<StepTrace> trace_;
    std::map<std::pair<std::int64_t, std::int64_t>, std::pair<double, std::int32_t>> traceKf_;   // face (cells) -> kf, upwind side
    std::map<std::int64_t, std::pair<std::int64_t, std::uint8_t>> traceNode_;                   // cell -> volume, saturated
    bool deformValid_ = false;            // ``intrusion_`` is the deformation of the current inputs
    std::uint64_t deformRevision_ = 0, deformEpoch_ = 0;
    std::map<std::int64_t, std::int64_t> intrusion_;   // capacity taken (quanta, < 0 gives room) by displaced tissue
    std::array<std::int64_t, 6> auto_{0, -1, 0, -1, 0, -1};
    std::uint64_t seenRevision_ = 0;
    bool regionValid_ = false;
    bool rest_ = false;
    std::uint64_t restRevision_ = ~std::uint64_t(0);
    // F7 item 3: reference path ``fluid-wounds-awake`` keeps the old rule (any unsealed wound keeps the field awake).
    bool woundsAwake_ = false, noHold_ = false, noWarm_ = false;   // reference paths fluid-wounds-awake, fluid-no-hold, fluid-cold-start
    int solveRevision_ = 0;
    std::vector<std::int64_t> switchedCells_;   // F7 state (archived at version 4): the cells the last substep switched to conduits, ascending
    // F7 steady hold (``fluidSteadyRevision`` 1; opt-in). A pool fed by flowing wounds that nothing touches and whose liquid, per
    // cell, per species and per connected pool, has not moved beyond the limits below over an entry window is carried: no transport
    // runs, what the wounds bleed in is booked as spilled in the same tick. Any other event (a tool, tissue, a cut, suction, a
    // wound that changes) ends it the tick it happens and the transport resumes from the carried field. State (archived at
    // version 5): the hold flag, the quiet count, the ticks held, the signature of the wounds the hold was entered under and the
    // window's starting liquid.
    // The entry window. STEADY_TICKS consecutive ticks on which no tool, body or cut changed, no hand drove liquid and every wound
    // kept its cells, outlet cell and flow (STEADY_FLOW_TOLERANCE from tick to tick); then the liquid at the end of the window is
    // compared with the liquid at its START, per cell and per species (at most WINDOW_CELL_QUANTA each way) and per connected pool
    // (the sum of all species at most WINDOW_POOL_FLOOR_QUANTA or WINDOW_POOL_FRACTION of what bled in during the window). A
    // failed window starts the next one from where it ended. A hold lasts at most HOLD_TICKS_MAX ticks and is then re-entered
    // through a window, so what the entry test cannot see is bounded by that time.
    static constexpr std::uint32_t STEADY_TICKS = 40, HOLD_TICKS_MAX = 800;
    static constexpr std::int64_t WINDOW_CELL_QUANTA = 500, WINDOW_POOL_FLOOR_QUANTA = 2000;
    static constexpr double WINDOW_POOL_FRACTION = .001, STEADY_CELL_FRACTION = 1. / 128., STEADY_FLOW_TOLERANCE = 1e-3;
    std::int64_t steadyCellQuanta_ = 0;   // STEADY_CELL_FRACTION of a whole cell's volume, in quanta: the wall's allowance while held
    int steadyRevision_ = 0, steadyWhy_ = 0, steadyWake_ = 0;   // steadyWhy_: why the last awake tick was not quiet (bits; diagnostics)
    bool steadyHold_ = false;
    std::uint32_t steadyTicks_ = 0;
    struct WoundSignature {
        std::int64_t outlet = -1, cells = 0;
        double flow = 0.;
        bool sealed = false;
    };
    std::vector<WoundSignature> signature_;   // the wounds of the last quiet tick (the hold's, once held)
    bool holding_ = false;                    // transient: this tick's bleeding is booked, not transported
    // State (archived at version 5): the liquid and the blood booked at the start of the entry window, and the ticks held so far.
    std::vector<std::pair<std::int64_t, Quanta>> windowBase_;
    std::int64_t windowBled_ = 0;
    std::uint32_t heldTicks_ = 0;
    bool window_steady() const;
    void start_window();
    std::vector<WoundSignature> wound_signature(World& world) const;
    bool signature_matches(const std::vector<WoundSignature>& now) const;
    void hold_tick(World& world, double dt, double t0);
    void remember_resting_field(World& world);
    int forcedSubsteps_ = 0, refinement_ = 1;
    Timing timing_;
    // publication (not state)
    bool published_ = false;
    std::set<std::int64_t> dirty_;
    std::map<std::int64_t, double> publishedDamage_;
    bool damageLookup_ = false;
    bool woundsDirty_ = true;
    std::vector<std::int64_t> publishedWoundKeys_;
    std::vector<double> publishedWoundRows_;
    static constexpr double COAGULATION_QUANTUM = 1e-3;   // relative; see publish
    std::array<double, LEDGER_WIDTH> publishedLedger_{};
};

}  // namespace resectionlab::physics
