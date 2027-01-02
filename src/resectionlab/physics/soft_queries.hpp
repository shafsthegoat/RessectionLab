// Tie release, submersion and read-only queries of the soft family.
// Part of soft.cpp, not a standalone header: soft.cpp includes it once, at namespace scope, so the family still compiles as one
// unit with the same code and inlining.

void Soft::release_ties(int region, const OrientedBox& box) {
    auto& R = region_at(impl_->regions, region);
    const auto& sh = scene_->shape();
    const auto& labels = scene_->labels();
    const auto inside = [&](Vec3 p) {
        const Vec3 d = p - box.centre;
        const double h[3] = {box.half.x, box.half.y, box.half.z};
        for (int a = 0; a < 3; ++a)
            if (std::fabs(physics::dot(d, box.axes[static_cast<std::size_t>(a)])) > h[a]) return false;
        return true;
    };
    const auto lo = scene_->to_voxel(box.centre);
    const double reach = norm(box.half) / std::min({scene_->spacing().x, scene_->spacing().y, scene_->spacing().z}) + 1.;
    bool changed = false;
    for (std::int64_t i = std::max<std::int64_t>(0, std::int64_t(std::floor(lo.x - reach))); i <= std::min<std::int64_t>(sh[0] - 1, std::int64_t(std::ceil(lo.x + reach))); ++i)
        for (std::int64_t j = std::max<std::int64_t>(0, std::int64_t(std::floor(lo.y - reach))); j <= std::min<std::int64_t>(sh[1] - 1, std::int64_t(std::ceil(lo.y + reach))); ++j)
            for (std::int64_t k = std::max<std::int64_t>(0, std::int64_t(std::floor(lo.z - reach))); k <= std::min<std::int64_t>(sh[2] - 1, std::int64_t(std::ceil(lo.z + reach))); ++k) {
                const auto cell = (i * sh[1] + j) * sh[2] + k;
                if (R.slot[labels[static_cast<std::size_t>(cell)]] < 0) continue;
                if (!inside(scene_->to_ras(Vec3{double(i), double(j), double(k)}))) continue;
                changed |= R.releasedTies.insert(cell).second;
            }
    if (!changed) return;
    R.atRest = false;
    R.fullCheck = true;
    R.topoValid = false;   // supports are derived
}

bool Soft::tie_released(int region, std::int64_t cell) const {
    return region_at(impl_->regions, region).releasedTies.count(cell) != 0;
}

const std::set<std::int64_t>& Soft::released_ties(int region) const { return region_at(impl_->regions, region).releasedTies; }

void Soft::set_submerged(int region, bool submerged) {
    auto& R = region_at(impl_->regions, region);
    if (submerged && !(R.in->immersionDensityKgPerM3 > 0.)) invalid("region " + R.in->name + " declares no immersion fluid");
    if (R.submerged == submerged && (!submerged || R.immersed == 1.)) return;
    R.submerged = submerged;
    R.immersed = 1.;
    R.atRest = false;
    R.restHeld = false;
    for (auto& p : R.pieces) impl_->mass(R, p);
    R.topoValid = false;   // node weights are derived
}

bool Soft::submerged(int region) const { return region_at(impl_->regions, region).submerged; }

void Soft::set_submerged_fraction(int region, double fraction) {
    auto& R = region_at(impl_->regions, region);
    if (!std::isfinite(fraction)) invalid("immersed fraction");
    fraction = std::clamp(fraction, 0., 1.);
    if (fraction > 0. && !(R.in->immersionDensityKgPerM3 > 0.)) invalid("region " + R.in->name + " declares no immersion fluid");
    if (R.submerged == (fraction > 0.) && (!R.submerged || R.immersed == fraction)) return;
    R.immersed = fraction > 0. ? fraction : 1.;
    R.submerged = fraction > 0.;
    R.atRest = false;      // the dynamic step carries the changed body force (no settle jump)
    R.restHeld = false;
    for (auto& p : R.pieces) impl_->mass(R, p);
    R.topoValid = false;   // node weights are derived
}

double Soft::submerged_fraction(int region) const {
    const auto& R = region_at(impl_->regions, region);
    return R.submerged ? R.immersed : 0.;
}

void Soft::restored(World&) {
    for (auto& R : impl_->regions) {
        R.coverKey = {};
        R.peelCover.clear();
        R.emptyCache.clear();
        R.fullCheck = true;
        // The grid has restored and advanced its journal before this hook.
        R.restoredAt.reset();
        if (grid_ && R.in->peelRevision == 2 && !R.pieces.empty() && !impl_->restoreScanOnly)
            R.restoredAt = grid_->revision();
        R.embValid = false;
        R.pubPialKeys.clear();
        R.pubPialRows.clear();
        R.pubDefKeys.clear();
        R.pubDefRows.clear();
        R.report = RegionReport();
        R.trace = {};
        R.added = R.removed = R.dropped = 0;
        R.prepareMs = R.waitMs = R.fringeMs = 0.;
        R.installed = R.late = R.preparedGraph = false;
        if (!freeSoft_ && R.in->peelRevision == 1) R.pendingTopologyChange = false;
    }
}

// The point of application must move with the mesh during the solve.
Vec3 Soft::contact_position(int region, std::size_t index) const {
    const auto& R = region_at(impl_->regions, region);
    const auto x = R.contacts.at(index).rest;
    return x + impl_->moved_by(R, x, impl_->embed(R, x));
}

// The connected Hex8 piece and the corner with greatest shape weight.
std::pair<int, int> Soft::contact_support(int region, Vec3 rest) const {
    const auto& R = region_at(impl_->regions, region);
    const auto e = impl_->embed(R, rest);
    if (e.piece < 0) return {-1, -1};
    return {e.piece, R.pieces[e.piece].nodes[std::max_element(e.w, e.w + 8) - e.w]};
}

