// What a free piece of soft tissue may not enter (separation revision 4, attach.hpp). Included once by rigid.cpp.
//
// WALLS. Bone and whatever else is no soft tissue, and tissue at least ten times as stiff as the piece (dura and scalp beside
// brain or tumour). Revision 3 lets a piece into them as into soft tissue, by the depth to the nearest empty sample: that depth
// is never more than half the wall's own thickness and turns round in its middle, so a pull of 8 mN drew a piece through bone.
//
// LAW. Against a wall a piece has two shapes.
//   Its CORE never enters one. The core is the piece without a layer of ALLOWANCE = 1/6 of its own thickness on every side,
// rounded down to whole samples (the thickness at a sample: the largest cube of the piece that holds it). It takes part in the
// continuous collision pass of rigid.cpp like a bone chip, so no speed and no pull carries it through, and a wall is never
// deeper in the piece than that layer (at a corner, sqrt(3) times that along the diagonal). A piece under 1.5 mm has no such
// layer at the 0.25 mm pitch and is as stiff as a chip.
//   The LAYER gives way. A wall sample that stands in it bears, by the piece's modulus E: E on its own face (0.0625 mm2) as soon
// as it is 0.01 mm in (implicit all the way, so it lets go of what comes out faster than 0.01 mm a substep), and besides that the elastic foundation of rigid_yield.hpp. So a piece lies on bone and not in it (a
// 4 mm cube, which weighs 41 Pa on its face, 0.0004 mm deep), and a pull of a few mN draws it 1/6 of its thickness in.
//   WHAT THE ALLOWANCE STANDS FOR (ASSUMED 1/6 a side, 1/3 in all). Brain is nearly incompressible, so a piece pressed flat grows
// wider: its volume goes aside. Its resistance rises steeply: a block with the exponent -19 of human cortex (Budday et al.
// 2017, the law of the jaws, grasp.hpp) bears 117 kPa per 333 Pa of shear modulus at 1/3 of compression, so the whole 1 N of
// the forceps presses 9 mm2 of it no further. That wall of the law is the core. Unconfined samples have been pressed to such
// strains without breaking (Miller and Chinzei 1997, swine brain, up to 50 %).
//   WHAT THIS LEAVES OUT. The drawn shape does not change: where a piece is squeezed the layer is drawn in the bone, by no more
// than the allowance, and the volume it gives up there appears nowhere. A piece that would come through a narrow gap by growing
// long does not come through. What its own weight flattens is not modelled (4 % of a 4 mm cube).
//
// REACH. The samples that can touch are sought once and kept while the two have moved against each other by less than 0.25 mm
// and the fixed material is the same (Reach). Each is then looked at in full, so the result does not depend on when the search was
// made (work().lookups counts).
//
// REST. Bodies that press on each other come to rest together: a heap sleeps when each body in it has moved by less than
// 0.2 mm/s for 0.05 s and something that does not move (anatomy, a tool, a sleeping body) bears it. One that is held or still
// moves keeps it awake. Revision 3 asks 0.001 mm a tick of each by itself, whatever it lies on, so the last one to move wakes its
// neighbours again and again, and two that the collision budget stopped against each other slept in mid-air. A sleeping body
// wakes when an awake one touches it.
//
// OUT OF THE FIELD. Beyond the grid there is nothing to fall on. A free piece that has left it with its whole bounding sphere is
// held where it is, asleep, until something takes it. Before, it fell for ever.

