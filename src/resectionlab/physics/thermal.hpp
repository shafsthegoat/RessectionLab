// Sparse cell heat and dose live with the cutting ledger. No independent tick or copy of the material grid.
//
// LIQUID COOLING (B1, opt-in per label, December 20). A label that declares ``liquidCoolingPerS`` (> 0) loses heat at that
// added first-order rate in every cell whose own retained samples or a face neighbour hold liquid of the fluid family
// (any species: irrigant, blood, CSF), in addition to the irrigating tool's 5 mm field (``irrigation`` hand parameter,
// WET). A scene without the number (every recorded scene before December 20) keeps the law it had: the wet set is not
// even built. The rate is assumed-research (the irrigating tool's WET, 2 /s); the coupling, not the number, is the change.
#pragma once

#include "grid.hpp"

#include <unordered_set>

namespace resectionlab::physics {

constexpr const char* FIELD_THERMAL = "temperatureV1";

struct HeatCell {
    double joules = 0., degreeSeconds = 0., seconds47 = 0.;
    // Derived from the grid journal. Zero means untested, bit 6 marks a live
    // centre, bits 0..5 the conducting faces in subtraction order.
    std::uint8_t stencil = 0;
};

struct Thermal {
    // Effective full-cell medium even in a partly open cell. Table and transfer caveats in the
    // P4a amendment. J/(mm³ K), mm²/s, °C and inverse seconds.
    static constexpr double CAPACITY = .002268, ALPHA = .238, AMBIENT = 37., COOL = .02, WET = 2.;
    std::map<std::int64_t, HeatCell> cells;
    double work = 0., chips = 0., outflow = 0., cooled = 0.;
    double peak = AMBIENT, peakDose = 0., peakSeconds47 = 0.;
    // Liquid cooling: per label rate (/s; empty when no label declares one) and this advance's wet cells (derived).
    std::vector<double> wetRate;
    std::unordered_set<std::int64_t> wet;
    double liquid_rate(const Scene& scene, const MaterialGrid& grid, std::int64_t cell) const;
    static double capacity(const Scene& scene);
    void pulse(std::int64_t cell, double joules);
    void deposit(const Scene& scene, const MaterialGrid& grid, std::int64_t cell, double workJ, double fraction);
    void advance(World& world, const Scene& scene, double dt);
    void indexed_step(World& world, const Scene& scene, const MaterialGrid& grid, const double inv[3], double step,
                      double cap, const std::vector<std::pair<Vec3, double>>& irrigation);
    bool packed_step(const Scene&, const MaterialGrid&, const double inv[3], double step, double cap,
                     const std::vector<std::pair<Vec3, double>>& irrigation);
    void publish(const Scene& scene, Publication& out, std::uint64_t revision) const;
    // F7 item 5. The same field as changed rows: a warm cell's row (temperature, degree-seconds, seconds at 47 C) is written again
    // only when one of its values moved since the row was last written by more than TEMPERATURE_QUANTUM_K, DOSE_QUANTUM (relative,
    // with a floor of DOSE_FLOOR degree-seconds) or SECONDS47_QUANTUM; a cell that cooled out of the field is erased. A ``full``
    // call writes every row. The rows written are the exact current values; the reader's copy lags by less than a quantum. State and
    // digest are untouched. Nothing is written for a tick on which no row moved that far.
    static constexpr double TEMPERATURE_QUANTUM_K = .05, DOSE_QUANTUM = 1. / 64., DOSE_FLOOR = .05, SECONDS47_QUANTUM = .5;
    void publish_changes(const Scene& scene, Publication& out, std::uint64_t revision, bool full);
    void save(Writer& w) const;
    void load(Reader& r);
    // Derived scratch for a compact warm field. Not saved. The map owns all dose and energy.
    struct HeatBox {
        std::array<std::int64_t, 3> lo{}, hi{};
        std::vector<double> energy;
        std::vector<HeatCell*> rows;  // map nodes stay put across inserts; discarded on restore
        std::vector<std::uint8_t> conduct, touchesLiquid;
        // Half-open z spans of the inventory and its one-face halo. A new
        // deposit or diffusion front can only enlarge them until the next fit.
        struct Span {
            int first = 0, end = 0;
            void add(int z) {
                if (!end || z < first) first = z;
                if (end <= z) end = z + 1;
            }
        };
        std::vector<Span> spans;
        void insert(std::size_t i, HeatCell* row) {
            rows[i] = row;
            if (spans.empty()) return;
            const std::size_t dz = hi[2] - lo[2] + 1, dy = hi[1] - lo[1] + 1;
            const auto line = i / dz;
            const int z = static_cast<int>(i % dz);
            // A new outer slot forces a fit before the next scatter. It
            // already belongs to the current step's receiving span.
            if (!z || i % dz + 1 == dz || line % dy == 0 || line % dy + 1 == dy ||
                line < dy || line + dy >= spans.size()) return;
            spans[line].add(z - 1);
            spans[line].add(z + 1);
            spans[line - 1].add(z);
            spans[line + 1].add(z);
            spans[line - dy].add(z);
            spans[line + dy].add(z);
        }
        std::uint64_t revision = 0;
        std::size_t covered = 0;
    } box;
    // Execution only. Select the seven-way merge with cutting-stream-heat
    // or the original ordered map reduction with cutting-map-heat.
    bool streamHeat = false;
    bool mapHeat = false;
    bool scanFaces = false;
    bool mapRows = false;
    bool fullBox = false;
    bool refitDeposits = false;
    std::uint64_t gridRevision = 0;
    // Derived publication record (not state): the rows last written, ascending by cell.
    struct PublishedHeat { std::int64_t cell; double row[3]; };
    std::vector<PublishedHeat> published, scratch;
    std::vector<std::pair<std::int64_t, double>> streams[7];
};

}  // namespace resectionlab::physics
