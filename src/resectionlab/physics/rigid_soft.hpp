// Body-soft revision 4: free bodies load the tissue they land on and are stopped by it.
// Part of rigid.cpp, not a standalone header: rigid.cpp includes it once, after its collision helpers.
//
// One body, two ways, chosen by inertia. A body whose M/dt² is at least LIGHT times the stiffness E h of the softest layer's
// element is an unknown of the tissue's own implicit step (BodyProjection, soft_linear.hpp): the step moves tissue and body to
// the end of the tick together, so a heavy instrument on brain neither gives the tissue more energy than it brings nor rings.
// Everything lighter (a fleck), a hinged body, and every body in a tick in which a moving hand reaches one, is advanced by the
// rigid collision pass against the tissue's displaced surface, and what it gave that surface is the tissue's load.
//
// ROWS (heavy). One row per half cell and side, at the mean of its nearest open sub-samples, in the geometry of first touch within
// the tick. A row is as stiff as that patch of a tool's contact, and at most ROW_INERTIA times as stiff as the inertia it stops:
// a stiffer penalty changes nothing but the linear system's condition. Bone, and tissue of a region solved later in the tick, enter the same step as fixed supports
// (``ContactRow::fixed``), so a tool that lies half on bone loads the brain with its share. The force on a region is counted once,
// in that region's own solve; what bone carries is taken from the last. Coulomb friction as in revision 2.
//
// HAND-OVER. In the collision pass the displaced surface is a set of points: the tissue's own open sub-samples, for a loaded body
// BACKING_MM behind where the solve puts it (the rows hold it, the points catch what another body or a tool adds). Every impulse a point takes is
// a load on that material point in the tissue's next solve (the same tick's when a hand forced the bodies first), and so is the
// momentum of a body the work budget stopped, so what the body loses the tissue receives. The loads are Soft's point loads, archived with them. A sleeping body is its last loads: a dead weight
// its region can rest under. It wakes when tissue that carries it is cut or moves SUPPORT_WAKE_MM from it.
//
// A body too faint to dent the softest layer by BACKING_MM does not make tissue deformable. It rests on what is not deformable there as
// on bone, and loads what is.
//
// LIMITS. Restitution on tissue is what the implicit step returns at the tick's length: a stiff layer's millisecond rebound is
// not resolved and the impact is inelastic. An impact step that does not converge is solved again without the bodies, which then
// take the light way in that tick (counted, ``rejected_impacts``). What a stopped body loses is handed on as force, not as moment,
// and not for a hinged body. The work is not bounded: a long instrument across a head makes the tissue along all of it deformable
// (docs/simulator-qualification/03-qualification-status-q1.md, P3b).

namespace {
constexpr double LIGHT = .1;
constexpr double ROW_INERTIA = 1000.;     // a body resting on one row overlaps it by g dt² / 1000: 6 um at 40 Hz
constexpr double BACKING_MM = .1;         // the soft-overlap gate
constexpr double LEVEL_MM = .02;          // samples of a row's patch this level with its nearest share the row
constexpr int ROWS = 2;                   // rows along a cell's edge: with one the slope of a dent overlapped by .1 mm inside a cell
constexpr double SUPPORT_TILE_MM = 4.;    // one fixed row per tile and side
constexpr double TOUCHING_MM = 1e-4;      // a body on bone stands within this of it when the tick begins

// The retained sub-samples of a static cell that border a void.
std::uint64_t open_samples(const MaterialGrid& grid, const std::array<std::int64_t,3>& sh, std::int64_t cell) {
    const auto [i,j,k] = grid.index(cell);
    const auto kept = [&](std::int64_t a, std::int64_t b, std::int64_t c) -> std::uint64_t {
        if (a<0 || b<0 || c<0 || a>=sh[0] || b>=sh[1] || c>=sh[2]) return 0;
        const auto n = grid.cell_of(a,b,c);
        return grid.owner(n) ? 0 : grid.mask(n);
    };
    const auto m = kept(i,j,k);
    if (!m) return 0;
    constexpr std::uint64_t B0=0x000f000f000f000fULL, B3=B0<<12, C0=0x1111111111111111ULL, C3=C0<<3;
    return m & ~(((m>>16)|(kept(i+1,j,k)<<48)) & ((m<<16)|(kept(i-1,j,k)>>48)) &
        (((m>>4)&~B3)|((kept(i,j+1,k)&B0)<<12)) & (((m<<4)&~B0)|((kept(i,j-1,k)&B3)>>12)) &
        (((m>>1)&~C3)|((kept(i,j,k+1)&C0)<<3)) & (((m<<1)&~C0)|((kept(i,j,k-1)&C3)>>3)));
}

// The parts' axes (a box's centre) and the largest radius about them.
double axes_of(const std::vector<Solid>& parts, const Pose& pose, std::vector<std::pair<Vec3,Vec3>>& out) {
    double radius = 0.;
    for (const auto& s : parts) {
        const auto p = posed_part(s,pose);
        if (s.kind == SolidKind::Box) out.emplace_back(p.box.centre,p.box.centre);
        else out.emplace_back(p.capsule.a,p.capsule.b);
        radius = std::max(radius,s.kind == SolidKind::Box ? norm(p.box.half) : p.capsule.radius);
    }
    return radius;
}

int side_of(Vec3 n) {
    const double v[]{n.x,n.y,n.z};
    int axis = 0;
    for (int d = 1; d < 3; ++d) if (std::abs(v[d]) > std::abs(v[axis])) axis = d;
    return 2*axis+(v[axis] < 0.);
}
}  // namespace

