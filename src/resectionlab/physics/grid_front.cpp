// Sample the removing tools in their working frame before the edit. Distances are
// attached to the corresponding rest samples, just like the occupancy bits.
#include "grid.hpp"

#include <algorithm>
#include <cmath>
#include <limits>
#include <set>

#include "contact.hpp"
#include "cutting.hpp"
#include "soft.hpp"
#include "pool.hpp"

namespace resectionlab::physics {
namespace {

double parameter(const NumericMap& numbers, const char* key, double fallback = 0.) {
    for (const auto& [k, v] : numbers)
        if (k == key) return v;
    return fallback;
}

double cylinder(double side, double end) {
    const double x = std::max(0., side), y = std::max(0., end);
    return std::sqrt(x * x + y * y) + std::min(0., std::max(side, end));
}

}  // namespace

MaterialGrid::Front MaterialGrid::tool_front(World& world, int slot, std::uint32_t cause,
                                             const std::vector<CellBits>& edits, bool serial) const {
    const auto* soft = world.find<Soft>();
    const auto* cutting = world.find<Cutting>();
    const auto* contact = world.find<Contact>();
    const auto& sp = scene_->spacing();
    const double h = std::min({sp.x, sp.y, sp.z}) / GRID_N;
    const double tol = contact ? contact->parameters().stiffToleranceMm : .05;
    const double reach = 127. * uncut_quantum();
    const bool punch = slot >= 0 && cause == CAUSE_EDGE &&
        parameter(scene_->instrument(world.hands().hand[slot].instrument)->numbers, "biteRevision") == 1.;
    std::set<std::uint16_t> bitten;
    if (punch) for (const auto& e : edits) bitten.insert(label(e.cell));
    // Include the positive side and already cleared neighbours. The physical
    // journal must still contain exactly the cells that lost material.
    std::map<std::int64_t, std::uint64_t> taken;
    std::set<std::int64_t> cells;
    const auto radius = static_cast<int>(std::ceil(reach / (h * GRID_N)));
    for (const auto& edit : edits) {
        taken[edit.cell] |= edit.bits;
        const auto ijk = index(edit.cell);
        for (auto i = std::max<std::int64_t>(0, ijk[0] - radius); i <= ijk[0] + radius && i < ni_; ++i)
            for (auto j = std::max<std::int64_t>(0, ijk[1] - radius); j <= ijk[1] + radius && j < nj_; ++j)
                for (auto k = std::max<std::int64_t>(0, ijk[2] - radius); k <= ijk[2] + radius && k < nk_; ++k) {
                    const auto c = cell_of(i, j, k);
                    if (!label(c) || owner(c)) continue;
                    if (punch && !bitten.count(label(c))) continue;
                    const auto& m = cutting->material(label(c));
                    if ((cause == CAUSE_FRAGMENTATION && !(m.fragmentation > 0.)) ||
                        (cause == CAUSE_EDGE && !m.edgeCuttable) || (cause == CAUSE_PUNCTURE && !m.punctures)) continue;
                    cells.insert(c);
                }
    }
    Front out;
    // Keep extension samples out of the paid stroke calculation. Deform
    // them with the donating tissue, never the intervening layer.
    const auto gaps = cause == CAUSE_TEAR ? std::vector<Gap>{} : gap_cells(edits);
    out.reserve(cells.size() + gaps.size());
    for (const auto cell : cells) out.push_back({cell, {}});
    for (const auto& [cell, donor] : gaps) out.push_back({cell, {}, donor});
    // The cut front needs distances at all 64 sites, including empty space used to extend it.
    // In a clipped cell only the rest samples have a displacement. Extend the displacement of
    // the nearest such sample to the other sites, without loading or editing any of them.
    const auto section_row = [&](const FrontRow& sample, Vec3* row) {
        const auto* section = scene_->section(sample.cell);
        if (!section) return false;
        for (int s=0; s<GRID_SAMPLES; ++s) row[s] = sample_centre(sample.cell, s);
        if (!soft || cause == CAUSE_TEAR || !section->bits) return true;
        const auto material = sample.donor ? sample.donor : label(sample.cell);
        for (int r=0; r<static_cast<int>(soft->region_count()); ++r) {
            const auto& labels = soft->region_input(r).labels;
            if (!std::binary_search(labels.begin(), labels.end(), material)) continue;
            std::vector<Vec3> rest;
            for (auto bits=section->bits; bits; bits&=bits-1) rest.push_back(row[__builtin_ctzll(bits)]);
            const auto u = soft->displacement_at(r, rest);
            int next = 0;
            for (int s=0; s<GRID_SAMPLES; ++s) {
                int nearest = 0;
                if (section->bits >> s & 1u) nearest = next++;
                else for (int i=1; i<static_cast<int>(rest.size()); ++i) {
                    const auto a = row[s]-rest[i], b = row[s]-rest[nearest];
                    if (dot(a,a) < dot(b,b)) nearest = i;
                }
                row[s] = row[s] + u[nearest];
            }
            break;
        }
        return true;
    };
    std::vector<Vec3> points;
    if (serial) {
        points.reserve(out.size() * GRID_SAMPLES);
        for (const auto& sample : out) {
            const auto cell = sample.cell;
            if (scene_->section(cell)) {
                const auto i = points.size();
                points.resize(i+GRID_SAMPLES);
                section_row(sample, points.data()+i);
                continue;
            }
            std::vector<Vec3> row;
            row.reserve(GRID_SAMPLES);
            for (int s = 0; s < GRID_SAMPLES; ++s) row.push_back(sample_centre(cell, s));
            if (soft && cause != CAUSE_TEAR)
                for (int r = 0; r < static_cast<int>(soft->region_count()); ++r) {
                    const auto& labels = soft->region_input(r).labels;
                    if (std::binary_search(labels.begin(), labels.end(), sample.donor ? sample.donor : label(cell))) {
                        row = soft->deformed(r, row);
                        break;
                    }
                }
            points.insert(points.end(), row.begin(), row.end());
        }
    }
    if (cause == CAUSE_TEAR) {
        // Same principal-strain slabs as the failure law, restricted to the
        // elements that actually tore. A tear has no instrument or hand.
        for (auto& row : out) row.mm.fill(reach);
        for (int r = 0; r < static_cast<int>(soft->region_count()); ++r) {
            const auto& in = soft->region_input(r);
            if (!(in.tensileTearStrain > 0.)) continue;
            const std::int64_t s = in.cellsPerElement, nj = (nj_ + s - 1) / s, nk = (nk_ + s - 1) / s;
            // Only edited cells can receive a slab below. Invert that
            // predicate once, before measuring strain and finding the axes.
            // Include every piece sharing an edited element, in anchor order.
            const bool compact = !serial && !fullStrainViews_;
            std::vector<std::int64_t> touched;
            std::vector<Soft::StrainPiece> selected;
            if (compact) {
                for (const auto& edit : taken) {
                    if (!std::binary_search(in.labels.begin(), in.labels.end(), label(edit.first))) continue;
                    const auto ijk = index(edit.first);
                    touched.push_back((ijk[0] / s * nj + ijk[1] / s) * nk + ijk[2] / s);
                }
                if (touched.empty()) continue;
                std::sort(touched.begin(), touched.end());
            }
            const auto strains = compact ? soft->strains(r, &touched, &selected) : soft->strains(r);
            for (const auto& e : strains) {
                if (!(e.tensile > in.tensileTearStrain)) continue;
                const auto i = e.gid / (nj * nk), j = (e.gid / nk) % nj, k = e.gid % nk;
                const Vec3 centre = scene_->to_ras({i*s + .5*(s-1), j*s + .5*(s-1), k*s + .5*(s-1)});
                double values[3];
                hex8::M3 axes;
                hex8::sym_eigen(e.strain, values, &axes);
                const Vec3 normal{axes[2], axes[5], axes[8]};
                for (auto& row : out) {
                    const auto ijk = index(row.cell);
                    if (!taken.count(row.cell) || ijk[0]/s != i || ijk[1]/s != j || ijk[2]/s != k ||
                        !std::binary_search(in.labels.begin(), in.labels.end(), label(row.cell))) continue;
                    for (int b = 0; b < GRID_SAMPLES; ++b)
                        row.mm[b] = std::min(row.mm[b], std::fabs(dot(sample_centre(row.cell,b)-centre, normal)) - .5*h);
                }
            }
        }
        return out;
    }
    // The pre-edit state is immutable until clear_cells. Each worker
    // owns complete rows, in the same order as the journal and its gaps.
    // Only fragmentation needs its points again after the stroke reduction.
    std::vector<ToolSolid> solids;
    bool solidsKnown = false;
    const double shrink = cause == CAUSE_PUNCTURE ? h : 0.;
    // Most rows near a cut are farther from the tool than a distance is kept for. Inside one element a cell's samples stay
    // between its eight outermost ones, in whichever piece they lie, so those tell it without moving all 64. Such a row
    // changes nothing in the record unless a lost sample of its cell has yet to be marked as lost (the reference path
    // cutting-serial-front and the fragmentation cut ask every row).
    const auto clear = [&](FrontRow& row, std::vector<Vec3>& corners) {
        if (!solidsKnown) return false;
        const auto ijk = index(row.cell);
        corners.clear();
        for (int s : {0, 3, 12, 15, 48, 51, 60, 63}) {
            const auto& o = offsets_[s];
            corners.push_back(scene_->to_ras({ijk[0] + o.x, ijk[1] + o.y, ijk[2] + o.z}));
        }
        if (soft) {
            const auto material = row.donor ? row.donor : label(row.cell);
            for (int r = 0; r < static_cast<int>(soft->region_count()); ++r) {
                const auto& labels = soft->region_input(r).labels;
                if (!std::binary_search(labels.begin(), labels.end(), material)) continue;
                soft->spread(r, corners);
                break;
            }
        }
        Vec3 middle;
        for (const auto& p : corners) middle = middle + p;
        middle = middle * (1. / corners.size());
        double ball = 0.;
        for (const auto& p : corners) ball = std::max(ball, norm(p - middle));
        for (const auto& solid : solids)
            if (!(clearance(solid, middle, nullptr) - shrink - ball > reach + 1e-9)) return false;
        if (!row.donor) {
            const auto at = taken.find(row.cell);
            const auto lost = rest_mask(row.cell) & ~(mask(row.cell) & ~(at == taken.end() ? 0 : at->second));
            const auto old = lost ? fronts_.find(row.cell) : fronts_.end();
            for (int s = 0; s < GRID_SAMPLES; ++s)
                if ((lost >> s & 1u) && (old == fronts_.end() || old->second[s] > -1)) return false;
        }
        row.cell = -1;
        return true;
    };
    const auto rows = [&](auto consume) {
        if (serial) {
            for (std::size_t i = 0; i < out.size(); ++i) consume(i, points.data() + i * GRID_SAMPLES);
            return;
        }
        constexpr std::size_t chunk = 4;
        const auto run = [&](std::size_t t) {
            std::array<Vec3, GRID_SAMPLES> local;
            std::vector<Vec3> corners;
            const auto end = std::min(out.size(), (t + 1) * chunk);
            for (std::size_t i = t * chunk; i < end; ++i) {
                auto& sample = out[i];
                auto* row = points.empty() ? local.data() : points.data() + i * GRID_SAMPLES;
                const auto ijk = index(sample.cell);
                if (section_row(sample, row)) {
                    consume(i, row);
                    continue;
                }
                if (clear(sample, corners)) continue;
                for (int s = 0; s < GRID_SAMPLES; ++s) {
                    const auto& o = offsets_[s];
                    row[s] = scene_->to_ras({ijk[0] + o.x, ijk[1] + o.y, ijk[2] + o.z});
                }
                if (soft) {
                    const auto material = sample.donor ? sample.donor : label(sample.cell);
                    for (int r = 0; r < static_cast<int>(soft->region_count()); ++r) {
                        const auto& labels = soft->region_input(r).labels;
                        if (!std::binary_search(labels.begin(), labels.end(), material)) continue;
                        soft->deform_into(r, row, row, GRID_SAMPLES);
                        break;
                    }
                }
                consume(i, row);
            }
        };
        const auto tasks = (out.size() + chunk - 1) / chunk;
        if (soft) soft->pool().run(tasks, run);
        else for (std::size_t t = 0; t < tasks; ++t) run(t);
    };
    const auto& hand = world.hands().hand[static_cast<std::size_t>(slot)];
    const auto& shape = world.tool_shape(slot);
    const auto pose = world.tool_pose(slot);
    if (cause == CAUSE_FRAGMENTATION) {
        if (!serial) {
            points.resize(out.size() * GRID_SAMPLES);
            rows([](std::size_t, const Vec3*) {});
        }
        const auto tube = posed(*shape.flatTube, pose);
        const Vec3 axis = unit(tube.end - tube.start);
        const auto& params = scene_->instrument(hand.instrument)->numbers;
        const double amplitude = std::clamp(parameter(hand.parameters, "amplitude", parameter(params, "defaultAmplitude")), 0., 1.);
        const double aspiration = std::clamp(parameter(hand.parameters, "aspiration", parameter(params, "defaultAspiration")), 0., 1.);
        const double rim = parameter(params, "ultrasonicStrokeMm") * amplitude + .5*h;
        const double mouth = rim + parameter(params, "suctionDrawMm") * aspiration;
        double last = -std::numeric_limits<double>::infinity(), next = std::numeric_limits<double>::infinity();
        for (std::size_t i = 0; i < cells.size(); ++i) {
            const auto cell = out[i].cell; const auto bits = taken.find(cell) == taken.end() ? 0ULL : taken.at(cell);
            const auto retained = mask(cell);
            for (int s = 0; s < GRID_SAMPLES; ++s) {
                const auto w = points[i * GRID_SAMPLES + s] - tube.end;
                const double z = dot(w, axis), r = norm(w - z * axis);
                if (bits >> s & 1u) last = std::max(last, z);
                else if ((retained >> s & 1u) && z >= -tol && r <= tube.outerRadius && z <= (r < tube.innerRadius ? mouth : rim))
                    next = std::min(next, z);
            }
        }
        // The union extends back through the already opened track. A retained
        // bit behind this face is protected by the sign rule in clear_cells.
        const double end = std::isfinite(next) ? .5 * (last + next) : mouth;
        for (std::size_t i = 0; i < points.size(); ++i) {
            const auto w = points[i] - tube.end;
            const double z = dot(w, axis), r = norm(w - z * axis);
            out[i / GRID_SAMPLES].mm[i % GRID_SAMPLES] =
                std::min(cylinder(r - tube.outerRadius, z - std::min(rim, end)),
                         cylinder(r - tube.innerRadius, z - std::min(mouth, end)));
        }
        return out;
    }
    if (punch) {
        // The ram has not yet closed in book(). Sample the complete paid
        // stroke in the same current frame as the retained sample query.
        const auto bore = punch_throat(shape, pose, cutting->hand(slot).jawAperture);
        solids.push_back({true, bore.a, bore.b, bore.radius});
    } else if (cause == CAUSE_EDGE || cause == CAUSE_ROTARY) {
        const auto& cut = cutting->hand(slot);
        const bool flankOnly = cause == CAUSE_ROTARY &&
            parameter(scene_->instrument(hand.instrument)->numbers, "rotaryRevision") == 3.;
        const bool flatBurr = flankOnly &&
            parameter(scene_->instrument(hand.instrument)->numbers, "burrFaceRevision") == 2.;
        // The edge law can pay for a turn as well as translation. Sample
        // only as far as its paid pose, never as far as an unpaid command.
        const auto& end = cut.frontValid && cut.frontInstrument == hand.instrument ? cut.front : pose;
        const double aperture = cut.jawInstrument == hand.instrument ? cut.jawAperture : hand.aperture(shape);
        const double turn = turn_toward(pose.quaternion, end.quaternion, 4.).angle;
        double radius = 0.;
        for (const auto& cap : posed(shape, pose, aperture))
            radius = std::max({radius, norm(cap.a - pose.position), norm(cap.b - pose.position)});
        const auto delta = end.position - pose.position;
        const double travel = norm(delta) + radius * turn;
        const int steps = std::max(1, int(std::ceil(travel / (.5*h))));
        for (int step = 0; step <= steps; ++step) {
            const double t = double(step) / steps;
            const Pose at{pose.position + delta * t, turn_toward(pose.quaternion, end.quaternion, turn * t).q};
            const auto caps = posed(shape, at, aperture);
            for (std::size_t i = 0; i < caps.size(); ++i)
                if (cause == CAUSE_ROTARY && tool_flag(shape.parts[i].form) == ToolFlag::RotaryCutter)
                    solids.push_back({(flankOnly && shape.parts[i].form == Form::SideCutter) ||
                                      (flatBurr && shape.parts[i].form == Form::FlutedBurr),
                                      caps[i].a, caps[i].b, caps[i].radius});
                else if (cause == CAUSE_EDGE && tool_flag(shape.parts[i].form) == ToolFlag::SharpEdge)
                    solids.push_back({false, caps[i].a, caps[i].b, std::max(0., caps[i].radius - tol)});
        }
    } else {
        solids = tool_solids(shape, pose, hand.aperture(shape));
    }
    solidsKnown = !serial;
    rows([&](std::size_t i, const Vec3* row) {
        // A distance is kept up to ``reach`` and changes no faster than the point moves, so a solid farther than that from the
        // ball round the row's points says nothing about them (the reference path cutting-serial-front asks them all).
        std::vector<ToolSolid> close;
        if (!serial) {
            Vec3 middle;
            for (int s = 0; s < GRID_SAMPLES; ++s) middle = middle + row[s];
            middle = middle * (1. / GRID_SAMPLES);
            double ball = 0.;
            for (int s = 0; s < GRID_SAMPLES; ++s) ball = std::max(ball, norm(row[s] - middle));
            for (const auto& solid : solids)
                if (!(clearance(solid, middle, nullptr) - (cause == CAUSE_PUNCTURE ? h : 0.) - ball > reach + 1e-9)) close.push_back(solid);
        }
        for (int s = 0; s < GRID_SAMPLES; ++s) {
            double distance = reach;
            for (const auto& solid : serial ? solids : close)
                distance = std::min(distance, clearance(solid, row[s], nullptr) - (cause == CAUSE_PUNCTURE ? h : 0.));
            out[i].mm[s] = distance;
        }
    });
    out.erase(std::remove_if(out.begin(), out.end(), [](const auto& row) { return row.cell < 0; }), out.end());
    return out;
}

}  // namespace resectionlab::physics
