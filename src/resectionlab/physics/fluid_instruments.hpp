// Irrigation and suction at the instrument tips.
// Part of fluid.cpp, not a standalone header: fluid.cpp includes it once, at namespace scope, so the family still compiles as one
// unit with the same code and inlining.

// The rinse a cutter runs around its own tip: ``coaxialIrrigationMlPerMin`` of its scene entry (absent: none, as in every scene
// made before it), or the hand's ``irrigation``, which for such a tool is a flow in mL/min.
namespace {
double coaxial_flow(const NumericMap& hand, const InstrumentEntry& entry) {
    const double own = lookup(entry.numbers, "coaxialIrrigationMlPerMin", 0.);
    return own > 0. ? std::max(0., lookup(hand, "irrigationMlPerMin", lookup(hand, "irrigation", own))) : 0.;
}
}  // namespace

// A driven hand whose tool has an irrigation part with a flow, or a suction mouth with a vacuum.
bool Fluid::drives_liquid(World& world, int slot) const {
    const auto& hand = world.hands().hand[slot];
    if (!hand.inserted) return false;
    bool driven = hand.active;
    for (const auto& o : world.pending().outcomes)
        if (o.slot == slot_name(slot) && o.operation == "apply" && o.status != "refused") driven = true;
    if (!driven) return false;
    const auto& shape = world.tool_shape(slot);
    const auto* entry = scene_->instrument(hand.instrument);
    bool irrigates = false, sucks = false;
    for (const auto& part : shape.parts) {
        irrigates |= tool_flag(part.form) == ToolFlag::Irrigation;
        sucks |= tool_flag(part.form) == ToolFlag::Suction;
    }
    if (entry && coaxial_flow(hand.parameters, *entry) > 0.) return true;
    if (irrigates && (lookup(hand.parameters, "irrigationMlPerMin", 0.) > 0. || lookup(hand.parameters, "irrigation", 0.) > 0.))
        return true;
    const double aspiration = lookup(hand.parameters, "aspiration", entry ? lookup(entry->numbers, "defaultAspiration", 0.) : 0.);
    return sucks && (shape.suctionMouth || shape.flatTube) && aspiration > 0.;
}

void Fluid::sources(World& world, double h, bool* changed) {
    for (int slot = LEFT; slot <= RIGHT; ++slot) irrigation(world, slot, h, changed);
    bleeding(world, h, changed);
}

namespace {
bool driven(World& world, int slot) {
    const auto& hand = world.hands().hand[slot];
    if (!hand.inserted) return false;
    if (hand.active) return true;
    for (const auto& o : world.pending().outcomes)
        if (o.slot == slot_name(slot) && o.operation == "apply" && o.status != "refused") return true;
    return false;
}

// Distal point of part ``i`` (the end with the larger local z: +Z points toward tissue).
Vec3 distal(const ToolShape& shape, const std::vector<Capsule>& posed_parts, std::size_t i, double aperture) {
    const auto& part = shape.parts[i];
    const Vec3 a = part.a0 + part.a1 * aperture, b = part.b0 + part.b1 * aperture;
    return b.z >= a.z ? posed_parts[i].b : posed_parts[i].a;
}
}  // namespace

void Fluid::irrigation(World& world, int slot, double h, bool* changed) {
    auto& fh = hands_[static_cast<std::size_t>(slot)];
    const auto& hand = world.hands().hand[slot];
    const auto& shape = world.tool_shape(slot);
    std::size_t nozzle = shape.parts.size();
    for (std::size_t i = 0; i < shape.parts.size(); ++i)
        if (tool_flag(shape.parts[i].form) == ToolFlag::Irrigation) { nozzle = i; break; }
    const auto* entry = scene_->instrument(hand.instrument);
    const Tube* sleeve = shape.flatTube ? &*shape.flatTube : shape.suctionMouth ? &*shape.suctionMouth : nullptr;
    const double coaxial = entry && sleeve && nozzle == shape.parts.size() ? coaxial_flow(hand.parameters, *entry) : 0.;
    if ((nozzle == shape.parts.size() && !(coaxial > 0.)) || !driven(world, slot)) {
        fh.irrigationCarry = 0.;
        return;
    }
    double ml_per_min = coaxial > 0. ? coaxial : lookup(hand.parameters, "irrigationMlPerMin", -1.);
    if (ml_per_min < 0.) {
        const double share = std::clamp(lookup(hand.parameters, "irrigation", 0.), 0., 1.);
        ml_per_min = share * (entry ? lookup(entry->numbers, "irrigationMaxMlPerMin", number("irrigationMaxMlPerMin"))
                                    : number("irrigationMaxMlPerMin"));
    }
    if (!(ml_per_min > 0.)) {
        fh.irrigationCarry = 0.;
        return;
    }
    const double want = ml_per_min * 1000. / 60. * h / quantum_mm3_ + fh.irrigationCarry;
    const auto n = static_cast<std::int64_t>(std::floor(want));
    fh.irrigationCarry = want - double(n);
    if (n <= 0) return;
    const auto parts = posed(shape, world.tool_pose(slot), hand.aperture(shape));
    const Vec3 tip = coaxial > 0. ? posed(*sleeve, world.tool_pose(slot)).end : distal(shape, parts, nozzle, hand.aperture(shape));
    Quanta q{};
    q[IRRIGANT] = n;
    ledger_.irrigated[IRRIGANT] += n;
    deposit(world, open_cell_near(world, tip), q);
    fh.irrigatedMm3 += double(n) * quantum_mm3_;
    *changed = true;
}