bool Rigid::light(const RigidBody& b, double dt) const {
    const auto* soft = world_.find<Soft>();
    const auto& sp = world_.scene().spacing();
    double least = INFINITY;
    for (std::size_t r = 0; soft && r < soft->region_count(); ++r) {
        const auto& in = soft->region_input(static_cast<int>(r));
        least = std::min(least,*std::min_element(in.youngPa.begin(),in.youngPa.end())*1e-6*in.cellsPerElement*std::min({sp.x,sp.y,sp.z}));
    }
    return .001*b.mass/(dt*dt) < LIGHT*least;
}

// A body whose arrest within the tick could not dent the softest layer by the overlap gate (Hertz, a ball of its radius): it asks
// for no deformable tissue.
bool Rigid::faint(const RigidBody& b, double dt) const {
    const auto* soft = world_.find<Soft>();
    double least = INFINITY;
    for (std::size_t r = 0; soft && r < soft->region_count(); ++r) {
        const auto& in = soft->region_input(static_cast<int>(r));
        least = std::min(least,*std::min_element(in.youngPa.begin(),in.youngPa.end())*1e-6/(1.-in.poissonRatio*in.poissonRatio));
    }
    const double load = b.mass*(norm(world_.gravity())+.001*norm(b.velocity)/dt);
    return 9.*load*load < 16.*least*least*b.radius*BACKING_MM*BACKING_MM*BACKING_MM;
}