// Inspect the retained material after cutting and detachment. A deformed Hex8 point is a
// convex combination of its corners, so the enclosing ball is a conservative broad phase.
// This audit runs only on explicit request, outside the tick and the replay timings.
double Soft::tool_penetration(const World& world) const {
    const auto& grid = *world.find<MaterialGrid>();
    const auto& contact = *world.find<Contact>();
    std::vector<ToolSolid> tools;
    const auto add = [&](const ToolShape& shape, const Pose& pose, double aperture) {
        auto solids = tool_solids(shape, pose, aperture);
        tools.insert(tools.end(), solids.begin(), solids.end());
    };
    for (int slot : {LEFT, RIGHT}) {
        const auto& h = world.hands().hand[slot];
        if (contact.hand(slot).tracking) {
            const auto& shape = world.tool_shape(slot);
            add(shape, contact.hand(slot).actual, h.aperture(shape));
        }
    }
    if (const auto* grasp = world.find<Grasp>())
        for (const auto& p : grasp->placed()) if (!p.attached)
            add(scene_->instrument(p.instrument)->shape, p.pose, p.aperture);
    double deepest = 0.;
    if (tools.empty()) return deepest;
    std::vector<const ToolSolid*> near;
    for (const auto& R : impl_->regions) for (const auto& piece : R.pieces) {
        Vec3 corners[8], centre;
        for (int i = 0; i < 8; ++i) {
            const auto n = piece.nodes[i];
            corners[i] = R.nodeRest[n] + Vec3{R.u[3*n], R.u[3*n+1], R.u[3*n+2]};
            centre = centre + .125 * corners[i];
        }
        double radius = 0.;
        for (auto x : corners) radius = std::max(radius, norm(x - centre));
        near.clear();
        for (const auto& tool : tools)
            if (clearance(tool, centre, nullptr) < radius - deepest) near.push_back(&tool);
        if (near.empty()) continue;
        const auto e = impl_->eijk(R, piece.gid);
        for (int i = 0; i < R.m*R.m*R.m; ++i) {
            if (!Impl::bit(piece.bits, i)) continue;
            const int x = i/(R.m*R.m), y = i/R.m%R.m, z = i%R.m;
            const auto cell = impl_->sample_cell(R, e, x, y, z);
            const int sub = (x%4)*16 + (y%4)*4 + z%4;
            if (grid.owner(cell) || !(grid.mask(cell) >> sub & 1u)) continue;
            double t[] = {(x+.5)/R.m, (y+.5)/R.m, (z+.5)/R.m};
            if (const auto* section = scene_->section(cell)) t[section->axis] += section->clip(sub).shift/R.s;
            double w[8];
            impl_->weigh(R, piece.gid, t, w);
            Vec3 p;
            for (int a = 0; a < 8; ++a) p = p + w[a] * corners[a];
            for (const auto* tool : near) deepest = std::max(deepest, -clearance(*tool, p, nullptr));
        }
    }
    return deepest;
}

std::vector<Vec3> Soft::displacement_at(int region, const std::vector<Vec3>& rest) const {
    const auto& R = region_at(impl_->regions, region);
    std::vector<Vec3> out;
    out.reserve(rest.size());
    Impl::PieceRange last;
    for (const auto& x : rest) out.push_back(impl_->moved_by(R, x, impl_->embed(R, x, &last)));
    return out;
}

std::vector<Vec3> Soft::velocity_at(int region, const std::vector<Vec3>& rest) const {
    const auto& R = region_at(impl_->regions, region);
    std::vector<Vec3> out;
    out.reserve(rest.size());
    for (const auto& x : rest) {
        const auto e = impl_->embed(R, x);
        Vec3 v;
        if (e.piece >= 0) {
            const auto& p = R.pieces[static_cast<std::size_t>(e.piece)];
            for (int c = 0; c < 8; ++c) {
                const auto n = static_cast<std::size_t>(p.nodes[static_cast<std::size_t>(c)]);
                v.x += e.w[c] * R.v[3 * n];
                v.y += e.w[c] * R.v[3 * n + 1];
                v.z += e.w[c] * R.v[3 * n + 2];
            }
        }
        out.push_back(v);
    }
    return out;
}

void Soft::watch_reads(bool on) {
    impl_->reads.on = on;
    impl_->reads.count = impl_->reads.outside = 0;
    impl_->reads.worst = 0.;
    impl_->reads.cell = -1;
}

Soft::Reads Soft::reads() const { return {impl_->reads.count, impl_->reads.outside, impl_->reads.cell, impl_->reads.worst}; }

void Soft::follow_held(bool on) { impl_->followHeld = on; }

bool Soft::at_rest(int region) const { return region_at(impl_->regions, region).atRest; }

const HoldSpring* Soft::hold(int region, std::int64_t id) const {
    const auto& holds = region_at(impl_->regions, region).holds;
    const auto it = holds.find(id);
    return it == holds.end() ? nullptr : &it->second;
}

