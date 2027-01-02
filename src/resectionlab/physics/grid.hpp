// The material grid: the one authoritative record of where material is (unit U1 of the resident world).
//
// Every source cell of the scene's label grid carries 4^3 = 64 sub-samples, one u64 per cell: sub-sample
// s = (a*4 + b)*4 + c for offsets a, b, c along voxel axes i, j, k is bit s, which is bit s % 32 of wire word s / 32
// (the removal field's BIT_ORDER). A set bit is material. The sub-sample centre of offset a is (a + .5)/4 - .5 voxels
// from the cell centre along its axis, mapped to RAS+ millimetres by the scene affine (the rest frame).
//
// Immutable (the scene's ``MaterialSceneInput``): the rest material. A label-0 cell is empty; a labelled cell is full
// unless it has a pia row (the pia-clipped brain surface, law pia-clipped-v1), whose rest material is its sub-samples
// with a positive pia distance byte.
//
// Mutable (archived): the cells whose material differs from rest (ordered by cell), the emptied list in the order the
// cells emptied (the legacy ``removed`` list: a cell enters when its last sub-sample goes, or was empty at time zero),
// the cleared sub-samples per label, and the owner body of a cell (0 = static anatomy). Edits only clear material.
//
// PARTED FACES (archive 4, written once there is one). Tissue can be separated without losing any. A parted face between
// two cells carries no bond, no tie and no stiffness; both cells keep their samples. Whoever joins material across cells
// stops there (the pieces and ties of soft.hpp, the floods of attach.hpp, the extraction test of grasp.cpp). It never heals.
// Faces handed to ``part`` open at the start of the next tick, for every reader at once.
// CUT LINKS (archive 5, written once there is one). The same between two neighbouring sub-samples: a blade that passed between
// them cut their link and took neither. ``severed`` gives both kinds, per axis the samples whose link towards +axis is cut. A
// cut link opens at once, as a cleared sample does.
// BEDS (same archive). Tissue stops a body where it lies at rest. The bed a piece is pulled out of is drawn along with it,
// so the piece comes free overlapping the rest place of cells it only touches. Those cells do not stop it until it is
// clear of them once (attach.cpp lays the bed, rigid.cpp ends it).
//
// Edit revision and journal (not archived): ``revision()`` rises by one per edit call and never goes back, not even
// across a restore; ``changes_since(r)`` gives the cells edited after revision r, or ``overflow`` when the bounded
// journal no longer holds them (or a restore happened since r): the reader then resamples fully.
//
// Publication (tick thread, from the journal): ``removed`` (keyed by cell, I32 width 1: the cell's position in the
// emptied list) and ``materialBoundaryV1`` (keyed by cell, U32 rows of 35 words, layout material-mask-v1 at n = 4,
// the rows of ``surgical_live_loop.MaterialWall`` for the cells of the wall band).
#pragma once

#include <array>
#include <cstdint>
#include <deque>
#include <functional>
#include <map>
#include <memory>
#include <optional>
#include <set>
#include <string>
#include <unordered_map>
#include <utility>
#include <vector>

#include "math.hpp"
#include "world.hpp"

