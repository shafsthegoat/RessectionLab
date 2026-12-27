// Small shared pieces of the native cavity wall: an open-addressing table and the JavaScript arithmetic its reference
// (desktop/src/viewer, the same algorithms in TypeScript) relies on. The wall must reproduce that reference bit for bit.
#pragma once

#include <algorithm>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <vector>

namespace resectionlab::physics::wall {

// Two keys read as one (a clipped pial edge: its two end points).
struct KeyPair {
    std::int64_t a = 0, b = 0;
    bool operator==(const KeyPair& o) const { return a == o.a && b == o.b; }
};
inline std::uint64_t table_hash(std::uint64_t k) { return k * 0x9e3779b97f4a7c15ull; }
inline std::uint64_t table_hash(std::int32_t k) { return table_hash(static_cast<std::uint64_t>(static_cast<std::uint32_t>(k))); }
inline std::uint64_t table_hash(KeyPair k) {
    return table_hash(table_hash(static_cast<std::uint64_t>(k.a)) ^ static_cast<std::uint64_t>(k.b));
}

// Keys to non-negative integers; -1 where absent. Clearing keeps the storage.
template <class Key>
class Table {
public:
    explicit Table(int bits = 6) : bits_(bits), keys_(std::size_t(1) << bits), values_(std::size_t(1) << bits, -1) {}
    int get(Key key) const { return values_[slot(key)]; }
    void set(Key key, int value) {
        std::size_t h = slot(key);
        if (values_[h] < 0) {
            if (2 * (size_ + 1) > keys_.size()) {
                grow();
                h = slot(key);
            }
            keys_[h] = key;
            ++size_;
        }
        values_[h] = value;
    }
    void clear() {
        if (size_) std::fill(values_.begin(), values_.end(), -1);
        size_ = 0;
    }

private:
    std::size_t slot(Key key) const {
        const std::size_t mask = keys_.size() - 1;
        std::size_t h = static_cast<std::size_t>(table_hash(key) >> (64 - bits_));
        while (values_[h] >= 0 && !(keys_[h] == key)) h = (h + 1) & mask;
        return h;
    }
    void grow() {
        const std::vector<Key> keys = std::move(keys_);
        const std::vector<std::int32_t> values = std::move(values_);
        ++bits_;
        size_ = 0;
        keys_.assign(std::size_t(1) << bits_, Key{});
        values_.assign(std::size_t(1) << bits_, -1);
        for (std::size_t h = 0; h < keys.size(); ++h)
            if (values[h] >= 0) set(keys[h], values[h]);
    }
    int bits_;
    std::size_t size_ = 0;
    std::vector<Key> keys_;
    std::vector<std::int32_t> values_;
};

// A set that is walked in the order its members were first added, as a JavaScript Set is.
class OrderedSet {
public:
    void add(std::int32_t key) {
        if (at_.get(key) >= 0) return;
        at_.set(key, static_cast<int>(keys_.size()));
        keys_.push_back(key);
    }
    bool has(std::int32_t key) const { return at_.get(key) >= 0; }
    const std::vector<std::int32_t>& keys() const { return keys_; }
    void clear() {
        at_.clear();
        keys_.clear();
    }

private:
    Table<std::int32_t> at_;
    std::vector<std::int32_t> keys_;
};

// Math.hypot of three finite numbers by V8's own algorithm (nativeWorld.ts `hypot3`): std::hypot rounds differently.
inline double hypot3(double a, double b, double c) {
    const double x = std::fabs(a), y = std::fabs(b), z = std::fabs(c), m = std::max(std::max(x, y), z);
    if (m == 0.) return 0.;
    double sum = 0., comp = 0.;
    for (const double v : {x, y, z}) {
        const double n = v / m, s = n * n - comp, p = sum + s;
        comp = (p - sum) - s;
        sum = p;
    }
    return std::sqrt(sum) * m;
}

// Math.floor(a / b) for b > 0.
inline int floor_div(int a, int b) { return a / b - (a % b < 0); }

// Math.round: halves go up.
inline double js_round(double x) {
    const double r = std::ceil(x);
    return r - .5 > x ? r - 1. : r;
}

}  // namespace resectionlab::physics::wall
