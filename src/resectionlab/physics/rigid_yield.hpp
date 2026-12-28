// A free piece of soft tissue gives way where it touches (separation revision 3, attach.hpp). Included once by rigid.cpp.
//
// LAW. Two bodies of which at least one is soft tissue overlap where in life they would be pressed flat. Over the overlap each
// carries the pressure p = d / C, d the depth along the normal, C = L (1/E1 + 1/E2) the compliance of the two layers that are
// squeezed, 1/E = 0 for what is no soft tissue (bone, a vessel, a blade's plate): an elastic foundation (Johnson, Contact
// Mechanics, 1985, 4.3) with the volume integral of a pressure field (Elandt et al., A pressure field model for fast, robust
// approximation of net contact force and moment between nominally rigid objects, IROS 2019). E is the equilibrium modulus of
// the scene's soft region. L = 0.59 cbrt(V) of the smaller piece makes a flat face of it as stiff as an elastic half space
// under a flat punch of its half width a: F = 2 E a d / (1 - nu^2), nu = 1/2. A layer cannot be squeezed away: the pressure
// grows as d / (C (1 - d/D)), D the thickness of the soft layers, so nothing passes through.
//   It presses and never holds back, and it is damped to come to rest without a bounce (ASSUMED: critical damping). Coulomb
// friction with the pieces' coefficient, regularised below 0.01 mm/s. Backward Euler in every substep, with the grip that holds
// the body (RigidBody::held).
//   Before: stiff boxes on stiff boxes. A piece 1 mm wider than its way out never moved, whatever the pull. And two pieces of the
// prepared head that came free with their stepped faces 1 mm in each other ran the collision pass into its work budget, which
// stands a body still for the tick: the jaws drew 519 mN on a 0.2 mN piece that met nothing but 0.1 mN.
//   Not modelled: the piece keeps its drawn shape (the overlap is what would be flattened), the fixed tissue stands at its
// rest place and is not loaded (as under bodySoftRevision 1), moduli are the slow ones. Tools, planes and bodies that are not
// soft meet a piece as before.
//
// DEPTH. Of a point in material: the distance to the nearest empty sample less half a pitch, outside it the same to the nearest
// full one, negative; on the lattice of samples, linear between them, up to 8 samples. Kept in tiles of 4 x 4 x 4 cells, made
// when a point first falls into one, dropped when a cell within reach is edited. Derived, never archived.

namespace {

class Depth {
public:
    using Bits = std::function<std::uint64_t(std::int64_t)>;
    struct At { double mm = -1e300; Vec3 out; std::int64_t cell = -1; };

