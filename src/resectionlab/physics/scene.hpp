// The immutable scene of a native physics world: the grid, its frame, the labels, the label table and the
// instrument catalogue. Built once (through the binding, from the Python scene's arrays) and shared by every world
// that runs on it as ``std::shared_ptr<const Scene>``; nothing mutates it after construction.
#pragma once

#include <array>
#include <cstdint>
#include <memory>
#include <string>
#include <utility>
#include <vector>

#include "math.hpp"

namespace resectionlab::physics {

// Ordered (key, value) pairs: the order is the declaration order the builder gave (the binding sorts keys), so it
// reaches the digest deterministically. Never an unordered container.
using NumericMap = std::vector<std::pair<std::string, double>>;

struct LabelEntry {
    std::uint16_t label = 0;
    std::string material;
    NumericMap properties;
};

struct InstrumentEntry {
    std::string id;
    std::string name;
    double radiusMm = 1.;
    std::string effect;
    NumericMap numbers;   // defaults and limits (shaftRadiusMm, workingLengthMm, ...)
};

struct SceneInput {
    std::array<std::int64_t, 3> shape{0, 0, 0};
    std::array<double, 16> affine{};          // voxel (i, j, k, 1) -> RAS mm, row major
    std::vector<std::uint16_t> labels;        // C order, labels[(i * nj + j) * nk + k]
    std::vector<LabelEntry> labelTable;       // sorted by label
    std::vector<InstrumentEntry> instruments; // in catalogue order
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
    const std::string& digest() const { return digest_; }

    Vec3 to_ras(Vec3 voxel) const;
    Vec3 to_voxel(Vec3 ras) const;

private:
    Scene() = default;
    std::array<std::int64_t, 3> shape_{};
    std::array<double, 16> affine_{}, inverse_{};
    Vec3 spacing_;
    std::vector<std::uint16_t> labels_;
    std::vector<LabelEntry> label_table_;
    std::vector<InstrumentEntry> instruments_;
    std::string digest_;
};

}  // namespace resectionlab::physics
