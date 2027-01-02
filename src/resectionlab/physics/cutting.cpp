#include "cutting.hpp"

#include <algorithm>
#include <cstdlib>
#include <chrono>
#include <cmath>
#include <limits>
#include <stdexcept>
#include <set>
#include <unordered_map>
#include <unordered_set>

#include "contact.hpp"
#include "grasp.hpp"
#include "pool.hpp"
#include "rigid.hpp"
#include "soft.hpp"
#include "tools.hpp"

namespace resectionlab::physics {

namespace {

constexpr double INF = std::numeric_limits<double>::infinity();
constexpr double SCRAPE_DEPTH_MM = 1.75;   // how far under a pressed edge a layer on the bone is looked for: its thickness and a step of the bone
constexpr double DEFAULT_EDGE_RADIUS_MM = .01;        // B2's fixture wedge (not from the literature)
constexpr double DEFAULT_INCLUDED_ANGLE_DEG = 15.;
// ``bladeRevision`` 2: how many samples the swept volume may run ahead of what the rows have paid, once the edge has gone past them. The rows see the
// lattice along lines and the kerf meets it in whole samples: without this a sample stays standing in the wall of the cut, or across it, here and there.
constexpr double KERF_DEBT = 16.;
constexpr double MAX_ADVANCE_MM = 1.;   // one tick's kerf never runs further than the contact sweep's chunk
constexpr double WALL_N_PER_MM = 1e6;   // an edge row on material without a cutting toughness: never cut
constexpr int MAX_TRIAL_STEPS = 64;
constexpr std::size_t LOOSE_SAMPLES = 16;  // ASSUMED: fewer than this on their own are a chip of the cut, not a side of it
constexpr std::size_t HOLE_LINKS = 6;   // ASSUMED: a hole in a blade's own cut of at most 0.4 mm2 at the 0.25 mm pitch
constexpr double SAME_CUT_MM = .5;      // ASSUMED: a blade this close beside a cut, along its plane, goes on in that cut

double now_ms() {
    return std::chrono::duration<double, std::milli>(std::chrono::steady_clock::now().time_since_epoch()).count();
}

[[noreturn]] void invalid(const std::string& what) { throw std::invalid_argument("PHYSICS_CUTTING_INVALID: " + what); }

double number(const NumericMap& map, const char* key, double fallback) {
    for (const auto& [k, v] : map)
        if (k == key) return v;
    return fallback;
}
// Scissor revision 3: only closure pays fracture work. A stroke with
// either back or the blunt toe still meets the normal contact law.
bool guarded_scissors(const InstrumentEntry* entry) {
    return entry && number(entry->numbers, "closingEdgeRevision", 1.) == 3.;
}

bool translating_edge(const ToolPart& part, const InstrumentEntry* entry) {
    return tool_flag(part.form) == ToolFlag::SharpEdge &&
           !(part.form == Form::ScissorEdge && guarded_scissors(entry));
}

// A sub-sample that held the guard can leave the spinning flute with no
// chip to take. Name the solid from Contact's own tip/shaft probe. Neither
// contact nor an empty cutting sweep establishes a bridge or a minimum load.
const char* rotary_contact_note(const ToolShape& shape, const HandContact& hand) {
    if (!hand.stiff || hand.tool || !hand.stop.held) return nullptr;
    const bool cylinder = shape.flatTube && !shape.flatTube->openBore;
    const char* note = nullptr;
    for (const auto& met : hand.stop.tissue) {
        if (met.solid < 0) continue;
        // tool_solids skips working capsules in favour of an exact tube
        // at the end. Map that last index back to its rotary working part.
        int index = met.solid;
        Form form = Form::Count;
        for (const auto& part : shape.parts) {
            if (shape.flatTube && part.role == Role::Working) continue;
            if (index-- == 0) { form = part.form; break; }
        }
        if (cylinder && index == 0)
            for (const auto& part : shape.parts)
                if (part.role == Role::Working) { form = part.form; break; }
        if (form == Form::FlutedBurr) note = "HEAD_ON_STIFF";
        if (!cylinder) continue;
        if (form == Form::GuardFoot) note = "FOOT_ON_STIFF";
        else if (!note && form == Form::GuardPost) note = "POST_ON_STIFF";
        else if (!note && form == Form::SideCutter) note = "FLUTE_ON_STIFF";
    }
    return note;
}

bool has(const NumericMap& map, const char* key) {
    for (const auto& [k, v] : map)
        if (k == key) return true;
    return false;
}

double capsule_clearance(Vec3 a, Vec3 b, double radius, Vec3 p, Vec3* closest) {
    const Vec3 d = b - a;
    const double dd = dot(d, d);
    const double t = dd > 0. ? std::clamp(dot(p - a, d) / dd, 0., 1.) : 0.;
    const Vec3 q = a + t * d;
    if (closest) *closest = q;
    return norm(p - q) - radius;
}

double angle_between(Quat a, Quat b) {
    return 2. * std::acos(std::min(1., std::fabs(dot(unit(a), unit(b)))));
}

double point_segment(Vec3 p, Vec3 a, Vec3 b) {
    const Vec3 d = b - a;
    const double dd = dot(d, d);
    const double t = dd > 0. ? std::clamp(dot(p - a, d) / dd, 0., 1.) : 0.;
    return norm(p - a - t * d);
}

// The unit eigenvector of the largest eigenvalue of a symmetric 3x3 (cyclic Jacobi).
Vec3 principal(const hex8::M3& m, double* value) {
    double a[3][3] = {{m[0], m[1], m[2]}, {m[3], m[4], m[5]}, {m[6], m[7], m[8]}};
    double v[3][3] = {{1, 0, 0}, {0, 1, 0}, {0, 0, 1}};
    for (int sweep = 0; sweep < 32; ++sweep) {
        const double off = a[0][1] * a[0][1] + a[0][2] * a[0][2] + a[1][2] * a[1][2];
        if (off < 1e-30) break;
        for (int p = 0; p < 2; ++p)
            for (int q = p + 1; q < 3; ++q) {
                if (std::fabs(a[p][q]) < 1e-300) continue;
                const double theta = (a[q][q] - a[p][p]) / (2. * a[p][q]);
                const double t = (theta >= 0. ? 1. : -1.) / (std::fabs(theta) + std::sqrt(theta * theta + 1.));
                const double c = 1. / std::sqrt(t * t + 1.), s = t * c;
                for (int k = 0; k < 3; ++k) {
                    const double akp = a[k][p], akq = a[k][q];
                    a[k][p] = c * akp - s * akq;
                    a[k][q] = s * akp + c * akq;
                }
                for (int k = 0; k < 3; ++k) {
                    const double apk = a[p][k], aqk = a[q][k];
                    a[p][k] = c * apk - s * aqk;
                    a[q][k] = s * apk + c * aqk;
                }
                for (int k = 0; k < 3; ++k) {
                    const double vkp = v[k][p], vkq = v[k][q];
                    v[k][p] = c * vkp - s * vkq;
                    v[k][q] = s * vkp + c * vkq;
                }
            }
    }
    int best = 0;
    for (int i = 1; i < 3; ++i)
        if (a[i][i] > a[best][best]) best = i;
    *value = a[best][best];
    return unit(Vec3{v[0][best], v[1][best], v[2][best]});
}

}  // namespace

void HandCut::save(Writer& w) const {
    w.f64(capacityCarryMm3);
    w.f64(aspirationCarryMm3);
    w.str(jawInstrument);
    w.f64(jawAperture);
    w.f64(areaTotalMm2);
    w.f64(workTotalNmm);
    w.boolean(frontValid);
    w.str(frontInstrument);
    w.vec3(front.position);
    w.quat(front.quaternion);
    w.str(law);
    w.str(reason);
    w.i64(removedSubSamples);
    w.i64(emptiedCells);
    w.f64(edgeLengthMm);
    w.f64(lineLoadNPerMm);
    w.f64(requiredNPerMm);
    w.f64(advanceMm);
    w.f64(areaMm2);
    w.f64(workNmm);
    w.f64(wedgeMm);
    w.vec3(edgeForce);
    const auto& s = rotary;
    for (double x : {s.thrust, s.torque, s.feed, s.chip, s.area, s.handJ, s.spindleJ, s.workJ,
                     s.pendingJ, s.breakN, s.fractured}) w.f64(x);
    w.u64(kerfMm3.size());
    for (const auto& [label, volume] : kerfMm3) {
        w.u32(label);
        w.f64(volume);
    }
}

void HandCut::load(Reader& r, std::uint32_t version) {
    *this = HandCut();
    capacityCarryMm3 = r.f64();
    aspirationCarryMm3 = r.f64();
    if (version == 1) {   // the push law's per-part loads: no longer state
        for (auto n = r.count(25); n; --n) {
            r.vec3();
            r.u8();
        }
    }
    jawInstrument = r.str();
    jawAperture = r.f64();
    if (version >= 2) {
        areaTotalMm2 = r.f64();
        workTotalNmm = r.f64();
        frontValid = r.boolean();
        frontInstrument = r.str();
        front.position = r.vec3();
        front.quaternion = r.quat();
    }
    law = r.str();
    reason = r.str();
    removedSubSamples = r.i64();
    emptiedCells = r.i64();
    edgeLengthMm = r.f64();
    lineLoadNPerMm = r.f64();
    requiredNPerMm = r.f64();
    advanceMm = r.f64();
    if (version >= 2) {
        areaMm2 = r.f64();
        workNmm = r.f64();
        wedgeMm = r.f64();
        edgeForce = r.vec3();
    }
    if (version >= 4) {
        auto& s = rotary;
        for (auto* x : {&s.thrust, &s.torque, &s.feed, &s.chip, &s.area, &s.handJ, &s.spindleJ, &s.workJ,
                        &s.pendingJ, &s.breakN, &s.fractured}) *x = r.f64();
    }
    if (version >= 3) {
        for (auto n = r.count(12); n; --n) {
            const auto label = r.u32();
            const auto volume = r.f64();
            if (label > 65535 || !(volume >= -KERF_DEBT) || !std::isfinite(volume)) invalid("kerf");
            kerfMm3[static_cast<std::uint16_t>(label)] = volume;
        }
    }
}

Cutting::Cutting(std::shared_ptr<const Scene> scene) : scene_(std::move(scene)) {
    if (!scene_ || !scene_->material()) invalid("the cutting family needs the material grid");
    if (const char* paths = std::getenv("RESECTIONLAB_REFERENCE_PATHS")) {
        std::string names = "," + std::string(paths) + ",";
        names.erase(std::remove(names.begin(), names.end(), ' '), names.end());
        globalPad_ = names.find(",cutting-global-pad,") != std::string::npos;
        allStrains_ = names.find(",cutting-all-strains,") != std::string::npos;
        fineBuckets_ = names.find(",cutting-fine-buckets,") != std::string::npos;
        kerfRescan_ = names.find(",cutting-kerf-rescan,") != std::string::npos;
        wholeGather_ = names.find(",cutting-whole-gather,") != std::string::npos;
        serialGather_ = names.find(",cutting-serial-gather,") != std::string::npos;
        serialFront_ = names.find(",cutting-serial-front,") != std::string::npos;
        fullStrainViews_ = names.find(",cutting-full-strain-views,") != std::string::npos;
        perRowPuncture_ = names.find(",cutting-per-row-puncture,") != std::string::npos;
        fullBridgeFlood_ = names.find(",bridge-full-flood,") != std::string::npos;
        thermal_.streamHeat = names.find(",cutting-stream-heat,") != std::string::npos ||
                              names.find(",cutting-scan-heat,") != std::string::npos;
        thermal_.mapHeat = names.find(",cutting-map-heat,") != std::string::npos;
        thermal_.scanFaces = names.find(",cutting-scan-heat,") != std::string::npos;
        thermal_.fullBox = names.find(",cutting-full-box,") != std::string::npos;
        thermal_.mapRows = names.find(",cutting-map-rows,") != std::string::npos;
        thermal_.refitDeposits = names.find(",cutting-refit-deposits,") != std::string::npos;
    }
    for (const auto& entry : scene_->instruments()) if (has(entry.numbers, "biteRevision")) {
        if (number(entry.numbers, "biteRevision", 0.) != 1. ||
            !(number(entry.numbers, "biteThicknessMm", 0.) > 0.) ||
            !(number(entry.numbers, "biteForceN", 0.) > 0.) ||
            !(number(entry.numbers, "biteShearRatio", 0.) > 0.) ||
            entry.shape.defaultAperture != entry.shape.maxAperture || entry.shape.minAperture != 0.)
            invalid("bite declaration");
        punch_throat(entry.shape, Pose{}, entry.shape.maxAperture);
    }
    materials_.assign(65536, CutMaterial());
    parting_.assign(65536, false);
    for (const auto& entry : scene_->label_table()) {
        auto& m = materials_[entry.label];
        const auto& p = entry.properties;
        m.density = number(p, "densityKgPerM3", 0.);
        for (const auto& adjacent : scene_->label_table()) {
            const double group = number(adjacent.properties, "interfaceClass", 0.);
            if (!(group > 0. && group <= 65535.) || adjacent.label == entry.label) continue;
            const double cost = number(p, ("peelNPerMm" + std::to_string(int(group))).c_str(), 0.);
            if (cost < 0.) invalid("negative interface toughness");
            if (cost > 0.) interfaces_[{entry.label, adjacent.label}] = cost, parting_[entry.label] = true;
        }
        m.scrape = number(p, "scrapeNPerMm", 0.);
        m.scrapePress = number(p, "scrapePressN", 0.);
        if (!(m.scrape >= 0.) || !(m.scrapePress >= 0.) || !std::isfinite(m.scrape + m.scrapePress))
            invalid("scrape resistance of label " + std::to_string(entry.label));
        scrapes_ |= m.scrape > 0.;
        const double scrapeRevision = number(p, "scrapeRevision", 2.);
        if (scrapeRevision != 2. && scrapeRevision != 3.) invalid("scrapeRevision of " + std::to_string(entry.label));
        m.scrapeBesideCut = m.scrape > 0. && scrapeRevision == 3.;
        m.energy = number(p, "specificCuttingEnergyJPerMm3", 0.);
        m.feedMPa = number(p, "feedCoefficientMPa", 0.);
        m.exponent = number(p, "chipExponent", 1.);
        m.bendingMPa = number(p, "bendingStrengthMPa", 0.);
        m.requiresShear = has(p, "bendingStrengthMPa") || number(p, "platePurchase", 0.) > 0.;
        m.pointMPa = number(p, "indentationHardnessMPa", 0.);   // rotary revision 2: a drill point's indentation
        if (const double wetRate = number(p, "liquidCoolingPerS", 0.); wetRate != 0.) {   // thermal.hpp, LIQUID COOLING
            if (!(wetRate > 0.) || !std::isfinite(wetRate)) invalid("liquid cooling rate of label " + std::to_string(entry.label));
            if (thermal_.wetRate.size() <= entry.label) thermal_.wetRate.resize(std::size_t(entry.label) + 1, 0.);
            thermal_.wetRate[entry.label] = wetRate;
        }
        if (m.energy < 0. || m.feedMPa < 0. || m.exponent <= 0. || m.exponent > 1. || m.bendingMPa < 0. ||
            m.pointMPa < 0.)
            invalid("rotary parameters of label " + std::to_string(entry.label));
        m.toughness = number(p, "cuttingToughnessNPerMm", 0.);
        m.wedgeMPa = number(p, "wedgeResistanceMPa", 0.);
        m.edgeCuttable = has(p, "cuttingToughnessNPerMm");
        m.punctureMPa = number(p, "punctureStrengthMPa", 0.);
        m.punctures = has(p, "punctureStrengthMPa");
        const double blunt = number(p, "bluntRevision", 0.);
        if (blunt != 0. && blunt != 1. && blunt != 2.) invalid("bluntRevision of label " + std::to_string(entry.label));
        m.overloads = blunt != 0.;
        const double necks = number(p, "necksTear", 0.);
        if (necks != 0. && necks != 1. && necks != 2.) invalid("necksTear of label " + std::to_string(entry.label));
        m.necksTear = static_cast<int>(necks);
        m.tipOverloads = number(p, "tipOverloads", 0.) > 0.;
        const double indentation = number(p, "indentationRevision", 1.);
        if (indentation != 1. && indentation != 2.) invalid("indentationRevision of label " + std::to_string(entry.label));
        m.loadedIndentation = indentation == 2.;
        m.sectionPressure = blunt == 2.;
        m.fragmentation = number(p, "fragmentationRelativeRate", 0.);
        m.kind = static_cast<std::int32_t>(number(p, "fragmentationKind", -1.));
        m.vessel = number(p, "vesselWall", 0.) != 0.;
        if (m.toughness < 0. || m.wedgeMPa < 0. || m.punctureMPa < 0. || m.fragmentation < 0. ||
            (m.punctures && !(m.punctureMPa > 0.)))
            invalid("parameters of label " + std::to_string(entry.label));
    }
    // F6c, vesselCutRevision 1 (a label property): a vessel-wall label is a thin-walled tube within its cells. Its edge
    // cost per swept area is the wall's cutting toughness times the wall's share of the raster section,
    // Gc = Gc_wall pi d t / A, with d the calibre of the label's segments (the scene's vessel segments), t = ratio d the wall,
    // and A = max(h^2, n V / L) the raster's section (n cells of volume V along the segment's length L): severing the
    // raster then pays Gc_wall pi d t, the wall's own cross-section, not the solid voxel's. Labels with segments of mixed
    // calibre take the cell-weighted means. Without the property the label keeps its own cuttingToughnessNPerMm.
    {
        const auto sp = scene_->spacing();
        const double h = std::min({sp.x, sp.y, sp.z}), cellMm3 = sp.x * sp.y * sp.z;
        std::unordered_map<std::uint16_t, std::array<double, 3>> acc;   // label -> (cells, sum d, sum A)
        if (const auto* fluid = scene_->fluid()) {
            const auto& labels = scene_->labels();
            for (const auto& seg : fluid->segments) {
                const double n = double(seg.cells.size());
                const double area = std::max(h * h, n * cellMm3 / std::max(seg.lengthMm, 1e-9));
                for (auto c : seg.cells) {
                    auto& a = acc[labels[static_cast<std::size_t>(c)]];
                    a[0] += 1.;
                    a[1] += seg.calibreMm;
                    a[2] += area;
                }
            }
        }
        for (const auto& entry : scene_->label_table()) {
            auto& m = materials_[entry.label];
            const auto& p = entry.properties;
            const double revision = number(p, "vesselCutRevision", 0.);
            if (revision == 0.) continue;
            if (revision != 1. || !m.vessel) invalid("vesselCutRevision of label " + std::to_string(entry.label));
            const double wall = number(p, "vesselWallCuttingToughnessNPerMm", -1.);
            const double ratio = number(p, "wallThicknessRatio", -1.);
            if (!(wall > 0.) || !(ratio > 0. && ratio < .5)) invalid("vessel wall parameters of label " + std::to_string(entry.label));
            const auto found = acc.find(entry.label);
            const double d = found != acc.end() ? found->second[1] / found->second[0] : h;
            const double area = found != acc.end() ? found->second[2] / found->second[0] : h * h;
            m.toughness = wall * M_PI * d * (ratio * d) / area;
            m.edgeCuttable = true;
        }
    }
    for (const auto& entry : scene_->instruments()) {
        const double bond = number(entry.numbers, "bondReleaseRevision", 1.);
        const double group = number(entry.numbers, "bondReleaseClass", 0.);
        if (bond != 1. && (bond != 2. || !(group > 0. && group <= 65535. && group == std::floor(group))))
            invalid("bondReleaseRevision of " + entry.id);
        const double puncture = number(entry.numbers, "rotaryPunctureRevision", 1.);
        if (puncture != 1. && (puncture != 2. || number(entry.numbers, "rotaryRevision", 0.) != 3. ||
            std::none_of(entry.shape.parts.begin(), entry.shape.parts.end(),
                         [](const auto& p) { return tool_flag(p.form) == ToolFlag::RotaryCutter; })))
            invalid("rotaryPunctureRevision of " + entry.id);
        const double face = number(entry.numbers, "burrFaceRevision", 1.);
        if (face != 1.) {
            const auto& tube = entry.shape.flatTube;
            const auto& parts = entry.shape.parts;
            const auto burr = std::find_if(parts.begin(), parts.end(), [](const auto& part) {
                return part.form == Form::FlutedBurr;
            });
            if (face != 2. || !tube || tube->openBore || burr == parts.end() || burr->role != Role::Working ||
                norm(burr->a0 - tube->start) || norm(burr->b0 - tube->end) || norm(burr->a1) || norm(burr->b1) ||
                tube->outerRadius != burr->radius || number(entry.numbers, "rotaryRevision", 0.) != 3. ||
                number(entry.numbers, "rotaryContactRevision", 0.) != 2.)
                invalid("burrFaceRevision of " + entry.id);
        }
        const double closing = number(entry.numbers, "closingEdgeRevision", 1.);
        if (closing != 1. && closing != 2. && closing != 3.) invalid("closingEdgeRevision of " + entry.id);
        const double balanced = number(entry.numbers, "edgeBalanceRevision", 1.);
        if (balanced != 1. && balanced != 2.) invalid("edgeBalanceRevision of " + entry.id);
        const double knife = number(entry.numbers, "bladeRevision", 1.);
        if (knife != 1. && knife != 2. && knife != 3.) invalid("bladeRevision of " + entry.id);
        if (!(edge_radius(&entry) > 0.)) invalid("edgeRadiusMm of " + entry.id);
        const double angle = number(entry.numbers, "edgeIncludedAngleDeg", DEFAULT_INCLUDED_ANGLE_DEG);
        if (!(angle > 0. && angle < 180.)) invalid("edgeIncludedAngleDeg of " + entry.id);
        for (const char* key : {"ultrasonicBaseRateMm3PerSecond", "aspirationCapacityMm3PerSecond", "ultrasonicStrokeMm",
                                "suctionDrawMm", "defaultAmplitude", "defaultAspiration"})
            if (number(entry.numbers, key, 0.) < 0.) invalid(std::string(key) + " of " + entry.id);
    }
}

double Cutting::edge_radius(const InstrumentEntry* entry) const {
    return entry ? number(entry->numbers, "edgeRadiusMm", DEFAULT_EDGE_RADIUS_MM) : DEFAULT_EDGE_RADIUS_MM;
}

// --- state ----------------------------------------------------------------------------------------------------------
void Cutting::save(Writer& w) const {
    thermal_.save(w);
    for (const auto& h : hands_) h.save(w);
    w.u64(lacerated_.size());
    for (const auto& [cell, cause] : lacerated_) {
        w.i64(cell);
        w.u32(cause);
    }
    w.u64(vesselCut_.size());
    for (auto cell : vesselCut_) w.i64(cell);
    w.u64(byLabel_.size());
    for (const auto& [label, n] : byLabel_) {
        w.u32(label);
        w.u64(n);
    }
    for (auto n : byFlag_) w.u64(n);
    w.u64(byKind_.size());
    for (const auto& [kind, n] : byKind_) {
        w.i64(kind);
        w.u64(n);
    }
    if (revision_ >= 7) {
        w.u64(peeled_.size());
        for (const auto& [face, paid] : peeled_) { w.i64(face); w.f64(paid); }
    }
}

void Cutting::load(Reader& r, std::uint32_t version) {
    if (version < 1 || version > VERSION) throw std::invalid_argument("PHYSICS_ARCHIVE_INVALID: cutting version");
    Thermal thermal;
    if (version >= 5) {
        thermal.load(r);
        for (const auto& [cell, c] : thermal.cells)
            if (cell < 0 || std::size_t(cell) >= scene_->labels().size() || !(c.joules >= 0.)) invalid("thermal cell");
    }
    std::array<HandCut, 2> hands;
    for (auto& h : hands) h.load(r, version);
    std::map<std::int64_t, std::uint32_t> lacerated;
    for (auto n = r.count(12); n; --n) {
        const auto cell = r.i64();
        lacerated[cell] = r.u32();
    }
    std::vector<std::int64_t> vessel(r.count(8));
    for (auto& cell : vessel) cell = r.i64();
    std::map<std::uint16_t, std::uint64_t> byLabel;
    for (auto n = r.count(12); n; --n) {
        const auto label = r.u32();
        if (label > 65535) throw std::invalid_argument("PHYSICS_ARCHIVE_INVALID: cutting label");
        byLabel[static_cast<std::uint16_t>(label)] = r.u64();
    }
    std::array<std::uint64_t, 8> byFlag{};
    for (auto& n : byFlag) n = r.u64();
    std::map<std::int32_t, std::uint64_t> byKind;
    for (auto n = r.count(16); n; --n) {
        const auto kind = static_cast<std::int32_t>(r.i64());
        byKind[kind] = r.u64();
    }
    peeled_.clear();
    if (version >= 7) {
        for (auto n = r.count(16); n; --n) {
            const auto face = r.i64();
            const double paid = r.f64();
            if (face < 0 || std::size_t(face / (6 * GRID_SAMPLES)) >= scene_->labels().size() ||
                !(paid > 0. && paid < 1.) || !peeled_.emplace(face, paid).second) invalid("interface work");
        }
    }
    revision_ = std::max(5u, version);
    thermal.streamHeat = thermal_.streamHeat;
    thermal.mapHeat = thermal_.mapHeat;   // an execution choice of this world, not archived
    thermal.scanFaces = thermal_.scanFaces;
    thermal.mapRows = thermal_.mapRows;
    thermal.fullBox = thermal_.fullBox;
    thermal.refitDeposits = thermal_.refitDeposits;
    thermal.wetRate = thermal_.wetRate;   // scene-derived (LIQUID COOLING), not archived
    thermal_ = std::move(thermal);
    hands_ = hands;
    lacerated_ = std::move(lacerated);
    vesselCut_ = std::move(vessel);
    byLabel_ = std::move(byLabel);
    byFlag_ = byFlag;
    byKind_ = std::move(byKind);
}

void Cutting::restored(World&) {
    overloads_ = {};
    bridgeRevision_ = ~std::uint64_t(0);
    published_ = false;
    changed_.clear();
    timing_ = Timing();
}

void Cutting::publish(World&, Publication& out, std::uint64_t revision, bool full) {
    thermal_.publish_changes(*scene_, out, revision, full || !published_);   // F7: changed rows only
    auto row_of = [&](std::int64_t cell, std::uint32_t* row) {
        const auto it = lacerated_.find(cell);
        row[0] = it == lacerated_.end() ? 0u : it->second;
        row[1] = std::binary_search(vesselCut_.begin(), vesselCut_.end(), cell) ? 1u : 0u;
    };
    if (full || !published_) {
        std::vector<std::int64_t> keys;
        for (const auto& [cell, cause] : lacerated_) keys.push_back(cell);
        std::vector<std::uint32_t> rows(2 * keys.size());
        for (std::size_t i = 0; i < keys.size(); ++i) row_of(keys[i], &rows[2 * i]);
        out.replace(FIELD_INJURY, RowType::U32, 2, keys.data(), rows.data(), keys.size(), revision);
        published_ = true;
        changed_.clear();
        return;
    }
    if (changed_.empty()) return;
    std::sort(changed_.begin(), changed_.end());
    changed_.erase(std::unique(changed_.begin(), changed_.end()), changed_.end());
    std::vector<std::uint32_t> rows(2 * changed_.size());
    for (std::size_t i = 0; i < changed_.size(); ++i) row_of(changed_[i], &rows[2 * i]);
    out.upsert(FIELD_INJURY, RowType::U32, 2, changed_.data(), rows.data(), changed_.size(), revision);
    changed_.clear();
}

// --- helpers --------------------------------------------------------------------------------------------------------
std::vector<Cutting::Point> Cutting::gather(World& world, const std::vector<std::pair<Vec3, Vec3>>& segments,
                                            double reach, const std::function<bool(std::int64_t)>& only) const {
    const auto& grid = *world.find<MaterialGrid>();
    const auto* contact = world.find<Contact>();
    const auto* smooth = contact ? contact->bone(grid) : nullptr;
    if (smooth) reach += .75;   // a sample beside a step of the bone is met up to that far from its place
    auto* soft = world.find<Soft>();
    const auto& shape = scene_->shape();
    const auto& sp = scene_->spacing();
    const double h = std::min({sp.x, sp.y, sp.z});
    // Soft-active cells move. S4: a local bound instead of the largest displacement of any region anywhere. Every
    // deformed point of a soft element moves by at most the element's largest nodal displacement (a convex combination
    // of its nodes), so its cells are searched within reach plus that bound (Soft::cells_near), beside the unpadded
    // static rest-frame box. Every point the padded search found within reach is still found, in the same order
    // (``RESECTIONLAB_REFERENCE_PATHS=cutting-global-pad`` selects the padded search).
    double moved = 0.;
    std::vector<std::vector<std::int64_t>> gids;
    const double cellReach = .5 * norm(Vec3{sp.x, sp.y, sp.z});
    std::vector<std::int64_t> cells;
    if (soft) {
        for (std::size_t r = 0; r < soft->region_count(); ++r) {
            gids.push_back(soft->active(static_cast<int>(r)));
            if (globalPad_) moved = std::max(moved, soft->report(static_cast<int>(r)).maxDisplacementMm);
        }
        if (!globalPad_) {
            std::vector<std::int64_t> near;
            for (std::size_t r = 0; r < soft->region_count(); ++r)
                if (!gids[r].empty()) soft->cells_near(static_cast<int>(r), segments, reach + cellReach, near);
            for (auto cell : near)
                if (grid.label(cell) && grid.mask(cell) && grid.owner(cell) == 0 && (!only || only(cell))) cells.push_back(cell);
        }
    }
    for (const auto& [a, b] : segments) {
        const Vec3 va = scene_->to_voxel(a), vb = scene_->to_voxel(b);
        const double pad = (reach + moved + cellReach) / h + 1.;
        std::array<std::int64_t, 3> lo, hi;
        const double ca[3] = {va.x, va.y, va.z}, cb[3] = {vb.x, vb.y, vb.z};
        bool empty = false;
        for (int ax = 0; ax < 3; ++ax) {
            lo[ax] = std::max<std::int64_t>(0, static_cast<std::int64_t>(std::floor(std::min(ca[ax], cb[ax]) - pad)));
            hi[ax] = std::min<std::int64_t>(shape[ax] - 1, static_cast<std::int64_t>(std::ceil(std::max(ca[ax], cb[ax]) + pad)));
            if (lo[ax] > hi[ax]) empty = true;
        }
        if (empty) continue;
        for (auto i = lo[0]; i <= hi[0]; ++i)
            for (auto j = lo[1]; j <= hi[1]; ++j)
                for (auto k = lo[2]; k <= hi[2]; ++k) {
                    const auto cell = grid.cell_of(i, j, k);
                    if (!grid.label(cell) || !grid.mask(cell) || grid.owner(cell) != 0 || (only && !only(cell))) continue;
                    const Vec3 centre = scene_->to_ras({static_cast<double>(i), static_cast<double>(j), static_cast<double>(k)});
                    if (point_segment(centre, a, b) > reach + moved + cellReach) continue;
                    cells.push_back(cell);
                }
    }
    std::sort(cells.begin(), cells.end());
    cells.erase(std::unique(cells.begin(), cells.end()), cells.end());
    // Which soft region (if any) holds each cell actively.
    std::vector<int> regionOf(cells.size(), -1);
    if (soft)
        for (std::size_t n = 0; n < cells.size(); ++n) {
            for (std::size_t r = 0; r < soft->region_count() && regionOf[n] < 0; ++r) {
                const auto& in = soft->region_input(static_cast<int>(r));
                if (gids[r].empty() || !std::binary_search(in.labels.begin(), in.labels.end(), grid.label(cells[n])))
                    continue;
                const auto ijk = grid.index(cells[n]);
                const auto s = static_cast<std::int64_t>(in.cellsPerElement);
                const std::int64_t Ej = (shape[1] + s - 1) / s, Ek = (shape[2] + s - 1) / s;
                const std::int64_t gid = (ijk[0] / s * Ej + ijk[1] / s) * Ek + ijk[2] / s;
                if (std::binary_search(gids[r].begin(), gids[r].end(), gid)) regionOf[n] = static_cast<int>(r);
            }
        }
    std::vector<Point> out;
    if (!serialGather_) {
        // A cell owns a disjoint output interval. A prefix sum fixes the
        // original (cell, sub-sample) order regardless of task completion.
        struct Slice { std::uint64_t mask; std::size_t start; };
        std::vector<Slice> slices;
        slices.reserve(cells.size());
        std::size_t count = 0;
        for (auto cell : cells) {
            const auto mask = grid.mask(cell);
            slices.push_back({mask, count});
            count += __builtin_popcountll(mask);
        }
        out.resize(count);
        constexpr std::size_t chunk = 8;
        const auto gatherCells = [&](std::size_t task) {
            Vec3 row[GRID_SAMPLES];
            const auto end = std::min(cells.size(), (task + 1) * chunk);
            for (auto n = task * chunk; n < end; ++n) {
                const auto ijk = grid.index(cells[n]);
                const auto r = regionOf[n];
                auto at = slices[n].start;
                for (auto bits = slices[n].mask; bits; bits &= bits - 1) {
                    const int sub = __builtin_ctzll(bits);
                    const auto rest = scene_->section(cells[n]) ? grid.sample_centre(cells[n], sub) :
                                                               grid.sample_centre_at(ijk, sub);
                    if (r >= 0) row[at - slices[n].start] = rest;
                    out[at++] = {cells[n], sub, rest, r >= 0};
                }
                if (r < 0) continue;
                soft->deform_into(r, row, row, at - slices[n].start);
                for (auto i = slices[n].start; i < at; ++i) out[i].p = row[i - slices[n].start];
            }
        };
        const auto tasks = (cells.size() + chunk - 1) / chunk;
        if (soft && tasks > 1) soft->pool().run(tasks, gatherCells);
        else for (std::size_t t = 0; t < tasks; ++t) gatherCells(t);
    } else {
        std::vector<std::vector<std::size_t>> softIndex(gids.size());
        std::vector<std::vector<Vec3>> softRest(gids.size());
        for (std::size_t n = 0; n < cells.size(); ++n) {
            const auto bits = grid.mask(cells[n]);
            for (int sub = 0; sub < GRID_SAMPLES; ++sub) {
                if (!(bits >> sub & 1u)) continue;
                const Vec3 p = grid.sample_centre(cells[n], sub);
                if (regionOf[n] >= 0) {
                    softIndex[static_cast<std::size_t>(regionOf[n])].push_back(out.size());
                    softRest[static_cast<std::size_t>(regionOf[n])].push_back(p);
                }
                out.push_back({cells[n], sub, p, regionOf[n] >= 0});
            }
        }
        for (std::size_t r = 0; r < softIndex.size(); ++r) {
            if (softIndex[r].empty()) continue;
            const auto deformed = soft->deformed(static_cast<int>(r), softRest[r]);
            for (std::size_t i = 0; i < softIndex[r].size(); ++i) out[softIndex[r][i]].p = deformed[i];
        }
    }
    if (smooth)
        for (auto& p : out) p.p = p.p + smooth->shift(grid, p.cell, p.sub);
    return out;
}

void Cutting::book(World& world, int slot, const std::vector<CellBits>& edits, std::uint32_t cause, int flag) {
    if (edits.empty()) return;
    auto& grid = *world.find<MaterialGrid>();
    std::int64_t samples = 0, emptied = 0;
    for (const auto& e : edits) {
        const auto before = grid.mask(e.cell);
        const auto taken = before & e.bits;
        if (!taken) continue;
        const auto n = static_cast<std::uint64_t>(__builtin_popcountll(taken));
        samples += static_cast<std::int64_t>(n);
        if (taken == before) ++emptied;
        const auto label = grid.label(e.cell);
        byLabel_[label] += n;
        if (slot >= 0) hands_[static_cast<std::size_t>(slot)].removedByLabel[label] += static_cast<std::int64_t>(n);
        byFlag_[static_cast<std::size_t>(flag)] += n;
        const auto& m = materials_[label];
        if (cause == CAUSE_FRAGMENTATION && m.kind >= 0) byKind_[m.kind] += n;
        lacerated_[e.cell] |= cause;
        changed_.push_back(e.cell);
        if (m.vessel) {
            const auto at = std::lower_bound(vesselCut_.begin(), vesselCut_.end(), e.cell);
            if (at == vesselCut_.end() || *at != e.cell) vesselCut_.insert(at, e.cell);
        }
    }
    if (cause == CAUSE_BREAK) grid.clear_cells(edits);
    else grid.clear_cells(edits, grid.tool_front(world, slot, cause, edits, serialFront_));
    if (slot >= 0) {
        auto& h = hands_[static_cast<std::size_t>(slot)];
        h.removedSubSamples += samples;
        h.emptiedCells += emptied;
    }
}

void Cutting::cut(World& world, const std::vector<CellBits>& edits, std::uint32_t cause) {
    auto& grid = *world.find<MaterialGrid>();
    for (const auto& e : edits) {
        if (!grid.valid(e.cell)) throw std::invalid_argument("PHYSICS_CUTTING_INVALID: cell");
        const auto taken = grid.mask(e.cell) & e.bits;
        if (!taken) continue;
        const auto label = grid.label(e.cell);
        byLabel_[label] += static_cast<std::uint64_t>(__builtin_popcountll(taken));
        lacerated_[e.cell] |= cause;
        changed_.push_back(e.cell);
        if (materials_[label].vessel) {
            const auto at = std::lower_bound(vesselCut_.begin(), vesselCut_.end(), e.cell);
            if (at == vesselCut_.end() || *at != e.cell) vesselCut_.insert(at, e.cell);
        }
    }
    grid.clear_cells(edits);
}

// Group (cell, sub) points into per-cell bit edits, ascending cells.
std::vector<CellBits> Cutting::edits_of(std::vector<std::pair<std::int64_t, int>> taken) {
    std::sort(taken.begin(), taken.end());
    std::vector<CellBits> out;
    for (const auto& [cell, sub] : taken) {
        if (out.empty() || out.back().cell != cell) out.push_back({cell, 0});
        out.back().bits |= std::uint64_t(1) << sub;
    }
    return out;
}

// --- 1. sharp edges -------------------------------------------------------------------------------------------------
namespace {

// The blade plane of a pose: normal nb (local Y), in-plane axes e1 (local X) and e2 (local Z).
struct Plane {
    Vec3 nb, e1, e2;
};
Plane plane_of(const Quat& q) {
    const Quat u = unit(q);
    return {unit(rotate(u, {0., 1., 0.})), unit(rotate(u, {1., 0., 0.})), unit(rotate(u, {0., 0., 1.}))};
}
using G3 = std::array<double, 3>;   // planar generalized vector: (e1, e2, rotation about nb through the pose)
G3 generalized(const Plane& P, Vec3 origin, Vec3 x, Vec3 n) {
    return {dot(n, P.e1), dot(n, P.e2), dot(cross(x - origin, n), P.nb)};
}
Vec3 motion_of(const Plane& P, Vec3 origin, Vec3 x, const G3& d) {
    return P.e1 * d[0] + P.e2 * d[1] + cross(P.nb, x - origin) * d[2];
}
double dot3(const G3& a, const G3& b) { return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]; }
Quat about(Vec3 axis, double angle) {
    const double s = std::sin(.5 * angle);
    return {axis.x * s, axis.y * s, axis.z * s, std::cos(.5 * angle)};
}
// The rotation vector taking q0 to q1 (world frame).
Vec3 rotation_vector(Quat q0, Quat q1) {
    Quat rel = qmul(unit(q1), Quat{-q0.x, -q0.y, -q0.z, q0.w});
    if (rel.w < 0.) rel = -rel;
    const Vec3 v{rel.x, rel.y, rel.z};
    const double s = norm(v);
    if (!(s > 1e-15)) return {};
    return v * (2. * std::atan2(s, rel.w) / s);
}

// The point of {sum lambda_j a_j : 0 <= lambda_j <= 1} nearest ``f0`` in the metric diag(1 / M) (cyclic coordinate
// descent; the problem is convex). Returns the residual f0 - f; ``lambda`` holds the multipliers. A row resting at a
// bound with its gradient ``g`` pushing it there stays until the residual has moved |g| / sqrt(H) in that metric, so
// ``screened`` skips it until then: the same updates in the same order, bit for bit.
G3 project(const G3& f0, const std::vector<G3>& a, const G3& M, std::vector<double>& lambda, bool screened) {
    G3 R = f0;
    lambda.assign(a.size(), 0.);
    std::vector<double> H(a.size());
    for (std::size_t j = 0; j < a.size(); ++j) H[j] = a[j][0] * a[j][0] / M[0] + a[j][1] * a[j][1] / M[1] + a[j][2] * a[j][2] / M[2];
    const double scale = std::sqrt(f0[0] * f0[0] / M[0] + f0[1] * f0[1] / M[1] + f0[2] * f0[2] / M[2]);
    std::vector<double> root(a.size()), still(a.size(), -INF);
    for (std::size_t j = 0; j < a.size(); ++j) root[j] = std::sqrt(H[j]);
    double drift = 0.;
    for (int sweep = 0; sweep < 400; ++sweep) {
        double change = 0.;
        for (std::size_t j = 0; j < a.size(); ++j) {
            if (!(H[j] > 0.) || drift < still[j]) continue;
            const double g = a[j][0] * R[0] / M[0] + a[j][1] * R[1] / M[1] + a[j][2] * R[2] / M[2];
            const double next = std::clamp(lambda[j] + g / H[j], 0., 1.);
            const double dl = next - lambda[j];
            if (dl == 0.) {
                if (screened) still[j] = drift + std::fabs(g) / root[j] - 1e-9 * scale;
                continue;
            }
            lambda[j] = next;
            for (int c = 0; c < 3; ++c) R[c] -= a[j][c] * dl;
            change = std::max(change, std::fabs(dl) * root[j]);
            drift += std::fabs(dl) * root[j];
        }
        if (change <= 1e-12 * (1. + scale)) break;
    }
    return R;
}

// The same point by Wolfe's method (instrument number ``edgeBalanceRevision`` 2): the reachable forces are a zonotope, its
// farthest point along the residual is known at once (every row that opposes it, whole), and the nearest point is a mean
// of at most four of those. The descent above gains slowly when many rows push nearly the same way; its 400 sweeps then
// leave a residual, and a blade that the tissue holds creeps on it for the rest of the tick's steps.
G3 balance(const G3& f0, const std::vector<G3>& a, const G3& M) {
    const G3 root{std::sqrt(M[0]), std::sqrt(M[1]), std::sqrt(M[2])};
    const G3 F{f0[0] / root[0], f0[1] / root[1], f0[2] / root[2]};
    std::vector<G3> A(a.size());
    for (std::size_t j = 0; j < a.size(); ++j)
        for (int c = 0; c < 3; ++c) A[j][c] = a[j][c] / root[c];
    const auto farthest = [&](const G3& y) {   // f0 less every row the residual pushes against
        G3 p = F;
        for (const auto& r : A)
            if (dot3(r, y) > 0.) for (int c = 0; c < 3; ++c) p[c] -= r[c];
        return p;
    };
    std::array<G3, 4> P{F};
    std::array<double, 4> w{1.};
    int n = 1;
    G3 y = F;
    double scale = dot3(F, F);
    for (int round = 0; round < 200; ++round) {
        const G3 q = farthest(y);
        scale = std::max(scale, dot3(q, q));
        if (dot3(y, y) - dot3(y, q) <= 1e-13 * scale || dot3(y, y) <= 1e-26 * scale) break;
        if (n == 4) break;   // the origin is inside the tetrahedron to rounding
        P[n] = q;
        w[n++] = 0.;
        while (true) {
            // The point of the plane through the corral nearest the origin: sum v = 1, every P . y equal.
            double m[5][6]{};
            for (int i = 0; i < n; ++i) {
                for (int j = 0; j < n; ++j) m[i][j] = dot3(P[i], P[j]) / scale;
                m[i][n] = m[n][i] = 1.;
            }
            m[n][n + 1] = 1.;
            for (int c = 0; c <= n; ++c) {
                int best = c;
                for (int i = c + 1; i <= n; ++i) if (std::fabs(m[i][c]) > std::fabs(m[best][c])) best = i;
                std::swap(m[c], m[best]);
                if (std::fabs(m[c][c]) < 1e-14) continue;
                for (int i = 0; i <= n; ++i) {
                    if (i == c) continue;
                    const double f = m[i][c] / m[c][c];
                    for (int j = c; j <= n + 1; ++j) m[i][j] -= f * m[c][j];
                }
            }
            std::array<double, 4> v{};
            double least = 1.;
            for (int i = 0; i < n; ++i) {
                v[i] = std::fabs(m[i][i]) < 1e-14 ? 0. : m[i][n + 1] / m[i][i];
                if (v[i] <= 0.) least = std::min(least, w[i] / std::max(w[i] - v[i], 1e-300));
            }
            int kept = 0;
            bool dropped = false;
            for (int i = 0; i < n; ++i) {
                const double next = w[i] + std::min(1., least) * (v[i] - w[i]);
                if (v[i] <= 0. && next <= 1e-14) { dropped = true; continue; }
                P[kept] = P[i];
                w[kept++] = next;
            }
            n = kept;
            if (!dropped) break;
        }
        double total = 0.;
        for (int i = 0; i < n; ++i) total += w[i];
        G3 next{0., 0., 0.};
        for (int i = 0; i < n; ++i) {
            w[i] /= total;
            for (int c = 0; c < 3; ++c) next[c] += w[i] * P[i][c];
        }
        const bool gained = dot3(next, next) < dot3(y, y);
        if (!gained) break;
        y = next;
    }
    // Rounding of the mean, not a push: the rows hold the whole load.
    if (dot3(y, y) <= 1e-24 * scale) return {0., 0., 0.};
    return {y[0] * root[0], y[1] * root[1], y[2] * root[2]};
}

struct EdgeRow {
    Vec3 x, n;                // the edge point and the in-plane normal toward its material
    double length = 0.;       // mm of edge
    double cost = 0.;         // N/mm (J/mm^2 x 1e3): Gc + H t
    double wedge = 0.;        // t (mm)
    bool wall = false;
    std::uint16_t label = 0;
    double width = 0.;  // mm opened per unit cut area
};

}  // namespace

