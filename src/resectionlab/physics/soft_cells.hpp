// Far field 2 in the linear solve: 2x2x2 blocks of pieces that move as one element of twice the edge (a "cell").
// Part of soft_solver.cpp, not a standalone header: soft_solver.cpp includes it once, before Solver::Impl.
//
// UNKNOWNS. A cell keeps the nodes at its eight corners. Its other nodes, on its edges and faces and in its middle, are
// TIED: they follow the trilinear field of the corners. A piece outside the cells with a tied corner takes the corners
// of its own 2x2x2 block in their place, so every solved piece has eight nodes and no gap opens at the border.
//
// OPERATOR. With u = C U + w, w what the tied nodes hold besides the field of their corners (it stays as it is), the
// solve is C^T A C U = C^T (b - A w): the equilibrium of the same pieces against the same loads, for the displacements
// that the cells allow. The pieces of a cell share one rotation (the caller's) and one mean dilatation. With eight
// separate ones a nearly incompressible cell would lock.
#pragma once

struct Cells {
    struct Tie {
        std::int32_t node, cell;
        std::array<double, 8> w;                    // of the cell's corners
    };
    struct Merged {                                 // a solved piece with an explicit matrix
        std::int32_t solved, cell, piece, shape;    // one of ``cell`` and ``piece``, the other -1; its unrotated matrix
        std::array<double, 64> W;                   // a piece's corners from the solved piece's, as in ``project``
    };
    struct Shape { Mat24 shear, bulk; };            // for unit moduli
    bool on = false;
    std::vector<std::array<std::int32_t, 8>> cells;     // pieces, by position in the block
    std::vector<std::array<std::int32_t, 8>> corners;   // per cell: unknowns
    std::vector<std::array<std::int32_t, 8>> pieces;    // the region's
    std::vector<std::int32_t> at, node;                 // per node: its unknown or -1; per unknown: its node
    std::vector<std::int32_t> tieOf;                    // per node: its tie or -1
    std::vector<Tie> ties;                              // cell after cell, from ``firstTie``
    std::vector<std::size_t> firstTie;
    std::vector<Merged> merged;
    std::vector<Shape> shapes;                          // a uniform cell's first, then one per position and set of tied corners
    std::map<int, std::int32_t> shapeOf;
    std::vector<std::int32_t> solvedOf, mergedOf, positionOf;   // per piece; per solved piece; per piece in a cell
    std::array<std::array<double, 64>, 8> child{};      // W of a cell's piece, by position
    // The values of one setup.
    std::vector<Mat24> matrix;                          // per merged piece
    std::vector<M3> rot, nodeMatrix;
    std::vector<double> mu, kappa, nodeScalar, previous, wiggle, held;
    std::vector<std::uint8_t> fixed;
    std::vector<Rank> ranks, given;
    std::vector<std::vector<std::int32_t>> floating;
    Values values;                                      // the caller's

    // What a replaced mesh leaves: the shapes (the reference element is the region's) and the memory of the matrices.
    void reuse(Cells& old) {
        shapes.swap(old.shapes);
        shapeOf.swap(old.shapeOf);
        matrix.swap(old.matrix);
    }