namespace {

constexpr int ALLOWANCE = 6;                   // a layer of 1/6 of the thickness on every side
constexpr double WALL_RATIO = .1;              // a wall gives way less than this share of what the piece does
constexpr double SKIN_MM = .01;
constexpr double REACH_MM = .25;
constexpr double QUIET_MM_PER_S = .2;

// Of samples in a box (1: there): how many layers down each one is, by the largest of the three axes, 1 at the surface.
std::vector<int> layers_of(const std::vector<unsigned char>& there, const Index& n) {
    const auto at = [&](std::int64_t i, std::int64_t j, std::int64_t k) { return (i*n[1]+j)*n[2]+k; };
    std::vector<int> d(there.size());
    for (int pass = 0; pass < 2; ++pass)
        for (std::int64_t a = 0; a < n[0]; ++a) for (std::int64_t b = 0; b < n[1]; ++b) for (std::int64_t c = 0; c < n[2]; ++c) {
            const auto i = pass ? n[0]-1-a : a, j = pass ? n[1]-1-b : b, k = pass ? n[2]-1-c : c;
            auto& mine = d[at(i,j,k)];
            if (!there[at(i,j,k)]) { mine = 0; continue; }
            int least = pass ? mine-1 : 1 << 20;
            for (int x = -1; x <= 1; ++x) for (int y = -1; y <= 1; ++y) for (int z = -1; z <= 1; ++z) {
                if (x*9+y*3+z >= 0) continue;                    // the thirteen that this pass has been to
                const auto u = i+(pass ? -x : x), v = j+(pass ? -y : y), w = k+(pass ? -z : z);
                const bool in = u >= 0 && v >= 0 && w >= 0 && u < n[0] && v < n[1] && w < n[2];
                least = std::min(least,in ? d[at(u,v,w)] : 0);
            }
            mine = least+1;
        }
    return d;
}

// Which samples lie in a cube of ``side`` samples that is all there.
std::vector<unsigned char> in_cubes(const std::vector<unsigned char>& there, const Index& n, int side) {
    const std::int64_t stride[] = {n[1]*n[2],n[2],1};
    auto out = there;
    for (bool grow : {false,true}) for (int axis = 0; axis < 3; ++axis) {
        // Shrink: the ``side`` samples from here on along the axis are all there. Grow: one of those that end here is.
        const auto from = out;
        for (std::int64_t i = 0; i < n[0]; ++i) for (std::int64_t j = 0; j < n[1]; ++j) for (std::int64_t k = 0; k < n[2]; ++k) {
            const Index p{i,j,k};
            if (p[axis]) continue;
            const auto line = i*stride[0]+j*stride[1]+k;
            std::int64_t run = grow ? side : 0;                  // of what is there; since the last one that was
            for (std::int64_t q = 0; q < n[axis]; ++q) {
                const auto here = grow ? q : n[axis]-1-q;
                const bool is = from[line+here*stride[axis]];
                run = grow ? (is ? 0 : run+1) : (is ? run+1 : 0);
                out[line+here*stride[axis]] = grow ? run < side : run >= side;
            }
        }
    }
    return out;
}

// Of trilinear values between nodes: they differ by no more than the way between two points and this (by the pitch).
double wander(const Scene& scene) { return norm((1./GRID_N)*scene.spacing()); }

}  // namespace

// Is material of ``label`` a wall to this piece?
bool Rigid::wall(const Lump& l, std::uint16_t label) const {
    const double other = yielding_->give[label];
    return other < WALL_RATIO*l.mean;          // -1: no soft tissue
}

void Rigid::carve(Lump& l) const {
    const auto& grid = *world_.find<MaterialGrid>();
    const auto sp = world_.scene().spacing();
    const double largest = std::max({sp.x,sp.y,sp.z}), least = std::min({sp.x,sp.y,sp.z});
    l.mean = 0.;
    for (double g : l.give) l.mean += g/l.give.size();
    Index lo = grid.index(l.bits.begin()->first), hi = lo;
    for (const auto& [cell,bits] : l.bits) {
        const auto c = grid.index(cell);
        for (int a = 0; a < 3; ++a) lo[a] = std::min(lo[a],c[a]), hi[a] = std::max(hi[a],c[a]);
    }
    const Index n{GRID_N*(hi[0]-lo[0]+1),GRID_N*(hi[1]-lo[1]+1),GRID_N*(hi[2]-lo[2]+1)};
    std::vector<unsigned char> there(n[0]*n[1]*n[2],0);
    const auto at = [&](std::int64_t cell, int s) {
        const auto c = grid.index(cell);
        return ((GRID_N*(c[0]-lo[0])+s/16)*n[1]+GRID_N*(c[1]-lo[1])+(s/4)%4)*n[2]+GRID_N*(c[2]-lo[2])+s%4;
    };
    for (const auto& [cell,bits] : l.bits) for (int s = 0; s < GRID_SAMPLES; ++s) there[at(cell,s)] = (bits >> s)&1u;
    const auto depth = layers_of(there,n);
    auto kept = there;
    for (int layer = 1; ; ++layer) {
        const int side = static_cast<int>(std::ceil(layer*ALLOWANCE*largest/least-1e-9));
        if (side > std::min({n[0],n[1],n[2]})) break;
        const auto thick = in_cubes(there,n,side);
        bool any = false;
        for (std::size_t i = 0; i < kept.size(); ++i) if (thick[i]) {
            any = true;
            if (depth[i] <= layer) kept[i] = 0;
        }
        if (!any) break;
    }
    std::vector<CellBits> cells;
    for (const auto& [cell,bits] : l.bits) {
        std::uint64_t left = 0;
        for (int s = 0; s < GRID_SAMPLES; ++s) if (kept[at(cell,s)]) left |= std::uint64_t(1) << s;
        if (left) cells.push_back({cell,left});
    }
    l.core = voxel_parts(world_.scene(),grid,cells,true);
    for (auto& s : l.core) s.box.centre = s.box.centre-l.centre;
}