namespace resectionlab::physics {

constexpr int GRID_N = 4;
constexpr int GRID_SAMPLES = 64;
constexpr std::uint64_t GRID_FULL = ~std::uint64_t(0);
constexpr std::uint32_t WALL_WIDTH = 35;              // label word, 2 mask words, 16 pia words, 16 uncut words
constexpr std::uint32_t WALL_FULL = 1u << 16;          // every sub-sample is material (mask words zero)
constexpr std::uint32_t WALL_NO_PIA = 1u << 17;        // pia words null (+127 bytes)
constexpr std::uint32_t WALL_NO_UNCUT = 1u << 18;      // uncut words null (+127 bytes)
constexpr std::uint32_t WALL_NULL_WORD = 0x7f7f7f7fu;
constexpr const char* FIELD_REMOVED = "removed";
constexpr const char* FIELD_WALL = "materialBoundaryV1";
// U32 x 3 per source cell a free body owns: the body's id and the sub-samples it kept (low, high word).
constexpr const char* FIELD_BODY_CELLS = "bodyCellsV1";
// What a splitting blade cut, one row per link in the order they were cut (key: that order; U32 x 3): the cell of the lower
// sample; its sub-sample | axis << 6 | where the cut crossed (0..255) << 8; the cut's unit normal at rest, three signed bytes.
constexpr const char* FIELD_CUT_LINKS = "cutLinksV1";
constexpr std::uint32_t LOOSE_BODY = 1u << 20;         // owners from here on are free bodies (attach.hpp); below, a start's flaps

// Analytic solids for queries and edits; a sub-sample is inside when its centre is (boundary included).
struct Capsule {
    Vec3 a, b;
    double radius = 0.;
};

// Orthonormal ``axes`` (rows), half extents along them; an infinite half extent gives a slab.
struct OrientedBox {
    Vec3 centre;
    std::array<Vec3, 3> axes{Vec3{1., 0., 0.}, Vec3{0., 1., 0.}, Vec3{0., 0., 1.}};
    Vec3 half;
};

enum class SolidKind : std::uint8_t { Capsule = 0, Box = 1, Cylinder = 2 };

struct Solid {
    SolidKind kind = SolidKind::Capsule;
    Capsule capsule;
    OrientedBox box;
};

struct CellBits {
    std::int64_t cell = 0;
    std::uint64_t bits = 0;
};

// Cleared sub-samples per label of one edit, ascending labels.
using LabelCounts = std::vector<std::pair<std::uint16_t, std::uint64_t>>;

// The face of ``cell`` towards +axis (0 i, 1 j, 2 k).
struct CellFace {
    std::int64_t cell = 0;
    int axis = 0;
};

using Links = std::array<std::uint64_t, 3>;   // per axis, the samples of a cell whose link to the next one along +axis is cut
constexpr Links OUTER_LINKS{0xFFFF000000000000ull, 0xF000F000F000F000ull, 0x8888888888888888ull};   // those that leave the cell
// A link a blade cut: where between the two centres it crossed (0 at the lower one) and its unit normal in the rest frame,
// pointing to the side of the upper sample. Both are quantised once, so what is archived is what is used.
struct CutLink {
    std::int64_t cell = 0;
    int sub = 0, axis = 0;
    std::uint8_t at = 128;
    std::array<std::int8_t, 3> normal{};
};
struct CellCut {
    Links links{};
    std::map<int, std::pair<std::uint8_t, std::array<std::int8_t, 3>>> where;   // by 64 * axis + sub
};

struct NearestSample {
    std::int64_t cell = -1;
    int sub = -1;
    double distanceMm = 0.;
};

struct JournalSince {
    bool overflow = false;
    std::vector<std::int64_t> cells;   // ascending, unique
};

class MaterialGrid : public Family {
public:
    static constexpr std::uint32_t VERSION = 3;
    static constexpr std::size_t DEFAULT_JOURNAL_LIMIT = 1u << 16;   // journal entries (cells) held

    explicit MaterialGrid(std::shared_ptr<const Scene> scene);

    std::string name() const override { return "materialGrid"; }
    static constexpr std::uint32_t PARTED_VERSION = 4;
    static constexpr std::uint32_t CUT_VERSION = 5;
    std::uint32_t version() const override { return !cuts_.empty() ? CUT_VERSION : parted_.empty() && parting_.empty() && beds_.empty() ? archiveVersion_ : PARTED_VERSION; }
    void save(Writer& w) const override;
    void load(Reader& r, std::uint32_t version) override;
    void restored(World&) override;
    void before_hands(World&, double) override;
    void publish(World&, Publication& out, std::uint64_t revision, bool full) override;

