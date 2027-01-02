// The immutable soft-tissue inputs of a scene (unit U2): the regions the soft-tissue family solves and the registered
// pial vertices it moves. Built once from the prepared start (``physics_world.soft_input``) and frozen in the Scene.
#pragma once

#include <cstdint>
#include <optional>
#include <string>
#include <utility>
#include <vector>

namespace resectionlab::physics {

class Writer;

// One region: its own label set, material table, element edge and linear system. Bodies whose stiffness differs by
// orders of magnitude never share a region.
struct SoftRegionInput {
    std::string name;
    std::vector<std::uint16_t> labels;        // ascending, distinct
    std::vector<double> youngPa;              // equilibrium Young's modulus per label (parallel to labels)
    std::string materialLaw = "linear-corotational";
    std::vector<double> ogdenAlpha;          // one per label for ogden-1, empty for linear
    bool ogden() const { return materialLaw == "ogden-1"; }
    bool carriesWeight = false;   // the field of soft_field.hpp: 24 more numbers behind the creep
    std::size_t memorySize() const { return prony.size() * (ogden() ? 72 : 24) + (carriesWeight ? 24 : 0); }
    double poissonRatio = .495;
    std::vector<std::pair<double, double>> prony;   // (shear modulus / equilibrium shear modulus, tau seconds)
    double robinCoefficient = 1.5;            // far-field support k = c mu A / r on retained cut faces of the region
    double slidingPenaltyRatio = 100.;        // frictionless normal support at faces against ``slidingLabels``
    std::vector<std::uint16_t> slidingLabels; // ascending, distinct (bone and dura)
    // Tied support (phase 3): faces against these labels (static, retained) get an isotropic penalty
    // k = tiedPenaltyRatio mu A / (4 height) I on their four nodes: the layer is attached there until the material
    // across is cut away or moves with a body (a scalp to its pericranium, a dura to the inner table).
    double tiedPenaltyRatio = 100.;
    std::vector<std::uint16_t> tiedLabels;    // ascending, distinct, disjoint from labels and slidingLabels
    // 1 retains the permanent penalty. 2 declares a brittle adhesive layer, see soft.hpp.
    std::uint32_t peelRevision = 1;
    double peelEnergyNPerMm = 0., peelStiffnessNPerMm3 = 0.;
    std::int32_t cellsPerElement = 2;         // 1, 2 or 4 source cells per element edge
    double contusionStrain = .21;             // exposure ledger threshold (max of compressive and shear strain)
    double contusionDoseStrainSeconds = .05;
    double tensileTearStrain = .34;
    double viscositySeconds = 0.;       // an elastic region: shear viscosity over shear modulus; 0: none, it takes its place within a tick
    bool drawnElements = false;         // publish the region's pieces and node displacements for the drawing; not state, not in the digest
    // Buoyancy (phase 3): the density of the fluid the region is immersed in at the start (kg/m^3; 0: in air). While
    // the region is submerged its body force is (rho - rho_fluid) V g; its inertia is always rho V.
    double immersionDensityKgPerM3 = 0.;
    std::string provenanceJson = "{}";        // the provenance labels of every number above (opaque JSON)
};

// The registered pial vertices the soft-tissue family moves (``sourcePialBoundaryV1``): vertex ids (ascending) and
// their rest voxel coordinates as float32, exactly the Python ``PialSurface.ijk`` rows.
struct PialSceneInput {
    std::vector<std::uint32_t> vertices;
    std::vector<float> ijk;                   // 3 per vertex
};

struct SoftSceneInput {
    std::vector<SoftRegionInput> regions;
    PialSceneInput pial;
    // S8: the declared solver revision new worlds start with (1: S5's contact rounds; 2: rounds decided by inexact
    // solves, then one solve of the settled set to the tolerance). Absent (1) keeps the scene digest of earlier scenes.
    std::uint32_t solverRevision = 1;
    std::uint32_t contactRevision = 1;   // S10: 4 integrates unilateral pressure on mesh patches
    // The failure policy a new world starts with. 0 (absent) keeps the default (5) and the digest of earlier scenes.
    // 1: historical (a stalled settle is rest, a failed step is accepted), 2: atomic, 3: atomic with one cold restart,
    // 4: 3 with a converged flicker settle as rest, 5: 3 with the held reaction after a stop (soft.hpp).
    // RESECTIONLAB_NATIVE_FAILURE=1|2|3|4|5 overrides it on creation.
    std::uint32_t failureRevision = 0;
    // Absent keys contribute no bytes to a legacy scene. See COUPLING in soft.hpp.
    std::optional<std::uint32_t> couplingRevision;
    std::optional<double> couplingNormalNPerMm3, couplingTangentialNPerMm3;
};

// Validation (throws std::invalid_argument) and the scene digest's bytes of the soft inputs (defined in soft.cpp).
void check_soft_input(const SoftSceneInput& soft, const std::vector<std::uint16_t>& labels,
                      const std::vector<std::uint16_t>& declared_labels);
void write_soft_input(Writer& w, const SoftSceneInput& soft);

}  // namespace resectionlab::physics
