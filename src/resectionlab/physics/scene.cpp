#include "scene.hpp"

#include <algorithm>
#include <cmath>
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
    }

    std::shared_ptr<Scene> scene(new Scene());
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
    w.u64(scene->instruments_.size());
    for (const auto& tool : scene->instruments_) {
        w.str(tool.id);
        w.str(tool.name);
        w.f64(tool.radiusMm);
        w.str(tool.effect);
        write_numbers(w, tool.numbers);
    }
    w.end(mark);
    scene->digest_ = physics::digest(w.bytes());
    return scene;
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