bool Cutting::lookup(const MaterialGrid& grid, Vec3 q, std::int64_t* cell, int* sub) const {
    const Vec3 v = scene_->to_voxel(q);
    const double c[3] = {v.x, v.y, v.z};
    const auto& shape = scene_->shape();
    std::int64_t ijk[3];
    int s[3];
    for (int ax = 0; ax < 3; ++ax) {
        const double f = std::floor(c[ax] + .5);
        if (!(f >= 0.) || f > static_cast<double>(shape[static_cast<std::size_t>(ax)] - 1)) return false;
        ijk[ax] = static_cast<std::int64_t>(f);
        s[ax] = std::clamp(static_cast<int>(std::floor((c[ax] - f + .5) * GRID_N)), 0, GRID_N - 1);
    }
    const auto at = grid.cell_of(ijk[0], ijk[1], ijk[2]);
    if (!grid.label(at) || grid.owner(at) != 0) return false;
    const int bit = (s[0] * GRID_N + s[1]) * GRID_N + s[2];
    if (!(grid.mask(at) >> bit & 1u)) return false;
    *cell = at;
    *sub = bit;
    return true;
}

namespace {

// The edge rows of the sharp capsules ``caps[sharp]`` on the material around them. The cutting edge is the in-plane
// outline of each sharp capsule: both flanks of its segment and its two rounded ends (the T1 profiles carry no spine).
// ``material`` answers the label of the retained, not yet cleared sample whose lattice cell holds a point (0: none);
// ``flank`` whether a point lies in retained static material (the wedge's flanks). A probe inside another sharp capsule
// (a joint, the other blade) makes no row.
template <class Material, class Flank, class Params>
std::vector<EdgeRow> edge_rows(const std::vector<Capsule>& caps, const std::vector<std::size_t>& sharp, const Plane& P,
                               double hs, double tol, double rho, double halfTan, Material material, Flank flank,
                               Params params, bool section = false) {
    auto materials_cuttable = [&](std::uint16_t label) {
        double Gc, H;
        return params(label, &Gc, &H);
    };
    std::vector<EdgeRow> rows;
    for (const auto i : sharp) {
        const auto& cap = caps[i];
        const Vec3 t = cap.b - cap.a;
        const Vec3 tp = t - P.nb * dot(t, P.nb);
        const double len = norm(tp);
        const double tmax = 2. * cap.radius;
        auto add = [&](Vec3 axis, Vec3 nn, double length) {
            const Vec3 probe = axis + nn * (cap.radius + .5 * hs);
            for (const auto o : sharp)
                if (o != i && capsule_clearance(caps[o].a, caps[o].b, caps[o].radius, probe, nullptr) < .5 * hs) return;
            std::uint16_t label = material(probe);
            // The forward probe can already be across an interface while the
            // edge itself is still in a loaded sample. Finish that sample first.
            if (section && (!label || !materials_cuttable(label))) {
                const auto tip = material(axis + nn * cap.radius);
                if (tip && materials_cuttable(tip)) label = tip;
            }
            if (!label) return;
            // A wall stops the edge where the contact family stops the tool: at the outline plus its tolerance.
            if (!materials_cuttable(label)) {
                label = material(axis + nn * (cap.radius + tol));
                if (!label || materials_cuttable(label)) return;
            }
            EdgeRow row;
            row.x = axis + nn * cap.radius;
            row.n = nn;
            row.length = length;
            double Gc = 0., H = 0.;
            if (!params(label, &Gc, &H)) {
                row.wall = true;
                row.cost = WALL_N_PER_MM;
            } else {
                // The wedge at the depth of material on its flanks behind the row (static material only).
                double depth = 0.;
                if (H > 0.) {
                    const double reach = rho < .5 * tmax ? (.5 * tmax - rho) / std::max(halfTan, 1e-9) : 0.;
                    const double out = cap.radius + .5 * hs;
                    for (double d = .5 * hs; d <= reach + .5 * hs; d += .5 * hs) {
                        const Vec3 c = row.x - nn * d;
                        if (!flank(c + P.nb * out) && !flank(c - P.nb * out)) break;
                        depth = std::min(d, reach);
                    }
                }
                row.wedge = std::min(2. * rho + 2. * depth * halfTan, tmax);
                // The grid represents the full cover even at a thin bevel. The penetration
                // tolerance delays a centre crossing but does not shrink the swept volume.
                row.width = tmax;
                row.cost = Gc + H * row.width;
                row.label = label;
            }
            rows.push_back(row);
        };
        Vec3 along = P.e1;   // a point edge: its ends' fans span the whole plane
        if (len > 1e-9) {
            along = tp * (1. / len);
            const Vec3 m = unit(cross(P.nb, along));
            const int n = std::max(1, static_cast<int>(std::ceil(len / (.5 * hs))));
            for (int k = 0; k < n; ++k) {
                const Vec3 x = cap.a + t * ((k + .5) / n);
                add(x, m, len / n);
                add(x, m * -1., len / n);
            }
        }
        // The rounded ends: a fan of in-plane normals over the half plane beyond each end.
        const Vec3 m = unit(cross(P.nb, along));
        const int fan = std::max(2, static_cast<int>(std::ceil(M_PI * cap.radius / (.5 * hs))));
        for (const double end : {0., 1.}) {
            const Vec3 x = end == 0. ? cap.a : cap.b;
            const Vec3 outward = end == 0. ? along * -1. : along;
            for (int k = 0; k < fan; ++k) {
                const double th = -.5 * M_PI + M_PI * (k + .5) / fan;
                add(x, outward * std::cos(th) + m * std::sin(th), M_PI * cap.radius / fan);
            }
        }
    }
    return rows;
}

}  // namespace

