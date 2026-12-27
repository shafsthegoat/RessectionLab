// Far field 2: which tissue is solved in cells of twice the element's edge (soft_cells.hpp has the solve itself).
// Part of soft.cpp, not a standalone header: soft.cpp includes it once, inside struct Soft::Impl, so the family still compiles as one
// unit with the same code and inlining.

    static std::int64_t block_of(const Region& R, std::int64_t gid) {
        const auto e = eijk(R, gid);
        return gid_of(R, e[0] >> 1 << 1, e[1] >> 1 << 1, e[2] >> 1 << 1);
    }

    // The elements of one 2x2x2 block, by position; -1 past the lattice.
    static std::array<std::int64_t, 8> elements_of(const Region& R, std::int64_t block) {
        const auto e = eijk(R, block);
        std::array<std::int64_t, 8> out;
        for (int s = 0; s < 8; ++s) {
            const std::int64_t f[3] = {e[0] + hex8::CORNER[s][0], e[1] + hex8::CORNER[s][1], e[2] + hex8::CORNER[s][2]};
            out[static_cast<std::size_t>(s)] = f[0] < R.E[0] && f[1] < R.E[1] && f[2] < R.E[2] ? gid_of(R, f[0], f[1], f[2]) : -1;
        }
        return out;
    }

    Vec3 block_centre(const Region& R, std::int64_t block) const {
        const auto e = eijk(R, block);
        return scene->to_ras({(e[0] + 1.) * R.s - .5, (e[1] + 1.) * R.s - .5, (e[2] + 1.) * R.s - .5});
    }

    // The covered elements to solve in cells: whole blocks whose every point is more than ``FINE_MM`` from every tool, and
    // half an element more to become one. A block that is partly being led back stays fine.
    std::vector<std::int64_t> coarse_choice(Region& R, const std::vector<Capsule>& tools, const std::vector<Capsule>& ahead) const {
        std::vector<std::int64_t> blocks, out;
        for (auto gid : R.candidates) blocks.push_back(block_of(R, gid));
        std::sort(blocks.begin(), blocks.end());
        double radius = 0.;
        for (int c = 0; c < 8; ++c)
            radius = std::max(radius, norm(scene->to_ras(Vec3{double(hex8::CORNER[c][0]), double(hex8::CORNER[c][1]), double(hex8::CORNER[c][2])} * (2. * R.s)) -
                                           scene->to_ras(Vec3{1., 1., 1.} * R.s)));
        for (std::size_t i = 0; i < blocks.size();) {
            const auto block = blocks[i];
            std::size_t count = 0;
            for (; i < blocks.size() && blocks[i] == block; ++i) ++count;
            if (count < 8) continue;
            const Vec3 centre = block_centre(R, block);
            const bool was = std::binary_search(R.far.begin(), R.far.end(), block);
            const double clear = FINE_MM + radius + (was ? 0. : .5 * R.edgeMax);
            const auto near = [&](const Capsule& tool) { return distance(centre, tool) <= clear; };
            if (std::any_of(tools.begin(), tools.end(), near) || std::any_of(ahead.begin(), ahead.end(), near)) continue;
            const auto elements = elements_of(R, block);
            const auto* first = leaving_entry(R, elements[0]);
            if (!std::all_of(elements.begin(), elements.end(), [&](auto gid) {
                    const auto* entry = leaving_entry(R, gid);
                    return first ? entry && entry->age == first->age && entry->out == first->out : !entry;
                })) continue;
            out.insert(out.end(), elements.begin(), elements.end());
        }
        std::sort(out.begin(), out.end());
        return out;
    }

    // The cells of the present pieces: blocks of ``R.far`` that are still one uncut piece per element, whose eight pieces hold
    // the same node at each of their 27 places and have bulk moduli within a factor of two, in a component too large to be
    // solved as a free fragment.
    static void coarse_cells(Region& R) {
        R.cells.clear();
        R.cellOf.assign(R.pieces.size(), -1);
        std::vector<std::array<std::int32_t, 27>> places;
        for (auto gid : R.far) {
            if (block_of(R, gid) != gid) continue;
            const auto elements = elements_of(R, gid);
            std::array<std::int32_t, 8> cell;
            std::array<std::int32_t, 27> node;
            node.fill(-1);
            double lo = std::numeric_limits<double>::infinity(), hi = 0.;
            bool whole = true;
            for (std::size_t s = 0; whole && s < 8; ++s) {
                whole = elements[s] >= 0 && std::binary_search(R.far.begin(), R.far.end(), elements[s]);
                if (!whole) break;
                const auto [first, last] = by_gid(R.pieces, elements[s]);
                whole = last - first == 1;
                if (!whole) break;
                cell[s] = static_cast<std::int32_t>(first - R.pieces.begin());
                lo = std::min(lo, first->kappa);
                hi = std::max(hi, first->kappa);
                for (std::size_t a = 0; a < 8; ++a) {
                    auto& n = node[static_cast<std::size_t>(place(s, a))];
                    whole = whole && (n < 0 || n == first->nodes[a]);
                    n = first->nodes[a];
                }
            }
            if (!whole || hi > 2. * lo || R.compNodes[static_cast<std::size_t>(R.component[static_cast<std::size_t>(node[0])])].size() <= 64) continue;
            R.cells.push_back(cell);
            places.push_back(node);
        }
        while (untie(R, places)) {}
    }

    // The place of corner ``a`` of the block's element ``s``, 9 x + 3 y + z in elements.
    static int place(std::size_t s, std::size_t a) {
        int out = 0;
        for (int axis = 0; axis < 3; ++axis) out = 3 * out + hex8::CORNER[s][axis] + hex8::CORNER[a][axis];
        return out;
    }

    // A node inside a cell follows the cell's corners, so every other cell or piece that holds it must hold the same corners
    // beside it. Across a cut or a sulcus two nodes can share a corner's place: such a cell is given up. True when one was.
    static bool untie(Region& R, std::vector<std::array<std::int32_t, 27>>& places) {
        std::vector<std::int32_t> holder(R.nodeLattice.size(), -1);   // per node inside cells: the first cell that holds it
        std::vector<std::array<std::int64_t, 3>> origin;
        R.cellOf.assign(R.pieces.size(), -1);
        for (std::size_t c = 0; c < places.size(); ++c) {
            origin.push_back(eijk(R, R.pieces[static_cast<std::size_t>(R.cells[c][0])].gid));
            for (auto p : R.cells[c]) R.cellOf[static_cast<std::size_t>(p)] = static_cast<std::int32_t>(c);
            for (int k = 0; k < 27; ++k)
                if (k % 3 == 1 || k / 3 % 3 == 1 || k / 9 == 1)
                    if (auto& h = holder[static_cast<std::size_t>(places[c][static_cast<std::size_t>(k)])]; h < 0) h = static_cast<std::int32_t>(c);
        }
        // The node of cell ``c`` at corner ``d`` of the block of element ``e``.
        const auto corner_of = [&](std::int32_t c, const std::array<std::int64_t, 3>& e, int d) {
            int k = 0;
            for (std::size_t axis = 0; axis < 3; ++axis)
                k = 3 * k + static_cast<int>((e[axis] >> 1 << 1) + 2 * hex8::CORNER[d][axis] - origin[static_cast<std::size_t>(c)][axis]);
            return places[static_cast<std::size_t>(c)][static_cast<std::size_t>(k)];
        };
        std::vector<std::uint8_t> refused(places.size(), 0);
        bool any = false;
        for (std::size_t p = 0; p < R.pieces.size(); ++p) {
            const auto& nodes = R.pieces[p].nodes;
            const auto mine = R.cellOf[p];
            std::array<std::int32_t, 8> by;
            bool shared = false;
            for (std::size_t a = 0; a < 8; ++a) {
                by[a] = holder[static_cast<std::size_t>(nodes[a])];
                shared = shared || (by[a] >= 0 && by[a] != mine);
            }
            if (!shared) continue;
            const auto e = eijk(R, R.pieces[p].gid);
            const int s = static_cast<int>((e[0] & 1) * 4 + (e[1] & 1) * 2 + (e[2] & 1));
            for (int a = 0; a < 8; ++a) {
                const auto c = by[static_cast<std::size_t>(a)];
                if (c < 0 || c == mine) continue;
                // The solve puts corner ``a`` between the block's corners d that differ from s only on axes where a does.
                for (int d = 0; d < 8; ++d) {
                    if ((d ^ s) & ~(a ^ s)) continue;
                    const auto beside = by[static_cast<std::size_t>(d)];
                    const auto has = mine >= 0 ? corner_of(mine, e, d) : beside >= 0 ? corner_of(beside, e, d) : d == s ? nodes[static_cast<std::size_t>(d)] : -1;
                    if (has != corner_of(c, e, d)) any = refused[static_cast<std::size_t>(c)] = 1;
                }
            }
        }
        if (!any) return false;
        std::size_t kept = 0;
        for (std::size_t c = 0; c < places.size(); ++c) {
            if (refused[c]) continue;
            R.cells[kept] = R.cells[c];
            places[kept++] = places[c];
        }
        R.cells.resize(kept);
        places.resize(kept);
        return true;
    }

    static void forget_far(Region& R) {
        if (!R.far.empty()) R.solverTopo = false;
        R.far.clear();
    }