void Rigid::press_bodies(Soft& soft, int region, double dt, std::vector<ContactRow>& rows) {
    const auto& grid = *world_.find<MaterialGrid>();
    const auto* contact = world_.find<Contact>();
    const auto& scene = world_.scene();
    const auto& in = soft.region_input(region);
    const auto& sp = scene.spacing();
    const double margin = contact->parameters().rowMarginMm, ds = std::min({sp.x,sp.y,sp.z})/GRID_N;
    double inst = 1.;
    for (auto [ratio,tau] : in.prony) inst += ratio;
    const double penalty = GRID_N*GRID_N/double(ROWS*ROWS)*contact->parameters().penaltyCoefficient*inst**std::max_element(in.youngPa.begin(),in.youngPa.end())*1e-6*ds;
    const double scale = .001/(dt*dt), cell = .5*norm(Vec3{sp.x,sp.y,sp.z});
    struct Near { Vec3 rest, at; int region; std::array<std::int64_t,3> tile; double gap = 0., predicted = 0.; Vec3 n, arm; };
    for (auto& [id,b] : bodies_) {
        if (!dynamic(b) || b.asleep || linked(id) || light(b,dt)) continue;
        // Nothing in the way: the end velocity, with what regions solved before gave the body.
        const Vec3 travel = dt*(b.velocity+(1000.*dt)*(world_.gravity()+(1./b.mass)*b.force));
        const Vec3 omega = b.omega()+b.apply_inverse((1e6*dt)*b.torque);
        const double reach = norm(travel)+std::min(2.,dt*norm(omega))*b.radius;
        std::vector<std::pair<Vec3,Vec3>> axes;
        const double radius = axes_of(b.parts,b.pose,axes);
        std::vector<Near> near;
        const auto gather = [&](int r) {
            std::vector<std::int64_t> cells;
            soft.cells_near(r,axes,radius+reach+margin+cell,cells);
            std::vector<Vec3> rest;
            const auto first = near.size();
            for (auto c : cells) {
                if (!contact->soft_active(c,r,soft,grid)) continue;
                const auto ijk = grid.index(c);
                for (auto bits = open_samples(grid,scene.shape(),c); bits; bits &= bits-1) {
                    const int q = __builtin_ctzll(bits), part = GRID_N/ROWS;
                    rest.push_back(grid.sample_centre(c,q));
                    near.push_back({rest.back(),{},r,{ROWS*ijk[0]+q/16/part,ROWS*ijk[1]+q/4%4/part,ROWS*ijk[2]+q%4/part}});
                }
            }
            const auto at = soft.deformed(r,rest);
            for (std::size_t i = 0; i < at.size(); ++i) near[first+i].at = at[i];
        };
        gather(region);
        const auto local = [&](const Near& p, const Pose& pose, Vec3& n) {
            return surface_gap(b.parts,rotate(conjugate(pose.quaternion),p.at-pose.position),n);
        };
        const auto distant = [&](const Near& p) { Vec3 n; return local(p,b.pose,n) > reach+margin; };
        near.erase(std::remove_if(near.begin(),near.end(),distant),near.end());
        if (near.empty()) continue;      // this region has no part in it
        for (int r = region+1; r < static_cast<int>(soft.region_count()); ++r) gather(r);
        std::set<std::int64_t> stiff;
        const auto& m = scene.inverse();
        for (const auto& [a,c] : axes) {
            const int count = std::max(1,static_cast<int>(std::ceil(norm(c-a)/8.)));
            for (int i = 0; i < count; ++i) {
                const Vec3 p = scene.to_voxel(a+((i+.5)/count)*(c-a));
                const double at[]{p.x,p.y,p.z};
                Index lo, hi;
                bool inside = true;
                for (int d = 0; d < 3; ++d) {
                    const double w = (.5*norm(c-a)/count+radius+reach+margin)*norm(Vec3{m[4*d],m[4*d+1],m[4*d+2]})+.5;
                    lo[d] = std::max<std::int64_t>(0,static_cast<std::int64_t>(std::floor(at[d]-w)));
                    hi[d] = std::min<std::int64_t>(scene.shape()[d]-1,static_cast<std::int64_t>(std::ceil(at[d]+w)));
                    inside &= hi[d] >= lo[d];
                }
                if (inside) for (auto n : grid.cells_with_material(lo,hi))
                    if (!grid.owner(n) && !contact->any_soft_active(n,&soft,grid)) stiff.insert(n);
            }
        }
        for (auto c : stiff) for (auto bits = open_samples(grid,scene.shape(),c); bits; bits &= bits-1) {
            const auto p = grid.sample_centre(c,__builtin_ctzll(bits));
            near.push_back({p,p,-1,{}});
        }
        near.erase(std::remove_if(near.begin(),near.end(),distant),near.end());
        // The geometry of first touch. A tangent taken at the start of a fall of 12 mm stands far outside the body that lands.
        double s = 0.;
        const auto posed = [&](double f) { return Pose{b.pose.position+f*travel,unit(qmul(exponential((f*dt)*omega),b.pose.quaternion))}; };
        if (reach > margin) for (int k = 0; k < 32 && s < 1.; ++k) {
            const auto pose = posed(s);
            double least = INFINITY;
            Vec3 n;
            for (const auto& p : near) least = std::min(least,local(p,pose,n));
            if (least <= .25*margin) break;
            s = std::min(1.,s+(least-.125*margin)/reach);
        }
        const auto pose = posed(s);
        std::map<std::tuple<int,std::array<std::int64_t,3>,int>,std::vector<const Near*>> tiles;
        for (auto& p : near) {
            Vec3 n;
            p.gap = local(p,pose,n);
            p.n = rotate(pose.quaternion,n);
            p.arm = p.at-pose.position;
            p.predicted = p.gap-(1.-s)*dot(p.n,travel+dt*cross(omega,p.arm));
            if (std::min(p.gap,p.predicted) > margin || !any_nonzero(p.n)) continue;
            const bool fixed = p.region != region;
            if (fixed) p.tile = {static_cast<std::int64_t>(std::floor(p.at.x/SUPPORT_TILE_MM)),static_cast<std::int64_t>(std::floor(p.at.y/SUPPORT_TILE_MM)),
                                 static_cast<std::int64_t>(std::floor(p.at.z/SUPPORT_TILE_MM))};
            tiles[{fixed,p.tile,side_of(p.n)}].push_back(&p);
        }
        if (tiles.empty() || std::get<0>(tiles.begin()->first)) continue;      // sorted: tiles of this region come first
        auto metric = std::make_shared<ImpactMetric>();
        metric->id = id;
        metric->friction = b.friction;
        metric->yielding = true;
        const auto start = b.pose;
        b.pose = pose;           // response() at first touch
        for (int i = 0; i < 3; ++i) {
            metric->metric[i][i] = b.mass*scale;
            const Vec3 axis{double(i==0),double(i==1),double(i==2)};
            const auto col = scale*rotate(pose.quaternion,mul(b.inertia,rotate(conjugate(pose.quaternion),axis)));
            metric->metric[3][i+3] = col.x; metric->metric[4][i+3] = col.y; metric->metric[5][i+3] = col.z;
        }
        const auto begin = rows.size();
        std::vector<double> touches;
        for (const auto& [key,members] : tiles) {
            const bool fixed = std::get<0>(key);
            // The nearest at first touch. Where free motion would take them (6 mm of fall in a tick) says which faces up, not which is deepest.
            const auto* lead = *std::min_element(members.begin(),members.end(),[](auto* x, auto* y) { return x->gap < y->gap; });
            Vec3 rest = lead->rest, at = lead->at, n = lead->n;
            double predicted = lead->predicted, gap = lead->gap;
            if (!fixed) {
                Vec3 r, a, w;
                double mean = 0., touch = 0.;
                int count = 0;
                for (const auto* p : members) if (p->gap <= lead->gap+LEVEL_MM && dot(p->n,lead->n) > .9) {
                    r = r+p->rest; a = a+p->at; w = w+p->n; mean += p->predicted; touch += p->gap; ++count;
                }
                const auto centre = (1./count)*r;
                const auto side = soft.contact_support(region,centre).first;
                if (side >= 0 && side == soft.contact_support(region,lead->rest).first) {
                    rest = centre; at = (1./count)*a; n = unit(w); predicted = mean/count; gap = touch/count;
                }
            }
            const auto arm = at-pose.position;
            const double inertia = ROW_INERTIA*scale/dot(n,response(b,at,n));
            ContactRow row{rest,n,predicted-(fixed ? 0. : dot(n,at-rest)),fixed ? inertia : std::min(inertia,penalty),
                           false,metric,arm};
            row.fixed = fixed;
            if (b.friction > 0.) {
                const auto rel = (1./dt)*travel+cross(omega,arm)-(fixed ? Vec3{} : soft.velocity_at(region,{rest}).front());
                const auto slip = rel-dot(n,rel)*n;
                if (norm(slip) > 1e-9) {
                    row.tangent = unit(slip);
                    row.stickN = .001*norm(slip)/(dt*dot(row.tangent,response(b,at,row.tangent)));
                }
            }
            rows.push_back(row);
            touches.push_back(gap);
        }
        // The rows that carry a body are those it stands on already; one that arrives begins with the first it meets.
        const double first = *std::min_element(touches.begin(),touches.end()), level = first <= TOUCHING_MM ? TOUCHING_MM : first+.02;
        for (std::size_t i = 0; i < touches.size(); ++i) rows[begin+i].active = touches[i] <= level;
        b.pose = start;
    }
}