// After the hands moved (called by the contact family before its sweep): the kerf the hand can pay for, from the tool's
// actual pose toward this tick's command, and the pose the tool goes to.
// Tangential work on retained label faces. Each distal cap sweeps a strip on the
// interface. Integrate its resistance over the projected lattice pitch, splitting
// the stroke where a face starts or finishes. A completed bond opens one sample
// on the compliant side through the same grid journal as a sharp kerf.
namespace {
// A bonded cell shares one release bit with the soft solver and support
// flood. Use only pairs of surviving facing sub-squares, as in Soft::bonds.
struct ReleasePlane {
    const Scene& scene;
    const MaterialGrid& grid;
    Soft* soft;
    std::vector<std::uint16_t> layers;
    static constexpr int step[3] = {GRID_N * GRID_N, GRID_N, 1};

    ReleasePlane(const Scene& s, const MaterialGrid& g, Soft* family, const InstrumentEntry& tool)
        : scene(s), grid(g), soft(family) {
        if (number(tool.numbers, "bondReleaseRevision", 1.) != 2.) return;
        const double group = number(tool.numbers, "bondReleaseClass", 0.);
        for (const auto& row : scene.label_table())
            if (number(row.properties, "interfaceClass", 0.) == group) layers.push_back(row.label);
    }

    bool applies(std::int64_t cell) const {
        return !layers.empty() && std::find(layers.begin(), layers.end(), grid.label(cell)) != layers.end();
    }

    int region(std::int64_t cell) const {
        if (soft) for (int r = 0; r < int(soft->region_count()); ++r) {
            const auto& in = soft->region_input(r);
            if (in.peelRevision == 2 && std::binary_search(in.labels.begin(), in.labels.end(), grid.label(cell)))
                return r;
        }
        return -1;
    }

    std::int64_t adjacent(std::int64_t cell, int a, int d) const {
        auto q = grid.index(cell);
        q[a] += d;
        return q[a] < 0 || q[a] >= scene.shape()[a] ? -1 : grid.cell_of(q[0], q[1], q[2]);
    }

    bool exposed(int r, std::int64_t cell, int sub, int a, int side, Vec3 tangent, const Vec3* axes) const {
        if (soft->tie_released(r, cell)) return false;
        // A path starts beside an uncovered square or follows an already
        // released square, never in the middle of an intact interface.
        for (int b = 0; b < 3; ++b) {
            if (a == b || std::abs(dot(tangent, axes[b])) < 1e-8) continue;
            const int d = dot(tangent, axes[b]) > 0. ? -1 : 1;
            const int j = sub / step[b] % GRID_N + d;
            const bool wrap = j < 0 || j >= GRID_N;
            const auto back = wrap ? adjacent(cell, b, d) : cell;
            if (back < 0) continue;
            const auto cover = adjacent(back, a, side);
            if (cover < 0) continue;
            const int at = sub + step[b] * (wrap ? -d * (GRID_N - 1) : d);
            const int across = at - side * (GRID_N - 1) * step[a];
            if (!(grid.mask(cover) >> across & 1u) ||
                (region(back) == r && soft->tie_released(r, back))) return true;
        }
        return false;
    }

    double area(int r, std::int64_t cell, const double* pitch) const {
        double sum = 0.;
        const auto& tied = soft->region_input(r).tiedLabels;
        const auto mask = grid.mask(cell);
        for (int a = 0; a < 3; ++a) for (int side : {-1, 1}) {
            const auto other = adjacent(cell, a, side);
            if (other < 0 || grid.owner(other) ||
                !std::binary_search(tied.begin(), tied.end(), grid.label(other))) continue;
            const int b = (a + 1) % 3, c = (a + 2) % 3;
            for (int u = 0; u < GRID_N; ++u) for (int v = 0; v < GRID_N; ++v) {
                int sub = step[b] * u + step[c] * v;
                if (side > 0) sub += step[a] * (GRID_N - 1);
                const int across = sub - side * step[a] * (GRID_N - 1);
                if ((mask >> sub & 1u) && (grid.mask(other) >> across & 1u)) sum += pitch[b] * pitch[c];
            }
        }
        return sum;
    }

    void release(int r, std::int64_t cell) const {
        const auto q = grid.index(cell);
        OrientedBox box;
        box.centre = scene.to_ras({double(q[0]), double(q[1]), double(q[2])});
        const auto sp = scene.spacing();
        const double eps = .1 * std::min({sp.x, sp.y, sp.z});
        box.half = {eps, eps, eps};
        soft->release_ties(r, box);
    }
};
}

void Cutting::blunt_edges(World& world, int slot) {
    const auto& hand = world.hands().hand[slot];
    auto* contact = world.find<Contact>();
    const auto* entry = scene_->instrument(hand.instrument);
    if (!hand.inserted || !contact || !entry || !number(entry->numbers, "bluntSeparation", 0.)) return;
    const auto& c = contact->hand(slot);
    if (!c.tracking || c.instrument != hand.instrument || interfaces_.empty()) return;
    auto& h = hands_[slot];
    const auto& grid = *world.find<MaterialGrid>();
    const auto sp = scene_->spacing();
    const double pitch[] = {sp.x / GRID_N, sp.y / GRID_N, sp.z / GRID_N};
    const double step = std::min({pitch[0], pitch[1], pitch[2]});
    Pose start = c.actual;
    // Contact can lag the cohesive front by one sample until the bond opens.
    if (h.frontValid && h.frontInstrument == hand.instrument &&
        norm(h.front.position - start.position) <= step + contact->parameters().stiffToleranceMm &&
        dot(h.front.position - start.position, hand.pose().position - start.position) > 0.)
        start.position = h.front.position;
    h.frontValid = false;
    const Vec3 delta = hand.pose().position - start.position;
    const double drive = norm(delta);
    if (drive < 1e-10) return;
    const Vec3 dir = unit(delta);
    const double travel = std::min(drive, step + contact->parameters().stiffToleranceMm -
                                          norm(start.position - c.actual.position));
    if (travel <= 1e-10) {
        h.frontValid = true;
        h.reason = "SEPARATION_CONTACT_LIMIT";
        return;
    }
    const auto& shape = world.tool_shape(slot);
    const auto caps = posed(shape, start, hand.aperture(shape));
    std::vector<std::pair<Vec3, Vec3>> paths;
    double radius = 0.;
    for (std::size_t i = 0; i < caps.size(); ++i) {
        if (shape.parts[i].role != Role::Working || tool_flag(shape.parts[i].form) != ToolFlag::Blunt) continue;
        paths.emplace_back(caps[i].b, caps[i].b + dir * travel);
        radius = std::max(radius, caps[i].radius);
    }
    if (paths.empty()) return;
    const Vec3 origin = scene_->to_ras({});
    const Vec3 axis[] = {unit(scene_->to_ras({1,0,0}) - origin), unit(scene_->to_ras({0,1,0}) - origin),
                         unit(scene_->to_ras({0,0,1}) - origin)};
    struct Strip { std::int64_t key; double begin, end, width, cost, length; int region = -1; };
    const ReleasePlane plane(*scene_, grid, world.find<Soft>(), *entry);
    std::map<std::int64_t, Strip> releases;
    std::vector<Strip> strips;
    std::vector<double> stops{0., travel};
    const int stride[] = {GRID_N * GRID_N, GRID_N, 1};
    // Only the cells beside a layer that theirs comes away from: the flap over the edge has tens of thousands of other samples.
    const auto atFace = [&](std::int64_t cell) {
        const auto label = grid.label(cell);
        if (!parting_[label]) return false;
        const auto at = grid.index(cell);
        for (int a = 0; a < 3; ++a) for (int d : {-1, 1}) {
            auto n = at;
            n[a] += d;
            if (n[a] >= 0 && n[a] < scene_->shape()[a] && interfaces_.count({label, grid.label(grid.cell_of(n[0], n[1], n[2]))})) return true;
        }
        return false;
    };
    for (const auto& p : gather(world, paths, radius + norm(Vec3{pitch[0], pitch[1], pitch[2]}), wholeGather_ ? std::function<bool(std::int64_t)>() : atFace)) {
        for (int a = 0; a < 3; ++a) {
            const int s = p.sub / stride[a] % GRID_N;
            if (s && s != GRID_N - 1) continue;
            const int sign = s ? 1 : -1;
            auto ijk = grid.index(p.cell);
            ijk[a] += sign;
            if (ijk[a] < 0 || ijk[a] >= scene_->shape()[a]) continue;
            const auto other = grid.cell_of(ijk[0], ijk[1], ijk[2]);
            const auto match = interfaces_.find({grid.label(p.cell), grid.label(other)});
            if (match == interfaces_.end() || grid.owner(other) ||
                !(grid.mask(other) >> (p.sub - sign * (GRID_N - 1) * stride[a]) & 1u)) continue;
            const Vec3 normal = axis[a] * sign;
            const Vec3 along = dir - normal * dot(dir, normal);
            const double speed = norm(along);
            if (speed < 1e-8) continue;
            const Vec3 tangent = unit(along), across = cross(normal, tangent);
            const Vec3 face = p.p + normal * (.5 * pitch[a]);
            const int b = (a + 1) % 3, d = (a + 2) % 3;
            const double length = (pitch[b] * std::abs(dot(axis[b], tangent)) +
                                   pitch[d] * std::abs(dot(axis[d], tangent))) / speed;
            const auto key = (p.cell * GRID_SAMPLES + p.sub) * 6 + 2 * a + (sign > 0);
            const auto prior = peeled_.find(key);
            const double paid = prior == peeled_.end() ? 0. : prior->second;
            double begin = INF;
            for (std::size_t i = 0; i < caps.size(); ++i) {
                if (shape.parts[i].role != Role::Working || tool_flag(shape.parts[i].form) != ToolFlag::Blunt) continue;
                const Vec3 offset = face - caps[i].b;
                const double z = dot(offset, normal), y = dot(offset, across);
                const double r2 = caps[i].radius * caps[i].radius - z * z;
                if (r2 <= 0. || y * y >= r2) continue;
                const double at = (dot(offset, tangent) - std::sqrt(r2 - y * y)) / speed;
                if (at < -.5 * length - 1e-9) continue;
                begin = std::min(begin, std::max(0., at - .5 * length));
            }
            if (begin >= travel) continue;
            if (plane.applies(p.cell)) {
                const int region = plane.region(p.cell);
                if (region < 0 || !plane.exposed(region, p.cell, p.sub, a, sign, tangent, axis)) continue;
                // One irreversible unit in Soft is the source cell. The leading
                // strip pays for every surviving bond before that unit is freed.
                const auto id = p.cell * GRID_SAMPLES * 6;
                auto it = releases.find(id);
                if (it != releases.end() && it->second.begin <= begin) continue;
                const double area = plane.area(region, p.cell, pitch);
                if (!(area > 0.)) continue;
                const auto priorWork = peeled_.find(id);
                const double remaining = priorWork == peeled_.end() ? 1. : 1. - priorWork->second;
                releases[id] = {id, begin, begin + remaining * length, area / length,
                                plane.soft->region_input(region).peelEnergyNPerMm, length, region};
                continue;
            }
            const double end = begin + (1. - paid) * length;
            strips.push_back({key, begin, end, pitch[b] * pitch[d] / length, match->second, length});
            stops.push_back(begin);
            stops.push_back(std::min(end, travel));
        }
    }
    for (const auto& [key, strip] : releases) {
        strips.push_back(strip);
        stops.push_back(strip.begin);
        stops.push_back(std::min(strip.end, travel));
    }
    if (strips.empty()) return;
    std::sort(stops.begin(), stops.end());
    const auto k = coupling_of(entry);
    double advance = 0.;
    for (double stop : stops) {
        if (stop <= advance + 1e-12) continue;
        double load = 0., width = 0.;
        for (const auto& f : strips) if (f.begin < stop - 1e-12 && f.end > advance + 1e-12) {
            load += f.cost * f.width;
            width += f.width;
        }
        const double force = std::min(k.forceCap, k.stiffness * (drive - advance));
        h.edgeForce = dir * std::min(force, load);
        h.edgeLengthMm = width;
        if (width > 0.) { h.requiredNPerMm = load / width; h.lineLoadNPerMm = force / width; }
        if (force < load) break;
        advance = std::min(stop, drive - load / k.stiffness);
        if (advance < stop - 1e-12) break;
    }
    std::vector<std::pair<std::int64_t, int>> taken;
    bool released = false;
    for (const auto& f : strips) {
        const double swept = std::min(f.end, advance) - f.begin;
        if (swept <= 0.) continue;
        h.areaMm2 += f.width * swept;
        h.workNmm += f.cost * f.width * swept;
        if (advance >= f.end - 1e-12) {
            if (f.region >= 0) {
                plane.release(f.region, f.key / 6 / GRID_SAMPLES);
                released = true;
            } else taken.emplace_back(f.key / 6 / GRID_SAMPLES, f.key / 6 % GRID_SAMPLES);
            peeled_.erase(f.key);
        } else peeled_[f.key] += swept / f.length;
    }
    h.areaTotalMm2 += h.areaMm2;
    h.workTotalNmm += h.workNmm;
    h.advanceMm = advance;
    h.front = hand.pose();
    h.front.position = start.position + dir * advance;
    h.frontValid = true;
    h.frontInstrument = hand.instrument;
    contact->set_target(slot, h.front);
    if (released && taken.empty()) h.law = "bondRelease";
    else if (taken.empty()) h.reason = "BELOW_SEPARATION_WORK";
    else {
        h.law = "bluntSeparation";
        book(world, slot, edits_of(std::move(taken)), CAUSE_SEPARATION, static_cast<int>(ToolFlag::Blunt));
    }
}