void Fluid::suction(World& world, int slot, double h, std::vector<Sink>* sinks) {
    auto& fh = hands_[static_cast<std::size_t>(slot)];
    const auto& hand = world.hands().hand[slot];
    const auto& shape = world.tool_shape(slot);
    const Tube* mouth = shape.suctionMouth ? &*shape.suctionMouth : shape.flatTube ? &*shape.flatTube : nullptr;
    const bool flagged = std::any_of(shape.parts.begin(), shape.parts.end(),
                                     [](const ToolPart& p) { return tool_flag(p.form) == ToolFlag::Suction; });
    const auto* entry = scene_->instrument(hand.instrument);
    if (!mouth || !flagged || !entry || !driven(world, slot)) {
        fh.suctionCarry = 0.;
        return;
    }
    const double aspiration = std::clamp(lookup(hand.parameters, "aspiration", lookup(entry->numbers, "defaultAspiration", 0.)), 0., 1.);
    const double vacuum = 1000. * lookup(entry->numbers, "maxVacuumKPa", 40.) * aspiration;
    if (!(vacuum > 0.)) {
        fh.suctionCarry = 0.;
        return;
    }
    const Geometry& geo = *geo_;
    const auto* grid = world.find<MaterialGrid>();
    const Tube t = posed(*mouth, world.tool_pose(slot));
    const Vec3 centre = t.end;
    const double bore = 2. * t.innerRadius;
    const double length = lookup(entry->numbers, "suctionTubeLengthMm", t.length());
    const auto sp = scene_->spacing();
    const double sub = std::min({sp.x, sp.y, sp.z}) / GRID_N;
    const double reach = std::max(t.innerRadius, .5 * sub);
    // The local surface: the mouth's cell, else the cell below it.
    const auto v = scene_->to_voxel(centre);
    std::array<std::int64_t, 3> c{std::llround(v.x), std::llround(v.y), std::llround(v.z)};
    double surface = -INF;
    Quanta mix{};
    for (int below = 0; below < 2; ++below) {
        auto q = c;
        q[geo.upAxis] -= below * geo.upSign;
        bool ok = true;
        for (int a = 0; a < 3; ++a) ok &= q[a] >= 0 && q[a] < geo.shape[a];
        if (!ok) continue;
        const auto cell = grid->cell_of(q[0], q[1], q[2]);
        const auto it = liquid_.find(cell);
        if (it == liquid_.end()) continue;
        if (!sum(mix)) mix = it->second;
        surface = std::max(surface, surface_over(world, cell));
    }
    double share = 0.;
    if (std::isfinite(surface)) {
        const double z = std::clamp((surface + dot(geo.down, centre)) / reach, -1., 1.);   // surface - e(centre)
        share = (2. + 3. * z - z * z * z) / 4.;
    }
    std::int64_t total = sum(mix);
    double rho = number("bloodDensityKgPerM3"), mu = number("bloodViscosityPaS");
    if (total > 0) {
        const double r[3] = {number("bloodDensityKgPerM3"), number("irrigantDensityKgPerM3"), number("csfDensityKgPerM3")};
        const double m[3] = {number("bloodViscosityPaS"), number("irrigantViscosityPaS"), number("csfViscosityPaS")};
        rho = mu = 0.;
        for (int s = 0; s < SPECIES; ++s) {
            rho += r[s] * double(mix[s]) / double(total);
            mu += m[s] * double(mix[s]) / double(total);
        }
    }
    const double q = pressure_flow(vacuum, mu, rho, bore, length, M_PI * bore * bore / 4., number("entranceLossK"));
    fh.vacuumPa = vacuum;
    fh.submergedShare = share;
    fh.suctionFlowMm3PerS = q * share;
    if (!(share > 0.)) {
        fh.suctionCarry = 0.;
        return;
    }
    const double want = q * share * h / quantum_mm3_ + fh.suctionCarry;
    const auto demand = static_cast<std::int64_t>(std::floor(want));
    fh.suctionCarry = want - double(demand);
    if (demand <= 0) return;
    Sink sink;
    sink.cell = grid->cell_of(c[0], c[1], c[2]);
    if (!liquid_.count(sink.cell) || capacity(world, sink.cell) <= 0) sink.cell = open_cell_near(world, centre);
    sink.demand = demand;
    sink.slot = slot;
    sink.at = centre;
    sinks->push_back(sink);
}

// A sink without transport (no gravity): it takes from the cells nearest its point.
void Fluid::draw(World& world, const Sink& sink, bool* changed) {
    auto& fh = hands_[static_cast<std::size_t>(sink.slot)];
    const auto* grid = world.find<MaterialGrid>();
    std::vector<std::pair<double, std::int64_t>> near;
    for (const auto& [cell, q] : liquid_) {
        const auto ijk = grid->index(cell);
        const double d = norm(scene_->to_ras({double(ijk[0]), double(ijk[1]), double(ijk[2])}) - sink.at);
        if (d <= 1.75) near.push_back({d, cell});
    }
    std::sort(near.begin(), near.end());
    auto demand = sink.demand;
    std::int64_t got = 0;
    for (const auto& [d, cell] : near) {
        if (demand <= 0) break;
        const auto part = take(cell, demand);
        for (int s = 0; s < SPECIES; ++s) ledger_.aspirated[s] += part[s];
        demand -= sum(part);
        got += sum(part);
    }
    if (demand > 0) fh.suctionCarry = 0.;   // clipped to what is present: no deficit is carried
    fh.aspiratedMm3 += double(got) * quantum_mm3_;
    if (got) *changed = true;
}
