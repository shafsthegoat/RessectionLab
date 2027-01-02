// Canonical save and load of the soft family.
// Part of soft.cpp, not a standalone header: soft.cpp includes it once, at namespace scope, so the family still compiles as one
// unit with the same code and inlining.

void Soft::save(Writer& w) const {
    if (params_.fieldRevision) {
        w.u32(params_.fieldRevision);
        w.u32(impl_->grownIn);
        w.u32(strand_version());
    }
    if (params_.strandRevision) {
        w.u32(params_.strandRevision);
        w.u32(step_version());
    }
    if (params_.failureRevision >= 2) {
        w.u32(params_.failureRevision);
        w.u32(model_version());
    }
    if (model_version() >= 10) w.u32(params_.lawRevision);
    if (model_version() >= 12) w.u32(params_.solverRevision);
    if (model_version() >= 13) w.u32(params_.contactRevision);
    if (model_version() >= 16) w.u32(freeSoft_ ? 2 : 1);
    if (model_version() >= 17) w.u32(params_.sheetRevision);
    if (model_version() >= 19) {
        w.u32(params_.couplingRevision);
        w.f64(params_.couplingNormalNPerMm3);
        w.f64(params_.couplingTangentialNPerMm3);
    }
    if (model_version() == 20) {
        w.u64(impl_->released.size());
        for (const auto& [d,b] : impl_->released) { w.i64(d); w.i64(b); }
    }
    w.f64(params_.tolerance);
    w.u32(static_cast<std::uint32_t>(params_.maxIterations));
    w.u32(static_cast<std::uint32_t>(params_.contactRounds));
    w.i64(params_.maxElements);
    w.u64(impl_->regions.size());
    impl_->field_join();
    std::vector<const Impl::Region*> kept;
    for (const auto& R : impl_->regions) kept.push_back(&R);
    impl_->grown_join();
    for (const auto& F : impl_->fields) kept.push_back(&F);
    for (const auto& G : impl_->larger) kept.push_back(&G);
    for (const auto* each : kept) {
        const auto& R = *each;
        w.str(R.in->name);
        if (nonlinear_) w.str(R.in->materialLaw);
        w.u64(R.density.size());
        for (double d : R.density) w.f64(d);
        w.boolean(R.submerged);
        w.f64(R.immersed);
        w.boolean(R.settleDue);
        w.boolean(R.atRest);
        w.boolean(R.restHeld);
        w.boolean(R.rowsReplaced);
        w.boolean(R.restAdopt);
        w.f64(R.settleMaxMm);
        w.u32(static_cast<std::uint32_t>(R.settlePasses));
        w.u64(R.releasedTies.size());
        for (auto cell : R.releasedTies) w.i64(cell);
        // Optional scene input 4. A peel committed on this tick must still wake the attachment
        // flood on the next one when saving between the two, also outside the free-soft law.
        if (R.in->peelRevision == 2) {
            w.u32(R.in->peelRevision);
            if (!freeSoft_) w.boolean(R.pendingTopologyChange);
        }
        if (freeSoft_) {
            w.u64(R.mobile.size());
            for (const auto& [gid,key] : R.mobile) { w.i64(gid); w.u32(key); }
            w.u64(R.pins.size());
            for (auto gid : R.pins) w.i64(gid);
            w.boolean(R.pendingTopologyChange);
            w.u32(R.anatomyRows); w.u32(R.anatomyActive);
            w.f64(R.anatomyPenetrationMm); w.f64(R.anatomyForceN);
        }
        if (R.sheet) {
            impl_->write_faces(w, R);
        }
        if (model_version() >= 19) {
            w.u64(R.coupleSeen.size());
            for (const auto& t : R.coupleSeen) w.vec3(t);
        }
        w.boolean(R.declared);
        w.boolean(R.automatic);
        w.vec3(R.centre);
        w.vec3(R.half);
        w.u64(R.pieces.size());
        for (const auto& p : R.pieces) {
            w.i64(p.gid);
            w.u32(static_cast<std::uint32_t>(p.anchor));
            for (auto word : p.bits) w.u64(word);
            for (double v : p.z) w.f64(v);
        }
        w.u64(R.nodeLattice.size());
        for (std::size_t n = 0; n < R.nodeLattice.size(); ++n) {
            w.i64(R.nodeLattice[n]);
            w.i64(R.nodeRep[n]);
            for (int i = 0; i < 3; ++i) w.f64(R.u[3 * n + static_cast<std::size_t>(i)]);
            for (int i = 0; i < 3; ++i) w.f64(R.v[3 * n + static_cast<std::size_t>(i)]);
        }
        if (model_version() == 14) R.schedule.save(w);
        w.u64(R.history.size());
        for (const auto& h : R.history)
            for (double value : h) w.f64(value);
        w.u64(R.loads.size());
        for (const auto& [id, l] : R.loads) {
            w.i64(id);
            w.vec3(l.rest);
            w.vec3(l.force);
        }
        w.u64(R.holds.size());
        for (const auto& [id, h] : R.holds) {
            w.i64(id);
            w.vec3(h.rest);
            w.vec3(h.target);
            w.f64(h.stiffness);
        }
        w.u64(R.dirichlet.size());
        for (const auto& [id, d] : R.dirichlet) {
            w.i64(id);
            w.vec3(d.box.centre);
            for (const auto& axis : d.box.axes) w.vec3(axis);
            w.vec3(d.box.half);
            w.u32(d.components);
            w.vec3(d.displacement);
        }
        w.u64(R.contacts.size());
        for (const auto& c : R.contacts) {
            w.vec3(c.rest);
            w.vec3(c.normal);
            w.f64(c.gap);
            w.f64(c.stiffness);
            w.boolean(c.active);
        }
        w.f64(R.exposure.peakTensile);
        w.f64(R.exposure.peakCompressive);
        w.f64(R.exposure.peakShear);
        w.u64(R.exposure.doseStrainSeconds.size());
        for (const auto& [cell, dose] : R.exposure.doseStrainSeconds) {
            w.i64(cell);
            w.f64(dose);
        }
        w.u64(R.exposure.contused.size());
        for (auto cell : R.exposure.contused) w.i64(cell);
        w.u64(R.unconverged);
        if (params_.failureRevision >= 2) {
            w.u64(R.fallbackTicks);
            w.u64(R.rejectedSettles);
        }
        w.u64(R.pending.due);
        if (R.pending.due) {
            w.vec3(R.pending.centre);
            w.vec3(R.pending.half);
            w.u64(R.pending.ids.size());
            for (auto gid : R.pending.ids) w.i64(gid);
        }
        if (params_.failureRevision >= 7) {
            w.boolean(R.support.has_value());
            if (R.support) w.vec3(*R.support);
            w.u64(R.leaving.size());
            for (const auto& entry : R.leaving) {
                w.i64(entry.gid);
                w.u32(static_cast<std::uint32_t>(entry.age));
                w.boolean(entry.out);
            }
        }
        if (impl_->followHeld) {
            w.u64(R.drawn.size());
            for (auto gid : R.drawn) w.i64(gid);
            if (!R.sheet) impl_->write_faces(w, R);
        }
    }
    if (params_.fieldRevision) {
        const auto& R = impl_->regions[impl_->fieldOver];
        std::vector<const std::vector<Impl::Region::NodeForce>*> all{&R.pull, &impl_->fields[0].rim};
        for (const auto& G : impl_->larger) all.push_back(&G.rim);
        for (const auto* forces : all) {
            w.u64(forces->size());
            for (const auto& p : *forces) { w.i64(p.lattice); w.i64(p.sample); w.f64(p.firm); w.vec3(p.force); }
        }
        w.u64(R.seen.size());
        for (double value : R.seen) w.f64(value);
        for (const auto* values : {&impl_->fields[0].load, &impl_->fields[0].nodeShare}) {
            w.u64(values->size());
            for (double value : *values) w.f64(value);
        }
    }
}