// A thin layer grown onto the bone (pericranium) comes off under a blunt edge that is pressed on the bone and moved along it.
// Pressed less than the layer's ``scrapePressN`` the edge glides on it. The hand strips it once its pull along the bone
// reaches ``scrapeNPerMm`` times the width of the front, and only where the edge goes: the layer is taken through to the bone.
// False: the edge lies on no such layer, or too lightly, and the interfaces between other layers are asked instead.
bool Cutting::scrape(World& world, int slot) {
    const auto& hand = world.hands().hand[slot];
    auto* contact = world.find<Contact>();
    const auto* entry = scene_->instrument(hand.instrument);
    if (!scrapes_ || !hand.inserted || !contact || !entry || !number(entry->numbers, "bluntSeparation", 0.)) return false;
    const auto& c = contact->hand(slot);
    const auto& grid = *world.find<MaterialGrid>();
    const auto* bone = contact->bone(grid);
    if (!bone || !c.tracking || c.instrument != hand.instrument) return false;
    auto& h = hands_[slot];
    const auto sp = scene_->spacing();
    const double pitch = std::min({sp.x, sp.y, sp.z}) / GRID_N, step = pitch + contact->parameters().stiffToleranceMm;
    const auto& shape = world.tool_shape(slot);
    const auto caps = posed(shape, c.actual, hand.aperture(shape));
    std::vector<Capsule> edge;
    double radius = 0.;
    for (std::size_t i = 0; i < caps.size(); ++i) {
        if (shape.parts[i].role != Role::Working || tool_flag(shape.parts[i].form) != ToolFlag::Blunt) continue;
        edge.push_back(caps[i]);
        radius = std::max(radius, caps[i].radius);
    }
    if (edge.empty()) return false;
    const Vec3 delta = hand.pose().position - c.actual.position;
    // The retained samples of the layer around the edge and the working part above it, where they are drawn and met.
    const Vec3 origin = scene_->to_ras({});
    const double width[] = {norm(scene_->to_ras({1, 0, 0}) - origin), norm(scene_->to_ras({0, 1, 0}) - origin), norm(scene_->to_ras({0, 0, 1}) - origin)};
    double lo[3] = {INF, INF, INF}, hi[3] = {-INF, -INF, -INF};
    for (const auto& s : edge) for (const auto& end : {s.a, s.b}) {
        const Vec3 v = scene_->to_voxel(end);
        const double at[] = {v.x, v.y, v.z};
        for (int d = 0; d < 3; ++d) {
            const double reach = (radius + SCRAPE_DEPTH_MM + step) / width[d] + .5;
            lo[d] = std::min(lo[d], at[d] - reach), hi[d] = std::max(hi[d], at[d] + reach);
        }
    }
    std::int64_t from[3], to[3];
    for (int d = 0; d < 3; ++d) {
        from[d] = std::max<std::int64_t>(0, static_cast<std::int64_t>(std::ceil(lo[d])));
        to[d] = std::min<std::int64_t>(scene_->shape()[d] - 1, static_cast<std::int64_t>(std::floor(hi[d])));
    }
    std::vector<Point> layer;
    for (auto i = from[0]; i <= to[0]; ++i) for (auto j = from[1]; j <= to[1]; ++j) for (auto k = from[2]; k <= to[2]; ++k) {
        const auto cell = grid.cell_of(i, j, k);
        const auto bits = grid.mask(cell);
        if (!bits || grid.owner(cell) || !(materials_[grid.label(cell)].scrape > 0.)) continue;
        for (int sub = 0; sub < GRID_SAMPLES; ++sub)
            if (bits >> sub & 1u) layer.push_back({cell, sub, grid.sample_centre(cell, sub) + bone->shift(grid, cell, sub)});
    }
    if (layer.empty()) return false;
    Vec3 out{}, n;
    // A nearby cut suppresses the smoothed contact height. For revision 3 use only
    // a direction from the retained samples, and require real backing under both
    // the edge and each affected point. Never extend the table across an opening.
    const auto backed = [&](Vec3 p, Vec3 normal, double depth) {
        std::int64_t cell;
        int sub;
        for (double z = 0.; z <= depth; z += .5 * pitch)
            if (lookup(grid, p - normal * z, &cell, &sub) && bone->hard(grid.label(cell))) return true;
        return false;
    };
    const bool allowCut = std::all_of(layer.begin(), layer.end(), [&](const Point& p) {
        return materials_[grid.label(p.cell)].scrapeBesideCut;
    });
    bool besideCut = false;
    for (const auto& s : edge) {
        if (bone->height(grid, s.b, &n)) out = out + n;
        else if (allowCut) {
            if (const auto dir = bone->cut_normal(grid, s.b)) {
                besideCut = true;
                if (backed(s.b, *dir, BoneSurface::LIMIT_MM)) out = out + *dir;
            }
        }
    }
    if (norm(out) < 1e-9) return false;
    out = unit(out);
    const auto k = coupling_of(entry);
    const double press = std::min(k.forceCap, -k.stiffness * dot(delta, out));
    const Vec3 along = delta + out * -dot(delta, out);
    const double drive = norm(along);
    double needed = 0.;
    for (const auto& p : layer) needed = std::max(needed, materials_[grid.label(p.cell)].scrapePress);
    if (press < needed || drive < 1e-9) {
        if (press > 0.) h.reason = press < needed ? "BELOW_SCRAPING_PRESSURE" : "NO_SCRAPING_MOVEMENT";
        return false;
    }
    const Vec3 dir = unit(along), across = cross(out, dir);
    const double travel = std::min(drive, step);
    struct Hit { std::int64_t cell; int sub; double begin; };
    std::vector<Hit> hits;
    std::map<std::int64_t, double> front;   // by strip of one sample's width across the stroke: its resistance
    for (const auto& p : layer) {
        double begin = INF, offset = 0.;
        for (const auto& s : edge) {
            // The working part above the edge meets what stands beside it as the edge does: at the sample's own height.
            const double z = dot(p.p - s.b, out), rise = dot(s.a - s.b, out);
            if (z > s.radius + std::max(0., rise) || z < -s.radius - SCRAPE_DEPTH_MM) continue;
            const Vec3 d = p.p - (s.b + (s.a - s.b) * (rise > 1e-9 ? std::clamp(z / rise, 0., 1.) : 0.));
            const double y = dot(d, across), r2 = s.radius * s.radius - y * y;
            if (r2 <= 0.) continue;
            const double at = dot(d, dir), half = std::sqrt(r2);
            if (at < -half || at - half >= travel) continue;
            if (at - half < begin) begin = std::max(0., at - half);
            offset = dot(p.p - edge.front().b, across);
        }
        if (begin == INF || (besideCut && !backed(p.p, out, SCRAPE_DEPTH_MM))) continue;
        hits.push_back({p.cell, p.sub, begin});
        auto& cost = front[std::llround(offset / pitch)];
        cost = std::max(cost, materials_[grid.label(p.cell)].scrape * pitch);
    }
    if (hits.empty()) return false;
    double load = 0.;
    for (const auto& [strip, cost] : front) load += cost;
    const double pull = std::min(k.forceCap, k.stiffness * drive);
    const double advance = pull > load ? std::min(travel, drive - load / k.stiffness) : 0.;
    h.edgeLengthMm = pitch * static_cast<double>(front.size());
    h.edgeForce = dir * std::min(pull, load);
    h.requiredNPerMm = load / h.edgeLengthMm;
    h.lineLoadNPerMm = pull / h.edgeLengthMm;
    h.advanceMm = advance;
    // The edge goes no farther along the bone than it has stripped, and keeps the press of the hand.
    h.front = hand.pose();
    h.front.position = c.actual.position + out * dot(delta, out) + dir * advance;
    contact->set_target(slot, h.front);
    std::vector<std::pair<std::int64_t, int>> taken;
    if (advance > 0.) for (const auto& s : hits) if (s.begin <= advance) taken.emplace_back(s.cell, s.sub);
    if (taken.empty()) { h.reason = "BELOW_SCRAPING_LOAD"; return true; }
    h.areaMm2 += h.edgeLengthMm * advance;
    h.workNmm += load * advance;
    h.areaTotalMm2 += h.areaMm2;
    h.workTotalNmm += h.workNmm;
    h.law = "scrape";
    book(world, slot, edits_of(std::move(taken)), CAUSE_SEPARATION, static_cast<int>(ToolFlag::Blunt));
    return true;
}

// Query the current sub-sample centres and then the retained mask in the reference frame.
// The older translating edge indexes only displaced centres and falls back to the rest grid.
// Closing revision 2 also indexes stationary active centres. A query with no nearby active
// sample sees an empty site where a sheet has moved away. Static barriers keep priority.
// The moving samples are listed by bin in one flat table over their bounding box; the nearest sample (lowest index on a
// tie) does not depend on the order of a list. RESECTIONLAB_REFERENCE_PATHS=cutting-kerf-rescan keeps the hashed bins.
struct Cutting::EdgeProbe {
    enum class Frame { Static, Displaced, Current };
    const Cutting& cutting;
    const MaterialGrid& grid;
    const std::vector<Point>& points;
    const Frame frame;
    const double bin, radius2;
    const int span;
    std::unordered_map<std::uint64_t, std::vector<std::uint32_t>> buckets;
    std::unordered_set<std::int64_t> softCells;
    std::vector<Vec3> displacement;
    std::vector<std::uint32_t> first, listed;   // bin n holds listed[first[n] .. first[n + 1])
    std::array<std::int64_t, 3> base{}, dims{};
    bool flat = false;

    std::int64_t bin_of(double x) const { return static_cast<std::int64_t>(std::floor(x / bin)); }
    Vec3 lo{INF, INF, INF}, hi{-INF, -INF, -INF};

    std::uint64_t key(Vec3 q) const {
        const auto ix = static_cast<std::uint64_t>(static_cast<std::int64_t>(std::floor(q.x / bin)) + (1 << 20));
        const auto iy = static_cast<std::uint64_t>(static_cast<std::int64_t>(std::floor(q.y / bin)) + (1 << 20));
        const auto iz = static_cast<std::uint64_t>(static_cast<std::int64_t>(std::floor(q.z / bin)) + (1 << 20));
        return (ix << 42) | (iy << 21) | iz;
    }

    EdgeProbe(const Cutting& c, const MaterialGrid& g, const std::vector<Point>& p, double hs, Frame f)
        : cutting(c), grid(g), points(p), frame(f), bin(c.fineBuckets_ ? hs : 2. * hs),
          radius2(4. * hs * hs), span(c.fineBuckets_ ? 2 : 1) {
        if (frame == Frame::Static) return;
        displacement.resize(points.size());
        std::vector<std::uint32_t> moving;
        std::int64_t last = -1;
        for (std::size_t n = 0; n < points.size(); ++n) {
            const auto& pt = points[n];
            if (!pt.soft) continue;
            if (pt.cell != last) softCells.insert(last = pt.cell);
            displacement[n] = pt.p - grid.sample_centre(pt.cell, pt.sub);
            if (frame == Frame::Displaced && !(norm(displacement[n]) > 1e-9)) continue;
            moving.push_back(static_cast<std::uint32_t>(n));
            lo = {std::min(lo.x,pt.p.x), std::min(lo.y,pt.p.y), std::min(lo.z,pt.p.z)};
            hi = {std::max(hi.x,pt.p.x), std::max(hi.y,pt.p.y), std::max(hi.z,pt.p.z)};
        }
        if (moving.empty()) return;
        base = {bin_of(lo.x), bin_of(lo.y), bin_of(lo.z)};
        dims = {bin_of(hi.x) - base[0] + 1, bin_of(hi.y) - base[1] + 1, bin_of(hi.z) - base[2] + 1};
        flat = !cutting.kerfRescan_ && dims[0] < 512 && dims[1] < 512 && dims[2] < 512 &&
               dims[0] * dims[1] * dims[2] <= (std::int64_t{1} << 20);
        if (!flat) {
            for (const auto n : moving) buckets[key(points[n].p)].push_back(n);
            return;
        }
        std::vector<std::uint32_t> at(moving.size());
        first.assign(static_cast<std::size_t>(dims[0] * dims[1] * dims[2]) + 1, 0);
        for (std::size_t m = 0; m < moving.size(); ++m) {
            const auto& q = points[moving[m]].p;
            at[m] = static_cast<std::uint32_t>(((bin_of(q.x) - base[0]) * dims[1] + bin_of(q.y) - base[1]) * dims[2] +
                                               bin_of(q.z) - base[2]);
            ++first[at[m] + 1];
        }
        for (std::size_t b = 1; b < first.size(); ++b) first[b] += first[b - 1];
        auto next = first;
        listed.resize(moving.size());
        for (std::size_t m = 0; m < moving.size(); ++m) listed[next[at[m]]++] = moving[m];
    }

    // Where a place now within a sample lay at rest.
    Vec3 rest(std::int64_t cell, int sub, Vec3 q) const {
        const auto centre = grid.sample_centre(cell, sub);
        if (!softCells.count(cell)) return q;
        const auto n = nearest(q);
        return n >= 0 && points[static_cast<std::size_t>(n)].cell == cell && points[static_cast<std::size_t>(n)].sub == sub
                   ? q - displacement[static_cast<std::size_t>(n)] : centre;
    }

    // The moving sample nearest q within two sub-samples, -1 when there is none.
    std::int64_t nearest(Vec3 q) const {
        double best = radius2;
        std::int64_t found = -1;
        auto see = [&](std::uint32_t n) {
            const Vec3 d = points[n].p - q;
            const double dd = dot(d, d);
            if (dd < best || (dd == best && static_cast<std::int64_t>(n) < found)) {
                best = dd;
                found = n;
            }
        };
        if (flat) {
            const std::int64_t x = bin_of(q.x) - base[0], y = bin_of(q.y) - base[1], z = bin_of(q.z) - base[2];
            const auto z0 = std::max<std::int64_t>(0, z - span), z1 = std::min(dims[2] - 1, z + span);
            if (z0 > z1) return -1;
            for (auto i = std::max<std::int64_t>(0, x - span); i <= std::min(dims[0] - 1, x + span); ++i)
                for (auto j = std::max<std::int64_t>(0, y - span); j <= std::min(dims[1] - 1, y + span); ++j) {
                    const auto row = (i * dims[1] + j) * dims[2];
                    for (auto l = first[static_cast<std::size_t>(row + z0)]; l < first[static_cast<std::size_t>(row + z1 + 1)]; ++l)
                        see(listed[l]);
                }
            return found;
        }
        const auto here = key(q);
        for (int dx = -span; dx <= span; ++dx)
            for (int dy = -span; dy <= span; ++dy)
                for (int dz = -span; dz <= span; ++dz) {
                    const auto it = buckets.find(here + (static_cast<std::uint64_t>(static_cast<std::int64_t>(dx)) << 42) +
                                                 (static_cast<std::uint64_t>(static_cast<std::int64_t>(dy)) << 21) +
                                                 static_cast<std::uint64_t>(static_cast<std::int64_t>(dz)));
                    if (it == buckets.end()) continue;
                    for (const auto n : it->second) see(n);
                }
        return found;
    }

    bool locate(Vec3 q, std::int64_t& cell, int& sub) const {
        const bool hit = cutting.lookup(grid, q, &cell, &sub);
        if (frame == Frame::Static || (hit && !softCells.count(cell))) return hit;
        if ((buckets.empty() && !flat) || (!cutting.fineBuckets_ &&
            (q.x < lo.x-bin || q.x > hi.x+bin || q.y < lo.y-bin || q.y > hi.y+bin ||
             q.z < lo.z-bin || q.z > hi.z+bin))) return frame == Frame::Displaced && hit;
        const auto found = nearest(q);
        if (found < 0) return frame == Frame::Displaced && hit;
        if (!cutting.lookup(grid, q - displacement[static_cast<std::size_t>(found)], &cell, &sub)) return false;
        return frame == Frame::Displaced || softCells.count(cell);
    }
};

