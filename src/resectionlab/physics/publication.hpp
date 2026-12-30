// Field publication of the native world: typed keyed rows that accumulate until a reader takes them.
//
// A family writes what changed on a tick into the tick thread's own ``Publication`` (no lock): ``upsert`` rows by
// ascending key, ``erase`` keys, or ``replace`` a whole field. At the end of the tick the runner merges that staging
// store into the shared pending store under a mutex held only for the merge, and a reader swaps the pending store
// out under the same mutex (``take``). The tick never waits for a reader to encode or send anything, and a reader
// that lags finds one coalesced delta per field (the newest row of every key), never a queue that grows with time.
//
// Rows are fixed-width arrays of one element type. The Python binding hands them to the existing stream encoder
// (surgical_state_stream field records: FULL or KEYED upserts and deletions), which is I/O outside the tick.
#pragma once

#include <algorithm>
#include <cstdint>
#include <cstdlib>
#include <cstring>
#include <iterator>
#include <map>
#include <stdexcept>
#include <string>
#include <utility>
#include <vector>

namespace resectionlab::physics {

enum class RowType : std::uint8_t { U32 = 0, I32 = 1, F32 = 2, F64 = 3 };

inline std::size_t row_type_size(RowType type) { return type == RowType::F64 ? 8 : 4; }

// One field's accumulated change. ``keys`` ascend and are unique; ``rows`` holds keys.size() * width elements of
// ``type`` in key order; ``deleted`` ascends, is unique and is disjoint from ``keys``. ``full`` means the rows are
// the whole field (every earlier row of a reader is dropped first).
struct FieldDelta {
    std::string name;
    RowType type = RowType::U32;
    std::uint32_t width = 0;
    bool full = false;
    std::uint64_t revision = 0;   // the tick revision of the newest contribution
    std::vector<std::int64_t> keys;
    std::vector<std::uint8_t> rows;
    std::vector<std::int64_t> deleted;

    std::size_t row_bytes() const { return static_cast<std::size_t>(width) * row_type_size(type); }
    bool empty() const { return !full && keys.empty() && deleted.empty(); }
};

class Publication {
public:
    // Upsert ``count`` rows; ``keys`` must ascend strictly. ``rows`` is count * width elements of ``type``.
    void upsert(const std::string& name, RowType type, std::uint32_t width, const std::int64_t* keys,
                const void* rows, std::size_t count, std::uint64_t revision) {
        if (!count) return;
        FieldDelta incoming = make(name, type, width, revision);
        incoming.keys.assign(keys, keys + count);
        incoming.rows.resize(count * incoming.row_bytes());
        std::memcpy(incoming.rows.data(), rows, incoming.rows.size());
        check_sorted(incoming.keys);
        merge_field(std::move(incoming));
    }

    // Delete ``count`` keys (ascending, unique).
    void erase(const std::string& name, RowType type, std::uint32_t width, const std::int64_t* keys,
               std::size_t count, std::uint64_t revision) {
        if (!count) return;
        FieldDelta incoming = make(name, type, width, revision);
        incoming.deleted.assign(keys, keys + count);
        check_sorted(incoming.deleted);
        merge_field(std::move(incoming));
    }

    // Replace the whole field with these rows (``count`` may be zero: the field is then empty).
    void replace(const std::string& name, RowType type, std::uint32_t width, const std::int64_t* keys,
                 const void* rows, std::size_t count, std::uint64_t revision) {
        FieldDelta incoming = make(name, type, width, revision);
        incoming.full = true;
        incoming.keys.assign(keys, keys + count);
        incoming.rows.resize(count * incoming.row_bytes());
        if (count) std::memcpy(incoming.rows.data(), rows, incoming.rows.size());
        check_sorted(incoming.keys);
        merge_field(std::move(incoming));
    }

    // Fold ``newer`` (later in time) into this store and leave it empty.
    void merge(Publication& newer) {
        // A reader took the previous tick. Transfer the ordered store intact
        // while holding the runner's field lock.
        if (!copyRows_ && fields_.empty()) {
            fields_.swap(newer.fields_);
            return;
        }
        for (auto& entry : newer.fields_) merge_field(std::move(entry.second));
        newer.fields_.clear();
    }

    // Everything accumulated, in field-name order; the store is empty afterwards.
    std::vector<FieldDelta> take() {
        std::vector<FieldDelta> out;
        out.reserve(fields_.size());
        for (auto& entry : fields_)
            if (!entry.second.empty()) out.push_back(std::move(entry.second));
        fields_.clear();
        return out;
    }

    bool empty() const {
        for (const auto& entry : fields_)
            if (!entry.second.empty()) return false;
        return true;
    }

    // A geometry dependency is conservative. Only these two fields are
    // known to change appearance alone. An unrecognised field must block.
    bool affects_geometry() const {
        for (const auto& [name, delta] : fields_)
            if (!delta.empty() && name != "temperatureV1" && name != "coagulationV1") return true;
        return false;
    }