void Soft::load(Reader& r, std::uint32_t version) {
    if (version < 1 || version > VERSION) throw std::invalid_argument("PHYSICS_ARCHIVE_INVALID: soft version");
    SoftParameters params = params_;   // execution parameters (workers, task order) are not archived
    params.failureRevision = 1;
    params.strandRevision = params.fieldRevision = 0;
    std::uint32_t grownIn = 0;
    if (version == 22) {
        params.fieldRevision = r.u32();
        grownIn = r.u32();
        version = r.u32();
        if (params.fieldRevision != 1 || grownIn > static_cast<std::uint32_t>(Impl::FIELD_GROWS) || nonlinear_ || version < 9 || version > 21)
            throw std::invalid_argument("PHYSICS_ARCHIVE_INVALID: field revision");
    }
    if (version == 21) {
        params.strandRevision = r.u32();
        version = r.u32();
        if (params.strandRevision != 1 || nonlinear_ || version < 9 || version > 20)
            throw std::invalid_argument("PHYSICS_ARCHIVE_INVALID: strand revision");
    }
    if (version == 18) {
        params.failureRevision = r.u32();
        version = r.u32();
        if (params.failureRevision < 2 || params.failureRevision > 10 || version < 9 || (version > 17 && version != 19 && version != 20))
            throw std::invalid_argument("PHYSICS_ARCHIVE_INVALID: soft step revision");
    }
    if (version < 5) (void)r.vec3();   // the former separate gravity parameter: gravity is the world's (scene posture)
    params.lawRevision = version >= 10 ? r.u32() : 1;
    if ((version < 13 && (version == 11) != nonlinear_) ||
        (version >= 10 && (params.lawRevision < (nonlinear_ || version >= 12 ? 1u : 2u) || params.lawRevision > 4)))
        throw std::invalid_argument("PHYSICS_ARCHIVE_INVALID: soft law revision");
    const auto declaredSolver = scene_->soft()->solverRevision;
    const bool fixedSolver = declaredSolver >= 5;
    params.solverRevision = version >= 12 ? r.u32() : (fixedSolver ? declaredSolver : 1u);
    if (fixedSolver ? ((version != 11 && version != 13) || params.solverRevision != declaredSolver) :
        version >= 16 ? (nonlinear_ || params.solverRevision != 1) : version >= 14 ? (nonlinear_ || params.solverRevision != (version == 14 ? 3u : 4u)) : version < 13 ? params.solverRevision != (version == 12 ? 2u : 1u)
                     : params.solverRevision != 1 && (nonlinear_ || params.solverRevision != 2))
        throw std::invalid_argument("PHYSICS_ARCHIVE_INVALID: soft solver revision");
    params.contactRevision = version >= 13 ? r.u32() : 1;
    if (version >= 13 && params.contactRevision != 4 && !(version >= 14 && params.contactRevision == 1))
        throw std::invalid_argument("PHYSICS_ARCHIVE_INVALID: soft contact revision");
    const auto freeRevision = version >= 16 ? r.u32() : 1;
    params.sheetRevision = version >= 17 ? r.u32() : 1;
    if (version == 17 ? params.sheetRevision != 2 : version >= 19 && params.sheetRevision != 1 && params.sheetRevision != 2)
        throw std::invalid_argument("PHYSICS_ARCHIVE_INVALID: sheet revision");
    params.couplingRevision = 1;
    if (version >= 19) {
        params.couplingRevision = r.u32();
        params.couplingNormalNPerMm3 = r.f64();
        params.couplingTangentialNPerMm3 = r.f64();
        if (params.couplingRevision != (version == 20 ? 3u : 2u) || nonlinear_ || freeRevision != 1 || params.lawRevision != 1 ||
            params.solverRevision != 1 || params.contactRevision != 1 || !(params.couplingNormalNPerMm3 > 0.) ||
            !(params.couplingTangentialNPerMm3 > 0.) || !std::isfinite(params.couplingNormalNPerMm3) ||
            !std::isfinite(params.couplingTangentialNPerMm3))
            throw std::invalid_argument("PHYSICS_ARCHIVE_INVALID: soft coupling revision");
    }
    if ((freeRevision != 1 && freeRevision != 2) || (version == 16 && freeRevision != 2) ||
        (freeRevision == 2 && (params.lawRevision != 1 || params.contactRevision != 1)))
        throw std::invalid_argument("PHYSICS_ARCHIVE_INVALID: free soft revision");
    Impl::OpenFaces released;
    if (version == 20) {
        const auto count = r.count(16);
        const auto& labels = impl_->scene->labels();
        const auto d = region_index("dura"), b = region_index("brain");
        for (std::size_t i=0; i<count; ++i) {
            const auto a = r.i64(), c = r.i64();
            const auto pair = std::make_pair(a,c);
            if (d<0 || b<0 || a<0 || c<0 || std::size_t(a)>=labels.size() || std::size_t(c)>=labels.size() ||
                impl_->regions[d].slot[labels[a]]<0 || impl_->regions[b].slot[labels[c]]<0 ||
                (!released.empty() && pair<=*released.rbegin()))
                throw std::invalid_argument("PHYSICS_ARCHIVE_INVALID: released coupling face");
            released.insert(pair);
        }
    }
    params.tolerance = r.f64();
    params.maxIterations = static_cast<std::int32_t>(r.u32());
    params.contactRounds = static_cast<std::int32_t>(r.u32());
    params.maxElements = r.i64();
    if (r.u64() != impl_->regions.size()) throw std::invalid_argument("PHYSICS_ARCHIVE_INVALID: soft regions");
    // Read everything into fresh regions first: the world restores all or nothing.
    std::vector<Impl::Region> regions = impl_->regions;
    impl_->field_join();
    impl_->grown_join();
    for (int n = params.fieldRevision ? 1 + (grownIn > 0) : 0; n; --n) regions.push_back(impl_->fields.empty() ? impl_->field_region() : impl_->fields[0]);
    for (auto& R : regions) {
        Impl::sheet_reference(R,params.sheetRevision);
        R.pairs.clear();
        R.trialPairs.clear();
        if (r.str() != R.in->name) throw std::invalid_argument("PHYSICS_ARCHIVE_INVALID: soft region name");
        if (nonlinear_ && r.str() != R.in->materialLaw) throw std::invalid_argument("PHYSICS_ARCHIVE_INVALID: soft material");
        const auto nd = r.count(8);
        if (nd != R.density.size()) throw std::invalid_argument("PHYSICS_ARCHIVE_INVALID: soft density");
        for (auto& d : R.density) d = r.f64();
        if (version >= 5) {
            R.submerged = r.boolean();
            if (R.submerged && !(R.in->immersionDensityKgPerM3 > 0.)) throw std::invalid_argument("PHYSICS_ARCHIVE_INVALID: soft immersion");
            R.immersed = version >= 8 ? r.f64() : 1.;
            if (!(R.immersed > 0. && R.immersed <= 1.)) throw std::invalid_argument("PHYSICS_ARCHIVE_INVALID: soft immersed fraction");
            R.settleDue = r.boolean();
            R.atRest = r.boolean();
            R.restHeld = version >= 7 && r.boolean();
            R.rowsReplaced = version >= 7 && r.boolean();
            R.restAdopt = version >= 9 && r.boolean();
            R.settleMaxMm = r.f64();
            R.settlePasses = static_cast<std::int32_t>(r.u32());
            R.releasedTies.clear();
            if (version >= 6)
                for (auto n = r.count(8); n; --n) R.releasedTies.insert(r.i64());
        } else {
            R.releasedTies.clear();
            R.submerged = R.in->immersionDensityKgPerM3 > 0.;
            R.immersed = 1.;
            R.atRest = false;
            R.restHeld = R.rowsReplaced = R.restAdopt = false;
            R.settleMaxMm = 0.;
            R.settlePasses = 0;
        }
        if (R.in->peelRevision == 2) {
            if (r.u32() != R.in->peelRevision) invalid("peel revision");
            if (freeRevision == 1) R.pendingTopologyChange = r.boolean();
        }
        R.mobile.clear();
        R.pins.clear();
        if (freeRevision == 2) {
            const auto end = R.E[0]*R.E[1]*R.E[2];
            for (auto n = r.count(12); n; --n) {
                auto gid = r.i64();
                auto key = r.u32();
                if (gid < 0 || gid >= end || key >= unsigned(R.m*R.m*R.m) ||
                    !R.mobile.emplace(gid,key).second) invalid("free piece key");
            }
            for (auto n = r.count(8); n; --n) {
                auto gid = r.i64();
                if (gid < 0 || gid >= end || !R.pins.insert(gid).second) invalid("free element");
            }
            R.pendingTopologyChange = r.boolean();
            R.anatomyRows = r.u32(); R.anatomyActive = r.u32();
            R.anatomyPenetrationMm = r.f64(); R.anatomyForceN = r.f64();
        }
        if (R.sheet) {
            impl_->read_faces(r, R);
        }
        R.coupleSeen.clear();
        if (version >= 19) {
            R.coupleSeen.resize(r.count(24));
            for (auto& t : R.coupleSeen) t = r.vec3();
        }
        R.declared = r.boolean();
        R.automatic = version >= 3 && r.boolean();
        R.centre = r.vec3();
        R.half = r.vec3();
        const auto np = r.count(12);
        std::vector<Piece> pieces(np);
        for (auto& p : pieces) {
            p.gid = r.i64();
            p.anchor = static_cast<std::int32_t>(r.u32());
            p.bits.resize(static_cast<std::size_t>(R.words));
            for (auto& word : p.bits) word = r.u64();
            p.z.resize(R.in->memorySize());
            for (auto& v : p.z) v = r.f64();
            if (grid_) p.parted = impl_->parted_faces(R, *grid_, p.gid);   // the grid restores first
            impl_->measure(R, p);
        }
        for (std::size_t p = 1; p < pieces.size(); ++p)
            if (pieces[p - 1].gid > pieces[p].gid || (pieces[p - 1].gid == pieces[p].gid && pieces[p - 1].anchor >= pieces[p].anchor))
                throw std::invalid_argument("PHYSICS_ARCHIVE_INVALID: soft piece order");
        std::vector<std::int64_t> lattice, rep;
        impl_->number_nodes(R, pieces, &lattice, &rep, nullptr);
        // Publication may be requested immediately after restore, before the first sync.
        R.pieceIndex.resize(np);
        std::iota(R.pieceIndex.begin(), R.pieceIndex.end(), 0);
        const auto nn = r.count(64);
        if (nn != lattice.size()) throw std::invalid_argument("PHYSICS_ARCHIVE_INVALID: soft nodes");
        R.u.assign(3 * nn, 0.);
        R.v.assign(3 * nn, 0.);
        for (std::size_t n = 0; n < nn; ++n) {
            if (r.i64() != lattice[n] || r.i64() != rep[n]) throw std::invalid_argument("PHYSICS_ARCHIVE_INVALID: soft node keys");
            for (int i = 0; i < 3; ++i) R.u[3 * n + static_cast<std::size_t>(i)] = r.f64();
            for (int i = 0; i < 3; ++i) R.v[3 * n + static_cast<std::size_t>(i)] = r.f64();
        }
        R.schedule = {};
        if (version == 14) R.schedule.load(r, nn);
        R.history.clear();
        if (version >= 2) {
            const auto depth = r.count(8);
            if (depth > Impl::HISTORY) throw std::invalid_argument("PHYSICS_ARCHIVE_INVALID: soft history");
            R.history.assign(depth, std::vector<double>(3 * nn, 0.));
            for (auto& h : R.history)
                for (auto& value : h) value = r.f64();
        }
        R.pieces = std::move(pieces);
        impl_->index_pieces(R);
        if (version < 5) R.settleDue = R.pieces.empty();
        R.nodeLattice = std::move(lattice);
        R.nodeRep = std::move(rep);
        R.loads.clear();
        for (auto n = r.count(56); n; --n) {
            PointLoad l;
            l.id = r.i64();
            l.rest = r.vec3();
            l.force = r.vec3();
            R.loads[l.id] = l;
        }
        R.holds.clear();
        for (auto n = r.count(64); n; --n) {
            HoldSpring h;
            h.id = r.i64();
            h.rest = r.vec3();
            h.target = r.vec3();
            h.stiffness = r.f64();
            R.holds[h.id] = h;
        }
        R.dirichlet.clear();
        for (auto n = r.count(140); n; --n) {
            DirichletRow d;
            d.id = r.i64();
            d.box.centre = r.vec3();
            for (auto& axis : d.box.axes) axis = r.vec3();
            d.box.half = r.vec3();
            d.components = r.u32();
            d.displacement = r.vec3();
            R.dirichlet[d.id] = d;
        }
        R.contacts.clear();
        for (auto n = r.count(65); n; --n) {
            ContactRow c;
            c.rest = r.vec3();
            c.normal = r.vec3();
            c.gap = r.f64();
            c.stiffness = r.f64();
            c.active = r.boolean();
            R.contacts.push_back(c);
        }
        R.exposure = ExposureLedger();
        R.exposure.peakTensile = r.f64();
        R.exposure.peakCompressive = r.f64();
        R.exposure.peakShear = r.f64();
        for (auto n = r.count(16); n; --n) {
            const auto cell = r.i64();
            R.exposure.doseStrainSeconds[cell] = r.f64();
        }
        for (auto n = r.count(8); n; --n) R.exposure.contused.push_back(r.i64());
        R.unconverged = r.u64();
        R.fallbackTicks = params.failureRevision >= 2 ? r.u64() : 0;
        R.rejectedSettles = params.failureRevision >= 2 ? r.u64() : 0;
        R.pending = {};
        if (version >= 4 && (R.pending.due = r.u64())) {
            R.pending.centre = r.vec3();
            R.pending.half = r.vec3();
            const auto count = r.count(8);
            if (!R.automatic || count > static_cast<std::uint64_t>(params.maxElements) + R.pins.size())
                invalid("pending region");
            for (std::size_t i = 0; i < count; ++i) {
                auto gid = r.i64();
                if (gid < 0 || gid >= R.E[0] * R.E[1] * R.E[2] || (i && gid <= R.pending.ids.back()))
                    invalid("pending element");
                R.pending.ids.push_back(gid);
            }
        }
        R.leaving.clear();
        R.support.reset();
        if (params.failureRevision >= 7 && r.boolean()) R.support = r.vec3();
        if (params.failureRevision >= 7)
            for (auto n = r.count(13); n; --n) {
                const auto gid = r.i64();
                const auto age = r.u32();
                if (age > static_cast<std::uint32_t>(Impl::LEAVE) || (!R.leaving.empty() && gid <= R.leaving.back().gid)) invalid("leaving element");
                R.leaving.push_back({gid, static_cast<std::int32_t>(age), r.boolean()});
            }
        R.drawn.clear();
        if (impl_->followHeld) for (auto n = r.count(8); n; --n) {
            R.drawn.push_back(r.i64());
            if (R.drawn.size() > 1 && R.drawn.back() <= R.drawn[R.drawn.size() - 2]) invalid("drawn element");
        }
        if (impl_->followHeld && !R.sheet) impl_->read_faces(r, R);
        if (R.automatic) {
            // Auto regions admit only populated elements and the grid can only lose material.
            R.candidates.clear();
            for (const auto& p : R.pieces)
                if (R.candidates.empty() || R.candidates.back() != p.gid) R.candidates.push_back(p.gid);
        } else impl_->candidates_of(R);
        R.include_pins();
        R.topoValid = false;
        R.fullCheck = true;
        R.embValid = false;
        R.rot.clear();
        R.overstretched.clear();
        R.solvedRot.clear();
        R.solver = std::make_shared<softsolve::Solver>();
        R.solverTopo = false;
    }
    std::vector<Impl::Region> fields, larger;
    if (params.fieldRevision) {
        if (grownIn) {
            larger.push_back(std::move(regions.back()));
            regions.pop_back();
        }
        fields.push_back(std::move(regions.back()));
        regions.pop_back();
        auto& R = regions[impl_->fieldOver];
        std::vector<std::vector<Impl::Region::NodeForce>*> all{&R.pull, &fields[0].rim};
        for (auto& G : larger) all.push_back(&G.rim);
        for (auto* forces : all) {
            forces->clear();
            for (auto n = r.count(48); n; --n) {
                const auto at = r.i64(), sample = r.i64();
                const double firm = r.f64();
                const auto force = r.vec3();
                if (at < 0 || sample < 0 || !(firm > 0.) || (!forces->empty() && at < forces->back().lattice)) throw std::invalid_argument("PHYSICS_ARCHIVE_INVALID: field forces");
                forces->push_back({at, sample, firm, force});
            }
        }
        R.seen.resize(r.count(8));
        for (auto& value : R.seen) value = r.f64();
        for (auto* values : {&fields[0].load, &fields[0].nodeShare}) {
            values->resize(r.count(8));
            for (auto& value : *values) value = r.f64();
        }
        if (fields[0].load.size() != 3 * fields[0].nodeShare.size()) throw std::invalid_argument("PHYSICS_ARCHIVE_INVALID: field load");
        R.under.clear();
    }
    Impl::layer_labels(regions,params.lawRevision >= 4);
    Impl::coupling_labels(regions, params.couplingRevision, false);
    impl_->released = std::move(released);
    impl_->coupleKn = params.couplingRevision >= 2 ? params.couplingNormalNPerMm3 : 0.;
    impl_->coupleKt = params.couplingRevision >= 2 ? params.couplingTangentialNPerMm3 : 0.;
    impl_->regions = std::move(regions);
    impl_->fields = std::move(fields);
    impl_->larger = std::move(larger);
    impl_->grownIn = grownIn;
    impl_->growing = {};
    impl_->field_take();
    freeSoft_ = freeRevision == 2;
    params_ = params;
    impl_->maxElements = params.maxElements;
}