    Depth(const Scene& scene) : shape_(scene.shape()), pitch_((1./GRID_N)*scene.spacing()) {
        const auto& m = scene.affine();
        const double p[] = {pitch_.x,pitch_.y,pitch_.z};
        for (int i = 0; i < 3; ++i) axes_[i] = (1./(GRID_N*p[i]))*Vec3{m[i],m[4+i],m[8+i]};
    }
    double half() const { return .5*std::min({pitch_.x,pitch_.y,pitch_.z}); }
    double reach() const { return 2.*R*half(); }
    void clear() { tiles_.clear(); last_ = nullptr; }
    void drop(std::int64_t cell) {
        last_ = nullptr;
        const std::array<std::int64_t,3> c{cell/(shape_[1]*shape_[2]),cell/shape_[2]%shape_[1],cell%shape_[2]};
        std::array<std::int64_t,3> t;
        for (t[0] = tile(4*c[0]-R-1); t[0] <= tile(4*c[0]+3+R); ++t[0])
            for (t[1] = tile(4*c[1]-R-1); t[1] <= tile(4*c[1]+3+R); ++t[1])
                for (t[2] = tile(4*c[2]-R-1); t[2] <= tile(4*c[2]+3+R); ++t[2]) tiles_.erase(t);
    }
    // ``x`` in samples: sample s of cell c is at 4 c + s along each axis.
    At at(Vec3 x, const Bits& bits) {
        const double q[] = {x.x,x.y,x.z};
        std::array<std::int64_t,3> t;
        std::array<int,3> n;
        std::array<double,3> f;
        for (int k = 0; k < 3; ++k) {
            const double low = std::floor(q[k]);
            const auto i = static_cast<std::int64_t>(low);
            t[k] = tile(i);
            n[k] = static_cast<int>(i-N*t[k]);
            f[k] = q[k]-low;
        }
        if (!last_ || t != key_) {
            auto it = tiles_.find(t);
            if (it == tiles_.end()) it = tiles_.emplace(t,make(t,bits)).first;
            last_ = &it->second;
            key_ = t;
        }
        const auto& d = *last_;
        if (d.empty()) return {};
        At a;
        a.mm = 0.;
        double slope[3]{}, most = -1.;
        for (int c = 0; c < 8; ++c) {
            const int b[] = {c >> 2,(c >> 1)&1,c&1};
            const double v = d[((n[0]+b[0])*M+n[1]+b[1])*M+n[2]+b[2]];
            double w[3];
            for (int k = 0; k < 3; ++k) w[k] = b[k] ? f[k] : 1.-f[k];
            a.mm += w[0]*w[1]*w[2]*v;
            for (int k = 0; k < 3; ++k) slope[k] += (b[k] ? v : -v)*w[(k+1)%3]*w[(k+2)%3];
            if (v > 0. && v*w[0]*w[1]*w[2] > most) {
                most = v*w[0]*w[1]*w[2];
                a.cell = ((N*t[0]+n[0]+b[0])/4*shape_[1]+(N*t[1]+n[1]+b[1])/4)*shape_[2]+(N*t[2]+n[2]+b[2])/4;
            }
        }
        const Vec3 g = (slope[0]/pitch_.x)*axes_[0]+(slope[1]/pitch_.y)*axes_[1]+(slope[2]/pitch_.z)*axes_[2];
        a.out = (-1./std::max(norm(g),.5))*g;
        return a;
    }

private:
    static constexpr int N = 4*GRID_N, M = N+1, R = 8, W = M+2*R;
    static std::int64_t tile(std::int64_t sample) { return sample >= 0 ? sample/N : -((N-1-sample)/N); }
    std::vector<float> make(const std::array<std::int64_t,3>& t, const Bits& bits) const {
        // The window of the tile's nodes and R samples about them. None: no material in reach of the tile.
        std::vector<unsigned char> full(W*W*W,0);
        bool any = false;
        const auto cell_of = [](std::int64_t s) { return s >= 0 ? s/GRID_N : -((GRID_N-1-s)/GRID_N); };
        const std::array<std::int64_t,3> lo{N*t[0]-R,N*t[1]-R,N*t[2]-R};
        for (auto i = cell_of(lo[0]); i <= cell_of(lo[0]+W-1); ++i) for (auto j = cell_of(lo[1]); j <= cell_of(lo[1]+W-1); ++j)
            for (auto k = cell_of(lo[2]); k <= cell_of(lo[2]+W-1); ++k) {
                if (i < 0 || j < 0 || k < 0 || i >= shape_[0] || j >= shape_[1] || k >= shape_[2]) continue;
                const auto mask = bits((i*shape_[1]+j)*shape_[2]+k);
                if (!mask) continue;
                for (int s = 0; s < GRID_SAMPLES; ++s) if ((mask >> s)&1u) {
                    const auto x = GRID_N*i+s/16-lo[0], y = GRID_N*j+(s/4)%4-lo[1], z = GRID_N*k+s%4-lo[2];
                    if (x < 0 || y < 0 || z < 0 || x >= W || y >= W || z >= W) continue;
                    full[(x*W+y)*W+z] = 1;
                    any = true;
                }
            }
        if (!any) return {};
        const auto in = squares(full,0), out = squares(full,1);
        std::vector<float> d(M*M*M);
        for (int i = 0; i < M; ++i) for (int j = 0; j < M; ++j) for (int k = 0; k < M; ++k) {
            const int at = ((i+R)*W+j+R)*W+k+R;
            d[(i*M+j)*M+k] = static_cast<float>(full[at] ? std::sqrt(in[at])-half() : half()-std::sqrt(out[at]));
        }
        return d;
    }
    // Of every node of the tile the squared distance to the nearest one of that kind, axis by axis.
    std::vector<float> squares(const std::vector<unsigned char>& full, int kind) const {
        std::vector<float> a(full.size());
        for (std::size_t i = 0; i < a.size(); ++i) a[i] = full[i] == kind ? 0.f : static_cast<float>(reach()*reach());
        const int stride[] = {W*W,W,1};
        const double p[] = {pitch_.x,pitch_.y,pitch_.z};
        for (int axis = 2; axis >= 0; --axis) {
            auto b = a;
            float step[2*R+1];
            for (int s = -R; s <= R; ++s) step[s+R] = static_cast<float>(s*s*p[axis]*p[axis]);
            for (int i = axis < 0 ? R : 0; i < W; ++i) for (int j = axis < 1 ? R : 0; j < (axis < 1 ? R+M : W); ++j)
                for (int k = axis < 2 ? R : 0; k < (axis < 2 ? R+M : W); ++k) {
                    const int at = (i*W+j)*W+k, here = axis == 0 ? i : axis == 1 ? j : k;
                    float least = a[at];
                    if (least > 0.f) for (int s = std::max(-R,-here); s <= std::min(R,W-1-here); ++s)
                        least = std::min(least,a[at+s*stride[axis]]+step[s+R]);
                    b[at] = least;
                }
            a.swap(b);
        }
        return a;
    }
    std::array<std::int64_t,3> shape_;
    Vec3 pitch_;
    std::array<Vec3,3> axes_;
    std::map<std::array<std::int64_t,3>,std::vector<float>> tiles_;
    std::array<std::int64_t,3> key_{};         // the tile looked into last
    const std::vector<float>* last_ = nullptr;
};

}  // namespace