// Action and reaction row by row, so the two sides agree to the last bit whatever the solve's tolerance left.
void Rigid::react_bodies(int region, const std::vector<ContactRow>& rows, std::size_t begin, const std::vector<double>& forces) {
    std::set<std::uint32_t> seen;
    for (std::size_t i = begin; i < rows.size() && i < forces.size(); ++i) {
        const auto& row = rows[i];
        if (!row.impact) continue;
        const auto id = row.impact->id;
        if (seen.insert(id).second) stiff_.erase(id);       // the fixed supports of an earlier region's solve are superseded
        solved_.insert(id);
        const Vec3 load = std::max(0.,forces[i])*row.normal+row.drag;
        if (!any_nonzero(load)) continue;
        loaded_.insert(id);
        const Vec3 moment = -.001*cross(row.arm,load);
        if (row.fixed) {
            auto& [f,t] = stiff_[id];
            f = f-load;
            t = t+moment;
            continue;
        }
        auto& b = bodies_.at(id);
        b.force = b.force-load;
        b.torque = b.torque+moment;
        softLoad_ = softLoad_+load;
        given_[id].push_back({region,{0,row.rest,load}});
    }
}

// The tissue's displaced open surface within reach of a body in this tick, as points.
void Rigid::lay_surface(const RigidBody& b, double dt) {
    const auto& soft = *world_.find<Soft>();
    const auto& grid = *world_.find<MaterialGrid>();
    const auto* contact = world_.find<Contact>();
    const auto& scene = world_.scene();
    const auto& sp = scene.spacing();
    const bool held = solved_.count(b.id) != 0;
    const double reach = dt*(norm(b.velocity)+(1000.*dt)*norm(world_.gravity()+(1./b.mass)*b.force)+
                             norm(b.omega()+b.apply_inverse((1e6*dt)*b.torque))*b.radius)+contact->parameters().rowMarginMm;
    // Where the solve put a loaded body at the end of the tick: its points stand behind that pose and the present one.
    const Vec3 turn = dt*(b.omega()+b.apply_inverse((1e6*dt)*b.torque));
    const Pose end = held ? Pose{b.pose.position+dt*(b.velocity+(1000.*dt)*(world_.gravity()+(1./b.mass)*b.force)),
                                 unit(qmul(exponential(turn),b.pose.quaternion))} : b.pose;
    // A hand moves the bodies before the solve: what the rows left within the gate is not pushed out in one step.
    const double forgive = held ? INFINITY : early_ && !light(b,dt) ? BACKING_MM : 0.;
    std::vector<std::pair<Vec3,Vec3>> axes;
    const double radius = axes_of(b.parts,b.pose,axes);
    double thinnest = INFINITY;
    for (const auto& s : b.parts) thinnest = std::min(thinnest,s.kind == SolidKind::Box ? std::min({s.box.half.x,s.box.half.y,s.box.half.z}) : s.capsule.radius);
    anatomy_.erase(b.id);
    Surface patch;
    for (int r = 0; r < static_cast<int>(soft.region_count()); ++r) {
        std::vector<std::int64_t> cells;
        soft.cells_near(r,axes,radius+reach+.5*norm(Vec3{sp.x,sp.y,sp.z}),cells);
        std::vector<Vec3> rest;
        for (auto c : cells) {
            if (!contact->soft_active(c,r,soft,grid)) continue;
            const bool whole = grid.mask(c) == GRID_FULL && thinnest >= .5*std::min({sp.x,sp.y,sp.z});
            for (auto bits = open_samples(grid,scene.shape(),c); bits; bits &= bits-1) {
                const int q = __builtin_ctzll(bits), x = q/16, y = q/4%4, z = q%4;
                if (whole && (x%2 != y%2 || y%2 != z%2)) continue;     // four to a cell face, half a cell apart
                rest.push_back(grid.sample_centre(c,q));
            }
        }
        const auto at = soft.deformed(r,rest);
        for (std::size_t i = 0; i < at.size(); ++i) {
            Vec3 n;
            const double gap = surface_gap(b.parts,rotate(conjugate(b.pose.quaternion),at[i]-b.pose.position),n);
            if (gap > reach) continue;
            const double depth = held ? std::max(-gap,-surface_gap(b.parts,rotate(conjugate(end.quaternion),at[i]-end.position),n)) : -gap;
            const auto p = at[i]+((held ? BACKING_MM : 0.)+std::clamp(depth,0.,forgive))*rotate(end.quaternion,n);
            patch.samples.push_back({SolidKind::Capsule,{p,p,0.},{}});
            patch.origin.emplace_back(r,rest[i]);
            checks_.push_back({b.id,at[i]});
        }
    }
    if (patch.samples.empty()) surfaces_.erase(b.id);
    else surfaces_[b.id] = std::move(patch);
}