std::vector<std::int64_t> Soft::elements_near(int region, Vec3 point, double radius) const {
    const auto& R = region_at(impl_->regions, region);
    std::vector<Vec3> at(R.nodeLattice.size());
    for (std::size_t n = 0; n < at.size(); ++n)
        at[n] = impl_->node_rest(R, R.nodeLattice[n]) + Vec3{R.u[3 * n], R.u[3 * n + 1], R.u[3 * n + 2]} - point;
    std::vector<std::int64_t> out;
    for (const auto& piece : R.pieces) {
        if (!out.empty() && out.back() == piece.gid) continue;
        double lo[3] = {1e300, 1e300, 1e300}, hi[3] = {-1e300, -1e300, -1e300};
        for (auto n : piece.nodes) {
            const auto& x = at[static_cast<std::size_t>(n)];
            const double v[3] = {x.x, x.y, x.z};
            for (int a = 0; a < 3; ++a) {
                lo[a] = std::min(lo[a], v[a]);
                hi[a] = std::max(hi[a], v[a]);
            }
        }
        double d2 = 0.;
        for (int a = 0; a < 3; ++a) {
            const double d = std::max({lo[a], -hi[a], 0.});
            d2 += d * d;
        }
        if (d2 <= radius * radius) out.push_back(piece.gid);
    }
    return out;
}

std::vector<Vec3> Soft::deformed(int region, const std::vector<Vec3>& rest) const {
    auto out = displacement_at(region, rest);
    for (std::size_t i = 0; i < out.size(); ++i) out[i] = rest[i] + out[i];
    return out;
}

void Soft::map_points(int region, const double* rest, double* result, std::size_t count, bool positions) const {
    const auto put = [&](std::size_t i, Vec3 p) {
        result[3 * i] = p.x;
        result[3 * i + 1] = p.y;
        result[3 * i + 2] = p.z;
    };
    const auto get = [&](std::size_t i) { return Vec3{rest[3 * i], rest[3 * i + 1], rest[3 * i + 2]}; };
    if (impl_->copyPoints) {
        std::vector<Vec3> points(count);
        for (std::size_t i = 0; i < count; ++i) points[i] = get(i);
        const auto rows = positions ? deformed(region, points) : displacement_at(region, points);
        for (std::size_t i = 0; i < count; ++i) put(i, rows[i]);
        return;
    }
    const auto& R = region_at(impl_->regions, region);
    Impl::PieceRange last;
    for (std::size_t i = 0; i < count; ++i) {
        const auto p = get(i);
        const auto u = impl_->moved_by(R, p, impl_->embed(R, p, &last));
        put(i, positions ? p + u : u);
    }
}

void Soft::deform_into(int region, const Vec3* rest, Vec3* moved, std::size_t count) const {
    const auto& R = region_at(impl_->regions, region);
    Impl::PieceRange last;
    for (std::size_t i = 0; i < count; ++i)
        moved[i] = rest[i] + impl_->moved_by(R, rest[i], impl_->embed(R, rest[i], &last));
}

void Soft::spread(int region, std::vector<Vec3>& points) const {
    const auto& R = region_at(impl_->regions, region);
    if (points.empty()) return;
    const auto rest = points;
    points.clear();
    std::vector<Embedding> at;
    for (const auto& p : rest) at.push_back(impl_->embed(R, p));
    if (at.front().piece < 0) { points = rest; return; }
    const auto pieces = Impl::by_gid(R.pieces, R.pieces[static_cast<std::size_t>(at.front().piece)].gid);
    for (auto it = pieces.first; it != pieces.second; ++it)
        for (std::size_t i = 0; i < rest.size(); ++i) {
            at[i].piece = static_cast<std::int32_t>(it - R.pieces.begin());
            points.push_back(rest[i] + impl_->displacement(R, at[i]));
        }
}

std::vector<Vec3> Soft::rest_of(int region, const std::vector<Vec3>& world, std::vector<std::uint8_t>* ok, int iterations,
                                double tolerance) const {
    const auto& R = region_at(impl_->regions, region);
    std::vector<Vec3> out(world.size());
    if (ok) ok->assign(world.size(), 0);
    for (std::size_t i = 0; i < world.size(); ++i) {
        Vec3 x = world[i];
        bool good = false;
        for (int it = 0; it < iterations; ++it) {
            const auto e = impl_->embed(R, x);
            if (e.piece < 0) break;
            const Vec3 next = world[i] - impl_->displacement(R, e);
            const double step = norm(next - x);
            x = next;
            if (step <= tolerance) {
                good = true;
                break;
            }
        }
        out[i] = x;
        if (ok) (*ok)[i] = good;
    }
    return out;
}

bool Soft::contains_sample(int region, std::size_t piece, int x, int y, int z) const {
    const auto& R = region_at(impl_->regions, region);
    if (x < 0 || x >= R.m || y < 0 || y >= R.m || z < 0 || z >= R.m) return false;
    return Impl::bit(R.pieces.at(piece).bits, Impl::local(R, x, y, z));
}

bool Soft::one_piece(int region, Vec3 a, Vec3 b) const {
    const auto& R = region_at(impl_->regions, region);
    const auto p = impl_->embed(R, a).piece;
    return p >= 0 && p == impl_->embed(R, b).piece;
}

std::vector<ElementStrain> Soft::strains(int region, const std::vector<std::int64_t>* only,
                                          std::vector<StrainPiece>* selection) const {
    const auto& R = region_at(impl_->regions, region);
    std::vector<ElementStrain> out;
    const auto append = [&](const auto& piece, bool measure) {
        auto& s = out.emplace_back();
        s.gid = piece.gid;
        s.anchor = piece.anchor;
        if (!measure) return;
        double ul[24];
        impl_->gather(R, piece, R.u, ul);
        const auto& ref = piece.reference(R.ref);
        const auto rot = hex8::rotation(ref, ul);
        s.strain = hex8::strain(ref, rot, ul);
        double lam[3];
        hex8::sym_eigen(s.strain, lam);
        s.tensile = lam[2];
        s.compressive = std::max(-lam[0], 0.);
        s.shear = (lam[2] - lam[0]) / 2.;
    };
    if (selection) selection->clear();
    if (only && selection) {
        out.reserve(only->size());
        selection->reserve(only->size());
        // Both inputs are sorted by element. Preserve anchor order within
        // an element even if an edit has split it into multiple pieces.
        for (auto it = only->begin(); it != only->end(); ++it) {
            if (it != only->begin() && *it == it[-1]) continue;
            const auto range = Impl::element_pieces(R, *it);
            for (auto p = range.first; p != range.second; ++p) {
                selection->push_back({static_cast<std::size_t>(p - R.pieces.begin()), p->nodes});
                append(*p, true);
            }
        }
    } else {
        for (const auto& p : R.pieces) {
            if (selection) selection->push_back({out.size(), p.nodes});
            append(p, !only || std::binary_search(only->begin(), only->end(), p.gid));
        }
    }
    return out;
}

