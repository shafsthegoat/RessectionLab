// Contact between anatomy surfaces and the joint brain-dura step.
// Part of soft.cpp, not a standalone header: soft.cpp includes it once, inside struct Soft::Impl, so the family still compiles as one
// unit with the same code and inlining.

    // ANATOMY ROWS (phase 3): a region with weight in air rests on what is below it. The retained corner sub-samples
    // of its static cells that have static material of another label within one cell become unilateral rows against
    // that material, taken at its rest position (sub-samples of the grid): at the sample's deformed position p, the
    // nearest such sample q (within the cells around p, out to this tick's predicted travel) gives the normal
    // (p - q) / |p - q| and the clearance |p - q| - s between the represented surfaces (each sub-sample a cube of side
    // s, the spacing); a sample found inside that
    // material takes the normal (X - q) / |X - q| toward its rest position X, so it is pushed back out the way it came; rows within ANATOMY_MARGIN_MM of contact are added to this tick's
    // solve with the contact family's penalty (25 E_inst s). Not covered: a region against itself (a flap folded onto
    // its own layer) and against another region's deformed tissue (taken at rest).
    static constexpr double ANATOMY_MARGIN_MM = .5;
    Vec3 velocity(const Region& R, const Embedding& e) const {
        Vec3 v;
        if (e.piece < 0) return v;
        const auto& p = R.pieces[static_cast<std::size_t>(e.piece)];
        for (int c = 0; c < 8; ++c) {
            const auto n = static_cast<std::size_t>(p.nodes[static_cast<std::size_t>(c)]);
            v.x += e.w[c] * R.v[3 * n];
            v.y += e.w[c] * R.v[3 * n + 1];
            v.z += e.w[c] * R.v[3 * n + 2];
        }
        return v;
    }

    // A trilinear element is inside the convex hull of its eight deformed
    // corners. Search those bounds before sampling the retained material.
    // Avoid building a copy of every sub-sample of a deep brain volume.
    struct MovingTargets {
        struct Box {
            Vec3 lo{1e300,1e300,1e300}, hi{-1e300,-1e300,-1e300};
            void include(Vec3 x) {
                lo={std::min(lo.x,x.x),std::min(lo.y,x.y),std::min(lo.z,x.z)};
                hi={std::max(hi.x,x.x),std::max(hi.y,x.y),std::max(hi.z,x.z)};
            }
            double distance2(Vec3 p) const {
                const auto x=std::max({lo.x-p.x,0.,p.x-hi.x});
                const auto y=std::max({lo.y-p.y,0.,p.y-hi.y});
                const auto z=std::max({lo.z-p.z,0.,p.z-hi.z});
                return x*x+y*y+z*z;
            }
        };
        struct Sample { std::int64_t cell; int sub; Vec3 position; };
        struct Leaf {
            bool built=false;
            std::vector<Sample> samples;
        };
        const Region* partner=nullptr;
        std::vector<Box> boxes;
        std::vector<Leaf> leaves;
        std::size_t offset=1;
    };

    MovingTargets moving_targets(const Region& R) const {
        MovingTargets index;
        if (!R.paired) return index;
        const auto& P=regions[R.couplePartner];
        index.partner=&P;
        while (index.offset<P.pieces.size()) index.offset*=2;
        index.boxes.resize(2*index.offset);
        index.leaves.resize(P.pieces.size());
        for (std::size_t i=0;i<P.pieces.size();++i) {
            auto& box=index.boxes[index.offset+i];
            for (auto n : P.pieces[i].nodes)
                box.include(P.nodeRest[n]+Vec3{P.u[3*n],P.u[3*n+1],P.u[3*n+2]});
        }
        for (auto i=index.offset-1;i>0;--i) for (auto j : {2*i,2*i+1}) {
            if (index.boxes[j].lo.x>index.boxes[j].hi.x) continue;
            index.boxes[i].include(index.boxes[j].lo);
            index.boxes[i].include(index.boxes[j].hi);
        }
        return index;
    }

    const std::vector<MovingTargets::Sample>& moving_samples(MovingTargets& index, std::size_t pi,
                                                              const MaterialGrid& grid) const {
        auto& leaf=index.leaves[pi];
        if (leaf.built) return leaf.samples;
        leaf.built=true;
        const auto& P=*index.partner;
        const auto& piece=P.pieces[pi];
        const auto e=eijk(P,piece.gid);
        leaf.samples.reserve(piece.count);
        for (int i=0;i<P.m;++i) for (int j=0;j<P.m;++j) for (int k=0;k<P.m;++k) {
            if (!bit(piece.bits,local(P,i,j,k))) continue;
            const auto cell=cell_of(e[0]*P.s+i/4,e[1]*P.s+j/4,e[2]*P.s+k/4);
            const int sub=(i%4)*16+(j%4)*4+k%4;
            double t[3]={(i+.5)/P.m,(j+.5)/P.m,(k+.5)/P.m};
            if (const auto* section=scene->section(cell)) t[section->axis]+=section->clip(sub).shift/P.s;
            Embedding emb;
            emb.piece=static_cast<int>(pi);
            weigh(P,piece.gid,t,emb.w);
            const auto x=grid.sample_centre(cell,sub)+displacement(P,emb);
            leaf.samples.push_back({cell,sub,x});
        }
        return leaf.samples;
    }

    // Large predicted travel can persist on a fixed, unsupported piece. Reuse only an identical static
    // nearest-neighbour query. The grid revision covers masks, owners and restore. Region input fixes
    // the source labels, and sliding can change when the layer law changes. No sheet tie or moving partner.
    struct WideQuery {
        const SoftRegionInput* region = nullptr;
        std::uint64_t revision = 0;
        bool layers = false;
        Vec3 position, nearest;
        double travel = 0., distance = 0.;
        std::array<std::int64_t, 4> key{};
    };
    mutable std::mutex wideMutex;
    mutable std::map<std::int64_t, WideQuery> wideQueries;
    const bool fullAnatomySearch = [] {
        const auto* paths = std::getenv("RESECTIONLAB_REFERENCE_PATHS");
        std::string names = "," + std::string(paths ? paths : "") + ",";
        names.erase(std::remove(names.begin(), names.end(), ' '), names.end());
        return names.find(",soft-anatomy-boxes,") != std::string::npos;
    }();

    // Where the scan has cells that belong to none of the region's layers, as running sums over blocks of 4^3 cells. Labels never
    // change and edits only take material away, so a box without such a cell never holds a face to bear on: a flap that falls
    // from 30 mm asked for every cell within the 20 mm it travels in a tick, 560 ms of one tick.
    static constexpr std::int64_t BLOCK = 4;
    const bool blindAnatomySearch = [] {
        const auto* paths = std::getenv("RESECTIONLAB_REFERENCE_PATHS");
        std::string names = "," + std::string(paths ? paths : "") + ",";
        names.erase(std::remove(names.begin(), names.end(), ' '), names.end());
        return names.find(",soft-anatomy-blind,") != std::string::npos;
    }();
    std::array<std::int64_t, 3> blocks() const {
        const auto& sh = scene->shape();
        return {(sh[0] + BLOCK - 1) / BLOCK + 1, (sh[1] + BLOCK - 1) / BLOCK + 1, (sh[2] + BLOCK - 1) / BLOCK + 1};
    }
    void build_elsewhere(Region& R) const {
        if (R.elsewhere || blindAnatomySearch || fullAnatomySearch || anatomyRings) return;
        const auto n = blocks();
        const auto& sh = scene->shape();
        const auto& labels = scene->labels();
        std::vector<std::int32_t> sum(static_cast<std::size_t>(n[0] * n[1] * n[2]), 0);
        const auto at = [&](std::int64_t i, std::int64_t j, std::int64_t k) -> std::int32_t& {
            return sum[static_cast<std::size_t>((i * n[1] + j) * n[2] + k)];
        };
        for (std::int64_t i = 0; i < sh[0]; ++i) for (std::int64_t j = 0; j < sh[1]; ++j) for (std::int64_t k = 0; k < sh[2]; ++k) {
            const auto label = labels[static_cast<std::size_t>(cell_of(i, j, k))];
            if (label && R.slot[label] < 0) at(i / BLOCK + 1, j / BLOCK + 1, k / BLOCK + 1) = 1;
        }
        for (std::int64_t i = 1; i < n[0]; ++i) for (std::int64_t j = 1; j < n[1]; ++j) for (std::int64_t k = 1; k < n[2]; ++k)
            at(i, j, k) += at(i - 1, j, k) + at(i, j - 1, k) + at(i, j, k - 1) - at(i - 1, j - 1, k) - at(i - 1, j, k - 1) -
                           at(i, j - 1, k - 1) + at(i - 1, j - 1, k - 1);
        R.elsewhere = std::make_shared<const std::vector<std::int32_t>>(std::move(sum));
    }
    // Whether the cells a to b, both included, may hold one.
    bool any_elsewhere(const Region& R, const std::array<std::int64_t, 3>& a, const std::array<std::int64_t, 3>& b) const {
        if (!R.elsewhere) return true;
        const auto n = blocks();
        const auto at = [&](std::int64_t i, std::int64_t j, std::int64_t k) {
            return (*R.elsewhere)[static_cast<std::size_t>((i * n[1] + j) * n[2] + k)];
        };
        const std::int64_t i0 = a[0] / BLOCK, j0 = a[1] / BLOCK, k0 = a[2] / BLOCK;
        const std::int64_t i1 = b[0] / BLOCK + 1, j1 = b[1] / BLOCK + 1, k1 = b[2] / BLOCK + 1;
        return at(i1, j1, k1) - at(i0, j1, k1) - at(i1, j0, k1) - at(i1, j1, k0) + at(i0, j0, k1) + at(i0, j1, k0) + at(i1, j0, k0) -
                   at(i0, j0, k0) > 0;
    }

    const bool directAnatomy = [] {
        const auto* paths = std::getenv("RESECTIONLAB_REFERENCE_PATHS");
        std::string names = "," + std::string(paths ? paths : "") + ",";
        names.erase(std::remove(names.begin(), names.end(), ' '), names.end());
        return names.find(",soft-direct-neighbours,") != std::string::npos;
    }();

    // A task sees one grid and one region. Nearby corner samples often search
    // the same 3x3x3 cube. Cache only cell eligibility for this one task.
    // Distances, face selection, edits and the previous pair still use each
    // sample's own data. A collision just replaces the entry.
    struct Neighbours {
        struct Entry { std::int64_t cell = -1; std::uint32_t bits = 0; };
        std::array<Entry, 128> slots;
        static constexpr std::uint32_t centre = 1u << 13;
        std::uint32_t eligible(const Region& R, const MaterialGrid& grid, const Scene& scene,
                               std::int64_t cell) {
            const auto h = (static_cast<std::uint64_t>(cell) * 11400714819323198485ull) >> 57;
            auto& entry = slots[h];
            if (entry.cell == cell) return entry.bits;
            const auto& sh = scene.shape();
            const auto& labels = scene.labels();
            std::uint32_t bits = 0;
            // Call only for an interior cell. Lowest bit first is (di,dj,dk) order.
            unsigned index = 0;
            for (int i = -1; i <= 1; ++i) for (int j = -1; j <= 1; ++j) {
                const auto at = cell + (i * sh[1] + j) * sh[2];
                for (int k = -1; k <= 1; ++k, ++index) {
                    const auto label = labels[static_cast<std::size_t>(at+k)];
                    if (label && R.slot[label] < 0 && R.sliding[label] != 2 &&
                        !grid.owner(at+k) && grid.mask(at+k) != 0) bits |= 1u << index;
                }
            }
            entry = {cell, bits};
            return bits;
        }
    };

    // The row of sample ``a`` (at its current deformed position) for an assumed travel: false when none.
    bool anatomy_row(const Region& R, const MaterialGrid& grid, const AnatomySample& a, const Vec3& motion, Neighbours* nearby, double travel, double k,
                     ContactRow& row, std::int64_t source, Region::Face& face, MovingTargets& moving, bool skipPartner, bool yielding, std::vector<ContactRow>* corners) const {
        const auto& sh = scene->shape();
        const auto& labels = scene->labels();
        const auto sp = scene->spacing();
        const double s = std::min({sp.x, sp.y, sp.z}) / GRID_N;
        const double cellMin = std::min({sp.x, sp.y, sp.z});
        // S16: a sample of a cell on an intact coupled interface is held to the partner by the coupling, not by rows.
        const auto other = [&](std::int64_t cell) {
            const auto label = labels[static_cast<std::size_t>(cell)];
            if (skipPartner && R.coupleLabel[label]) return false;
            if (moving.partner && R.coupleLabel[label]) {
                const auto c=grid.index(cell);
                const auto& P=*moving.partner;
                const auto range=by_gid(P.pieces,gid_of(P,c[0]/P.s,c[1]/P.s,c[2]/P.s));
                if (range.first!=range.second) return false;
            }
            return label && R.slot[label] < 0 && R.sliding[label] != 2 && !grid.owner(cell) && grid.mask(cell) != 0;
        };
        const Vec3 u = nearby ? motion : displacement(R, a.emb);
        const Vec3 p = a.X + u;
        const Vec3 vox = scene->to_voxel(p);
        const std::array<std::int64_t, 3> at{static_cast<std::int64_t>(std::floor(vox.x + .5)),
                                             static_cast<std::int64_t>(std::floor(vox.y + .5)),
                                             static_cast<std::int64_t>(std::floor(vox.z + .5))};
        // The reach: the margin plus the travel, in whole cells around p. The nearest retained sample of other
        // material within it, as the scan of the whole cube in (di, dj, dk, sample) order finds it (the first
        // strictly nearer wins), visited ring by ring and stopped once no farther ring can hold a nearer sample or a
        // row: a sample in Chebyshev ring r is at least (r - 7/8) voxels from p along one axis.
        const auto reach = static_cast<std::int64_t>(std::ceil((ANATOMY_MARGIN_MM + travel) / cellMin));
        const bool localCube = nearby && reach == 1 && at[0] > 0 && at[0]+1 < sh[0] &&
                               at[1] > 0 && at[1]+1 < sh[1] && at[2] > 0 && at[2]+1 < sh[2];
        const auto bits = localCube ? nearby->eligible(R, grid, *scene, cell_of(at[0],at[1],at[2])) : 0u;
        if (localCube && !bits) return false;
        double best = std::numeric_limits<double>::infinity();
        std::array<std::int64_t, 4> bestKey{};
        const bool facing = faces(R) || corners;
        const bool sections = !scene->sections().empty();   // sample centres then leave the lattice by up to half a sub-sample
        const double rim = sections ? .5 : .375;
        const auto it = facing ? R.pairs.find(source) : R.pairs.end();
        bool incumbent = false;
        Vec3 q;
        const auto visit = [&](std::int64_t i, std::int64_t j, std::int64_t kk) {
            const auto n = cell_of(i, j, kk);
            if (localCube ? (skipPartner && R.coupleLabel[labels[static_cast<std::size_t>(n)]]) : !other(n)) return;
            const auto mask = grid.mask(n);
            const auto consider = [&](int t) {
                const Vec3 y2 = grid.sample_centre(n, t);
                const double d = norm(p - y2);
                const std::array<std::int64_t, 4> key{i - at[0], j - at[1], kk - at[2], t};
                const bool previous = it != R.pairs.end() && it->second.target == GRID_SAMPLES*n + t;
                if (d < best || (d == best && (previous != incumbent ? previous : key < bestKey))) {
                    best = d; q = y2; bestKey = key; incumbent = previous;
                }
            };
            if (!anatomyRings && !fullAnatomySearch && !scene->section(n)) {
                // The closest centre in voxel space gives a lower bound in RAS. The next closest
                // differs by at least one lattice step along one axis. Only skip a strict loser,
                // even for a sheared affine, a clipped mask or a tie with the sheet's previous face.
                const double x[] = {vox.x-i, vox.y-j, vox.z-kk};
                double d2 = 0., extra = std::numeric_limits<double>::infinity();
                int sub = 0;
                for (double v : x) {
                    const int l = static_cast<int>(std::clamp(std::floor(4*v + 2.), 0., 3.));
                    const double delta = v - (.25*l - .375);
                    d2 += delta*delta;
                    const double toward = l == 0 ? delta : l == 3 ? -delta : std::fabs(delta);
                    extra = std::min(extra, .0625 - .5*toward);
                    sub = sub*4 + l;
                }
                const auto farther = [&](double r2) {
                    return std::sqrt(r2)*sigmaMin*(1.-1e-12) > std::min(best, ANATOMY_MARGIN_MM+travel+s) + 1e-9;
                };
                if (farther(d2)) return;
                if ((mask >> sub) & 1u) consider(sub);
                if (farther(d2+extra)) return;
            }
            for (int t = 0; t < GRID_SAMPLES; ++t)
                if ((mask >> t) & 1u) consider(t);
        };
        if (localCube) {
            if (bits & Neighbours::centre) visit(at[0],at[1],at[2]);
            const double bound = (.5 - rim) * sigmaMin * (1. - 1.e-12);
            if (!(best < bound || bound - s >= ANATOMY_MARGIN_MM + travel)) {
                for (auto mask = bits & ~Neighbours::centre; mask; mask &= mask-1) {
                    const int b = __builtin_ctz(mask);
                    visit(at[0]+b/9-1, at[1]+b/3%3-1, at[2]+b%3-1);
                }
            }
        } else if (reach > 2 && !anatomyRings) {
            // A fast-moving or newly unsupported fragment can ask for
            // hundreds of rings, even outside the grid. Search the same
            // cube clipped to the image. The distance to any centre in a
            // voxel box is at least the distance to that box (including
            // the outermost sub-samples) times the smallest singular value.
            // Visit the nearer half first. Keep equal distances for the
            // historical cell order and the sheet's incumbent on a tie.
            using BoxEnd = std::array<std::int64_t,3>;
            BoxEnd lo, hi;
            const double x[3] = {vox.x,vox.y,vox.z};
            for (int i=0; i<3; ++i) {
                lo[i] = std::max<std::int64_t>(0,at[i]-reach);
                hi[i] = std::min<std::int64_t>(sh[i]-1,at[i]+reach);
                if (lo[i] > hi[i]) return false;
            }
            const auto search = [&](auto&& self, BoxEnd a, BoxEnd b) -> void {
                int axis = 0;
                double d2 = 0.;
                for (int i=0; i<3; ++i) {
                    const auto delta = std::max({0.,a[i]-rim-x[i],x[i]-b[i]-rim});
                    d2 += delta*delta;
                    if (b[i]-a[i] > b[axis]-a[axis]) axis = i;
                }
                const double lower = std::sqrt(d2)*sigmaMin*(1.-1e-12);
                if (lower > best || lower-s >= ANATOMY_MARGIN_MM+travel || !any_elsewhere(R, a, b)) return;
                if (b[axis]-a[axis] < 4) {
                    for (auto i=a[0]; i<=b[0]; ++i)
                        for (auto j=a[1]; j<=b[1]; ++j)
                            for (auto k=a[2]; k<=b[2]; ++k) visit(i,j,k);
                    return;
                }
                const auto mid = (a[axis]+b[axis])/2;
                auto left=b, right=a;
                left[axis]=mid;
                right[axis]=mid+1;
                const bool first = x[axis] <= mid+.5;
                self(self,first ? a : right, first ? left : b);
                self(self,first ? right : a, first ? b : left);
            };
            const bool cache = reach > 4 && !fullAnatomySearch && !facing && !skipPartner && !moving.partner;
            // layer_labels changes all other soft labels together between ordinary and excluded (2).
            const bool layers = cache && std::find(R.sliding.begin(), R.sliding.end(), 2) != R.sliding.end();
            bool hit = false;
            if (cache) {
                const std::lock_guard<std::mutex> lock(wideMutex);
                const auto entry = wideQueries.find(source);
                if (entry != wideQueries.end()) {
                    const auto& w = entry->second;
                    if (w.region == R.in && w.revision == grid.revision() && w.travel == travel &&
                        w.position.x == p.x && w.position.y == p.y && w.position.z == p.z && w.layers == layers) {
                        hit = true; best = w.distance; q = w.nearest; bestKey = w.key;
                    }
                }
            }
            if (!hit) {
                search(search,lo,hi);
                if (cache) {
                    const std::lock_guard<std::mutex> lock(wideMutex);
                    if (wideQueries.size() >= 64) wideQueries.erase(wideQueries.begin());
                    wideQueries[source] = {R.in, grid.revision(), layers, p, q, travel, best, bestKey};
                }
            }
        } else {
            for (std::int64_t ring = 0; ring <= reach; ++ring) {
                if (ring > 0) {
                    const double bound = (static_cast<double>(ring) - .5 - rim) * sigmaMin * (1. - 1e-12);
                    if (best < bound || bound - s >= ANATOMY_MARGIN_MM + travel) break;
                }
                for (std::int64_t di = -ring; di <= ring; ++di)
                    for (std::int64_t dj = -ring; dj <= ring; ++dj)
                        for (std::int64_t dk = -ring; dk <= ring; ++dk) {
                            if (std::max({std::llabs(di), std::llabs(dj), std::llabs(dk)}) != ring) continue;
                            const std::int64_t i = at[0] + di, j = at[1] + dj, kk = at[2] + dk;
                            if (i < 0 || j < 0 || kk < 0 || i >= sh[0] || j >= sh[1] || kk >= sh[2]) continue;
                            visit(i,j,kk);
                        }
            }
        }
        bool moved=false;
        if (moving.partner) {
            const auto query=[&](auto&& self, std::size_t i) -> void {
                const double radius=std::min(best,ANATOMY_MARGIN_MM+travel+s)+1e-10;
                if (moving.boxes[i].distance2(p)>radius*radius) return;
                if (i<moving.offset) {
                    self(self,2*i);
                    self(self,2*i+1);
                    return;
                }
                for (const auto& y : moving_samples(moving,i-moving.offset,grid)) {
                    const double d=norm(p-y.position);
                    if (d>best || R.represented.count({source/GRID_SAMPLES,y.cell})) continue;
                    const auto c=grid.index(y.cell);
                    const std::array<std::int64_t,4> key{c[0]-at[0],c[1]-at[1],c[2]-at[2],y.sub};
                    if (d<best || (d==best && key<bestKey)) {
                        best=d; q=y.position; bestKey=key; moved=true;
                    }
                }
            };
            query(query,1);
        }
        if (!(best - s < ANATOMY_MARGIN_MM + travel)) return false;
        // The static proxy on the other side is deformable if its label
        // belongs to a soft region. Eliminate the two surface indentations
        // under a common normal force: 1/k_pair = 1/k_self + 1/k_other.
        // No elastic declaration (e.g. bone) means a rigid counterface.
        const auto pair_stiffness = [&] {
            const auto label = labels[std::size_t(cell_of(at[0]+bestKey[0],at[1]+bestKey[1],at[2]+bestKey[2]))];
            for (const auto& otherRegion : regions) if (otherRegion.slot[label] >= 0) {
                const double otherK = anatomy_stiffness(otherRegion);
                return k*otherK/(k+otherK);
            }
            return k;
        };
        if (facing) {
            // The material samples are grid-aligned boxes. Use their separating
            // face rather than the tangent of a sphere at each corner. Sliding
            // over one plane now leaves both its normal and its offset fixed.
            const auto target = GRID_SAMPLES * cell_of(at[0]+bestKey[0],at[1]+bestKey[1],at[2]+bestKey[2])+bestKey[3];
            const bool same = !moved && incumbent;
            const auto near = target/GRID_SAMPLES, own = source/GRID_SAMPLES;
            const bool clipped = scene->section(own) || (!moved && scene->section(near));
            const auto reach2 = [&](const Vec3& n, double pitch) {
                return clipped ? half_height(own,int(source%GRID_SAMPLES),n,pitch) +
                                 (moved ? .5*pitch : half_height(near,int(target%GRID_SAMPLES),n,pitch)) : pitch;
            };
            // If the centre has entered retained material use the face back
            // toward its origin, as in the original recovery rule.
            bool inside = true;
            for (int axis = 0; axis < 3; ++axis)
                inside &= std::fabs(physics::dot(R.normal[axis],p-q)) <= .5*R.height[axis]/R.m;
            double bestFace = -std::numeric_limits<double>::infinity();
            for (int axis = 0; axis < 3; ++axis) {
                const auto n = R.normal[axis];
                const double pitch = R.height[axis]/R.m;
                // The two rest centres differ by an integer number of face
                // spacings, even on an oblique scan. Preserve exact zero gaps.
                const auto offset = moved || clipped ? physics::dot(n,a.X-q)/pitch : std::round(physics::dot(n,a.X-q)/pitch);
                const double shift = physics::dot(n,u);
                const double distance = pitch*offset + (inside ? 0. : shift);
                const bool negative = distance < 0. || (distance == 0. && offset < 0.);
                const double apart = reach2(n,pitch);
                const double gap = clipped ? (negative ? -offset : offset)*pitch-apart : ((negative ? -offset : offset)-1.)*pitch;
                const double separation = std::fabs(distance)-apart;
                const unsigned side = 2*axis + negative;
                if (separation > bestFace || (same && separation == bestFace && side == it->second.side)) {
                    bestFace = separation;
                    face = {target,side,false};
                    row.normal = negative ? -1.*n : n;
                    row.gap = gap;
                }
            }
            row.rest = a.X;
            row.stiffness = pair_stiffness();
            // At a reentrant corner there can be a supporting face on more than one axis.
            // A single nearest target swaps between the faces rather than balancing both reactions.
            // Only add direct face neighbours of an empty sample, never an edge or diagonal.
            if (corners && !inside) {
                std::array<std::int64_t, 3> centre{};
                int j = 0;
                for (double v : {vox.x, vox.y, vox.z}) centre[j++] = std::int64_t(std::floor((v + .5) * GRID_N));
                for (unsigned axis = 0; axis < 3; ++axis) if (axis != face.side / 2) {
                    for (int direction : {-1, 1}) {
                        auto c = centre;
                        c[axis] += direction;
                        if (c[0] < 0 || c[1] < 0 || c[2] < 0 || c[0] >= GRID_N * sh[0] ||
                            c[1] >= GRID_N * sh[1] || c[2] >= GRID_N * sh[2]) continue;
                        const auto cell = cell_of(c[0] / GRID_N, c[1] / GRID_N, c[2] / GRID_N);
                        if (!other(cell)) continue;
                        const int sub = (c[0] % GRID_N * GRID_N + c[1] % GRID_N) * GRID_N + c[2] % GRID_N;
                        if (!((grid.mask(cell) >> sub) & 1u) || cell * GRID_SAMPLES + sub == target) continue;
                        const auto label = labels[cell];
                        if (std::any_of(regions.begin(), regions.end(), [&](const auto& r) { return r.slot[label] >= 0; })) continue;
                        const auto y = grid.sample_centre(cell, sub);
                        const auto normal = physics::dot(p - y, R.normal[axis]) < 0. ? -1. * R.normal[axis] : R.normal[axis];
                        const auto pitch = R.height[axis] / R.m;
                        const auto gap = scene->section(own) || scene->section(cell)
                            ? physics::dot(a.X - y, normal) - half_height(own,int(source%GRID_SAMPLES),normal,pitch) - half_height(cell,sub,normal,pitch)
                            : (std::round(physics::dot(a.X - y, normal) / pitch) - 1.) * pitch;
                        corners->push_back({a.X, normal, gap, k, gap + physics::dot(normal, u) < 0.});
                    }
                }
            }
            row.active = same && it->second.side == face.side ? it->second.active : row.gap + physics::dot(row.normal,u) < 0.;
            return true;
        }
        if (!(best > 0.)) return false;
        // Inside the other material (the sub-sample at p is retained there): push it back out the way it came,
        // toward its rest position; outside, away from the nearest sample.
        bool inside = false;
        if (at[0] >= 0 && at[1] >= 0 && at[2] >= 0 && at[0] < sh[0] && at[1] < sh[1] && at[2] < sh[2]) {
            const auto there = cell_of(at[0], at[1], at[2]);
            if (other(there)) {
                const double f[3] = {vox.x + .5 - double(at[0]), vox.y + .5 - double(at[1]), vox.z + .5 - double(at[2])};
                int idx[3];
                for (int a2 = 0; a2 < 3; ++a2) idx[a2] = std::clamp(static_cast<int>(std::floor(f[a2] * GRID_N)), 0, GRID_N - 1);
                inside = (grid.mask(there) >> ((idx[0] * GRID_N + idx[1]) * GRID_N + idx[2])) & 1u;
            }
        }
        Vec3 n = (1. / best) * (p - q);
        if (inside) {
            const double back = norm(a.X - q);
            if (!(back > 0.)) return false;
            n = (1. / back) * (a.X - q);
        }
        // Each sub-sample stands for a cube of side s: the represented surfaces are s apart.
        const double apart = sections && !moved
            ? half_height(source/GRID_SAMPLES,int(source%GRID_SAMPLES),n,s) +
              half_height(cell_of(at[0]+bestKey[0],at[1]+bestKey[1],at[2]+bestKey[2]),int(bestKey[3]),n,s) : s;
        const double clearance = physics::dot(n, p - q) - apart;
        row = ContactRow();
        row.rest = a.X;
        row.normal = n;
        row.gap = clearance - physics::dot(row.normal, u);
        row.stiffness = yielding ? pair_stiffness() : k;
        row.active = clearance < 0.;
        return true;
    }

    // Half the height of a sub-sample's material along a unit direction: half a sub-sample, or less where a declared
    // section ends inside it.
    double half_height(std::int64_t cell, int sub, const Vec3& n, double pitch) const {
        const auto* section = scene->section(cell);
        if (!section) return .5*pitch;
        const auto& a = scene->affine();
        const int k = section->axis;
        const Vec3 edge{a[k], a[4+k], a[8+k]};
        return .5*pitch*(1. - (1. - section->clip(sub).fill) * std::fabs(physics::dot(n, edge)) / norm(edge));
    }

    double anatomy_stiffness(const Region& R) const {
        const auto sp = scene->spacing();
        const double s = std::min({sp.x, sp.y, sp.z}) / GRID_N;
        double youngMax = 0.;
        for (double E : R.in->youngPa) youngMax = std::max(youngMax, E);
        double ratioSum = 0.;
        for (double r : R.ratios) ratioSum += r;
        return 25. * youngMax * (1. + ratioSum) * 1e-6 * s;   // N/mm
    }

    // One joint step or alternating trial fields. Previous-step displacements,
    // velocities and Maxwell history stay fixed until both solves pass. The
    // residual is the sum of norms of the point force mismatches, in N. This
    // bounds net force error without relying on cancellation between patches.
    bool joint(Region& B, Region& D, const MaterialGrid& grid, double dt, Vec3 g, const SoftParameters& params,
               bool brainChanged, bool duraChanged, double settleH=0.) {
        const auto begin=now_ms();
        const bool statics=settleH>0.;
        OpenFaces pending;
        const auto externalB=B.contacts, externalD=D.contacts;
        int retries=0;
        for (;;) {
            interface_points(D,B,grid);
            if (B.seam.empty() && pending.empty()) {
                for (auto* R : {&B,&D}) if (!R->coupleSeen.empty()) {
                    R->coupleSeen.clear();
                    R->atRest=R->restHeld=R->restAdopt=false;
                }
                return false;
            }
            struct Side {
                Region& r;
                bool changed;
                std::vector<double> x;
                std::size_t external;
                bool solved=false, wake=false;
                double travel=0., ms=0.;
                int rounds=0, iterations=0;
                Side(Region& r, bool changed):r(r),changed(changed),x(r.u),external(r.contacts.size()) {}
            };
            Side brain(B,brainChanged), dura(D,duraChanged);
            const auto solve=[&](Side& a, const Side& b) {
                auto& R=a.r;
                R.target.clear();
                for (const auto& p : R.seam) R.target.push_back(sample_field(b.r,p.partner,b.x));
                a.wake=R.target.size()!=R.coupleSeen.size();
                if (!a.wake) for (std::size_t i=0; i<R.target.size(); ++i) {
                    const auto d=R.target[i]-R.coupleSeen[i];
                    a.travel=std::max({a.travel,std::fabs(d.x),std::fabs(d.y),std::fabs(d.z)});
                }
                a.wake |= a.travel>REST_MM;
                if (!statics && !a.solved && R.atRest && !a.changed && !b.changed && !a.wake && a.travel==0. &&
                    R.loads.empty() && R.holds.empty() && R.dirichlet.empty() &&
                    (R.restHeld ? !R.rowsReplaced : rows_quiet(R))) return true;
                if (!a.solved && bears(R) && any_nonzero(g) &&
                    std::any_of(R.nodeWeightKg.begin(),R.nodeWeightKg.end(),[](double x){return x!=0.;}))
                    anatomy_rows(R, grid, dt, params);
                step(R,dt,params,g,statics,settleH,&a.x);
                a.solved=true;
                a.ms+=R.report.stepMs;
                a.rounds+=R.report.rounds;
                a.iterations+=R.report.totalIterations;
                return R.report.converged;
            };
            // Use the same nonlinear iteration budget as a pressure solve. An
            // exhausted budget rejects the pair, even when each local CG converged.
            bool ok=false;
            double residual=0.;
            int sweeps=0;
            const auto constrained=[](const Region& r) {
                return std::any_of(r.contacts.begin(),r.contacts.end(),[](const auto& row){return bool(row.impact);});
            };
            // The projected six-DOF body and a truly resting block retain the
            // alternating solve. Both paths check the same force and CG gates.
            const bool simultaneous=!B.seam.empty() && !constrained(B) && !constrained(D) &&
                (!B.atRest || brainChanged || duraChanged) && (!D.atRest || brainChanged || duraChanged);
            double cgMs=0.;
            if (simultaneous) {
                Block left(B), right(D);
                for (Side* a : {&brain,&dura}) {
                    auto& R=a->r;
                    a->solved=true;
                    if (bears(R) && any_nonzero(g) &&
                        std::any_of(R.nodeWeightKg.begin(),R.nodeWeightKg.end(),[](double x){return x!=0.;}))
                        anatomy_rows(R, grid, dt, params);
                }
                for (int round=0;round<params.contactRounds;++round) {
                    ++sweeps;
                    for (auto* block : {&left,&right}) {
                        const auto start=now_ms();
                        step(block->r,dt,params,g,statics,settleH,&block->x,nullptr,false,nullptr,block);
                        (block==&left?brain:dura).ms+=now_ms()-start;
                    }
                    const std::array<std::vector<double>,2> from{left.x,right.x};
                    const auto tCg=now_ms();
                    bool converged=paired_cg(left,right,params,false);
                    if (!converged && params.failureRevision>=3) {
                        ++B.tickColdRestarts;
                        ++D.tickColdRestarts;
                        converged=paired_cg(left,right,params,true);
                    }
                    cgMs+=now_ms()-tCg;
                    if (!converged) break;
                    if (!update_pair(left,right,from)) {ok=true; break;}
                }
                for (auto* block : {&left,&right}) {
                    auto& a=block==&left?brain:dura;
                    auto& b=block==&left?right:left;
                    auto& R=block->r;
                    R.target.clear();
                    for (const auto& p : R.seam) R.target.push_back(sample_field(b.r,p.partner,b.x));
                    if (ok) {
                        block->finish=true;
                        step(R,dt,params,g,statics,settleH,&a.x,nullptr,false,nullptr,block);
                    }
                    R.report.residual=block->relative;
                    a.iterations=block->iterations;
                    a.rounds=sweeps;
                    if (ok) a.ms+=R.report.stepMs;
                }
            } else
            for (int round=0; round<params.contactRounds; ++round) {
                ++sweeps;
                if (!solve(brain,dura) || !solve(dura,brain)) break;
                residual=0.;
                for (std::size_t i=0; i<B.seam.size(); ++i) {
                    const auto& p=B.seam[i];
                    residual+=norm(traction(p,sample_field(D,p.partner,dura.x)-B.target[i]));
                }
                if (residual<=1e-10) { ok=true; break; }
            }
            // A face releases at the first tensile crossing. Discard the
            // trial and rebuild unilateral rows on the entering geometry.
            // A failed re-solve rolls back every release made this tick.
            bool opened=false;
            if (ok) for (const auto& p : D.seam) {
                const auto gap=sample_field(D,p.self,dura.x)-sample_field(B,p.partner,brain.x);
                if (physics::dot(p.n,gap)>OPENING_MM && released.emplace(p.dura,p.brain).second) {
                    pending.emplace(p.dura,p.brain);
                    opened=true;
                }
            }
            if (opened && ++retries<params.contactRounds) {
                for (Side* a : {&brain,&dura}) {
                    a->r.contacts=a==&brain ? externalB : externalD;
                    a->r.trialPairs.clear();
                    a->r.atRest=false;
                }
                brainChanged=duraChanged=true;
                continue;
            }
            if (opened) ok=false;
            if (!ok) for (const auto& f : pending) released.erase(f);
            // No update is visible to another family until the whole pair accepts.
            for (Side* a : {&brain,&dura}) {
                auto& R=a->r;
                auto& rep=R.report;
                if (!a->solved) {
                    rep=RegionReport();
                    rep.region=R.in->name; rep.materialLaw=R.in->materialLaw;
                    rep.solved=true;
                    rep.nodes=R.nodeLattice.size(); rep.elements=R.elements; rep.pieces=R.pieces.size();
                    rep.contactForces.assign(a->external,0.);
                    if (R.restHeld) rest_forces(R);
                    rep.maxDisplacementMm=peak_displacement(R.u);
                }
                if (!ok) rep.converged=false;
                if (simultaneous && R.target.size()==R.coupleSeen.size()) {
                    for (std::size_t i=0;i<R.target.size();++i) {
                        const auto d=R.target[i]-R.coupleSeen[i];
                        a->travel=std::max({a->travel,std::fabs(d.x),std::fabs(d.y),std::fabs(d.z)});
                    }
                    a->wake=a->travel>REST_MM;
                } else if (simultaneous) a->wake=true;
                if (ok && a->solved) commit_pair_field(R,a->x,dt,statics);
                if (a->solved) finish_anatomy(R,a->external);
                if (!ok && statics) reject_trial(R);
                else if (!ok) {
                    ++R.unconverged;
                    fallback(R,dt,params.failureRevision>=4);
                } else if (a->solved) {
                    R.coupleSeen=R.target;
                    R.atRest=!a->changed && R.loads.empty() && R.holds.empty() && R.dirichlet.empty() &&
                        std::all_of(R.v.begin(),R.v.end(),[dt](double v){return std::fabs(v)*dt<=REST_MM;});
                    R.restHeld=R.restAdopt=R.atRest &&
                        std::any_of(R.contacts.begin(),R.contacts.end(),[](const ContactRow& c){return c.active;});
                    if (R.atRest) std::fill(R.v.begin(),R.v.end(),0.);
                }
                rep.stepMs=a->ms; rep.rounds=a->rounds; rep.totalIterations=a->iterations;
                rep.layerIterations=sweeps; rep.couplingResidualN=residual;
                rep.couplingFaces=R.represented.size();
                if (simultaneous) {
                    rep.jointRounds=sweeps;
                    rep.cgMs=cgMs;  // one shared solve, also included in couplingMs
                    a->wake |= brainChanged || duraChanged;
                }
                rep.couplingNodes=R.seam.size(); rep.couplingTravelMm=a->travel; rep.couplingWake=a->wake;
                R.rowsReplaced=false;
            }
            double force=0.;
            for (const auto& p : B.seam)
                force+=norm(traction(p,displacement(B,p.self)-displacement(D,p.partner)));
            B.report.couplingForceN=D.report.couplingForceN=force;
            B.report.couplingMs=D.report.couplingMs=now_ms()-begin;
            B.seam.clear(); D.seam.clear();
            return true;
        }
    }
