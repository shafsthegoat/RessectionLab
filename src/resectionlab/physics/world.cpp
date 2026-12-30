#include "world.hpp"

#include "attach.hpp"
#include "contact.hpp"
#include "fluid.hpp"
#include "cutting.hpp"
#include "grid.hpp"
#include "grasp.hpp"
#include "rigid.hpp"
#include "soft.hpp"
#include "stay.hpp"

#include <cmath>
#include <stdexcept>

namespace resectionlab::physics {

namespace {
constexpr char MAGIC[8] = {'R', 'L', 'P', 'H', 'Y', 'S', '\0', '\1'};
constexpr std::uint32_t WORLD_SECTION_VERSION = 1;
constexpr std::uint32_t CLOCK_SECTION_VERSION = 1;
constexpr std::uint32_t FAMILIES_SECTION_VERSION = 1;
}  // namespace

World::World(std::shared_ptr<const Scene> scene, const std::array<Hand, 2>& hands, double rate_hz)
    : scene_(std::move(scene)) {
    if (!scene_) throw std::invalid_argument("PHYSICS_WORLD_INVALID: no scene");
    if (!std::isfinite(rate_hz) || rate_hz <= 0. || rate_hz > 10000.)
        throw std::invalid_argument("PHYSICS_WORLD_INVALID: rate");
    clock_.rateHz = rate_hz;
    for (int slot = LEFT; slot <= RIGHT; ++slot) {
        const auto& h = hands[slot];
        if (!std::isfinite(h.position.x) || !std::isfinite(h.position.y) || !std::isfinite(h.position.z) ||
            !(norm(h.quaternion) > 0.) || !std::isfinite(norm(h.quaternion)))
            throw std::invalid_argument(std::string("PHYSICS_WORLD_INVALID: hand ") + slot_name(slot));
        if (h.goal || !h.queue.empty()) throw std::invalid_argument("PHYSICS_WORLD_INVALID: initial goals");
        hands_.hand[slot] = h;
    }
}

std::vector<Capsule> Hands::posed_tool(int slot, const Scene& scene) const {
    const auto& shape = tool_shape(slot, scene);
    return posed(shape, hand[slot].pose(), hand[slot].aperture(shape));
}

Pose World::tool_pose(int slot) const {
    const auto& hand = hands_.hand.at(static_cast<std::size_t>(slot));
    if (const auto* contact = find<Contact>()) return contact->tool_pose(hand, slot);
    return hand.pose();
}

std::vector<Capsule> World::posed_tool(int slot) const {
    const auto& shape = tool_shape(slot);
    return posed(shape, tool_pose(slot), hands_.hand.at(static_cast<std::size_t>(slot)).aperture(shape));
}

void World::add_family(std::unique_ptr<Family> family, bool optional) {
    if (!family) throw std::invalid_argument("PHYSICS_WORLD_INVALID: null family");
    for (const auto& existing : families_)
        if (existing->name() == family->name()) throw std::invalid_argument("PHYSICS_WORLD_INVALID: duplicate family");
    if (family->name() == "world" || family->name() == "clock" || family->name() == "hands")
        throw std::invalid_argument("PHYSICS_WORLD_INVALID: reserved family name");
    std::string initial;
    std::uint32_t omittedVersion = 0;
    if (optional) {
        Writer w;
        omittedVersion = family->omitted_state(w);
        initial = w.take();
    }
    families_.push_back(std::move(family));
    initial_.push_back(std::move(initial));
    omittedVersion_.push_back(omittedVersion);
}

void World::set_goal(const GoalSpec& goal, std::int64_t input_seq) {
    hands_.set_goal(goal, input_seq, clock_.rateHz, *this, pending_);
}

bool World::cancel_goal(int slot, std::int64_t input_seq, const std::string& reason) {
    if (slot != LEFT && slot != RIGHT) throw std::invalid_argument("EPISODE_GOAL_INVALID: slot");
    if (input_seq < -1 && reason == TRACKED_EXPIRY) {
        // A live clock expired just this sample. Preserve any unrelated
        // controls and let the normal SAMPLE_COMPLETE path end the goal.
        auto& hand = hands_.hand[slot];
        auto expire = [&](Goal& goal) {
            if (goal.inputSeq != -(input_seq + 1) || !goal.spec.steering_v2() || goal.limit <= clock_.ticks) return false;
            goal.limit = clock_.ticks;
            return true;
        };
        if (hand.goal && expire(*hand.goal)) return true;
        for (auto& goal : hand.queue) if (expire(goal)) return true;
        return false;
    }
    if (hands_.hand[slot].goal)
        if (auto* contact = find<Contact>()) contact->cancel_steer(*this, slot);
    return hands_.cancel_goal(slot, input_seq, reason, pending_);
}

TickResult World::tick(const StageObserver& completed) {
    const double dt = 1. / clock_.rateHz;
    auto stage = [&](auto hook) {
        for (auto& family : families_) {
            (family.get()->*hook)(*this, dt);
            if (completed) completed(family.get());
        }
    };
    stage(&Family::before_hands);
    hands_.tick(clock_.rateHz, *this, pending_);
    if (completed) completed(nullptr);
    stage(&Family::after_hands);
    stage(&Family::after_families);
    hands_.end_finished(pending_);
    clock_.ticks += 1;
    TickResult result;
    result.ticks = clock_.ticks;
    result.simSeconds = clock_.seconds();
    result.outcomes = std::move(pending_.outcomes);
    result.events = std::move(pending_.events);
    result.holdEnds = std::move(pending_.holdEnds);
    pending_ = HandsOutput();
    return result;
}

TickResult World::flush() {
    TickResult result;
    result.ticks = clock_.ticks;
    result.simSeconds = clock_.seconds();
    result.outcomes = std::move(pending_.outcomes);
    result.events = std::move(pending_.events);
    result.holdEnds = std::move(pending_.holdEnds);
    pending_ = HandsOutput();
    return result;
}

void World::publish(Publication& out, std::uint64_t revision, bool full) {
    for (auto& family : families_) family->publish(*this, out, revision, full);
}

std::string World::snapshot() const {
    Writer w;
    w.raw(MAGIC, sizeof MAGIC);
    w.u32(ARCHIVE_FORMAT);
    auto mark = w.begin("world", WORLD_SECTION_VERSION);
    w.str(WORLD_SCHEMA);
    w.str(scene_->digest());
    w.f64(clock_.rateHz);
    w.end(mark);
    mark = w.begin("clock", CLOCK_SECTION_VERSION);
    w.u64(clock_.ticks);
    w.end(mark);
    hands_.save(w);
    mark = w.begin("families", FAMILIES_SECTION_VERSION);
    // An optional family still in its registration state is left out: the archive is the one written before it existed.
    std::vector<std::size_t> written;
    for (std::size_t i = 0; i < families_.size(); ++i) {
        if (omittedVersion_[i] && families_[i]->version() == omittedVersion_[i]) {
            Writer state;
            families_[i]->save(state);
            if (state.bytes() == initial_[i]) continue;
        }
        written.push_back(i);
    }
    w.u64(written.size());
    for (const auto i : written) {
        const auto inner = w.begin(families_[i]->name(), families_[i]->version());
        families_[i]->save(w);
        w.end(inner);
    }
    w.end(mark);
    return w.take();
}

void World::load(const std::string& bytes, std::uint32_t omittedRigid) {
    Reader r(bytes);
    char magic[sizeof MAGIC];
    r.raw(magic, sizeof magic);
    if (std::string(magic, sizeof magic) != std::string(MAGIC, sizeof MAGIC))
        throw std::invalid_argument("PHYSICS_ARCHIVE_INVALID: not a physics world archive");
    if (r.u32() != ARCHIVE_FORMAT) throw std::invalid_argument("PHYSICS_ARCHIVE_INVALID: archive format");
    if (r.begin("world") != WORLD_SECTION_VERSION) throw std::invalid_argument("PHYSICS_ARCHIVE_INVALID: world version");
    if (r.str() != WORLD_SCHEMA) throw std::invalid_argument("PHYSICS_ARCHIVE_INVALID: schema");
    if (r.str() != scene_->digest()) throw std::invalid_argument("PHYSICS_ARCHIVE_INVALID: another scene");
    const double rate = r.f64();
    if (!(rate == clock_.rateHz)) throw std::invalid_argument("PHYSICS_ARCHIVE_INVALID: another tick rate");
    r.end();
    if (r.begin("clock") != CLOCK_SECTION_VERSION) throw std::invalid_argument("PHYSICS_ARCHIVE_INVALID: clock version");
    clock_.ticks = r.u64();
    r.end();
    hands_.load(r);
    if (r.begin("families") != FAMILIES_SECTION_VERSION)
        throw std::invalid_argument("PHYSICS_ARCHIVE_INVALID: families version");
    const auto sections = r.u64();
    if (sections > families_.size()) throw std::invalid_argument("PHYSICS_ARCHIVE_INVALID: families");
    std::uint64_t read = 0;
    for (std::size_t i = 0; i < families_.size(); ++i) {
        auto& family = families_[i];
        if (read < sections && r.peek_tag() == family->name()) {
            const auto version = r.begin(family->name());
            family->load(r, version);
            r.end();
            // A named section is authoritative, including an explicitly
            // empty 7 restored after an older recording omitted that family.
            if (omittedVersion_[i] > 4) if (auto* rigid = dynamic_cast<Rigid*>(family.get())) {
                initial_[i] = rigid->legacy_start(4);
                omittedVersion_[i] = 4;
            }
            ++read;
        } else if (omittedVersion_[i]) {
            // Before Rigid 8, empty families could be omitted. Contact 7
            // uniquely identifies Rigid 7. Contact 6 spanned 4, 5 and 6:
            // a recording can supply the version in its terminal archive.
            if (auto* rigid = dynamic_cast<Rigid*>(family.get())) {
                const auto* contact = find<Contact>();
                const auto v = contact ? contact->version() : 0;
                const auto revision = v == 7 ? 7u : (v == 6 || !v) && omittedRigid ? omittedRigid : 4u;
                if ((v == 6 && revision > 6) || (v == 7 && omittedRigid && omittedRigid != 7))
                    throw std::invalid_argument("PHYSICS_ARCHIVE_INVALID: incompatible omitted rigid version");
                if (omittedVersion_[i] != revision) {
                    initial_[i] = rigid->legacy_start(revision);
                    omittedVersion_[i] = revision;
                }
            }
            Reader initial(initial_[i]);
            family->load(initial, omittedVersion_[i]);
            if (!initial.done()) throw std::invalid_argument("PHYSICS_ARCHIVE_INVALID: " + family->name());
        } else {
            throw std::invalid_argument("PHYSICS_ARCHIVE_INVALID: families");
        }
    }
    if (read != sections) throw std::invalid_argument("PHYSICS_ARCHIVE_INVALID: families");
    r.end();
    if (!r.done()) throw std::invalid_argument("PHYSICS_ARCHIVE_INVALID: trailing bytes");
}

void World::restore(const std::string& bytes, std::uint32_t omittedRigid) {
    const std::string previous = snapshot();
    const auto* rigid = find<Rigid>();
    const auto prior = rigid && rigid->version() <= 7 ? rigid->version() : 0;
    try {
        load(bytes, omittedRigid);
    } catch (...) {
        load(previous, prior);
        throw;
    }
    pending_ = HandsOutput();
    for (auto& family : families_) family->restored(*this);
}

std::unique_ptr<World> build_world(std::shared_ptr<const Scene> scene, const std::array<Hand, 2>& hands,
                                   double rate_hz) {
    auto world = std::make_unique<World>(std::move(scene), hands, rate_hz);
    // Families register here, in the order of the tick (the order is part of the archive layout).
    if (world->scene().material()) world->add_family(std::make_unique<MaterialGrid>(world->scene_ptr()));
    if (world->scene().material()) world->add_family(std::make_unique<Contact>(world->scene_ptr()));
    if (world->scene().material()) world->add_family(std::make_unique<Grasp>(world->scene()));
    if (world->scene().material() && world->scene().soft()) world->add_family(std::make_unique<Soft>(world->scene_ptr(), world->find<MaterialGrid>()));
    // Cutting after the solve: it reads the solved forces at the end of a tick and cuts kerfs before the next one moves.
    if (world->scene().material()) world->add_family(std::make_unique<Cutting>(world->scene_ptr()));
    world->add_family(std::make_unique<Rigid>(*world), true);
    // Detachment last: it reads this tick's edits and hands free material to the rigid family for the next tick.
    if (world->scene().material()) world->add_family(std::make_unique<Attach>(*world), true);
    // The wet field after every family that changes geometry (fluid.hpp): liquid moves on this tick's open space.
    if (world->scene().material()) world->add_family(std::make_unique<Fluid>(world->scene_ptr()), true);
    // Elastic stays (stay.hpp): their pull enters the next tick's solve.
    if (world->scene().material() && world->scene().soft()) {
        world->add_family(std::make_unique<Stay>(world->scene()), true);
        world->find<Soft>()->follow_held(Stay::declared(world->scene()));
    }
    return world;
}

}  // namespace resectionlab::physics