    // The solved mesh. The arguments are the region's and become the solved ones.
    std::vector<std::uint8_t> build(const hex8::Reference& ref, std::vector<std::array<std::int32_t, 8>>& pn, std::vector<std::array<std::int64_t, 3>>& pe,
                                    std::vector<std::array<std::int64_t, 3>>& np, std::vector<std::int32_t>& component) {
        on = true;
        pieces = pn;
        for (int s = 0; s < 8; ++s)
            for (int a = 0; a < 8; ++a)
                coarse_weights({hex8::CORNER[s][0] + hex8::CORNER[a][0], hex8::CORNER[s][1] + hex8::CORNER[a][1],
                                hex8::CORNER[s][2] + hex8::CORNER[a][2]}, {0, 0, 0}, &child[static_cast<std::size_t>(s)][static_cast<std::size_t>(8 * a)]);
        Mat24 shear, bulk;
        std::copy(ref.kdev.begin(), ref.kdev.end(), shear.begin());
        for (std::size_t i = 0; i < 24; ++i)
            for (std::size_t j = 0; j < 24; ++j) bulk[24 * i + j] = ref.volume * ref.div[i] * ref.div[j];
        const bool first = shapes.empty();
        if (first) shapes.push_back({});
        double sum[24] = {};
        for (std::size_t s = 0; first && s < 8; ++s) {
            project(shear, child[s], shapes[0].shear);
            for (std::size_t a = 0; a < 8; ++a)
                for (std::size_t d = 0; d < 8; ++d)
                    for (std::size_t k = 0; k < 3; ++k) sum[3 * d + k] += child[s][8 * a + d] * ref.div[3 * a + k];
        }
        for (std::size_t i = 0; first && i < 24; ++i)
            for (std::size_t j = 0; j < 24; ++j) shapes[0].bulk[24 * i + j] = ref.volume / 8. * sum[i] * sum[j];
        const std::size_t P = pn.size(), N = np.size();
        at.assign(N, 0);
        tieOf.assign(N, -1);
        std::vector<std::int32_t> cellOf(P, -1);
        positionOf.assign(P, -1);
        for (std::size_t c = 0; c < cells.size(); ++c) {
            firstTie.push_back(ties.size());
            for (std::size_t s = 0; s < 8; ++s) {
                const auto p = static_cast<std::size_t>(cells[c][s]);
                cellOf[p] = static_cast<std::int32_t>(c);
                positionOf[p] = static_cast<std::int32_t>(s);
                for (std::size_t a = 0; a < 8; ++a) {
                    const auto n = static_cast<std::size_t>(pn[p][a]);
                    if (a == s || tieOf[n] >= 0) continue;   // the block's corner s is corner s of its piece s
                    Tie tie{static_cast<std::int32_t>(n), static_cast<std::int32_t>(c), {}};
                    std::copy_n(&child[s][8 * a], 8, tie.w.begin());
                    tieOf[n] = static_cast<std::int32_t>(ties.size());
                    ties.push_back(tie);
                    at[n] = -1;
                }
            }
        }
        firstTie.push_back(ties.size());
        std::vector<std::array<std::int64_t, 3>> pos;
        std::vector<std::int32_t> comp;
        for (std::size_t n = 0; n < N; ++n) {
            if (at[n] < 0) continue;
            at[n] = static_cast<std::int32_t>(node.size());
            node.push_back(static_cast<std::int32_t>(n));
            pos.push_back(np[n]);
            comp.push_back(component[n]);
        }
        for (const auto& c : cells) {
            auto& k = corners.emplace_back();
            for (std::size_t s = 0; s < 8; ++s) k[s] = at[static_cast<std::size_t>(pn[static_cast<std::size_t>(c[s])][s])];
        }
        std::vector<std::array<std::int32_t, 8>> sn;
        std::vector<std::array<std::int64_t, 3>> se;
        std::vector<std::uint8_t> odd;
        std::vector<std::int32_t> solvedCell(cells.size(), -1);
        solvedOf.resize(P);
        for (std::size_t p = 0; p < P; ++p) {
            const auto c = cellOf[p];
            if (c >= 0 && solvedCell[static_cast<std::size_t>(c)] >= 0) {
                solvedOf[p] = solvedCell[static_cast<std::size_t>(c)];
                continue;
            }
            const auto q = static_cast<std::int32_t>(sn.size());
            solvedOf[p] = q;
            if (c >= 0) {
                solvedCell[static_cast<std::size_t>(c)] = q;
                sn.push_back(corners[static_cast<std::size_t>(c)]);
                se.push_back({pe[p][0] >> 1 << 1, pe[p][1] >> 1 << 1, pe[p][2] >> 1 << 1});
                mergedOf.push_back(static_cast<std::int32_t>(merged.size()));
                merged.push_back({q, c, -1, 0, {}});
                odd.push_back(1);
                continue;
            }
            Merged m{q, -1, static_cast<std::int32_t>(p), 0, {}};
            const std::array<std::int64_t, 3> block{pe[p][0] >> 1, pe[p][1] >> 1, pe[p][2] >> 1};
            auto nodes = pn[p];
            int tied = 0;
            for (std::size_t a = 0; a < 8; ++a) {
                const auto n = static_cast<std::size_t>(pn[p][a]);
                if (tieOf[n] < 0) {
                    nodes[a] = at[n];
                    m.W[8 * a + a] = 1.;
                    continue;
                }
                tied |= 1 << a;
                coarse_weights(np[n], block, &m.W[8 * a]);
                // The block's corner a lies on the tie's cell too: both hold the edge or face that the node is on.
                const auto& tie = ties[static_cast<std::size_t>(tieOf[n])];
                const auto& first = np[static_cast<std::size_t>(pn[static_cast<std::size_t>(cells[static_cast<std::size_t>(tie.cell)][0])][0])];
                int corner = 0;
                for (int ax = 0; ax < 3; ++ax)
                    corner = 2 * corner + static_cast<int>((2 * (block[static_cast<std::size_t>(ax)] + hex8::CORNER[a][ax]) - first[static_cast<std::size_t>(ax)]) / 2);
                nodes[a] = corners[static_cast<std::size_t>(tie.cell)][static_cast<std::size_t>(corner)];
            }
            sn.push_back(nodes);
            se.push_back(pe[p]);
            odd.push_back(tied != 0);
            mergedOf.push_back(tied ? static_cast<std::int32_t>(merged.size()) : -1);
            if (!tied) continue;
            const int position = static_cast<int>((pe[p][0] & 1) * 4 + (pe[p][1] & 1) * 2 + (pe[p][2] & 1));
            const auto [it, added] = shapeOf.try_emplace(256 * position + tied, static_cast<std::int32_t>(shapes.size()));
            if (added) {
                auto& shape = shapes.emplace_back(Shape{});
                project(shear, m.W, shape.shear);
                project(bulk, m.W, shape.bulk);
            }
            m.shape = it->second;
            merged.push_back(m);
        }
        pn.swap(sn);
        pe.swap(se);
        np.swap(pos);
        component.swap(comp);
        return odd;
    }