// The start of a rigid pass: what the last solve left for the bodies, and the surface they meet.
void Rigid::meet_tissue(double dt) {
    auto* soft = world_.find<Soft>();
    if (!soft) return;
    for (auto& [id,b] : bodies_) {
        if (!dynamic(b)) continue;
        entered_[id] = b.mass*b.velocity;
        if (b.asleep) {
            // One that a moving body can wake within this tick must find its support there.
            if (std::any_of(bodies_.begin(),bodies_.end(),[&,&b=b](const auto& o) {
                    const auto& a = o.second;
                    return dynamic(a) && !a.asleep && norm(a.pose.position-b.pose.position) <=
                        a.radius+b.radius+dt*(norm(a.velocity)+1000.*dt*norm(world_.gravity()))+SUPPORT_WAKE_MM; })) lay_surface(b,dt);
            continue;
        }
        if (!early_ && slept_.count(id)) {
            // Woken after the solve in which its dead weight was the tissue's load: that load is its reaction in this tick.
            for (const auto& [region,load] : soft->body_loads(id)) {
                b.force = b.force-load.force;
                b.torque = b.torque-.001*cross(soft->deformed(region,{load.rest}).front()-b.pose.position,load.force);
                loaded_.insert(id);
            }
        }
        if (const auto it = stiff_.find(id); it != stiff_.end()) {
            b.force = b.force+it->second.first;
            b.torque = b.torque+it->second.second;
        }
        entered_[id] = entered_[id]+(1000.*dt)*(b.mass*world_.gravity()+b.force);
        lay_surface(b,dt);
    }
}