void Cutting::sharp_edges(World& world, int slot) {
    const auto* contact = world.find<Contact>();
    const auto& grid = *world.find<MaterialGrid>();
    auto& h = hands_[static_cast<std::size_t>(slot)];
    const auto& hand = world.hands().hand[static_cast<std::size_t>(slot)];
    if (!contact || !hand.inserted) return;
    const auto& c = contact->hand(slot);
    if (!c.tracking || c.instrument != hand.instrument) return;
    const auto& shape = world.tool_shape(slot);
    const auto* entry = scene_->instrument(hand.instrument);
    std::vector<std::size_t> sharp;
    for (std::size_t i = 0; i < shape.parts.size(); ++i)
        if (translating_edge(shape.parts[i], entry)) sharp.push_back(i);
    if (sharp.empty()) return;
    const Coupling k = coupling_of(entry);
    const double tol = contact->parameters().stiffToleranceMm;
    const auto* smooth = contact->bone(grid);
    const auto& sp = scene_->spacing();
    const double hs = std::min({sp.x, sp.y, sp.z}) / GRID_N;
    const double rho = edge_radius(entry);
    const double angle = entry ? number(entry->numbers, "edgeIncludedAngleDeg", DEFAULT_INCLUDED_ANGLE_DEG)
                               : DEFAULT_INCLUDED_ANGLE_DEG;
    const double halfTan = std::tan(.5 * angle * M_PI / 180.);
    const double aperture = hand.aperture(shape);
    const Pose command = hand.pose();
    Pose T = c.actual;
    T.quaternion = unit(T.quaternion);
    const Plane P = plane_of(T.quaternion);
    // Continue from the cut front while the tool is within a sub-sample of it (the lattice holds the tool at most one
    // sub-sample from the continuous front); out of the blade plane the tool's own pose holds.
    std::map<std::uint16_t, double> paid;
    const double sample = sp.x * sp.y * sp.z / GRID_SAMPLES;
    if (h.frontValid && h.frontInstrument == hand.instrument) {
        Vec3 delta = h.front.position - T.position;
        delta = delta - P.nb * dot(delta, P.nb);
        double reach = 0.;
        for (const auto& cap : posed(shape, T, aperture)) reach = std::max({reach, norm(cap.a - T.position), norm(cap.b - T.position)});
        const double turn = angle_between(h.front.quaternion, T.quaternion);
        if (norm(delta) + reach * turn <= hs + 2. * tol) {
            paid.swap(h.kerfMm3);
            T.position = T.position + delta;
            if (turn > 0.) T.quaternion = unit(h.front.quaternion);
        } else if (shape.splits()) paid.swap(h.kerfMm3);   // tissue that springs back does not take back what the blade has paid
    }
    h.frontValid = false;
    const G3 M{k.stiffness, k.stiffness, k.rotStiffness};
    const bool exact = entry && number(entry->numbers, "edgeBalanceRevision", 1.) == 2.;
    // ``bladeRevision`` 2: the rows look along the blade's own plane, so a sample standing beside that plane can lie in the
    // way of its body with no row to pay for it, and would hold the whole hand. It is cut for its own share of the edge (its
    // width of edge at the label's cost) out of what the hand has left over the rows, and booked like any other cut.
    const double blade = entry ? number(entry->numbers, "bladeRevision", 1.) : 1.;
    const bool beside = blade >= 2., section = blade == 3.;
    auto drive = [&](const Pose& at) {
        const Vec3 D = command.position - at.position;
        const Vec3 W = rotation_vector(at.quaternion, command.quaternion);
        const double kt = section && k.stiffness * norm(D) > k.forceCap ? k.forceCap / norm(D) : k.stiffness;
        const double kr = section && k.rotStiffness * norm(W) > k.torqueCap ? k.torqueCap / norm(W) : k.rotStiffness;
        return G3{kt * dot(D, P.e1), kt * dot(D, P.e2), kr * dot(W, P.nb)};
    };
    G3 f0 = drive(T);
    // v10: the hand drives the blade mostly across its own plane (the flat leads): what stops it is the orientation, not
    // the load, and the reason says so. Translation only: the in-plane part against the part along the blade's normal.
    const Vec3 offset = command.position - T.position;
    const bool flatLeads = revision_ >= 10 && std::fabs(dot(offset, P.nb)) > std::hypot(dot(offset, P.e1), dot(offset, P.e2)) &&
                           norm(offset) > 1e-6;
    if (std::hypot(f0[0], f0[1]) < 1e-9 && std::fabs(f0[2]) < 1e-9) {   // no drive in the blade plane
        if (flatLeads && c.contact) h.reason = BLADE_FLAT_ACROSS_CUT;
        return;
    }
    auto caps = posed(shape, T, aperture);
    std::vector<std::pair<Vec3, Vec3>> segments;
    double radius = 0.;
    for (const auto i : sharp) {
        segments.emplace_back(caps[i].a, caps[i].b);
        radius = std::max(radius, caps[i].radius);
    }
    const auto points = gather(world, segments, radius + 2. * hs + MAX_ADVANCE_MM);
    timing_.candidates += static_cast<std::int64_t>(points.size());
    if (points.empty()) return;
    const EdgeProbe probe(*this, grid, points, hs, EdgeProbe::Frame::Displaced);
    std::unordered_set<std::uint64_t> cleared;   // cell * 64 + sub, this tick
    const bool split = shape.splits();
    std::array<MaterialGrid::Face, 6> faces;
    bool onSoft = false;   // contact admittance moves the tool on active tissue
    auto material = [&](Vec3 q) -> std::uint16_t {
        std::int64_t cell;
        int sub;
        if (!probe.locate(q, cell, sub)) return 0;
        if (cleared.count(static_cast<std::uint64_t>(cell) * GRID_SAMPLES + static_cast<std::uint64_t>(sub))) return 0;
        if (probe.softCells.count(cell)) onSoft = true;
        if (split && parted(grid, probe, cell, sub, q, P.nb, hs, faces)) return 0;
        // The corner of a cube outside the smooth skull is not there for the edge either, and an edge that rests on the
        // skull rubs on it: contact lets it in by its tolerance, and a row looks half a sample beyond the edge.
        if (smooth && smooth->hard(grid.label(cell)))
            if (const auto high = smooth->height(grid, q); high && *high > -(hs + tol)) return 0;
        return grid.label(cell);
    };
    auto flank = [&](Vec3 q) {
        std::int64_t cell;
        int sub;
        return lookup(grid, q, &cell, &sub) &&
               !cleared.count(static_cast<std::uint64_t>(cell) * GRID_SAMPLES + static_cast<std::uint64_t>(sub));
    };
    auto params = [&](std::uint16_t label, double* Gc, double* H) {
        const auto& m = materials_[label];
        if (!m.edgeCuttable) return false;
        *Gc = m.toughness;
        *H = m.wedgeMPa;
        return true;
    };
    // Blade 3. Edge rows price a band of width 2r swept by the outline in the blade plane.
    // Rasterise that same band. A round contact cover inset by the collision tolerance
    // can miss a whole layer next to a backing surface, especially between sample lines.
    const auto kerf = [&](const Capsule& cap, Vec3 p) {
        if (!section) return capsule_clearance(cap.a, cap.b, cap.radius, p, nullptr);
        const double side = dot(p - cap.a, P.nb);
        return std::max(std::fabs(side), point_segment(p - side * P.nb, cap.a, cap.b)) - cap.radius;
    };
    const double inset = section ? 0. : tol;
    // Points by their clearance from the sharp capsules at the start: a step only reaches those within the travel.
    std::vector<std::pair<double, std::size_t>> order;
    for (std::size_t n = 0; n < points.size(); ++n) {
        if (!materials_[grid.label(points[n].cell)].edgeCuttable) continue;
        double best = INF;
        for (const auto i : sharp) best = std::min(best, kerf(caps[i], points[n].p));
        order.emplace_back(best, n);
    }
    // The edge travels MAX_ADVANCE_MM at most, so the samples beyond that are put in order only if a turn reaches them.
    auto near = order.end();
    if (!kerfRescan_)
        near = std::partition(order.begin(), order.end(), [](const auto& o) { return o.first <= MAX_ADVANCE_MM; });
    std::sort(order.begin(), near);
    std::size_t sorted = static_cast<std::size_t>(near - order.begin());
    // A capsule's surface moves by at most the larger motion of its two ends, so a sample measured clear of the kerf
    // needs no second look before the ends have moved that far (``due``, on the ends' accumulated motion ``moved``).
    std::vector<double> due(kerfRescan_ ? 0 : order.size(), -INF);
    double moved = 0.;
    double radiusMax = 0.;
    for (const auto i : sharp) radiusMax = std::max(radiusMax, caps[i].radius);
    double turned = 0.;
    std::vector<std::uint8_t> done(points.size(), 0);
    std::vector<std::pair<std::int64_t, int>> taken;
    double travelled = 0., area = 0., work = 0., engaged = 0., least = INF, wedge = 0.;
    G3 force{0., 0., 0.};
    bool any = false;
    std::vector<double> lambda;
    std::vector<Joined> joined;
    if (split) joined = joined_across(grid, points, hs, caps[sharp[0]].a, P.nb, P.e1, P.e2);
    double pressed = 0.;   // what a split's edge bears on something it cannot cut, N
    std::vector<CutLink> severed;
    for (int step = 0; step < MAX_TRIAL_STEPS; ++step) {
        const auto rows = edge_rows(caps, sharp, P, hs, tol, rho, halfTan, material, flank, params, section);
        force = {0., 0., 0.};
        engaged = 0.;
        if (rows.empty()) {   // no material at the edge: the contact family moves the tool
            if (!split || any) break;
            // The edge has come out of the tissue, with links still across the blade behind it. The hand pays for them out of
            // what it has left, like blade 2 for what stands beside its plane.
            f0 = drive(T);
            double spare = std::hypot(f0[0], f0[1]);
            for (auto& j : joined) {
                const auto& m = materials_[grid.label(j.link.cell)];
                const Vec3 x = j.middle - dot(j.middle - caps[sharp[0]].a, P.nb) * P.nb;
                const bool inside = std::any_of(sharp.begin(), sharp.end(), [&](auto i) {
                    return point_segment(x, caps[i].a, caps[i].b) < caps[i].radius - tol;
                });
                if (!inside || !(m.toughness * hs <= spare)) continue;
                spare -= m.toughness * hs;
                area += j.area;
                work += m.toughness * j.area;
                j.cut = any = true;
                severed.push_back(j.link);
            }
            break;
        }
        any = true;
        f0 = drive(T);
        std::vector<G3> a(rows.size()), g(rows.size());
        for (std::size_t j = 0; j < rows.size(); ++j) {
            // An edge on the smooth skull is opposed by the skull's own slope, not by the direction it looks in: along the bone
            // it goes free, and only what goes into the bone costs bone.
            Vec3 into = rows[j].n, outward;
            if (smooth && smooth->hard(rows[j].label) && smooth->height(grid, rows[j].x + .5 * hs * rows[j].n, &outward)) into = -1. * outward;
            g[j] = generalized(P, T.position, rows[j].x, into);
            for (int q = 0; q < 3; ++q) a[j][q] = rows[j].cost * rows[j].length * g[j][q];
            if (!rows[j].wall) {
                engaged += rows[j].length;
                least = std::min(least, rows[j].cost);
                wedge = std::max(wedge, rows[j].wedge);
            }
        }
        if (split) {
            double cost = 0.;
            bool wall = false;
            for (const auto& row : rows) {
                if (row.wall) wall = true;
                else cost += row.cost * row.length;
            }
            pressed = wall ? std::hypot(f0[0], f0[1]) - cost : 0.;
        }
        const G3 R = exact ? balance(f0, a, M) : project(f0, a, M, lambda, !kerfRescan_);
        for (int q = 0; q < 3; ++q) force[q] = f0[q] - R[q];
        const G3 d{R[0] / M[0], R[1] / M[1], R[2] / M[2]};
        double mu = 0.;
        for (const auto i : sharp)
            mu = std::max({mu, norm(motion_of(P, T.position, caps[i].a, d)), norm(motion_of(P, T.position, caps[i].b, d))});
        if (!(mu > 1e-6)) break;
        const double sigma = std::min({1., .5 * hs / mu, (MAX_ADVANCE_MM - travelled) / mu});
        if (!(sigma > 0.)) break;
        const double beforeArea = area;
        for (std::size_t j = 0; j < rows.size(); ++j) {
            if (rows[j].wall) continue;
            const double gd = sigma * dot3(g[j], d);
            if (gd > 0.) {
                area += rows[j].length * gd;
                work += rows[j].cost * rows[j].length * gd;
                paid[rows[j].label] += split ? rows[j].length * gd : rows[j].width * rows[j].length * gd;   // of a split: mm2
            }
        }
        T.position = T.position + (P.e1 * d[0] + P.e2 * d[1]) * sigma;
        T.quaternion = unit(qmul(about(P.nb, sigma * d[2]), T.quaternion));
        travelled += sigma * mu;
        turned += std::fabs(sigma * d[2]);
        const auto before = caps;
        caps = posed(shape, T, aperture);
        double most = 0.;
        for (const auto i : sharp)
            most = std::max({most, norm(caps[i].a - before[i].a), norm(caps[i].b - before[i].b)});
        moved += most + 1e-12;
        if (split) {
            for (auto& j : joined) {
                if (j.cut) continue;
                const Vec3 m = j.middle - dot(j.middle - caps[sharp[0]].a, P.nb) * P.nb;
                for (const auto i : sharp)
                    if (point_segment(m, caps[i].a, caps[i].b) < caps[i].radius - tol) { j.cut = true; break; }
                if (!j.cut) continue;
                severed.push_back(j.link);
                paid[grid.label(j.link.cell)] -= j.area;
            }
            if (travelled >= MAX_ADVANCE_MM - 1e-12) break;
            continue;
        }
        // The kerf: retained cuttable samples the sharp capsules at the trial pose hold deeper than the contact
        // tolerance (the samples that would stop the tool short of it; a shallower one the tool may rest on).
        // Motion back out of contact has residual drive but has paid no new edge.
        double spare = beside && (!section || area > beforeArea) ? std::hypot(R[0], R[1]) : 0.;
        const double bound = travelled + turned * radiusMax;
        if (sorted < order.size() && bound > MAX_ADVANCE_MM) {
            std::sort(order.begin() + static_cast<std::ptrdiff_t>(sorted), order.end());
            sorted = order.size();
        }
        for (std::size_t o = 0; o < sorted; ++o) {
            const auto [start, n] = order[o];
            if (start > bound) break;
            if (done[n] || (!kerfRescan_ && moved < due[o])) continue;
            double clearance = INF;
            for (const auto i : sharp) {
                clearance = std::min(clearance, kerf(caps[i], points[n].p));
                if (clearance < -inset) break;
            }
            if (!(clearance < -inset)) {
                if (!kerfRescan_) due[o] = moved + clearance + inset - 1e-9;
                continue;
            }
            auto& volume = paid[grid.label(points[n].cell)];
            // The two outermost sample columns can both lie inside the band. Charge
            // their fractions of its thickness, rather than two full pitches.
            double charge = sample * grid.fill(points[n].cell, points[n].sub);
            if (section) {
                const double side = std::fabs(dot(points[n].p - T.position, P.nb));
                charge *= std::clamp((radiusMax - side) / hs + .5, .5, 1.);
            }
            const auto passed = [&] {
                for (const auto i : sharp) {
                    const Vec3 along = caps[i].b - caps[i].a, from = points[n].p - caps[i].a;
                    const Vec3 at = caps[i].a + along * std::clamp(dot(from, along) / std::max(dot(along, along), 1e-12), 0., 1.);
                    if (norm(points[n].p - at) < caps[i].radius - tol && dot(points[n].p - at, motion_of(P, T.position, at, d)) > 0.) return false;
                }
                return true;
            };
            const bool borrow = blade == 2. && !(smooth && smooth->hard(grid.label(points[n].cell))) && passed();
            if (volume < charge - (borrow ? KERF_DEBT * sample : 0.)) {
                const auto& m = materials_[grid.label(points[n].cell)];
                const double width = 2. * radiusMax, cost = m.toughness + m.wedgeMPa * width;
                if (!beside || !(cost * hs <= spare)) continue;
                spare -= cost * hs;
                area += charge / width;
                work += cost * charge / width;
            } else volume -= charge;
            done[n] = 1;
            cleared.insert(static_cast<std::uint64_t>(points[n].cell) * GRID_SAMPLES +
                           static_cast<std::uint64_t>(points[n].sub));
            taken.emplace_back(points[n].cell, points[n].sub);
        }
        if (travelled >= MAX_ADVANCE_MM - 1e-12) break;
    }
    if (split) any = fill_holes(grid, joined, paid, std::hypot(f0[0], f0[1]), hs, area, work, severed) || any;
    if (!any) return;
    if (split) {
        // The edge stands on its next links and soft tissue carries it back before it is through them. What it has paid beyond
        // the links it passed parts those just ahead of it, the nearest first: the cut is as large as the area the law charged.
        std::vector<std::pair<double, std::size_t>> ahead;
        for (std::size_t n = 0; n < joined.size(); ++n) {
            const auto& j = joined[n];
            if (j.cut) continue;
            const Vec3 m = j.middle - dot(j.middle - caps[sharp[0]].a, P.nb) * P.nb;
            double best = INF;
            for (const auto i : sharp) best = std::min(best, point_segment(m, caps[i].a, caps[i].b) - caps[i].radius);
            if (best < hs) ahead.emplace_back(best, n);
        }
        std::sort(ahead.begin(), ahead.end());
        for (const auto& [distance, n] : ahead) {
            auto& j = joined[n];
            auto& left = paid[grid.label(j.link.cell)];
            if (left < j.area) {   // the film between the edge and the bone under it: what the bone bears goes through it
                const double cost = materials_[grid.label(j.link.cell)].toughness * hs;
                if (!(cost <= pressed)) continue;
                pressed -= cost;
                area += j.area;
                work += materials_[grid.label(j.link.cell)].toughness * j.area;
            } else left -= j.area;
            j.cut = true;
            severed.push_back(j.link);
        }
        for (auto& [label, left] : paid) left = std::clamp(left, -engaged * hs, engaged * hs);   // one layer, never a store
    }
    h.frontValid = true;
    h.frontInstrument = hand.instrument;
    h.front = T;
    h.kerfMm3.swap(paid);
    // Keep the tool on the paid front while cutting, including on an active
    // layer under blade 3. Otherwise the command outruns the edge and pushes
    // the last layer under its support before the edge reaches it. Existing
    // soft reactions and indentation without fracture keep their admittance.
    if (!c.soft && (!onSoft || (section && work > 0.))) {
        Pose target = T;
        target.position = T.position + P.nb * dot(command.position - T.position, P.nb);
        Vec3 W = rotation_vector(T.quaternion, command.quaternion);
        W = W - P.nb * dot(W, P.nb);
        if (norm(W) > 1e-12) target.quaternion = unit(qmul(about(unit(W), norm(W)), T.quaternion));
        world.find<Contact>()->set_target(slot, target);
    }
    h.edgeForce = P.e1 * force[0] + P.e2 * force[1];
    h.edgeLengthMm = std::max(h.edgeLengthMm, engaged);
    h.lineLoadNPerMm = std::max(h.lineLoadNPerMm, engaged > 0. ? norm(h.edgeForce) / engaged : 0.);
    if (area > 0.) h.requiredNPerMm = work / area;
    else if (std::isfinite(least)) h.requiredNPerMm = least;
    h.advanceMm = std::max(h.advanceMm, travelled);
    h.areaMm2 += area;
    h.workNmm += work;
    h.wedgeMm = std::max(h.wedgeMm, wedge);
    h.areaTotalMm2 += area;
    h.workTotalNmm += work;
    if (taken.empty() && severed.empty()) {
        if (h.law.empty() && std::isfinite(least)) h.reason = flatLeads ? BLADE_FLAT_ACROSS_CUT : BELOW_CUTTING_LOAD;
        return;
    }
    h.law = "sharpEdge";
    h.reason.clear();
    if (split) part(world, slot, severed);
    else book(world, slot, edits_of(std::move(taken)), CAUSE_EDGE, static_cast<int>(ToolFlag::SharpEdge));
}

namespace {
// Two cuts a sample apart, or a cut beside a sulcus, would free a chip that is no body for Attach: it has at most its debris
// size, or no cell is mostly its own (attach.hpp), and it would be cleared to crumbs. A blade takes nothing away: such a chip
// stays on a lip, by the link that would have freed it.
void keep_chips(const World& world, const MaterialGrid& grid, std::vector<CutLink>& links) {
    const auto* attach = world.find<Attach>();
    if (!attach) return;
    const auto debris = static_cast<std::size_t>(attach->parameters().debrisSamples);
    const auto limit = std::max<std::size_t>(debris, 4 * GRID_SAMPLES);
    const auto id = [](std::int64_t cell, int sub) { return static_cast<std::uint64_t>(cell) * GRID_SAMPLES + static_cast<std::uint64_t>(sub); };
    std::set<std::pair<std::uint64_t, int>> cut;
    for (const auto& l : links) cut.emplace(id(l.cell, l.sub), l.axis);
    std::unordered_set<std::uint64_t> large;   // links only leave ``cut``, so what hangs on a large part keeps hanging on it
    const auto chip = [&](std::int64_t cell, int sub) {
        if (large.count(id(cell, sub))) return false;
        const auto group = attach->group(cell, grid);
        std::vector<std::pair<std::int64_t, int>> found{{cell, sub}};
        std::unordered_set<std::uint64_t> seen{id(cell, sub)};
        for (std::size_t n = 0; n < found.size(); ++n) {
            const auto [c, s] = found[n];
            for (int axis = 0; axis < 3; ++axis) for (int sign : {1, -1}) {
                std::int64_t o;
                int t;
                if (!grid.next(c, s, axis, sign, &o, &t) || grid.owner(o) || !(grid.mask(o) >> t & 1u) || attach->group(o, grid) != group) continue;
                const auto low = sign > 0 ? c : o;
                const int from = sign > 0 ? s : t;
                if (grid.severed(low, from, axis) || cut.count({id(low, from), axis})) continue;
                const auto key = id(o, t);
                if (!large.count(key)) {
                    if (!seen.insert(key).second) continue;
                    found.emplace_back(o, t);
                    if (found.size() <= limit) continue;
                }
                large.insert(seen.begin(), seen.end());
                return false;
            }
        }
        if (found.size() <= debris) return true;
        std::map<std::int64_t, int> own;
        for (const auto& [c, s] : found) ++own[c];
        return std::none_of(own.begin(), own.end(), [&](const auto& o) { return 2 * o.second >= __builtin_popcountll(grid.mask(o.first)); });
    };
    links.erase(std::remove_if(links.begin(), links.end(), [&](const CutLink& l) {
        std::int64_t other;
        int there;
        if (!grid.next(l.cell, l.sub, l.axis, 1, &other, &there) || (!chip(l.cell, l.sub) && !chip(other, there))) return false;
        cut.erase({id(l.cell, l.sub), l.axis});
        return true;
    }), links.end());
}
}  // namespace

// Nothing leaves the grid, so no volume is booked. The cells on both sides are injured, a vessel among them is cut.
void Cutting::part(World& world, int, std::vector<CutLink> links) {
    auto& grid = *world.find<MaterialGrid>();
    keep_chips(world, grid, links);
    if (!grid.sever(links)) return;
    std::set<std::int64_t> cells;
    for (const auto& l : links) {
        std::int64_t other;
        int there;
        cells.insert(l.cell);
        if (grid.next(l.cell, l.sub, l.axis, 1, &other, &there)) cells.insert(other);
    }
    for (auto cell : cells) {
        lacerated_[cell] |= CAUSE_EDGE;
        changed_.push_back(cell);
        if (!materials_[grid.label(cell)].vessel) continue;
        const auto at = std::lower_bound(vesselCut_.begin(), vesselCut_.end(), cell);
        if (at == vesselCut_.end() || *at != cell) vesselCut_.insert(at, cell);
    }
}

// ``bladeRevision`` 2, from the contact sweep: samples at rest that hold a blade up. Each costs its share of the edge (a sub-sample
// of it at the label's cost); all are cut when the hand's pull in the blade's plane, less what the edge already takes, covers
// them together. Bone is never cut here.
// A neck beside a split tears along it: the links of its samples part instead of the samples, which leave ``thin``.
void Cutting::unravel(World& world, std::vector<std::pair<std::int64_t, int>>& thin) {
    const auto& grid = *world.find<MaterialGrid>();
    if (grid.cuts().empty()) return;
    std::vector<CutLink> links;
    thin.erase(std::remove_if(thin.begin(), thin.end(), [&](const auto& t) {
        const auto split = [&](std::int64_t cell) { const auto cut = grid.cut(cell); return (cut[0] | cut[1] | cut[2]) != 0; };
        bool beside = split(t.first);
        for (int axis = 0; axis < 3 && !beside; ++axis) {
            std::int64_t low;
            int there;
            beside = grid.next(t.first, 0, axis, -1, &low, &there) && split(low);
        }
        if (!beside) return false;
        for (int axis = 0; axis < 3; ++axis) for (int sign : {1, -1}) {
            std::int64_t other;
            int there;
            if (!grid.next(t.first, t.second, axis, sign, &other, &there) || !(grid.mask(other) >> there & 1u)) continue;
            CutLink l{sign > 0 ? t.first : other, sign > 0 ? t.second : there, axis, 128, {}};
            l.normal[static_cast<std::size_t>(axis)] = 127;
            links.push_back(l);
        }
        return true;
    }), thin.end());
    if (!links.empty()) part(world, -1, std::move(links));
}

