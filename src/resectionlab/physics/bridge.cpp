// Minimal static bridge failure. Search for a narrow neck between opposing open cuts.
// Connectivity for candidate discovery is conservative (any retained cell is connected).
// Only a section whose loss isolates a finite island can fail. Attach does the definitive
// sub-sample flood after failure and owns detachment and body creation.
#include "cutting.hpp"
#include "contact.hpp"
#include "grasp.hpp"

#include <algorithm>
#include <set>

namespace resectionlab::physics {

void Cutting::bridges(World& world) {
    using Cell = std::int64_t;
    const auto& grid = *world.find<MaterialGrid>();
    const auto& shape = scene_->shape();
    const Cell stride[3] = {shape[1]*shape[2], shape[2], 1};
    auto retained = [&](Cell c) {
        return c >= 0 && materials_[grid.label(c)].bendingMPa > 0. && grid.mask(c) && !grid.owner(c);
    };
    auto next = [&](Cell c, int a, int sign) -> Cell {
        const auto x = grid.index(c)[a] + sign;
        return x < 0 || x >= shape[a] ? -1 : c + sign * stride[a];
    };
    // Cache by grid revision, including the empty result. Reconstruct from edits after restore.
    if (bridgeRevision_ != grid.revision()) {
        bridgeRevision_ = grid.revision();
        necks_.clear();
        std::set<std::pair<Cell,int>> considered;
        for (const auto& edit : grid.edited()) {
            if (edit.bits || !(materials_[grid.label(edit.cell)].bendingMPa > 0.)) continue;
            for (int transverse = 0; transverse < 3; ++transverse) {
                Cell seed = next(edit.cell, transverse, 1);
                if (!retained(seed)) continue;
                Cell far = seed;
                for (int i = 0; i < 4 && retained(far); ++i) far = next(far, transverse, 1);
                if (far < 0 || !grid.is_emptied(far) || !materials_[grid.label(far)].bendingMPa) continue;
                for (int axis = 0; axis < 3; ++axis) {
                    if (axis == transverse || considered.count({seed,axis})) continue;
                    const Cell left = next(seed, axis, -1), right = next(seed, axis, 1);
                    if (!retained(left) || !retained(right)) continue;
                    // Flood in one source plane for the section, then in 3D excluding that section.
                    auto flood = [&](Cell start, int skip, const std::set<Cell>& blocked, unsigned limit,
                                     Cell target = -1) {
                        std::set<Cell> found{start};
                        std::vector<Cell> queue{start};
                        for (std::size_t i = 0; i < queue.size(); ++i)
                            for (int a = 0; a < 3; ++a) if (a != skip)
                                for (int sign : {-1,1}) {
                                    const Cell c = next(queue[i], a, sign);
                                    if (c < 0 || found.size() > limit) return std::set<Cell>{};
                                    if (retained(c) && !blocked.count(c) && found.insert(c).second) {
                                        if (c == target) return found;
                                        queue.push_back(c);
                                    }
                                }
                        return found;
                    };
                    auto section = flood(seed, axis, {}, 64);
                    if (section.empty()) continue;
                    for (Cell c : section) considered.emplace(c, axis);
                    // A path around the section rules out this neck. Even if a complete
                    // flood would hit the limit or boundary, so would the other side's
                    // flood of the same component. Only an isolated side needs its loads.
                    auto island = flood(left, -1, section, 4096, fullBridgeFlood_ ? -1 : right);
                    if (island.count(right)) continue;
                    if (island.empty()) island = flood(right, -1, section, 4096);
                    if (island.size() <= section.size()) continue;
                    necks_.push_back({axis, std::move(section), std::move(island)});
                }
            }
        }
    }
    if (necks_.empty()) return;
    const auto sp = scene_->spacing();
    const double h[] = {sp.x/GRID_N, sp.y/GRID_N, sp.z/GRID_N};
    const double dv = h[0]*h[1]*h[2];
    const Vec3 zero = scene_->to_ras({});
    const Vec3 axes[] = {unit(scene_->to_ras({1,0,0})-zero), unit(scene_->to_ras({0,1,0})-zero),
                         unit(scene_->to_ras({0,0,1})-zero)};
    for (const auto& neck : necks_) {
        const int a = neck.axis, b = (a+1)%3, c = (a+2)%3;
        // Weakest of the four sub-cell planes, square-pixel moments about its centroid.
        std::array<std::vector<Vec3>, GRID_N> planes;
        double strength = 1e100;
        for (Cell cell : neck.section) {
            const auto mask = grid.mask(cell);
            strength = std::min(strength, materials_[grid.label(cell)].bendingMPa);
            for (int bit = 0; bit < GRID_SAMPLES; ++bit) if (mask >> bit & 1u) {
                const int ijk[] = {bit/16, bit/4%4, bit%4};
                planes[ijk[a]].push_back(grid.sample_centre(cell, bit));
            }
        }
        Vec3 f{}, moment{};
        bool broken = false;
        for (const auto& points : planes) {
            if (points.empty()) continue;
            Vec3 centre{};
            for (auto p : points) centre = centre + p;
            centre = centre * (1./points.size());
            f = moment = {};
            auto add = [&](Vec3 force, Vec3 p) {
                f = f + force;
                moment = moment + cross(p-centre, force);
            };
            for (Cell cell : neck.island) {
                const auto ijk = grid.index(cell);
                const double mass = materials_[grid.label(cell)].density * 1.e-9 * dv * __builtin_popcountll(grid.mask(cell));
                add(world.gravity() * mass, scene_->to_ras({double(ijk[0]), double(ijk[1]), double(ijk[2])}));
            }
            for (int slot : {LEFT, RIGHT}) {
                const auto& grip = world.find<Grasp>()->hand(slot);
                const auto& contact = world.find<Contact>()->hand(slot);
                if (grip.holding() && !grip.points.empty() && neck.island.count(grip.points.front().cell))
                    add(-1. * grip.reaction, contact.actual.position);
                else if (contact.stiff) {
                    auto near = grid.nearest(contact.actual.position, 2.5);
                    if (near && neck.island.count(near->cell)) add(contact.force, contact.actual.position);
                }
            }
            const double dA = h[b]*h[c], area = dA * points.size();
            const double axial = dot(f, axes[a]);
            const double shear = norm(f-axes[a]*axial) / area;
            // Uncoupled bending about section axes, rectangular pixel contribution via parallel axes.
            double stress = std::fabs(axial) / area;
            for (int i : {b,c}) {
                double I = 0., extent = 0.;
                for (auto p : points) {
                    const double x = dot(p-centre, axes[i]);
                    I += dA * (x*x + h[i]*h[i]/12.);
                    extent = std::max(extent, std::fabs(x)+.5*h[i]);
                }
                stress += std::fabs(dot(moment, axes[3-a-i])) * extent / I;
            }
            if (stress > strength || shear > strength/std::sqrt(3.)) { broken = true; break; }
        }
        if (broken) {
            std::vector<CellBits> edits;
            for (Cell cell : neck.section) edits.push_back({cell, grid.mask(cell)});
            book(world, -1, edits, CAUSE_BREAK, static_cast<int>(ToolFlag::Blunt));
            break;  // re-evaluate the changed topology after attachment
        }
    }
}

}  // namespace resectionlab::physics