std::vector<std::pair<std::int64_t, int>> Soft::tear_front(int region, const MaterialGrid& grid) const {
    const auto& R = region_at(impl_->regions, region);
    const auto& failed = R.overstretched;
    std::vector<std::pair<std::int64_t, int>> out;
    if (failed.empty() || !R.report.converged) return out;
    // In a uniformly strained strip every cross-section crosses the threshold simultaneously.
    // Nucleate at the largest principal strain in each connected zone (canonical tie break).
    // Only the one layer through that nucleus opens this tick. Adjacent parallel sections
    // must still be loaded after redistribution on the next tick. There is no count cap.
    std::vector<int> parent(R.pieces.size(), -1);
    std::vector<double> tensile(R.pieces.size());
    std::vector<Vec3> normal(R.pieces.size());
    for (auto p : failed) {
        parent[p] = static_cast<int>(p);
        double u[24], lam[3];
        impl_->gather(R, R.pieces[p], R.u, u);
        hex8::M3 axes;
        hex8::sym_eigen(hex8::strain(R.pieces[p].reference(R.ref), R.solvedRot[p], u), lam, &axes);
        tensile[p] = lam[2];
        normal[p] = {axes[2], axes[5], axes[8]};
    }
    const auto root = [&](int p) {
        while (parent[p] != p) {
            parent[p] = parent[parent[p]];
            p = parent[p];
        }
        return p;
    };
    for (auto p : failed)
        for (const auto& link : R.pieces[p].links) {
            const int q = R.pieceIndex[link.second];
            if (parent[q] < 0) continue;
            int a = root(static_cast<int>(p)), b = root(q);
            if (tensile[a] < tensile[b] || (tensile[a] == tensile[b] && a > b)) std::swap(a, b);
            parent[b] = a;
        }
    const auto& sp = scene_->spacing();
    const double hs = std::min({sp.x, sp.y, sp.z}) / GRID_N;
    for (auto p : failed) {
        const int peak = root(static_cast<int>(p));
        const auto seed = impl_->eijk(R, R.pieces[peak].gid);
        const auto& piece = R.pieces[p];
        const auto e = impl_->eijk(R, piece.gid);
        int axis = 0;
        for (int a = 1; a < 3; ++a)
            if (std::fabs(dot(normal[peak], R.normal[a])) > std::fabs(dot(normal[peak], R.normal[axis]))) axis = a;
        if (e[axis] != seed[axis]) continue;
        const auto centre = scene_->to_ras({e[0]*R.s + .5*(R.s-1), e[1]*R.s + .5*(R.s-1), e[2]*R.s + .5*(R.s-1)});
        for (int x = 0; x < R.m; ++x)
            for (int y = 0; y < R.m; ++y)
                for (int z = 0; z < R.m; ++z) {
                    if (!impl_->bit(piece.bits, impl_->local(R, x, y, z))) continue;
                    const auto cell = impl_->sample_cell(R, e, x, y, z);
                    const int sub = ((x % 4) * 4 + y % 4) * 4 + z % 4;
                    if (!(grid.mask(cell) >> sub & 1u) || grid.owner(cell)) continue;
                    const double distance = dot(grid.sample_centre(cell, sub) - centre, normal[p]);
                    if (std::fabs(distance) <= .5 * hs + 1e-9) out.emplace_back(cell, sub);
                }
    }
    return out;
}

