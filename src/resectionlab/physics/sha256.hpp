// SHA-256 of a byte string: CommonCrypto on macOS, a portable implementation elsewhere (the same as
// simulation_hash_native.hpp, without its JSON dependencies).
#pragma once

#include <array>
#include <cstdint>
#include <cstring>
#include <limits>
#include <stdexcept>
#include <string>
#include <string_view>
#if defined(__APPLE__)
#include <CommonCrypto/CommonDigest.h>
#endif

namespace resectionlab::physics {

#if !defined(__APPLE__)
inline std::array<unsigned char, 32> sha256(std::string_view payload) {
    constexpr std::uint32_t constants[] = {
        0x428a2f98,0x71374491,0xb5c0fbcf,0xe9b5dba5,0x3956c25b,0x59f111f1,0x923f82a4,0xab1c5ed5,
        0xd807aa98,0x12835b01,0x243185be,0x550c7dc3,0x72be5d74,0x80deb1fe,0x9bdc06a7,0xc19bf174,
        0xe49b69c1,0xefbe4786,0x0fc19dc6,0x240ca1cc,0x2de92c6f,0x4a7484aa,0x5cb0a9dc,0x76f988da,
        0x983e5152,0xa831c66d,0xb00327c8,0xbf597fc7,0xc6e00bf3,0xd5a79147,0x06ca6351,0x14292967,
        0x27b70a85,0x2e1b2138,0x4d2c6dfc,0x53380d13,0x650a7354,0x766a0abb,0x81c2c92e,0x92722c85,
        0xa2bfe8a1,0xa81a664b,0xc24b8b70,0xc76c51a3,0xd192e819,0xd6990624,0xf40e3585,0x106aa070,
        0x19a4c116,0x1e376c08,0x2748774c,0x34b0bcb5,0x391c0cb3,0x4ed8aa4a,0x5b9cca4f,0x682e6ff3,
        0x748f82ee,0x78a5636f,0x84c87814,0x8cc70208,0x90befffa,0xa4506ceb,0xbef9a3f7,0xc67178f2};
    std::array<std::uint32_t, 8> state{0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a,
                                       0x510e527f, 0x9b05688c, 0x1f83d9ab, 0x5be0cd19};
    const auto rotate = [](std::uint32_t word, unsigned count) { return (word >> count) | (word << (32 - count)); };
    const auto compress = [&](const unsigned char* block) {
        std::uint32_t words[64];
        for (unsigned i = 0; i < 16; ++i)
            words[i] = (std::uint32_t(block[4 * i]) << 24) | (std::uint32_t(block[4 * i + 1]) << 16) |
                       (std::uint32_t(block[4 * i + 2]) << 8) | block[4 * i + 3];
        for (unsigned i = 16; i < 64; ++i) {
            const auto l = words[i - 15], r = words[i - 2];
            words[i] = words[i - 16] + (rotate(l, 7) ^ rotate(l, 18) ^ (l >> 3)) + words[i - 7] +
                       (rotate(r, 17) ^ rotate(r, 19) ^ (r >> 10));
        }
        auto a = state[0], b = state[1], c = state[2], d = state[3], e = state[4], f = state[5], g = state[6],
             h = state[7];
        for (unsigned i = 0; i < 64; ++i) {
            const auto first = h + (rotate(e, 6) ^ rotate(e, 11) ^ rotate(e, 25)) + ((e & f) ^ (~e & g)) +
                               constants[i] + words[i];
            const auto second = (rotate(a, 2) ^ rotate(a, 13) ^ rotate(a, 22)) + ((a & b) ^ (a & c) ^ (b & c));
            h = g; g = f; f = e; e = d + first; d = c; c = b; b = a; a = first + second;
        }
        state[0] += a; state[1] += b; state[2] += c; state[3] += d;
        state[4] += e; state[5] += f; state[6] += g; state[7] += h;
    };
    const auto* data = reinterpret_cast<const unsigned char*>(payload.data());
    std::size_t position = 0;
    while (payload.size() - position >= 64) { compress(data + position); position += 64; }
    unsigned char tail[128]{};
    const std::size_t remaining = payload.size() - position;
    if (remaining != 0) std::memcpy(tail, data + position, remaining);
    tail[remaining] = 0x80;
    const std::size_t padded = remaining < 56 ? 64 : 128;
    const std::uint64_t bits = static_cast<std::uint64_t>(payload.size()) * 8;
    for (unsigned i = 0; i < 8; ++i) tail[padded - i - 1] = static_cast<unsigned char>(bits >> (8 * i));
    compress(tail);
    if (padded == 128) compress(tail + 64);
    std::array<unsigned char, 32> result{};
    for (unsigned i = 0; i < 32; ++i) result[i] = static_cast<unsigned char>(state[i / 4] >> (24 - 8 * (i % 4)));
    return result;
}
#else
inline std::array<unsigned char, 32> sha256(std::string_view payload) {
    std::array<unsigned char, 32> result{};
    CC_SHA256_CTX context;
    CC_SHA256_Init(&context);
    std::size_t position = 0;
    while (position < payload.size()) {
        const auto count = std::min<std::size_t>(payload.size() - position, std::numeric_limits<CC_LONG>::max());
        CC_SHA256_Update(&context, payload.data() + position, static_cast<CC_LONG>(count));
        position += count;
    }
    CC_SHA256_Final(result.data(), &context);
    return result;
}
#endif

inline std::string sha256_hex(std::string_view payload) {
    static const char* digits = "0123456789abcdef";
    const auto bytes = sha256(payload);
    std::string out("sha256:");
    for (unsigned char b : bytes) {
        out.push_back(digits[b >> 4]);
        out.push_back(digits[b & 15]);
    }
    return out;
}

}  // namespace resectionlab::physics
