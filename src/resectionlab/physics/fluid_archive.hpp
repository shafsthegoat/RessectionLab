// Canonical save, load and restore of the fluid family.
// Part of fluid.cpp, not a standalone header: fluid.cpp includes it once, at namespace scope, so the family still compiles as one
// unit with the same code and inlining.

void Fluid::save(Writer& w) const {
    for (auto v : declared_) w.i64(v);
    w.u64(liquid_.size());
    for (const auto& [cell, q] : liquid_) {
        w.i64(cell);
        for (auto x : q) w.i64(x);
    }
    for (const Quanta* q : {&ledger_.declared, &ledger_.irrigated, &ledger_.bled, &ledger_.aspirated, &ledger_.spilled})
        for (auto x : *q) w.i64(x);
    for (const auto& h : hands_)
        for (double x : {h.irrigationCarry, h.suctionCarry, h.aspiratedMm3, h.irrigatedMm3, h.suctionFlowMm3PerS,
                         h.submergedShare, h.vacuumPa, h.electricalJ, h.electrodePowerW}) w.f64(x);
    for (const auto& h : hands_) w.u32(static_cast<std::uint32_t>(h.electrodeCells));
    w.u64(wounds_.size());
    for (const auto& wound : wounds_) wound.save(w);
    w.u64(damage_.size());
    for (const auto& [cell, omega] : damage_) {
        w.i64(cell);
        w.f64(omega);
    }
    w.u64(coagulated_.size());
    for (auto cell : coagulated_) w.i64(cell);
    w.u64(pressureOverride_.size());
    for (const auto& [segment, pa] : pressureOverride_) {
        w.i64(segment);
        w.f64(pa);
    }
    w.f64(electricalJ_);
    w.f64(velocity_);
    w.u64(heads_.size());
    for (const auto& [cell, x] : heads_) {
        w.i64(cell);
        w.f64(x);
    }
    w.u64(coupled_.size());
    for (auto c : coupled_) w.u8(c);
    if (version() >= 3) {
        w.u64(intrusion_.size());
        for (const auto& [cell, q] : intrusion_) {
            w.i64(cell);
            w.i64(q);
        }
    }
    if (version() >= 4) {   // F7: the steady record and the solve revision
        w.u32(static_cast<std::uint32_t>(solveRevision_));
        w.u64(switchedCells_.size());
        for (auto c : switchedCells_) w.i64(c);
        w.u32(static_cast<std::uint32_t>(steadyRevision_));
        w.boolean(steadyHold_);
        w.u32(steadyTicks_);
        w.u64(signature_.size());
        for (const auto& g : signature_) {
            w.i64(g.outlet);
            w.i64(g.cells);
            w.f64(g.flow);
            w.boolean(g.sealed);
        }
        if (version() >= 5) {   // the entry window and the time held
            w.u32(heldTicks_);
            w.i64(windowBled_);
            w.u64(windowBase_.size());
            for (const auto& [cell, q] : windowBase_) {
                w.i64(cell);
                for (auto x : q) w.i64(x);
            }
        }
    }
    if (version() >= 6)
        for (const auto& h : hands_) w.f64(h.electrodeLostW);
}