    std::vector<double> sample(const std::vector<double>& x) const {
        std::vector<double> out(3 * node.size());
        for (std::size_t i = 0; i < node.size(); ++i) std::copy_n(&x[3 * static_cast<std::size_t>(node[i])], 3, &out[3 * i]);
        return out;
    }

    // What the corners give the tied nodes, added to ``x`` there.
    void follow(const std::vector<double>& U, std::vector<double>& x, double scale) const {
        for (const auto& tie : ties)
            for (std::size_t c = 0; c < 8; ++c)
                if (tie.w[c] != 0.) {
                    const auto i = 3 * static_cast<std::size_t>(corners[static_cast<std::size_t>(tie.cell)][c]);
                    for (std::size_t d = 0; d < 3; ++d) x[3 * static_cast<std::size_t>(tie.node) + d] += scale * tie.w[c] * U[i + d];
                }
    }

    // What the tied nodes of ``x`` hold besides the field of their corners (zero on the other nodes).
    std::vector<double> besides(const std::vector<double>& x) const {
        std::vector<double> out(x.size(), 0.);
        for (const auto& tie : ties) std::copy_n(&x[3 * static_cast<std::size_t>(tie.node)], 3, &out[3 * static_cast<std::size_t>(tie.node)]);
        follow(sample(x), out, -1.);
        return out;
    }