std::vector<std::pair<std::int64_t, int>> Soft::necks(int region, const MaterialGrid& grid, bool slanting) const {
    auto& R = impl_->regions[static_cast<std::size_t>(region)];
    std::vector<std::pair<std::int64_t, int>> out;
    const double limit = R.in->tensileTearStrain;
    if (!(limit > 0.) || !R.topoValid || !R.report.solved || !R.report.converged || R.syncedRevision != grid.revision()) return out;
    const auto& sh = scene_->shape();
    const auto rest_bits = [&](std::int64_t gid) {
        std::vector<std::uint64_t> bits(static_cast<std::size_t>(R.words), 0);
        const auto e = impl_->eijk(R, gid);
        for (int x = 0; x < R.m; ++x) for (int y = 0; y < R.m; ++y) for (int z = 0; z < R.m; ++z) {
            const std::int64_t i = e[0] * R.s + x / 4, j = e[1] * R.s + y / 4, k = e[2] * R.s + z / 4;
            if (i >= sh[0] || j >= sh[1] || k >= sh[2]) continue;
            const auto cell = impl_->cell_of(i, j, k);
            if (R.slot[scene_->labels()[static_cast<std::size_t>(cell)]] >= 0 &&
                (grid.rest_mask(cell) >> (16 * (x % 4) + 4 * (y % 4) + z % 4) & 1u)) impl_->set_bit(bits, impl_->local(R, x, y, z));
        }
        return bits;
    };
    if (R.reindexCuts || R.cutRevision != grid.revision()) {
        const auto since = R.cutRevision == ~std::uint64_t(0) ? JournalSince{} : grid.changes_since(R.cutRevision);
        const auto reach = [&](std::int64_t cell) {
            if (R.slot[scene_->labels()[static_cast<std::size_t>(cell)]] < 0) return;
            const auto q = grid.index(cell);
            const auto gid = Impl::gid_of(R, q[0] / R.s, q[1] / R.s, q[2] / R.s);
            if (!R.cutElements.count(gid)) R.cutElements.emplace(gid, rest_bits(gid));
        };
        const bool lost = R.cutRevision == ~std::uint64_t(0) || since.overflow;
        if (lost) R.slantNecks.clear();
        else for (auto cell : since.cells) {
            if (R.slantNecks.empty()) break;
            if (R.slot[scene_->labels()[static_cast<std::size_t>(cell)]] < 0) continue;
            const auto q = grid.index(cell);
            for (int n = 0; n < 27 && !R.slantNecks.empty(); ++n) {   // the elements whose surroundings the cell is among
                const std::int64_t e[3] = {q[0] / R.s + n / 9 - 1, q[1] / R.s + n / 3 % 3 - 1, q[2] / R.s + n % 3 - 1};
                if (e[0] >= 0 && e[1] >= 0 && e[2] >= 0 && e[0] < R.E[0] && e[1] < R.E[1] && e[2] < R.E[2])
                    R.slantNecks.erase(Impl::gid_of(R, e[0], e[1], e[2]));
            }
        }
        if (lost || R.reindexCuts) {
            R.reindexCuts = false;
            R.cutElements.clear();
            for (const auto& row : grid.edited()) if (row.bits != grid.rest_mask(row.cell)) reach(row.cell);
            for (const auto& [cell, cut] : grid.cuts()) {
                reach(cell);
                std::int64_t other;
                int there;
                for (int a = 0; a < 3; ++a)
                    if (cut.links[static_cast<std::size_t>(a)] & OUTER_LINKS[static_cast<std::size_t>(a)] &&
                        grid.next(cell, a == 0 ? 48 : a == 1 ? 12 : 3, a, 1, &other, &there)) reach(other);
            }
        } else for (auto cell : since.cells) reach(cell);
        R.cutRevision = grid.revision();
    }
    if (R.cutElements.empty()) return out;
    // The pull across the planes normal to each axis (as a strain of whole tissue), from the tensile part of the piece's strain.
    const auto pull = [&](const Piece& p) {
        double u[24], lam[3];
        impl_->gather(R, p, R.u, u);
        hex8::M3 axes;
        hex8::sym_eigen(hex8::strain(p.reference(R.ref), hex8::rotation(p.reference(R.ref), u), u), lam, &axes);
        std::array<double, 3> t{};
        if (!(lam[2] * R.m * R.m > limit)) return t;
        for (int a = 0; a < 3; ++a) {
            Vec3 sum;
            for (int i = 0; i < 3; ++i) if (lam[i] > 0.) {
                const Vec3 v{axes[i], axes[3 + i], axes[6 + i]};
                sum = sum + lam[i] * dot(v, R.normal[a]) * v;
            }
            t[static_cast<std::size_t>(a)] = norm(sum) * p.stiffness;
        }
        return t;
    };
    const auto take = [&](const Piece& p, int x, int y, int z) {
        out.emplace_back(impl_->sample_cell(R, impl_->eijk(R, p.gid), x, y, z), 16 * (x % 4) + 4 * (y % 4) + z % 4);
    };
    const double whole = double(R.m) * R.m;
    const auto at = [&](int axis, int k, int i, int j) {
        std::array<int, 3> x{};
        x[static_cast<std::size_t>(axis)] = k;
        x[axis == 0 ? 1 : 0] = i;
        x[axis == 2 ? 1 : 2] = j;
        return x;
    };
    // At two cells per element each plane is exactly one 64-bit mask in
    // at(axis, k, i, j) order. Extract a word, one byte per word, or one bit
    // per byte. Multiplication packs a column of eight low bits into a byte.
    const bool packed = R.m == 8 && !impl_->scalarNecks;
    const auto plane = [](const std::vector<std::uint64_t>& bits, int axis, int k) {
        if (axis == 0) return bits[k];
        std::uint64_t mask = 0;
        for (int i = 0; i < 8; ++i) {
            auto row = bits[i];
            if (axis == 1) row = (row >> (8*k)) & 255u;
            else row = (((row >> k) & 0x0101010101010101ULL) * 0x0102040810204080ULL) >> 56;
            mask |= row << (8*i);
        }
        return mask;
    };
    const auto take_mask = [&](const Piece& p, int axis, int k, std::uint64_t mask) {
        for (; mask; mask &= mask - 1) {
            const int n = __builtin_ctzll(mask);
            const auto x = at(axis, k, n/8, n%8);
            take(p, x[0], x[1], x[2]);
        }
    };
    // A cut runs at any slant to the lattice, and then every plane of samples still counts most of its own (Impl::slant_necks).
    // Each element that a slanting neck touches bears its own pull on its whole section at that slant, and the neck bears it all.
    const auto slant = [&](std::int64_t gid) {
        auto it = R.slantNecks.find(gid);
        if (it == R.slantNecks.end()) it = R.slantNecks.emplace(gid, impl_->slant_necks(R, grid, gid)).first;
        for (const auto& neck : it->second) {
            double borne = 0.;
            for (auto e : neck.elements) {
                double most = 0.;
                const auto range = Impl::by_gid(R.pieces, e);
                for (auto q = range.first; q != range.second; ++q) {
                    double u[24], lam[3];
                    impl_->gather(R, *q, R.u, u);
                    hex8::M3 axes;
                    hex8::sym_eigen(hex8::strain(q->reference(R.ref), hex8::rotation(q->reference(R.ref), u), u), lam, &axes);
                    Vec3 drawn;
                    for (int i = 0; i < 3; ++i) if (lam[i] > 0.) {
                        const Vec3 v{axes[i], axes[3 + i], axes[6 + i]};
                        drawn = drawn + lam[i] * dot(v, neck.across) * v;
                    }
                    most = std::max(most, norm(drawn) * q->stiffness);
                }
                borne += most * neck.section;
            }
            if (borne > limit * neck.faces) out.insert(out.end(), neck.samples.begin(), neck.samples.end());
        }
    };
    for (const auto& [gid, before] : R.cutElements) {
        const auto range = Impl::by_gid(R.pieces, gid);
        for (auto it = range.first; it != range.second; ++it) {
            const Piece& p = *it;
            const auto t = pull(p);
            if (slanting && it == range.first) slant(gid);
            for (int axis = 0; axis < 3; ++axis) {
                const double here = t[static_cast<std::size_t>(axis)];
                if (here * whole > limit) for (int k = 0; k < R.m; ++k) {
                    if (packed) {
                        const auto mask = plane(p.bits, axis, k);
                        const int left = __builtin_popcountll(mask);
                        if (left && 4*left <= __builtin_popcountll(plane(before, axis, k)) &&
                            here * whole / left > limit) take_mask(p, axis, k, mask);
                        continue;
                    }
                    int left = 0, had = 0;
                    for (int i = 0; i < R.m; ++i) for (int j = 0; j < R.m; ++j) {
                        const auto x = at(axis, k, i, j);
                        const int n = impl_->local(R, x[0], x[1], x[2]);
                        left += impl_->bit(p.bits, n);
                        had += impl_->bit(before, n);
                    }
                    if (!left || 4 * left > had || !(here * whole / left > limit)) continue;
                    for (int i = 0; i < R.m; ++i) for (int j = 0; j < R.m; ++j) {
                        const auto x = at(axis, k, i, j);
                        if (impl_->bit(p.bits, impl_->local(R, x[0], x[1], x[2]))) take(p, x[0], x[1], x[2]);
                    }
                }
                // The faces it meets the next element at, on both sides.
                for (int side = 0; side < 2; ++side) {
                    auto e = impl_->eijk(R, gid);
                    e[static_cast<std::size_t>(axis)] += side ? 1 : -1;
                    if (e[axis] < 0 || e[axis] >= R.E[axis]) continue;
                    const auto other = Impl::gid_of(R, e[0], e[1], e[2]);
                    const auto beside = Impl::by_gid(R.pieces, other);
                    for (auto q = beside.first; q != beside.second; ++q) {
                        int left = 0, had = 0;
                        std::vector<std::array<int, 3>> joined;
                        const int k = side ? R.m - 1 : 0, l = side ? 0 : R.m - 1;
                        const auto cut = R.cutElements.find(other);
                        if (packed) {
                            const auto mask = plane(p.bits, axis, k) & plane(q->bits, axis, l);
                            left = __builtin_popcountll(mask);
                            if (!left || 4*left > 64) continue;
                            const auto& across = cut == R.cutElements.end() ? q->bits : cut->second;
                            had = __builtin_popcountll(plane(before, axis, k) & plane(across, axis, l));
                            if (4 * left > had) continue;
                            const double both = .5 * (here + pull(*q)[static_cast<std::size_t>(axis)]);
                            if (both * whole / left > limit) take_mask(p, axis, k, mask);
                            continue;
                        }
                        for (int i = 0; i < R.m; ++i) for (int j = 0; j < R.m; ++j) {
                            const auto x = at(axis, k, i, j), y = at(axis, l, i, j);
                            const int n = impl_->local(R, x[0], x[1], x[2]), o = impl_->local(R, y[0], y[1], y[2]);
                            had += impl_->bit(before, n) && (cut == R.cutElements.end() ? impl_->bit(q->bits, o) : impl_->bit(cut->second, o));
                            if (impl_->bit(p.bits, n) && impl_->bit(q->bits, o)) { ++left; joined.push_back(x); }
                        }
                        if (!left || 4 * left > had) continue;
                        const double both = .5 * (here + pull(*q)[static_cast<std::size_t>(axis)]);
                        if (both * whole / left > limit) for (const auto& x : joined) take(p, x[0], x[1], x[2]);
                    }
                }
            }
        }
    }
    std::sort(out.begin(), out.end());
    out.erase(std::unique(out.begin(), out.end()), out.end());
    return out;
}

