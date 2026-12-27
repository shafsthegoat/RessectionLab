// Electrodes and coagulation.
// Part of fluid.cpp, not a standalone header: fluid.cpp includes it once, at namespace scope, so the family still compiles as one
// unit with the same code and inlining.

// Electrical heat (after the hands moved, before the cutting family conducts the temperature field): a driven hand's
// electrode tips within the gap with retained tissue between them deposit the power into that tissue, by retained
// sub-samples, only into cells below the desiccation temperature.
void Fluid::electrodes(World& world, double dt) {
    for (auto& fh : hands_) fh.electricalJ = fh.electrodePowerW = fh.electrodeLostW = 0., fh.electrodeCells = 0;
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
        if (electrodeRevision_ == 1 && tips.size() == 2) {
            contact_electrodes(world, slot, tips, radius, power, dt);
            continue;
        }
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

// electrodeRevision 1. Current passes when each tip touches a conductor (retained tissue below desiccation, or liquid) and the
// tips do not touch each other. The declared power is spread as Joule heat sigma |E|^2 over the tissue samples and the liquid
// within a tip gap of the electrodes, E the field of two opposite point sources in one homogeneous medium (the current lines
// bend round no boundary: an approximation). What heats liquid leaves with it, and what would take a cell past desiccation
// boils its water: both are reported as lost, not deposited.
void Fluid::contact_electrodes(World& world, int slot, const std::vector<Vec3>& posedTips, double radius, double power, double dt) {
    auto& thermal = world.find<Cutting>()->thermal();
    const auto* grid = world.find<MaterialGrid>();
    const double cap = Thermal::capacity(*scene_), desiccation = number("desiccationC");
    const auto sp = scene_->spacing();
    const double sub = std::min({sp.x, sp.y, sp.z}) / GRID_N;
    const double gap = norm(posedTips[1] - posedTips[0]);
    if (gap <= 2. * radius) return;   // metal on metal: no current through the field
    // The grid is in the rest frame: the tips are taken back by the tissue's displacement at each of them.
    Vec3 tip[2] = {posedTips[0], posedTips[1]};
    if (const auto* soft = world.find<Soft>())
        for (auto& p : tip) {
            Vec3 u{};
            for (std::size_t r = 0; r < soft->region_count() && !any_nonzero(u); ++r)
                u = soft->displacement_at(static_cast<int>(r), {p})[0];
            p = p - u;
        }
    const double reach = radius + gap;
    auto density = [&](Vec3 p, bool* touched) {   // |E|^2, and which tips a conductor at p touches
        Vec3 e{};
        for (int k = 0; k < 2; ++k) {
            const Vec3 d = p - tip[k];
            const double r = std::max(norm(d), radius);
            if (norm(d) <= radius + sub) touched[k] = true;
            e = e + d * ((k ? -1. : 1.) / (r * r * r));
        }
        return dot(e, e);
    };
    bool touched[2] = {false, false};
    struct Share { std::int64_t cell; double weight, roomJ; };
    std::vector<Share> tissue;
    double total = 0.;
    Solid solid;
    solid.kind = SolidKind::Capsule;
    solid.capsule = {tip[0], tip[1], reach};
    const double wall = number("electrodeWallSPerM"), other = number("electrodeTissueSPerM");
    for (const auto& cb : grid->samples_inside(solid)) {
        if (grid->owner(cb.cell)) continue;
        const auto found = thermal.cells.find(cb.cell);
        const double room = cap * (desiccation - Thermal::AMBIENT) - (found == thermal.cells.end() ? 0. : found->second.joules);
        if (!(room > 0.)) continue;
        double w = 0.;
        for (int s = 0; s < 64; ++s)
            if (cb.bits >> s & 1) w += density(grid->sample_centre(cb.cell, s), touched);
        w *= segmentOf_.count(cb.cell) ? wall : other;
        tissue.push_back({cb.cell, w, room});
        total += w;
    }
    const double sigma[SPECIES] = {number("electrodeBloodSPerM"), number("electrodeSalineSPerM"), number("electrodeSalineSPerM")};
    std::int64_t lo[3], hi[3];
    const Vec3 v0 = scene_->to_voxel(tip[0]), v1 = scene_->to_voxel(tip[1]);
    const double a0[3] = {v0.x, v0.y, v0.z}, a1[3] = {v1.x, v1.y, v1.z}, step[3] = {sp.x, sp.y, sp.z};
    for (int a = 0; a < 3; ++a) {
        lo[a] = std::max<std::int64_t>(0, std::llround(std::min(a0[a], a1[a]) - reach / step[a]));
        hi[a] = std::min<std::int64_t>(geo_->shape[a] - 1, std::llround(std::max(a0[a], a1[a]) + reach / step[a]));
    }
    for (auto i = lo[0]; i <= hi[0]; ++i)
        for (auto j = lo[1]; j <= hi[1]; ++j)
            for (auto k = lo[2]; k <= hi[2]; ++k) {
                const auto cell = grid->cell_of(i, j, k);
                const auto it = liquid_.find(cell);
                if (it == liquid_.end()) continue;
                const Vec3 p = scene_->to_ras({double(i), double(j), double(k)});
                if (segment_distance(p, tip[0], tip[1]) > reach) continue;
                double w = 0.;
                for (int s = 0; s < SPECIES; ++s) w += sigma[s] * double(it->second[s]) / double(QUANTA_PER_SAMPLE);
                bool wets[2] = {false, false};
                const auto open = open_mask(*grid, cell);   // the liquid is spread over the cell's open samples
                double mean = 0.;
                for (int s = 0; s < 64; ++s)
                    if (open >> s & 1) mean += density(grid->sample_centre(cell, s), wets);
                w *= mean / std::max(1, popcount(open));
                // a cell's liquid reaches a tip inside it when it fills half of the cell
                if (double(sum(it->second)) >= .5 * double(this->cap(*grid, cell)))
                    for (int t = 0; t < 2; ++t) touched[t] = touched[t] || norm(p - tip[t]) <= radius + 2. * sub;
                total += w;
            }
    if (!(total > 0.) || !touched[0] || !touched[1]) return;
    double delivered = 0.;
    for (const auto& t : tissue) {
        const double joules = std::min(power * dt * t.weight / total, t.roomJ);
        thermal.pulse(t.cell, joules);
        delivered += joules;
    }
    electricalJ_ += delivered;
    auto& fh = hands_[static_cast<std::size_t>(slot)];
    fh.electricalJ = delivered;
    fh.electrodePowerW = delivered / dt;
    fh.electrodeLostW = power - delivered / dt;
    fh.electrodeCells = static_cast<std::int32_t>(tissue.size());
}

// The dose of a wound's least dosed stump (sealStumpRevision 1): the segment's cells touching the wound that still hold material
// and that no transection of the segment has taken (a nick leaves the vessel open), grouped through their 26 neighbours, each
// group taken at its most dosed cell. Where other cuts are all that touches the wound, the search goes on through them to the
// stumps of the whole gap. Infinite when the segment has no such cell left.
double Fluid::least_stump_dose(const MaterialGrid& grid, const Wound& w) const {
    std::vector<std::pair<std::int64_t, double>> around;
    std::vector<std::int64_t> cut, gap(w.cells);
    for (const auto& o : wounds_)
        if (o.segment == w.segment && o.openingMm2 >= w.openingMm2) cut.insert(cut.end(), o.cells.begin(), o.cells.end());
    std::sort(cut.begin(), cut.end());
    std::set<std::int64_t> seenCells(w.cells.begin(), w.cells.end());
    for (std::size_t at = 0, ring = gap.size(); at < gap.size(); ++at) {
        if (at == ring) {
            if (!around.empty()) break;
            ring = gap.size();
        }
        const auto q = grid.index(gap[at]);
        for (int i = -1; i <= 1; ++i)
            for (int j = -1; j <= 1; ++j)
                for (int k = -1; k <= 1; ++k) {
                    const std::int64_t r[3] = {q[0] + i, q[1] + j, q[2] + k};
                    if (r[0] < 0 || r[1] < 0 || r[2] < 0 || r[0] >= geo_->shape[0] || r[1] >= geo_->shape[1] || r[2] >= geo_->shape[2]) continue;
                    const auto nb = grid.cell_of(r[0], r[1], r[2]);
                    const auto seg = segmentOf_.find(nb);
                    if (seg == segmentOf_.end() || seg->second != w.segment || !seenCells.insert(nb).second) continue;
                    if (!grid.mask(nb) || std::binary_search(cut.begin(), cut.end(), nb)) {
                        gap.push_back(nb);
                        continue;
                    }
                    const auto d = damage_.find(nb);
                    around.push_back({nb, d == damage_.end() ? 0. : d->second});
                }
    }
    std::sort(around.begin(), around.end());
    std::vector<char> seen(around.size(), 0);
    double least = INF;
    for (std::size_t s = 0; s < around.size(); ++s) {
        if (seen[s]) continue;
        double best = 0.;
        std::vector<std::size_t> stack{s};
        seen[s] = 1;
        while (!stack.empty()) {
            const auto at = stack.back();
            stack.pop_back();
            best = std::max(best, around[at].second);
            const auto p = grid.index(around[at].first);
            for (std::size_t o = 0; o < around.size(); ++o) {
                const auto q = grid.index(around[o].first);
                if (seen[o] || std::llabs(p[0] - q[0]) > 1 || std::llabs(p[1] - q[1]) > 1 || std::llabs(p[2] - q[2]) > 1) continue;
                seen[o] = 1;
                stack.push_back(o);
            }
        }
        least = std::min(least, best);
    }
    return least;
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
        const double calibre = w.segment >= 0 ? segments_[w.segment].calibreMm : std::min({sp.x, sp.y, sp.z});
        // A transection bleeds from each of its stumps, so it seals no further than the least dosed of them.
        if (sealStumpRevision_ == 1 && w.openingMm2 >= M_PI * calibre * calibre / 4.) least = std::min(least, least_stump_dose(*grid, w));
        const double phi = std::isfinite(least) ? 1. - std::exp(-least) : 0.;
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