struct Rigid::Lump {
    std::vector<Vec3> at;                      // the samples from the centre of mass, in the body's frame
    std::vector<double> give;                  // 1/E of each, mm²/mN
    std::vector<std::pair<std::size_t,Vec3>> cells;   // the first sample and the middle of each source cell
    std::map<std::int64_t,std::uint64_t> bits;
    Vec3 centre;                               // the centre of mass at rest
    double volume = 0.;
    std::unique_ptr<Depth> depth;
    std::vector<Solid> core;                   // revision 4 (rigid_core.hpp): what never enters a wall, in the body's frame
    double mean = 0.;                          // the mean of ``give``
};

struct Rigid::Hit { Vec3 arm, n; double force, stiffness, normal = 0., across = 0.; };   // the last two: impulse per velocity

// Revision 4: the samples that can touch while the two have moved less than a margin from here (rigid_core.hpp).
struct Rigid::Reach {
    bool valid = false;
    std::uint64_t revision = 0;
    Vec3 origin;
    Quat turn;
    std::vector<std::pair<Vec3,double>> at;    // the samples, and what each gives or how stiff it is
};

struct Rigid::Yielding {
    std::map<std::uint32_t,Lump> lumps;        // bodies of soft tissue; none of samples: not one
    std::map<std::uint32_t,Depth> fixed;       // the fixed material; for a piece in its bed (grid.hpp) without the bed
    std::uint64_t revision = 0;
    std::vector<double> give;                  // by label, mm²/mN; -1: no soft tissue
    std::map<std::pair<std::uint32_t,std::uint32_t>,Reach> reaches;   // revision 4 (rigid_core.hpp)
};

Rigid::~Rigid() = default;