bool Cutting::nick(World& world, int slot, const std::vector<Vec3>& points, Vec3 lean) {
    auto& h = hands_[static_cast<std::size_t>(slot)];
    const auto& hand = world.hands().hand[static_cast<std::size_t>(slot)];
    const auto* entry = scene_->instrument(hand.instrument);
    if (!entry || number(entry->numbers, "bladeRevision", 1.) < 2. || entry->shape.splits()) return false;
    const auto& grid = *world.find<MaterialGrid>();
    const auto& sp = scene_->spacing();
    const double hs = std::min({sp.x, sp.y, sp.z}) / GRID_N;
    double radius = 0.;
    for (const auto& part : world.tool_shape(slot).parts) if (translating_edge(part, entry)) radius = std::max(radius, part.radius);
    if (!(radius > 0.)) return false;
    const Plane P = plane_of(hand.quaternion);
    std::vector<std::pair<std::int64_t, int>> taken;
    double cost = 0.;
    for (const auto& q : points) {
        std::int64_t cell;
        int sub;
        if (!lookup(grid, q, &cell, &sub)) continue;
        const auto& m = materials_[grid.label(cell)];
        if (!m.edgeCuttable) return false;
        cost += (m.toughness + m.wedgeMPa * 2. * radius) * hs;
        taken.emplace_back(cell, sub);
    }
    const double pull = coupling_of(entry).stiffness * std::hypot(dot(lean, P.e1), dot(lean, P.e2));
    if (taken.empty() || cost > std::min(pull, coupling_of(entry).forceCap) - norm(h.edgeForce)) return false;
    const double area = static_cast<double>(taken.size()) * sp.x * sp.y * sp.z / GRID_SAMPLES / (2. * radius);
    h.areaMm2 += area;
    h.areaTotalMm2 += area;
    h.workNmm += cost / hs * area / static_cast<double>(taken.size());
    h.workTotalNmm += cost / hs * area / static_cast<double>(taken.size());
    h.law = "sharpEdge";
    h.reason.clear();
    book(world, slot, edits_of(std::move(taken)), CAUSE_EDGE, static_cast<int>(ToolFlag::SharpEdge));
    return true;
}

// A single squeeze of an upbiting punch. The shoe and ram are blunt in
// translation. Only a closing ram can shear, at the last admitted pose.
// Its spring reopens on release. A rejected stroke leaves the jaws open.
void Cutting::jaw_bite(World& world, int slot, const InstrumentEntry& entry) {
    auto& h = hands_[slot];
    auto& hand = world.hands().hand[slot];
    const auto& shape = entry.shape;
    const double open = shape.maxAperture;
    const bool closing = std::any_of(world.pending().outcomes.begin(), world.pending().outcomes.end(),
        [slot](const auto& o) { return o.slot == slot_name(slot) && o.operation == "apply" && o.status != "refused"; });
    auto* grasp = world.find<Grasp>();
    const auto set = [&](double opening) {
        grasp->set_opening(world, slot, opening);
        h.jawAperture = opening;
        h.jawInstrument = hand.instrument;
    };
    if (!closing) return set(open);
    h.reason = "PUNCH_OPEN";
    if (h.jawInstrument != hand.instrument) return set(open);
    if (h.jawAperture == 0.) {   // held closed, no continuous milling
        h.reason = "PUNCH_CLOSED";
        return set(0.);
    }
    const bool squeeze = hand.aperture(shape) <= 0.;
    set(open);
    if (!squeeze) return;
    const auto pose = world.tool_pose(slot);
    const auto bore = punch_throat(shape, pose, open);
    const auto axis = unit(bore.b - bore.a);
    const double r = bore.radius;
    const Capsule sweep{bore.a - r * axis, bore.b - r * axis, r};
    const auto* rigid = world.find<Rigid>();
    h.reason = "PUNCH_BLOCKED";
    // The swept ram cannot pass through another instrument or a free piece.
    const int other = slot == LEFT ? RIGHT : LEFT;
    if (world.hands().hand[other].inserted && tool_distance({sweep}, world.posed_tool(other)) < 0.) return;
    for (const auto& p : grasp->placed())
        if (!p.attached && tool_distance({sweep}, posed(scene_->instrument(p.instrument)->shape, p.pose, p.aperture)) < 0.) return;
    if (rigid) for (const auto& [id, body] : rigid->bodies()) {
        bool sticks;
        if (body.pad_travel(sweep, 0., &sticks)) return;
    }
    const auto& grid = *world.find<MaterialGrid>();
    const auto& sp = scene_->spacing();
    const double pitch = std::max({sp.x, sp.y, sp.z}) / GRID_N;
    const auto points = gather(world, {{sweep.a, bore.b + r * axis}}, r + pitch);
    timing_.candidates += static_cast<std::int64_t>(points.size());
    std::vector<std::pair<std::int64_t, int>> taken;
    double first = open, last = 0., shear = 0., toughness = 0.;
    const double tol = world.find<Contact>()->parameters().stiffToleranceMm;
    for (const auto& p : points) {
        const auto v = p.p - bore.a;
        const double depth = dot(v, axis);
        const double radial = norm(v - depth * axis);
        if (radial > r) continue;
        if (depth <= 0. || depth >= open) {
            // Neither face may start buried. A membrane below the sole
            // belongs to the contact solver and is never a bite candidate.
            if (norm(p.p - sweep.a) < r - tol || norm(p.p - (bore.b + r * axis)) < r - tol) return;
            continue;
        }
        const auto& m = materials_[grid.label(p.cell)];
        h.reason = "PUNCH_UNKNOWN_RESISTANCE";
        if (!(m.toughness > 0.)) return;
        if (m.requiresShear) {
            if (!(m.bendingMPa > 0.)) return;
            shear = std::max(shear, m.bendingMPa * number(entry.numbers, "biteShearRatio", 0.));
        }
        h.reason = "PUNCH_BLOCKED";
        toughness = std::max(toughness, m.toughness);
        first = std::min(first, depth);
        last = std::max(last, depth);
        taken.emplace_back(p.cell, p.sub);
    }
    if (taken.empty()) {
        h.reason = NO_TISSUE_IN_CUTTING_REGION;
        return set(0.);
    }
    // Conservative full-width section, including gaps between layers.
    // N = MPa * mm², or the fracture work per mm of closing travel.
    const double thickness = last - first + pitch;
    const double perimeter = 2. * M_PI * r;
    const double load = std::max(2. * r * thickness * shear, perimeter * toughness);
    if (thickness > number(entry.numbers, "biteThicknessMm", 0.) + 1e-9) {
        h.reason = "PUNCH_TOO_THICK";
        return;
    }
    if (load > number(entry.numbers, "biteForceN", 0.)) {
        h.reason = "PUNCH_OVER_CAPACITY";
        return;
    }
    h.reason.clear();
    h.law = "jawBite";
    h.edgeLengthMm = perimeter;
    h.lineLoadNPerMm = load / perimeter;
    h.areaMm2 = perimeter * thickness;
    h.workNmm = load * thickness;
    h.areaTotalMm2 += h.areaMm2;
    h.workTotalNmm += h.workNmm;
    book(world, slot, edits_of(std::move(taken)), CAUSE_EDGE, static_cast<int>(ToolFlag::SharpEdge));
    set(0.);
}

// Closing jaws: each moving edge sweeps from the aperture the edges reached toward the hand's, while the grip pays.
void Cutting::closing_jaws(World& world, int slot) {
    const auto& grid = *world.find<MaterialGrid>();
    const auto* contact = world.find<Contact>();
    auto& h = hands_[static_cast<std::size_t>(slot)];
    const auto& hand = world.hands().hand[static_cast<std::size_t>(slot)];
    const auto& shape = world.tool_shape(slot);
    const double now = hand.aperture(shape);
    const double before = h.jawInstrument == hand.instrument ? h.jawAperture : now;
    h.jawInstrument = hand.inserted ? hand.instrument : std::string();
    h.jawAperture = now;
    if (!hand.inserted || !(now < before - 1e-9) || !contact) return;
    std::vector<std::size_t> moving;
    for (std::size_t i = 0; i < shape.parts.size(); ++i) {
        const auto& part = shape.parts[i];
        if (tool_flag(part.form) == ToolFlag::SharpEdge && (any_nonzero(part.a1) || any_nonzero(part.b1))) moving.push_back(i);
    }
    if (moving.empty()) return;
    const auto* entry = scene_->instrument(hand.instrument);
    const double grip = number(hand.parameters, "gripForceN", entry ? number(entry->numbers, "gripForceCapN", 1.) : 1.);
    const double tol = contact->parameters().stiffToleranceMm;
    const auto& sp = scene_->spacing();
    const double hs = std::min({sp.x, sp.y, sp.z}) / GRID_N;
    const double rho = edge_radius(entry);
    const double angle = entry ? number(entry->numbers, "edgeIncludedAngleDeg", DEFAULT_INCLUDED_ANGLE_DEG)
                               : DEFAULT_INCLUDED_ANGLE_DEG;
    const double halfTan = std::tan(.5 * angle * M_PI / 180.);
    const Pose pose = world.tool_pose(slot);
    const Plane P = plane_of(pose.quaternion);
    const auto from = posed(shape, pose, before), to = posed(shape, pose, now);
    double travel = 0., radius = 0.;
    std::vector<std::pair<Vec3, Vec3>> segments;
    for (const auto i : moving) {
        travel = std::max({travel, norm(to[i].a - from[i].a), norm(to[i].b - from[i].b)});
        radius = std::max(radius, from[i].radius);
        segments.emplace_back(from[i].a, from[i].b);
        segments.emplace_back(to[i].a, to[i].b);
    }
    const auto points = gather(world, segments, radius + 2. * hs + travel);
    timing_.candidates += static_cast<std::int64_t>(points.size());
    const double revision = entry ? number(entry->numbers, "closingEdgeRevision", 1.) : 1.;
    const bool split = shape.splits();
    const bool current = revision >= 2. || split;
    const auto guarded = [&](const auto& caps, Vec3 p) {
        for (std::size_t i = 0; i < shape.parts.size(); ++i)
            if (shape.parts[i].form == Form::BluntToe &&
                capsule_clearance(caps[i].a, caps[i].b, caps[i].radius, p, nullptr) <= 0.) return true;
        return false;
    };
    const EdgeProbe probe(*this, grid, points, hs, current ? EdgeProbe::Frame::Current : EdgeProbe::Frame::Static);
    std::unordered_set<std::uint64_t> cleared;
    // 1b: both edges cut in one plane, midway between them.
    const Vec3 midway = [&] {
        Vec3 sum;
        for (const auto i : moving) sum = sum + from[i].a;
        return sum * (1. / static_cast<double>(moving.size()));
    }();
    std::vector<Joined> joined;
    if (split) joined = joined_across(grid, points, hs, midway, P.nb, P.e1, P.e2);
    std::vector<CutLink> severed;
    std::map<std::uint16_t, double> paidArea;
    std::unordered_multimap<std::uint64_t, std::size_t> passed;   // the joined links parted in this tick, by either sample
    std::array<MaterialGrid::Face, 6> faces;
    auto material = [&](Vec3 q) -> std::uint16_t {
        std::int64_t cell;
        int sub;
        if (!probe.locate(q, cell, sub)) return 0;
        if (cleared.count(static_cast<std::uint64_t>(cell) * GRID_SAMPLES + static_cast<std::uint64_t>(sub))) return 0;
        if (split) {
            if (parted(grid, probe, cell, sub, q, P.nb, hs, faces)) return 0;
            // The jaws close in one tick: what they have parted in it is not paid for twice.
            const auto [first, last] = passed.equal_range(static_cast<std::uint64_t>(cell) * GRID_SAMPLES + static_cast<std::uint64_t>(sub));
            for (auto it = first; it != last; ++it) {
                const Vec3 d = joined[it->second].middle - q;
                if (norm(d - dot(d, P.nb) * P.nb) < .75 * hs) return 0;
            }
        }
        return grid.label(cell);
    };
    auto params = [&](std::uint16_t label, double* Gc, double* H) {
        const auto& m = materials_[label];
        if (!m.edgeCuttable) return false;
        *Gc = m.toughness;
        *H = m.wedgeMPa;
        return true;
    };
    const int steps = std::max(1, static_cast<int>(std::ceil(travel / (.5 * hs))));
    std::vector<std::uint8_t> done(points.size(), 0);
    std::vector<std::pair<std::int64_t, int>> taken;
    std::map<std::uint16_t, double> paidVolume;
    const double sample = sp.x * sp.y * sp.z / GRID_SAMPLES;
    double reached = before, area = 0., work = 0., engaged = 0., least = INF, wedge = 0., load = 0.;
    bool any = false;
    for (int s = 1; s <= steps; ++s) {
        const double a0 = before + (now - before) * (s - 1) / steps, a1 = before + (now - before) * s / steps;
        const auto c0 = posed(shape, pose, a0), c1 = posed(shape, pose, a1);
        double cost = 0., stepArea = 0., paid = 0.;
        engaged = 0.;
        bool wall = false;
        for (const auto i : moving) {
            const auto rows = edge_rows(c0, {i}, P, hs, tol, rho, halfTan, material, material, params);
            // The same edge point at the next aperture (the part's motion is affine in the aperture).
            const Vec3 da = c1[i].a - c0[i].a, db = c1[i].b - c0[i].b;
            const Vec3 t = c0[i].b - c0[i].a;
            const double tt = dot(t, t);
            double travelled = 0., rowsLength = 0.;
            for (const auto& row : rows) {
                const double u = tt > 0. ? std::clamp(dot(row.x - c0[i].a, t) / tt, 0., 1.) : 0.;
                Vec3 m = da * (1. - u) + db * u;
                m = m - P.nb * dot(m, P.nb);
                const double gd = dot(row.n, m);
                if (revision >= 3. && (gd <= 0. || guarded(c0, row.x))) continue;
                any = true;
                if (row.wall) {
                    if (gd > 0.) wall = true;
                    continue;
                }
                engaged += row.length;
                least = std::min(least, row.cost);
                wedge = std::max(wedge, row.wedge);
                travelled += norm(m) * row.length;
                rowsLength += row.length;
                if (gd > 0.) {
                    stepArea += row.length * gd;
                    cost += row.cost * row.length * gd;
                    paidVolume[row.label] += row.width * row.length * gd;
                    paidArea[row.label] += row.length * gd;
                }
            }
            if (rowsLength > 0.) paid += grip * travelled / rowsLength;   // the grip times this edge's travel
        }
        if (wall || cost > paid * (1. + 1e-12)) {
            if (paid > 0.) load = std::max(load, grip);
            break;
        }
        area += stepArea;
        work += cost;
        if (paid > 0.) load = std::max(load, cost / paid * grip);
        reached = a1;
        if (split) {
            // As with the knife: the links the edges have passed. What the law charged for goes ahead of them by one layer at most.
            for (std::size_t n = 0; n < joined.size(); ++n) {
                auto& j = joined[n];
                if (j.cut) continue;
                const Vec3 m = j.middle - dot(j.middle - midway, P.nb) * P.nb;
                const auto within = [&](const Capsule& cap) {
                    const Vec3 a = cap.a - dot(cap.a - midway, P.nb) * P.nb, b = cap.b - dot(cap.b - midway, P.nb) * P.nb;
                    return point_segment(m, a, b) < cap.radius - tol;
                };
                if (revision >= 3. && guarded(c1, m)) continue;
                for (const auto i : moving) {
                    if (!within(c1[i]) || (revision >= 3. && within(from[i]))) continue;
                    j.cut = true;
                    break;
                }
                if (!j.cut) continue;
                severed.push_back(j.link);
                paidArea[grid.label(j.link.cell)] -= j.area;
                std::int64_t other;
                int there;
                passed.emplace(static_cast<std::uint64_t>(j.link.cell) * GRID_SAMPLES + static_cast<std::uint64_t>(j.link.sub), n);
                if (grid.next(j.link.cell, j.link.sub, j.link.axis, 1, &other, &there))
                    passed.emplace(static_cast<std::uint64_t>(other) * GRID_SAMPLES + static_cast<std::uint64_t>(there), n);
            }
            continue;
        }
        for (std::size_t n = 0; n < points.size(); ++n) {
            if (done[n] || !materials_[grid.label(points[n].cell)].edgeCuttable) continue;
            for (const auto i : moving)
                if (capsule_clearance(c1[i].a, c1[i].b, c1[i].radius, points[n].p, nullptr) < 0.) {
                    // Only newly swept material on the advancing side can
                    // spend this work, never a back or the shielded tip.
                    if (revision >= 3. && (guarded(c1, points[n].p) ||
                        capsule_clearance(c0[i].a, c0[i].b, c0[i].radius, points[n].p, nullptr) < 0.)) continue;
                    auto& volume = paidVolume[grid.label(points[n].cell)];
                    const double charge = sample * grid.fill(points[n].cell, points[n].sub);
                    if (volume < charge) break;
                    volume -= charge;
                    done[n] = 1;
                    cleared.insert(static_cast<std::uint64_t>(points[n].cell) * GRID_SAMPLES +
                                   static_cast<std::uint64_t>(points[n].sub));
                    taken.emplace_back(points[n].cell, points[n].sub);
                    break;
                }
        }
    }
    h.jawAperture = reached;
    if (revision == 3. && reached > now)
        world.find<Grasp>()->set_opening(world, slot, reached);
    if (split) any = fill_holes(grid, joined, paidArea, grip, hs, area, work, severed) || any;
    if (!any) return;
    h.edgeLengthMm = std::max(h.edgeLengthMm, engaged);
    h.lineLoadNPerMm = std::max(h.lineLoadNPerMm, engaged > 0. ? load / engaged : 0.);
    if (area > 0.) h.requiredNPerMm = std::max(h.requiredNPerMm, work / area);
    else if (std::isfinite(least)) h.requiredNPerMm = std::max(h.requiredNPerMm, least);
    h.areaMm2 += area;
    h.workNmm += work;
    h.wedgeMm = std::max(h.wedgeMm, wedge);
    h.areaTotalMm2 += area;
    h.workTotalNmm += work;
    if (taken.empty() && severed.empty()) {
        if (h.law.empty()) h.reason = BELOW_CUTTING_LOAD;
        return;
    }
    h.law = "sharpEdge";
    h.reason.clear();
    if (split) part(world, slot, std::move(severed));
    else book(world, slot, edits_of(std::move(taken)), CAUSE_EDGE, static_cast<int>(ToolFlag::SharpEdge));
}

// --- 2. ultrasonic fragmentation ------------------------------------------------------------------------------------
void Cutting::fragmentation(World& world, int slot, double dt) {
    const auto& grid = *world.find<MaterialGrid>();
    const auto& hand = world.hands().hand[static_cast<std::size_t>(slot)];
    auto& h = hands_[static_cast<std::size_t>(slot)];
    const auto& shape = world.tool_shape(slot);
    const auto* entry = scene_->instrument(hand.instrument);
    const double base = entry ? number(entry->numbers, "ultrasonicBaseRateMm3PerSecond", 0.) : 0.;
    bool driven = hand.active;
    for (const auto& o : world.pending().outcomes)
        if (o.slot == slot_name(slot) && o.operation == "apply" && o.status != "refused") driven = true;
    if (!hand.inserted || !shape.flatTube || !(base > 0.) || !driven) {
        h.capacityCarryMm3 = h.aspirationCarryMm3 = 0.;
        return;
    }
    const double amplitude = std::clamp(number(hand.parameters, "amplitude", number(entry->numbers, "defaultAmplitude", 0.)), 0., 1.);
    const double aspiration = std::clamp(number(hand.parameters, "aspiration", number(entry->numbers, "defaultAspiration", 0.)), 0., 1.);
    const double stroke = number(entry->numbers, "ultrasonicStrokeMm", 0.) * amplitude;
    const double draw = number(entry->numbers, "suctionDrawMm", 0.) * aspiration;
    const double aspirationRate = number(entry->numbers, "aspirationCapacityMm3PerSecond", INF);
    const auto* contact = world.find<Contact>();
    const double tol = contact ? contact->parameters().stiffToleranceMm : .05;
    const auto tube = posed(*shape.flatTube, world.tool_pose(slot));
    const Vec3 u = unit(tube.end - tube.start);
    const auto& sp = scene_->spacing();
    const double hs = std::min({sp.x, sp.y, sp.z}) / GRID_N;
    const double voxel = std::fabs(sp.x * sp.y * sp.z) / GRID_SAMPLES;   // mm^3 per sub-sample
    const double depth = std::max(stroke, stroke + draw) + .5 * hs;
    const auto points = gather(world, {{tube.end - u * tol, tube.end + u * depth}}, tube.outerRadius + hs);
    timing_.candidates += static_cast<std::int64_t>(points.size());
    struct Candidate { double z, r; std::int64_t cell; int sub; double cost; };
    std::vector<Candidate> zone;
    bool touched = false;
    for (const auto& pt : points) {
        const Vec3 w = pt.p - tube.end;
        const double z = dot(w, u);
        const double r = norm(w - u * z);
        if (z < -tol || r > tube.outerRadius) continue;
        const bool rim = r >= tube.innerRadius && z <= stroke + .5 * hs;
        const bool mouth = r < tube.innerRadius && z <= stroke + draw + .5 * hs;
        if (!rim && !mouth) continue;
        touched = true;
        const double rate = materials_[grid.label(pt.cell)].fragmentation;
        if (!(rate > 0.)) continue;
        zone.push_back({z, r, pt.cell, pt.sub, voxel / rate});
    }
    if (zone.empty()) {
        h.capacityCarryMm3 = h.aspirationCarryMm3 = 0.;
        if (h.law.empty()) h.reason = touched ? BELOW_CUTTING_LOAD : NO_TISSUE_IN_CUTTING_REGION;
        return;
    }
    std::sort(zone.begin(), zone.end(), [](const Candidate& x, const Candidate& y) {
        if (x.z != y.z) return x.z < y.z;
        if (x.r != y.r) return x.r < y.r;
        if (x.cell != y.cell) return x.cell < y.cell;
        return x.sub < y.sub;
    });
    double capacity = h.capacityCarryMm3 + base * amplitude * dt;
    double carry = h.aspirationCarryMm3 + (std::isfinite(aspirationRate) ? aspirationRate * aspiration * dt : INF);
    std::vector<std::pair<std::int64_t, int>> taken;
    std::size_t next = 0;
    for (; next < zone.size(); ++next) {
        const auto& cnd = zone[next];
        if (cnd.cost > capacity + 1e-12 || voxel > carry + 1e-12) break;
        capacity -= cnd.cost;
        carry -= voxel;
        taken.emplace_back(cnd.cell, cnd.sub);
    }
    // The remainder carries only while the zone still holds material it is saving for.
    h.capacityCarryMm3 = next < zone.size() ? std::max(0., capacity) : 0.;
    h.aspirationCarryMm3 = next < zone.size() && std::isfinite(carry) ? std::max(0., carry) : 0.;
    if (taken.empty()) return;
    h.law = "fragmentation";
    h.reason.clear();
    book(world, slot, edits_of(std::move(taken)), CAUSE_FRAGMENTATION, static_cast<int>(ToolFlag::Suction));
}

