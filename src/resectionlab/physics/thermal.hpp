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
    void indexed_step(World& world, const Scene& scene, const MaterialGrid& grid, const double inv[3], double step,
                      double cap, const std::vector<std::pair<Vec3, double>>& irrigation);
    void publish(const Scene& scene, Publication& out, std::uint64_t revision) const;
    void save(Writer& w) const;
    void load(Reader& r);
    // Execution only (not state): RESECTIONLAB_REFERENCE_PATHS=cutting-map-heat sums each substep in an ordered map,
    // as before S9; the default sums the same contributions in the same order through an index, then walks the cells
    // in ascending order (S9: a warm field of tens of thousands of cells cost 10-20 ms per tick in map insertions).
    bool mapHeat = false;
    std::vector<std::pair<std::int64_t, double>> streams[7];
};

}  // namespace resectionlab::physics