// The end of a rigid pass: the impulses the surface's points took become the tissue's loads.
void Rigid::hand_over(double dt) {
    auto* soft = world_.find<Soft>();
    if (!soft) return;
    std::map<std::uint32_t,std::map<std::size_t,Vec3>> took;
    std::map<std::uint32_t,std::pair<Vec3,double>> lost;       // N of the frozen bodies, and what else than tissue pushed them
    for (auto id : frozen_) if (entered_.count(id) && !linked(id)) lost[id] = {(.001/dt)*(entered_.at(id)-bodies_.at(id).mass*bodies_.at(id).velocity),0.};
    for (const auto& j : impulses_) {
        if (const auto l = lost.find(j.a); l != lost.end()) l->second.first = l->second.first+(1./dt)*j.impulseNs;
        if (const auto l = lost.find(j.b); l != lost.end()) l->second.first = l->second.first-(1./dt)*j.impulseNs;
    }
    for (const auto& j : impulses_) if (!j.b) {
        const auto patch = surfaces_.find(j.a);
        if (patch == surfaces_.end()) continue;
        double best = .05;
        std::size_t at = 0;
        for (std::size_t i = 0; i < patch->second.samples.size(); ++i) {
            const double d = norm(patch->second.samples[i].capsule.a-j.point);
            if (d < best) { best = d; at = i; }
        }
        if (best < .05) took[j.a][at] = took[j.a][at]-(1./dt)*j.impulseNs;
        else if (const auto l = lost.find(j.a); l != lost.end()) l->second.second += norm(j.impulseNs)/dt;
    }
    // A body the work budget stopped was stopped by what it touches: the points it stands on take the momentum no impulse recorded.
    for (const auto& [id,l] : lost) if (const auto patch = surfaces_.find(id); patch != surfaces_.end() && any_nonzero(l.first)) {
        const auto& b = bodies_.at(id);
        double least = INFINITY, tissue = 0.;
        std::vector<double> gaps;
        for (const auto& s : patch->second.samples) {
            Vec3 n;
            gaps.push_back(surface_gap(b.parts,rotate(conjugate(b.pose.quaternion),s.capsule.a-b.pose.position),n));
            least = std::min(least,gaps.back());
        }
        const auto on = [&](double gap) { return gap <= std::max(least,WAKE_BAND); };
        for (const auto& [i,f] : took[id]) tissue += norm(f);
        const double share = l.second > 0. ? tissue/(tissue+l.second) : 1.;
        const auto count = std::count_if(gaps.begin(),gaps.end(),on);
        for (std::size_t i = 0; i < gaps.size(); ++i) if (on(gaps[i])) took[id][i] = took[id][i]+(share/count)*l.first;
    }
    for (const auto& [id,b] : bodies_) {
        if (b.asleep && slept_.count(id)) continue;       // its dead weight stays
        auto& given = given_[id];                         // of the rows, delivered in the solve before this pass
        if (!early_ && !(b.asleep && dynamic(b))) given.clear();
        if (const auto t = took.find(id); t != took.end()) {
            const auto& patch = surfaces_.at(id);
            for (const auto& [i,f] : t->second) {
                given.push_back({patch.origin[i].first,{0,patch.origin[i].second,f}});
                softLoad_ = softLoad_+f;
            }
        }
        // Before the solve what the last tick left is still to be delivered as well; a sleeper's dead weight is not.
        std::vector<BodyLoad> loads = given;
        if (early_ && !slept_.count(id))
            for (const auto& l : soft->body_loads(id)) loads.push_back(l);
        soft->set_body_loads(id,loads);
    }
}