    void clear() { fields_.clear(); }

private:
    static FieldDelta make(const std::string& name, RowType type, std::uint32_t width, std::uint64_t revision) {
        if (!width) throw std::invalid_argument("PUBLICATION_INVALID: zero row width");
        FieldDelta delta;
        delta.name = name;
        delta.type = type;
        delta.width = width;
        delta.revision = revision;
        return delta;
    }

    static void check_sorted(const std::vector<std::int64_t>& keys) {
        for (std::size_t i = 1; i < keys.size(); ++i)
            if (keys[i - 1] >= keys[i]) throw std::invalid_argument("PUBLICATION_INVALID: keys must ascend");
    }

    static bool disjoint(const std::vector<std::int64_t>& keys, const std::vector<std::int64_t>& erased) {
        auto next = keys.begin();
        for (auto key : erased) {
            while (next != keys.end() && *next < key) ++next;
            if (next == keys.end()) break;
            if (*next == key) return false;
        }
        return true;
    }

    void merge_field(FieldDelta&& incoming) {
        auto found = fields_.find(incoming.name);
        if (found == fields_.end() || found->second.empty() || incoming.full) {
            if (found != fields_.end() && (found->second.type != incoming.type || found->second.width != incoming.width))
                throw std::invalid_argument("PUBLICATION_INVALID: field layout changed: " + incoming.name);
            // A full replacement drops everything before it; so does the first contribution after a take.
            fields_[incoming.name] = std::move(incoming);
            return;
        }
        FieldDelta& held = found->second;
        if (held.type != incoming.type || held.width != incoming.width)
            throw std::invalid_argument("PUBLICATION_INVALID: field layout changed: " + incoming.name);
        if (!copyRows_) {
            // The same set of keys moved again. Existing deletions remain
            // disjoint, and a pending full must remain a full.
            if (incoming.deleted.empty() && held.keys == incoming.keys) {
                held.rows.swap(incoming.rows);
                held.revision = std::max(held.revision, incoming.revision);
                return;
            }
            // Families often send upserts followed by disjoint erasures.
            // There is then no row to remove or copy, even for wide fields.
            if (incoming.keys.empty() && held.deleted.empty() && disjoint(held.keys, incoming.deleted)) {
                if (!held.full) held.deleted.swap(incoming.deleted);
                held.revision = std::max(held.revision, incoming.revision);
                return;
            }
        }
        const std::size_t bytes = held.row_bytes();
        // Rows: union by key, the newer row wins; a newer deletion removes a held row.
        std::vector<std::int64_t> keys;
        std::vector<std::uint8_t> rows;
        keys.reserve(held.keys.size() + incoming.keys.size());
        rows.reserve(held.rows.size() + incoming.rows.size());
        std::size_t a = 0, b = 0, d = 0;
        const auto append = [&](const FieldDelta& from, std::size_t index) {
            keys.push_back(from.keys[index]);
            rows.insert(rows.end(), from.rows.begin() + static_cast<std::ptrdiff_t>(index * bytes),
                        from.rows.begin() + static_cast<std::ptrdiff_t>((index + 1) * bytes));
        };
        while (a < held.keys.size() || b < incoming.keys.size()) {
            const bool take_new = a == held.keys.size() ||
                                  (b < incoming.keys.size() && incoming.keys[b] <= held.keys[a]);
            if (take_new) {
                if (a < held.keys.size() && held.keys[a] == incoming.keys[b]) ++a;
                append(incoming, b++);
            } else {
                while (d < incoming.deleted.size() && incoming.deleted[d] < held.keys[a]) ++d;
                if (d < incoming.deleted.size() && incoming.deleted[d] == held.keys[a]) ++a;
                else append(held, a++);
            }
        }
        // Deletions: held deletions not upserted again, plus the newer ones. Under a pending ``full`` a deletion
        // of a key the full rows do not hold is dropped (the reader starts from the full rows).
        std::vector<std::int64_t> deleted;
        std::vector<std::int64_t> all;
        all.reserve(held.deleted.size() + incoming.deleted.size());
        std::merge(held.deleted.begin(), held.deleted.end(), incoming.deleted.begin(), incoming.deleted.end(),
                   std::back_inserter(all));
        all.erase(std::unique(all.begin(), all.end()), all.end());
        for (std::int64_t key : all)
            if (!held.full && !std::binary_search(keys.begin(), keys.end(), key)) deleted.push_back(key);
        held.keys = std::move(keys);
        held.rows = std::move(rows);
        held.deleted = std::move(deleted);
        held.revision = std::max(held.revision, incoming.revision);
    }

    bool copyRows_ = [] {
        const char* paths = std::getenv("RESECTIONLAB_REFERENCE_PATHS");
        if (!paths) return false;
        std::string names = "," + std::string(paths) + ",";
        names.erase(std::remove(names.begin(), names.end(), ' '), names.end());
        return names.find(",publication-copy-rows,") != std::string::npos;
    }();
    std::map<std::string, FieldDelta> fields_;
};

}  // namespace resectionlab::physics