const Rigid::Lump* Rigid::lump(const RigidBody& b) {
    const auto* attach = world_.find<Attach>();
    const auto* soft = world_.scene().soft();
    if (b.cells.empty() || coupled() || !soft || !attach || attach->parameters().separationRevision < 3) return nullptr;
    if (!yielding_ || law_ != attach->parameters().separationRevision) {
        yielding_ = std::make_unique<Yielding>();
        anatomy_.clear();                      // derived, and under revision 4 of walls alone
        law_ = attach->parameters().separationRevision;
    }
    auto& y = *yielding_;
    if (y.give.empty()) {
        y.give.assign(65536,-1.);
        for (const auto& region : soft->regions) for (std::size_t i = 0; i < region.labels.size(); ++i)
            y.give[region.labels[i]] = 1000./region.youngPa[i];
    }
    const auto [it,fresh] = y.lumps.try_emplace(b.id);
    auto& l = it->second;
    if (!fresh) return l.at.empty() ? nullptr : &l;
    const auto& grid = *world_.find<MaterialGrid>();
    for (const auto& c : b.cells) if (y.give[grid.label(c.cell)] < 0.) return nullptr;
    Vec3 rest, here;
    double volume = 0.;
    for (const auto& s : b.parts) {            // the parts are the samples: the same centre of volume in both frames
        const double v = s.box.half.x*s.box.half.y*s.box.half.z;
        here = here+v*s.box.centre;
        volume += v;
    }
    here = (1./volume)*here;
    for (const auto& c : b.cells) {
        const auto ijk = grid.index(c.cell);
        l.cells.push_back({l.at.size(),world_.scene().to_ras({double(ijk[0]),double(ijk[1]),double(ijk[2])})});
        l.bits.emplace(c.cell,c.bits);
        for (int s = 0; s < GRID_SAMPLES; ++s) if ((c.bits >> s)&1u) {
            l.at.push_back(grid.sample_centre(c.cell,s));
            l.give.push_back(y.give[grid.label(c.cell)]);
            rest = rest+l.at.back();
        }
    }
    l.centre = (1./l.at.size())*rest-here;
    for (auto& p : l.at) p = p-l.centre;
    for (auto& [first,p] : l.cells) p = p-l.centre;
    l.volume = 8.*volume;
    if (walls()) carve(l);
    return &l;
}


// The contact of ``a`` with the fixed material, or with ``other``, over one substep.
void Rigid::press_flat(RigidBody& a, RigidBody* other, double h) {
    const auto& scene = world_.scene();
    const auto& grid = *world_.find<MaterialGrid>();
    auto* s = &a;                              // whose samples are looked at: of two pieces the smaller
    auto* t = other;
    if (t && lump(*t)->volume < lump(*s)->volume) std::swap(s,t);
    const auto& of = *lump(*s);
    Depth* depth = nullptr;
    Depth::Bits bits;
    Pose frame;                                // of what is looked into: the map from the world to its rest place
    Vec3 rest;
    if (t) {
        auto& in = yielding_->lumps.at(t->id);
        if (!in.depth) in.depth = std::make_unique<Depth>(scene);
        depth = in.depth.get();
        bits = [&in](std::int64_t cell) { const auto it = in.bits.find(cell); return it == in.bits.end() ? 0 : it->second; };
        frame = t->pose;
        rest = in.centre;
    } else {
        const auto* bed = grid.bed(a.id);
        depth = &yielding_->fixed.try_emplace(bed ? a.id : 0,scene).first->second;
        bits = [&grid,bed](std::int64_t cell) {
            return grid.owner(cell) || (bed && std::binary_search(bed->begin(),bed->end(),cell)) ? 0 : grid.mask(cell);
        };
    }
    const auto lattice = [&](Vec3 local) {
        const auto v = scene.to_voxel(rest+rotate(conjugate(frame.quaternion),s->pose.position-frame.position+local));
        return Vec3{GRID_N*v.x+1.5,GRID_N*v.y+1.5,GRID_N*v.z+1.5};
    };
    const auto turn = [&](Vec3 v) { return rotate(s->pose.quaternion,v); };
    const Vec3 origin = lattice({}), ex = lattice(turn({1,0,0}))-origin, ey = lattice(turn({0,1,0}))-origin,
               ez = lattice(turn({0,0,1}))-origin;
    const double layer = .59*std::cbrt(of.volume), pitch = 2.*depth->half(), dV = of.volume/of.at.size();
    std::vector<Hit> hits;
    double total = 0.;
    const double corner = .5*norm(scene.spacing());
    const auto look = [&](Vec3 p) { return depth->at(origin+p.x*ex+p.y*ey+p.z*ez,bits); };
    for (std::size_t c = 0; c < of.cells.size(); ++c) {
        // No sample of a cell whose middle is farther out than its corners is in anything.
        if (corner < depth->reach() && look(of.cells[c].second).mm < -(corner+pitch)) continue;
        const auto end = c+1 < of.cells.size() ? of.cells[c+1].first : of.at.size();
        for (auto i = of.cells[c].first; i < end; ++i) {
            const auto& p = of.at[i];
            const auto d = look(p);
            if (d.mm <= -.5*pitch || d.cell < 0) continue;
            const double other_ = std::max(0.,yielding_->give[grid.label(d.cell)]);
            const double soft = layer*(other_ > 0. ? 2. : 1.), left = 1.-std::min(.95,std::max(0.,d.mm)/soft);
            const double q = dV/(layer*(of.give[i]+other_)*left*left), part = std::min(1.,d.mm/pitch+.5);
            const double k = (part < 1. ? q/pitch : 0.)+(d.mm > 0. && left > .05 ? part*2.*q/(soft*left) : 0.);
            hits.push_back({turn(p),t ? rotate(frame.quaternion,d.out) : d.out,part*q,k});
            total += k;
        }
    }
    bear(*s,t,hits,total,h);
}

