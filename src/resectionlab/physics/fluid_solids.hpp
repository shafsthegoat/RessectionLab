// Displacement by solids and by tissue deformation.
// Part of fluid.cpp, not a standalone header: fluid.cpp includes it once, at namespace scope, so the family still compiles as one
// unit with the same code and inlining.

// The union of the present objects' masks, drawn at the poses the last tick recorded.
void Fluid::draw_objects(const MaterialGrid& grid) const {
    auto& s = *sys_;
    s.undrawn = false;
    s.occupied.clear();
    for (auto& [key, obj] : s.objects) {
        if (!obj.drawn) {
            obj.masks.clear();
            const Raster raster{*scene_, grid, s.clip, geo_->reach, obj.masks};
            const auto& p = obj.pose;
            const Pose pose{{p[0], p[1], p[2]}, {p[3], p[4], p[5], p[6]}};
            if (obj.shape) raster.tool(*obj.shape, pose, p[7]);
            else raster.rigid(pose.position, pose.quaternion, obj.plane, obj.parts);
            obj.drawn = true;
        }
        for (const auto& [cell, bits] : obj.masks) s.occupied[cell] |= bits;
    }
}

// Merge only the cells entered or left. A second object covering the same sample
// keeps it closed. The previous masks let a newly covered cell expel its contents.
void Fluid::solids(World& world, std::vector<std::int64_t>* displaced) {
    if (!displacement_) return;
    auto& s = *sys_;
    const auto& grid = *world.find<MaterialGrid>();
    auto clip = region(world);
    // Include the outside cell of each potential spill face.
    for (int a = 0; a < 3; ++a) {
        auto& lo = clip[2 * a];
        auto& hi = clip[2 * a + 1];
        if (lo > hi || lo >= geo_->shape[a] || hi < 0) {
            clip = {0, -1, 0, -1, 0, -1};
            break;
        }
        lo = lo <= 0 ? 0 : lo - 1;
        hi = hi >= geo_->shape[a] - 1 ? geo_->shape[a] - 1 : hi + 1;
    }
    // Without liquid nothing can be displaced or woken: record what moved, draw nothing.
    const bool dry = liquid_.empty() && !s.eagerSolids;
    if (!dry && s.undrawn) draw_objects(grid);
    const bool resized = s.clip != clip;
    s.clip = clip;
    for (auto& [key, obj] : s.objects) obj.present = false;
    std::vector<std::int64_t> changed;
    auto diff = [&](const Masks& from, const Masks& to) {
        for (const auto& [cell, bits] : from) {
            const auto it = to.find(cell);
            if (it == to.end() || it->second != bits) changed.push_back(cell);
        }
    };
    // Rigid::remove returns detached cells to the grid unless they were excised.
    // Their old voids can hold liquid, far from the body's last pose.
    auto returned = [&](const Occupant& obj) {
        for (const auto& source : obj.sources) {
            const auto c = source.cell;
            if (grid.owner(c) || !grid.mask(c)) continue;
            const auto old = s.occupied.find(c);
            s.previous.emplace(c, old == s.occupied.end() ? GRID_FULL : ~old->second);
            if (liquid_.count(c)) displaced->push_back(c);
        }
    };
    enum { HandTool, Parked, Body };
    auto update = [&](int kind, std::uint64_t id, const Pose& pose, double aperture,
                      const ToolShape* shape, const RigidBody* body) {
        auto [it, added] = s.objects.try_emplace(std::make_pair(kind, id));
        auto& obj = it->second;
        obj.present = true;
        const auto p = pose.position;
        const auto q = pose.quaternion;
        const std::array<double, 8> key{p.x, p.y, p.z, q.x, q.y, q.z, q.w, aperture};
        if (!added && !resized && obj.shape == shape && obj.pose == key && (!body || obj.matches(*body))) return;
        obj.shape = shape;
        obj.pose = key;
        if (dry) {
            if (body) {
                if (added || !obj.matches(*body)) {
                    obj.sources = body->cells;
                    obj.parts = body->parts;
                }
                obj.plane = body->plane;
            }
            obj.drawn = false;
            s.undrawn = true;
            return;
        }
        Masks next;
        Raster raster{*scene_, grid, clip, geo_->reach, next};
        if (body) {
            if (added || !obj.matches(*body)) {
                returned(obj);
                obj.sources = body->cells;
                obj.parts = body->parts;
            }
            obj.plane = body->plane;
            raster.rigid(body->pose.position, body->pose.quaternion, body->plane, body->parts);
        } else raster.tool(*shape, pose, aperture);
        diff(obj.masks, next);
        diff(next, obj.masks);
        obj.masks.swap(next);
    };
    for (int slot : {LEFT, RIGHT}) {
        const auto& h = world.hands().hand[slot];
        if (!h.inserted) continue;
        const auto& shape = world.tool_shape(slot);
        update(HandTool, slot, world.tool_pose(slot), h.aperture(shape), &shape, nullptr);
    }
    if (const auto* grasp = world.find<Grasp>())
        for (const auto& p : grasp->placed())
            if (!p.attached) update(Parked, p.id, p.pose, p.aperture, &scene_->instrument(p.instrument)->shape, nullptr);
    if (const auto* rigid = world.find<Rigid>())
        for (const auto& [id, body] : rigid->bodies()) {
            if (!body.instrument.empty())
                update(Body, id, body.tip(), body.aperture, &scene_->instrument(body.instrument)->shape, nullptr);
            else update(Body, id, body.pose, 0., nullptr, &body);
        }
    for (auto it = s.objects.begin(); it != s.objects.end();) {
        if (it->second.present) { ++it; continue; }
        if (dry) {
            s.undrawn = true;
            it = s.objects.erase(it);
            continue;
        }
        returned(it->second);
        diff(it->second.masks, {});
        it = s.objects.erase(it);
    }
    std::sort(changed.begin(), changed.end());
    changed.erase(std::unique(changed.begin(), changed.end()), changed.end());
    for (auto cell : changed) {
        std::uint64_t bits = 0;
        for (const auto& [key, obj] : s.objects) {
            const auto it = obj.masks.find(cell);
            if (it != obj.masks.end()) bits |= it->second;
        }
        const auto old = s.occupied.find(cell);
        const auto before = old == s.occupied.end() ? 0 : old->second;
        if (bits == before) continue;
        if (bits) s.occupied[cell] = bits;
        else s.occupied.erase(cell);
        const auto vacant = ~tissue(grid, cell);
        if (!((bits ^ before) & vacant) || liquid_.empty()) continue;
        const auto inserted = s.previous.emplace(cell, vacant & ~before).second;
        const bool wet = liquid_.count(cell);
        if (wet && inserted) displaced->push_back(cell);
        // Opening a dry neighbour (including an exit) can wake a resting pool.
        bool near = wet;
        const auto ijk = grid.index(cell);
        for (int a = 0; a < 3 && !near; ++a)
            near = (ijk[a] && liquid_.count(cell - geo_->stride[a])) ||
                   (ijk[a] + 1 < geo_->shape[a] && liquid_.count(cell + geo_->stride[a]));
        if (near) {
            rest_ = false;
            deformValid_ = false;
            coupledEpoch_ = ~std::uint64_t(0);
        }
    }
}