// After the solve that delivered an early pass's loads: a body that fell asleep keeps them as its weight, the others start anew.
void Rigid::delivered() {
    auto* soft = world_.find<Soft>();
    if (!soft) return;
    for (const auto& [id,b] : bodies_) if (!(b.asleep && slept_.count(id)))
        soft->set_body_loads(id,b.asleep ? given_[id] : std::vector<BodyLoad>{});
}

// Whether what carries a sleeping body was cut or moved away from it.
bool Rigid::unsettled(const RigidBody& b) const {
    const auto* soft = world_.find<Soft>();
    const auto& grid = *world_.find<MaterialGrid>();
    if (!soft) return false;
    for (const auto& [region,load] : soft->body_loads(b.id)) {
        const auto v = world_.scene().to_voxel(load.rest);
        const auto c = grid.cell_of(static_cast<std::int64_t>(std::floor(v.x+.5)),static_cast<std::int64_t>(std::floor(v.y+.5)),
                                    static_cast<std::int64_t>(std::floor(v.z+.5)));
        if (!grid.mask(c) || grid.owner(c)) return true;
        Vec3 n;
        const auto at = soft->deformed(region,{load.rest}).front();
        if (std::abs(surface_gap(b.parts,rotate(conjugate(b.pose.quaternion),at-b.pose.position),n)) > SUPPORT_WAKE_MM) return true;
    }
    return false;
}

// Whether a moving hand can meet a free body in this tick.
bool Rigid::hand_reaches(double dt) const {
    for (int slot : {LEFT, RIGHT}) {
        const auto& h = world_.hands().hand[slot];
        if (!h.inserted || start_[slot].instrument != h.instrument) continue;
        const auto end = world_.tool_pose(slot);
        const auto from = start_[slot].pose;
        const auto parts = assembly(world_.tool_shape(slot),from,h.aperture(world_.tool_shape(slot)));
        const double turn = norm(logarithm(qmul(end.quaternion,conjugate(from.quaternion))));
        double lever = 0.;
        for (const auto& p : parts) lever = std::max({lever,norm(p.capsule.a-from.position),norm(p.capsule.b-from.position)});
        const double sweep = norm(end.position-from.position)+turn*lever;
        for (const auto& [id,b] : bodies_) if (dynamic(b)) {
            const double bound = sweep+dt*(norm(b.velocity)+1000.*dt*norm(world_.gravity())+norm(b.omega())*b.radius)*(b.asleep ? 0. : 1.)+WAKE_BAND;
            for (const auto& x : parts) {
                if (norm(closest(b.pose.position,x.capsule.a,x.capsule.b)-b.pose.position) > b.radius+x.capsule.radius+bound) continue;
                for (const auto& y : b.parts) if (separation(x,posed_part(y,b.pose)).distance <= bound) return true;
            }
        }
    }
    return false;
}
