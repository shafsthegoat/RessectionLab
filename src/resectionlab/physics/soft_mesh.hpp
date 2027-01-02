// Region mesh: material pieces, cover, topology edits and node numbering.
// Part of soft.cpp, not a standalone header: soft.cpp includes it once, inside struct Soft::Impl, so the family still compiles as one
// unit with the same code and inlining.

    static std::array<std::int64_t, 3> eijk(const Region& R, std::int64_t gid) {
        const std::int64_t c = gid % R.E[2], b = (gid / R.E[2]) % R.E[1], a = gid / (R.E[2] * R.E[1]);
        return {a, b, c};
    }
    static std::int64_t gid_of(const Region& R, std::int64_t a, std::int64_t b, std::int64_t c) {
        return (a * R.E[1] + b) * R.E[2] + c;
    }
    static std::int64_t node_id(const Region& R, std::int64_t a, std::int64_t b, std::int64_t c) {
        return (a * R.NL[1] + b) * R.NL[2] + c;
    }
    std::int64_t cell_of(std::int64_t i, std::int64_t j, std::int64_t k) const {
        const auto& sh = scene->shape();
        return (i * sh[1] + j) * sh[2] + k;
    }
    static int local(const Region& R, int x, int y, int z) { return (x * R.m + y) * R.m + z; }
    static bool bit(const std::vector<std::uint64_t>& bits, int index) {
        return (bits[static_cast<std::size_t>(index >> 6)] >> (index & 63)) & 1u;
    }
    static void set_bit(std::vector<std::uint64_t>& bits, int index) {
        bits[static_cast<std::size_t>(index >> 6)] |= std::uint64_t(1) << (index & 63);
    }

    Vec3 node_rest(const Region& R, std::int64_t lattice) const {
        const std::int64_t c = lattice % R.NL[2], b = (lattice / R.NL[2]) % R.NL[1], a = lattice / (R.NL[2] * R.NL[1]);
        return scene->to_ras({double(a * R.s) - .5, double(b * R.s) - .5, double(c * R.s) - .5});
    }

    // Retained region sub-samples of element ``gid`` from the grid (bits of local samples).
    std::vector<std::uint64_t> element_bits(const Region& R, const MaterialGrid& grid, std::int64_t gid) const {
        std::vector<std::uint64_t> bits(static_cast<std::size_t>(R.words), 0);
        const auto e = eijk(R, gid);
        const auto& sh = scene->shape();
        const auto& labels = scene->labels();
        for (int ci = 0; ci < R.s; ++ci)
            for (int cj = 0; cj < R.s; ++cj)
                for (int ck = 0; ck < R.s; ++ck) {
                    const std::int64_t i = e[0] * R.s + ci, j = e[1] * R.s + cj, k = e[2] * R.s + ck;
                    if (i >= sh[0] || j >= sh[1] || k >= sh[2]) continue;
                    const std::int64_t cell = cell_of(i, j, k);
                    if (R.slot[labels[static_cast<std::size_t>(cell)]] < 0) continue;
                    // A cell owned by a body (a parked flap, a fallen fragment) is not where the grid holds it.
                    if (grid.owner(cell)) continue;
                    const std::uint64_t mask = grid.mask(cell);
                    if (!mask) continue;
                    for (int sub = 0; sub < 64; ++sub)
                        if ((mask >> sub) & 1u) {
                            const int a = sub >> 4, b = (sub >> 2) & 3, c = sub & 3;
                            set_bit(bits, local(R, ci * 4 + a, cj * 4 + b, ck * 4 + c));
                        }
                }
        return bits;
    }

    // The cut links of the element's cells (grid.hpp), empty when none is.
    std::vector<std::uint64_t> parted_faces(const Region& R, const MaterialGrid& grid, std::int64_t gid) const {
        std::vector<std::uint64_t> faces;
        if (!grid.parted_cells()) return faces;
        const auto e = eijk(R, gid);
        const auto& sh = scene->shape();
        for (int c = 0; c < R.s * R.s * R.s; ++c) {
            const std::int64_t i = e[0] * R.s + c / (R.s * R.s), j = e[1] * R.s + c / R.s % R.s, k = e[2] * R.s + c % R.s;
            const auto cut = i < sh[0] && j < sh[1] && k < sh[2] ? grid.severed(cell_of(i, j, k)) : Links{};
            if (!(cut[0] | cut[1] | cut[2])) continue;
            if (faces.empty()) faces.assign(static_cast<std::size_t>(3 * R.s * R.s * R.s), 0);
            std::copy(cut.begin(), cut.end(), faces.begin() + 3 * c);
        }
        return faces;
    }
    // Whether the link of a local sample towards +axis is cut.
    static bool parted(const Region& R, const std::vector<std::uint64_t>& faces, const int x[3], int axis) {
        return !faces.empty() && (faces[static_cast<std::size_t>(3 * ((x[0] / 4 * R.s + x[1] / 4) * R.s + x[2] / 4) + axis)] >>
                                  (16 * (x[0] % 4) + 4 * (x[1] % 4) + x[2] % 4) & 1u);
    }

    // The source cell of a local sample of element ``e``.
    std::int64_t sample_cell(const Region& R, const std::array<std::int64_t, 3>& e, int x, int y, int z) const {
        return cell_of(e[0] * R.s + x / 4, e[1] * R.s + y / 4, e[2] * R.s + z / 4);
    }

    // Face-connected components of ``bits`` in anchor order.
    std::vector<Piece> split(const Region& R, std::int64_t gid, const std::vector<std::uint64_t>& bits,
                             const std::vector<std::uint64_t>& faces) const {
        std::vector<Piece> out;
        const int total = R.m * R.m * R.m;
        bool full = faces.empty();
        for (int w = 0; w < R.words; ++w)
            if (bits[static_cast<std::size_t>(w)] != ~std::uint64_t(0)) full = false;
        if (full) {
            Piece p;
            p.gid = gid;
            p.anchor = 0;
            p.bits = bits;
            out.push_back(std::move(p));
            return out;
        }
        std::vector<std::uint64_t> seen(static_cast<std::size_t>(R.words), 0);
        std::vector<int> stack;
        for (int start = 0; start < total; ++start) {
            if (!bit(bits, start) || bit(seen, start)) continue;
            Piece p;
            p.gid = gid;
            p.anchor = start;
            p.bits.assign(static_cast<std::size_t>(R.words), 0);
            p.parted = faces;
            stack.assign(1, start);
            set_bit(seen, start);
            while (!stack.empty()) {
                const int at = stack.back();
                stack.pop_back();
                set_bit(p.bits, at);
                const int z = at % R.m, y = (at / R.m) % R.m, x = at / (R.m * R.m);
                const int nb[6][3] = {{x - 1, y, z}, {x + 1, y, z}, {x, y - 1, z}, {x, y + 1, z}, {x, y, z - 1}, {x, y, z + 1}};
                for (int f = 0; f < 6; ++f) {
                    const auto& n = nb[f];
                    if (n[0] < 0 || n[1] < 0 || n[2] < 0 || n[0] >= R.m || n[1] >= R.m || n[2] >= R.m) continue;
                    const int here[3] = {x, y, z};
                    if (parted(R, faces, f % 2 ? here : n, f / 2)) continue;
                    const int idx = local(R, n[0], n[1], n[2]);
                    if (bit(bits, idx) && !bit(seen, idx)) {
                        set_bit(seen, idx);
                        stack.push_back(idx);
                    }
                }
            }
            out.push_back(std::move(p));
        }
        return out;
    }

    // Count, label statistics, stiffness fraction and moduli of a piece (from its bits and the scene labels).
    void measure(const Region& R, Piece& p) const {
        const auto e = eijk(R, p.gid);
        const auto& labels = scene->labels();
        std::vector<std::int64_t> per_slot(R.in->labels.size(), 0);
        std::vector<double> area[3];
        for (auto& a : area) a.assign(static_cast<std::size_t>(R.m), 0.);
        p.count = 0;
        for (int x = 0; x < R.m; ++x)
            for (int y = 0; y < R.m; ++y)
                for (int z = 0; z < R.m; ++z) {
                    if (!bit(p.bits, local(R, x, y, z))) continue;
                    ++p.count;
                    area[0][static_cast<std::size_t>(x)] += 1.;
                    area[1][static_cast<std::size_t>(y)] += 1.;
                    area[2][static_cast<std::size_t>(z)] += 1.;
                    const auto label = labels[static_cast<std::size_t>(sample_cell(R, e, x, y, z))];
                    if (R.slot[label] < 0) invalid("a piece sample outside the region's labels");
                    per_slot[static_cast<std::size_t>(R.slot[label])] += 1;
                }
        p.labels.clear();
        double mu_sum = 0.;
        for (std::size_t s = 0; s < per_slot.size(); ++s)
            if (per_slot[s]) {
                p.labels.push_back({static_cast<std::int32_t>(s), per_slot[s]});
                mu_sum += R.muFull[s] * static_cast<double>(per_slot[s]);
            }
        const double mm = static_cast<double>(R.m) * R.m;
        double stiffness = 1.;
        for (int axis = 0; axis < 3; ++axis) {
            double spans = 0., inverse = 0.;
            for (int k = 0; k < R.m; ++k) {
                const double fraction = area[axis][static_cast<std::size_t>(k)] / mm;
                if (fraction > 0.) {
                    spans += 1.;
                    inverse += 1. / fraction;
                }
            }
            const double value = spans / R.m * spans / inverse;
            stiffness = std::min(stiffness, value);
        }
        p.section.reset();
        if (!scene->sections().empty()) {
            const auto cell = sample_cell(R, e, 0, 0, 0);
            if (const auto* section = scene->section(cell); section && R.slot[labels[cell]] >= 0) {
                p.section = std::make_shared<const hex8::Reference>(
                    hex8::section_reference(R.ref, *section, p.bits.front(), R.in->poissonRatio));
                stiffness = 1.;  // the integral already includes the retained fraction
            }
        }
        p.stiffness = stiffness;
        p.mu = (p.count ? mu_sum / static_cast<double>(p.count) : 0.) * stiffness;
        if (R.in->ogden()) {
            // One effective exponent per piece, volume average on mixed-label elements.
            p.alpha = 0.;
            for (const auto& l : p.labels) p.alpha += R.in->ogdenAlpha[l.slot] * l.count;
            p.alpha /= p.count;
        }
        p.kappa = hex8::lame_to_bulk(p.mu, R.in->poissonRatio);
        mass(R, p);
    }

    void mass(const Region& R, Piece& p) const {
        double rho = 0.;
        for (const auto& lc : p.labels) rho += R.density[static_cast<std::size_t>(lc.slot)] * static_cast<double>(lc.count);
        const double samples = static_cast<double>(R.m) * R.m * R.m;
        p.massKg = rho / samples * R.ref.volume * 1e-9;   // (kg/m^3) x mm^3 x retained fraction
        // Buoyancy: the body force of an immersed piece is its weight less the weight of the fluid it displaces.
        const double fluid = R.submerged ? R.immersed * R.in->immersionDensityKgPerM3 * static_cast<double>(p.count) : 0.;
        p.weightKg = (rho - fluid) / samples * R.ref.volume * 1e-9;
        if (p.section) {
            const double fraction = scene->section(p.gid)->count(p.bits.front()) / p.count;
            p.massKg *= fraction;
            p.weightKg *= fraction;
        }
    }

    // Whether a sample of ``a`` on its face layer (axis, high side) faces a retained sample of ``b`` on its low side
    // through a whole face (``faces`` of a's element).
    bool linked(const Region& R, const std::vector<std::uint64_t>& a, const std::vector<std::uint64_t>& b, int axis,
                const std::vector<std::uint64_t>& faces) const {
        for (int i = 0; i < R.m; ++i)
            for (int j = 0; j < R.m; ++j) {
                int ca[3], cb[3];
                const int o1 = axis == 0 ? 1 : 0, o2 = axis == 2 ? 1 : 2;
                ca[axis] = R.m - 1; cb[axis] = 0;
                ca[o1] = cb[o1] = i; ca[o2] = cb[o2] = j;
                if (bit(a, local(R, ca[0], ca[1], ca[2])) && bit(b, local(R, cb[0], cb[1], cb[2])) &&
                    !parted(R, faces, ca, axis)) return true;
            }
        return false;
    }

    // --------------------------------------------------------------------------------------------- active set

    void label_bits(Region& R) const {
        if (!R.labelBits.empty()) return;
        const auto total = R.E[0] * R.E[1] * R.E[2];
        R.labelBits.assign(static_cast<std::size_t>(total / 64 + 1), 0);
        const auto& sh = scene->shape();
        const auto& labels = scene->labels();
        for (std::int64_t i = 0; i < sh[0]; ++i)
            for (std::int64_t j = 0; j < sh[1]; ++j)
                for (std::int64_t k = 0; k < sh[2]; ++k)
                    if (R.slot[labels[static_cast<std::size_t>(cell_of(i, j, k))]] >= 0) {
                        const auto gid = gid_of(R, i / R.s, j / R.s, k / R.s);
                        R.labelBits[static_cast<std::size_t>(gid >> 6)] |= std::uint64_t(1) << (gid & 63);
                    }
    }
    static bool labelled(const Region& R, std::int64_t gid) {
        return R.labelBits[static_cast<std::size_t>(gid >> 6)] >> (gid & 63) & 1u;
    }

    // The element ids along k are contiguous. A thin sheet can occupy
    // just a few positions in a long tool window. Clip the first and last
    // words before visiting set bits, still in increasing element order.
    template <class F>
    void cover_row(const Region& R, std::int64_t i, std::int64_t j, std::int64_t first, std::int64_t end,
                   bool labelledOnly, F visit) const {
        const auto base = gid_of(R, i, j, 0);
        if (coverCells || !labelledOnly) {
            for (auto k = first; k < end; ++k)
                if (!labelledOnly || labelled(R, base + k)) visit(k, base + k);
            return;
        }
        for (auto gid = base + first; gid < base + end; gid += 64 - (gid & 63)) {
            auto mask = R.labelBits[static_cast<std::size_t>(gid >> 6)] >> (gid & 63);
            const auto left = base + end - gid;
            if (left < 64) mask &= (std::uint64_t(1) << left) - 1;
            for (; mask; mask &= mask - 1) {
                const auto id = gid + __builtin_ctzll(mask);
                visit(id - base, id);
            }
        }
    }

    void candidates_of(Region& R, bool labelledOnly = false) const {
        R.candidates.clear();
        if (!R.declared) return;
        // Element centres inside the RAS box: scan the voxel bounding box of the box's corners.
        double lo[3] = {1e300, 1e300, 1e300}, hi[3] = {-1e300, -1e300, -1e300};
        for (int c = 0; c < 8; ++c) {
            const Vec3 p{R.centre.x + (c & 4 ? R.half.x : -R.half.x), R.centre.y + (c & 2 ? R.half.y : -R.half.y),
                         R.centre.z + (c & 1 ? R.half.z : -R.half.z)};
            const Vec3 v = scene->to_voxel(p);
            const double q[3] = {(v.x + .5) / R.s, (v.y + .5) / R.s, (v.z + .5) / R.s};
            for (int a = 0; a < 3; ++a) {
                lo[a] = std::min(lo[a], q[a]);
                hi[a] = std::max(hi[a], q[a]);
            }
        }
        std::int64_t from[3], to[3];
        for (int a = 0; a < 3; ++a) {
            from[a] = std::max<std::int64_t>(0, static_cast<std::int64_t>(std::floor(lo[a])) - 1);
            to[a] = std::min<std::int64_t>(R.E[a] - 1, static_cast<std::int64_t>(std::floor(hi[a])) + 1);
        }
        for (std::int64_t a = from[0]; a <= to[0]; ++a)
            for (std::int64_t b = from[1]; b <= to[1]; ++b)
                cover_row(R, a, b, from[2], to[2] + 1, labelledOnly, [&](auto c, auto gid) {
                    const Vec3 centre = scene->to_ras({(a + .5) * R.s - .5, (b + .5) * R.s - .5, (c + .5) * R.s - .5});
                    if (std::fabs(centre.x - R.centre.x) <= R.half.x && std::fabs(centre.y - R.centre.y) <= R.half.y &&
                        std::fabs(centre.z - R.centre.z) <= R.half.z)
                        R.candidates.push_back(gid);
                });
    }

    Vec3 element_centre(const Region& R, std::int64_t gid) const {
        const auto e = eijk(R, gid);
        return scene->to_ras({(e[0] + .5) * R.s - .5, (e[1] + .5) * R.s - .5, (e[2] + .5) * R.s - .5});
    }

    static double distance(Vec3 x, const Capsule& tool) {
        const auto d = tool.b - tool.a;
        const double dd = physics::dot(d, d);
        const double t = dd > 0. ? std::clamp(physics::dot(x - tool.a, d) / dd, 0., 1.) : 0.;
        return norm(x - tool.a - d * t) - tool.radius;
    }

    template<class Pieces>
    static auto by_gid(Pieces& pieces, std::int64_t gid) {
        return std::equal_range(pieces.begin(), pieces.end(), gid, [](const auto& a, const auto& b) {
            if constexpr (std::is_same_v<std::decay_t<decltype(a)>, Piece>) return a.gid < b;
            else return a < b.gid;
        });
    }

    // The vectors are sorted by element, then anchor. Index half-open groups
    // on every new sequence (install, journal merge, prepare and restore).
    // In-place edits preserve the number and order of pieces in each group.
    // Interpolation and strain sampling use this index. Insertions need the lower bound
    // even for an absent element and still uses by_gid.
    void index_pieces(Region& R) const {
        R.groupByElement.clear();
        R.pieceGroups.clear();
        if (searchElements || R.pieces.size() < 16) return;
        for (std::size_t i = 0; i < R.pieces.size();) {
            const auto gid = R.pieces[i].gid;
            const auto first = i++;
            while (i < R.pieces.size() && R.pieces[i].gid == gid) ++i;
            R.groupByElement.set(gid, static_cast<int>(R.pieceGroups.size()));
            R.pieceGroups.emplace_back(first, i);
        }
    }

    static auto element_pieces(const Region& R, std::int64_t gid) {
        if (R.pieceGroups.empty()) return by_gid(R.pieces, gid);
        const auto row = R.groupByElement.get(gid);
        if (row < 0) return std::make_pair(R.pieces.end(), R.pieces.end());
        const auto [first, end] = R.pieceGroups[row];
        return std::make_pair(R.pieces.begin() + first, R.pieces.begin() + end);
    }

    // Failure 7 for every region but the scalp. The course of a scalp incision depends on the order in which its contact
    // rows are found (the off-plan incision checks), and nothing there needs the change.
    static bool keeps_state(const Region& R, const SoftParameters& params) {
        return params.failureRevision >= 7 && R.in->name != "scalp";
    }

    // Where tools press on the region or hold it (last tick's acting rows, rest frame).
    static std::vector<Vec3> load_points(const Region& R) {
        std::vector<Vec3> points;
        for (const auto& row : R.contacts) if (row.active) points.push_back(row.rest);
        for (const auto& [id, hold] : R.holds) points.push_back(hold.rest);
        return points;
    }

    // Whether a node of the element stands more than ``mm`` from the scan.
    static bool displaced(const Region& R, std::int64_t gid, double mm) {
        const auto range = by_gid(R.pieces, gid);
        return std::any_of(range.first, range.second, [&](const Piece& piece) {
            return std::any_of(std::begin(piece.nodes), std::end(piece.nodes), [&](auto n) {
                const double* u = &R.u[3 * static_cast<std::size_t>(n)];
                if (R.under.size() == R.u.size()) {   // the field carries the rest
                    const double* f = &R.under[3 * static_cast<std::size_t>(n)];
                    return norm(Vec3{u[0] - f[0], u[1] - f[1], u[2] - f[2]}) > mm;
                }
                return norm(Vec3{u[0], u[1], u[2]}) > mm;
            });
        });
    }

    // The thin joints left by cuts in and round one element (its samples and four more on every side). The two sides of a cut are
    // what is left one or two samples back from all that cuts have cleared; each keeps the samples nearest to it, and the faces
    // where two of them meet are the neck. A side that ends within the box is a crumb and bears nothing. One bit a sample: a row
    // runs along the third axis.
    std::vector<Region::SlantNeck> slant_necks(const Region& R, const MaterialGrid& grid, std::int64_t gid) const {
        constexpr int AROUND = 4;
        const int W = R.m + 2 * AROUND;
        using Rows = std::vector<std::uint32_t>;
        const auto e = eijk(R, gid);
        const auto& sh = scene->shape();
        const std::int64_t origin[3] = {e[0] * R.s - 1, e[1] * R.s - 1, e[2] * R.s - 1};
        const auto cell_at = [&](int i, int j, int k) -> std::int64_t {
            const std::int64_t c[3] = {origin[0] + i, origin[1] + j, origin[2] + k};
            for (int a = 0; a < 3; ++a) if (c[a] < 0 || c[a] >= sh[a]) return -1;
            const auto cell = cell_of(c[0], c[1], c[2]);
            return R.slot[scene->labels()[static_cast<std::size_t>(cell)]] >= 0 ? cell : -1;
        };
        Rows left(static_cast<std::size_t>(W * W), 0), cleared = left;
        bool any = false;
        for (int i = 0; i < W / 4; ++i) for (int j = 0; j < W / 4; ++j) for (int k = 0; k < W / 4; ++k) {
            const auto cell = cell_at(i, j, k);
            if (cell < 0) continue;
            const auto rest = grid.rest_mask(cell), now = grid.owner(cell) ? 0 : grid.mask(cell);
            any = any || now != rest;
            for (int a = 0; a < 4; ++a) for (int b = 0; b < 4; ++b) {
                const auto row = static_cast<std::size_t>((4 * i + a) * W + 4 * j + b);
                left[row] |= static_cast<std::uint32_t>(now >> (16 * a + 4 * b) & 15u) << (4 * k);
                cleared[row] |= static_cast<std::uint32_t>((rest & ~now) >> (16 * a + 4 * b) & 15u) << (4 * k);
            }
        }
        std::vector<Region::SlantNeck> out;
        if (!any) return out;
        const auto grown = [&](const Rows& x) {
            Rows y(x.size());
            for (int i = 0; i < W; ++i) for (int j = 0; j < W; ++j) {
                const auto n = static_cast<std::size_t>(i * W + j), w = static_cast<std::size_t>(W);
                y[n] = x[n] | x[n] << 1 | x[n] >> 1 | (i ? x[n - w] : 0u) | (i + 1 < W ? x[n + w] : 0u) | (j ? x[n - 1] : 0u) |
                       (j + 1 < W ? x[n + 1] : 0u);
            }
            return y;
        };
        Rows core = left, gone = cleared;
        for (int back = 0; back < 2 && out.empty(); ++back) {
            gone = grown(gone);
            for (std::size_t n = 0; n < core.size(); ++n) core[n] &= ~gone[n];
            std::vector<Rows> sides;
            Rows open = core;
            for (std::size_t n = 0; n < open.size(); ++n) while (open[n]) {
                Rows side(open.size(), 0);
                side[n] = open[n] & (~open[n] + 1u);
                for (bool more = true; more;) {
                    auto next = grown(side);
                    more = false;
                    for (std::size_t r = 0; r < next.size(); ++r) {
                        next[r] &= core[r];
                        more = more || next[r] != side[r];
                    }
                    side = std::move(next);
                }
                for (std::size_t r = 0; r < open.size(); ++r) open[r] &= ~side[r];
                bool leaves = false;
                for (int i = 0; i < W && !leaves; ++i) for (int j = 0; j < W; ++j) {
                    const auto row = side[static_cast<std::size_t>(i * W + j)];
                    leaves = leaves || (row && (i == 0 || j == 0 || i == W - 1 || j == W - 1)) || (row & (1u | 1u << (W - 1)));
                }
                if (leaves) sides.push_back(std::move(side));
            }
            if (sides.size() < 2) continue;
            Rows taken(core.size(), 0);
            for (const auto& side : sides) for (std::size_t r = 0; r < taken.size(); ++r) taken[r] |= side[r];
            for (bool more = true; more;) {
                more = false;
                std::vector<Rows> next;
                for (const auto& side : sides) next.push_back(grown(side));
                for (std::size_t q = 0; q < sides.size(); ++q) for (std::size_t r = 0; r < taken.size(); ++r) {
                    const auto fresh = next[q][r] & left[r] & ~taken[r];
                    sides[q][r] |= fresh;
                    taken[r] |= fresh;
                    more = more || fresh;
                }
            }
            for (std::size_t p = 0; p < sides.size(); ++p) for (std::size_t q = p + 1; q < sides.size(); ++q) {
                const auto &A = sides[p], &B = sides[q];
                Region::SlantNeck neck;
                double n[3] = {};
                bool here = false;
                std::set<std::array<int, 3>> low, high;
                const auto meet = [&](int i, int j, std::uint32_t bits, int axis, bool forward) {
                    for (; bits; bits &= bits - 1) {
                        int k = 0;
                        while (!(bits >> k & 1u)) ++k;
                        const std::array<int, 3> x{i, j, k};
                        auto y = x;
                        ++y[static_cast<std::size_t>(axis)];
                        (forward ? low : high).insert(x);
                        (forward ? high : low).insert(y);
                        ++neck.faces;
                        n[axis] += forward ? 1. : -1.;
                        here = here || std::all_of(x.begin(), x.end(), [&](int v) { return v >= AROUND && v < AROUND + R.m; });
                    }
                };
                for (int i = 0; i < W; ++i) for (int j = 0; j < W; ++j) {
                    const auto r = static_cast<std::size_t>(i * W + j), w = static_cast<std::size_t>(W);
                    meet(i, j, A[r] & B[r] >> 1, 2, true);
                    meet(i, j, B[r] & A[r] >> 1, 2, false);
                    if (j + 1 < W) { meet(i, j, A[r] & B[r + 1], 1, true); meet(i, j, B[r] & A[r + 1], 1, false); }
                    if (i + 1 < W) { meet(i, j, A[r] & B[r + w], 0, true); meet(i, j, B[r] & A[r + w], 0, false); }
                }
                const Vec3 across = n[0] * R.normal[0] + n[1] * R.normal[1] + n[2] * R.normal[2];
                const double size = norm(across);
                if (!here || !(size > 0.)) continue;
                neck.across = (1. / size) * across;
                neck.section = R.m * R.m * (std::fabs(n[0]) + std::fabs(n[1]) + std::fabs(n[2])) / size;
                std::set<std::int64_t> touched;
                for (const auto* side : {&low, &high}) for (const auto& x : *side) {
                    std::int64_t f[3];
                    bool inside = true;
                    for (int a = 0; a < 3; ++a) {
                        f[a] = e[a] + (x[static_cast<std::size_t>(a)] < AROUND ? -1 : x[static_cast<std::size_t>(a)] >= AROUND + R.m ? 1 : 0);
                        inside = inside && f[a] >= 0 && f[a] < R.E[a];
                    }
                    if (inside) touched.insert(gid_of(R, f[0], f[1], f[2]));
                }
                neck.elements.assign(touched.begin(), touched.end());
                if (4 * neck.faces > neck.section * static_cast<double>(neck.elements.size())) continue;   // no thread
                for (const auto& x : low.size() <= high.size() ? low : high)
                    neck.samples.emplace_back(cell_at(x[0] / 4, x[1] / 4, x[2] / 4), 16 * (x[0] % 4) + 4 * (x[1] % 4) + x[2] % 4);
                out.push_back(std::move(neck));
            }
        }
        return out;
    }

    // HELD TISSUE (soft.hpp ``follow_held``): what a grip or a stay has drawn off its place, as far as it is joined to the
    // hold, and HELD_RING elements beyond it, so that a layer comes away ahead of the pull and none of it is dropped. Beyond
    // them the far-field springs stand for the layer. Drawn off is a hundredth of the greatest displacement, from 0.005 mm (a
    // stiff strip under a small pull has to come free of those springs) to LOADED_BY_MM (counted from 0.03 mm, a scalp flap
    // drew in the tissue 40 mm behind its hinge, 3,100 of 6,500 elements). An element once drawn off counts as such down to half
    // of that: at a single threshold those at the edge left the solve, gave way for it and came back, every nine ticks.
    static constexpr int HELD_RING = 2;
    static std::int64_t element_at(const Region& R, const Scene& scene, Vec3 rest) {
        const Vec3 v = scene.to_voxel(rest);
        const std::int64_t e[3] = {static_cast<std::int64_t>(std::floor((v.x + .5) / R.s)), static_cast<std::int64_t>(std::floor((v.y + .5) / R.s)),
                                   static_cast<std::int64_t>(std::floor((v.z + .5) / R.s))};
        for (int a = 0; a < 3; ++a) if (e[a] < 0 || e[a] >= R.E[a]) return -1;
        return gid_of(R, e[0], e[1], e[2]);
    }
    void include_held(Region& R) const {
        const auto were = std::move(R.drawn);
        R.drawn.clear();
        if (!followHeld || R.holds.empty()) return;
        R.heldOut = true;
        std::map<std::int64_t, int> beyond;   // element -> steps past displaced tissue
        std::vector<std::int64_t> queue;
        const double drawn = std::clamp(.01 * peak_displacement(R.u), .005, LOADED_BY_MM);
        const auto visit = [&](std::int64_t gid, int steps) {
            if (steps > HELD_RING || !labelled(R, gid)) return;
            if (R.topoValid && displaced(R, gid, std::binary_search(were.begin(), were.end(), gid) ? .5 * drawn : drawn)) steps = 0;
            const auto [it, fresh] = beyond.emplace(gid, steps);
            if (!fresh && it->second <= steps) return;
            it->second = steps;
            queue.push_back(gid);
        };
        for (const auto& [id, hold] : R.holds) if (const auto gid = element_at(R, *scene, hold.rest); gid >= 0) visit(gid, HELD_RING);
        while (!queue.empty()) {
            const auto gid = queue.back();
            queue.pop_back();
            const int steps = beyond.at(gid);
            const auto e = eijk(R, gid);
            for (int a = 0; a < 3; ++a) for (int d : {-1, 1}) {
                auto f = e;
                f[a] += d;
                if (f[a] >= 0 && f[a] < R.E[a]) visit(gid_of(R, f[0], f[1], f[2]), steps + 1);
            }
        }
        for (const auto& [gid, steps] : beyond) {
            R.candidates.push_back(gid);
            if (!steps) R.drawn.push_back(gid);
        }
    }

    static Leaving* leaving_entry(Region& R, std::int64_t gid) {
        const auto it = std::lower_bound(R.leaving.begin(), R.leaving.end(), gid, [](const Leaving& a, std::int64_t b) { return a.gid < b; });
        return it != R.leaving.end() && it->gid == gid ? &*it : nullptr;
    }

    // One tick of the elements that left the cover: one a tool came back to is let go in a quarter second, before the tool can reach it.
    static void age_leaving(Region& R) {
        for (auto& entry : R.leaving) {
            entry.age = entry.out ? std::min(entry.age + 1, LEAVE) : entry.age - 8;
            if (!entry.out) continue;
            // Its creep fades with its stiffness: tissue that is covered again starts from the scan, as if dropped.
            const auto range = by_gid(R.pieces, entry.gid);
            for (auto it = range.first; it != range.second; ++it)
                for (auto& z : it->z) z *= double(LEAVE - entry.age) / (LEAVE - entry.age + 1);
        }
        const auto done = [&](const Leaving& entry) {
            const auto range = by_gid(R.pieces, entry.gid);
            return range.first == range.second || (!entry.out && entry.age <= 0);
        };
        R.leaving.erase(std::remove_if(R.leaving.begin(), R.leaving.end(), done), R.leaving.end());
    }

    static bool all_left(const Region& R) {
        return std::all_of(R.leaving.begin(), R.leaving.end(), [](const Leaving& entry) { return entry.out && entry.age == LEAVE; });
    }

    // How the step leads them back, from the first tick (nothing) to the last (as if they had been dropped). ``softer``
    // scales each piece's stiffness to nothing. ``spring`` (N/mm per node) grows on a node that no other element holds to
    // a hundred times an element's stiffness, towards the scan, and on a shared node to the far field's support.
    void lead_back(const Region& R, std::vector<double>& softer, std::vector<double>& spring) const {
        const auto entry_of = [&](std::int64_t gid) { return leaving_entry(const_cast<Region&>(R), gid); };
        std::vector<std::int32_t> age(R.nodeLattice.size(), LEAVE);
        std::vector<double> mu(R.nodeLattice.size(), 0.);
        softer.assign(R.pieces.size(), 1.);
        spring.assign(R.nodeLattice.size(), 0.);
        for (std::size_t p = 0; p < R.pieces.size(); ++p) {
            const auto& piece = R.pieces[p];
            const auto* entry = entry_of(piece.gid);
            if (entry) softer[p] = std::max(1e-6, std::pow(1. - double(entry->age) / LEAVE, 3));
            for (auto n : piece.nodes) {
                age[static_cast<std::size_t>(n)] = std::min(age[static_cast<std::size_t>(n)], entry ? entry->age : 0);
                mu[static_cast<std::size_t>(n)] = std::max(mu[static_cast<std::size_t>(n)], piece.mu);
            }
            if (entry) continue;
            const auto e = eijk(R, piece.gid);
            for (int a = 0; a < 3; ++a)
                for (int side : {0, 1}) {
                    auto f = e;
                    f[a] += side ? 1 : -1;
                    if (f[a] < 0 || f[a] >= R.E[a]) continue;
                    const auto* beside = entry_of(gid_of(R, f[0], f[1], f[2]));
                    if (!beside) continue;
                    for (int c = 0; c < 8; ++c) if (hex8::CORNER[c][a] == side) {
                        const auto n = static_cast<std::size_t>(piece.nodes[static_cast<std::size_t>(c)]);
                        spring[n] += double(beside->age) / LEAVE * R.in->robinCoefficient * piece.mu * R.area[a] / 4. / support_distance(R, n);
                    }
                }
        }
        for (std::size_t n = 0; n < age.size(); ++n)
            if (age[n] > 0) spring[n] = 1e-3 * mu[n] * R.edgeMax * std::expm1(std::log(1e5) * age[n] / LEAVE);
    }

    // Conservative centre test: the farthest corner encloses the whole element, including on a sheared grid.
    void cover(Region& R, const MaterialGrid& grid, const std::vector<Capsule>& tools,
               const std::vector<Capsule>& ahead, const std::vector<std::int64_t>& old, bool keepRecovering) const {
        for (auto& entry : R.leaving) entry.out = false;
        R.heldOut = false;
        // S5: elements holding none of the region's labels are left out from the start (the emptiness filter below
        // removed them anyway), so a thin layer (the dura's one-cell elements) costs its own elements, not its windows.
        label_bits(R);
        candidates_of(R, true);
        const auto& inv = scene->inverse();
        double radius = 0.;
        for (int i : {-1, 1})
            for (int j : {-1, 1})
                for (int k : {-1, 1})
                    radius = std::max(radius, norm(scene->to_ras(Vec3{.5*i, .5*j, .5*k} * R.s) - scene->to_ras({})));
        const auto include = [&](const Capsule& tool) {
            const Vec3 a = scene->to_voxel(tool.a), b = scene->to_voxel(tool.b);
            const double x[] = {a.x, a.y, a.z}, y[] = {b.x, b.y, b.z};
            std::int64_t lo[3], hi[3];
            for (int axis = 0; axis < 3; ++axis) {
                const auto* v = inv.data() + 4 * axis;
                const double pad = (tool.radius + margin + radius) * norm(Vec3{v[0], v[1], v[2]});
                lo[axis] = std::max(0., std::floor((std::min(x[axis], y[axis]) + .5 - pad) / R.s));
                hi[axis] = std::min(double(R.E[axis]), std::ceil((std::max(x[axis], y[axis]) + .5 + pad) / R.s));
            }
            for (auto i = lo[0]; i < hi[0]; ++i)
                for (auto j = lo[1]; j < hi[1]; ++j)
                    cover_row(R, i, j, lo[2], hi[2], true, [&](auto k, auto gid) {
                        const auto p = scene->to_ras({(i + .5) * R.s - .5, (j + .5) * R.s - .5, (k + .5) * R.s - .5});
                        if (distance(p, tool) <= margin + radius) R.candidates.push_back(gid);
                    });
        };
        // S5: the tools' elements are marked in a window of the element lattice (box and tool ranges), each tested once
        // and emitted in gid order, instead of pushed per tool and sorted: the same sorted, unique candidates.
        {
            std::int64_t wlo[3], whi[3];   // half-open window
            for (int a = 0; a < 3; ++a) {
                wlo[a] = R.E[a];
                whi[a] = 0;
            }
            for (auto gid : R.candidates) {
                const auto e = eijk(R, gid);
                for (int a = 0; a < 3; ++a) {
                    wlo[a] = std::min(wlo[a], e[a]);
                    whi[a] = std::max(whi[a], e[a] + 1);
                }
            }
            std::vector<std::array<std::int64_t, 6>> ranges;
            for (const auto& tool : tools) {
                const Vec3 a = scene->to_voxel(tool.a), b = scene->to_voxel(tool.b);
                const double x[] = {a.x, a.y, a.z}, y[] = {b.x, b.y, b.z};
                std::array<std::int64_t, 6> rg{};
                for (int axis = 0; axis < 3; ++axis) {
                    const auto* v = inv.data() + 4 * axis;
                    const double pad = (tool.radius + margin + radius) * norm(Vec3{v[0], v[1], v[2]});
                    rg[axis] = static_cast<std::int64_t>(std::max(0., std::floor((std::min(x[axis], y[axis]) + .5 - pad) / R.s)));
                    rg[3 + axis] = static_cast<std::int64_t>(std::min(double(R.E[axis]), std::ceil((std::max(x[axis], y[axis]) + .5 + pad) / R.s)));
                    if (rg[3 + axis] > rg[axis]) {
                        wlo[axis] = std::min(wlo[axis], rg[axis]);
                        whi[axis] = std::max(whi[axis], rg[3 + axis]);
                    }
                }
                ranges.push_back(rg);
            }
            if (wlo[0] < whi[0] && wlo[1] < whi[1] && wlo[2] < whi[2]) {
                const std::int64_t W[3] = {whi[0] - wlo[0], whi[1] - wlo[1], whi[2] - wlo[2]};
                // Label masks and windows can both be sparse on a thin
                // sheet. Store one bit per element, or one byte and a
                // full row walk for the reference implementation.
                const auto gather = [&](auto zero) {
                    using Word = decltype(zero);
                    constexpr int width = std::is_same_v<Word, std::uint64_t> ? 64 : 1;
                    const auto stride = (W[2] + width - 1) / width;
                    std::vector<Word> marks(static_cast<std::size_t>(W[0] * W[1] * stride), zero);
                    const auto row = [&](std::int64_t i, std::int64_t j) {
                        return marks.data() + ((i - wlo[0]) * W[1] + j - wlo[1]) * stride;
                    };
                    for (auto gid : R.candidates) {
                        const auto e = eijk(R, gid);
                        const auto k = e[2] - wlo[2];
                        row(e[0], e[1])[k / width] |= Word(1) << (k % width);
                    }
                    for (std::size_t t = 0; t < tools.size(); ++t) {
                        const auto& rg = ranges[t];
                        for (auto i = rg[0]; i < rg[3]; ++i)
                            for (auto j = rg[1]; j < rg[4]; ++j) {
                                auto* marked = row(i, j);
                                cover_row(R, i, j, rg[2], rg[5], true, [&](auto k, auto gid) {
                                    const auto z = k - wlo[2];
                                    auto& word = marked[z / width];
                                    const auto bit = Word(1) << (z % width);
                                    if (word & bit) return;
                                    const auto p = width == 1 ? element_centre(R, gid) :
                                        scene->to_ras({(i + .5) * R.s - .5, (j + .5) * R.s - .5, (k + .5) * R.s - .5});
                                    if (distance(p, tools[t]) <= margin + radius) word |= bit;
                                });
                            }
                    }
                    R.candidates.clear();
                    for (auto i = wlo[0]; i < whi[0]; ++i)
                        for (auto j = wlo[1]; j < whi[1]; ++j) {
                            const auto* marked = row(i, j);
                            const auto base = gid_of(R, i, j, wlo[2]);
                            for (std::int64_t q = 0; q < stride; ++q) {
                                if constexpr (width == 1) {
                                    if (marked[q]) R.candidates.push_back(base + q);
                                } else {
                                    for (auto m = marked[q]; m; m &= m - 1)
                                        R.candidates.push_back(base + q * width + __builtin_ctzll(m));
                                }
                            }
                        }
                };
                if (coverCells) gather(std::uint8_t{});
                else gather(std::uint64_t{});
            }
        }
        auto& ids = R.candidates;
        const auto& shape = scene->shape();
        if (R.emptyRevision != grid.revision()) {
            const auto since = grid.changes_since(R.emptyRevision);
            if (since.overflow) R.emptyCache.clear();
            else
                for (auto cell : since.cells) {
                    const auto ijk = grid.index(cell);
                    R.emptyCache.erase(gid_of(R, ijk[0] / R.s, ijk[1] / R.s, ijk[2] / R.s));
                }
            R.emptyRevision = grid.revision();
        }
        const auto empty_scan = [&](std::int64_t gid) {
            const auto e = eijk(R, gid);
            for (auto i = e[0]*R.s; i < std::min(shape[0], (e[0]+1)*R.s); ++i)
                for (auto j = e[1]*R.s; j < std::min(shape[1], (e[1]+1)*R.s); ++j)
                    for (auto k = e[2]*R.s; k < std::min(shape[2], (e[2]+1)*R.s); ++k) {
                        const auto cell = cell_of(i, j, k);
                        // S5: as the pieces are sampled (a cell owned by a body is not where the grid holds it). An
                        // element of owned cells alone has no piece, and the install drops it from the candidates; the
                        // cover proposed it again every decision (a moved scalp or dura flap: a re-declare every four ticks).
                        if (R.slot[scene->labels()[cell]] >= 0 && grid.mask(cell) && !grid.owner(cell)) return false;
                    }
            return true;
        };
        const auto empty = [&](std::int64_t gid) {
            const auto it = R.emptyCache.find(gid);
            if (it != R.emptyCache.end()) return it->second;
            const bool value = empty_scan(gid);
            R.emptyCache.emplace(gid, value);
            return value;
        };
        const auto compact = [&] {
            std::sort(ids.begin(), ids.end());
            ids.erase(std::unique(ids.begin(), ids.end()), ids.end());
            ids.erase(std::remove_if(ids.begin(), ids.end(), empty), ids.end());
        };
        include_held(R);
        // Held elements can overlap the sorted union of the box and tool windows.
        if (coverCells || R.heldOut) compact();
        else ids.erase(std::remove_if(ids.begin(), ids.end(), empty), ids.end());
        if (ids == old && ids.size() <= static_cast<std::size_t>(maxElements)) return;
        // Hysteresis: keep old elements within one more edge of the shafts or support box.
        // Refill ahead only on a change, so the prediction itself does not chase the tool.
        std::vector<std::int64_t> trailing;
        std::set_difference(old.begin(), old.end(), ids.begin(), ids.end(), std::back_inserter(trailing));
        const auto covered = [&](std::int64_t gid) {
            const auto x = element_centre(R, gid);
            const auto d = x - R.centre;
            return (std::fabs(d.x) <= R.half.x + R.edgeMax && std::fabs(d.y) <= R.half.y + R.edgeMax &&
                    std::fabs(d.z) <= R.half.z + R.edgeMax) ||
                   std::any_of(tools.begin(), tools.end(), [&](const auto& tool) {
                       return distance(x, tool) <= margin + radius + R.edgeMax;
                   });
        };
        // Failure 7: an element that leaves the cover displaced stays until ``age_leaving`` and the step have led it back.
        // Elements that are back leave together, about once a second. Dropped at once they went to rest in one tick. Near
        // a tool that presses or holds, displaced tissue stays as it is: dropping it changed the load the tool feels.
        const auto displaced = [&](std::int64_t gid, double mm) { return Impl::displaced(R, gid, mm); };
        const auto points = load_points(R);
        const auto loaded = [&](std::int64_t gid) {
            const auto x = element_centre(R, gid);
            return std::any_of(points.begin(), points.end(), [&](Vec3 p) { return norm(x - p) <= LOADED_MM; });
        };
        const bool collect = tick % COLLECT <= LEAD;
        std::vector<Leaving> added;
        const auto initial = ids.size();
        for (auto gid : trailing) {
            if (covered(gid)) {
                ids.push_back(gid);
                continue;
            }
            if (followHeld && !keepRecovering && R.topoValid && displaced(gid, R.holds.empty() ? RECOVERED_MM : LOADED_BY_MM)) {
                R.heldOut = true;   // let go, it springs back in the solve and leaves once it is there
                ids.push_back(gid);
                continue;
            }
            auto* entry = leaving_entry(R, gid);
            const bool shown = keepRecovering && R.topoValid && displaced(gid, RECOVERED_MM);
            if (shown && displaced(gid, LOADED_BY_MM) && loaded(gid)) R.heldOut = true;   // the state of loaded tissue is the load's, not the cover's
            else if (entry) {
                entry->out = true;
                if (entry->age >= LEAVE && collect && !shown) continue;
            } else if (shown) added.push_back({gid, 0, true});
            else continue;
            ids.push_back(gid);
        }
        const auto keep_entries = [&] {
            if (added.empty()) return;
            R.leaving.insert(R.leaving.end(), added.begin(), added.end());
            std::sort(R.leaving.begin(), R.leaving.end(), [](const Leaving& a, const Leaving& b) { return a.gid < b.gid; });
        };
        if (!trailing.empty()) {
            if (coverCells) compact();
            else {
                // Trailing ids were taken from the sorted set difference,
                // so only the appended suffix needs the empty-element filter.
                ids.erase(std::remove_if(ids.begin() + initial, ids.end(), empty), ids.end());
                std::inplace_merge(ids.begin(), ids.begin() + initial, ids.end());
            }
            if (ids == old && ids.size() <= static_cast<std::size_t>(maxElements)) return keep_entries();
        }
        if (!ahead.empty()) {
            for (const auto& tool : ahead) include(tool);
            compact();
        }
        // An element that comes in beside displaced tissue takes its part over from the far field the same way, backwards.
        if (keepRecovering && R.topoValid)
            for (auto gid : ids) {
                if (std::binary_search(old.begin(), old.end(), gid) || leaving_entry(R, gid)) continue;
                const auto e = eijk(R, gid);
                bool beside = false;
                for (int k = 0; k < 27 && !beside; ++k) {
                    const std::array<std::int64_t, 3> f{e[0] + k % 3 - 1, e[1] + k / 3 % 3 - 1, e[2] + k / 9 - 1};
                    beside = f[0] >= 0 && f[1] >= 0 && f[2] >= 0 && f[0] < R.E[0] && f[1] < R.E[1] && f[2] < R.E[2] &&
                             displaced(gid_of(R, f[0], f[1], f[2]), RECOVERED_MM);
                }
                if (beside) added.push_back({gid, LEAVE, false});
            }
        keep_entries();
        if (ids.size() <= static_cast<std::size_t>(maxElements)) return;
        R.dropped = static_cast<std::int64_t>(ids.size()) - maxElements;
        std::vector<std::pair<double, std::int64_t>> ranked;
        for (auto gid : ids) {
            double nearest = std::numeric_limits<double>::infinity();
            const auto x = element_centre(R, gid);
            for (const auto& tool : tools) nearest = std::min(nearest, distance(x, tool));
            ranked.emplace_back(nearest, gid);
        }
        std::nth_element(ranked.begin(), ranked.begin() + maxElements, ranked.end());
        ids.resize(maxElements);
        for (std::size_t i = 0; i < ids.size(); ++i) ids[i] = ranked[i].second;
        std::sort(ids.begin(), ids.end());
    }

    // Bring a region's topology up to date with the grid; true when material changed.
    bool sync_region(Region& R, const MaterialGrid& grid) {
        if (!R.fullCheck && R.topoValid) {
            if (grid.revision() == R.syncedRevision) return false;
            // An execution budget lowered below the current size still needs the full admission check.
            if (!fullRebuild && R.elements <= maxElements) {
                const auto since = grid.changes_since(R.syncedRevision);
                if (!since.overflow) {
                    if (traceContacts) ++R.trace.edits;
                    const bool changed = edit(R, grid, since.cells);
                    if (changed) {
                        R.schedule.invalidate(R.discarded);
                        R.restKept = false;
                    }
                    R.syncedRevision = grid.revision();
                    return changed;
                }
            }
        }
        // Releasing supports leaves the canonical piece sequence intact when neither the
        // grid nor the cover changed. Rebuild the same node terms and solver invalidations.
        if (!R.peelCover.empty()) {
            const bool same = R.syncedRevision == grid.revision() && R.peelCover == R.candidates &&
                              R.coupleLabel.empty() && !R.restoredAt;
            R.peelCover.clear();
            if (same) {
                R.fullCheck = false;
                derive(R, grid, true);
                return false;
            }
        }
        // Reference path, initial declaration, changed box or density, restore or journal overflow.
        const double scan = traceContacts ? now_ms() : 0.;
        const auto restoredAt = std::exchange(R.restoredAt, std::nullopt);
        R.syncedRevision = grid.revision();
        R.fullCheck = false;
        std::vector<Piece> next;
        for (auto gid : R.candidates) {
            auto parts = split(R, gid, element_bits(R, grid, gid), parted_faces(R, grid, gid));
            for (auto& p : parts) next.push_back(std::move(p));
        }
        if (traceContacts) {
            ++R.trace.full;
            R.trace.scanMs += now_ms()-scan;
        }
        // Unchanged topology: the same (gid, anchor, bits) sequence.
        bool same = next.size() == R.pieces.size();
        for (std::size_t p = 0; same && p < next.size(); ++p)
            same = next[p].gid == R.pieces[p].gid && next[p].anchor == R.pieces[p].anchor && next[p].bits == R.pieces[p].bits &&
                   next[p].parted == R.pieces[p].parted;
        if (same) {
            derive(R, grid);
            // Removing bone can release support without removing a single
            // soft piece. Preserve edit()'s bedEdited test on the first scan.
            if (restoredAt && *restoredAt != grid.revision() && !fullRebuild) {
                const auto since = grid.changes_since(*restoredAt);
                if (!since.overflow && edit(R, grid, since.cells)) {
                    R.schedule.invalidate(R.discarded);
                    R.restKept = false;
                    return true;
                }
            }
            return false;
        }
        std::int64_t elements = 0;
        for (std::size_t p = 0; p < next.size(); ++p)
            if (!p || next[p].gid != next[p - 1].gid) ++elements;
        if (elements > maxElements + static_cast<std::int64_t>(R.pins.size()))
            invalid("region " + R.in->name + ": " + std::to_string(elements) + " active elements exceed the budget");
        R.schedule.invalidate(R.discarded);
        R.restKept = false;
        install(R, grid, std::move(next));
        return true;
    }

    std::int64_t maxElements = 8000;
    bool followHeld = false;
    // A held layer (failure revision 10: any elastic one) rests once its tissue as a whole stands still: the root mean square travel by mass is below HELD_STILL_MM in
    // this tick and over the last three. A chip of a few samples in a crease of a flap goes on changing the corner of the bed it
    // bears on for ever, and kept two thousand elements awake.
    static bool held_still(const Region& R) {
        const auto rms = [&](const std::vector<double>& a, const std::vector<double>& b) {
            double sum = 0., mass = 0.;
            for (std::size_t i = 0; i < a.size(); ++i) {
                sum += R.nodeMassKg[i / 3] * (a[i] - b[i]) * (a[i] - b[i]);
                mass += R.nodeMassKg[i / 3] / 3.;
            }
            return mass > 0. ? std::sqrt(sum / mass) : 0.;
        };
        const auto& h = R.history;
        return h.size() >= 4 && h[3].size() == h[0].size() && h[1].size() == h[0].size() && R.nodeMassKg.size() * 3 == h[0].size() &&
               rms(h[0], h[1]) <= HELD_STILL_MM && rms(h[0], h[3]) <= HELD_STILL_MM;
    }
    // An elastic layer that a hold keeps off its place.
    bool held_layer(const Region& R) const { return followHeld && !R.holds.empty() && R.ratios.empty() && !R.in->ogden(); }
    // Which rows a layer bears on retained material with. By default the nearest retained sub-sample gives a row its
    // normal, so a point that slides a fraction of a sub-sample turns its own support. A held layer bears on the
    // separating face of its partner instead, and keeps the partner while the two are equally near (the rows of sheet
    // revision 2, without that revision's bending modes).
    bool faces(const Region& R) const { return R.sheet || held_layer(R); }
    static void write_faces(Writer& w, const Region& R) {
        w.u64(R.pairs.size());
        for (const auto& [sample,face] : R.pairs) {
            w.i64(sample); w.i64(face.target); w.u32(face.side); w.boolean(face.active);
        }
    }
    void read_faces(Reader& r, Region& R) const {
        const auto end = std::int64_t(scene->labels().size())*GRID_SAMPLES;
        for (auto n = r.count(21); n; --n) {
            const auto sample = r.i64();
            Region::Face face{r.i64(),r.u32(),r.boolean()};
            if (sample < 0 || sample >= end || face.target < 0 || face.target >= end ||
                face.side >= 6 || !R.pairs.emplace(sample,face).second)
                throw std::invalid_argument("PHYSICS_ARCHIVE_INVALID: sheet contact");
        }
    }
    bool anatomyRings = false, serialAnatomy = false, serialRegions = false;
    bool sizeLanes = false, sizeOrder = false, coverCells = false, serialFollow = false;
    bool restoreScanOnly = false;
    bool fullRebuild = false, fullRounds = false, powerBounds = false, singleGramSchmidt = false, wakeRows = false, unrelaxedSettle = false;
    bool auditResidual = false;
    bool searchSinglePiece = false, repeatRanges = false, searchElements = false;
    bool copyPoints = false, faceSearch = false;
    mutable struct { bool on = false; std::int64_t count = 0, outside = 0, cell = -1; double worst = 0.; std::mutex gate; } reads;
    bool serialCoarseProducts = false;
    bool scalarKernels = false;
    bool serialRanks = false, serialGaps = false;
    bool fullContactAssembly = false;
    bool columnSolve = false;
    bool singleBlocks = false, allComponents = false, denseProjection = false;
    bool separatePasses = false, separateHistory = false;
    // Solver revision 2 without one of its parts (RESECTIONLAB_REFERENCE_PATHS=soft-solver2-exact-rounds: no deciding
    // rounds; soft-solver2-double-cycle: the V-cycle in double precision), to measure each part alone.
    bool exactRounds2 = false, doubleCycle2 = false;
    bool rowsAct = true;   // S5: rest under acting rows (RESECTIONLAB_REFERENCE_PATHS=soft-unheld-rest: S4's rule)
    // Destroyed (and all preparation tasks joined) before the scene, flags or regions.
    std::unique_ptr<Pool> pool = std::make_unique<Pool>(4);
    // Regions solved at the same time (soft.cpp): the largest on up to four threads, the others in turn on two.
    std::unique_ptr<Pool> launch = std::make_unique<Pool>(1), large = std::make_unique<Pool>(1), small = std::make_unique<Pool>(1);
    // The region tasks initially have exclusive pools. Once either task
    // has finished all its regions, the survivor can use the full pool
    // from its next synchronous operation. Never move a running job.
    std::atomic<bool> oneLaneDone{false};
    Pool& lane(const Region& R) const {
        if (R.isField && R.lane) return *R.lane;
        if (!R.lane || (R.lane->workers() < pool->workers() && oneLaneDone.load(std::memory_order_acquire)))
            return *pool;
        return *R.lane;
    }
    double sigmaMin = 0.;   // the smallest singular value of the voxel-to-RAS map (mm per voxel)
    using OpenFaces = std::set<std::pair<std::int64_t,std::int64_t>>;
    OpenFaces released;  // (dura cell, brain cell), permanently open in model 20
    static constexpr double OPENING_MM = .35;  // ASSUMED 1 mm * 0.35 (low-rate bovine normal failure strain)
    double coupleKn = 0., coupleKt = 0.;   // S16: coupling stiffness per area (N/mm^3) while revision 2 is declared

    // Slots belong to the resident topology, never the archive or floating point reductions. Clearing material
    // cannot join two old pieces or two old nodes. The first surviving child inherits its parent's slot.
    struct Slots {
        std::vector<std::uint8_t> used;
        std::size_t next = 0;
        explicit Slots(std::size_t n) : used(n) {}
        int inherit(int slot) {
            if (slot < 0 || used[slot]) return -1;
            used[slot] = 1;
            return slot;
        }
        int allocate() {
            while (next < used.size() && used[next]) ++next;
            return static_cast<int>(next++);
        }
    };

    // The only edges that can change have an edited endpoint. Store positive-face links once, by stable slot.
    std::vector<std::pair<int, std::int32_t>> face_links(const Region& R, const std::vector<Piece>& pieces,
                                                        const Piece& p) const {
        std::vector<std::pair<int, std::int32_t>> links;
        const auto e = eijk(R, p.gid);
        for (int axis = 0; axis < 3; ++axis) {
            auto n = e;
            if (++n[axis] >= R.E[axis]) continue;
            const auto range = by_gid(pieces, gid_of(R, n[0], n[1], n[2]));
            for (auto it = range.first; it != range.second; ++it)
                if (linked(R, p.bits, it->bits, axis, p.parted)) links.emplace_back(axis, it->slot);
        }
        return links;
    }

    bool edit(Region& R, const MaterialGrid& grid, const std::vector<std::int64_t>& cells,
              std::vector<std::int64_t> dirty = {}) {
        const bool fringe = !dirty.empty();
        std::vector<std::int64_t> around;
        for (auto cell : cells) {
            auto e = grid.index(cell);
            for (auto& x : e) x /= R.s;
            const auto gid = gid_of(R, e[0], e[1], e[2]);
            dirty.push_back(gid);
        }
        for (auto gid : dirty) {
            const auto e = eijk(R, gid);
            around.push_back(gid);
            for (int a = 0; a < 3; ++a)
                for (int d : {-1, 1}) {
                    auto n = e;
                    n[a] += d;
                    if (n[a] >= 0 && n[a] < R.E[a]) around.push_back(gid_of(R, n[0], n[1], n[2]));
                }
        }
        for (auto* ids : {&dirty, &around}) {
            std::sort(ids->begin(), ids->end());
            ids->erase(std::unique(ids->begin(), ids->end()), ids->end());
        }
        // Most cuts change weights but leave the graph intact. Replace those pieces in place; merge only
        // when the canonical sequence of parents changes (including a change of order between siblings).
        struct Replacement {
            std::size_t first, end;
            std::vector<Piece> parts;
        };
        std::vector<Replacement> replacements;
        std::vector<std::int64_t> changed;
        for (auto gid : dirty) {
            const auto range = by_gid(R.pieces, gid);
            const bool entering = range.first == range.second;
            if (entering && !fringe) continue;
            std::vector<Piece> parts;
            if (!fringe || std::binary_search(R.candidates.begin(), R.candidates.end(), gid))
                parts = split(R, gid, element_bits(R, grid, gid), parted_faces(R, grid, gid));
            const auto first = static_cast<std::size_t>(range.first - R.pieces.begin());
            const auto end = static_cast<std::size_t>(range.second - R.pieces.begin());
            bool same = parts.size() == end - first, ordered = same;
            for (std::size_t j = 0; j < parts.size(); ++j) {
                auto& p = parts[j];
                if (entering) {
                    measure(R, p);
                    p.nodes.fill(-1);
                    p.z.assign(R.in->memorySize(), 0.);
                    continue;
                }
                auto parent = std::find_if(range.first, range.second, [&](const Piece& old) { return bit(old.bits, p.anchor); });
                if (parent == range.second) invalid("new material in edit journal");
                ordered = ordered && parent == range.first + j;
                same = same && ordered && parent->bits == p.bits && parent->parted == p.parted;
                p.nodes = parent->nodes;
                p.z = parent->z;
                p.slot = parent->slot;
                measure(R, p);
            }
            if (same) continue;
            changed.push_back(gid);
            if (ordered) {
                for (std::size_t j = 0; j < parts.size(); ++j) {
                    parts[j].links = std::move(R.pieces[first + j].links);
                    R.pieces[first + j] = std::move(parts[j]);
                }
            } else {
                replacements.push_back({first, end, std::move(parts)});
            }
        }
        bool graph = !replacements.empty();
        if (graph) {
            std::vector<Piece> next;
            next.reserve(R.pieces.size());
            std::size_t old = 0;
            for (auto& change : replacements) {
                while (old < change.first) next.push_back(std::move(R.pieces[old++]));
                for (auto& p : change.parts) next.push_back(std::move(p));
                old = change.end;
            }
            while (old < R.pieces.size()) next.push_back(std::move(R.pieces[old++]));
            R.pieces = std::move(next);
            index_pieces(R);
            Slots slots(R.pieceIndex.size());
            for (auto& p : R.pieces) p.slot = slots.inherit(p.slot);
            for (auto& p : R.pieces)
                if (p.slot < 0) p.slot = slots.allocate();
            R.pieceIndex.assign(std::max(slots.next, slots.used.size()), -1);
            for (std::size_t i = 0; i < R.pieces.size(); ++i) R.pieceIndex[R.pieces[i].slot] = static_cast<int>(i);
        }
        std::vector<std::int32_t> affected;
        for (auto gid : around) {
            const auto range = by_gid(R.pieces, gid);
            for (auto it = range.first; it != range.second; ++it) {
                auto& p = *it;
                auto links = face_links(R, R.pieces, p);
                if (links != p.links) graph = true;
                p.links = std::move(links);
                support_faces(R, grid, p);
                affected.insert(affected.end(), p.nodes.begin(), p.nodes.end());
            }
        }
        if (graph) {
            renumber(R);
            components(R);
            R.solverTopo = false;
        } else if (!affected.empty()) {
            std::sort(affected.begin(), affected.end());
            affected.erase(std::unique(affected.begin(), affected.end()), affected.end());
            for (auto n : affected) sum_support(R, n);
            static_components(R);
        }
        if (fringe) R.embValid = false;  // new publication keys may be needed
        if (R.embValid)
            for (auto gid : changed) embed_element(R, gid, true);
        // Removal on the substrate side alone can eliminate the last bond. Reconsider support
        // even if this layer retained every one of its pieces.
        const bool bedEdited = R.in->peelRevision == 2 && !affected.empty() &&
            std::any_of(cells.begin(), cells.end(), [&](auto cell) { return R.tied[grid.label(cell)]; });
        return !changed.empty() || bedEdited;
    }

    // The compact solve and the v2 archive use the same canonical permutation. Only a graph change needs a
    // gather. Each new corner still names its old node here, including every child of a split piece.
    void renumber(Region& R) {
        R.publishedBasis = false;
        std::vector<std::array<std::int32_t, 8>> old;
        old.reserve(R.pieces.size());
        for (const auto& p : R.pieces) old.push_back(p.nodes);
        number_nodes(R, R.pieces, &R.nodeLattice, &R.nodeRep, nullptr, true);
        Slots slots(R.incident.size());
        // A newly admitted piece can be first at a shared node. Inherit from the first retained
        // corner in canonical order, as install() does, and initialise genuinely new nodes at rest.
        std::vector<std::int32_t> source(R.nodeRep.size(), -1), nodeSlot;
        for (std::size_t p = 0; p < R.pieces.size(); ++p)
            for (int c = 0; c < 8; ++c) {
                auto& n = source[R.pieces[p].nodes[c]];
                if (n < 0) n = old[p][c];
            }
        for (auto n : source) nodeSlot.push_back(slots.inherit(n < 0 ? -1 : R.nodeSlot[n]));
        for (auto& slot : nodeSlot)
            if (slot < 0) slot = slots.allocate();
        R.nodeSlot = std::move(nodeSlot);
        const auto gather_nodes = [&](std::vector<double>& x) {
            std::vector<double> y(3 * source.size());
            for (std::size_t n = 0; n < source.size(); ++n)
                if (source[n] >= 0) std::copy_n(&x[3 * source[n]], 3, &y[3 * n]);
            x.swap(y);
        };
        gather_nodes(R.u);
        gather_nodes(R.v);
        for (auto& h : R.history) gather_nodes(h);
        node_terms(R);
    }

    // Replace the pieces, carrying u, v and the Prony memories by parent piece (the old piece that held the anchor).
    void install(Region& R, const MaterialGrid& grid, std::vector<Piece> next) {
        const auto memorySize = R.in->memorySize();
        std::vector<std::int32_t> parent(next.size(), -1);
        for (std::size_t p = 0; p < next.size(); ++p) {
            const auto range = by_gid(R.pieces, next[p].gid);
            for (auto it = range.first; it != range.second; ++it)
                if (bit(it->bits, next[p].anchor)) {
                    parent[p] = static_cast<std::int32_t>(it - R.pieces.begin());
                    break;
                }
        }
        for (std::size_t p = 0; p < next.size(); ++p) {
            if (!next[p].count) measure(R, next[p]);
            if (parent[p] >= 0) next[p].z = R.pieces[static_cast<std::size_t>(parent[p])].z;
            if (next[p].z.size() != memorySize) next[p].z.assign(memorySize, 0.);
        }
        std::vector<std::int64_t> lattice, rep;
        std::vector<std::vector<std::int32_t>> members;
        number_nodes(R, next, &lattice, &rep, &members);
        std::vector<int> source;
        if (R.extendField && !R.u.empty()) source.assign(lattice.size(), -1);
        std::vector<double> u(lattice.size() * 3, 0.), v(lattice.size() * 3, 0.);
        std::vector<std::vector<double>> history(R.history.size(), std::vector<double>(lattice.size() * 3, 0.));
        for (std::size_t n = 0; n < members.size(); ++n)
            for (auto slot : members[n]) {
                const auto pp = parent[static_cast<std::size_t>(slot / 8)];
                if (pp < 0) continue;
                const auto old = R.pieces[static_cast<std::size_t>(pp)].nodes[static_cast<std::size_t>(slot % 8)];
                if (!source.empty()) source[n] = old;
                for (int i = 0; i < 3; ++i) {
                    u[3 * n + i] = R.u[3 * static_cast<std::size_t>(old) + i];
                    v[3 * n + i] = R.v[3 * static_cast<std::size_t>(old) + i];
                    for (std::size_t k = 0; k < history.size(); ++k)
                        history[k][3 * n + i] = R.history[k][3 * static_cast<std::size_t>(old) + i];
                }
                break;
            }
        R.pieces = std::move(next);
        index_pieces(R);
        R.nodeLattice = std::move(lattice);
        R.nodeRep = std::move(rep);
        R.u = std::move(u);
        R.v = std::move(v);
        R.history = std::move(history);
        if (std::find(source.begin(), source.end(), -1) != source.end()) extend_field(R, source);
        derive(R, grid);
    }

    // Nodes of a piece list: union of corner slots across linked faces; canonical order (lattice id, lowest slot).
    void number_nodes(const Region& R, std::vector<Piece>& pieces, std::vector<std::int64_t>* lattice,
                      std::vector<std::int64_t>* rep, std::vector<std::vector<std::int32_t>>* members, bool cached = false) const {
        const std::size_t slots = pieces.size() * 8;
        std::vector<std::int32_t> up(slots);
        std::iota(up.begin(), up.end(), 0);
        const auto find = [&](std::int32_t x) {
            while (up[static_cast<std::size_t>(x)] != x) {
                up[static_cast<std::size_t>(x)] = up[static_cast<std::size_t>(up[static_cast<std::size_t>(x)])];
                x = up[static_cast<std::size_t>(x)];
            }
            return x;
        };
        const auto unite = [&](std::int32_t a, std::int32_t b) {
            a = find(a);
            b = find(b);
            if (a == b) return;
            if (a < b) up[static_cast<std::size_t>(b)] = a;
            else up[static_cast<std::size_t>(a)] = b;
        };
        if (!cached)
            for (std::size_t i = 0; i < pieces.size(); ++i) pieces[i].slot = static_cast<int>(i);
        for (std::size_t p = 0; p < pieces.size(); ++p) {
            if (!cached) pieces[p].links = face_links(R, pieces, pieces[p]);
            for (auto [axis, slot] : pieces[p].links) {
                const auto q = cached ? R.pieceIndex[slot] : slot;
                for (int c = 0; c < 8; ++c)
                    if (hex8::CORNER[c][axis]) unite(static_cast<int>(8 * p + c), 8 * q + c - (4 >> axis));
            }
        }
        // Nodes: distinct roots, ordered by (lattice id, root).
        std::vector<std::pair<std::int64_t, std::int32_t>> keys;
        std::vector<std::int32_t> root(slots);
        for (std::size_t s = 0; s < slots; ++s) {
            root[s] = find(static_cast<std::int32_t>(s));
            if (root[s] == static_cast<std::int32_t>(s)) {
                const auto e = eijk(R, pieces[s / 8].gid);
                const int c = static_cast<int>(s % 8);
                keys.emplace_back(node_id(R, e[0] + hex8::CORNER[c][0], e[1] + hex8::CORNER[c][1], e[2] + hex8::CORNER[c][2]),
                                  static_cast<std::int32_t>(s));
            }
        }
        std::sort(keys.begin(), keys.end());
        std::vector<std::int32_t> index_of(slots, -1);
        lattice->resize(keys.size());
        rep->resize(keys.size());
        if (members) members->assign(keys.size(), {});
        for (std::size_t n = 0; n < keys.size(); ++n) {
            (*lattice)[n] = keys[n].first;
            (*rep)[n] = keys[n].second;
            index_of[static_cast<std::size_t>(keys[n].second)] = static_cast<std::int32_t>(n);
        }
        for (std::size_t s = 0; s < slots; ++s) {
            const auto n = index_of[static_cast<std::size_t>(root[s])];
            pieces[s / 8].nodes[s % 8] = n;
            if (members) (*members)[static_cast<std::size_t>(n)].push_back(static_cast<std::int32_t>(s));
        }
    }