    void prolong(const std::vector<double>& U, std::vector<double>& x) const {
        for (std::size_t i = 0; i < node.size(); ++i) std::copy_n(&U[3 * i], 3, &x[3 * static_cast<std::size_t>(node[i])]);
        for (const auto& tie : ties) std::copy_n(&wiggle[3 * static_cast<std::size_t>(tie.node)], 3, &x[3 * static_cast<std::size_t>(tie.node)]);
        follow(U, x, 1.);
    }

    static M3 node_term(const Values& v, std::size_t n) {
        M3 m = v.nodeMatrix ? (*v.nodeMatrix)[n] : M3{};
        for (std::size_t i = 0; i < 3; ++i) m[4 * i] += (*v.nodeScalar)[n];
        return m;
    }

    // C^T A w for a field that is zero off the tied nodes: the pieces and node terms, then the ranks.
    std::vector<double> pieces_load(const Values& v, const hex8::Reference& ref, const std::vector<double>& w, Pool& pool) const {
        std::vector<std::array<double, 24>> part(merged.size());
        pool.run(ntasks(merged.size(), 32), [&](std::size_t t) {
            for (std::size_t i = 32 * t; i < std::min(merged.size(), 32 * (t + 1)); ++i) {
                const auto& m = merged[i];
                auto& g = part[i];
                g.fill(0.);
                double x[24], y[24];
                const auto gather = [&](std::size_t p) {
                    for (std::size_t a = 0; a < 8; ++a) std::copy_n(&w[3 * static_cast<std::size_t>(pieces[p][a])], 3, &x[3 * a]);
                };
                const auto restrict_ = [&](const std::array<double, 64>& W) {
                    for (std::size_t a = 0; a < 8; ++a)
                        for (std::size_t d = 0; d < 8; ++d)
                            if (W[8 * a + d] != 0.)
                                for (std::size_t k = 0; k < 3; ++k) g[3 * d + k] += W[8 * a + d] * y[3 * a + k];
                };
                if (m.cell < 0) {
                    const auto p = static_cast<std::size_t>(m.piece);
                    gather(p);
                    hex8::apply(ref, (*v.rot)[p], (*v.mu)[p], (*v.kappa)[p], x, y);
                    restrict_(m.W);
                    continue;
                }
                const auto& c = cells[static_cast<std::size_t>(m.cell)];
                const auto& r = (*v.rot)[static_cast<std::size_t>(c[0])];
                double local[8][24], theta = 0.;
                for (std::size_t s = 0; s < 8; ++s) {
                    gather(static_cast<std::size_t>(c[s]));
                    hex8::rotate_t(r, x, local[s]);
                    for (std::size_t k = 0; k < 24; ++k) theta += ref.div[k] * local[s][k] / 8.;
                }
                for (std::size_t s = 0; s < 8; ++s) {
                    const auto p = static_cast<std::size_t>(c[s]);
                    hex8::kdev_apply(ref, local[s], x);
                    for (std::size_t k = 0; k < 24; ++k) x[k] = (*v.mu)[p] * x[k] + (*v.kappa)[p] * ref.volume * theta * ref.div[k];
                    hex8::rotate(r, x, y);
                    restrict_(child[s]);
                }
            }
        });
        std::vector<double> out(3 * node.size(), 0.);
        const auto& solved = *solvedNodes;
        for (std::size_t i = 0; i < merged.size(); ++i)
            for (std::size_t d = 0; d < 24; ++d) out[3 * static_cast<std::size_t>(solved[static_cast<std::size_t>(merged[i].solved)][d / 3]) + d % 3] += part[i][d];
        for (const auto& tie : ties) {
            const auto n = static_cast<std::size_t>(tie.node);
            const auto f = hex8::mul3(node_term(v, n), M3{w[3 * n], 0., 0., w[3 * n + 1], 0., 0., w[3 * n + 2], 0., 0.});
            for (std::size_t c = 0; c < 8; ++c)
                if (tie.w[c] != 0.)
                    for (std::size_t d = 0; d < 3; ++d) out[3 * static_cast<std::size_t>(corners[static_cast<std::size_t>(tie.cell)][c]) + d] += tie.w[c] * f[3 * d];
        }
        return out;
    }

