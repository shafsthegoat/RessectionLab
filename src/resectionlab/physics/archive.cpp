#include "archive.hpp"

#include "sha256.hpp"

namespace resectionlab::physics {

std::string digest(const std::string& bytes) { return sha256_hex(bytes); }

}  // namespace resectionlab::physics