// --- 3. failure under a blunt tool ----------------------------------------------------------------------------------
void Cutting::failure(World& world) {
    auto* soft = world.find<Soft>();
    const auto* contact = world.find<Contact>();
    const auto& grid = *world.find<MaterialGrid>();
    if (!soft || !contact) return;
    const auto& sp = scene_->spacing();
    const double hs = std::min({sp.x, sp.y, sp.z}) / GRID_N;
    const double area = hs * hs;
    const auto& shape = scene_->shape();
    // What a hand's tool may clear by failure on a label with a ``bluntRevision``: a sharp edge, a dissecting tip, or
    // (revision 2) a turning burr.
    // ``bladeRevision`` 2: a blade parts tissue with its edge alone (sharp_edges). Pressure on its flanks and tension beside it
    // clear nothing; they took a band of samples on either side of a thin cut.
    std::array<bool, 2> sharp{}, dissects{}, turning{}, edgeOnly{}, section{};
    std::array<std::vector<Capsule>, 2> drivenParts;
    std::array<bool, 2> flatFlute{};
    for (int slot : {LEFT, RIGHT}) {
        const auto* entry = scene_->instrument(world.hands().hand[slot].instrument);
        for (const auto& part : world.tool_shape(slot).parts) {
            sharp[slot] |= translating_edge(part, entry);
            turning[slot] |= tool_flag(part.form) == ToolFlag::RotaryCutter;
        }
        bool driven = world.hands().hand[slot].active;
        for (const auto& o : world.pending().outcomes)
            driven |= o.slot == slot_name(slot) && o.operation == "apply" && o.status != "refused";
        turning[slot] = turning[slot] && driven;
        dissects[slot] = entry && number(entry->numbers, "bluntSeparation", 0.);
        const double blade = entry ? number(entry->numbers, "bladeRevision", 1.) : 1.;
        edgeOnly[slot] = blade >= 2. || world.tool_shape(slot).splits();
        section[slot] = blade == 3. && sharp[slot];
        if (turning[slot] && entry && number(entry->numbers, "rotaryRevision", 0.) == 3.) {
            const auto& tool = world.tool_shape(slot);
            drivenParts[slot] = posed(tool, world.tool_pose(slot), world.hands().hand[slot].aperture(tool));
            flatFlute[slot] = tool.flatTube && (number(entry->numbers, "routerShoeRevision", 1.) == 2. ||
                                                number(entry->numbers, "burrFaceRevision", 1.) == 2.);
        }
    }
    // A guard or chuck is still blunt when the spindle turns. Use the same nearest
    // solid as section pressure, and only the lateral span of a side edge.
    const auto cuttingSurface = [&](int slot, Vec3 p) {
        const auto& caps = drivenParts[slot];
        if (caps.empty()) return turning[slot];
        double best = INF;
        bool active = false;
        for (std::size_t i = 0; i < caps.size(); ++i) {
            const auto& c = caps[i];
            const auto form = world.tool_shape(slot).parts[i].form;
            const bool flat = flatFlute[slot] && tool_flag(form) == ToolFlag::RotaryCutter;
            const double gap = clearance({flat, c.a, c.b, c.radius}, p, nullptr);
            if (gap >= best) continue;
            best = gap;
            active = tool_flag(form) == ToolFlag::RotaryCutter &&
                (!flat || form != Form::FlutedBurr || dot(p-c.a,c.b-c.a) >= 0.) &&
                (form != Form::SideCutter || (dot(p-c.a,c.b-c.a) >= 0. && dot(p-c.b,c.b-c.a) <= 0.));
        }
        return active;
    };
    for (std::size_t r = 0; r < soft->region_count(); ++r) {
        const int region = static_cast<int>(r);
        const auto& report = soft->report(region);
        if (!report.solved) continue;
        // Puncture uses the area represented by the row, one sub-sample face for the legacy law.
        const auto& sources = contact->row_sources(region);
        const auto& forces = report.contactForces;
        // Pressure has a measured source. For tensile failure require unique
        // positive contact on the very same cell. A placed tool, a remote
        // strain or ambiguous contact gets the existing unassigned warning.
        const auto overload = [&](std::int64_t cell, int slot = -1) {
            const auto prior = lacerated_.find(cell);
            if (prior != lacerated_.end() && prior->second & CAUSE_OVERLOAD) return;
            book_injury(cell, CAUSE_OVERLOAD);
            if (slot == -1 && sources.size() == forces.size()) {
                for (std::size_t k=0; k<sources.size(); ++k) {
                    const auto& row = sources[k];
                    if (row.cell != cell || !(forces[k] > 0.)) continue;
                    if (row.placedId || (slot >= 0 && row.slot != slot)) return;
                    slot = row.slot;
                }
            }
            if (slot < 0) return;
            auto& out = overloads_[slot];
            ++out.count;
            out.label = grid.label(cell);
            out.instrument = world.hands().hand[slot].instrument;
        };
        std::array<std::vector<std::pair<std::int64_t, int>>, 2> punctured;
        if (forces.size() == sources.size()) {
            std::array<std::vector<ToolSolid>, 2> solids;
            for (int slot = LEFT; slot <= RIGHT; ++slot) {
                const auto& hand = world.hands().hand[static_cast<std::size_t>(slot)];
                const auto& ts = world.tool_shape(slot);
                if (hand.inserted) solids[static_cast<std::size_t>(slot)] = tool_solids(ts, world.tool_pose(slot), hand.aperture(ts));
            }
            // Revision 2: the pressure a tool puts on tissue is its force round the row over the section of the part that
            // presses there, as a puncture test states it. One row carries the first touch of a whole blade, so its own
            // force over its own sub-sample face is a number of the grid, not of the tool.
            const auto section_pressure = [&](std::size_t i) {
                const auto& src = sources[i];
                std::vector<ToolSolid> placed;
                if (src.placedId)
                    if (const auto* grasp = world.find<Grasp>())
                        for (const auto& p : grasp->placed())
                            if (src.placedId == p.id)
                                placed = tool_solids(scene_->instrument(p.instrument)->shape, p.pose, p.aperture);
                const ToolSolid* part = nullptr;
                double best = INF, force = 0.;
                for (const auto& s : src.placedId ? placed : solids[static_cast<std::size_t>(src.slot)])
                    if (const double c = clearance(s, src.world, nullptr); c < best) best = c, part = &s;
                if (!part) return 0.;
                for (std::size_t j = 0; j < sources.size(); ++j)
                    if (sources[j].slot == src.slot && sources[j].placedId == src.placedId &&
                        norm(sources[j].world - src.world) <= part->radius) force += forces[j];
                return force / (M_PI * (part->radius * part->radius - part->inner * part->inner));
            };
            // Punctures are booked only after this loop. Consecutive qualifying rows
            // on one cell and tool see the same deformed samples and tool solids.
            std::int64_t lastCell = -1;
            int lastSlot = -1;
            std::array<std::pair<Vec3, int>, GRID_SAMPLES> close;
            std::size_t count = 0;
            for (std::size_t i = 0; i < sources.size(); ++i) {
                const auto& src = sources[i];
                const auto& m = materials_[grid.label(src.cell)];
                if (!m.punctures || !(forces[i] / (src.area > 0. ? src.area : area) > m.punctureMPa)) continue;
                if (!src.placedId && edgeOnly[src.slot]) continue;
                if (revision_ >= 7 && !src.placedId && dissects[src.slot])
                    continue;  // no point puncture; bulk failure still uses tensile tear below
                if (m.overloads && (src.placedId || !(sharp[src.slot] || (m.sectionPressure && cuttingSurface(src.slot, src.world))))) {
                    // Blunt pressure injures, it does not clear.
                    const auto known = lacerated_.find(src.cell);
                    if (known != lacerated_.end() && known->second & CAUSE_OVERLOAD) continue;
                    if (!m.sectionPressure || section_pressure(i) > m.punctureMPa) overload(src.cell, src.placedId ? -2 : src.slot);
                    continue;
                }
                // The samples of the row's cell along the tool's face: within one sub-sample of the tool solids.
                if (perRowPuncture_ || lastCell != src.cell || lastSlot != src.slot) {
                    lastCell = src.cell;
                    lastSlot = src.slot;
                    count = 0;
                    const auto bits = grid.mask(src.cell);
                    if (!bits) continue;
                    std::vector<Vec3> rest;
                    rest.reserve(GRID_SAMPLES);
                    int subs[GRID_SAMPLES];
                    for (int sub = 0; sub < GRID_SAMPLES; ++sub)
                        if (bits >> sub & 1u) {
                            subs[rest.size()] = sub;
                            rest.push_back(grid.sample_centre(src.cell, sub));
                        }
                    const auto moved = soft->deformed(region, rest);
                    const auto& own = solids[static_cast<std::size_t>(src.slot)];
                    for (std::size_t n = 0; n < moved.size(); ++n) {
                        if (!drivenParts[src.slot].empty() && !cuttingSurface(src.slot, moved[n])) continue;
                        double best = INF;
                        for (const auto& s : own) best = std::min(best, clearance(s, moved[n], nullptr));
                        if (best < hs) close[count++] = {moved[n], subs[n]};
                    }
                }
                for (std::size_t n = 0; n < count; ++n)
                    if (norm(close[n].first - src.world) <= 1.5 * hs)
                        punctured[static_cast<std::size_t>(src.slot)].emplace_back(src.cell, close[n].second);
            }
        }
        for (int slot = LEFT; slot <= RIGHT; ++slot) {
            auto& list = punctured[static_cast<std::size_t>(slot)];
            if (list.empty()) continue;
            std::sort(list.begin(), list.end());
            list.erase(std::unique(list.begin(), list.end()), list.end());
            auto& h = hands_[static_cast<std::size_t>(slot)];
            if (h.law.empty()) h.law = "puncture";
            h.reason.clear();
            // Puncture is the cause. The tool flag identifies the surface that
            // caused it. Above, driven samples must pass cuttingSurface individually.
            const auto* tool = scene_->instrument(world.hands().hand[slot].instrument);
            const auto flag = !drivenParts[slot].empty() && tool && number(tool->numbers, "rotaryPunctureRevision", 1.) == 2.
                ? ToolFlag::RotaryCutter : ToolFlag::Blunt;
            book(world, slot, edits_of(std::move(list)), CAUSE_PUNCTURE, static_cast<int>(flag));
        }
        const auto& in = soft->region_input(region);
        if (std::any_of(in.labels.begin(), in.labels.end(), [&](auto label) { return materials_[label].necksTear; }))
            if (auto thin = soft->necks(region, grid, std::any_of(in.labels.begin(), in.labels.end(), [&](auto label) { return materials_[label].necksTear == 2; })); !thin.empty()) {
                unravel(world, thin);
                book(world, -1, edits_of(std::move(thin)), CAUSE_TEAR, static_cast<int>(ToolFlag::Blunt));
            }
        // Tear: elements past the region's tensile tear strain split along their plane of maximum tension.
        if (!(in.tensileTearStrain > 0.) || !(report.maxDisplacementMm > 0.)) continue;
        std::vector<std::pair<std::int64_t, int>> torn;
        const std::int64_t s = in.cellsPerElement;
        const std::int64_t Ej = (shape[1] + s - 1) / s, Ek = (shape[2] + s - 1) / s;
        const auto element = [&](std::int64_t cell) {
            const auto ijk = grid.index(cell);
            return (ijk[0] / s * Ej + ijk[1] / s) * Ek + ijk[2] / s;
        };
        // Elements a sharp or dissecting tool of a hand (revision 2: or a turning burr) rests on. Elsewhere a label with a
        // ``bluntRevision`` is cleared by tension only in a grip: a blunt or placed tool overloads it.
        std::unordered_set<std::int64_t> cleared, dissected, burred;
        // Rows are generated across a clearance band. A passive hold can strain the tissue
        // below an approaching tip before that tip exerts any force. Only a loaded row
        // then identifies indentation. Leave the separate bulk tear law unchanged.
        const auto bears = [&](std::size_t i) {
            return !materials_[grid.label(sources[i].cell)].loadedIndentation ||
                   forces.size() != sources.size() || forces[i] > 0.;
        };
        bool pressed = false;   // a blunt or placed tool is on this region
        for (std::size_t i = 0; i < sources.size(); ++i) {
            if (soft->parameters().lawRevision < 3 && !bears(i)) continue;
            const auto& src = sources[i];
            const bool spinning = !src.placedId && cuttingSurface(src.slot, src.world);
            pressed |= src.placedId || !(sharp[src.slot] || spinning ||
                                         (dissects[src.slot] && !materials_[grid.label(src.cell)].tipOverloads));
            if (src.placedId) continue;
            if (sharp[src.slot] && !edgeOnly[src.slot]) cleared.insert(element(src.cell));
            if (dissects[src.slot]) dissected.insert(element(src.cell));
            if (spinning) burred.insert(element(src.cell));
        }
        const auto* holds = world.find<Grasp>();
        const auto* attach = world.find<Attach>();
        // Separation revision 2 (attach.hpp): tension clears nothing but under an edge, a dissecting tip or a burr.
        const auto open = [&](std::int64_t cell, std::int64_t gid) {
            return cleared.count(gid) || (dissected.count(gid) && !materials_[grid.label(cell)].tipOverloads);
        };
        const auto parts = [&](std::int64_t cell, std::int64_t gid) {
            return attach && attach->separates() && !open(cell, gid) && !burred.count(gid);
        };
        const auto overloads = [&](std::int64_t cell, std::int64_t gid) {
            const auto& m = materials_[grid.label(cell)];
            return m.overloads && !open(cell, gid) && !(m.sectionPressure && burred.count(gid)) &&
                   !(holds && holds->loaded(region, gid));
        };
        if (soft->parameters().lawRevision >= 3) {
            torn = soft->tear_front(region, grid);
            torn.erase(std::remove_if(torn.begin(), torn.end(), [&](const auto& t) {
                // Revision 2 spares what a blunt tool strains, now or before. Tension with no such tool on the tissue tears it.
                const auto known = lacerated_.find(t.first);
                const bool spared = overloads(t.first, element(t.first)) &&
                    (!materials_[grid.label(t.first)].sectionPressure || pressed ||
                     (known != lacerated_.end() && known->second & CAUSE_OVERLOAD));
                if (spared) overload(t.first);
                return spared || parts(t.first, element(t.first));
            }), torn.end());
            if (!torn.empty()) {
                for (const auto& src : sources) {
                    auto& h = hands_[static_cast<std::size_t>(src.slot)];
                    if (h.law.empty()) h.law = "tear";
                }
                book(world, -1, edits_of(std::move(torn)), CAUSE_TEAR, static_cast<int>(ToolFlag::Blunt));
            }
            continue;
        }
        // Under a tool: the elements holding a cell of a contact row of this tick.
        std::vector<std::int64_t> under;
        // Revision 9 localises blunt indentation failure. Sharp contacts retain
        // the v8 element split coupled to the swept edge and its kerf ledger.
        std::unordered_set<std::int64_t> indent;
        for (std::size_t i = 0; i < sources.size(); ++i) {
            if (!bears(i)) continue;
            const auto& src = sources[i];
            // Blade 3 and a blade that splits pay fracture at the edge. Do not also indent-split a
            // whole element under it. Neck and bulk tensile failure above
            // remain independent, as do other tools on the same element.
            if (!src.placedId && (section[src.slot] || world.tool_shape(src.slot).splits())) continue;
            under.push_back(element(src.cell));
            if (revision_ >= 9 && !src.placedId && !sharp[src.slot]) indent.insert(under.back());
        }
        std::sort(under.begin(), under.end());
        under.erase(std::unique(under.begin(), under.end()), under.end());
        if (under.empty()) continue;
        // S8: only the pieces under a row are read below (``cutting-all-strains``: every piece, as before).
        const bool compact = !allStrains_ && !fullStrainViews_;
        std::vector<Soft::StrainPiece> selected;
        auto strains = soft->strains(region, allStrains_ ? nullptr : &under, compact ? &selected : nullptr);
        const auto piece_index = [&](std::size_t p) { return compact ? selected[p].index : p; };
        std::vector<Vec3> origins(strains.size());
        if (revision_ >= 6) {
            // A small indenter bends a piece. Opposite stretches can cancel in the centre
            // gradient; test the same principal engineering strain at the Hex8 quadrature
            // points, retaining the most tensile plane per piece for the one split.
            hex8::M3 edges{};
            for (int i = 0; i < 3; ++i)
                for (int j = 0; j < 3; ++j) edges[3*i+j] = scene_->affine()[4*i+j] * s;
            auto ref = hex8::make_reference(edges);
            const auto& field = soft->field(region);
            const auto pieces = compact ? std::vector<Soft::PieceView>{} : soft->pieces(region);
            const auto* grip = revision_ >= 8 ? world.find<Grasp>() : nullptr;
            // The quadrature points are the corners scaled about the centre by 1/sqrt(3).
            const int lo = static_cast<int>(.5 * GRID_N * s * (1. - 1. / std::sqrt(3.)));
            const int hi = GRID_N * s - 1 - lo;
            for (std::size_t p = 0; p < strains.size(); ++p) {
                auto& e = strains[p];
                if (!compact && !std::binary_search(under.begin(), under.end(), e.gid)) continue;
                // A distributed hold already has a tensile gauge in Grasp. Use that
                // same centre strain for damage, not a second point-indenter test.
                if (grip && grip->loaded(region, e.gid)) continue;
                const bool local = indent.count(e.gid);
                double u[24];
                const auto& nodes = compact ? selected[p].nodes : pieces[p].nodes;
                for (int i = 0; i < 8; ++i)
                    std::copy_n(field.data() + 3 * nodes[i], 3, u + 3*i);
                for (int point = 0; point < 8; ++point) {
                    // Virtual corners extend the interpolation through a cut or beyond
                    // the pia. An extrapolated maximum there cannot initiate a tear.
                    if (local && !soft->contains_sample(region, piece_index(p), point & 4 ? hi : lo,
                                                         point & 2 ? hi : lo, point & 1 ? hi : lo)) continue;
                    ref.div = ref.gauss[point];
                    const auto strain = hex8::strain(ref, hex8::rotation(ref, u), u);
                    double values[3];
                    hex8::sym_eigen(strain, values);
                    if (values[2] > e.tensile) {
                        e.tensile = values[2];
                        e.strain = strain;
                        if (local)
                            origins[p] = Vec3{ref.rest[3*point], ref.rest[3*point+1], ref.rest[3*point+2]} *
                                         (1. / std::sqrt(3.));
                    }
                }
            }
        }
        for (std::size_t p = 0; p < strains.size(); ++p) {
            const auto& e = strains[p];
            if (!(e.tensile > in.tensileTearStrain) || !std::binary_search(under.begin(), under.end(), e.gid)) continue;
            double value = 0.;
            const Vec3 n = principal(e.strain, &value);
            const std::int64_t ea = e.gid / (Ej * Ek), eb = (e.gid / Ek) % Ej, ec = e.gid % Ek;
            // The plane passes through the failure site in this piece, not through
            // the middle of a different fragment sharing the element.
            const Vec3 centre = scene_->to_ras({ea * s + .5 * (s - 1), eb * s + .5 * (s - 1),
                                                ec * s + .5 * (s - 1)}) + origins[p];
            const bool local = indent.count(e.gid);
            for (std::int64_t i = ea * s; i < std::min(shape[0], ea * s + s); ++i)
                for (std::int64_t j = eb * s; j < std::min(shape[1], eb * s + s); ++j)
                    for (std::int64_t k = ec * s; k < std::min(shape[2], ec * s + s); ++k) {
                        const auto cell = grid.cell_of(i, j, k);
                        if (!std::binary_search(in.labels.begin(), in.labels.end(), grid.label(cell)) || grid.owner(cell))
                            continue;
                        const auto bits = grid.mask(cell);
                        if (overloads(cell, e.gid)) {
                            if (bits) overload(cell);
                            continue;
                        }
                        if (parts(cell, e.gid)) continue;
                        for (int sub = 0; sub < GRID_SAMPLES; ++sub) {
                            if (!(bits >> sub & 1u) ||
                                std::fabs(dot(grid.sample_centre(cell, sub) - centre, n)) > .5 * hs + 1e-9) continue;
                            if (local && !soft->contains_sample(region, piece_index(p), (i - ea*s)*GRID_N + (sub >> 4),
                                (j - eb*s)*GRID_N + ((sub >> 2) & 3), (k - ec*s)*GRID_N + (sub & 3))) continue;
                            torn.emplace_back(cell, sub);
                        }
                    }
        }
        if (!torn.empty()) {
            std::sort(torn.begin(), torn.end());
            torn.erase(std::unique(torn.begin(), torn.end()), torn.end());
            for (auto& h : hands_)
                if (h.law.empty()) h.law = "tear";
            book(world, -1, edits_of(std::move(torn)), CAUSE_TEAR, static_cast<int>(ToolFlag::Blunt));
        }
    }
}