// Soft tissue displaced across a face of a liquid cell takes (or gives) room: the face's open area times the
// displacement of the tissue cell's centre along the face normal into the liquid cell (the soft family's map).
void Fluid::deformation(World& world, std::vector<std::int64_t>* displaced) {
    std::map<std::int64_t, std::int64_t> next;
    const auto* soft = world.find<Soft>();
    const auto* grid = world.find<MaterialGrid>();
    if (soft && grid && !liquid_.empty()) {
        const Geometry& geo = *geo_;
        auto& by_region = sys_->contactBy;
        auto& points = sys_->contactAt;
        const bool rebuild = !deformValid_ || grid->revision() != deformRevision_ || liquidEpoch_ != deformEpoch_ ||
                             by_region.size() != soft->region_count();
        // The canonical nodal field and its interpolation topology determine displacement_at exactly.
        // Compare bytes, not a motion tolerance: a single changed node can cross a rounding boundary.
        if (rest_ && !rebuild && sys_->restingField.size() == points.size()) {
            bool same = true;
            for (std::size_t r = 0; r < points.size() && same; ++r) {
                if (points[r].empty()) continue;
                const int region = static_cast<int>(r);
                const auto& u = soft->field(region);
                const auto& last = sys_->restingField[r];
                same = !soft->report(region).topologyChanged && u.size() == last.size() &&
                       (u.empty() || std::memcmp(u.data(), last.data(), u.size() * sizeof(double)) == 0);
            }
            if (same) return;
            // Even if displacement rounds to the same intrusion, the old field is no
            // longer a valid key after a topology change. Refresh it on this tick.
            for (std::size_t r = 0; r < points.size(); ++r)
                if (!points[r].empty()) sys_->restingField[r] = soft->field(static_cast<int>(r));
        }
        if (rebuild) {
            std::unordered_map<std::uint16_t, int> region_of;
            for (std::size_t r = 0; r < soft->region_count(); ++r)
                for (auto label : soft->region_input(static_cast<int>(r)).labels) region_of.emplace(label, static_cast<int>(r));
            // (liquid cell, tissue cell, axis, sign toward the liquid cell) per region
            by_region.assign(soft->region_count(), {});
            points.assign(soft->region_count(), {});
            // Equal grid revisions imply identical neighbour masks and
            // owners. The open mask also includes moving, posed solids.
            // Every reused row must match both the cell and the open mask.
            auto& prior = sys_->wetFaces;
            auto& current = sys_->nextFaces;
            if (!deformValid_ || grid->revision() != deformRevision_) prior.clear();
            current.clear();
            if (!sys_->rescanFaces) current.reserve(liquid_.size());
            auto old = prior.begin();
            for (const auto& [cell, q] : liquid_) {
                const auto open = open_mask(*grid, cell);
                while (old != prior.end() && old->cell < cell) ++old;
                const bool reuse = old != prior.end() && old->cell == cell && old->open == open;
                System::WetFaces row = reuse ? *old : System::WetFaces{cell, open};
                const auto ijk = grid->index(cell);
                for (int ax = 0; ax < 3; ++ax)
                    for (int sgn : {-1, 1}) {
                        auto& pairs = row.pairs[2*ax + (sgn > 0)];
                        if (reuse && !pairs) continue;
                        auto q3 = ijk;
                        q3[ax] += sgn;
                        const auto nb = cell + sgn * geo.stride[ax];
                        if (!reuse) {
                            if (q3[ax] < 0 || q3[ax] >= geo.shape[ax]) continue;
                            const auto mask = grid->mask(nb);
                            if (!mask || grid->owner(nb)) continue;
                            const std::uint64_t mine = open & geo.layer[ax][sgn > 0 ? 3 : 0];
                            const std::uint64_t theirs = mask & geo.layer[ax][sgn > 0 ? 0 : 3];
                            const int shift = 3 * geo.subStride[ax];
                            pairs = popcount(mine & (sgn > 0 ? theirs << shift : theirs >> shift));
                            if (!pairs) continue;
                        }
                        const auto found = region_of.find(grid->label(nb));
                        if (found == region_of.end()) continue;
                        by_region[found->second].push_back({cell, nb, ax, -sgn, double(pairs) / 16. * geo.faceArea[ax]});
                        const auto* section = scene_->section(nb);
                        points[found->second].push_back(scene_->to_ras({double(q3[0]), double(q3[1]), double(q3[2])}) +
                                                        (section ? section->shift : Vec3{}));
                    }
                if (!sys_->rescanFaces) current.push_back(row);
            }
            current.swap(prior);
        }
        const auto& a = scene_->affine();
        for (std::size_t r = 0; r < by_region.size(); ++r) {
            if (points[r].empty()) continue;
            const auto u = soft->displacement_at(static_cast<int>(r), points[r]);
            for (std::size_t k = 0; k < u.size(); ++k) {
                const auto& c = by_region[r][k];
                // Unit normal from the tissue cell toward the liquid cell (voxel axis ``axis``, sign ``sign``).
                Vec3 n{a[c.axis], a[4 + c.axis], a[8 + c.axis]};
                n = unit(n) * double(c.sign);
                const double into = dot(u[k], n);
                if (into == 0.) continue;
                next[c.liquid] += static_cast<std::int64_t>(std::llround(into * c.area / quantum_mm3_));
            }
        }
    }
    for (auto it = next.begin(); it != next.end();) it = it->second ? std::next(it) : next.erase(it);
    if (!soft || !grid || liquid_.empty()) sys_->wetFaces.clear();
    deformValid_ = grid != nullptr;
    deformRevision_ = grid ? grid->revision() : 0;
    deformEpoch_ = liquidEpoch_;
    // F7: a carried pool keeps its intrusion while the tissue wall has moved less than STEADY_CELL_FRACTION of a cell's volume at
    // every wet face (a wall cannot be told from the quantisation wobble below that); beyond it the pool wakes.
    bool unmoved = false;
    if (steadyHold_ && steadyRevision_ >= 1) {
        unmoved = true;
        auto a = next.begin();
        auto b = intrusion_.begin();
        while (unmoved && (a != next.end() || b != intrusion_.end())) {
            std::int64_t d;
            if (b == intrusion_.end() || (a != next.end() && a->first < b->first)) d = (a++)->second;
            else if (a == next.end() || b->first < a->first) d = (b++)->second;
            else d = (a++)->second - (b++)->second;
            unmoved = std::llabs(d) <= steadyCellQuanta_;
        }
    }
    if (!unmoved && next != intrusion_) {
        rest_ = false;
        intrusion_ = std::move(next);
        for (const auto& [cell, q] : liquid_)
            if (sum(q) > capacity(world, cell)) displaced->push_back(cell);
    }
}
