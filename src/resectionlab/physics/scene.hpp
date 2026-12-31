// The immutable scene of a native physics world: the grid, its frame, the labels, the label table and the
// instrument catalogue. Built once (through the binding, from the Python scene's arrays) and shared by every world
// that runs on it as ``std::shared_ptr<const Scene>``; nothing mutates it after construction.
#pragma once

#include <array>
#include <cstdint>
#include <map>
#include <memory>
#include <optional>
#include <string>
#include <utility>
#include <vector>

#include "math.hpp"
#include "soft_input.hpp"
#include "section.hpp"
#include <unordered_map>
#include "tools.hpp"

namespace resectionlab::physics {

// Ordered (key, value) pairs: the order is the declaration order the builder gave (the binding sorts keys), so it
// reaches the digest deterministically. Never an unordered container.
using NumericMap = std::vector<std::pair<std::string, double>>;

struct LabelEntry {
    std::uint16_t label = 0;
    std::string material;
    NumericMap properties;
    std::optional<SectionInput> section;
};

struct InstrumentEntry {
    std::string id;
    std::string name;
    double radiusMm = 1.;
    std::string effect;
    ToolShape shape;
    NumericMap numbers;   // defaults and limits (shaftRadiusMm, workingLengthMm, ...)
};

// The immutable inputs of the material grid (grid.hpp), taken once from the prepared start: the material at rest
// (the pia clip) and the material at time zero (what the start had already taken). Optional: a scene without them
// has no grid family. Sub-sample s of a cell is s = (a*n + b)*n + c for offsets a, b, c along voxel axes i, j, k.
struct MaterialSceneInput {
    std::int32_t subSamplesPerAxis = 4;      // only 4 is supported (a cell's 64 sub-samples are one u64)
    double bandMm = 2.;                       // the wall band of the display contract
    double pialDistanceQuantumMm = 0.;        // mm per int8 step of the pia distance bytes
    std::string law;                          // the material boundary law, 'pia-clipped-v1'
    std::string declarationJson;              // opaque JSON the wall declaration carries (removal declaration, digests)
    std::vector<std::int64_t> piaCells;       // ascending: the labelled cells whose pia distance row is not all +127
    std::vector<std::int8_t> piaValues;       // 64 per pia cell; a sub-sample is material at rest exactly when > 0
    std::vector<std::int64_t> startEmptied;   // cells empty at time zero, in the order they emptied (legacy removed)
    std::vector<std::int64_t> startCells;     // ascending: cells partly taken at time zero
    std::vector<std::uint64_t> startMasks;    // their retained sub-samples (a subset of the rest material)
    std::vector<std::pair<std::uint16_t, std::uint64_t>> startRemovedByLabel;   // ascending labels, sub-samples
};

// The wet field's immutable inputs (fluid.hpp, phase 5): the vessel network the prepared start knows (segments of
// connected vessel cells with a calibre and a class), the labels that are vessel walls with their class, and the
// declared numbers of the fluid laws (viscosities, densities, class pressures, the posture's heart-to-site vector, the
// seal and coagulation constants). Keys of ``numbers`` are sorted; their provenance stays with the Python builder
// (``physics_world.FLUID_PARAMETERS``) and is carried opaquely in ``provenanceJson``. Optional: without it the fluid
// family runs on its declared defaults with segments derived from no vessel labels (no bleeding).
struct VesselSegmentInput {
    std::string id;
    std::int32_t kind = 0;              // 0 UNKNOWN, 1 arterial, 2 venous
    double calibreMm = 0., lengthMm = 0.;
    std::vector<std::int64_t> cells;    // ascending
};

struct FluidSceneInput {
    std::vector<VesselSegmentInput> segments;
    std::vector<std::pair<std::uint16_t, std::int32_t>> vesselLabels;   // ascending labels, kind as above
    NumericMap numbers;
    std::string provenanceJson = "{}";
};

// New Sandbox scenes freeze their launch settings once. Old low-level
// callers can still exercise the environment switches directly.
struct SimulationProfile {
    std::string name;
    std::map<std::string, std::optional<std::string>> values;
};

struct SceneInput {
    std::optional<Vec3> gravityRasMPerS2;   // absent when the start has no posture
    std::array<std::int64_t, 3> shape{0, 0, 0};
    std::array<double, 16> affine{};          // voxel (i, j, k, 1) -> RAS mm, row major
    std::vector<std::uint16_t> labels;        // C order, labels[(i * nj + j) * nk + k]
    std::vector<LabelEntry> labelTable;       // sorted by label
    std::vector<InstrumentEntry> instruments; // in catalogue order
    std::optional<MaterialSceneInput> material;
    std::optional<SoftSceneInput> soft;       // the soft-tissue regions and the registered pial vertices (unit U2)
    std::optional<FluidSceneInput> fluid;     // the wet field's inputs (phase 5)
    std::optional<SimulationProfile> profile;
};

class Scene {
public:
    // Validates and freezes the input; throws std::invalid_argument on a malformed scene.
    static std::shared_ptr<const Scene> build(SceneInput input);