    void ranks_load(const std::vector<double>& w, std::vector<double>& out) const {
        const auto& solved = *solvedNodes;
        for (std::size_t i = 0; i < given.size(); ++i) {
            const auto& rk = given[i];
            if (rk.piece < 0 || mergedOf[static_cast<std::size_t>(ranks[i].piece)] < 0) continue;
            double s[3] = {};
            for (std::size_t a = 0; a < 8; ++a)
                for (std::size_t d = 0; d < 3; ++d) s[d] += rk.w[a] * w[3 * static_cast<std::size_t>(pieces[static_cast<std::size_t>(rk.piece)][a]) + d];
            if (rk.directional) {
                const double along = s[0] * rk.n[0] + s[1] * rk.n[1] + s[2] * rk.n[2];
                for (std::size_t d = 0; d < 3; ++d) s[d] = along * rk.n[d];
            }
            for (std::size_t a = 0; a < 8; ++a)
                for (std::size_t d = 0; d < 3; ++d)
                    out[3 * static_cast<std::size_t>(solved[static_cast<std::size_t>(ranks[i].piece)][a]) + d] += rk.k * ranks[i].w[a] * s[d];
        }
    }

    const std::vector<std::array<std::int32_t, 8>>* solvedNodes = nullptr;

    // One tick's values on the solved mesh. Between the rounds of a tick only the ranks change.
    Values take(const Values& v, const hex8::Reference& ref, const std::array<Mat24, 8>& refDev,
                const std::vector<std::array<std::int32_t, 8>>& solved, Pool& pool, bool ranksOnly) {
        solvedNodes = &solved;
        given = *v.ranks;
        ranks = given;
        for (auto& rk : ranks) {
            if (rk.piece < 0) continue;
            const auto p = static_cast<std::size_t>(rk.piece);
            rk.piece = solvedOf[p];
            const auto m = mergedOf[static_cast<std::size_t>(rk.piece)];
            if (m < 0) continue;
            const auto& W = positionOf[p] >= 0 ? child[static_cast<std::size_t>(positionOf[p])] : merged[static_cast<std::size_t>(m)].W;
            double w[8] = {};
            for (std::size_t a = 0; a < 8; ++a)
                for (std::size_t d = 0; d < 8; ++d) w[d] += W[8 * a + d] * rk.w[a];
            std::copy_n(w, 8, rk.w);
        }
        if (!ranksOnly) {
            const std::size_t Q = solved.size(), U = node.size();
            rot.resize(Q);
            mu.assign(Q, 0.);
            kappa.assign(Q, 0.);
            for (std::size_t p = 0; p < pieces.size(); ++p)
                if (positionOf[p] <= 0) {
                    const auto q = static_cast<std::size_t>(solvedOf[p]);
                    rot[q] = (*v.rot)[p];
                    mu[q] = (*v.mu)[p];
                    kappa[q] = (*v.kappa)[p];
                }
            nodeScalar.resize(U);
            nodeMatrix.assign(v.nodeMatrix ? U : 0, M3{});
            fixed.resize(3 * U);
            for (std::size_t i = 0; i < U; ++i) {
                const auto n = static_cast<std::size_t>(node[i]);
                nodeScalar[i] = (*v.nodeScalar)[n];
                if (v.nodeMatrix) nodeMatrix[i] = (*v.nodeMatrix)[n];
                std::copy_n(&(*v.fixed)[3 * n], 3, &fixed[3 * i]);
            }
            matrix.resize(merged.size());
            pool.run(ntasks(merged.size(), 32), [&](std::size_t t) {
                for (std::size_t i = 32 * t; i < std::min(merged.size(), 32 * (t + 1)); ++i) {
                    const auto& m = merged[i];
                    const auto& shape = shapes[static_cast<std::size_t>(m.shape)];
                    auto& A = matrix[i];
                    const auto p0 = static_cast<std::size_t>(m.cell < 0 ? m.piece : cells[static_cast<std::size_t>(m.cell)][0]);
                    const double shear = (*v.mu)[p0], bulk = (*v.kappa)[p0];   // a cell's pieces share the bulk modulus
                    Mat24 K;
                    for (std::size_t k = 0; k < 576; ++k) K[k] = shear * shape.shear[k] + bulk * shape.bulk[k];
                    for (std::size_t s = 1; m.cell >= 0 && s < 8; ++s) {
                        const double more = (*v.mu)[static_cast<std::size_t>(cells[static_cast<std::size_t>(m.cell)][s])] - shear;
                        if (more != 0.) for (std::size_t k = 0; k < 576; ++k) K[k] += more * refDev[s][k];
                    }
                    const auto& r = (*v.rot)[p0];
                    for (std::size_t a = 0; a < 8; ++a)
                        for (std::size_t b = a; b < 8; ++b) {
                            double in[9], out[9];
                            for (std::size_t j = 0; j < 3; ++j)
                                for (std::size_t k = 0; k < 3; ++k) in[3 * j + k] = K[24 * (3 * a + j) + 3 * b + k];
                            rotate_block(r, in, out);
                            for (std::size_t j = 0; j < 3; ++j)
                                for (std::size_t k = 0; k < 3; ++k) A[24 * (3 * a + j) + 3 * b + k] = A[24 * (3 * b + k) + 3 * a + j] = out[3 * j + k];
                        }
                    if (m.cell >= 0) for (auto k0 = firstTie[static_cast<std::size_t>(m.cell)]; k0 < firstTie[static_cast<std::size_t>(m.cell) + 1]; ++k0) {
                        const auto& tie = ties[k0];
                        const auto term = node_term(v, static_cast<std::size_t>(tie.node));
                        for (std::size_t a = 0; a < 8; ++a)
                            for (std::size_t b = 0; b < 8; ++b)
                                if (const double s = tie.w[a] * tie.w[b]; s != 0.)
                                    for (std::size_t j = 0; j < 9; ++j) A[24 * (3 * a + j / 3) + 3 * b + j % 3] += s * term[j];
                    }
                }
            });
            previous = sample(*v.previous);
            wiggle = besides(*v.previous);
            held = pieces_load(v, ref, wiggle, pool);
        }
        values = v;
        Values out = v;
        floating.clear();
        for (const auto* nodes : v.floating) {   // too small to hold a cell (``coarse_cells``)
            auto& mapped = floating.emplace_back();
            for (auto n : *nodes) mapped.push_back(at[static_cast<std::size_t>(n)]);
        }
        out.floating.clear();
        for (const auto& nodes : floating) out.floating.push_back(&nodes);
        out.rot = &rot;
        out.mu = &mu;
        out.kappa = &kappa;
        out.nodeScalar = &nodeScalar;
        out.nodeMatrix = v.nodeMatrix ? &nodeMatrix : nullptr;
        out.ranks = &ranks;
        out.fixed = &fixed;
        out.previous = &previous;
        out.matrix = &matrix;
        out.matrixOf = &mergedOf;
        return out;
    }

    // C^T (b - A w)
    std::vector<double> load(const std::vector<double>& b) const {
        auto out = sample(b);
        for (const auto& tie : ties)
            for (std::size_t c = 0; c < 8; ++c)
                if (tie.w[c] != 0.)
                    for (std::size_t d = 0; d < 3; ++d)
                        out[3 * static_cast<std::size_t>(corners[static_cast<std::size_t>(tie.cell)][c]) + d] += tie.w[c] * b[3 * static_cast<std::size_t>(tie.node) + d];
        auto minus = held;
        ranks_load(wiggle, minus);
        for (std::size_t i = 0; i < out.size(); ++i) out[i] -= minus[i];
        return out;
    }
};
