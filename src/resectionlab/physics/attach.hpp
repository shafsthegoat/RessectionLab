// What is cut free falls (phase 3, unit P3a stage 3): detection of material no longer attached to supported anatomy.
//
// BONDS. Two face-adjacent retained sub-samples of static cells (grid owner 0) are bonded when their cells belong to
// the same bond group: the soft region of their labels (``SoftRegionInput``), else their material class (bone to
// bone, vessel to vessel). Contact across groups (a bone plate on dura, a fragment on the cavity floor) is contact,
// not attachment.
//
// SUPPORT. A component (face-connected bonded sub-samples) is supported when its flood reaches the FAR FIELD: more
// than ``farSamples`` sub-samples, a sample farther than ``farMm`` from the flood's seed (the bulk of the head is
// never enclosed by a cut), or a cell on the scene's boundary (material continues beyond it). A soft component is also supported when a sample touches, across a face, a retained static
// cell of one of its region's ``tiedLabels`` (an attached layer) or when a grasp holds one of its samples (then it is
// re-examined every tick until the hold ends).
//
// DETECTION. Incremental and deterministic: after every grid edit (the journal since the last check; a restore or an
// overflowed journal falls back to every edited cell), the seeds are the retained samples of the edited cells and of
// their face neighbours. A LOCAL flood over the edited cells dilated by two cells counts the components the seeds
// fall into; a single local component cannot have been separated by the edit and ends the check. Otherwise each local
// component is flooded globally (bounded as above), in seed order. A component found free is flooded once more in the
// start's material (time zero, static cells): only if it was supported there did the edits free it; an island the
// start already had (a segmentation fleck inside another tissue, a piece the prepared start had separated) stays.
//
// A FREE component (unsupported) becomes a rigid voxel body (rigid.hpp ``make_body_from_cells``) of its cells, with
// the scene's label densities (``densityKgPerM3``), restitution 0 and friction ``friction`` (assumed-research 0.5):
// a stiff piece from rest; a soft piece at its deformed position (rest centroid plus the region's displacement
// there) carrying the region's velocity there. Its samples in cells it shares with other retained material are cleared
// (the cut's own width, booked as debris), and a free component of at most ``debrisSamples`` is cleared whole
// (debris, never a body). A label without a density cannot become a body: the component stays and is counted.
// A soft piece still bonded to supported soft material keeps its soft degrees of freedom (it hangs: a flap).
//
// STATE: the next body id, the deferred (held) seeds and the ledger of detachments (archived). The last checked grid
// revision is derived: a restored world takes its archived state as checked.
//
// PUBLICATION: ``detachedCells`` keyed by source cell (U32 rows of 1: the body id) for the cells of every body this
// family made; the bodies' poses are the rigid family's ``rigidBodies`` rows.
#pragma once

#include <cstdint>
#include <map>
#include <memory>
#include <string>
#include <unordered_map>
#include <unordered_set>
#include <vector>

#include "grid.hpp"
#include "world.hpp"

namespace resectionlab::physics {

constexpr const char* FIELD_DETACHED = "detachedCells";

struct AttachParameters {
    std::int64_t farSamples = 1 << 20;   // a flood larger than this reaches the far field (16,384 full cells)
    double farMm = 60.;                  // ... or a sample this far from its seed
    std::int64_t debrisSamples = 64;     // a free component of at most one cell's samples is debris
    double friction = .5;                // assumed-research Coulomb coefficient of a detached body on anatomy
};

struct Detachment {
    std::uint32_t body = 0;
    std::uint64_t tick = 0;
    std::int32_t group = 0;              // soft region index, or -1 - material class
    bool soft = false;
    std::int64_t samples = 0, cells = 0, debris = 0;
    double massKg = 0.;
    Vec3 velocity;                       // at detachment (mm/s)
};

struct AttachReport {
    std::int64_t seeds = 0, localComponents = 0, floods = 0, floodedSamples = 0, freed = 0, debrisSamples = 0,
                 unweighted = 0, held = 0, preexisting = 0;
    double ms = 0.;
};

class Attach final : public Family {
public:
    explicit Attach(std::shared_ptr<const Scene> scene);
    std::string name() const override { return "attach"; }
    std::uint32_t version() const override { return 1; }
    void save(Writer& w) const override;
    void load(Reader& r, std::uint32_t version) override;
    void after_families(World& world, double dt) override;
    void restored(World& world) override;
    void publish(World& world, Publication& out, std::uint64_t revision, bool full) override;

    const AttachParameters& parameters() const { return params_; }
    void set_parameters(const AttachParameters& p);
    const std::vector<Detachment>& detachments() const { return ledger_; }
    const AttachReport& report() const { return report_; }
    // Run the check now (between ticks; the tick runs it at the end of every tick).
    void check(World& world);

private:
    std::int32_t group(std::int64_t cell, const MaterialGrid& grid) const;
    std::shared_ptr<const Scene> scene_;
    AttachParameters params_;
    std::vector<std::int16_t> region_of_label_;   // label -> soft region index, -1
    std::vector<double> density_of_label_;        // label -> kg/m^3 (0: none)
    std::unordered_set<std::int64_t> startEmptied_;               // the start's material (time zero)
    std::unordered_map<std::int64_t, std::uint64_t> startMasks_;
    // state
    std::uint32_t nextId_ = 1u << 20;
    std::vector<std::int64_t> deferred_;          // cells of held free components, re-examined every tick
    std::vector<Detachment> ledger_;
    // derived
    bool checkedValid_ = false;
    std::uint64_t checked_ = 0;
    AttachReport report_;
    std::map<std::int64_t, std::uint32_t> published_;
};

}  // namespace resectionlab::physics
