#include "scene.hpp"

#include <algorithm>
#include <cmath>
#include <cstdlib>
#include <stdexcept>

#include "archive.hpp"

namespace resectionlab::physics {

namespace {

constexpr std::uint32_t SCENE_ARCHIVE_VERSION = 1;
constexpr std::int64_t MAX_CELLS = 128'000'000;

void invalid(const std::string& what) { throw std::invalid_argument("PHYSICS_SCENE_INVALID: " + what); }

void write_numbers(Writer& w, const NumericMap& map) {
    w.u64(map.size());
    for (const auto& [key, value] : map) {
        w.str(key);
        w.f64(value);
    }
}

void check_numbers(const NumericMap& map, const std::string& owner) {
    for (std::size_t i = 0; i < map.size(); ++i) {
        if (!std::isfinite(map[i].second)) invalid(owner + " number " + map[i].first + " is not finite");
        if (i && !(map[i - 1].first < map[i].first)) invalid(owner + " numbers need distinct sorted keys");
    }
}

void check_material(const MaterialSceneInput& m, const std::vector<std::uint16_t>& labels) {
    const auto cells = static_cast<std::int64_t>(labels.size());
    if (m.subSamplesPerAxis != 4)
        invalid("material grid: subSamplesPerAxis " + std::to_string(m.subSamplesPerAxis) +
                " is not supported (the native grid holds 4 per axis)");
    if (!std::isfinite(m.bandMm) || m.bandMm < 0. || m.bandMm > 64.) invalid("material grid: bandMm");
    if (!std::isfinite(m.pialDistanceQuantumMm) || m.pialDistanceQuantumMm < 0.)
        invalid("material grid: pialDistanceQuantumMm");
    if (m.piaValues.size() != m.piaCells.size() * 64) invalid("material grid: 64 pia values per pia cell");
    std::vector<std::uint64_t> rest(m.piaCells.size(), 0);
    for (std::size_t i = 0; i < m.piaCells.size(); ++i) {
        const auto cell = m.piaCells[i];
        if (cell < 0 || cell >= cells || (i && m.piaCells[i - 1] >= cell)) invalid("material grid: pia cells");
        if (!labels[cell]) invalid("material grid: pia row of an unlabelled cell");
        for (int s = 0; s < 64; ++s)
            if (m.piaValues[i * 64 + s] > 0) rest[i] |= std::uint64_t(1) << s;
    }
    const auto rest_mask = [&](std::int64_t cell) -> std::uint64_t {
        if (!labels[cell]) return 0;
        const auto at = std::lower_bound(m.piaCells.begin(), m.piaCells.end(), cell);
        return at != m.piaCells.end() && *at == cell ? rest[at - m.piaCells.begin()] : ~std::uint64_t(0);
    };
    if (m.startMasks.size() != m.startCells.size()) invalid("material grid: one start mask per start cell");
    for (std::size_t i = 0; i < m.startCells.size(); ++i) {
        const auto cell = m.startCells[i];
        if (cell < 0 || cell >= cells || (i && m.startCells[i - 1] >= cell)) invalid("material grid: start cells");
        const auto mask = m.startMasks[i];
        if (!mask || (mask & ~rest_mask(cell))) invalid("material grid: start mask outside the rest material");
    }
    std::vector<std::int64_t> emptied(m.startEmptied);
    std::sort(emptied.begin(), emptied.end());
    for (std::size_t i = 0; i < emptied.size(); ++i) {
        if (emptied[i] < 0 || emptied[i] >= cells || (i && emptied[i - 1] == emptied[i]))
            invalid("material grid: start emptied cells");
        if (std::binary_search(m.startCells.begin(), m.startCells.end(), emptied[i]))
            invalid("material grid: an emptied cell with a start mask");
    }
    for (std::size_t i = 0; i < m.startRemovedByLabel.size(); ++i)
        if (i && m.startRemovedByLabel[i - 1].first >= m.startRemovedByLabel[i].first)
            invalid("material grid: start removed-by-label needs distinct sorted labels");
}

void write_material(Writer& w, const MaterialSceneInput& m) {
    const auto mark = w.begin("material", 1);
    w.u32(static_cast<std::uint32_t>(m.subSamplesPerAxis));
    w.f64(m.bandMm);
    w.f64(m.pialDistanceQuantumMm);
    w.str(m.law);
    w.str(m.declarationJson);
    w.u64(m.piaCells.size());
    for (auto cell : m.piaCells) w.i64(cell);
    w.raw(m.piaValues.data(), m.piaValues.size());
    w.u64(m.startEmptied.size());
    for (auto cell : m.startEmptied) w.i64(cell);
    w.u64(m.startCells.size());
    for (std::size_t i = 0; i < m.startCells.size(); ++i) {
        w.i64(m.startCells[i]);
        w.u64(m.startMasks[i]);
    }
    w.u64(m.startRemovedByLabel.size());
    for (const auto& [label, count] : m.startRemovedByLabel) {
        w.u32(label);
        w.u64(count);
    }
    w.end(mark);
}

}  // namespace

std::shared_ptr<const Scene> Scene::build(SceneInput in) {
    for (auto n : in.shape)
        if (n <= 0) invalid("shape");
    const auto cells = in.shape[0] * in.shape[1] * in.shape[2];
    if (cells > MAX_CELLS) invalid("more than 128 million cells");
    if (static_cast<std::int64_t>(in.labels.size()) != cells) invalid("labels do not match the shape");
    for (double v : in.affine)
        if (!std::isfinite(v)) invalid("affine is not finite");
    const auto& a = in.affine;
    if (std::fabs(a[12]) > 1e-9 || std::fabs(a[13]) > 1e-9 || std::fabs(a[14]) > 1e-9 || std::fabs(a[15] - 1.) > 1e-9)
        invalid("affine last row");
    const double c00 = a[5] * a[10] - a[6] * a[9], c01 = a[6] * a[8] - a[4] * a[10], c02 = a[4] * a[9] - a[5] * a[8];
    const double det = a[0] * c00 + a[1] * c01 + a[2] * c02;
    if (std::fabs(det) < 1e-9) invalid("affine is singular");

    std::vector<bool> declared(65536, false);
    for (std::size_t i = 0; i < in.labelTable.size(); ++i) {
        const auto& entry = in.labelTable[i];
        if (entry.label == 0) invalid("label 0 is background and takes no entry");
        if (i && !(in.labelTable[i - 1].label < entry.label)) invalid("label table needs distinct sorted labels");
        if (entry.material.empty()) invalid("label without a material");
        check_numbers(entry.properties, "label " + std::to_string(entry.label));
        declared[entry.label] = true;
    }
    declared[0] = true;
    for (auto label : in.labels)
        if (!declared[label]) invalid("label " + std::to_string(label) + " has no declared material");
    for (std::size_t i = 0; i < in.instruments.size(); ++i) {
        const auto& tool = in.instruments[i];
        if (tool.id.empty()) invalid("instrument without an id");
        for (std::size_t j = 0; j < i; ++j)
            if (in.instruments[j].id == tool.id) invalid("duplicate instrument " + tool.id);
        if (!std::isfinite(tool.radiusMm) || tool.radiusMm <= 0) invalid("instrument radius " + tool.id);
        check_numbers(tool.numbers, "instrument " + tool.id);
        in.instruments[i].shape.instrument = tool.id;
        // edgeSplitRevision 2: a knife parts tissue without taking any (cutting.hpp 1b). Blades that close keep their kerf.
        const auto number = [&](const char* key, double otherwise) {
            for (const auto& [name, value] : tool.numbers) if (name == key) return value;
            return otherwise;
        };
        if (const auto split = number("edgeSplitRevision", 1.); split != 1.) {
            const auto& parts = tool.shape.parts;
            const auto edge = [](const ToolPart& p) { return tool_flag(p.form) == ToolFlag::SharpEdge; };
            if (split != 2. || std::none_of(parts.begin(), parts.end(), edge) ||
                std::any_of(parts.begin(), parts.end(), [&](const auto& p) { return edge(p) && p.form == Form::ScissorEdge; }))
                invalid("edgeSplitRevision of " + tool.id);
            in.instruments[i].shape.splitEdgeMm = number("edgeRadiusMm", .01);
            in.instruments[i].shape.splitSlope = std::tan(.5 * number("edgeIncludedAngleDeg", 15.) * M_PI / 180.);
        }
        tool.shape.validate();
    }
    if (in.material) check_material(*in.material, in.labels);
    if (in.soft) {
        std::vector<std::uint16_t> table;
        for (const auto& entry : in.labelTable) table.push_back(entry.label);
        check_soft_input(*in.soft, in.labels, table);
    }

    if (in.fluid) {
        const auto cells = static_cast<std::int64_t>(in.labels.size());
        check_numbers(in.fluid->numbers, "fluid");
        for (std::size_t i = 0; i < in.fluid->vesselLabels.size(); ++i) {
            const auto& [label, kind] = in.fluid->vesselLabels[i];
            if (!label || kind < 0 || kind > 2 || (i && in.fluid->vesselLabels[i - 1].first >= label))
                invalid("fluid: vessel labels");
        }
        for (const auto& s : in.fluid->segments) {
            if (s.kind < 0 || s.kind > 2 || !std::isfinite(s.calibreMm) || !(s.calibreMm > 0.) ||
                !std::isfinite(s.lengthMm) || !(s.lengthMm > 0.) || s.cells.empty())
                invalid("fluid: segment " + s.id);
            for (std::size_t i = 0; i < s.cells.size(); ++i)
                if (s.cells[i] < 0 || s.cells[i] >= cells || (i && s.cells[i - 1] >= s.cells[i]))
                    invalid("fluid: segment cells " + s.id);
        }
    }

    std::shared_ptr<Scene> scene(new Scene());
    scene->gravity_ = in.gravityRasMPerS2;
    if (!std::isfinite(norm(scene->gravity()))) invalid("gravity");
    scene->shape_ = in.shape;
    scene->affine_ = in.affine;
    // Inverse of [R t; 0 1] is [R^-1, -R^-1 t; 0 1], R^-1 the adjugate over the determinant.
    const double r[9] = {a[0], a[1], a[2], a[4], a[5], a[6], a[8], a[9], a[10]};
    double inv[9] = {
        (r[4] * r[8] - r[5] * r[7]) / det, (r[2] * r[7] - r[1] * r[8]) / det, (r[1] * r[5] - r[2] * r[4]) / det,
        (r[5] * r[6] - r[3] * r[8]) / det, (r[0] * r[8] - r[2] * r[6]) / det, (r[2] * r[3] - r[0] * r[5]) / det,
        (r[3] * r[7] - r[4] * r[6]) / det, (r[1] * r[6] - r[0] * r[7]) / det, (r[0] * r[4] - r[1] * r[3]) / det};
    auto& m = scene->inverse_;
    for (int i = 0; i < 3; ++i) {
        m[4 * i + 0] = inv[3 * i + 0];
        m[4 * i + 1] = inv[3 * i + 1];
        m[4 * i + 2] = inv[3 * i + 2];
        m[4 * i + 3] = -(inv[3 * i + 0] * a[3] + inv[3 * i + 1] * a[7] + inv[3 * i + 2] * a[11]);
    }
    m[12] = m[13] = m[14] = 0.;
    m[15] = 1.;
    scene->spacing_ = {norm(Vec3{a[0], a[4], a[8]}), norm(Vec3{a[1], a[5], a[9]}), norm(Vec3{a[2], a[6], a[10]})};
    scene->labels_ = std::move(in.labels);
    scene->label_table_ = std::move(in.labelTable);
    scene->instruments_ = std::move(in.instruments);
    scene->material_ = std::move(in.material);
    scene->soft_ = std::move(in.soft);
    scene->fluid_ = std::move(in.fluid);
    scene->fit_sections();

    Writer w;
    const auto mark = w.begin("scene", SCENE_ARCHIVE_VERSION);
    for (auto n : scene->shape_) w.i64(n);
    for (double v : scene->affine_) w.f64(v);
    w.u64(scene->labels_.size());
    for (auto label : scene->labels_) {   // explicit little-endian u16
        w.u8(static_cast<std::uint8_t>(label & 0xff));
        w.u8(static_cast<std::uint8_t>(label >> 8));
    }
    w.u64(scene->label_table_.size());
    for (const auto& entry : scene->label_table_) {
        w.u32(entry.label);
        w.str(entry.material);
        write_numbers(w, entry.properties);
    }
    for (const auto& entry : scene->label_table_) if (entry.section) {
        const auto& s = *entry.section;
        const auto section = w.begin("section", s.revision);
        w.u32(entry.label);
        w.str(s.midSurface);
        w.f64(s.thicknessMm);
        w.str(s.evidence);
        w.str(s.source);
        w.end(section);
    }
    w.u64(scene->instruments_.size());
    for (const auto& tool : scene->instruments_) {
        w.str(tool.id);
        w.str(tool.name);
        w.f64(tool.radiusMm);
        w.str(tool.effect);
        write_numbers(w, tool.numbers);
    }
    for (const auto& tool : scene->instruments_)
        if (!tool.shape.parts.empty() || tool.shape.flatTube || tool.shape.suctionMouth) tool.shape.save(w);
    if (scene->material_) write_material(w, *scene->material_);   // absent: the digest of a scene without a grid
    if (scene->soft_) write_soft_input(w, *scene->soft_);         // absent: the digest of a scene without soft tissue
    if (scene->fluid_) {   // absent: the digest of a scene without wet-field inputs
        const auto fluid = w.begin("fluid", 1);
        const auto& f = *scene->fluid_;
        w.u64(f.segments.size());
        for (const auto& s : f.segments) {
            w.str(s.id);
            w.u32(static_cast<std::uint32_t>(s.kind));
            w.f64(s.calibreMm);
            w.f64(s.lengthMm);
            w.u64(s.cells.size());
            for (auto c : s.cells) w.i64(c);
        }
        w.u64(f.vesselLabels.size());
        for (const auto& [label, kind] : f.vesselLabels) {
            w.u32(label);
            w.u32(static_cast<std::uint32_t>(kind));
        }
        write_numbers(w, f.numbers);
        w.str(f.provenanceJson);
        w.end(fluid);
    }
    if (scene->gravityKnown()) {
        const auto gravity = w.begin("gravityRasMPerS2", 1);
        w.vec3(scene->gravity());
        w.end(gravity);
    }
    w.end(mark);
    scene->digest_ = physics::digest(w.bytes());
    // The state archive above stays byte-identical when delivery changes.
    // Bind the full launch declaration to that scene in a second digest.
    if (in.profile) {
        scene->profile_ = std::move(in.profile);
        Writer profile;
        const auto header = profile.begin("profiledScene", 1);
        profile.str(scene->digest_);
        profile.str(scene->profile_->name);
        profile.u64(scene->profile_->values.size());
        for (const auto& [key, value] : scene->profile_->values) {
            profile.str(key);
            profile.boolean(value.has_value());
            if (value) profile.str(*value);
        }
        profile.end(header);
        scene->profileDigest_ = physics::digest(profile.bytes());
    }
    return scene;
}

const char* Scene::setting(const char* key) const {
    if (!profile_) return std::getenv(key);
    const auto it = profile_->values.find(key);
    return it == profile_->values.end() || !it->second ? nullptr : it->second->c_str();
}

const InstrumentEntry* Scene::instrument(const std::string& id) const {
    for (const auto& tool : instruments_)
        if (tool.id == id) return &tool;
    return nullptr;
}

Vec3 Scene::to_ras(Vec3 v) const {
    const auto& a = affine_;
    return {a[0] * v.x + a[1] * v.y + a[2] * v.z + a[3], a[4] * v.x + a[5] * v.y + a[6] * v.z + a[7],
            a[8] * v.x + a[9] * v.y + a[10] * v.z + a[11]};
}

Vec3 Scene::to_voxel(Vec3 v) const {
    const auto& a = inverse_;
    return {a[0] * v.x + a[1] * v.y + a[2] * v.z + a[3], a[4] * v.x + a[5] * v.y + a[6] * v.z + a[7],
            a[8] * v.x + a[9] * v.y + a[10] * v.z + a[11]};
}

}  // namespace resectionlab::physics
