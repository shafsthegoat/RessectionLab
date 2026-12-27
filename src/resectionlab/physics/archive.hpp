// The canonical binary archive of the native physics world.
//
// Little-endian, written value by value (never a struct's memory, so padding never reaches the bytes). The archive
// is a sequence of tagged sections: ``str tag, u32 version, u64 byte length, body``; sections nest. Arrays are
// length-prefixed with a u64 count. Doubles are written as their IEEE-754 bits, so -0.0 and 0.0 differ and NaN
// payloads are kept: the archive is the state, bit for bit. ``digest(bytes)`` is "sha256:" + the hex of the bytes.
//
// Adding state: a class writes ``auto mark = w.begin("name", VERSION); ...; w.end(mark);`` and reads
// ``const auto version = r.begin("name"); ...; r.end();``. A reader refuses an unknown version: bump the version
// whenever the body changes and keep reading the older body if old archives must still load.
#pragma once

#include <cstdint>
#include <cstring>
#include <stdexcept>
#include <string>
#include <vector>

#include "math.hpp"

namespace resectionlab::physics {

class Writer {
public:
    void u8(std::uint8_t v) { bytes_.push_back(static_cast<char>(v)); }
    void boolean(bool v) { u8(v ? 1 : 0); }
    void u32(std::uint32_t v) {
        for (int i = 0; i < 4; ++i) u8(static_cast<std::uint8_t>(v >> (8 * i)));
    }
    void u64(std::uint64_t v) {
        for (int i = 0; i < 8; ++i) u8(static_cast<std::uint8_t>(v >> (8 * i)));
    }
    void i64(std::int64_t v) { u64(static_cast<std::uint64_t>(v)); }
    void f64(double v) {
        std::uint64_t bits;
        std::memcpy(&bits, &v, sizeof bits);
        u64(bits);
    }
    void str(const std::string& s) {
        u64(s.size());
        bytes_.append(s);
    }
    void raw(const void* data, std::size_t size) { bytes_.append(static_cast<const char*>(data), size); }
    void vec3(const Vec3& v) { f64(v.x); f64(v.y); f64(v.z); }
    void quat(const Quat& q) { f64(q.x); f64(q.y); f64(q.z); f64(q.w); }

    // Opens a section; returns the mark ``end`` needs.
    std::size_t begin(const std::string& tag, std::uint32_t version) {
        str(tag);
        u32(version);
        const std::size_t mark = bytes_.size();
        u64(0);
        return mark;
    }
    void end(std::size_t mark) {
        const std::uint64_t length = bytes_.size() - mark - 8;
        for (int i = 0; i < 8; ++i) bytes_[mark + i] = static_cast<char>(static_cast<std::uint8_t>(length >> (8 * i)));
    }

    const std::string& bytes() const { return bytes_; }
    std::string take() { return std::move(bytes_); }

private:
    std::string bytes_;
};

class Reader {
public:
    explicit Reader(const std::string& bytes) : bytes_(bytes) {}

    std::uint8_t u8() {
        need(1);
        return static_cast<std::uint8_t>(bytes_[pos_++]);
    }
    bool boolean() {
        const auto v = u8();
        if (v > 1) throw std::invalid_argument("PHYSICS_ARCHIVE_INVALID: boolean");
        return v == 1;
    }
    std::uint32_t u32() {
        std::uint32_t v = 0;
        for (int i = 0; i < 4; ++i) v |= std::uint32_t(u8()) << (8 * i);
        return v;
    }
    std::uint64_t u64() {
        std::uint64_t v = 0;
        for (int i = 0; i < 8; ++i) v |= std::uint64_t(u8()) << (8 * i);
        return v;
    }
    std::int64_t i64() { return static_cast<std::int64_t>(u64()); }
    double f64() {
        const std::uint64_t bits = u64();
        double v;
        std::memcpy(&v, &bits, sizeof v);
        return v;
    }
    std::string str() {
        const auto n = count(1);
        need(n);
        std::string s = bytes_.substr(pos_, n);
        pos_ += n;
        return s;
    }
    void raw(void* out, std::size_t size) {
        need(size);
        std::memcpy(out, bytes_.data() + pos_, size);
        pos_ += size;
    }
    Vec3 vec3() {
        Vec3 v;
        v.x = f64(); v.y = f64(); v.z = f64();
        return v;
    }
    Quat quat() {
        Quat q;
        q.x = f64(); q.y = f64(); q.z = f64(); q.w = f64();
        return q;
    }
    // An array count, checked against the bytes left (each element at least ``min_element_bytes``).
    std::uint64_t count(std::uint64_t min_element_bytes) {
        const auto n = u64();
        if (min_element_bytes && n > (bytes_.size() - pos_) / min_element_bytes)
            throw std::invalid_argument("PHYSICS_ARCHIVE_INVALID: array length");
        return n;
    }

    // The tag of the next section, without consuming it.
    std::string peek_tag() {
        const auto at = pos_;
        std::string tag = str();
        pos_ = at;
        return tag;
    }
    // Opens the section ``tag``; returns its version.
    std::uint32_t begin(const std::string& tag) {
        const auto found = str();
        if (found != tag) throw std::invalid_argument("PHYSICS_ARCHIVE_INVALID: expected section " + tag + ", found " + found);
        const auto version = u32();
        const auto length = u64();
        if (length > bytes_.size() - pos_) throw std::invalid_argument("PHYSICS_ARCHIVE_INVALID: section length " + tag);
        ends_.push_back(pos_ + length);
        return version;
    }
    void end() {
        if (ends_.empty() || ends_.back() != pos_) throw std::invalid_argument("PHYSICS_ARCHIVE_INVALID: section end");
        ends_.pop_back();
    }
    bool done() const { return pos_ == bytes_.size() && ends_.empty(); }

private:
    void need(std::size_t n) {
        if (n > bytes_.size() - pos_) throw std::invalid_argument("PHYSICS_ARCHIVE_INVALID: truncated");
        if (!ends_.empty() && pos_ + n > ends_.back())
            throw std::invalid_argument("PHYSICS_ARCHIVE_INVALID: read past section end");
    }
    const std::string& bytes_;
    std::size_t pos_ = 0;
    std::vector<std::size_t> ends_;
};

// "sha256:" + hex of the bytes.
std::string digest(const std::string& bytes);

}  // namespace resectionlab::physics
