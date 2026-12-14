// The immutable soft-tissue inputs of a scene (unit U2): the regions the soft-tissue family solves and the registered
// pial vertices it moves. Built once from the prepared start (``physics_world.soft_input``) and frozen in the Scene.
#pragma once

#include <cstdint>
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
    double poissonRatio = .495;
    std::vector<std::pair<double, double>> prony;   // (shear modulus / equilibrium shear modulus, tau seconds)
    double robinCoefficient = 1.5;            // far-field support k = c mu A / r on retained cut faces of the region
    double slidingPenaltyRatio = 100.;        // frictionless normal support at faces against ``slidingLabels``
    std::vector<std::uint16_t> slidingLabels; // ascending, distinct (bone and dura)
    std::int32_t cellsPerElement = 2;         // 1, 2 or 4 source cells per element edge
    double contusionStrain = .21;             // exposure ledger threshold (max of compressive and shear strain)
    double contusionDoseStrainSeconds = .05;
    double tensileTearStrain = .34;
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
};

// Validation (throws std::invalid_argument) and the scene digest's bytes of the soft inputs (defined in soft.cpp).
void check_soft_input(const SoftSceneInput& soft, const std::vector<std::uint16_t>& labels,
                      const std::vector<std::uint16_t>& declared_labels);
void write_soft_input(Writer& w, const SoftSceneInput& soft);

}  // namespace resectionlab::physics