// What ``hits`` give ``a`` (and take from ``other``) over one substep.
void Rigid::bear(RigidBody& a, RigidBody* t, std::vector<Hit>& hits, double total, double h) {
    if (hits.empty()) return;
    auto* s = &a;
    pressed_.insert(s->id);
    if (t) pressed_.insert(t->id);
    // u: the velocity and spin of s relative to t at the centre of s. J = h f - h (h K + D) u' and u' = u + (response) J.
    const auto respond = [](const RigidBody& b, Vec3 arm, Vec3 f, Vec3 m) -> V6 {   // of b to an impulse at arm from its centre
        if (!dynamic(b)) return {};
        m = m+cross(arm,f);
        if (b.held) {
            const auto u = times(*b.held,plus({},f,m));
            return plus({},Vec3{u[0],u[1],u[2]}+cross(Vec3{u[3],u[4],u[5]},arm),{u[3],u[4],u[5]});
        }
        const auto w = b.apply_inverse(m);
        return plus({},(1./b.mass)*f+cross(w,arm),w);
    };
    const Vec3 back = t ? s->pose.position-t->pose.position : Vec3{};
    const Vec3 spin = s->omega()-(t ? t->omega() : Vec3{}), pace = s->velocity-(t ? speed(*t,s->pose.position) : Vec3{});
    const double mass = t && dynamic(*t) ? std::min(s->mass,t->mass) : s->mass;
    const double damping = 2.*std::sqrt(mass/total), mu = t ? std::sqrt(s->friction*t->friction) : s->friction;
    M6 inverse{};
    for (int j = 0; j < 6; ++j) {
        const Vec3 e{double(j%3 == 0),double(j%3 == 1),double(j%3 == 2)};
        auto u = respond(*s,{},j < 3 ? e : Vec3{},j < 3 ? Vec3{} : e);
        if (t) {
            const auto w = respond(*t,back,j < 3 ? e : Vec3{},j < 3 ? Vec3{} : e);
            for (int i = 0; i < 6; ++i) u[i] += w[i];
        }
        column(inverse,j,{u[0],u[1],u[2]},{u[3],u[4],u[5]});
    }
    const auto inertia = inverted(inverse);    // that the contact meets
    const auto before = times(inertia,plus({},pace,spin));
    V6 rhs{};
    Vec3 middle;
    double sum = 0.;
    for (const auto& c : hits) {
        rhs = plus(rhs,(h*c.force)*c.n,cross(c.arm,(h*c.force)*c.n));
        middle = middle+c.force*c.arm;
        sum += c.force;
    }
    // The laws hold for the velocity after the substep. Begin with every sample pressed and stuck, then let go what would pull and
    // let slide what would need more than friction has.
    constexpr double STICK = .01;              // mm/s
    constexpr int ROUNDS = 12;
    V6 borne{};
    // Revision 4 begins with the slip of the substep before (without this one's weight) where there was one: the rounds find a
    // slower or a faster one only a factor at a time, and begun as stuck a piece on a slope steeper than friction holds stood still.
    const Vec3 fell = t ? Vec3{} : h*world_.gravity()*1000.;
    for (auto& c : hits) {
        c.normal = h*(h+damping)*c.stiffness;
        double slip = STICK;
        if (walls()) {
            const auto v = pace-fell+cross(spin,c.arm);
            slip = std::max(slip,norm(v-dot(v,c.n)*c.n));
        }
        c.across = h*mu*c.force/slip;
    }
    for (int round = 0; ; ++round) {
        M6 hold{};
        if (walls()) gathered(hits,hold);
        else for (const auto& c : hits) for (int j = 0; j < 6; ++j) {
            const Vec3 e{double(j%3 == 0),double(j%3 == 1),double(j%3 == 2)}, moved = j < 3 ? e : cross(e,c.arm);
            const auto f = c.across*moved+((c.normal-c.across)*dot(moved,c.n))*c.n;
            column(hold,j,f,cross(c.arm,f));
        }
        auto all = inertia;
        for (int i = 0; i < 36; ++i) all[i] += hold[i];
        auto right = before;
        for (int i = 0; i < 6; ++i) right[i] += rhs[i];
        const auto after = times(inverted(all),right);
        borne = times(hold,after);
        if (round == ROUNDS) break;
        bool settled = true;
        for (auto& c : hits) {
            const auto v = Vec3{after[0],after[1],after[2]}+cross(Vec3{after[3],after[4],after[5]},c.arm);
            const double out = dot(v,c.n), whole = h*(h+damping)*c.stiffness;
            const double normal = out > 0. ? std::min(whole,h*c.force/out) : whole;
            const double across = mu*std::max(0.,h*c.force-normal*out)/std::max(norm(v-out*c.n),STICK);
            settled &= std::abs(normal-c.normal) <= 1e-3*c.normal && std::abs(across-c.across) <= 1e-3*c.across;
            c.normal = normal;
            c.across = across;
        }
        if (settled) break;
    }
    const Vec3 f{rhs[0]-borne[0],rhs[1]-borne[1],rhs[2]-borne[2]}, m{rhs[3]-borne[3],rhs[4]-borne[4],rhs[5]-borne[5]};
    const auto push = [&](RigidBody& b, Vec3 arm, Vec3 f_, Vec3 m_) {
        if (!dynamic(b)) return;
        const auto u = respond(b,arm,f_,m_);
        const Vec3 w{u[3],u[4],u[5]};
        const auto turning = b.omega()+w;
        b.velocity = b.velocity+Vec3{u[0],u[1],u[2]}-cross(w,arm);
        b.set_omega(turning);
        b.asleep = false;
        frozen_.erase(b.id);
    };
    push(*s,{},f,m);
    if (t) push(*t,back,-1.*f,-1.*m);
    ++work_.impulses;
    impulses_.push_back({s->id,t ? t->id : 0,s->pose.position+(1./sum)*middle,.001*f,!t});
}