// --- the tick -------------------------------------------------------------------------------------------------------
void Cutting::before_hands(World&, double) {
    const double t0 = now_ms();
    timing_ = Timing();
    for (auto& h : hands_) {
        const double cumulative = h.rotary.workJ, pending = h.rotary.pendingJ;
        h.rotary = {};
        h.rotary.workJ = cumulative;
        h.rotary.pendingJ = pending;
        h.law.clear();
        h.reason.clear();
        h.removedSubSamples = h.emptiedCells = 0;
        h.removedByLabel.clear();
        h.edgeLengthMm = h.lineLoadNPerMm = h.requiredNPerMm = h.advanceMm = 0.;
        h.areaMm2 = h.workNmm = h.wedgeMm = 0.;
        h.edgeForce = Vec3{};
    }
    timing_.ms = now_ms() - t0;
}

// Whether a blade's own cut already passes this place: nothing is left to part there.
bool Cutting::parted(const MaterialGrid& grid, const EdgeProbe& probe, std::int64_t cell, int sub, Vec3 q, Vec3 flat, double hs,
                     std::array<MaterialGrid::Face, 6>& faces) {
    if (grid.cuts().empty()) return false;
    const int n = grid.cut_faces(cell, sub, faces);
    if (!n) return false;
    const auto at = probe.rest(cell, sub, q);
    for (int i = 0; i < n; ++i) {
        if (std::fabs(dot(faces[static_cast<std::size_t>(i)].normal, flat)) < .6) continue;
        Vec3 d = faces[static_cast<std::size_t>(i)].at - at;
        d = d - dot(d, flat) * flat;
        if (norm(d) < .75 * hs) return true;
    }
    return false;
}

// The links between the two sides of a blade's plane, and where each crosses it. The plane stands still in a tick: the blade
// moves and turns in it.
std::vector<Cutting::Joined> Cutting::joined_across(const MaterialGrid& grid, const std::vector<Point>& points, double hs,
                                                    Vec3 origin, Vec3 flatNormal, Vec3 e1, Vec3 e2) const {
    const Plane P{flatNormal, e1, e2};
    std::vector<Joined> joined;
    std::unordered_map<std::uint64_t, std::size_t> at;
    const auto id = [](std::int64_t cell, int sub) { return static_cast<std::uint64_t>(cell) * GRID_SAMPLES + static_cast<std::uint64_t>(sub); };
    const auto off = [&](std::size_t n) { return dot(points[n].p - origin, P.nb); };
    for (std::size_t n = 0; n < points.size(); ++n) if (std::fabs(off(n)) < 3. * hs) at.emplace(id(points[n].cell, points[n].sub), n);
    const auto& af = scene_->affine();
    std::array<Vec3, 3> edge, over;
    for (std::size_t a = 0; a < 3; ++a) edge[a] = Vec3{af[a], af[4 + a], af[8 + a]} * (1. / GRID_N);
    for (std::size_t a = 0; a < 3; ++a) {
        const auto c = cross(edge[(a + 1) % 3], edge[(a + 2) % 3]);
        over[a] = c * (1. / dot(c, edge[a]));
    }
    // The cut that is there already, in the blade's plane, and how far it now stands off that plane.
    struct Front { double u, v, off; };
    std::vector<Front> fronts;
    const auto flat = [&](Vec3 x) { const auto y = x - origin; return std::array<double, 2>{dot(y, P.e1), dot(y, P.e2)}; };
    if (!grid.cuts().empty()) for (std::size_t n = 0; n < points.size(); ++n) {
        const auto& pt = points[n];
        if (!at.count(id(pt.cell, pt.sub))) continue;
        std::array<MaterialGrid::Face, 6> faces;
        for (int i = 0, count = grid.cut_faces(pt.cell, pt.sub, faces); i < count; ++i) {
            std::int64_t other;
            int there;
            if (!(faces[i].face & 1) || std::fabs(dot(faces[i].normal, P.nb)) < .6 ||
                !grid.next(pt.cell, pt.sub, faces[i].face / 2, 1, &other, &there)) continue;
            const auto q = at.find(id(other, there));
            if (q == at.end()) continue;
            const double d = .5 * (off(n) + off(q->second));
            if (std::fabs(d) > SAME_CUT_MM) continue;
            const auto x = flat(.5 * (pt.p + points[q->second].p));
            fronts.push_back({x[0], x[1], d});
        }
    }
    // One blade leaves one cut. Tissue gives way sideways under it, so the cut that is there and the blade's plane part. The
    // next links go on from the cut's own edge and turn back to the blade's plane by at most 45 degrees.
    std::unordered_map<std::size_t, double> offs;
    const auto stands = [&](std::size_t n) {
        if (const auto it = offs.find(n); it != offs.end()) return it->second;
        const auto x = flat(points[n].p);
        double best = SAME_CUT_MM * SAME_CUT_MM, c = 0.;
        for (const auto& front : fronts) {
            const double r = (front.u - x[0]) * (front.u - x[0]) + (front.v - x[1]) * (front.v - x[1]);
            if (r < best) { best = r; c = front.off; }
        }
        const double left = std::max(0., std::fabs(c) - std::sqrt(best));
        return offs[n] = off(n) - (c < 0. ? -left : left);
    };
    std::unordered_map<std::size_t, double> sides;
    const auto side = [&](std::size_t n) {
        if (const auto it = sides.find(n); it != sides.end()) return it->second;
        const auto& pt = points[n];
        const double d = stands(n);
        const auto lip = lip_of(grid, pt.cell, pt.sub, grid.sample_centre(pt.cell, pt.sub), P.nb, d);
        return sides[n] = lip.edge ? (dot(lip.normal, P.nb) < 0. ? -1. : 1.) : d < 0. ? -1. : 1.;
    };
    for (std::size_t n = 0; n < points.size(); ++n) {
        const auto& pt = points[n];
        if (!at.count(id(pt.cell, pt.sub)) || !materials_[grid.label(pt.cell)].edgeCuttable) continue;
        for (int axis = 0; axis < 3; ++axis) {
            std::int64_t other;
            int there;
            if (!grid.next(pt.cell, pt.sub, axis, 1, &other, &there) || grid.severed(pt.cell, pt.sub, axis)) continue;
            const auto it = at.find(id(other, there));
            if (it == at.end() || !materials_[grid.label(other)].edgeCuttable || side(n) == side(it->second)) continue;
            // The plane as the tissue at rest sees it: the offset from it, along the three lattice axes.
            Vec3 normal;
            for (int a = 0; a < 3; ++a) {
                double slope = dot(edge[static_cast<std::size_t>(a)], P.nb);
                for (int sign : {1, -1}) {
                    std::int64_t c;
                    int s;
                    if (!grid.next(pt.cell, pt.sub, a, sign, &c, &s)) continue;
                    const auto q = at.find(id(c, s));
                    if (q == at.end() || grid.severed(sign > 0 ? pt.cell : c, sign > 0 ? pt.sub : s, a)) continue;
                    slope = sign * (off(q->second) - off(n));
                    break;
                }
                normal = normal + slope * over[static_cast<std::size_t>(a)];
            }
            const double length = norm(normal), up = side(it->second);
            normal = length > 1e-9 ? normal * (up / length) : P.nb * up;
            const double a = stands(n), b = stands(it->second);
            const double where = a * b < 0. ? std::clamp(a / (a - b), .02, .98) : .5;
            Joined j;
            j.link = {pt.cell, pt.sub, axis, static_cast<std::uint8_t>(std::lround(255. * where)),
                      {static_cast<std::int8_t>(std::lround(127. * normal.x)), static_cast<std::int8_t>(std::lround(127. * normal.y)),
                       static_cast<std::int8_t>(std::lround(127. * normal.z))}};
            j.middle = pt.p + where * (points[it->second].p - pt.p);
            // The links through a surface share it out by the axes of the lattice (the squares of a normal's parts sum to one).
            j.area = hs * hs * std::fabs(dot(normal, edge[static_cast<std::size_t>(axis)])) / norm(edge[static_cast<std::size_t>(axis)]);
            joined.push_back(j);
        }
    }
    // The blade shivers from tick to tick, and a sample at its plane can change sides once the edge has gone by: a link or two
    // stays whole in the middle of the cut. Such a hole, closed in by the cut, the air or what no edge cuts, is the blade's too.
    std::map<std::pair<std::uint64_t, int>, std::size_t> index;
    for (std::size_t n = 0; n < joined.size(); ++n) index.emplace(std::pair{id(joined[n].link.cell, joined[n].link.sub), joined[n].link.axis}, n);
    struct Sample { std::int64_t cell; int sub; };
    const auto blocked = [&](const Sample& q) {
        return !grid.label(q.cell) || !(grid.mask(q.cell) >> q.sub & 1u) || grid.owner(q.cell) || !materials_[grid.label(q.cell)].edgeCuttable;
    };
    std::vector<std::uint8_t> open(grid.cuts().empty() ? 0 : joined.size(), 0);
    for (std::size_t n = 0; n < open.size(); ++n) {
        if (open[n] || joined[n].hole) continue;
        std::vector<std::size_t> found{n};
        bool closed = true;
        for (std::size_t m = 0; m < found.size() && closed; ++m) {
            const auto l = joined[found[m]].link;
            const Sample p{l.cell, l.sub};
            Sample q;
            grid.next(p.cell, p.sub, l.axis, 1, &q.cell, &q.sub);
            for (int axis = 0; axis < 3 && closed; ++axis) for (int sign : {1, -1}) {
                Sample pp, qq;
                if (axis == l.axis || !closed || !grid.next(p.cell, p.sub, axis, sign, &pp.cell, &pp.sub) ||
                    !grid.next(q.cell, q.sub, axis, sign, &qq.cell, &qq.sub) || blocked(pp) || blocked(qq)) continue;
                // The cut goes on through one of the three other links round this edge.
                const auto& pl = sign > 0 ? p : pp;
                const auto& ql = sign > 0 ? q : qq;
                if (grid.severed(pl.cell, pl.sub, axis) || grid.severed(ql.cell, ql.sub, axis) || grid.severed(pp.cell, pp.sub, l.axis)) continue;
                bool any = false;
                for (const auto& [at, a] : {std::pair{pl, axis}, std::pair{ql, axis}, std::pair{pp, l.axis}}) {
                    const auto it = index.find({id(at.cell, at.sub), a});
                    if (it == index.end()) continue;
                    any = true;
                    if (open[it->second]) closed = false;
                    else if (std::find(found.begin(), found.end(), it->second) == found.end()) found.push_back(it->second);
                }
                if (!any || found.size() > HOLE_LINKS) closed = false;
            }
        }
        // A sample that stood on the wrong side is closed in as well, by its own links. It is no hole: without them it hangs on nothing.
        const auto loose = [&](Sample from) {
            std::vector<Sample> reached{from};
            for (std::size_t m = 0; m < reached.size(); ++m) for (int axis = 0; axis < 3; ++axis) for (int sign : {1, -1}) {
                const auto at = reached[m];
                Sample to;
                if (!grid.next(at.cell, at.sub, axis, sign, &to.cell, &to.sub) || blocked(to)) continue;
                const auto& low = sign > 0 ? at : to;
                if (grid.severed(low.cell, low.sub, axis)) continue;
                if (const auto it = index.find({id(low.cell, low.sub), axis}); it != index.end() &&
                    std::find(found.begin(), found.end(), it->second) != found.end()) continue;
                if (std::any_of(reached.begin(), reached.end(), [&](const auto& r) { return r.cell == to.cell && r.sub == to.sub; })) continue;
                reached.push_back(to);
                if (reached.size() > LOOSE_SAMPLES) return false;
            }
            return true;
        };
        for (std::size_t m = 0; m < found.size() && closed; ++m) {
            const auto l = joined[found[m]].link;
            Sample q;
            grid.next(l.cell, l.sub, l.axis, 1, &q.cell, &q.sub);
            closed = !loose({l.cell, l.sub}) && !loose(q);
        }
        for (const auto m : found) {
            if (closed) joined[m].hole = true;
            else open[m] = 1;
        }
    }
    return joined;
}

// Each is paid for out of the area the law has charged, or else like any other link out of the load the hand has to spare.
bool Cutting::fill_holes(const MaterialGrid& grid, std::vector<Joined>& joined, std::map<std::uint16_t, double>& paid, double spare,
                         double hs, double& area, double& work, std::vector<CutLink>& severed) const {
    bool any = false;
    for (auto& j : joined) {
        if (j.cut || !j.hole) continue;
        const auto label = grid.label(j.link.cell);
        if (auto& left = paid[label]; left >= j.area) left -= j.area;
        else {
            const double Gc = materials_[label].toughness;
            if (!(Gc * hs <= spare)) continue;
            spare -= Gc * hs;
            area += j.area;
            work += Gc * j.area;
        }
        j.cut = any = true;
        severed.push_back(j.link);
    }
    return any;
}

void Cutting::edges(World& world) {
    const double t0 = now_ms();
    if (!world.find<MaterialGrid>()) return;
    for (int slot = LEFT; slot <= RIGHT; ++slot) {
        auto& hand = world.hands().hand[slot];
        const auto requested = hand.pose();
        const auto* rigid = world.find<Rigid>();
        const auto* entry = hand.inserted ? scene_->instrument(hand.instrument) : nullptr;
        if (rigid && !rigid->bodies().empty() && entry &&
            (number(entry->numbers,"bluntSeparation",0.) || number(entry->numbers,"rotaryRevision",0.) ||
             std::any_of(entry->shape.parts.begin(),entry->shape.parts.end(),
                         [entry](const auto& p){return translating_edge(p, entry);}))) {
            const auto admitted = rigid->edge_limit(slot,requested);
            hand.position = admitted.position;
            hand.quaternion = admitted.quaternion;
        }
        sharp_edges(world, slot);
        // Resolve the closing stroke at the last admitted pose, before
        // building contact solids. Unpaid closure cannot squeeze through
        // intact material or leave the shown jaws ahead of the cut.
        if (entry && number(entry->numbers, "biteRevision", 0.) == 1.) jaw_bite(world, slot, *entry);
        else if (guarded_scissors(entry)) closing_jaws(world, slot);
        if (!scrape(world, slot) && revision_ >= 7) blunt_edges(world, slot);
        rotary(world, slot);
        hand.position = requested.position;
        hand.quaternion = requested.quaternion;
    }
    timing_.edgeMs += now_ms() - t0;
    timing_.ms += now_ms() - t0;
}

void Cutting::after_families(World& world, double dt) {
    const double t0 = now_ms();
    if (!world.find<MaterialGrid>()) return;
    double t = now_ms();
    for (int slot = LEFT; slot <= RIGHT; ++slot) {
        const auto& hand = world.hands().hand[slot];
        if (!hand.inserted || !guarded_scissors(scene_->instrument(hand.instrument))) closing_jaws(world, slot);
    }
    timing_.edgeMs += now_ms() - t;
    t = now_ms();
    for (int slot = LEFT; slot <= RIGHT; ++slot) fragmentation(world, slot, dt);
    timing_.fragmentationMs = now_ms() - t;
    t = now_ms();
    failure(world);
    bridges(world);
    const double heatStart = now_ms();
    thermal_.advance(world, *scene_, dt);
    const double finished = now_ms();
    timing_.heatMs = finished - heatStart;
    timing_.failureMs = finished - t;
    // A tool with a law that removed nothing says why: nothing in its reach, or a load below what the material needs.
    const auto* contact = world.find<Contact>();
    for (int slot = LEFT; slot <= RIGHT; ++slot) {
        auto& h = hands_[static_cast<std::size_t>(slot)];
        if (!h.law.empty() || !h.reason.empty()) continue;
        const auto& hand = world.hands().hand[static_cast<std::size_t>(slot)];
        if (!hand.inserted) continue;
        const auto& shape = world.tool_shape(slot);
        const auto* entry = scene_->instrument(hand.instrument);
        bool law = shape.flatTube && entry && number(entry->numbers, "ultrasonicBaseRateMm3PerSecond", 0.) > 0.;
        for (const auto& part : shape.parts) law |= translating_edge(part, entry);
        if (law) h.reason = contact && contact->hand(slot).contact ? BELOW_CUTTING_LOAD : NO_TISSUE_IN_CUTTING_REGION;
        else if (revision_ >= 7 && entry && number(entry->numbers, "bluntSeparation", 0.))
            h.reason = "NO_INTERFACE_SWEPT";
    }
    // The hand's outcome of this tick carries what it removed.
    auto& outcomes = world.pending().outcomes;
    for (int slot = LEFT; slot <= RIGHT; ++slot) {
        const auto& h = hands_[static_cast<std::size_t>(slot)];
        for (auto it = outcomes.rbegin(); it != outcomes.rend(); ++it) {
            if (it->slot != slot_name(slot)) continue;
            if (it->status == "refused") break;
            it->removedSubSamples = h.removedSubSamples;
            it->removedByLabel = h.removedByLabel;
            it->removedCells = h.emptiedCells;
            if (it->effect.empty()) it->effect = h.law;
            if (!h.reason.empty()) it->effectReason = h.reason;
            const auto& hand = world.hands().hand[slot];
            const auto* entry = scene_->instrument(hand.instrument);
            if (hand.inserted && it->operation == "apply" && entry && contact) {
                // Only annotate the transient outcome. A stationary apply has no
                // cutting report for an idle spindle, closed jaws or a paddle.
                if (!h.removedSubSamples && it->effect.empty() && it->effectReason.empty()) {
                    const bool touching = contact->hand(slot).contact;
                    if (number(entry->numbers, "rotaryRevision", 0.))
                        it->effectReason = !it->movedMm && !h.rotary.feed ? "NO_CUTTER_FEED" : NO_TISSUE_IN_CUTTING_REGION;
                    else if (entry->effect == "retract")
                        it->effectReason = touching ? "NO_RETRACTION_MOVEMENT" : "NO_TISSUE_WITHIN_REACH";
                }
                if (!h.removedSubSamples && it->effect.empty() &&
                    (number(entry->numbers, "routerShoeRevision", 1.) == 2. ||
                     number(entry->numbers, "burrFaceRevision", 1.) == 2. ||
                     (!entry->shape.flatTube && number(entry->numbers, "rotaryContactRevision", 1.) == 2.))) {
                    if (const auto* note = rotary_contact_note(world.tool_shape(slot), contact->hand(slot)))
                        it->effectReason = note;
                }
                double radius = number(entry->numbers, "readoutRadiusMm", 0.);
                if (radius <= 0.) break;
                auto& sample = it->sample.emplace();
                sample.instrument = hand.instrument;
                sample.parameters = hand.parameters;
                sample.tip = world.tool_pose(slot).position;
                sample.classes = contact->hand(slot).classes;
                sample.contact = contact->hand(slot).contact;
                const auto sp = scene_->spacing();
                if (!number(entry->numbers, "mappingReadout", 0.))
                    radius += .5 * std::max({sp.x, sp.y, sp.z});
                else
                    sample.removed = world.find<MaterialGrid>()->emptied();
                if (sample.classes) {
                    radius += .5 * norm(Vec3{sp.x, sp.y, sp.z}) / GRID_N;
                    for (const auto& point : gather(world, {{sample.tip, sample.tip}}, radius))
                        if (norm(point.p - sample.tip) <= radius &&
                            (sample.cells.empty() || sample.cells.back() != point.cell))
                            sample.cells.push_back(point.cell);
                }
            }
            break;
        }
    }
    timing_.ms += now_ms() - t0;
}

}  // namespace resectionlab::physics