// The same sums as column by column in ``bear``: of every hit f = across u + (normal - across) (u.n) n, u = v + w x arm.
void Rigid::gathered(const std::vector<Hit>& hits, std::array<double,36>& hold) {
    double a = 0., ar[3]{}, arr[6]{}, nn[6]{}, nc[9]{}, cc[6]{};
    constexpr int R[] = {0,0,0,1,1,2}, C[] = {0,1,2,1,2,2};
    for (const auto& h : hits) {
        const double r[] = {h.arm.x,h.arm.y,h.arm.z}, n[] = {h.n.x,h.n.y,h.n.z}, b = h.normal-h.across;
        const auto t = cross(h.arm,h.n);
        const double c[] = {t.x,t.y,t.z};
        a += h.across;
        for (int i = 0; i < 3; ++i) ar[i] += h.across*r[i];
        for (int i = 0; i < 6; ++i) {
            arr[i] += h.across*r[R[i]]*r[C[i]];
            nn[i] += b*n[R[i]]*n[C[i]];
            cc[i] += b*c[R[i]]*c[C[i]];
        }
        for (int i = 0; i < 9; ++i) nc[i] += b*n[i/3]*c[i%3];
    }
    const double square = arr[0]+arr[3]+arr[5];
    for (int i = 0; i < 6; ++i) {
        const int r = R[i], c = C[i];
        hold[6*r+c] = nn[i]+(r == c ? a : 0.);
        hold[6*(r+3)+c+3] = cc[i]-arr[i]+(r == c ? square : 0.);
        hold[6*c+r] = hold[6*r+c];
        hold[6*(c+3)+r+3] = hold[6*(r+3)+c+3];
    }
    // a (w x r) as a matrix on w: [0 z -y; -z 0 x; y -x 0] of r.
    const double skew[] = {0.,ar[2],-ar[1],-ar[2],0.,ar[0],ar[1],-ar[0],0.};
    for (int i = 0; i < 9; ++i) hold[6*(i/3)+3+i%3] = hold[6*(3+i%3)+i/3] = nc[i]+skew[i];
}

// The candidates of this pair, sought again when one has moved by REACH_MM against the other or material has changed.
// ``relative``: s in the frame of t.
const Rigid::Reach& Rigid::reach(std::pair<std::uint32_t,std::uint32_t> key, std::uint64_t revision, const Pose& relative, double radius,
                                 const std::function<void(std::vector<std::pair<Vec3,double>>&)>& seek) {
    auto& r = yielding_->reaches[key];
    const double turn = 2.*std::sqrt(std::max(0.,1.-dot4(r.turn,relative.quaternion)*dot4(r.turn,relative.quaternion)));
    if (r.valid && r.revision == revision && norm(relative.position-r.origin)+turn*radius < REACH_MM) return r;
    r = {true,revision,relative.position,relative.quaternion,{}};
    seek(r.at);
    ++work_.searches;
    return r;
}

