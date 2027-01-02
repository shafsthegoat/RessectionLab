// Support faces, the brain-dura seam, node terms and connected components.
// Part of soft.cpp, not a standalone header: soft.cpp includes it once, inside struct Soft::Impl, so the family still compiles as one
// unit with the same code and inlining.

    // Map a declared bond at the source face to the facing surface of the *rest*
    // section. Removal of that footprint releases it. Never chase a cut inward.
    static bool section_face(const Section* s, int axis, int side, int r[3]) {
        if (!s || axis != s->axis) return true;
        for (int depth=0; depth<4; ++depth) {
            r[axis] = side ? 3-depth : depth;
            if (s->bits >> (16*r[0]+4*r[1]+r[2]) & 1u) return true;
        }
        return false;
    }

    // The area of a piece's face that its material covers. A whole face counts whole for a cell without a section, as it always has.
    double face_area(const Region& R, const Piece& p, int axis, int side) const {
        const auto* section = p.section ? scene->section(p.gid) : nullptr;
        if (!section) return R.area[axis];
        double cover = 0.;
        for (int u = 0; u < 4; ++u) for (int v = 0; v < 4; ++v) {
            int r[3];
            r[axis] = side ? 3 : 0; r[(axis+1)%3] = u; r[(axis+2)%3] = v;
            if (!section_face(section, axis, side, r) || !bit(p.bits, local(R, r[0], r[1], r[2]))) continue;
            cover += section->axis == axis ? 1. : section->clip(16*r[0]+4*r[1]+r[2]).fill;
        }
        return cover / 16. * R.area[axis];
    }

    // Only the two material tests depend on the grid. Keep their results per face and re-sum the incident
    // terms in canonical piece, axis and side order (subtracting the old terms would round differently).
    void support_faces(const Region& R, const MaterialGrid& grid, Piece& p, const Region* partner=nullptr) const {
        const auto& labels = scene->labels();
        const auto& sh = scene->shape();
        const auto e = eijk(R, p.gid);
        p.farFaces = p.slidingFaces = p.tiedFaces = p.coupledFaces = 0;
        p.coupleW.clear();
        // The field's elements are too wide for the face rule below: most supports lie inside one.
        if (R.in->peelRevision == 2 || R.isField) bonds(R, grid, p, e);
        for (int axis = 0; axis < 3; ++axis)
            for (int side = 0; side < 2; ++side) {
                const unsigned face = 1u << (2 * axis + side);
                auto n = e;
                n[axis] += side ? 1 : -1;
                if (n[axis] >= 0 && n[axis] < R.E[axis]) {
                    const auto gid = gid_of(R, n[0], n[1], n[2]);
                    const auto range = by_gid(R.pieces, gid);
                    if (range.first == range.second) {
                        const auto outside = element_bits(R, grid, gid);
                        if (side ? linked(R, p.bits, outside, axis, p.parted)
                                 : linked(R, outside, p.bits, axis, parted_faces(R, grid, gid)))
                            p.farFaces |= face;
                    }
                }
                // Sliding: a retained face sample whose neighbouring source cell across the face is a sliding label.
                // Tied: the same with a tied label.
                bool touch = false, tie = false;
                const bool wantSlide = !R.isField && !R.in->slidingLabels.empty(), wantTie = !R.isField && R.in->peelRevision == 1 && !R.in->tiedLabels.empty();
                const auto done = [&] { return (touch || !wantSlide) && (tie || !wantTie); };
                const int layer = side ? R.m - 1 : 0;
                for (int i = 0; i < R.m && !done(); ++i)
                    for (int j = 0; j < R.m && !done(); ++j) {
                        int x[3];
                        const int o1 = axis == 0 ? 1 : 0, o2 = axis == 2 ? 1 : 2;
                        x[axis] = layer; x[o1] = i; x[o2] = j;
                        if (p.section && !section_face(scene->section(p.gid), axis, side, x)) continue;
                        if (!bit(p.bits, local(R, x[0], x[1], x[2]))) continue;
                        std::int64_t cell[3] = {e[0] * R.s + x[0] / 4, e[1] * R.s + x[1] / 4, e[2] * R.s + x[2] / 4};
                        const auto own = cell_of(cell[0], cell[1], cell[2]);
                        const bool released = !R.releasedTies.empty() && R.releasedTies.count(own);
                        cell[axis] += side ? 1 : -1;
                        if (cell[axis] < 0 || cell[axis] >= sh[static_cast<std::size_t>(axis)]) continue;
                        const auto across = cell_of(cell[0], cell[1], cell[2]);
                        // Only retained static anatomy supports: removed material and material owned by a
                        // body (an opened dura flap, a parked bone flap) do not.
                        const auto acrossLabel = labels[static_cast<std::size_t>(across)];
                        if ((R.sliding[acrossLabel] == 1 || R.tied[acrossLabel]) && grid.mask(across) && !grid.owner(across)) {
                            // S16: an intact interface with the coupled partner is coupled, not sliding.
                            if (R.sliding[acrossLabel] == 1 && !touch) {
                                if (!R.paired) touch = !couple_eligible(R,grid,own,across);
                                else if (!R.coupleLabel[acrossLabel]) touch = true;
                                else if (partner && couple_eligible(R,grid,own,across)) {
                                    // Intact partner outside the active cover retains the original
                                    // sliding support. A released face must never regain a tie.
                                    const auto& P=*partner;
                                    const auto range=by_gid(P.pieces,gid_of(P,cell[0]/P.s,cell[1]/P.s,cell[2]/P.s));
                                    const auto pair=R.in->name=="brain" ? std::make_pair(across,own) : std::make_pair(own,across);
                                    touch=range.first==range.second && !this->released.count(pair);
                                }
                            }
                            tie = tie || (R.tied[acrossLabel] && !released && !grid.severed(side ? own : across, 16 * (side || axis ? x[0] % 4 : 3) + 4 * (side || axis != 1 ? x[1] % 4 : 3) + (side || axis != 2 ? x[2] % 4 : 3), axis));
                        }
                    }
                if (touch) p.slidingFaces |= face;
                if (wantTie && tie) p.tiedFaces |= face;
                if (!R.paired && !R.coupleLabel.empty()) couple_face(R, grid, p, e, axis, side);
            }
    }

    // Tied source-cell faces can fall inside an element. Integrate the trilinear weights at the centres
    // of facing sub-squares that survive on BOTH sides. Each square belongs to exactly one piece.
    void bonds(const Region& R, const MaterialGrid& grid, Piece& p, const std::array<std::int64_t,3>& e) const {
        p.bonds.clear();
        const auto& sh = scene->shape();
        for (int i = 0; i < R.s; ++i) for (int j = 0; j < R.s; ++j) for (int k = 0; k < R.s; ++k) {
            const int offset[3] = {i,j,k};
            const std::array<std::int64_t,3> own{e[0]*R.s+i,e[1]*R.s+j,e[2]*R.s+k};
            if (own[0] >= sh[0] || own[1] >= sh[1] || own[2] >= sh[2]) continue;
            const auto cell = cell_of(own[0],own[1],own[2]);
            if (R.slot[grid.label(cell)] < 0 || R.releasedTies.count(cell)) continue;
            for (int f = 0; f < 6; ++f) {
                const int a = f/2, b = (a+1)%3, d = (a+2)%3, side = f%2;
                auto q = own;
                q[a] += side ? 1 : -1;
                if (q[a] < 0 || q[a] >= sh[a]) continue;
                const auto other = cell_of(q[0],q[1],q[2]);
                bool tie = R.tied[grid.label(other)];
                if (tie && R.isField) tie = !(grid.parted(side ? cell : other) >> a & 1u);
                const bool slide = !tie && R.isField && R.sliding[grid.label(other)] == 1;
                if (!(tie || slide) || grid.owner(other)) continue;
                const auto cut = tie ? grid.cut(side ? cell : other)[a] : 0u;   // a bond crosses only whole links
                const auto mask = grid.mask(other);
                Piece::Bond bond{cell,f};
                bond.slide = slide;
                bool active = false;
                for (int u = 0; u < 4; ++u) for (int v = 0; v < 4; ++v) {
                    int r[3];
                    r[a] = side ? 0 : 3; r[b] = u; r[d] = v;
                    if (!((mask >> (16*r[0]+4*r[1]+r[2])) & 1u)) continue;
                    r[a] = 3;   // the link belongs to the lower sample
                    if (cut >> (16*r[0]+4*r[1]+r[2]) & 1u) continue;
                    r[a] = side ? 3 : 0;
                    const auto* section = p.section ? scene->section(cell) : nullptr;
                    if (!section_face(section, a, side, r)) continue;
                    for (int l = 0; l < 3; ++l) r[l] += 4*offset[l];
                    if (!bit(p.bits,local(R,r[0],r[1],r[2]))) continue;
                    active = true;
                    double t[3];
                    t[a] = double(offset[a]+side)/R.s;
                    t[b] = (r[b]+.5)/R.m;
                    t[d] = (r[d]+.5)/R.m;
                    double cover = 1.;
                    if (section) {
                        const auto q = section->clip(16*r[0]+4*r[1]+r[2]);
                        if (section->axis == a)
                            t[a] = (r[a]+.5+(side-.5)*q.fill)/R.m + q.shift;
                        else {
                            t[section->axis] += q.shift;
                            cover = q.fill;
                        }
                    }
                    for (int c = 0; c < 8; ++c) {
                        double w = R.area[a]/(R.m*R.m)*cover;
                        for (int l = 0; l < 3; ++l) w *= hex8::CORNER[c][l] ? t[l] : 1.-t[l];
                        bond.area[c] += w;
                    }
                }
                if (active) {
                    p.bonds.push_back(bond);
                    if (!bond.slide) p.tiedFaces |= 1u << f;
                }
            }
        }
    }

    // A source cell is the unit of irreversible release shared with the attachment flood. Accumulate
    // ALL its bonded areas, even if the blade split the parent piece. Compression does no fracture work.
    void peel(Region& R) const {
        struct Work { double area = 0., opening = 0.; };
        std::map<std::int64_t,Work> work;
        for (const auto& p : R.pieces) for (const auto& b : p.bonds) {
            auto& w = work[b.cell];
            const Vec3 normal = R.normal[b.face/2] * (b.face%2 ? -1. : 1.);
            for (int c = 0; c < 8; ++c) if (b.area[c] > 0.) {
                const auto n = 3*p.nodes[c];
                const Vec3 u{R.u[n],R.u[n+1],R.u[n+2]};
                const Vec3 opening = u - normal * std::min(0.,physics::dot(u,normal));
                w.area += b.area[c];
                w.opening += b.area[c] * physics::dot(opening,opening);
            }
        }
        bool changed = false;
        for (const auto& [cell,w] : work)
            if (.5*R.in->peelStiffnessNPerMm3*w.opening >= R.in->peelEnergyNPerMm*w.area)
                changed |= R.releasedTies.insert(cell).second;
        if (!changed) return;
        R.atRest = R.restHeld = R.restAdopt = false;
        if (!rescanPeel && !fullRebuild && R.topoValid && !R.fullCheck && R.coupleLabel.empty())
            R.peelCover = R.candidates;
        R.pendingTopologyChange = R.fullCheck = true;
        R.topoValid = false;
        R.schedule.invalidate(R.discarded);
    }

    // S16. The interface of own cell ``own`` with ``across`` is intact: across holds a label of the coupled partner,
    // both cells are static anatomy (no body owns them) and neither was ever edited (current mask = rest mask). A cut
    // through either side, removed material or a reflected (moved) flap opens it for good: edits only clear.
    bool couple_eligible(const Region& R, const MaterialGrid& grid, std::int64_t own, std::int64_t across) const {
        if (R.coupleLabel.empty() || !R.coupleLabel[scene->labels()[static_cast<std::size_t>(across)]]) return false;
        const auto mask = grid.mask(across);
        return mask && !grid.owner(across) && mask == grid.rest_mask(across) && !grid.owner(own) &&
               grid.mask(own) == grid.rest_mask(own);
    }

    // S16. The coupled area of one element face of piece ``p``: per source cell on the face with an intact interface,
    // the fraction of its 16 facing sub-sample pairs retained on both sides times the integral of each face corner's
    // bilinear shape function over the cell's square of the face (lumped, exact on partial faces).
    void couple_face(const Region& R, const MaterialGrid& grid, Piece& p, const std::array<std::int64_t, 3>& e,
                     int axis, int side) const {
        const auto& sh = scene->shape();
        const int o1 = (axis + 1) % 3, o2 = (axis + 2) % 3;
        double w[4] = {};
        bool any = false;
        for (int i = 0; i < R.s; ++i)
            for (int j = 0; j < R.s; ++j) {
                std::int64_t own[3], acr[3];
                own[axis] = e[axis] * R.s + (side ? R.s - 1 : 0);
                own[o1] = e[o1] * R.s + i;
                own[o2] = e[o2] * R.s + j;
                bool inside = true;
                for (int a = 0; a < 3; ++a) {
                    acr[a] = own[a] + (a == axis ? (side ? 1 : -1) : 0);
                    inside = inside && own[a] < sh[a] && acr[a] >= 0 && acr[a] < sh[a];
                }
                if (!inside) continue;
                const auto oc = cell_of(own[0], own[1], own[2]), ac = cell_of(acr[0], acr[1], acr[2]);
                if (!couple_eligible(R, grid, oc, ac)) continue;
                const auto am = grid.mask(ac);
                int pairs = 0;
                for (int u = 0; u < 4; ++u)
                    for (int v = 0; v < 4; ++v) {
                        int q[3], r[3];
                        q[axis] = side ? R.m - 1 : 0; q[o1] = 4 * i + u; q[o2] = 4 * j + v;
                        r[axis] = side ? 0 : 3; r[o1] = u; r[o2] = v;
                        if (bit(p.bits, local(R, q[0], q[1], q[2])) && ((am >> ((r[0] * 4 + r[1]) * 4 + r[2])) & 1u)) ++pairs;
                    }
                if (!pairs) continue;
                any = true;
                const double a0 = double(i) / R.s, a1 = double(i + 1) / R.s, b0 = double(j) / R.s, b1 = double(j + 1) / R.s;
                const double I1[2] = {(a1 - a0) - (a1 * a1 - a0 * a0) / 2., (a1 * a1 - a0 * a0) / 2.};
                const double I2[2] = {(b1 - b0) - (b1 * b1 - b0 * b0) / 2., (b1 * b1 - b0 * b0) / 2.};
                const double area = R.area[axis] * pairs / 16.;
                for (int q1 = 0; q1 < 2; ++q1)
                    for (int q2 = 0; q2 < 2; ++q2) w[2 * q1 + q2] += area * I1[q1] * I2[q2];
            }
        if (!any) return;
        const int f = 2 * axis + side;
        p.coupledFaces |= 1u << f;
        if (p.coupleW.empty()) p.coupleW.assign(24, 0.);
        for (int k = 0; k < 4; ++k) p.coupleW[static_cast<std::size_t>(4 * f + k)] = w[k];
    }

    // S18. Decide the incident piece by the retained sample on its own side, then
    // evaluate both shape functions at the common point, without a normal offset.
    Embedding incident(const Region& R, std::array<std::int64_t,3> cell, int sub, Vec3 point) const {
        int j[3] = {sub/16, sub/4%4, sub%4};
        for (int a=0; a<3; ++a) {
            j[a] += 4*(cell[a]%R.s);
            cell[a] /= R.s;
        }
        const auto range = by_gid(R.pieces, gid_of(R,cell[0],cell[1],cell[2]));
        const auto index = local(R,j[0],j[1],j[2]);
        for (auto it=range.first; it!=range.second; ++it)
            if (bit(it->bits,index)) return witness(R,point,static_cast<int>(it-R.pieces.begin()));
        return {};
    }

    // Enumerate the dura only. Integrate each retained facing sub-square at
    // its midpoint. Unlike the old element face test, this works inside either mesh.
    void interface_points(Region& D, Region& B, const MaterialGrid& grid) {
        // Both covers are now synchronized. Never read a live partner from
        // the asynchronous preparation of an individual region.
        for (auto* r : {&B,&D}) if (!r->in->slidingLabels.empty()) {
            bool changed=false;
            for (auto& piece : r->pieces) {
                const auto old=piece.slidingFaces;
                support_faces(*r,grid,piece,r==&B ? &D : &B);
                changed |= old!=piece.slidingFaces;
            }
            if (changed) {
                for (std::size_t n=0;n<r->nodeLattice.size();++n) sum_support(*r,n);
                static_components(*r);
            }
        }
        D.seam.clear(); B.seam.clear();
        D.represented.clear(); B.represented.clear();
        const auto& shape = scene->shape();
        std::int64_t previous = -1;
        std::vector<M3> rotation(D.pieces.size());
        std::vector<bool> rotated(D.pieces.size());
        for (const auto& piece : D.pieces) {
            if (piece.gid == previous) continue;
            previous = piece.gid;
            const auto e = eijk(D,piece.gid);
            for (int i=0; i<D.s; ++i) for (int j=0; j<D.s; ++j) for (int k=0; k<D.s; ++k) {
                const std::array<std::int64_t,3> c{e[0]*D.s+i,e[1]*D.s+j,e[2]*D.s+k};
                if (c[0]>=shape[0] || c[1]>=shape[1] || c[2]>=shape[2]) continue;
                const auto d = cell_of(c[0],c[1],c[2]);
                if (D.slot[scene->labels()[d]]<0 || !grid.mask(d)) continue;
                for (int axis=0; axis<3; ++axis) for (int sign : {-1,1}) {
                    auto q=c;
                    q[axis]+=sign;
                    if (q[axis]<0 || q[axis]>=shape[axis]) continue;
                    const auto b = cell_of(q[0],q[1],q[2]);
                    if (!couple_eligible(D,grid,d,b) || released.count({d,b})) continue;
                    const auto dm=grid.mask(d), bm=grid.mask(b);
                    // Two equal weights at +/-sqrt(5)/8 reproduce the first
                    // three moments of the four sample centres. On two full
                    // cells the field traces are bilinear, so their stiffness
                    // and cross products are exact with four instead of 16
                    // evaluations. Keep all actual points on a partial face.
                    const bool full=dm==GRID_FULL && bm==GRID_FULL;
                    const int count=full?2:4;
                    const double area=D.area[axis]/(count*count*D.s*D.s);
                    for (int u=0; u<count; ++u) for (int v=0; v<count; ++v) {
                        int t[3];
                        t[axis]=sign>0?3:0;
                        t[(axis+1)%3]=u; t[(axis+2)%3]=v;
                        const int l=16*t[0]+4*t[1]+t[2];
                        t[axis]=3-t[axis];
                        const int m=16*t[0]+4*t[1]+t[2];
                        if (!(dm>>l&1) || !(bm>>m&1)) continue;
                        Vec3 x;
                        if (full) {
                            double voxel[]={double(c[0]),double(c[1]),double(c[2])};
                            voxel[axis]+=.5*sign;
                            voxel[(axis+1)%3]+=(2*u-1)*std::sqrt(5.)/8.;
                            voxel[(axis+2)%3]+=(2*v-1)*std::sqrt(5.)/8.;
                            x=scene->to_ras({voxel[0],voxel[1],voxel[2]});
                        } else x=(grid.sample_centre(d,l)+grid.sample_centre(b,m))*.5;
                        const auto de=incident(D,c,l,x), be=incident(B,q,m,x);
                        if (de.piece<0 || be.piece<0) continue;
                        if (!rotated[de.piece]) {
                            double localU[24];
                            gather(D,D.pieces[de.piece],D.u,localU);
                            rotation[de.piece]=hex8::rotation(D.ref,localU);
                            rotated[de.piece]=true;
                        }
                        const auto& r=rotation[de.piece];
                        auto a=D.normal[axis];
                        if (physics::dot(a,grid.sample_centre(d,l)-grid.sample_centre(b,m))<0.) a=-1.*a;
                        const Vec3 n{r[0]*a.x+r[1]*a.y+r[2]*a.z,r[3]*a.x+r[4]*a.y+r[5]*a.z,r[6]*a.x+r[7]*a.y+r[8]*a.z};
                        D.seam.push_back({de,be,n,area,d,b});
                        B.seam.push_back({be,de,n,area,d,b});
                        D.represented.emplace(d,b);
                        B.represented.emplace(b,d);
                    }
                }
            }
        }
    }

    static Vec3 sample_field(const Region& R, const Embedding& e, const std::vector<double>& x) {
        Vec3 u;
        for (int j=0; j<8; ++j) {
            const auto i=3*R.pieces[e.piece].nodes[j];
            u=u+e.w[j]*Vec3{x[i],x[i+1],x[i+2]};
        }
        return u;
    }

    Vec3 traction(const SeamPoint& p, Vec3 gap) const {
        return p.area*(coupleKt*gap+(coupleKn-coupleKt)*physics::dot(p.n,gap)*p.n);
    }

    static void transpose_add(const Region& R, const Embedding& e, Vec3 f, std::vector<double>& y) {
        for (int j=0; j<8; ++j) {
            const auto i=3*R.pieces[e.piece].nodes[j];
            y[i]+=e.w[j]*f.x; y[i+1]+=e.w[j]*f.y; y[i+2]+=e.w[j]*f.z;
        }
    }

    void seam_ranks(const Region& R, std::vector<softsolve::Rank>& ranks) const {
        for (const auto& p : R.seam) {
            softsolve::Rank r;
            r.piece=p.self.piece;
            std::copy_n(p.self.w,8,r.w);
            r.k=p.area*coupleKt;
            ranks.push_back(r);
            r.directional=true;
            r.n[0]=p.n.x; r.n[1]=p.n.y; r.n[2]=p.n.z;
            r.k=p.area*(coupleKn-coupleKt);
            ranks.push_back(r);
        }
    }

    // S16. The partner field at each coupled corner: for every (piece, corner, face) in canonical order, the partner's
    // displacement at the centre of the partner sub-sample next to the node across that face (zero where the partner
    // holds no active piece: it is at rest there). R.coupleRhs = sum K u_partner per node. Gauss-Seidel in scene order:
    // a region stepped later this tick sees its partner's new field, an earlier one the partner's field of the tick before.
    void coupling_targets(Region& R, const Region& P, std::vector<Vec3>* seen) const {
        R.coupleRhs.assign(3 * R.nodeLattice.size(), 0.);
        if (seen) seen->clear();
        for (const auto& p : R.pieces) {
            if (!p.coupledFaces || R.free_piece(p)) continue;
            const auto e = eijk(R, p.gid);
            for (int c = 0; c < 8; ++c)
                for (int a = 0; a < 3; ++a) {
                    const double w = couple_weight(p, c, a);
                    if (!(w > 0.)) continue;
                    const int side = hex8::CORNER[c][a], o1 = (a + 1) % 3, o2 = (a + 2) % 3;
                    double v[3];
                    for (int b = 0; b < 3; ++b) v[b] = double((e[b] + hex8::CORNER[c][b]) * R.s) - .5;
                    v[a] += side ? .375 : -.375;
                    v[o1] += hex8::CORNER[c][o1] ? -.125 : .125;
                    v[o2] += hex8::CORNER[c][o2] ? -.125 : .125;
                    const auto emb = embed_voxel(P, {v[0], v[1], v[2]});
                    const Vec3 t = emb.piece >= 0 ? displacement(P, emb) : Vec3{};
                    if (seen) seen->push_back(t);
                    const Vec3 nn = R.normal[a];
                    const double dn = (coupleKn - coupleKt) * w * physics::dot(nn, t);
                    const auto n = static_cast<std::size_t>(p.nodes[static_cast<std::size_t>(c)]);
                    R.coupleRhs[3 * n] += coupleKt * w * t.x + dn * nn.x;
                    R.coupleRhs[3 * n + 1] += coupleKt * w * t.y + dn * nn.y;
                    R.coupleRhs[3 * n + 2] += coupleKt * w * t.z + dn * nn.z;
                }
        }
    }

    // S16. The coupling's spring force after a solve: sum over nodes of |K u - sum K u_partner| (N).
    static double coupling_force(const Region& R) {
        double total = 0.;
        if (R.coupleRhs.size() != 3 * R.couple.size() || R.u.size() != R.coupleRhs.size()) return 0.;
        for (std::size_t n = 0; n < R.couple.size(); ++n) {
            const auto& q = R.couple[n];
            if (q[0] == 0. && q[4] == 0. && q[8] == 0.) continue;
            const double a = R.u[3 * n], b = R.u[3 * n + 1], c = R.u[3 * n + 2];
            const Vec3 f{q[0] * a + q[1] * b + q[2] * c - R.coupleRhs[3 * n], q[3] * a + q[4] * b + q[5] * c - R.coupleRhs[3 * n + 1],
                         q[6] * a + q[7] * b + q[8] * c - R.coupleRhs[3 * n + 2]};
            total += norm(f);
        }
        return total;
    }

    // S16. The face-corner weight of corner ``c`` of piece ``p`` on the face normal to ``a`` (0 when not coupled).
    static double couple_weight(const Piece& p, int c, int a) {
        const int f = 2 * a + hex8::CORNER[c][a];
        if (!((p.coupledFaces >> f) & 1u)) return 0.;
        return p.coupleW[static_cast<std::size_t>(4 * f + 2 * hex8::CORNER[c][(a + 1) % 3] + hex8::CORNER[c][(a + 2) % 3])];
    }

    void sum_support(Region& R, std::size_t n) const {
        auto& s = R.slide[n];
        s = {};
        if (R.couple.size() != R.slide.size()) R.couple.resize(R.slide.size());
        auto& cpl = R.couple[n];
        cpl = {};
        double muArea = 0., massKg = 0., weightKg = 0., firm = 0.;
        for (auto [slot, c] : R.incident[R.nodeSlot[n]]) {
            const auto& p = R.pieces[R.pieceIndex[slot]];
            massKg += p.massKg / 8.;
            weightKg += p.weightKg / 8.;
            firm += p.mu * static_cast<double>(p.count);
            for (const auto& b : p.bonds) {
                if (R.isField) {
                    const auto a = static_cast<std::size_t>(b.face / 2);
                    const double k = (b.slide ? R.in->slidingPenaltyRatio : R.in->tiedPenaltyRatio) * p.mu * b.area[c] / R.height[a];
                    const double nv[3] = {R.normal[a].x, R.normal[a].y, R.normal[a].z};
                    for (int i = 0; i < 3; ++i)
                        for (int j = 0; j < 3; ++j) s[3 * i + j] += b.slide ? k * nv[i] * nv[j] : i == j ? k : 0.;
                    continue;
                }
                const double k = b.area[c] * R.in->peelStiffnessNPerMm3;
                for (int i = 0; i < 3; ++i) s[4 * i] += k;
            }
            for (int a = 0; a < 3; ++a) {
                const unsigned face = 1u << (2 * a + hex8::CORNER[c][a]);
                const double area = (p.farFaces | p.slidingFaces | p.tiedFaces) & face ? face_area(R, p, a, hex8::CORNER[c][a]) : 0.;
                if (p.farFaces & face) muArea += p.mu * area / 4.;
                if (p.slidingFaces & face) {
                    const double k = R.in->slidingPenaltyRatio * p.mu * area / R.height[a] / 4.;
                    const Vec3 nn = R.normal[a];
                    const double nv[3] = {nn.x, nn.y, nn.z};
                    for (int i = 0; i < 3; ++i)
                        for (int j = 0; j < 3; ++j) s[3 * i + j] += k * nv[i] * nv[j];
                }
                if ((p.tiedFaces & face) && R.in->peelRevision == 1 && !R.isField) {
                    const double k = R.in->tiedPenaltyRatio * p.mu * area / R.height[a] / 4.;
                    for (int i = 0; i < 3; ++i) s[4 * i] += k;
                }
                // S16: K = kt w I + (kn - kt) w n n^T, w the corner's share of the coupled area (mm^2).
                if (const double w = couple_weight(p, c, a); w > 0.) {
                    const Vec3 nn = R.normal[a];
                    const double nv[3] = {nn.x, nn.y, nn.z};
                    for (int i = 0; i < 3; ++i)
                        for (int j = 0; j < 3; ++j)
                            cpl[3 * i + j] += (coupleKn - coupleKt) * w * nv[i] * nv[j] + (i == j ? coupleKt * w : 0.);
                }
            }
        }
        R.nodeMassKg[n] = massKg;
        R.nodeWeightKg[n] = weightKg;
        R.nodeFirm[n] = firm;
        R.robin[n] = muArea > 0. ? R.in->robinCoefficient * muArea / support_distance(R, n) : 0.;
    }

    // The distance of the far field's support, from the centre of the moving box. Failure 7: at most that of the box's
    // own corner, which matters only while the support follows the box: the tissue around a resting tool sagged by up to
    // 1 mm when the box had stayed with the tool taken away.
    static double support_distance(const Region& R, std::size_t n) {
        const double r = std::max(norm(R.nodeRest[n] - R.support_centre()), R.edgeMax);
        return R.support ? std::min(r, std::max(norm(R.half), R.edgeMax)) : r;
    }

    // Failure 7: the far field's support is centred on the moving box. When the box goes from one hand's tool to the
    // other's, the support of displaced tissue follows over about a second; at once, the whole opening moved in a tick.
    void ease_support(Region& R) const {
        const bool first = !R.support;   // the revision was chosen while the region was active
        if (first) R.support = R.centre;
        const Vec3 way = R.centre - *R.support;
        if (!R.topoValid || (!first && norm(way) == 0.)) return;
        const bool seen = peak_displacement(R.u) > RECOVERED_MM;
        R.support = seen && norm(way) > .1 ? *R.support + .05 * way : R.centre;
        for (std::size_t n = 0; n < R.nodeLattice.size(); ++n) sum_support(R, n);
        R.atRest = R.atRest && ((!seen && still_sheet(R)) || held_layer(R));
    }

    void node_terms(Region& R) const {
        const std::size_t N = R.nodeLattice.size();
        R.nodeRest.resize(N);
        R.robin.resize(N);
        R.slide.resize(N);
        R.nodeMassKg.resize(N);
        R.nodeWeightKg.resize(N);
        R.nodeFirm.resize(N);
        R.incident.resize(std::max(N, R.incident.size()));
        for (auto& list : R.incident) list.clear();
        for (const auto& p : R.pieces)
            for (int c = 0; c < 8; ++c) R.incident[R.nodeSlot[p.nodes[c]]].emplace_back(p.slot, c);
        for (std::size_t n = 0; n < N; ++n) {
            R.nodeRest[n] = node_rest(R, R.nodeLattice[n]);
            sum_support(R, n);
        }
    }

    void derive(Region& R, const MaterialGrid& grid, bool peelOnly = false) {
        // A declaration may have kept exactly the old pieces (and their non-dense slot numbers).
        R.pieceIndex.assign(std::max(R.pieces.size(), R.pieceIndex.size()), -1);
        for (std::size_t p = 0; p < R.pieces.size(); ++p) {
            R.pieceIndex[R.pieces[p].slot] = static_cast<int>(p);
            auto& piece = R.pieces[p];
            if (!peelOnly) {
                support_faces(R, grid, piece);
            } else if (!piece.bonds.empty()) {
                // Peel revision 2 builds tiedFaces exclusively from these bonds. A release
                // only removes entries. All surviving face weights keep their original order.
                auto& bonds = piece.bonds;
                bonds.erase(std::remove_if(bonds.begin(), bonds.end(), [&](const auto& bond) {
                    return R.releasedTies.count(bond.cell) != 0;
                }), bonds.end());
                piece.tiedFaces = 0;
                for (const auto& b : bonds) piece.tiedFaces |= 1u << b.face;
            }
        }
        R.nodeSlot.resize(R.nodeLattice.size());
        std::iota(R.nodeSlot.begin(), R.nodeSlot.end(), 0);
        node_terms(R);
        components(R);
        R.topoValid = true;
        R.embValid = false;
        R.solverTopo = false;
    }

    void components(Region& R) const {
        const std::size_t N = R.nodeLattice.size();
        // Components (union of the nodes of each piece).
        std::vector<std::int32_t> up(N);
        std::iota(up.begin(), up.end(), 0);
        const auto find = [&](std::int32_t x) {
            while (up[static_cast<std::size_t>(x)] != x) x = up[static_cast<std::size_t>(x)] = up[static_cast<std::size_t>(up[static_cast<std::size_t>(x)])];
            return x;
        };
        for (const auto& p : R.pieces)
            for (int c = 1; c < 8; ++c) {
                auto a = find(p.nodes[0]), b = find(p.nodes[static_cast<std::size_t>(c)]);
                if (a != b) up[static_cast<std::size_t>(std::max(a, b))] = std::min(a, b);
            }
        R.component.assign(N, 0);
        std::vector<std::int32_t> label(N, -1);
        std::int32_t count = 0;
        for (std::size_t n = 0; n < N; ++n) {
            const auto r = find(static_cast<std::int32_t>(n));
            if (label[static_cast<std::size_t>(r)] < 0) label[static_cast<std::size_t>(r)] = count++;
            R.component[n] = label[static_cast<std::size_t>(r)];
        }

        R.elements = 0;
        for (std::size_t i = 0; i < R.pieces.size(); ++i)
            if (!i || R.pieces[i].gid != R.pieces[i - 1].gid) ++R.elements;
        // Empty elements do not survive in an automatic region's archive. Drop them here too,
        // so a restore after a cut cannot create or suppress a subsequent decision.
        if (R.automatic && R.elements != static_cast<std::int64_t>(R.candidates.size())) {
            R.candidates.clear();
            for (const auto& piece : R.pieces)
                if (R.candidates.empty() || R.candidates.back() != piece.gid) R.candidates.push_back(piece.gid);
        }
        R.compNodes.assign(static_cast<std::size_t>(count), {});
        R.compPieces.assign(static_cast<std::size_t>(count), {});
        for (std::size_t n = 0; n < N; ++n) R.compNodes[static_cast<std::size_t>(R.component[n])].push_back(static_cast<std::int32_t>(n));
        for (std::size_t p = 0; p < R.pieces.size(); ++p)
            R.compPieces[static_cast<std::size_t>(R.component[static_cast<std::size_t>(R.pieces[p].nodes[0])])].push_back(static_cast<std::int32_t>(p));
        static_components(R);
    }

    void static_components(Region& R) const {
        if (R.isField) hold_loose(R);
        R.componentStatic.assign(R.compNodes.size(), 0);
        for (std::size_t n = 0; n < R.nodeLattice.size(); ++n) {
            const auto& s = R.slide[n];
            const bool coupled = !R.coupleLabel.empty() && n < R.couple.size() &&
                                 (R.couple[n][0] > 0. || R.couple[n][4] > 0. || R.couple[n][8] > 0.);
            if (R.robin[n] > 0. || s[0] > 0. || s[4] > 0. || s[8] > 0. || coupled) R.componentStatic[static_cast<std::size_t>(R.component[n])] = 1;
        }
    }