    // --- queries (rest frame) ---
    const Scene& source() const { return *scene_; }
    std::int64_t cell_count() const { return cells_; }
    bool valid(std::int64_t cell) const { return cell >= 0 && cell < cells_; }
    std::array<std::int64_t, 3> index(std::int64_t cell) const;
    std::int64_t cell_of(std::int64_t i, std::int64_t j, std::int64_t k) const { return (i * nj_ + j) * nk_ + k; }
    std::uint16_t label(std::int64_t cell) const { return scene_->labels()[static_cast<std::size_t>(cell)]; }
    std::uint64_t rest_mask(std::int64_t cell) const;
    // Dense time-zero material for whole-scene support queries only. Ignore
    // later edits and loose bodies, optionally excluding the exposure bed.
    std::vector<std::uint64_t> start_masks(bool excludeExposure) const;
    std::uint64_t mask(std::int64_t cell) const;
    bool occupied(std::int64_t cell, int sub) const { return (mask(cell) >> sub) & 1u; }
    double solid_fraction(std::int64_t cell) const;
    // Index into ``material_classes()`` (the scene's distinct material names, sorted), or -1 for label 0.
    int material_class(std::int64_t cell) const;
    const std::vector<std::string>& material_classes() const { return classes_; }
    // A bit per material class; ``classes_mask({"tumor"})``; ~0u is every class.
    std::uint32_t classes_mask(const std::vector<std::string>& names) const;
    Vec3 sample_centre(std::int64_t cell, int sub) const;
    // For several samples of one cell, decode its index once. Keep the
    // same voxel-space sum before transforming to RAS, including on oblique grids.
    Vec3 sample_centre_at(const std::array<std::int64_t, 3>& ijk, int sub) const {
        const Vec3& o = offsets_[sub];
        return scene_->to_ras({static_cast<double>(ijk[0]) + o.x, static_cast<double>(ijk[1]) + o.y,
                               static_cast<double>(ijk[2]) + o.z});
    }
    // Visit a retained mask in sample order. Keep offsets in voxel space until
    // the final transform, just as for a single sample. Rigid impacts already
    // walked set bits in the reference path.
    template <bool sparseReference = false, class F>
    void for_each_sample(std::int64_t cell, std::uint64_t bits, F visit, bool occupiedOnly = false) const {
        if (scanSamples_ || scene_->section(cell)) {
            if constexpr (sparseReference) {
                for (; bits; bits &= bits - 1) {
                    const int sub = __builtin_ctzll(bits);
                    if (!occupiedOnly || occupied(cell, sub)) visit(sub, sample_centre(cell, sub));
                }
            } else {
                for (int sub = 0; sub < GRID_SAMPLES; ++sub)
                    if ((bits >> sub) & 1u && (!occupiedOnly || occupied(cell, sub))) visit(sub, sample_centre(cell, sub));
            }
            return;
        }
        if (occupiedOnly) bits &= mask(cell);
        if (!bits) return;
        const auto ijk = index(cell);
        for (; bits; bits &= bits - 1) {
            const int sub = __builtin_ctzll(bits);
            visit(sub, sample_centre_at(ijk, sub));
        }
    }
    double fill(std::int64_t cell, int sub) const {
        const auto* sec = scene_->section(cell);
        return sec ? sec->clip(sub).fill : 1.;
    }
    // Rest, retained and removed mm³ from the immutable sections and live edit masks.
    std::map<std::uint16_t, std::array<double,3>> section_volumes() const;
    // The same sample of a cell whose centre stands at ``centre`` (a moved body's cell; its own turn is not followed).
    Vec3 posed_sample(std::int64_t cell, int sub, Vec3 centre) const {
        const auto at = index(cell);
        return centre + (sample_centre(cell, sub) - scene_->to_ras({double(at[0]), double(at[1]), double(at[2])}));
    }
    // Cells with material whose index lies in the inclusive box [lo, hi] (clipped to the grid), ascending.
    std::vector<std::int64_t> cells_with_material(std::array<std::int64_t, 3> lo, std::array<std::int64_t, 3> hi) const;
    // The retained sub-sample nearest ``point`` within ``radius`` (ties: lower cell, then lower sub-sample).
    std::optional<NearestSample> nearest(Vec3 point, double radius, std::uint32_t classes = ~0u) const;
    // Retained sub-samples whose centres lie inside the solid, of cells whose class is in ``classes``.
    std::vector<CellBits> samples_inside(const Solid& solid, std::uint32_t classes = ~0u) const;

