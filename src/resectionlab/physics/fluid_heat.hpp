// Electrodes and coagulation.
// Part of fluid.cpp, not a standalone header: fluid.cpp includes it once, at namespace scope, so the family still compiles as one
// unit with the same code and inlining.

// Electrical heat (after the hands moved, before the cutting family conducts the temperature field): a driven hand's
// electrode tips within the gap with retained tissue between them deposit the power into that tissue, by retained
// sub-samples, only into cells below the desiccation temperature.
void Fluid::electrodes(World& world, double dt) {
    for (auto& fh : hands_) fh.electricalJ = fh.electrodePowerW = 0., fh.electrodeCells = 0;
    auto* cutting = world.find<Cutting>();
    const auto* grid = world.find<MaterialGrid>();
    if (!cutting || !grid) return;
    auto& thermal = cutting->thermal();
    const double cap = Thermal::capacity(*scene_);
    const auto sp = scene_->spacing();
    const double sub = std::min({sp.x, sp.y, sp.z}) / GRID_N;
    for (int slot = LEFT; slot <= RIGHT; ++slot) {
        const auto& hand = world.hands().hand[slot];
        if (!hand.inserted) continue;
        bool driven = hand.active;
        for (const auto& o : world.pending().outcomes)
            if (o.slot == slot_name(slot) && o.operation == "apply" && o.status != "refused") driven = true;
        if (!driven) continue;
        const auto& shape = world.tool_shape(slot);
        const double aperture = hand.aperture(shape);
        const auto parts = posed(shape, world.tool_pose(slot), aperture);
        std::vector<Vec3> tips;
        double radius = 0.;
        for (std::size_t i = 0; i < shape.parts.size(); ++i)
            if (tool_flag(shape.parts[i].form) == ToolFlag::Electrode) {
                tips.push_back(distal(shape, parts, i, aperture));
                radius = std::max(radius, parts[i].radius);
            }
        if (tips.empty()) continue;
        Solid solid;
        solid.kind = SolidKind::Capsule;
        if (tips.size() >= 2) {
            if (norm(tips[0] - tips[1]) > number("electrodeMaxGapMm")) continue;
            solid.capsule = {tips[0], tips[1], radius};
        } else {
            solid.capsule = {tips[0], tips[0], radius + sub};
        }
        const auto* entry = scene_->instrument(hand.instrument);
        const double power = lookup(hand.parameters, "electrodePowerW",
                                    entry ? lookup(entry->numbers, "electrodePowerW", number("electrodePowerW"))
                                          : number("electrodePowerW"));
        if (!(power > 0.)) continue;
        const double desiccation = number("desiccationC");
        std::vector<std::pair<std::int64_t, int>> weights;
        int total = 0;
        for (const auto& cb : grid->samples_inside(solid)) {
            if (grid->owner(cb.cell)) continue;
            const auto found = thermal.cells.find(cb.cell);
            const double t = Thermal::AMBIENT + (found == thermal.cells.end() ? 0. : found->second.joules / cap);
            if (t >= desiccation) continue;
            weights.push_back({cb.cell, popcount(cb.bits)});
            total += popcount(cb.bits);
        }
        if (!total) continue;
        double delivered = 0.;
        for (const auto& [cell, w] : weights) {
            const double joules = power * dt * double(w) / double(total);
            thermal.pulse(cell, joules);
            delivered += joules;
        }
        electricalJ_ += delivered;
        auto& fh = hands_[static_cast<std::size_t>(slot)];
        fh.electricalJ = delivered;
        fh.electrodePowerW = delivered / dt;
        fh.electrodeCells = static_cast<std::int32_t>(weights.size());
    }
}