    const std::array<std::int64_t, 3>& shape() const { return shape_; }
    const std::array<double, 16>& affine() const { return affine_; }
    const std::array<double, 16>& inverse() const { return inverse_; }
    const Vec3& spacing() const { return spacing_; }
    const std::vector<std::uint16_t>& labels() const { return labels_; }
    const std::vector<LabelEntry>& label_table() const { return label_table_; }
    const std::vector<InstrumentEntry>& instruments() const { return instruments_; }
    const InstrumentEntry* instrument(const std::string& id) const;
    // The material grid's immutable inputs, or nullptr (validated by ``build``).
    const MaterialSceneInput* material() const { return material_ ? &*material_ : nullptr; }
    // The soft-tissue family's immutable inputs (soft_input.hpp), or nullptr.
    const SoftSceneInput* soft() const { return soft_ ? &*soft_ : nullptr; }
    // The wet field's immutable inputs, or nullptr.
    const FluidSceneInput* fluid() const { return fluid_ ? &*fluid_ : nullptr; }
    const auto& sections() const { return sections_; }
    // What ``join_sections`` did to a label's planes. ``parted``: pieces that the fit had parted from what the label joins them to.
    struct SectionFit { std::int64_t planes = 0, parted = 0, moved = 0, left = 0; double largestShiftMm = 0., volumeMm3 = 0., movedVolumeMm3 = 0.; };
    const auto& section_fits() const { return section_fits_; }
    const Section* section(std::int64_t cell) const {
        if (sections_.empty()) return nullptr;
        const auto it = sections_.find(cell);
        return it == sections_.end() ? nullptr : &it->second;
    }
    const std::string& digest() const { return digest_; }
    const std::string& profile_digest() const { return profileDigest_; }
    const char* setting(const char* key) const;

    bool gravityKnown() const { return gravity_.has_value(); }
    Vec3 gravity() const { return gravity_.value_or(Vec3{}); }
    Vec3 to_ras(Vec3 voxel) const;
    Vec3 to_voxel(Vec3 ras) const;

private:
    Scene() = default;
    void fit_sections();
    void join_sections(std::uint16_t label, const std::vector<std::uint16_t>& labels);
    std::map<std::uint16_t, SectionFit> section_fits_;
    std::unordered_map<std::int64_t, Section> sections_;
    std::array<std::int64_t, 3> shape_{};
    std::array<double, 16> affine_{}, inverse_{};
    Vec3 spacing_;
    std::optional<Vec3> gravity_;
    std::vector<std::uint16_t> labels_;
    std::vector<LabelEntry> label_table_;
    std::vector<InstrumentEntry> instruments_;
    std::optional<MaterialSceneInput> material_;
    std::optional<SoftSceneInput> soft_;
    std::optional<FluidSceneInput> fluid_;
    std::optional<SimulationProfile> profile_;
    std::string digest_, profileDigest_;
};

}  // namespace resectionlab::physics