void Fluid::load(Reader& r, std::uint32_t version) {
    supplyValid_ = false;
    forestValid_ = false;
    if (version < 1 || version > VERSION) throw std::invalid_argument("PHYSICS_ARCHIVE_INVALID: fluid version");
    if ((version >= 6) != (electrodeRevision_ == 1)) throw std::invalid_argument("PHYSICS_ARCHIVE_INVALID: fluid electrode revision");
    for (auto& v : declared_) v = r.i64();
    liquid_.clear();
    for (auto n = r.count(32); n; --n) {
        const auto cell = r.i64();
        Quanta q{};
        for (auto& x : q) x = r.i64();
        liquid_[cell] = q;
    }
    for (Quanta* q : {&ledger_.declared, &ledger_.irrigated, &ledger_.bled, &ledger_.aspirated, &ledger_.spilled})
        for (auto& x : *q) x = r.i64();
    for (auto& h : hands_)
        for (double* x : {&h.irrigationCarry, &h.suctionCarry, &h.aspiratedMm3, &h.irrigatedMm3, &h.suctionFlowMm3PerS,
                          &h.submergedShare, &h.vacuumPa, &h.electricalJ, &h.electrodePowerW}) *x = r.f64();
    for (auto& h : hands_) h.electrodeCells = static_cast<std::int32_t>(r.u32());
    wounds_.clear();
    for (auto n = r.count(8); n; --n) {
        Wound wound;
        wound.load(r);
        wounds_.push_back(std::move(wound));
    }
    damage_.clear();
    for (auto n = r.count(16); n; --n) {
        const auto cell = r.i64();
        damage_[cell] = r.f64();
    }
    coagulated_.clear();
    for (auto n = r.count(8); n; --n) coagulated_.insert(r.i64());
    pressureOverride_.clear();
    for (auto n = r.count(16); n; --n) {
        const auto segment = static_cast<std::int32_t>(r.i64());
        pressureOverride_[segment] = r.f64();
    }
    electricalJ_ = r.f64();
    velocity_ = r.f64();
    heads_.clear();
    for (auto n = r.count(16); n; --n) {
        const auto cell = r.i64();
        heads_.push_back({cell, r.f64()});
    }
    std::sort(heads_.begin(), heads_.end());
    coupled_.clear();
    if (version >= 2)
        for (auto n = r.count(1); n; --n) {
            const auto c = r.u8();
            if (c > 1) throw std::invalid_argument("PHYSICS_ARCHIVE_INVALID: fluid coupling");
            coupled_.push_back(c);
        }
    // S8: the capacity soft tissue takes from each liquid cell, as the last tick left it. It is state: the next tick
    // compares the tissue's new intrusion with it, and a change wakes the pool and settles any excess. Before version
    // 3 a restore cleared it, so the tick after a restore settled cells the uninterrupted run left alone.
    intrusion_.clear();
    if (version >= 3) {
        for (auto n = r.count(16); n; --n) {
            const auto cell = r.i64();
            intrusion_[cell] = r.i64();
        }
        if (intrusion_.empty() && version == 3) throw std::invalid_argument("PHYSICS_ARCHIVE_INVALID: fluid intrusion");
    }
    // The declaration an archive carries is the world's; an archive older than version 4 declares neither revision, whatever the
    // process or the environment would give a world created new. The carried switches belong to the history of the archived run.
    steadyHold_ = false;
    steadyTicks_ = 0;
    heldTicks_ = 0;
    windowBled_ = 0;
    signature_.clear();
    windowBase_.clear();
    switchedCells_.clear();
    solveRevision_ = steadyRevision_ = 0;
    if (version >= 4) {
        const auto solve = r.u32();
        if (solve > 1) throw std::invalid_argument("PHYSICS_ARCHIVE_INVALID: fluid solve revision");
        solveRevision_ = noWarm_ ? 0 : static_cast<int>(solve);
        switchedCells_.clear();
        for (auto n = r.count(8); n; --n) switchedCells_.push_back(r.i64());
        const auto revision = r.u32();
        if (revision > 1) throw std::invalid_argument("PHYSICS_ARCHIVE_INVALID: fluid steady revision");
        steadyRevision_ = noHold_ ? 0 : static_cast<int>(revision);
        steadyHold_ = r.boolean() && steadyRevision_ >= 1;
        steadyTicks_ = r.u32();
        for (auto n = r.count(25); n; --n) {
            WoundSignature g;
            g.outlet = r.i64();
            g.cells = r.i64();
            g.flow = r.f64();
            g.sealed = r.boolean();
            signature_.push_back(g);
        }
        if (version >= 5) {
            heldTicks_ = r.u32();
            windowBled_ = r.i64();
            for (auto n = r.count(32); n; --n) {
                const auto cell = r.i64();
                Quanta q{};
                for (auto& x : q) x = r.i64();
                windowBase_.push_back({cell, q});
            }
        }
    }
    if (version >= 6)
        for (auto& h : hands_) h.electrodeLostW = r.f64();
}

void Fluid::restored(World& world) {
    coupledEpoch_ = coupledRevision_ = ~std::uint64_t(0);
    regionValid_ = false;
    // F7: a restored hold stays a hold: the uninterrupted run carries the pool on, so a restore must not wake and solve it.
    rest_ = steadyHold_;
    // A world that declares the steady revision counts its entry window across a restore: the grid is the one the archive carried, so
    // the restored first tick is not "a changed grid" (revision 0 keeps its old rule, bit for bit).
    if ((steadyHold_ || steadyRevision_ >= 1) && world.find<MaterialGrid>()) restRevision_ = world.find<MaterialGrid>()->revision();
    published_ = false;
    dirty_.clear();
    publishedDamage_.clear();
    woundsDirty_ = true;
    deformValid_ = false;
    touched_.clear();
    sys_->clear();
    sys_->occupied.clear();
    sys_->objects.clear();
    sys_->undrawn = false;
    if (displacement_ && world.clock().ticks && world.find<MaterialGrid>()) {
        std::vector<std::int64_t> ignored;
        solids(world, &ignored);
        sys_->previous.clear();
    }
    timing_ = Timing();
    supplyValid_ = false;
    forestValid_ = false;
}