void Rigid::press_pieces(double h) {
    const auto* grid = world_.find<MaterialGrid>();
    std::vector<RigidBody*> soft;
    bool awake = false;
    for (auto& [id,b] : bodies_) if (dynamic(b) && lump(b)) {
        soft.push_back(&b);
        awake |= !b.asleep;
    }
    if (!awake) return;
    auto& y = *yielding_;
    if (y.revision != grid->revision()) {
        const auto since = grid->changes_since(y.revision);
        for (auto& [id,depth] : y.fixed) {
            if (since.overflow) depth.clear();
            else for (const auto cell : since.cells) depth.drop(cell);
        }
        y.revision = grid->revision();
    }
    for (auto it = y.fixed.begin(); it != y.fixed.end();) it = !it->first || grid->bed(it->first) ? std::next(it) : y.fixed.erase(it);
    for (std::size_t i = 0; i < soft.size(); ++i) {
        auto& a = *soft[i];
        for (std::size_t j = i+1; j < soft.size(); ++j) {
            auto& b = *soft[j];
            const auto d = a.pose.position-b.pose.position;
            if ((a.asleep && b.asleep) || norm(d) >= a.radius+b.radius) continue;
            if (walls()) touch(a,&b,h);
            else press_flat(a,&b,h);
        }
        if (a.asleep || frozen_.count(a.id)) continue;
        if (walls()) { touch(a,nullptr,h); lean(a,h); }
        else press_flat(a,nullptr,h);
    }
}