// The thermal damage integral of every heated cell above the ambient rate, coagulation at Omega >= 1, and the seals.
void Fluid::coagulation(World& world, double dt) {
    auto* cutting = world.find<Cutting>();
    if (!cutting) return;
    const auto& thermal = cutting->thermal();
    const double cap = Thermal::capacity(*scene_);
    const double a = number("arrheniusFrequencyPerS"), ea = number("arrheniusActivationJPerMol");
    const double base = a * std::exp(-ea / (GAS_CONSTANT * (Thermal::AMBIENT + 273.15)));
    // Both maps ascend by cell. Walk them together, including newly heated
    // cells, without changing the order of injury booking or dose updates.
    auto at = damage_.begin();
    for (const auto& [cell, c] : thermal.cells) {
        const double t = Thermal::AMBIENT + c.joules / cap;
        if (!(t > Thermal::AMBIENT)) continue;
        const double rate = a * std::exp(-ea / (GAS_CONSTANT * (t + 273.15))) - base;
        if (!(rate > 0.)) continue;
        if (!damageLookup_) {
            while (at != damage_.end() && at->first < cell) ++at;
            if (at == damage_.end() || at->first != cell) at = damage_.emplace_hint(at, cell, 0.);
        }
        auto& omega = damageLookup_ ? damage_[cell] : at->second;
        omega += rate * dt;
        if (omega >= 1. && coagulated_.insert(cell).second) cutting->book_injury(cell, CAUSE_COAGULATION);
    }
    if (wounds_.empty()) return;
    const auto* grid = world.find<MaterialGrid>();
    const Geometry& geo = *geo_;
    const auto sp = scene_->spacing();
    const double strength = number("sealStrengthNPerMm");
    if (auto* vessels = world.find<Vessels>()) {
        // Each cut end and each hole is its own seal (vessels.hpp), against the pressure its lumen rises to when it is shut.
        auto& stumps = vessels->stumps(world, wounds_);
        std::vector<int> open(wounds_.size(), 0), all(wounds_.size(), 0);
        for (auto& s : stumps) {
            auto& w = wounds_[std::size_t(s.wound)];
            const double phi = 1. - std::exp(-vessels->end_dose(world, s, w, damage_));
            s.burstPa = strength * phi / (vessels->nodes()[std::size_t(s.node)].calibreMm / 2.) * 1e6;
            if (s.sealed && s.closedPa >= s.burstPa) {
                s.sealed = false;
                ++s.bursts;
                ++w.bursts;
                s.burstShare = phi;
            } else if (!s.sealed && phi > 0. && phi > s.burstShare && s.closedPa < s.burstPa) {
                s.sealed = true;
            }
            const bool first = !all[std::size_t(s.wound)]++;
            open[std::size_t(s.wound)] += !s.sealed;
            if (phi != s.sealShare) woundsDirty_ = true;
            s.sealShare = phi;
            w.sealShare = first ? phi : std::min(w.sealShare, phi);
            w.burstPa = first ? s.burstPa : std::min(w.burstPa, s.burstPa);
        }
        for (std::size_t i = 0; i < wounds_.size(); ++i) {
            const bool sealed = all[i] > 0 && open[i] == 0;
            if (sealed != wounds_[i].sealed) { wounds_[i].sealed = sealed; woundsDirty_ = true; rest_ = false; }
            if (sealed) wounds_[i].flowMm3PerS = 0.;
        }
        return;
    }
    for (auto& w : wounds_) {
        // The seal is the wall around the opening: a wound cell's dose is its own, or its segment's neighbouring
        // cells' (a transected cell holds no tissue of its own); the wound seals as far as its least dosed cell.
        double least = INF;
        for (auto cell : w.cells) {
            double best = 0.;
            const auto own = damage_.find(cell);
            if (own != damage_.end()) best = own->second;
            const auto ijk = grid->index(cell);
            for (int ax = 0; ax < 3; ++ax)
                for (int sgn : {-1, 1}) {
                    auto q3 = ijk;
                    q3[ax] += sgn;
                    if (q3[ax] < 0 || q3[ax] >= geo.shape[ax]) continue;
                    const auto nb = cell + sgn * geo.stride[ax];
                    const auto seg = segmentOf_.find(nb);
                    if (seg == segmentOf_.end() || seg->second != w.segment) continue;
                    const auto d = damage_.find(nb);
                    if (d != damage_.end()) best = std::max(best, d->second);
                }
            least = std::min(least, best);
        }
        const double phi = std::isfinite(least) ? 1. - std::exp(-least) : 0.;
        const double calibre = w.segment >= 0 ? segments_[w.segment].calibreMm : std::min({sp.x, sp.y, sp.z});
        const double burst = strength * phi / (calibre / 2.) * 1e6;   // Laplace: P = S / r (N/mm^2 -> Pa)
        const double pressure = vessel_pressure(world, w.segment, w.position);
        if (phi != w.sealShare || burst != w.burstPa) woundsDirty_ = true;
        w.sealShare = phi;
        w.burstPa = burst;
        if (w.sealed && pressure >= burst) {
            w.sealed = false;
            ++w.bursts;
            w.burstShare = phi;
            woundsDirty_ = true;
        } else if (!w.sealed && phi > 0. && phi > w.burstShare && pressure < burst) {
            w.sealed = true;
            w.flowMm3PerS = 0.;
            woundsDirty_ = true;
        }
    }
}