std::vector<CellFace> Soft::part_front(int region, const MaterialGrid& grid, const std::vector<std::int64_t>& clamped,
                                       const std::vector<std::int64_t>& others) const {
    const auto& R = region_at(impl_->regions, region);
    std::vector<CellFace> out;
    const auto& failed = R.overstretched;
    if (failed.empty() || !R.report.converged) return out;
    // Zones that still hold together, each with its most stretched piece (first on a tie), as in tear_front.
    std::vector<int> parent(R.pieces.size(), -1);
    std::vector<double> tensile(R.pieces.size());
    std::vector<Vec3> normal(R.pieces.size());
    for (auto p : failed) {
        double u[24], lam[3];
        impl_->gather(R, R.pieces[p], R.u, u);
        hex8::M3 axes;
        hex8::sym_eigen(hex8::strain(R.pieces[p].reference(R.ref), hex8::rotation(R.pieces[p].reference(R.ref), u), u), lam, &axes);
        tensile[p] = lam[2];
        normal[p] = {axes[2], axes[5], axes[8]};
        parent[p] = static_cast<int>(p);
    }
    const auto root = [&](int p) {
        while (parent[p] != p) p = parent[p] = parent[parent[p]];
        return p;
    };
    for (auto p : failed)
        for (const auto& link : R.pieces[p].links) {
            const int q = R.pieceIndex[link.second];
            if (parent[q] < 0) continue;
            int a = root(static_cast<int>(p)), b = root(q);
            if (tensile[a] < tensile[b] || (tensile[a] == tensile[b] && a > b)) std::swap(a, b);
            parent[b] = a;
        }
    const auto held = [&](std::int64_t cell) { return std::binary_search(clamped.begin(), clamped.end(), cell); };
    const auto& sh = scene_->shape();
    std::map<int, std::vector<int>> zones;   // by peak, the most stretched first
    for (auto p : failed) zones[root(static_cast<int>(p))].push_back(static_cast<int>(p));
    for (auto& [peak, zone] : zones) {
        std::sort(zone.begin(), zone.end(), [&](int a, int b) { return tensile[a] != tensile[b] ? tensile[a] > tensile[b] : a < b; });
        const auto seed = impl_->eijk(R, R.pieces[peak].gid);
        const auto distance = [&](const std::vector<std::int64_t>& cells) {
            double best = std::numeric_limits<double>::infinity();
            for (auto cell : cells) {
                const auto c = grid.index(cell);
                double d = 0.;
                for (int a = 0; a < 3; ++a) d += std::pow(c[a] - seed[a] * R.s - .5 * (R.s - 1), 2);
                best = std::min(best, d);
            }
            return best;
        };
        if (distance(others) < distance(clamped)) continue;
        // The section of the zone in one cell plane: the whole faces that can open, their area, and what jaws hold shut.
        struct Section { std::vector<CellFace> faces; int area = 0, shut = 0; };
        std::map<std::pair<int, std::int64_t>, Section> sections;
        const auto section = [&](int axis, std::int64_t plane) -> const Section& {   // between cells plane - 1 and plane
            const auto [it, fresh] = sections.try_emplace({axis, plane});
            auto& out = it->second;
            if (!fresh || plane < 1 || plane >= sh[static_cast<std::size_t>(axis)]) return out;
            const int o1 = axis == 0 ? 1 : 0, o2 = axis == 2 ? 1 : 2;
            std::set<std::int64_t> seen;
            for (auto p : zone) {
                const auto e = impl_->eijk(R, R.pieces[static_cast<std::size_t>(p)].gid);
                if (plane < e[axis] * R.s || plane > (e[axis] + 1) * R.s) continue;
                for (int i = 0; i < R.s; ++i)
                    for (int j = 0; j < R.s; ++j) {
                        std::int64_t c[3];
                        c[o1] = e[o1] * R.s + i;
                        c[o2] = e[o2] * R.s + j;
                        c[axis] = plane - 1;
                        if (c[o1] >= sh[static_cast<std::size_t>(o1)] || c[o2] >= sh[static_cast<std::size_t>(o2)]) continue;
                        const auto low = impl_->cell_of(c[0], c[1], c[2]);
                        ++c[axis];
                        const auto high = impl_->cell_of(c[0], c[1], c[2]);
                        if (!seen.insert(low).second || grid.owner(low) || grid.owner(high) || (grid.parted(low) >> axis & 1u) ||
                            R.slot[scene_->labels()[static_cast<std::size_t>(low)]] < 0 ||
                            R.slot[scene_->labels()[static_cast<std::size_t>(high)]] < 0) continue;
                        const int stride = axis == 0 ? 16 : axis == 1 ? 4 : 1;
                        const auto facing = (grid.mask(low) >> (3 * stride)) & ~(grid.cut(low)[axis] >> (3 * stride)) & grid.mask(high) &
                            (axis == 0 ? 0xFFFFull : axis == 1 ? 0x000F000F000F000Full : 0x1111111111111111ull);
                        if (!facing) continue;
                        if (held(low) && held(high)) out.shut += __builtin_popcountll(facing);
                        else {
                            out.area += __builtin_popcountll(facing);
                            out.faces.push_back({low, axis});
                        }
                    }
            }
            return out;
        };
        // Of the cell planes across the peak, the weakest section: the least bonded area that jaws do not hold shut, then
        // the plane nearest the peak's middle. Where the peak has nothing left to open (its faces across the pull are
        // open, or shut between the jaws), the next most stretched piece of the zone opens instead.
        const Section* best = nullptr;
        for (auto p : zone) {
            const auto e = impl_->eijk(R, R.pieces[static_cast<std::size_t>(p)].gid);
            int axis = 0;
            for (int a = 1; a < 3; ++a)
                if (std::fabs(dot(normal[p], R.normal[a])) > std::fabs(dot(normal[p], R.normal[axis]))) axis = a;
            std::array<double, 3> least{1e300, 1e300, 1e300};
            for (int layer = 0; layer <= R.s; ++layer) {
                const auto& at = section(axis, e[axis] * R.s + layer);
                const std::array<double, 3> score{double(at.shut), double(at.area), std::fabs(layer - .5 * R.s)};
                if (at.area && score < least) {
                    least = score;
                    best = &at;
                }
            }
            if (best) break;
        }
        if (best) out.insert(out.end(), best->faces.begin(), best->faces.end());
    }
    return out;
}

