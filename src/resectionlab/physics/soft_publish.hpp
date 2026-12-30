// Publication rows of the soft family.
// Part of soft.cpp, not a standalone header: soft.cpp includes it once, at namespace scope, so the family still compiles as one
// unit with the same code and inlining.

// --------------------------------------------------------------------------------------------------- publication

namespace {

// Each region already visits its source keys in ascending order. Merge the
// contiguous runs stably so the last nonzero row of a shared vertex wins.
template<class Row>
class SoftPublicationRows {
public:
    SoftPublicationRows(bool use_map, std::size_t previous_size, bool unchanged = false)
        : use_map_(use_map), unchanged_(unchanged) {
        if (!use_map_ && !unchanged_) rows_.reserve(previous_size);
    }

    bool unchanged() const { return unchanged_; }

    void add(std::int64_t key, const Row& row) {
        if (use_map_) map_[key] = row;
        else rows_.emplace_back(key, row);
    }

    void finish_region() {
        if (merged_ && merged_ < rows_.size() && rows_[merged_ - 1].first > rows_[merged_].first) {
            std::inplace_merge(rows_.begin(), rows_.begin() + merged_, rows_.end(),
                               [](const auto& a, const auto& b) { return a.first < b.first; });
        }
        merged_ = rows_.size();
    }

    template<class Visit>
    void visit(Visit visit) const {
        if (use_map_) {
            for (const auto& [key, row] : map_) visit(key, row);
        } else {
            for (std::size_t i = 0; i < rows_.size(); ++i) {
                const auto& [key, row] = rows_[i];
                if (i + 1 == rows_.size() || key != rows_[i + 1].first) visit(key, row);
            }
        }
    }

private:
    bool use_map_, unchanged_;
    std::size_t merged_ = 0;
    std::vector<std::pair<std::int64_t, Row>> rows_;
    std::map<std::int64_t, Row> map_;
};

}  // namespace

void Soft::publish(World&, Publication& out, std::uint64_t revision, bool full) {
    const auto* soft = scene_->soft();
    if (impl_->regions.empty()) return;
    const auto& inv = scene_->inverse();
    auto& previous = impl_->regions.front();
    // Skip just these two delta fields if their exact inputs have not
    // changed since the last publication. Changed regions must still be
    // merged with every other region (a shared vertex can change owner).
    const bool reuse = !impl_->publicationMap && !impl_->reprojectFields;
    const bool same = reuse && !full && std::all_of(impl_->regions.begin(), impl_->regions.end(), [](const auto& R) {
        return R.embValid && R.publishedBasis && R.publishedField.size() == R.u.size() &&
               (R.u.empty() || std::memcmp(R.u.data(), R.publishedField.data(), R.u.size() * sizeof(double)) == 0);
    });
    SoftPublicationRows<std::array<std::uint32_t, 4>> pial(impl_->publicationMap, previous.pubPialKeys.size(), same);
    SoftPublicationRows<std::array<double, 3>> deformation(impl_->publicationMap, previous.pubDefKeys.size(), same);
    if (!same) for (auto& R : impl_->regions) {
        impl_->embeddings(R);
        for (std::size_t i = 0; i < R.defCell.size(); ++i) {
            const Vec3 d = impl_->cached_displacement(R, R.defEmb[i]);
            if (d.x != 0. || d.y != 0. || d.z != 0.) deformation.add(R.defCell[i], {d.x, d.y, d.z});
        }
        for (std::size_t i = 0; i < R.pialIndex.size(); ++i) {
            const Vec3 d = impl_->cached_displacement(R, R.pialEmb[i]);
            const auto idx = static_cast<std::size_t>(R.pialIndex[i]);
            const float* rest = &soft->pial.ijk[3 * idx];
            const double moved[3] = {inv[0] * d.x + inv[1] * d.y + inv[2] * d.z, inv[4] * d.x + inv[5] * d.y + inv[6] * d.z,
                                     inv[8] * d.x + inv[9] * d.y + inv[10] * d.z};
            std::array<std::uint32_t, 4> row{soft->pial.vertices[idx], 0, 0, 0};
            bool changed = false;
            for (int a = 0; a < 3; ++a) {
                const float value = static_cast<float>(static_cast<double>(rest[a]) + moved[a]);
                changed |= value != rest[a];
                std::memcpy(&row[static_cast<std::size_t>(a + 1)], &value, 4);
            }
            if (changed) pial.add(soft->pial.vertices[idx], row);
        }
        pial.finish_region();
        deformation.finish_region();
        if (reuse) {
            R.publishedField = R.u;
            R.publishedBasis = true;
        }
    }
    const auto emit = [&](const char* name, RowType type, std::uint32_t width, const auto& current,
                          auto& keys_held, auto& rows_held) {
        if (current.unchanged()) return;
        std::vector<std::int64_t> keys, erased;
        std::decay_t<decltype(rows_held)> rows;
        if (full) {
            keys.reserve(keys_held.size());
            rows.reserve(rows_held.size());
            current.visit([&](std::int64_t key, const auto& row) {
                keys.push_back(key);
                rows.push_back(row);
            });
            out.replace(name, type, width, keys.data(), rows.data(), keys.size(), revision);
            keys_held = std::move(keys);
            rows_held = std::move(rows);
            return;
        }
        std::size_t h = 0;
        bool inserted = false;
        current.visit([&](std::int64_t key, const auto& row) {
            while (h < keys_held.size() && keys_held[h] < key) erased.push_back(keys_held[h++]);
            const bool known = h < keys_held.size() && keys_held[h] == key;
            if (!known || std::memcmp(&rows_held[h], &row, sizeof(row)) != 0) {
                keys.push_back(key);
                rows.push_back(row);
                if (reuse && known) rows_held[h] = row;
                inserted |= !known;
            }
            if (known) ++h;
        });
        while (h < keys_held.size()) erased.push_back(keys_held[h++]);
        if (!keys.empty()) out.upsert(name, type, width, keys.data(), rows.data(), keys.size(), revision);
        if (!erased.empty()) out.erase(name, type, width, erased.data(), erased.size(), revision);
        // When only values changed the retained rows are already current.
        if (!impl_->publicationMap && erased.empty() && (keys.empty() || (reuse && !inserted))) return;
        keys_held.clear();
        rows_held.clear();
        current.visit([&](std::int64_t key, const auto& row) {
            keys_held.push_back(key);
            rows_held.push_back(row);
        });
    };
    emit(FIELD_PIAL, RowType::U32, 4, pial, previous.pubPialKeys, previous.pubPialRows);
    emit(FIELD_DEFORMATION, RowType::F64, 3, deformation, previous.pubDefKeys, previous.pubDefRows);
}

// ------------------------------------------------------------------------------------------------------ archive