// A piece (``s``, of two the smaller) and what its samples are looked up in: the fixed material or the other piece.
struct Rigid::Meeting {
    RigidBody *s, *t;
    const Lump* of = nullptr;
    Depth* depth = nullptr;
    Depth::Bits bits;
    Pose frame;                                // of what is looked into: the map from the world to its rest place
    Vec3 origin, ex, ey, ez;
    const Reach* near = nullptr;
    Depth::At look(Vec3 p) const { return depth->at(origin+p.x*ex+p.y*ey+p.z*ez,bits); }
};

Rigid::Meeting Rigid::meet(RigidBody& a, RigidBody* other) {
    const auto& scene = world_.scene();
    const auto& grid = *world_.find<MaterialGrid>();
    Meeting m{&a,other};
    if (m.t && lump(*m.t)->volume < lump(*m.s)->volume) std::swap(m.s,m.t);
    const auto& of = *(m.of = lump(*m.s));
    Vec3 rest;
    if (m.t) {
        auto& in = yielding_->lumps.at(m.t->id);
        if (!in.depth) in.depth = std::make_unique<Depth>(scene);
        m.depth = in.depth.get();
        m.bits = [&in](std::int64_t cell) { const auto it = in.bits.find(cell); return it == in.bits.end() ? 0 : it->second; };
        m.frame = m.t->pose;
        rest = in.centre;
    } else {
        const auto* bed = grid.bed(a.id);
        m.depth = &yielding_->fixed.try_emplace(bed ? a.id : 0,scene).first->second;
        m.bits = [&grid,bed](std::int64_t cell) {
            return grid.owner(cell) || (bed && std::binary_search(bed->begin(),bed->end(),cell)) ? 0 : grid.mask(cell);
        };
    }
    const auto back = conjugate(m.frame.quaternion);
    const Pose relative{rotate(back,m.s->pose.position-m.frame.position),qmul(back,m.s->pose.quaternion)};
    const auto lattice = [&](Vec3 local) {
        const auto v = scene.to_voxel(rest+relative.position+rotate(relative.quaternion,local));
        return Vec3{GRID_N*v.x+1.5,GRID_N*v.y+1.5,GRID_N*v.z+1.5};
    };
    m.origin = lattice({});
    m.ex = lattice({1,0,0})-m.origin;
    m.ey = lattice({0,1,0})-m.origin;
    m.ez = lattice({0,0,1})-m.origin;
    const double pitch = 2.*m.depth->half();
    m.near = &reach({m.s->id,m.t ? m.t->id : 0},m.t ? 0 : grid.revision(),relative,m.s->radius,[&](auto& out) {
        const double margin = REACH_MM+wander(scene), corner = .5*norm(scene.spacing())+margin;
        for (std::size_t c = 0; c < of.cells.size(); ++c) {
            ++work_.lookups;
            if (corner+pitch < m.depth->reach()-pitch && m.look(of.cells[c].second).mm < -(corner+pitch)) continue;
            const auto end = c+1 < of.cells.size() ? of.cells[c+1].first : of.at.size();
            work_.lookups += end-of.cells[c].first;
            for (auto i = of.cells[c].first; i < end; ++i) if (m.look(of.at[i]).mm > -(.5*pitch+margin)) out.push_back({of.at[i],of.give[i]});
        }
    });
    work_.lookups += m.near->at.size();
    return m;
}

// The contact of soft tissue with soft tissue: of ``a`` with the fixed material or with another piece. The law of press_flat.
void Rigid::touch(RigidBody& a, RigidBody* other, double h) {
    const auto& grid = *world_.find<MaterialGrid>();
    const auto m = meet(a,other);
    const auto& of = *m.of;
    const double layer = .59*std::cbrt(of.volume), pitch = 2.*m.depth->half(), dV = of.volume/of.at.size();
    std::vector<Hit> hits;
    double total = 0.;
    for (const auto& [p,give] : m.near->at) {
        const auto d = m.look(p);
        if (d.mm <= -.5*pitch || d.cell < 0 || (!m.t && wall(of,grid.label(d.cell)))) continue;
        const double other_ = std::max(0.,yielding_->give[grid.label(d.cell)]);
        const double soft = layer*(other_ > 0. ? 2. : 1.), left = 1.-std::min(.95,std::max(0.,d.mm)/soft);
        const double q = dV/(layer*(give+other_)*left*left), part = std::min(1.,d.mm/pitch+.5);
        const double k = (part < 1. ? q/pitch : 0.)+(d.mm > 0. && left > .05 ? part*2.*q/(soft*left) : 0.);
        hits.push_back({rotate(m.s->pose.quaternion,p),m.t ? rotate(m.frame.quaternion,d.out) : d.out,part*q,k});
        total += k;
    }
    bear(*m.s,m.t,hits,total,h);
}