void Soft::cells_near(int region, const std::vector<std::pair<Vec3, Vec3>>& segments, double reach,
                      std::vector<std::int64_t>& out) const {
    const auto& R = region_at(impl_->regions, region);
    if (!R.topoValid || R.u.size() != 3 * R.nodeRest.size()) return;
    const auto& sh = scene_->shape();
    const auto distance = [&](Vec3 p) {
        double best = std::numeric_limits<double>::infinity();
        for (const auto& [a, b] : segments) {
            const Vec3 d = b - a;
            const double dd = physics::dot(d, d);
            const double t = dd > 0. ? std::clamp(physics::dot(p - a, d) / dd, 0., 1.) : 0.;
            best = std::min(best, norm(p - a - d * t));
        }
        return best;
    };
    // The element's half diagonal (rest frame): its cells' centres lie within it of the element centre.
    const double half = .5 * norm(scene_->to_ras(Vec3{double(R.s), double(R.s), double(R.s)}) - scene_->to_ras(Vec3{}));
    std::size_t p = 0;
    while (p < R.pieces.size()) {
        const auto gid = R.pieces[p].gid;
        // Every deformed sample of the element moves by at most its largest nodal displacement (a convex combination).
        double moved = 0.;
        for (; p < R.pieces.size() && R.pieces[p].gid == gid; ++p)
            for (auto n : R.pieces[p].nodes) {
                const auto i = 3 * static_cast<std::size_t>(n);
                moved = std::max(moved, std::sqrt(R.u[i] * R.u[i] + R.u[i + 1] * R.u[i + 1] + R.u[i + 2] * R.u[i + 2]));
            }
        const auto e = Impl::eijk(R, gid);
        const Vec3 centre = scene_->to_ras({(e[0] + .5) * R.s - .5, (e[1] + .5) * R.s - .5, (e[2] + .5) * R.s - .5});
        if (distance(centre) > reach + moved + half) continue;
        for (std::int64_t i = e[0] * R.s; i < std::min(sh[0], (e[0] + 1) * R.s); ++i)
            for (std::int64_t j = e[1] * R.s; j < std::min(sh[1], (e[1] + 1) * R.s); ++j)
                for (std::int64_t k = e[2] * R.s; k < std::min(sh[2], (e[2] + 1) * R.s); ++k)
                    if (distance(scene_->to_ras(Vec3{double(i), double(j), double(k)})) <= reach + moved)
                        out.push_back((i * sh[1] + j) * sh[2] + k);
    }
}

