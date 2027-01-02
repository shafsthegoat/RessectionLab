// Region coupling, free pieces and exposure to failure.
// Part of soft.cpp, not a standalone header: soft.cpp includes it once, inside struct Soft::Impl, so the family still compiles as one
// unit with the same code and inlining.

    static double peak_displacement(const std::vector<double>& u) {
        double peak=0.;
        for (std::size_t i=0; i<u.size(); i+=3)
            peak=std::max(peak,norm(Vec3{u[i],u[i+1],u[i+2]}));
        return peak;
    }

    void commit_pair_field(Region& R, std::vector<double>& x, double dt, bool statics) {
        for (std::size_t i=0; i<x.size(); ++i) R.v[i]=statics ? 0. : (x[i]-R.u[i])/dt;
        std::vector<double> gamma;
        for (double tau : R.taus) gamma.push_back(tau/(tau+dt));
        if (!statics && !gamma.empty()) for (std::size_t i=0; i<R.pieces.size(); ++i) {
            double u[24];
            gather(R,R.pieces[i],x,u);
            hex8::prony_update(R.ref,R.rot[i],u,static_cast<int>(gamma.size()),gamma.data(),R.pieces[i].z.data());
        }
        R.history.insert(R.history.begin(),x);
        if (R.history.size()>HISTORY) R.history.resize(HISTORY);
        R.u.swap(x);
        R.report.maxDisplacementMm=peak_displacement(R.u);
        if (statics) embeddings(R); else exposure(R,dt,false);
    }

    // The two regions settle together. A static pass is a proximal solve,
    // with no elapsed time, dose, velocity or Maxwell update. Keep tools
    // aside until the first dynamic step, as for the regional settle.
    void settle_pair(Region& B, Region& D, const MaterialGrid& grid, Vec3 g, double dt,
                     const SoftParameters& params) {
        if (!B.settleDue && !D.settleDue) return;
        const auto weighted=[](const Region& R) {
            return std::any_of(R.nodeWeightKg.begin(),R.nodeWeightKg.end(),[](double w){return w!=0.;});
        };
        interface_points(D,B,grid);
        if (B.seam.empty() || !any_nonzero(g) || (!weighted(B) && !weighted(D))) {
            B.seam.clear(); D.seam.clear();
            for (auto* r : {&B,&D}) if (r->settleDue && !r->pieces.empty()) settle(*r,params,g,dt,&grid);
            return;
        }
        struct Initial {
            Region& r;
            Checkpoint fields;
            std::vector<Vec3> seen;
            std::map<std::int64_t, PointLoad> loads;
            std::map<std::int64_t, HoldSpring> holds;
            std::vector<ContactRow> rows;
            Initial(Region& r,bool keep):r(r),fields(r,false),seen(r.coupleSeen) {
                r.settleDue=false;
                r.settlePasses=0;
                r.settleStalledMm=0.;
                if (!keep) { loads.swap(r.loads); holds.swap(r.holds); rows.swap(r.contacts); }
            }
        };
        const auto start=now_ms();
        Initial left(B,unrelaxedSettle), right(D,unrelaxedSettle);
        const auto saved=released;
        double previous=std::numeric_limits<double>::infinity();
        bool ok=false;
        for (int i=0;i<SETTLE_PASSES;++i) {
            const auto b=B.u, d=D.u;
            ++B.settlePasses; ++D.settlePasses;
            if (!joint(B,D,grid,dt,g,params,true,true,std::min(1.,dt*std::pow(4.,i))) ||
                !B.report.converged || !D.report.converged) break;
            double change=0., peak=0.;
            for (const auto* r : {&B,&D}) {
                const auto& before=r==&B ? b : d;
                for (std::size_t j=0;j<before.size();++j) {
                    change=std::max(change,std::fabs(r->u[j]-before[j]));
                    peak=std::max(peak,std::fabs(r->u[j]));
                }
            }
            if (change<=std::max(1e-6*peak,SETTLE_FLOOR_MM)) {ok=true; break;}
            if (i>1 && change>=.99*previous) {
                B.settleStalledMm=D.settleStalledMm=change;
                // Only revision 4 accepts this bounded flicker. Both solves
                // converged on every pass, as required for a regional settle.
                if (params.failureRevision==4 && change<=FLICKER_MM) {
                    B.tickStallAccepted=D.tickStallAccepted=true;
                    ok=true;
                }
                break;
            }
            previous=change;
        }
        if (!ok) {
            released=saved;
            for (auto* a : {&left,&right}) {
                auto& r=a->r;
                a->fields.undo(r,false);
                r.coupleSeen.swap(a->seen);
                ++r.rejectedSettles;
                r.tickSettleRejected=r.awakeAfterRejection=true;
                reject_trial(r);
            }
            joint(B,D,grid,dt,g,params,true,true,dt);
        }
        for (auto* a : {&left,&right}) {
            auto& r=a->r;
            if (!unrelaxedSettle) {
                a->loads.swap(r.loads); a->holds.swap(r.holds); a->rows.swap(r.contacts);
                if (ok && !r.ratios.empty()) relax_fixed(r,std::vector<double>(r.ratios.size(),0.));
            }
            r.settleMaxMm=peak_displacement(r.u);
            r.settleMs=now_ms()-start;
            r.atRest=ok && r.mobile.empty();
            r.restHeld=r.restAdopt=false;
            r.report.settlePasses=r.settlePasses;
            r.report.settleMaxMm=r.settleMaxMm;
            r.report.settleMs=r.settleMs;
            r.report.settleStalledMm=r.settleStalledMm;
        }
    }

    // S16. Revision 2 couples the regions named brain and dura (each the other's partner). Toggling, or changing the
    // stiffness, re-derives every region's supports at its next sync and wakes it.
    static void coupling_labels(std::vector<Region>& all, unsigned revision, bool rederive) {
        int brain = -1, dura = -1;
        for (std::size_t i = 0; i < all.size(); ++i) {
            if (all[i].in->name == "brain") brain = static_cast<int>(i);
            if (all[i].in->name == "dura") dura = static_cast<int>(i);
        }
        for (std::size_t i = 0; i < all.size(); ++i) {
            auto& R = all[i];
            R.coupleLabel.clear();
            R.couplePartner = -1;
            R.paired = false;
            R.seam.clear();
            R.represented.clear();
            if (revision >= 2 && brain >= 0 && dura >= 0 && (int(i) == brain || int(i) == dura)) {
                R.paired = revision == 3;
                R.couplePartner = int(i) == brain ? dura : brain;
                R.coupleLabel.assign(R.sliding.size(), 0);
                for (auto l : all[static_cast<std::size_t>(R.couplePartner)].in->labels) R.coupleLabel[l] = 1;
            }
            if (rederive) {
                R.topoValid = false;
                R.pending.prepared = {};
                R.atRest = R.restHeld = R.restAdopt = false;
                R.coupleSeen.clear();
            }
        }
    }

    // Revision 4. Label 2 in this lookup denotes another deformable material, never a
    // rigid sliding plane. Geometry is copied into background topology preparations.
    static void layer_labels(std::vector<Region>& all, bool coupled) {
        for (auto& R : all) {
            std::fill(R.sliding.begin(), R.sliding.end(), 0);
            for (auto l : R.in->slidingLabels) R.sliding[l] = 1;
            if (coupled)
                for (const auto& B : all) if (&B != &R)
                    for (auto l : B.in->labels) R.sliding[l] = 2;
            R.topoValid = false;
            R.pending.prepared = {};
        }
    }

    struct Interface {
        Region *hard, *soft;
        Vec3 first, second, normal;
        double k, relaxation, force = 0., advance = 0.;
        std::size_t row = 0;
    };

    // Frictionless quadrature on initially adjacent faces. One cell-face midpoint on
    // intact cells, otherwise one point per retained opposing pair of sample faces.
    // Bias the two embeddings into the correct incident elements at round-off ties.
    std::vector<Interface> interfaces(const MaterialGrid& grid) {
        std::vector<Interface> out;
        const auto& sh = scene->shape();
        const auto& labels = scene->labels();
        const auto sp = scene->spacing();
        const double s = std::min({sp.x, sp.y, sp.z}) / GRID_N;
        for (auto& A : regions) for (auto& B : regions) {
            if (&A == &B || A.pieces.empty() || B.pieces.empty()) continue;
            const double ka = anatomy_stiffness(A), kb = anatomy_stiffness(B);
            if (ka < kb || (ka == kb && &A > &B)) continue;
            std::int64_t last = -1;
            for (const auto& piece : A.pieces) {
                if (last == piece.gid) continue;
                last = piece.gid;
                const auto e = eijk(A, piece.gid);
                for (int i = 0; i < A.s; ++i) for (int j = 0; j < A.s; ++j) for (int k = 0; k < A.s; ++k) {
                    const std::int64_t c[]{e[0]*A.s+i, e[1]*A.s+j, e[2]*A.s+k};
                    if (c[0] >= sh[0] || c[1] >= sh[1] || c[2] >= sh[2]) continue;
                    const auto a = cell_of(c[0],c[1],c[2]);
                    if (A.slot[labels[a]] < 0 || !grid.mask(a) || grid.owner(a)) continue;
                    for (int axis = 0; axis < 3; ++axis) for (int sign : {-1,1}) {
                        std::int64_t d[]{c[0],c[1],c[2]};
                        d[axis] += sign;
                        if (d[axis] < 0 || d[axis] >= sh[axis]) continue;
                        const auto b = cell_of(d[0],d[1],d[2]);
                        if (B.slot[labels[b]] < 0 || !grid.mask(b) || grid.owner(b)) continue;
                        const Vec3 ab = scene->to_ras({double(d[0]),double(d[1]),double(d[2])}) -
                                        scene->to_ras({double(c[0]),double(c[1]),double(c[2])});
                        const Vec3 n = A.normal[axis] * (physics::dot(ab,A.normal[axis]) < 0. ? -1. : 1.);
                        const auto emit = [&](Vec3 x, double area) {
                            const Vec3 first = x - ab*1e-9, second = x + ab*1e-9;
                            if (embed(A,first).piece >= 0 && embed(B,second).piece >= 0)
                                out.push_back({&A,&B,first,second,n,kb*area/(s*s),ka/(ka+kb)});
                        };
                        const double area = A.area[axis]/(A.s*A.s);
                        if (~grid.mask(a) == 0 && ~grid.mask(b) == 0) {
                            emit(scene->to_ras({double(c[0]),double(c[1]),double(c[2])}) + ab*.5, area);
                            continue;
                        }
                        for (int u=0; u<4; ++u) for (int v=0; v<4; ++v) {
                            int p[3];
                            p[axis] = sign > 0 ? 3 : 0;
                            p[(axis+1)%3] = u;
                            p[(axis+2)%3] = v;
                            const int m = 16*p[0]+4*p[1]+p[2];
                            p[axis] = 3-p[axis];
                            const int l = 16*p[0]+4*p[1]+p[2];
                            if ((grid.mask(a) >> m & 1) && (grid.mask(b) >> l & 1))
                                emit((grid.sample_centre(a,m)+grid.sample_centre(b,l))*.5, area/16.);
                        }
                    }
                }
            }
        }
        return out;
    }

    // Dirichlet-Neumann split. The stiffer body's predicted motion drives one-sided
    // rows on the softer body, whose compressive tractions return as equal opposite
    // loads. Iterate the traction for comparable impedances. For a contrast >=1000:1
    // use a single predictor/corrector and report the actual normal splitting error.
    // Trials never integrate velocity, memory, injury or rest. Only the final reverse
    // sweep commits, so a reaction is applied exactly once in this tick.
    void couple(std::vector<Interface>& faces, const MaterialGrid& grid, double dt,
                const SoftParameters& params, Vec3 gravity) {
        std::vector<Region*> order;
        std::vector<std::unique_ptr<Checkpoint>> checkpoints(regions.size());
        std::vector<std::size_t> ext(regions.size()), base(regions.size());
        std::vector<int> trialRotations(regions.size()), trialCG(regions.size()), trialRounds(regions.size());
        std::vector<double> trialMs(regions.size());
        bool iterate = false;
        for (const auto& f : faces) iterate |= f.relaxation < 1000./1001.;
        for (auto& R : regions) {
            if (std::none_of(faces.begin(),faces.end(),[&](const Interface& f){return f.hard==&R || f.soft==&R;})) continue;
            order.push_back(&R);
            R.atRest = R.restHeld = R.restAdopt = R.rowsReplaced = false;
            const auto i = &R-regions.data();
            if (params.failureRevision >= 2) checkpoints[i] = std::make_unique<Checkpoint>(R,true);
            ext[i] = R.contacts.size();
            if (norm(gravity) && bears(R) && std::any_of(R.nodeWeightKg.begin(), R.nodeWeightKg.end(),
                    [](double m){ return m != 0.; })) anatomy_rows(R, grid, dt, params);
            bearing_rows(R, grid, dt, params, false);
            base[i] = R.contacts.size();
        }
        std::stable_sort(order.begin(),order.end(),[&](Region* a,Region* b){
            return anatomy_stiffness(*a) > anatomy_stiffness(*b);
        });
        bool ok = true;
        int rounds = 0;
        const auto solve = [&](Region& R, bool trial) {
            std::vector<PointLoad> reactions;
            for (auto& f : faces) {
                if (f.hard == &R && f.force > 0.) reactions.push_back({0,f.first,f.normal*(-f.force)});
                if (f.soft == &R) {
                    f.row = R.contacts.size();
                    R.contacts.push_back({f.second,f.normal,-f.advance,f.k,f.force > 0.});
                }
            }
            std::vector<double> x;
            step(R,dt,params,gravity,false,0.,trial ? &x : nullptr,&reactions);
            ok &= R.report.converged;
            if (trial) R.u.swap(x);
            for (auto& f : faces) {
                if (trial && f.hard==&R) f.advance = physics::dot(f.normal,displacement(R,embed(R,f.first)));
                if (!trial && f.soft==&R) f.force = R.report.contactForces[f.row];
            }
            if (trial) {
                R.u.swap(x);
                trialRotations[&R-regions.data()] += R.report.rotationIterations;
                trialCG[&R-regions.data()] += R.report.totalIterations;
                trialRounds[&R-regions.data()] += R.report.rounds;
                trialMs[&R-regions.data()] += R.report.stepMs;
            }
            R.contacts.resize(base[&R-regions.data()]);
        };
        for (;;) {
            ++rounds;
            for (auto* R : order)
                if (iterate || std::any_of(faces.begin(),faces.end(),[&](const Interface& f){return f.hard==R;}))
                    solve(*R,true);
            if (!iterate) break;
            double residual = 0., scale = 0.;
            for (auto& f : faces) {
                const double force = f.soft->report.contactForces[f.row];
                residual = std::max(residual,std::fabs(force-f.force));
                scale = std::max(scale,force);
                f.force += f.relaxation*(force-f.force);
            }
            if (residual <= 1e-10 + 1e-3*scale) break;
            if (!ok || rounds == 12) { ok = false; break; }
        }
        for (auto it=order.rbegin(); it!=order.rend(); ++it) solve(**it,false);
        for (auto* R : order) {
            finish_anatomy(*R,ext[R-regions.data()]);
            R->report.loads.resize(R->loads.size());
            R->report.layerIterations = rounds;
            R->report.rotationIterations += trialRotations[R-regions.data()];
            R->report.trialIterations = trialCG[R-regions.data()];
            R->report.trialRounds = trialRounds[R-regions.data()];
            R->report.stepMs += trialMs[R-regions.data()];
            if (!ok && R->report.converged) { ++R->unconverged; R->report.converged = false; }
        }
        if (params.failureRevision >= 2 && !ok) {
            for (auto* R : order) {
                checkpoints[R-regions.data()]->undo(*R,true);
                fallback(*R,dt,params.failureRevision >= 4);
            }
            return;
        }
        for (const auto& f : faces) {
            const double hard = physics::dot(f.normal,displacement(*f.hard,embed(*f.hard,f.first)));
            const double soft = physics::dot(f.normal,displacement(*f.soft,embed(*f.soft,f.second)));
            for (auto* R : {f.hard,f.soft}) {
                auto& r = R->report;
                ++r.layerRows;
                r.layerForceN += f.force;
                r.layerResidualMm = std::max(r.layerResidualMm,std::fabs(hard-f.advance));
                r.layerPenetrationMm = std::max(r.layerPenetrationMm,hard-soft);
            }
        }
    }

    // Sweep exposed sub-cell face centres in voxel coordinates. A grid traversal
    // visits even a one-sample sheet crossed in less than a tick. The same sweep
    // checks the actual solution before any velocity, memory or dose is committed.
    bool free_rows(Region& R, const MaterialGrid& grid, double dt, Vec3 g,
                   const std::vector<double>* candidate = nullptr) const {
        const auto sh = scene->shape();
        const double skin = .1; // mm, maximum permitted overlap
        bool valid = true;
        const auto assembled = R.contacts.size();
        const auto k = anatomy_stiffness(R);
        const auto origin = scene->to_ras({});
        const Vec3 basis[3] = {scene->to_ras({1.,0.,0.})-origin,scene->to_ras({0.,1.,0.})-origin,
                               scene->to_ras({0.,0.,1.})-origin};
        const auto sample = [&](const std::array<int,3>& q) -> std::int64_t {
            for (int i=0; i<3; ++i) if (q[i]<0 || q[i]>=4*sh[i]) return -1;
            const auto cell = cell_of(q[0]/4,q[1]/4,q[2]/4);
            if (!scene->labels()[cell] || grid.owner(cell)) return -1;
            const auto sub = 16*(q[0]%4)+4*(q[1]%4)+q[2]%4;
            return (grid.mask(cell)>>sub)&1 ? cell : -1;
        };
        for (const auto& [gid,key] : R.mobile) {
            const auto range = by_gid(R.pieces,gid);
            auto p = range.first;
            while (p != range.second && p->anchor != key) ++p;
            if (p == range.second) continue;
            const int source = p-R.pieces.begin();
            const auto e = eijk(R,gid);
            const auto comp = R.component[p->nodes[0]];
            const auto a = (1000.*p->weightKg/p->massKg)*g;
            for (int s=0; s<R.m*R.m*R.m; ++s) {
                if (!bit(p->bits,s)) continue;
                const std::array<int,3> q{int(e[0]*R.m)+s/R.m/R.m,int(e[1]*R.m)+(s/R.m)%R.m,int(e[2]*R.m)+s%R.m};
                for (int axis=0; axis<3; ++axis) for (int sign : {-1,1}) {
                    auto near = q;
                    near[axis] += sign;
                    const auto adjacent = sample(near);
                    if (adjacent >= 0 && R.slot[grid.label(adjacent)] >= 0) continue;
                    const auto rest = scene->to_ras({(q[0]+.5)/4-.5,(q[1]+.5)/4-.5,(q[2]+.5)/4-.5}) +
                                      (sign*.125)*basis[axis];
                    const auto emb = witness(R,rest,source);
                    const auto u = field_at(R,emb,R.u);
                    const auto move = candidate ? field_at(R,emb,*candidate)-u : dt*(field_at(R,emb,R.v)+dt*a);
                    const auto out = (sign*(physics::dot(R.normal[axis],basis[axis]) < 0 ? -1. : 1.))*R.normal[axis];
                    // Back up by the skin so a compressed surface still finds its supporting plane.
                    const auto x = scene->to_voxel(rest+u-(skin+1e-7)*out);
                    const auto y = scene->to_voxel(rest+u+move);
                    const double start[3] = {4*x.x+2,4*x.y+2,4*x.z+2};
                    const double d[3] = {4*(y.x-x.x),4*(y.y-x.y),4*(y.z-x.z)};
                    std::array<int,3> at{};
                    double next[3], stride[3];
                    double enter = 0., leave = 1.;
                    for (int i=0; i<3; ++i) {
                        if (d[i]==0.) {
                            if (start[i]<0. || start[i]>=4*sh[i]) leave=-1.;
                            continue;
                        }
                        const double t0 = -start[i]/d[i], t1 = (4*sh[i]-start[i])/d[i];
                        enter = std::max(enter,std::min(t0,t1));
                        leave = std::min(leave,std::max(t0,t1));
                    }
                    if (enter>leave) continue;
                    for (int i=0; i<3; ++i) {
                        at[i] = int(std::floor(start[i]+enter*d[i]));
                        stride[i] = d[i]==0. ? 1e100 : 1./std::abs(d[i]);
                        next[i] = d[i]==0. ? 1e100 : (at[i]+(d[i]>0.)-start[i])/d[i];
                    }
                    for (;;) {
                        const int j = int(std::min_element(next,next+3)-next);
                        const double t = next[j];
                        if (t>leave+1e-9) break;
                        next[j] += stride[j];
                        at[j] += d[j]>0. ? 1 : -1;
                        const auto cell = sample(at);
                        if (cell<0) continue;
                        const Vec3 hit = scene->to_ras({x.x+t*d[0]/4,x.y+t*d[1]/4,x.z+t*d[2]/4});
                        const auto n = ((physics::dot(R.normal[j],basis[j])*d[j]>0.) ? -1. : 1.)*R.normal[j];
                        int other = -1;
                        if (R.slot[grid.label(cell)]>=0) {
                            const auto z = embed(R,grid.sample_centre(cell,(at[0]%4)*16+(at[1]%4)*4+at[2]%4));
                            other = z.piece;
                            if (other>=0 && R.component[R.pieces[other].nodes[0]]==comp) continue;
                        }
                        // One witness per exposed face. A side face does not
                        // contribute a duplicate row on a planar floor.
                        if (physics::dot(out,n)>-1e-6) break;
                        ContactRow row{rest,n,physics::dot(rest-hit,n),k,true};
                        row.source = source;
                        row.otherRest = hit;
                        row.opposite = other;
                        if (candidate) {
                            const auto gap = row.gap+physics::dot(n,u+move)-opposite(R,row,*candidate);
                            if (gap < -skin) {
                                valid = false;
                                // A hand or elastic recoil can drive the piece into a
                                // plane outside the ballistic prediction. Add its row
                                // and solve again, never double an existing penalty.
                                const auto same = [&](const ContactRow& r) {
                                    return r.source == source && r.opposite == other &&
                                        !any_nonzero(r.rest-rest) && !any_nonzero(r.normal-n) &&
                                        std::fabs(r.gap-row.gap)<1e-9;
                                };
                                if (std::none_of(R.contacts.begin(),R.contacts.begin()+assembled,same))
                                    R.contacts.push_back(row);
                            }
                        } else R.contacts.push_back(row);
                        break;
                    }
                }
            }
        }
        return valid;
    }

    static void sheet_reference(Region& R, unsigned revision) {
        const bool enable = revision == 2 && (R.in->name == "dura" || R.in->name == "scalp");
        if (enable == R.sheet) return;
        if (enable && (!R.ratios.empty() || R.in->ogden())) invalid("sheet 2 requires elastic dura and scalp");
        R.sheet = enable;
        R.ref = hex8::make_reference(R.ref.edges);
        if (enable) hex8::incompatible_modes(R.ref, R.in->poissonRatio);
        R.solverTopo = false;
        R.pending.prepared = {};
        R.pairs.clear();
        R.trialPairs.clear();
        R.atRest = R.restHeld = R.restAdopt = false;
    }

    void anatomy_rows(Region& R, const MaterialGrid& grid, double dt, const SoftParameters& params) {
        const double start = now_ms();
        R.anatomyRows = R.anatomyActive = 0;
        R.anatomyPenetrationMm = R.anatomyForceN = 0.;
        const auto& sh = scene->shape();
        const auto& labels = scene->labels();
        const auto sp = scene->spacing();
        const double s = std::min({sp.x, sp.y, sp.z}) / GRID_N;
        auto moving = moving_targets(R);
        build_elsewhere(R);
        const double k = anatomy_stiffness(R);
        const bool yielding = keeps_state(R, params), facing = faces(R);
        if (!facing) R.pairs.clear();
        const auto other = [&](std::int64_t cell) {
            const auto label = labels[static_cast<std::size_t>(cell)];
            return label && R.slot[label] < 0 && R.sliding[label] != 2 && !grid.owner(cell) && grid.mask(cell) != 0;
        };
        const auto around = [&](const std::array<std::int64_t, 3>& c, std::int64_t r, auto&& visit) {
            for (std::int64_t di = -r; di <= r; ++di)
                for (std::int64_t dj = -r; dj <= r; ++dj)
                    for (std::int64_t dk = -r; dk <= r; ++dk) {
                        const std::int64_t i = c[0] + di, j = c[1] + dj, kk = c[2] + dk;
                        if (i < 0 || j < 0 || kk < 0 || i >= sh[0] || j >= sh[1] || kk >= sh[2]) continue;
                        visit(cell_of(i, j, kk));
                    }
        };
        // Every piece reads the entering state only. The tasks' rows are joined in piece order.
        using Found = std::pair<std::vector<ContactRow>, std::vector<std::pair<std::int64_t, Region::Face>>>;
        // Revision 9 keeps both supporting walls of the scalp bed after the last tool or hold leaves.
        // Returning to a single radial contact here can alternate the supporting face every tick.
        const bool scalpBed = params.failureRevision >= 9 && R.in->name == "scalp";
        const bool supportCorners = params.failureRevision >= 8 && !moving.partner && R.mobile.empty() &&
                                    R.ratios.empty() && !R.in->ogden() && (scalpBed || held_layer(R) || !R.contacts.empty());
        const bool fast = !directAnatomy && !fullAnatomySearch && !anatomyRings && !moving.partner;
        const auto rows_of = [&](const Piece& piece, Found& out, std::vector<ContactRow>* extra, Neighbours* cache) {
            if (R.free_piece(piece)) return;
            const auto e = eijk(R, piece.gid);
            for (int ci = 0; ci < R.s; ++ci)
                for (int cj = 0; cj < R.s; ++cj)
                    for (int ck = 0; ck < R.s; ++ck) {
                        const std::array<std::int64_t, 3> c{e[0] * R.s + ci, e[1] * R.s + cj, e[2] * R.s + ck};
                        if (c[0] >= sh[0] || c[1] >= sh[1] || c[2] >= sh[2]) continue;
                        const auto cell = cell_of(c[0], c[1], c[2]);
                        bool near = false;
                        if (cache && c[0] > 0 && c[0]+1 < sh[0] && c[1] > 0 && c[1]+1 < sh[1] &&
                            c[2] > 0 && c[2]+1 < sh[2])
                            near = cache->eligible(R,grid,*scene,cell) != 0;
                        else around(c, 1, [&](std::int64_t n) { near = near || other(n); });
                        bool coupledCell = false;
                        if (!R.paired && !R.coupleLabel.empty())
                            for (int axis = 0; axis < 3 && !coupledCell; ++axis)
                                for (int d : {-1, 1}) {
                                    auto q = c;
                                    q[axis] += d;
                                    if (q[axis] < 0 || q[axis] >= sh[axis]) continue;
                                    coupledCell = coupledCell || couple_eligible(R, grid, cell, cell_of(q[0], q[1], q[2]));
                                }
                        // A moved piece may have left its rest neighbourhood: test where it is now as well.
                        const auto* section = scene->section(cell);
                        for (int corner = 0; corner < 8; ++corner) {
                            int r[] = {(corner & 4) ? 3 : 0, (corner & 2) ? 3 : 0, (corner & 1) ? 3 : 0};
                            // A section bears with its own two faces, wherever they stand in the cell.
                            if (section) {
                                const int axis = section->axis, side = r[axis] ? 1 : 0;
                                if (!section_face(section, axis, side, r)) continue;
                                int back[] = {r[0], r[1], r[2]};
                                if (side && section_face(section, axis, 0, back) && back[axis] == r[axis]) continue;   // one layer: one row
                            }
                            const int a = r[0], b = r[1], cc = r[2];
                            const int x = ci * 4 + a, y = cj * 4 + b, z = ck * 4 + cc;
                            if (!bit(piece.bits, local(R, x, y, z))) continue;
                            const int sub = (a * 4 + b) * 4 + cc;
                            AnatomySample sample;
                            sample.X = grid.sample_centre(cell, sub);
                            // We just checked this sub-sample belongs to this piece.
                            // Recompute the original voxel fractions, including any
                            // affine round-trip error. Fall back if the transformed
                            // point no longer lies inside the same sub-sample.
                            if (cache && !searchSinglePiece) {
                                const auto v = scene->to_voxel(sample.X);
                                const double t[] = {(v.x+.5)/R.s-e[0], (v.y+.5)/R.s-e[1], (v.z+.5)/R.s-e[2]};
                                if (std::floor(t[0]*R.m) == x && std::floor(t[1]*R.m) == y && std::floor(t[2]*R.m) == z) {
                                    sample.emb.piece = static_cast<int>(&piece - R.pieces.data());
                                    weigh(R, piece.gid, t, sample.emb.w);
                                } else sample.emb = embed_voxel(R, v);
                            } else sample.emb = embed(R, sample.X);
                            if (sample.emb.piece < 0) continue;
                            const Vec3 u = displacement(R, sample.emb);
                            if (!near && !moving.partner && norm(u) < s) continue;
                            // The reach: the margin plus this tick's predicted travel (no tunnelling through thin
                            // material in one tick).
                            const double travel = norm(velocity(R, sample.emb)) * dt;
                            ContactRow row;
                            const auto source = GRID_SAMPLES*cell+sub;
                            Region::Face face{};
                            if (anatomy_row(R, grid, sample, u, cache, travel, k, row, source, face, moving, coupledCell, yielding, extra)) {
                                out.first.push_back(row);
                                if (facing) out.second.emplace_back(source,face);
                            }
                        }
                    }
        };
        // A paired region counts its searches in ``moving``: one task.
        const std::size_t P = R.pieces.size(), chunk = moving.partner || serialAnatomy ? std::max<std::size_t>(1, P) : ANATOMY_CHUNK;
        std::vector<Found> found((P + chunk - 1) / chunk);
        std::vector<std::vector<ContactRow>> extra(supportCorners ? found.size() : 0);
        lane(R).run(found.size(), [&](std::size_t t) {
            Neighbours cache;
            for (auto i = t * chunk; i < std::min(P, (t + 1) * chunk); ++i)
                rows_of(R.pieces[i], found[t], supportCorners ? &extra[t] : nullptr, fast ? &cache : nullptr);
        });
        std::vector<ContactRow> rows;
        R.trialPairs.clear();
        for (auto& [some, pairs] : found) {
            rows.insert(rows.end(), std::make_move_iterator(some.begin()), std::make_move_iterator(some.end()));
            R.trialPairs.insert(R.trialPairs.end(), pairs.begin(), pairs.end());
        }
        // Extra faces are rebuilt from current geometry. Only the primary rows have archived pair keys.
        for (auto& add : extra) rows.insert(rows.end(), std::make_move_iterator(add.begin()), std::make_move_iterator(add.end()));
        R.anatomyRows = static_cast<std::int32_t>(rows.size());
        R.firstAnatomyRow = R.contacts.size();
        R.contacts.insert(R.contacts.end(), rows.begin(), rows.end());
        R.anatomyMs = now_ms() - start;
    }

    // THE TWO FACES OF A CUT (cutting.hpp 1b) bear on each other where they still face: one unilateral row per cut link between the
    // outer sub-samples of a cell, from the piece of one side to the piece of the other. They lie together at rest and carry
    // no tension. Both are ASSUMED: a film of 5 micrometres lies between them, or every link of a closed cut stands at exactly zero
    // and changes its contact in each round of the solve; and a row is a quarter as stiff as one against other anatomy, still
    // six times the tissue's own sub-sample. Ten cuts on the scalp: 423 iterations in a slow tick without the two, 35 with them. Drawn apart along the cut by more than two sub-samples, the two samples no longer face and make no row.
    static constexpr double LIP_FILM_MM = .005, LIP_STIFFNESS = .25;
    void lip_rows(Region& R, const MaterialGrid& grid) const {
        if (grid.cuts().empty() || R.isField) return;
        const auto sp = scene->spacing();
        const double s = std::min({sp.x, sp.y, sp.z}) / GRID_N, k = anatomy_stiffness(R);
        const auto side = [&](std::int64_t cell, int sub) {
            Embedding none;
            none.piece = -1;
            if (R.slot[static_cast<std::size_t>(grid.label(cell))] < 0 || grid.owner(cell) || !(grid.mask(cell) >> sub & 1u)) return none;
            const auto x = grid.sample_centre(cell, sub);
            return embed(R, x);
        };
        for (const auto& [cell, cut] : grid.cuts()) {
            if (R.slot[static_cast<std::size_t>(grid.label(cell))] < 0) continue;
            for (const auto& [key, where] : cut.where) {
                const int axis = key / GRID_SAMPLES, sub = key % GRID_SAMPLES;
                const int at[3] = {sub / 16, sub / 4 % 4, sub % 4};
                bool outer = true;
                for (int a = 0; a < 3; ++a) if (a != axis) outer = outer && (at[a] == 0 || at[a] == 3);
                if (!outer) continue;
                std::int64_t other;
                int there;
                if (!grid.next(cell, sub, axis, 1, &other, &there)) continue;
                const auto low = side(cell, sub), high = side(other, there);
                if (low.piece < 0 || high.piece < 0 || low.piece == high.piece) continue;
                const Vec3 n = unit(Vec3{double(where.second[0]), double(where.second[1]), double(where.second[2])});
                const Vec3 apart = displacement(R, high) - displacement(R, low);
                const double open = physics::dot(apart, n);
                if (norm(apart - open * n) > 2. * s || open > 2. * s) continue;
                ContactRow row;
                row.rest = grid.sample_centre(other, there);
                row.otherRest = grid.sample_centre(cell, sub);
                row.source = high.piece;
                row.opposite = low.piece;
                row.normal = n;
                row.gap = LIP_FILM_MM;
                row.stiffness = LIP_STIFFNESS * k;
                row.active = open + LIP_FILM_MM < 0.;
                R.contacts.push_back(row);
            }
        }
    }

    // What the region bears on beside its external rows: the anatomy round it (when it weighs) and its own cut faces.
    void bearing_rows(Region& R, const MaterialGrid& grid, double dt, const SoftParameters& params, bool anatomy) {
        if (anatomy) anatomy_rows(R, grid, dt, params);
        if (grid.cuts().empty()) return;
        if (!anatomy) {
            R.anatomyRows = R.anatomyActive = 0;
            R.anatomyPenetrationMm = R.anatomyForceN = 0.;
            R.firstAnatomyRow = R.contacts.size();
        }
        const auto before = R.contacts.size();
        lip_rows(R, grid);
        R.anatomyRows += static_cast<std::int32_t>(R.contacts.size() - before);
    }

    // Split a rejected trial in physical time. Each accepted interval has
    // its own inertia, unilateral set and memory update. Exhaustion is a failed solve.
    void advance_free(Region& R, const MaterialGrid& grid, double dt, Vec3 gravity,
                      const SoftParameters& params, int level = 0) {
        const auto external = R.contacts.size();
        if (!bears(R)) {
            R.anatomyRows = R.anatomyActive = 0;
            R.anatomyPenetrationMm = R.anatomyForceN = 0.;
        }
        bearing_rows(R,grid,dt,params,bears(R));
        free_rows(R,grid,dt,gravity);
        int extraRounds = 0, extraIterations = 0;
        for (;;) {
            const auto count = R.contacts.size();
            R.anatomyRows = int(count-external);
            step(R,dt,params,gravity,false,0.,nullptr,nullptr,false,&grid);
            if (R.contacts.size() == count) break;
            extraRounds += R.report.rounds;
            extraIterations += R.report.totalIterations;
        }
        R.report.rounds += extraRounds;
        R.report.totalIterations += extraIterations;
        if (R.report.converged) {
            finish_anatomy(R,external);
            return;
        }
        R.trialPairs.clear();
        R.contacts.resize(external);
        ++R.unconverged;
        if (level==6) {
            R.report.contactForces.assign(external,0.);
            return;
        }
        const auto attempts = R.report.rounds;
        const auto work = R.report.totalIterations;
        advance_free(R,grid,dt*.5,gravity,params,level+1);
        if (!R.report.converged) return;
        const auto first = R.report;
        advance_free(R,grid,dt*.5,gravity,params,level+1);
        R.report.anatomyForceN = .5*(R.report.anatomyForceN+first.anatomyForceN);
        R.report.anatomyPenetrationMm = std::max(R.report.anatomyPenetrationMm,first.anatomyPenetrationMm);
        R.report.rounds += attempts+first.rounds;
        R.report.totalIterations += work+first.totalIterations;
    }

    // After the solve: report the anatomy rows (count, active, deepest penetration at the solved displacement, total
    // force) and drop them (they are rebuilt from the state every tick).
    void finish_anatomy(Region& R, std::size_t external) {
        auto& rep = R.report;
        if (faces(R) && rep.converged) {
            R.pairs.clear();
            for (std::size_t i = 0; i < R.trialPairs.size(); ++i) {
                auto& [key,face] = R.trialPairs[i];
                face.active = R.contacts.at(external+i).active;
                R.pairs.emplace(key,face);
            }
        }
        R.trialPairs.clear();
        for (std::size_t c = external; c < R.contacts.size(); ++c) {
            const auto& row = R.contacts[c];
            const auto e = witness(R,row.rest,row.source);
            const double clearance = row.gap + physics::dot(row.normal, displacement(R, e)) - opposite(R,row,R.u);
            R.anatomyPenetrationMm = std::max(R.anatomyPenetrationMm, -clearance);
            if (c < rep.contactForces.size()) {
                R.anatomyForceN += rep.contactForces[c];
                R.anatomyActive += rep.contactForces[c] > 0.;
            }
        }
        R.contacts.resize(external);
        R.firstAnatomyRow = std::numeric_limits<std::size_t>::max();
        if (rep.contactForces.size() > external) rep.contactForces.resize(external);
        rep.anatomyRows = R.anatomyRows;
        rep.anatomyActive = R.anatomyActive;
        rep.anatomyPenetrationMm = R.anatomyPenetrationMm;
        rep.anatomyForceN = R.anatomyForceN;
        rep.anatomyMs = R.anatomyMs;
    }

    // Peaks and the strain-seconds dose per cell (the revision 4 ledger), from the final linearization.
    void exposure(Region& R, double dt, bool materialFailure) {
        embeddings(R);
        const std::size_t P = R.pieces.size();
        std::vector<double> measure(P, 0.);
        std::vector<std::array<double, 3>> peaks(P, {0., 0., 0.});
        lane(R).run((P + PIECE_CHUNK - 1) / PIECE_CHUNK, [&](std::size_t t) {
            double ul[24];
            for (std::size_t p = t * PIECE_CHUNK; p < std::min(P, (t + 1) * PIECE_CHUNK); ++p) {
                gather(R, R.pieces[p], R.u, ul);
                bool moved = false;
                for (double value : ul) moved |= value != 0.;
                if (!moved) continue;
                const auto e = hex8::strain(R.pieces[p].reference(R.ref), materialFailure && R.report.converged ? R.solvedRot[p] : R.rot[p], ul);
                double lam[3];
                hex8::sym_eigen(e, lam);
                peaks[p] = {lam[2], std::max(-lam[0], 0.), (lam[2] - lam[0]) / 2.};
                measure[p] = std::max(peaks[p][1], peaks[p][2]);
            }
        });
        for (std::size_t p = 0; p < P; ++p) {
            const auto& pk = peaks[p];
            if (R.report.converged && R.in->tensileTearStrain > 0. && pk[0] > R.in->tensileTearStrain)
                R.overstretched.push_back(p);
            R.exposure.peakTensile = std::max(R.exposure.peakTensile, pk[0]);
            R.exposure.peakCompressive = std::max(R.exposure.peakCompressive, pk[1]);
            R.exposure.peakShear = std::max(R.exposure.peakShear, pk[2]);
        }
        const double threshold = R.in->contusionStrain;
        for (std::size_t i = 0; i < R.defCell.size(); ++i) {
            const auto slot = R.defEmb[i].piece;
            if (slot < 0) continue;
            const double value = measure[R.pieceIndex[slot]];
            if (!(value > threshold)) continue;
            auto& dose = R.exposure.doseStrainSeconds[R.defCell[i]];
            dose += dt * (value - threshold);
            if (dose >= R.in->contusionDoseStrainSeconds &&
                !std::binary_search(R.exposure.contused.begin(), R.exposure.contused.end(), R.defCell[i]))
                R.exposure.contused.insert(std::upper_bound(R.exposure.contused.begin(), R.exposure.contused.end(), R.defCell[i]),
                                           R.defCell[i]);
        }
    }
};