    // --- edits (each call advances the revision once when it changes anything) ---
    LabelCounts clear(std::int64_t cell, std::uint64_t bits);
    LabelCounts clear_cells(const std::vector<CellBits>& edits);   // cells in any order; emptied in ascending order
    // Signed millimetres at sample centres, positive outside the removing solid.
    // A rate/force limited cut supplies the distances before mutating the grid.
    struct FrontRow { std::int64_t cell; std::array<double, GRID_SAMPLES> mm; std::uint16_t donor = 0; };
    using Front = std::vector<FrontRow>;
    LabelCounts clear_cells(const std::vector<CellBits>& edits, const Front& front);
    LabelCounts clear_cells(const std::vector<CellBits>& edits, const Solid& solid, std::uint32_t classes = ~0u);
    double uncut_quantum() const;
    Front tool_front(World& world, int slot, std::uint32_t cause, const std::vector<CellBits>& edits, bool serial) const;
    LabelCounts clear_solid(const Solid& solid, std::uint32_t classes = ~0u);
    void set_owner(std::int64_t cell, std::uint32_t body);
    std::uint32_t owner(std::int64_t cell) const;
    // Part faces inside the grid (from the next tick); returns how many were still whole. The cells on both sides are journaled then.
    std::size_t part(const std::vector<CellFace>& faces);
    // Bit a: the face of ``cell`` towards +axis a is parted.
    unsigned parted(std::int64_t cell) const {
        if (parted_.empty()) return 0;
        const auto it = parted_.find(cell);
        return it == parted_.end() ? 0u : it->second;
    }
    std::size_t parted_cells() const { return parted_.size() + parting_.size() + cuts_.size(); }   // 0: every link is whole
    // Cut links between retained samples, at once. Returns how many were still whole.
    std::size_t sever(const std::vector<CutLink>& links);
    // Join these samples again by one link that was cut, to a static neighbour that ``holds`` accepts: by one, for they may
    // touch both sides of the cut. False if there is none.
    // ``apart``: how far two samples stand from each other now. The nearest neighbour takes it, never a lip that has been turned away.
    bool mend(const std::map<std::int64_t, std::uint64_t>& bits, const std::function<bool(std::int64_t)>& holds,
              const std::function<double(std::int64_t, int, std::int64_t, int)>& apart);
    const std::map<std::int64_t, CellCut>& cuts() const { return cuts_; }
    Vec3 crossing(std::int64_t cell, int sub, int axis, std::uint8_t at) const;   // rest frame
    // The blade cuts on the six links of a sample: the unit normal toward the sample and where the cut crossed, both at rest.
    struct Face {
        int face = 0;   // 2 * axis + (1: towards +axis)
        Vec3 normal, at;
    };
    int cut_faces(std::int64_t cell, int sub, std::array<Face, 6>& out) const;
    // The sample next to this one along +-axis: false outside the grid.
    bool next(std::int64_t cell, int sub, int axis, int sign, std::int64_t* other, int* there) const {
        const int stride = axis == 0 ? 16 : axis == 1 ? 4 : 1, at = sub / stride % 4;
        *other = cell;
        *there = sub + sign * stride;
        if (sign > 0 ? at < 3 : at > 0) return true;
        auto i = index(cell);
        i[static_cast<std::size_t>(axis)] += sign;
        if (i[static_cast<std::size_t>(axis)] < 0 || i[static_cast<std::size_t>(axis)] >= scene_->shape()[static_cast<std::size_t>(axis)]) return false;
        *other = cell_of(i[0], i[1], i[2]);
        *there = sub - sign * 3 * stride;
        return true;
    }
    Links cut(std::int64_t cell) const {   // by a blade only
        if (cuts_.empty()) return {};
        const auto it = cuts_.find(cell);
        return it == cuts_.end() ? Links{} : it->second.links;
    }
    Links severed(std::int64_t cell) const {
        auto out = cut(cell);
        if (const auto axes = parted(cell)) for (int a = 0; a < 3; ++a) if (axes >> a & 1u) out[a] |= OUTER_LINKS[a];
        return out;
    }
    bool severed(std::int64_t cell, int sub, int axis) const { return parted_cells() && severed(cell)[axis] >> sub & 1u; }
    std::size_t beds() const { return beds_.size(); }
    // The cells (ascending) that do not stop a body yet; none once it has left them. Null without a bed.
    void lay(std::uint32_t body, std::vector<std::int64_t> cells);
    const std::vector<std::int64_t>* bed(std::uint32_t body) const {
        const auto it = beds_.find(body);
        return it == beds_.end() ? nullptr : &it->second;
    }