bool Rigid::touching(RigidBody& a, RigidBody& b, double band) {
    const auto m = meet(a,&b);
    return std::any_of(m.near->at.begin(),m.near->at.end(),[&](const auto& s) { return m.look(s.first).mm > -(m.depth->half()+band); });
}

// The contact of the piece's layer with a wall: the wall's samples in the piece.
void Rigid::lean(RigidBody& a, double h) {
    const auto& scene = world_.scene();
    const auto& grid = *world_.find<MaterialGrid>();
    auto& of = yielding_->lumps.at(a.id);
    if (!of.depth) of.depth = std::make_unique<Depth>(scene);
    const Depth::Bits bits = [&of](std::int64_t cell) { const auto it = of.bits.find(cell); return it == of.bits.end() ? 0 : it->second; };
    const auto back = conjugate(a.pose.quaternion);
    const auto lattice = [&](Vec3 x) {
        const auto v = scene.to_voxel(of.centre+rotate(back,x-a.pose.position));
        return Vec3{GRID_N*v.x+1.5,GRID_N*v.y+1.5,GRID_N*v.z+1.5};
    };
    const auto look = [&](Vec3 x) { ++work_.lookups; return of.depth->at(lattice(x),bits); };
    const double layer = .59*std::cbrt(of.volume), pitch = 2.*of.depth->half();
    const double dV = of.volume/of.at.size(), face = std::pow(dV,2./3.);
    const auto& near = reach({a.id,a.id},grid.revision(),a.pose,a.radius,[&](auto& out) {
        const double margin = REACH_MM+wander(scene), corner = .5*norm(scene.spacing())+margin;
        Index lo, hi;
        auto wide = a;
        wide.radius += REACH_MM;
        anatomy_box(wide,0.,lo,hi);
        for (auto cell : grid.cells_with_material(lo,hi)) {
            if (grid.owner(cell) || !wall(of,grid.label(cell))) continue;
            const auto c = grid.index(cell);
            if (corner+pitch < of.depth->reach()-pitch &&
                look(scene.to_ras({double(c[0]),double(c[1]),double(c[2])})).mm < -(corner+pitch)) continue;
            const auto mask = grid.mask(cell);
            for (int s = 0; s < GRID_SAMPLES; ++s) if ((mask >> s)&1u) {
                const auto x = grid.sample_centre(cell,s);
                if (look(x).mm > -(.5*pitch+margin)) out.push_back({x,0.});
            }
        }
    });
    std::vector<Hit> hits;
    double total = 0.;
    for (const auto& [x,unused] : near.at) {
        const auto d = look(x);
        const double in = d.mm+.5*pitch;
        if (in <= 0. || d.cell < 0) continue;
        const double give = yielding_->give[grid.label(d.cell)], left = 1.-std::min(.95,std::max(0.,d.mm)/layer);
        const double q = dV/(layer*give*left*left), part = std::min(1.,in/pitch);
        const double stiff = face/(give*SKIN_MM);
        const double k = stiff+(part < 1. ? q/pitch : 0.)+(d.mm > 0. && left > .05 ? part*2.*q/(layer*left) : 0.);
        hits.push_back({x-a.pose.position,-1.*rotate(a.pose.quaternion,d.out),stiff*std::min(in,SKIN_MM)+part*q,k});
        total += k;
    }
    bear(a,nullptr,hits,total,h);
}

bool Rigid::beyond(const RigidBody& b) const {
    if (!walls() || b.cells.empty()) return false;
    const auto& scene = world_.scene();
    const auto v = scene.to_voxel(b.pose.position);
    const auto& n = scene.shape();
    const auto& sp = scene.spacing();
    const double x[] = {v.x,v.y,v.z}, r[] = {b.radius/sp.x,b.radius/sp.y,b.radius/sp.z};
    for (int a = 0; a < 3; ++a) if (x[a]+r[a] < -.5 || x[a]-r[a] > double(n[a])-.5) return true;
    return false;
}

