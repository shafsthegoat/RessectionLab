// Sparse cell heat and dose live with the cutting ledger. No independent tick or copy of the material grid.
#pragma once

#include "grid.hpp"

namespace resectionlab::physics {

constexpr const char* FIELD_THERMAL = "temperatureV1";

struct HeatCell {
    double joules = 0., degreeSeconds = 0., seconds47 = 0.;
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
    void publish(const Scene& scene, Publication& out, std::uint64_t revision) const;
    void save(Writer& w) const;
    void load(Reader& r);
};

}  // namespace resectionlab::physics