    // --- ledgers ---
    const std::vector<std::int64_t>& emptied() const { return emptied_; }
    bool is_emptied(std::int64_t cell) const { return emptied_at_.count(cell) != 0; }
    const std::vector<std::uint64_t>& removed_by_label() const { return removed_by_label_; }   // index = label
    std::uint64_t removed_sub_samples() const;
    // Cells whose material differs from rest, ascending, with their current masks.
    std::vector<CellBits> edited() const;

    // --- journal ---
    std::uint64_t revision() const { return revision_; }
    JournalSince changes_since(std::uint64_t revision) const;
    void set_journal_limit(std::size_t entries);

    // --- wall (material-mask-v1, n = 4) ---
    // The wall band, ascending: labelled cells within ``bandMm`` (box distance) of a cell that is edited or emptied.
    std::vector<std::int64_t> band() const;
    // Negative companion keys identify a distance extension for a different label.
    std::vector<std::int64_t> wall_keys() const;
    // ``count`` rows of WALL_WIDTH words for ``cells`` into ``out``.
    void wall_rows(const std::int64_t* cells, std::size_t count, std::uint32_t* out) const;
    const MaterialSceneInput& input() const { return *material_; }

private:
    template <class Shape>
    std::vector<CellBits> inside(const Shape& shape, std::uint32_t classes) const;
    template <class Shape>
    Front distances(const Shape& shape, std::uint32_t classes, const std::vector<CellBits>& edits) const;
    using Gap = std::pair<std::int64_t, std::uint16_t>;  // target cell, removed label
    std::vector<Gap> gap_cells(const std::vector<CellBits>& edits) const;
    std::array<std::int64_t, 6> index_box(Vec3 lo, Vec3 hi) const;   // inclusive cell index box of a RAS box
    // A free body carries its material with it: what is drawn at rest there is the hole, as contact, fluid and heat have it.
    bool loose(std::int64_t cell) const { return !owners_.empty() && owner(cell) >= LOOSE_BODY; }
    bool edit_site(std::int64_t cell) const { return edits_.count(cell) || emptied_at_.count(cell) || loose(cell); }
    void touch(std::int64_t cell);   // journal one changed cell at the current revision
    void begin_edit() { ++revision_; }
    void reset_derived();
    LabelCounts apply(std::vector<CellBits> edits);
    void band_add_site(std::int64_t cell, std::vector<std::int64_t>* added);
    void publish_full(Publication& out, std::uint64_t revision);
    void open_over_bodies(const std::vector<std::int64_t>& cells, std::vector<std::int64_t>& changed);
    void publish_body_cells(Publication& out, std::uint64_t revision, const std::vector<std::int64_t>* changed);