// Sleeping bodies that an awake one touches wake, before the tick moves anything: what they lie on may be on its way out. Of a
// pair with a bone chip only the bounding spheres are compared, and only one that moves wakes the other.
void Rigid::stir() {
    std::vector<RigidBody*> awake;
    for (auto& [id,b] : bodies_) if (dynamic(b) && !b.asleep) awake.push_back(&b);
    for (std::size_t i = 0; i < awake.size(); ++i) for (auto& [id,b] : bodies_) {
        const auto& a = *awake[i];
        if (!dynamic(b) || !b.asleep || norm(b.pose.position-a.pose.position) >= b.radius+a.radius+WAKE_BAND) continue;
        if (lumps_.count(id) && lumps_.count(a.id) ? !touching(*awake[i],b,WAKE_BAND)
                                                   : norm(a.velocity)+norm(a.omega())*a.radius < QUIET_MM_PER_S) continue;
        b.asleep = false;
        b.quietSeconds = 0.;
        awake.push_back(&b);
    }
}

// Which bodies the law of rest is for: free material. What else is loose (an instrument) keeps the rule of revision 3.
bool Rigid::rests(const RigidBody& b) const { return walls() && dynamic(b) && !b.cells.empty(); }

void Rigid::come_to_rest(const std::map<std::uint32_t,Pose>& start, double dt) {
    constexpr double QUIET_SECONDS = .05;
    const auto* grid = world_.find<MaterialGrid>();
    std::map<std::uint32_t,std::uint32_t> heap;                 // to one of its pieces
    const std::function<std::uint32_t(std::uint32_t)> root = [&](std::uint32_t id) {
        const auto it = heap.find(id);
        return it == heap.end() || it->second == id ? id : it->second = root(it->second);
    };
    std::set<std::uint32_t> met, onGrid, borne;                  // borne: by something that is no moving body
    const auto moves = [&](std::uint32_t id) { const auto it = bodies_.find(id); return it != bodies_.end() && dynamic(it->second); };
    for (const auto& j : impulses_) {
        met.insert({j.a,j.b});
        if (!j.b) onGrid.insert(j.a);
        if (moves(j.a) && moves(j.b)) heap[root(j.a)] = root(j.b);
        else borne.insert({j.a,j.b});
    }
    struct Heap { bool still = true, borne = false; };
    std::map<std::uint32_t,Heap> heaps;
    for (auto& [id,b] : bodies_) if (dynamic(b)) {
        auto& h = heaps[root(id)];
        if (b.asleep) { h.borne = true; continue; }
        const auto held = drives_.lower_bound({id,LEFT});
        const bool driven = held != drives_.end() && held->first.first == id;
        if (!rests(b)) { h.still = false; continue; }
        if (beyond(b)) {
            h.still = false;
            if (driven) continue;
            b.velocity = b.momentum = {};
            b.gridSupport = b.softSupport = false;
            b.asleep = true;
            continue;
        }
        const auto it = start.find(id);
        const auto from = it == start.end() ? b.pose : it->second;
        const double turn = 2.*std::acos(std::min(1.,std::abs(dot4(from.quaternion,b.pose.quaternion))));
        const bool carried = loaded_.count(id) != 0;
        const bool still = !driven && (carried || met.count(id)) && it != start.end() &&
                           norm(b.pose.position-from.position)+turn*b.radius <= QUIET_MM_PER_S*dt;
        b.quietSeconds = still ? b.quietSeconds+dt : 0.;
        h.borne |= carried || borne.count(id);
        h.still &= b.quietSeconds >= QUIET_SECONDS && (!onGrid.count(id) || !grid || grid_supported(b,*grid));
    }
    for (auto& [id,b] : bodies_) {
        if (!rests(b) || b.asleep) continue;
        const auto& h = heaps.at(root(id));
        if (!h.still || !h.borne) continue;
        b.gridSupport = onGrid.count(id) != 0;
        b.softSupport = loaded_.count(id);
        supportedAt_.erase(id);
        if (b.gridSupport && grid) supportedAt_[id] = grid->revision();
        b.asleep = true;
        b.velocity = b.momentum = {};
    }
}