void Soft::trace_contacts(bool enabled) {
    impl_->traceContacts = enabled;
    for (auto& r : impl_->regions) r.trace = {};
}

const ContactTrace& Soft::contact_trace(int region) const { return region_at(impl_->regions,region).trace; }

const RegionReport& Soft::report(int region) const { return region_at(impl_->regions, region).report; }
Pool& Soft::pool() const { return *impl_->pool; }
const std::vector<double>& Soft::field(int region) const { return region_at(impl_->regions, region).u; }
std::uint64_t Soft::fallback_ticks(int region) const { return region_at(impl_->regions,region).fallbackTicks; }
std::uint64_t Soft::rejected_settles(int region) const { return region_at(impl_->regions,region).rejectedSettles; }
const ExposureLedger& Soft::exposure(int region) const { return region_at(impl_->regions, region).exposure; }
std::uint64_t Soft::unconverged_ticks(int region) const { return region_at(impl_->regions, region).unconverged; }

void Soft::nodes(int region, std::vector<std::int64_t>* lattice, std::vector<Vec3>* rest, std::vector<Vec3>* u,
                 std::vector<Vec3>* v) const {
    const auto& R = region_at(impl_->regions, region);
    const std::size_t N = R.nodeLattice.size();
    if (lattice) *lattice = R.nodeLattice;
    if (rest) {
        rest->resize(N);
        for (std::size_t n = 0; n < N; ++n) (*rest)[n] = impl_->node_rest(R, R.nodeLattice[n]);
    }
    if (u) {
        u->resize(N);
        for (std::size_t n = 0; n < N; ++n) (*u)[n] = {R.u[3 * n], R.u[3 * n + 1], R.u[3 * n + 2]};
    }
    if (v) {
        v->resize(N);
        for (std::size_t n = 0; n < N; ++n) (*v)[n] = {R.v[3 * n], R.v[3 * n + 1], R.v[3 * n + 2]};
    }
}

Soft::FieldView Soft::field() const {
    FieldView out;
    if (impl_->fields.empty()) return out;
    impl_->field_join();
    const auto& F = impl_->fields[0];
    for (std::size_t n = 0; n < F.nodeLattice.size(); ++n) {
        out.rest.push_back(impl_->node_rest(F, F.nodeLattice[n]));
        out.u.push_back({F.u[3 * n], F.u[3 * n + 1], F.u[3 * n + 2]});
    }
    out.ms = impl_->fieldParts[0] + impl_->fieldParts[1];
    out.parts.assign(impl_->fieldParts.begin(), impl_->fieldParts.end());
    out.report = F.report;
    out.report.elements = F.elements;
    out.atRest = F.atRest;
    for (double s : F.share) out.share += s > 0.;
    return out;
}

std::vector<Soft::PieceView> Soft::pieces(int region) const {
    const auto& R = region_at(impl_->regions, region);
    std::vector<PieceView> out;
    for (const auto& p : R.pieces) {
        PieceView view;
        view.gid = p.gid;
        view.anchor = p.anchor;
        view.samples = static_cast<std::int32_t>(p.count);
        view.stiffness = p.stiffness;
        view.mu = p.mu;
        view.kappa = p.kappa;
        view.nodes = p.nodes;
        out.push_back(view);
    }
    return out;
}

void Soft::supports(int region, std::vector<double>* robin, std::vector<hex8::M3>* slide) const {
    const auto& R = region_at(impl_->regions, region);
    if (robin) *robin = R.robin;
    if (slide) *slide = R.slide;
}