    std::shared_ptr<const Scene> scene_;
    const MaterialSceneInput* material_;
    std::int64_t cells_ = 0, ni_ = 0, nj_ = 0, nk_ = 0;
    // Rank in two 64-bit sets gives the exact index in the sorted pia table.
    // Per 4096 cells store one page, plus one word per group containing pia.
    // The edit and owner bits are conservative filters for the mutable maps.
    struct MaskPage {
        std::uint64_t pia = 0, edits = 0, owners = 0;
        std::size_t first = 0;
    };
    struct PiaWord {
        std::uint64_t bits;
        std::size_t first;
    };
    bool scanSamples_ = false, fullStrainViews_ = false;
    std::vector<MaskPage> maskPages_;
    std::vector<PiaWord> piaWords_;
    static std::uint64_t group_bit(std::int64_t cell) { return std::uint64_t(1) << ((cell >> 6) & 63); }
    std::size_t pia_index(std::int64_t cell) const;
    void index_changes();
    std::vector<std::uint64_t> rest_;                 // rest masks parallel to material_->piaCells
    std::vector<std::string> classes_;
    std::vector<std::int16_t> class_of_label_;        // index = label
    std::vector<std::array<std::int64_t, 3>> stencil_;   // band offsets
    std::array<Vec3, GRID_SAMPLES> offsets_{};        // sub-sample offsets in voxel units
    double cell_reach_ = 0.;                          // RAS distance from a cell centre to its farthest sample

    // state
    std::uint32_t archiveVersion_ = VERSION;  // continue restored worlds in their original wall format
    std::unordered_map<std::int64_t, std::uint64_t> edits_;   // cells whose mask differs from rest
    using Uncut = std::array<std::int8_t, GRID_SAMPLES>;
    std::map<std::int64_t, Uncut> fronts_;   // canonical order for archive
    // Negative key = -1 - cell - slot * cells_. Slots separate overlapping cuts of different tissues.
    std::map<std::int64_t, std::pair<std::uint16_t, Uncut>> gaps_;
    std::vector<std::int64_t> emptied_;
    std::unordered_map<std::int64_t, std::uint32_t> emptied_at_;   // derived: position in emptied_
    std::vector<std::uint64_t> removed_by_label_;
    std::unordered_map<std::int64_t, std::uint32_t> owners_;
    std::map<std::int64_t, std::uint8_t> parted_, parting_;   // parting: from the next tick
    std::map<std::int64_t, CellCut> cuts_;
    std::vector<CutLink> cut_order_;   // as they were cut; after a load by cell. Publication only
    std::size_t published_cuts_ = 0;
    bool mended_ = false;              // since the last publication
    void publish_cuts(Publication& out, std::uint64_t revision, std::size_t from);
    std::map<std::uint32_t, std::vector<std::int64_t>> beds_;

    // journal (not state)
    std::uint64_t revision_ = 0, floor_ = 0;
    std::deque<std::pair<std::uint64_t, std::int64_t>> journal_;
    std::size_t journal_limit_ = DEFAULT_JOURNAL_LIMIT;

    // publication (not state): the band as published and what the reader has seen
    // Distance-only edits dirty the wall, never mechanics or contact.
    std::vector<std::int64_t> front_dirty_;
    bool published_ = false;
    std::uint64_t published_revision_ = 0;
    std::size_t published_emptied_ = 0;
    std::vector<std::uint8_t> site_, in_band_;        // dense flags per cell
    std::vector<std::int64_t> band_;                  // ascending
    std::set<std::int64_t> published_loose_;          // cells of free bodies the reader holds
    std::map<std::int64_t, std::pair<std::uint16_t, Uncut>> loose_gaps_;   // as gaps_, over free bodies; kept until a restore
};

}  // namespace resectionlab::physics
