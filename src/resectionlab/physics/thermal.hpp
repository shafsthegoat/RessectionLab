// Sparse cell heat and dose live with the cutting ledger. No independent tick or copy of the material grid.
#pragma once

#include "grid.hpp"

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
    static double capacity(const Scene& scene);
    void pulse(std::int64_t cell, double joules);
    void deposit(const Scene& scene, const MaterialGrid& grid, std::int64_t cell, double workJ, double fraction);
    void advance(World& world, const Scene& scene, double dt);
    void indexed_step(World& world, const Scene& scene, const MaterialGrid& grid, const double inv[3], double step,
                      double cap, const std::vector<std::pair<Vec3, double>>& irrigation);
    bool packed_step(const Scene&, const MaterialGrid&, const double inv[3], double step, double cap,
                     const std::vector<std::pair<Vec3, double>>& irrigation);
    void publish(const Scene& scene, Publication& out, std::uint64_t revision) const;
    void save(Writer& w) const;
    void load(Reader& r);
    // Derived scratch for a compact warm field. Not saved. The map owns all dose and energy.
    struct HeatBox {
        std::array<std::int64_t, 3> lo{}, hi{};
        std::vector<double> energy;
        std::vector<std::uint8_t> conduct;
        std::uint64_t revision = 0;
        std::size_t covered = 0;
    } box;
    // Execution only. Select the seven-way merge with cutting-stream-heat
    // or the original ordered map reduction with cutting-map-heat.
    bool streamHeat = false;
    bool mapHeat = false;
    bool scanFaces = false;
    std::uint64_t gridRevision = 0;
    std::vector<std::pair<std::int64_t, double>> streams[7];
};

}  // namespace resectionlab::physics
