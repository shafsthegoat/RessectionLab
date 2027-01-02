// Region preparation on the worker, state transfer and point embeddings.
// Part of soft.cpp, not a standalone header: soft.cpp includes it once, inside struct Soft::Impl, so the family still compiles as one
// unit with the same code and inlining.

    bool rebuildNecks = false;

    // Snapshot only the region. Existing pieces already have their material measures. New pieces
    // need the bits of the entering elements, never the world's mutable grid or publication arrays.
    void prepare(Region& R, const MaterialGrid& grid) {
        auto next = std::make_shared<Region>();
        static_cast<Geometry&>(*next) = R;
        next->centre = R.pending.centre;
        next->half = R.pending.half;
        next->support = R.support;
        next->declared = next->automatic = true;
        next->density = R.density;
        next->submerged = R.submerged;
        next->immersed = R.immersed;
        next->candidates = R.pending.ids;
        next->syncedRevision = grid.revision();
        std::set_symmetric_difference(R.candidates.begin(), R.candidates.end(), next->candidates.begin(),
                                      next->candidates.end(), std::back_inserter(next->supportDirty));
        next->pieces.reserve(next->candidates.size());
        for (auto gid : next->candidates) {
            const auto [first, last] = by_gid(R.pieces, gid);
            if (first == last) {
                Piece entering;
                entering.gid = gid;
                entering.bits = element_bits(R, grid, gid);
                entering.parted = parted_faces(R, grid, gid);
                next->pieces.push_back(std::move(entering));
            } else next->pieces.insert(next->pieces.end(), first, last);
        }
        R.pending.prepared = pool->prepare([this, next, delay = delayMs] {
            const double start = now_ms();
            if (delay) std::this_thread::sleep_for(std::chrono::milliseconds(delay));
            auto& T = *next;
            // Only the entering pieces and the one-face ring of the symmetric difference
            // can have new support faces. The edit journal repairs all intervening grid changes.
            auto& dirty = T.supportDirty;
            const auto count = dirty.size();
            for (std::size_t i = 0; i < count; ++i) {
                const auto e = eijk(T, dirty[i]);
                for (int axis = 0; axis < 3; ++axis)
                    for (int side : {-1, 1}) {
                        auto a = e;
                        a[axis] += side;
                        if (a[axis] >= 0 && a[axis] < T.E[axis]) dirty.push_back(gid_of(T, a[0], a[1], a[2]));
                    }
            }
            std::sort(dirty.begin(), dirty.end());
            dirty.erase(std::unique(dirty.begin(), dirty.end()), dirty.end());
            auto input = std::move(T.pieces);
            T.pieces.reserve(input.size());
            for (auto& p : input) {
                if (p.slot >= 0) T.pieces.push_back(std::move(p));
                else for (auto& part : split(T, p.gid, p.bits, p.parted)) {
                    measure(T, part);
                    T.pieces.push_back(std::move(part));
                }
            }
            index_pieces(T);
            number_nodes(T, T.pieces, &T.nodeLattice, &T.nodeRep, nullptr);
            T.pieceIndex.resize(T.pieces.size());
            std::iota(T.pieceIndex.begin(), T.pieceIndex.end(), 0);
            T.nodeSlot.resize(T.nodeLattice.size());
            std::iota(T.nodeSlot.begin(), T.nodeSlot.end(), 0);
            node_terms(T);
            components(T);
            T.topoValid = true;
            T.fullCheck = false;
            Pool serial(1);
            solver_topology(T, serial);
            embeddings(T);
            T.prepareMs = now_ms() - start;
            return next;
        });
    }

    // Transfer only at the fixed boundary. A common node inherits the first retained corner
    // in canonical order, including when the first piece at that node is newly admitted.
    // Solver 6. Extend kinematics over newly admitted nodes alone. Average
    // one lattice-edge layer at a time. Node indices encode the bonds of
    // each piece, so no displacement crosses a severed face. Nodes in a
    // component with no predecessor retain their zero initial state.
    static void extend_field(Region& R, const std::vector<int>& source) {
        std::vector<std::vector<int>> links(source.size());
        std::vector<int> front;
        for (const auto& p : R.pieces) {
            for (int c = 0; c < 8; ++c) {
                const int n = p.nodes[c];
                if (source[n] >= 0) continue;
                for (int axis : {1, 2, 4}) {
                    const int m = p.nodes[c ^ axis];
                    links[n].push_back(m);
                }
            }
        }
        std::vector<int> depth(source.size(), -1);
        for (std::size_t n = 0; n < source.size(); ++n) {
            if (source[n] >= 0) depth[n] = 0;
            else if (std::any_of(links[n].begin(), links[n].end(), [&](int m) { return source[m] >= 0; })) {
                front.push_back(int(n));
                depth[n] = 1;
            }
        }
        for (std::size_t i = 0; i < front.size(); ++i) {
            const int n = front[i];
            int count = 0;
            for (int m : links[n]) {
                if (depth[m] < 0) {
                    depth[m] = depth[n] + 1;
                    front.push_back(m);
                } else if (depth[m] < depth[n]) {
                    for (int k = 0; k < 3; ++k) {
                        R.u[3*n+k] += R.u[3*m+k];
                        R.v[3*n+k] += R.v[3*m+k];
                    }
                    ++count;
                }
            }
            for (int k = 0; k < 3; ++k) {
                R.u[3*n+k] /= count;
                R.v[3*n+k] /= count;
            }
        }
        // Relax short-wavelength variations tangential to the incoming
        // boundary. The fixed pass count makes the interpolation local and
        // independent of worker order. Each incident piece contributes its
        // three edges. No inherited value is relaxed.
        std::vector<double> next(3 * front.size());
        for (auto* x : {&R.u, &R.v}) {
            for (int pass = 0; pass < 8; ++pass) {
                for (std::size_t i = 0; i < front.size(); ++i) {
                    const int n = front[i];
                    for (int k = 0; k < 3; ++k) {
                        double sum = 0.;
                        for (int m : links[n]) sum += (*x)[3*m+k];
                        next[3*i+k] = .5 * ((*x)[3*n+k] + sum / links[n].size());
                    }
                }
                for (std::size_t i = 0; i < front.size(); ++i)
                    std::copy_n(&next[3*i], 3, &(*x)[3*front[i]]);
            }
        }
    }

    static void transfer(Region& T, Region& R) {
        std::vector<int> source(T.nodeLattice.size(), -1);
        for (auto& p : T.pieces) {
            const auto [first, last] = by_gid(R.pieces, p.gid);
            auto parent = std::find_if(first, last, [&](const Piece& q) { return bit(q.bits, p.anchor); });
            if (parent == last) {
                p.z.assign(T.in->memorySize(), 0.);
                continue;
            }
            p.z = parent->z;
            for (int c = 0; c < 8; ++c)
                if (source[p.nodes[c]] < 0) source[p.nodes[c]] = parent->nodes[c];
        }
        const auto gather = [&](const auto& old, auto& x) {
            x.assign(3 * source.size(), 0.);
            for (std::size_t n = 0; n < source.size(); ++n)
                if (source[n] >= 0) std::copy_n(&old[3 * source[n]], 3, &x[3 * n]);
        };
        gather(R.u, T.u);
        gather(R.v, T.v);
        if (T.extendField && !R.u.empty() && std::find(source.begin(), source.end(), -1) != source.end())
            extend_field(T, source);
        T.history.resize(R.history.size());
        for (std::size_t i = 0; i < R.history.size(); ++i) gather(R.history[i], T.history[i]);
        T.pull = std::move(R.pull);
        T.seen = std::move(R.seen);
        T.drawn = std::move(R.drawn);
        T.pairs = std::move(R.pairs);
        T.mobile = std::move(R.mobile);
        T.pins = std::move(R.pins);
        T.leaving = std::move(R.leaving);
        T.loads = std::move(R.loads);
        T.holds = std::move(R.holds);
        T.dirichlet = std::move(R.dirichlet);
        T.contacts = std::move(R.contacts);
        T.exposure = std::move(R.exposure);
        T.unconverged = R.unconverged;
        T.fallbackTicks = R.fallbackTicks;
        T.rejectedSettles = R.rejectedSettles;
        T.settleDue = R.settleDue;
        T.atRest = false;
        T.pubPialKeys = std::move(R.pubPialKeys);
        T.pubPialRows = std::move(R.pubPialRows);
        T.pubDefKeys = std::move(R.pubDefKeys);
        T.pubDefRows = std::move(R.pubDefRows);
        T.pubNodeKeys = std::move(R.pubNodeKeys);
        T.pubNodeRows = std::move(R.pubNodeRows);
        T.pubPieceKeys = std::move(R.pubPieceKeys);
        T.pubPieceRows = std::move(R.pubPieceRows);
        T.report = std::move(R.report);
    }

    // Failure revision 6. A sheet (no creep) resting within a micrometre of the scan. The scan already shows it under
    // its own weight, so intact tissue that the moving cover adds beside it is at rest as well.
    static bool still_sheet(const Region& R) {
        return R.ratios.empty() && R.mobile.empty() && !R.restHeld && peak_displacement(R.u) <= STILL_MM;
    }

    // Held tissue at rest (soft.hpp ``follow_held``): the elements that enter and leave lie where it is displaced by no more
    // than KEPT_MM, so it stays at rest and what little their balance asks for waits until something else wakes it. Without
    // this a tool that works beside a held flap keeps all of it in the solve.
    static constexpr double KEPT_MM = .1;          // ASSUMED: half of LOADED_BY_MM, where held tissue is cut off anyway
    bool still_change(const Region& T, const Region& R) const {
        if (!R.ratios.empty() || !R.mobile.empty() || R.restHeld) return false;
        std::vector<std::uint8_t> still(R.nodeLattice.size());
        for (std::size_t n = 0; n < still.size(); ++n) still[n] = norm(Vec3{R.u[3 * n], R.u[3 * n + 1], R.u[3 * n + 2]}) <= KEPT_MM;
        const auto rests = [&](const Piece& p) {
            return std::all_of(std::begin(p.nodes), std::end(p.nodes), [&](auto n) { return still[static_cast<std::size_t>(n)]; });
        };
        for (const auto& p : R.pieces) {
            const auto now = by_gid(T.pieces, p.gid);
            if (now.first == now.second && !rests(p)) return false;
        }
        // A hold or a load in what enters starts to act.
        const auto acts = [&](Vec3 rest) {
            const auto gid = element_at(R, *scene, rest);
            const auto old = by_gid(R.pieces, gid), now = by_gid(T.pieces, gid);
            return old.first == old.second && now.first != now.second;
        };
        for (const auto& [id, hold] : R.holds) if (acts(hold.rest)) return false;
        for (const auto& [id, load] : R.loads) if (acts(load.rest)) return false;
        std::set<std::int64_t> corners;   // of what enters
        for (const auto& p : T.pieces) {
            const auto old = by_gid(R.pieces, p.gid);
            if (old.first == old.second) for (auto n : p.nodes) corners.insert(T.nodeLattice[static_cast<std::size_t>(n)]);
        }
        for (std::size_t n = 0; n < still.size(); ++n) if (!still[n] && corners.count(R.nodeLattice[n])) return false;
        return true;
    }

    bool enters_intact(const Region& T, const Region& R, const MaterialGrid& grid) const {
        const auto& sh = scene->shape();
        for (const auto& p : T.pieces) {
            const auto old = by_gid(R.pieces, p.gid);
            if (old.first != old.second) continue;
            const auto e = eijk(T, p.gid);
            for (auto i = e[0] * T.s; i < std::min(sh[0], (e[0] + 1) * T.s); ++i)
                for (auto j = e[1] * T.s; j < std::min(sh[1], (e[1] + 1) * T.s); ++j)
                    for (auto k = e[2] * T.s; k < std::min(sh[2], (e[2] + 1) * T.s); ++k)
                        if (const auto cell = cell_of(i, j, k); grid.owner(cell) || grid.mask(cell) != grid.rest_mask(cell)) return false;
        }
        return true;
    }

    void finish(Region& R, const MaterialGrid& grid, bool stillSheets) {
        auto& d = R.pending;
        const bool late = d.prepared.wait_for(std::chrono::seconds(0)) != std::future_status::ready;
        const double start = now_ms();
        auto next = d.prepared.get();
        const double wait = late ? now_ms() - start : 0.;
        auto& T = *next;
        const auto since = grid.changes_since(T.syncedRevision);
        if (since.overflow || fullRebuild) {
            // Journal lost, or differential oracle: materialise the decision against the live grid.
            R.centre = d.centre;
            R.half = d.half;
            R.candidates = std::move(d.ids);
            R.pending = {};
            R.fullCheck = true;
            if (sync_region(R, grid)) R.pendingTopologyChange = true;
            R.prepareMs = T.prepareMs;
        } else {
            // Catch up edits before gathering history. Re-numbering expects full-sized vectors.
            bool edited = false;
            if (!since.cells.empty()) {
                T.u.resize(3 * T.nodeLattice.size());
                T.v.resize(T.u.size());
                edited = edit(T, grid, since.cells);
                T.syncedRevision = grid.revision();
            }
            const bool newMass = T.density != R.density || T.submerged != R.submerged || T.immersed != R.immersed;
            if (newMass) {
                T.density = R.density;
                T.submerged = R.submerged;
                T.immersed = R.immersed;
                for (auto& p : T.pieces) mass(T, p);
            }
            // The worker copied Geometry before the last few solves. A peel
            // can release a support without writing to the material journal.
            const bool parted = T.in->peelRevision == 2 && T.releasedTies.size() != R.releasedTies.size();
            if (parted) {
                // Within a cover's lifetime the released set can only grow.
                for (auto cell : R.releasedTies) if (T.releasedTies.insert(cell).second) {
                    const auto [i, j, k] = grid.index(cell);
                    T.supportDirty.push_back(gid_of(T, i / T.s, j / T.s, k / T.s));
                }
                auto& dirty = T.supportDirty;
                std::sort(dirty.begin(), dirty.end());
                dirty.erase(std::unique(dirty.begin(), dirty.end()), dirty.end());
            }
            const bool eased = R.support && (norm(T.support_centre() - R.support_centre()) > 0. || norm(T.half - R.half) > 0.);
            T.support = R.support;
            std::vector<std::uint8_t> affected(T.nodeLattice.size(), newMass || eased);
            for (auto gid : T.supportDirty) {
                const auto [first, last] = by_gid(T.pieces, gid);
                for (auto it = first; it != last; ++it) {
                    support_faces(T, grid, *it);
                    for (auto n : it->nodes) affected[n] = 1;
                }
            }
            T.supportDirty.clear();
            for (std::size_t n = 0; n < affected.size(); ++n)
                if (affected[n]) sum_support(T, n);
            static_components(T);
            // An install whose pieces are exactly the old ones (only empty elements entered or left) changes nothing
            // the step sees: the region keeps its rest and the tick is no topology change.
            bool same = T.pieces.size() == R.pieces.size();
            for (std::size_t p = 0; same && p < T.pieces.size(); ++p)
                same = T.pieces[p].gid == R.pieces[p].gid && T.pieces[p].anchor == R.pieces[p].anchor &&
                       T.pieces[p].bits == R.pieces[p].bits && T.pieces[p].parted == R.pieces[p].parted;
            if (wakeRows) same = false;   // reference: every install is a topology change (before S4)
            // The far-field springs depend on the declared centre: a moved centre changes the equilibrium.
            const bool pending = R.pendingTopologyChange || parted,
                       rest = same && R.atRest && !pending && norm(T.centre - R.centre) == 0.,
                       kept = stillSheets && R.atRest && !pending && !edited &&
                              (still_sheet(R) || (followHeld && still_change(T, R))) && enters_intact(T, R, grid);
            if (same) T.schedule = std::move(R.schedule);
            else R.schedule.invalidate(R.discarded);
            T.discarded = R.discarded;
            transfer(T, R);
            // Caches of the scan's labels and of the live grid: made anew, they cost an install 8 to 10 ms.
            if (!fullRebuild) {
                // Oblique neck geometry uses only the grid and this region's
                // immutable lattice. A new cover can use the same entries.
                // Never carry the list of edited elements or the tensile load.
                if (!rebuildNecks && !R.slantNecks.empty()) {
                    T.slantNecks = std::move(R.slantNecks);
                    T.cutRevision = R.cutRevision;
                    T.reindexCuts = true;
                }
                T.labelBits = std::move(R.labelBits);
                if (!directAnatomy) T.elsewhere = std::move(R.elsewhere);
                T.emptyCache = std::move(R.emptyCache);
                T.emptyRevision = R.emptyRevision;
            }
            // S16: the partner field of the last solve, in canonical order (an unchanged install keeps the entries).
            T.coupleSeen = R.coupleSeen;
            T.atRest = rest || kept;
            T.restKept = kept;
            T.pendingTopologyChange = !same || pending;
            T.preparedGraph = T.solverTopo;
            R = std::move(T);
        }
        R.installed = true;
        R.late = late;
        R.waitMs = wait;
    }

    // ------------------------------------------------------------------------------------------------ embedding

    // Neighbouring samples of a contact batch often share an element.
    // Only the range is common. Resolve split pieces and trilinear weights
    // afresh at every position. A hint never outlives the current read batch.
    struct PieceRange {
        using Iterator = std::vector<Piece>::const_iterator;
        std::int64_t gid = -1;
        std::pair<Iterator, Iterator> pieces;
    };

    // The piece holding rest point ``x`` (voxel ``vox``) and its corner weights, or piece -1.
    // The weights of a point of an element. Everything that reads or loads the field passes here: watched (``watch_reads``, a check,
    // no state), it counts what a cell with a section is asked for outside the sheet's own material, where its nodes mean nothing.
    void weigh(const Region& R, std::int64_t gid, const double t[3], double w[8]) const {
        hex8::corner_weights(t, w);
        if (!reads.on || R.s != 1) return;   // a section takes one cell per element
        const auto* section = scene->section(gid);
        if (!section) return;
        const double off = section->off(t);
        const std::lock_guard lock(reads.gate);
        ++reads.count;
        if (off <= 1e-6) return;
        ++reads.outside;
        if (off > reads.worst) { reads.worst = off; reads.cell = gid; }
    }

    Embedding embed(const Region& R, Vec3 rest, PieceRange* hint = nullptr) const {
        return embed_voxel(R, scene->to_voxel(rest), repeatRanges ? nullptr : hint);
    }

    // A point on an element face belongs to the element below it on that axis when the one above holds no piece.
    Embedding embed_voxel(const Region& R, Vec3 vox, PieceRange* hint = nullptr) const {
        Embedding out;
        const double q[3] = {(vox.x + .5) / R.s, (vox.y + .5) / R.s, (vox.z + .5) / R.s};
        std::int64_t base[3];
        double frac[3];
        for (int a = 0; a < 3; ++a) {
            if (!std::isfinite(q[a])) return out;
            base[a] = static_cast<std::int64_t>(std::floor(q[a]));
            frac[a] = q[a] - static_cast<double>(base[a]);
        }
        // Away from a face only option zero can succeed, whether or not
        // this point falls inside the current (usually much smaller) mesh.
        if (!faceSearch && frac[0] != 0. && frac[1] != 0. && frac[2] != 0.) {
            for (int a = 0; a < 3; ++a)
                if (base[a] < 0 || base[a] >= R.E[a]) return out;
            return embed_in(R, base, frac, hint);
        }
        for (int option = 0; option < 8; ++option) {
            std::int64_t e[3];
            double t[3];
            bool ok = true;
            for (int a = 0; a < 3 && ok; ++a) {
                const bool back = (option >> a) & 1;
                if (back && frac[a] != 0.) ok = false;
                e[a] = base[a] - (back ? 1 : 0);
                t[a] = back ? 1. : frac[a];
                ok = ok && e[a] >= 0 && e[a] < R.E[static_cast<std::size_t>(a)];
            }
            if (!ok) continue;
            out = embed_in(R, e, t, hint);
            if (out.piece >= 0) return out;
        }
        return out;
    }

    Embedding embed_in(const Region& R, const std::int64_t e[3], const double t[3], PieceRange* hint = nullptr) const {
        Embedding out;
        const auto gid = gid_of(R, e[0], e[1], e[2]);
        const auto range = hint && hint->gid == gid ? hint->pieces : element_pieces(R, gid);
        if (hint) *hint = {gid, range};
        if (range.first == range.second) return out;
        // The containing sample and the nearest retained sample necessarily choose
        // the same piece here, including in a cut element with a vacant query point.
        if (!searchSinglePiece && range.second - range.first == 1 && range.first->count > 0) {
            out.piece = static_cast<std::int32_t>(range.first - R.pieces.begin());
            weigh(R, gid, t, out.w);
            return out;
        }
        int x[3];
        for (int a = 0; a < 3; ++a) x[a] = std::min(R.m - 1, std::max(0, static_cast<int>(std::floor(t[a] * R.m))));
        const int at = local(R, x[0], x[1], x[2]);
        std::int32_t piece = -1;
        for (auto it = range.first; it != range.second && piece < 0; ++it)
            if (bit(it->bits, at)) piece = static_cast<std::int32_t>(it - R.pieces.begin());
        if (piece < 0) {   // nearest retained sample of the element (ties: lowest local index)
            double best = 1e300;
            for (auto it = range.first; it != range.second; ++it)
                for (int idx = 0; idx < R.m * R.m * R.m; ++idx) {
                    if (!bit(it->bits, idx)) continue;
                    const int zz = idx % R.m, yy = (idx / R.m) % R.m, xx = idx / (R.m * R.m);
                    const double d = double(xx - x[0]) * (xx - x[0]) + double(yy - x[1]) * (yy - x[1]) + double(zz - x[2]) * (zz - x[2]);
                    if (d < best) {
                        best = d;
                        piece = static_cast<std::int32_t>(it - R.pieces.begin());
                    }
                }
        }
        out.piece = piece;
        weigh(R, gid, t, out.w);
        return out;
    }

    Vec3 displacement(const Region& R, const Embedding& e) const {
        Vec3 d;
        if (e.piece < 0) return d;
        const auto& p = R.pieces[static_cast<std::size_t>(e.piece)];
        for (int c = 0; c < 8; ++c) {
            const auto n = static_cast<std::size_t>(p.nodes[static_cast<std::size_t>(c)]);
            d.x += e.w[c] * R.u[3 * n];
            d.y += e.w[c] * R.u[3 * n + 1];
            d.z += e.w[c] * R.u[3 * n + 2];
        }
        return d;
    }

    // Edits only remove material. No new cell or vertex key can appear between declarations. A vertex on a
    // shared boundary can, however, move to another element when its preferred element disappears.
    void embed_element(Region& R, std::int64_t gid, bool update) const {
        R.publishedBasis = false;
        const auto* soft = scene->soft();
        const auto& labels = scene->labels();
        const auto& sh = scene->shape();
        const auto pieces = by_gid(R.pieces, gid);
        const auto p = static_cast<std::size_t>(pieces.first - R.pieces.begin());
        const auto end = static_cast<std::size_t>(pieces.second - R.pieces.begin());
        const auto store = [&](auto& keys, auto& rows, auto key, Embedding emb) {
            if (emb.piece >= 0) emb.piece = R.pieces[emb.piece].slot;
            if (update) {
                const auto it = std::lower_bound(keys.begin(), keys.end(), key);
                if (it != keys.end() && *it == key) rows[it - keys.begin()] = emb;
            } else if (emb.piece >= 0) {
                keys.push_back(key);
                rows.push_back(emb);
            }
        };
        const auto e = eijk(R, gid);
        // Cells: the piece with most of the cell's samples (ties: the lower piece).
        for (int ci = 0; ci < R.s; ++ci)
            for (int cj = 0; cj < R.s; ++cj)
                for (int ck = 0; ck < R.s; ++ck) {
                    const std::int64_t i = e[0] * R.s + ci, j = e[1] * R.s + cj, k = e[2] * R.s + ck;
                    if (i >= sh[0] || j >= sh[1] || k >= sh[2]) continue;
                    const auto cell = cell_of(i, j, k);
                    if (R.slot[labels[static_cast<std::size_t>(cell)]] < 0) continue;
                    std::int32_t best = -1;
                    int most = 0;
                    for (std::size_t q = p; q < end; ++q) {
                        int count = 0;
                        for (int a = 0; a < 4; ++a)
                            for (int b = 0; b < 4; ++b)
                                for (int c = 0; c < 4; ++c)
                                    count += bit(R.pieces[q].bits, local(R, ci * 4 + a, cj * 4 + b, ck * 4 + c));
                        if (count > most) {
                            most = count;
                            best = static_cast<std::int32_t>(q);
                        }
                    }
                    if (best < 0 && !update) continue;
                    Embedding emb;
                    emb.piece = best;
                    double t[3] = {(ci + .5) / R.s, (cj + .5) / R.s, (ck + .5) / R.s};
                    if (const auto* section = scene->section(cell))   // a corner of the sheet moves otherwise than the cell's centre
                        for (int a = 0; a < 3; ++a) t[a] += section->middle[a] / R.s;
                    if (best >= 0) weigh(R, gid, t, emb.w);
                    store(R.defCell, R.defEmb, cell, emb);
                }
        if (soft) {
            const auto range = std::equal_range(R.pialByElement.begin(), R.pialByElement.end(),
                                                std::make_pair(gid, std::int32_t(-1)),
                                                [](const auto& a, const auto& b) { return a.first < b.first; });
            for (auto it = range.first; it != range.second; ++it) {
                const auto idx = static_cast<std::size_t>(it->second);
                const Vec3 vox{double(soft->pial.ijk[3 * idx]), double(soft->pial.ijk[3 * idx + 1]), double(soft->pial.ijk[3 * idx + 2])};
                // A vertex of the pia in a cell of the dura that lies beside the declared sheet is not the dura's to move.
                const auto* section = R.s == 1 ? scene->section(gid) : nullptr;
                const double t[3] = {vox.x + .5 - double(e[0]), vox.y + .5 - double(e[1]), vox.z + .5 - double(e[2])};
                const auto emb = section && section->off(t) > 1e-6 ? Embedding{} : embed_voxel(R, vox);
                store(R.pialIndex, R.pialEmb, it->second, emb);
            }
        }
    }

    Vec3 cached_displacement(const Region& R, Embedding e) const {
        if (e.piece >= 0) e.piece = R.pieceIndex[e.piece];
        return displacement(R, e);
    }

    void embeddings(Region& R) {
        if (R.embValid) return;
        R.publishedBasis = false;   // also a rebuild to an empty region
        R.pialIndex.clear();
        R.pialEmb.clear();
        R.defCell.clear();
        R.defEmb.clear();
        for (std::size_t p = 0; p < R.pieces.size(); ++p)
            if (p == 0 || R.pieces[p - 1].gid != R.pieces[p].gid) embed_element(R, R.pieces[p].gid, false);
        // Cells ascend by construction only within an element: sort (cell, embedding) pairs.
        std::vector<std::size_t> order(R.defCell.size());
        std::iota(order.begin(), order.end(), 0);
        std::sort(order.begin(), order.end(), [&](std::size_t a, std::size_t b) { return R.defCell[a] < R.defCell[b]; });
        std::vector<std::int64_t> cells(order.size());
        std::vector<Embedding> embs(order.size());
        for (std::size_t i = 0; i < order.size(); ++i) {
            cells[i] = R.defCell[order[i]];
            embs[i] = R.defEmb[order[i]];
        }
        R.defCell = std::move(cells);
        R.defEmb = std::move(embs);
        std::vector<std::size_t> porder(R.pialIndex.size());
        std::iota(porder.begin(), porder.end(), 0);
        std::sort(porder.begin(), porder.end(), [&](std::size_t a, std::size_t b) { return R.pialIndex[a] < R.pialIndex[b]; });
        std::vector<std::int32_t> pidx;
        std::vector<Embedding> pemb;
        for (std::size_t i = 0; i < porder.size(); ++i) {
            if (!pidx.empty() && pidx.back() == R.pialIndex[porder[i]]) continue;   // found through two elements
            pidx.push_back(R.pialIndex[porder[i]]);
            pemb.push_back(R.pialEmb[porder[i]]);
        }
        R.pialIndex = std::move(pidx);
        R.pialEmb = std::move(pemb);
        R.embValid = true;
    }

    // ---------------------------------------------------------------------------------------------------- step
