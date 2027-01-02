#include "runner.hpp"

#include "contact.hpp"
#include "cutting.hpp"
#include "grid.hpp"
#include "rigid.hpp"
#include "soft.hpp"
#include "stay.hpp"
#include "tools.hpp"

#include <algorithm>
#include <cmath>
#include <cstdlib>
#include <limits>
#include <stdexcept>

#if defined(__APPLE__)
#include <pthread.h>
#include <sys/sysctl.h>
#elif defined(__linux__)
#include <sys/syscall.h>
#include <unistd.h>
#elif defined(_WIN32)
#pragma comment(lib, "winmm")
extern "C" __declspec(dllimport) unsigned long __stdcall GetCurrentThreadId(void);
extern "C" __declspec(dllimport) unsigned __stdcall timeBeginPeriod(unsigned);  // windows.h would bring its macros
#endif

namespace resectionlab::physics {

namespace {

std::uint64_t os_thread_id() {
#if defined(__APPLE__)
    std::uint64_t id = 0;
    pthread_threadid_np(nullptr, &id);
    return id;
#elif defined(__linux__)
    return static_cast<std::uint64_t>(::syscall(SYS_gettid));
#elif defined(_WIN32)
    return static_cast<std::uint64_t>(::GetCurrentThreadId());
#else
    return 0;
#endif
}

double percentile(std::vector<double> values, double q) {
    if (values.empty()) return 0.;
    std::sort(values.begin(), values.end());
    const double at = q * static_cast<double>(values.size() - 1);
    const auto low = static_cast<std::size_t>(std::floor(at));
    const auto high = std::min(low + 1, values.size() - 1);
    return values[low] + (values[high] - values[low]) * (at - static_cast<double>(low));
}

bool reference_path(const std::string& name) {
    const char* paths = std::getenv("RESECTIONLAB_REFERENCE_PATHS");
    std::string names = "," + std::string(paths ? paths : "") + ",";
    names.erase(std::remove(names.begin(), names.end(), ' '), names.end());
    return names.find("," + name + ",") != std::string::npos;
}

}  // namespace

const char* command_name(Command::Kind kind) {
    switch (kind) {
        case Command::Kind::SetGoal: return "setGoal";
        case Command::Kind::CancelGoal: return "cancelGoal";
        case Command::Kind::Pause: return "pause";
        case Command::Kind::Resume: return "resume";
        case Command::Kind::Reset: return "reset";
        case Command::Kind::Stop: return "stop";
    }
    return "?";
}

static StopBody stop_body(const Scene& scene, const Met& met) {
    switch (met.kind) {
        case Met::None: return StopBody::None;
        case Met::Tool: return StopBody::OtherTool;
        case Met::PlacedTool: return StopBody::HeldTool;
        case Met::Loose: return StopBody::LooseBody;
        case Met::Limit: return StopBody::ContactLimit;
        case Met::Still: case Met::Moved: break;
    }
    const auto& table = scene.label_table();   // ascending labels
    const auto entry = std::lower_bound(table.begin(), table.end(), met.label, [](const LabelEntry& e, std::uint16_t l) { return e.label < l; });
    if (entry == table.end() || entry->label != met.label) return StopBody::Tissue;
    if (entry->material == "vessel") {
        if (scene.fluid()) for (const auto& [label, kind] : scene.fluid()->vesselLabels)
            if (label == met.label && kind) return kind == 1 ? StopBody::Artery : StopBody::Vein;
        return StopBody::Vessel;
    }
    double layer = entry->material == "bone" ? 2. : 0.;   // physics_world.INTERFACE_CLASSES, from 1
    for (const auto& [key, value] : entry->properties) if (key == "interfaceClass") layer = value;
    const bool moved = met.kind == Met::Moved;
    return layer == 1. ? moved ? StopBody::FoldedScalp : StopBody::Scalp : layer == 2. ? StopBody::Bone
         : layer == 3. ? moved ? StopBody::FoldedDura : StopBody::Dura : StopBody::Tissue;
}

namespace {
// Tick observations only. No edit, collision decision, route or remembered surface.
struct LocalTable {
    const Scene& scene;
    const MaterialGrid& grid;

    // 0 air, 1 stationary bone, -1 any other or unknown material.
    int sample(Vec3 p, bool pristine = false, const Contact* moved = nullptr) const {
        const auto v = scene.to_voxel(p);
        const auto& shape = scene.shape();
        const double a[] = {v.x, v.y, v.z};
        int q[3], bit = 0;
        for (int i = 0; i < 3; ++i) {
            if (!(a[i] >= -.5 && a[i] < shape[i] - .5)) return 0;
            const auto k = int(std::floor((a[i] + .5) * GRID_N));
            q[i] = k / GRID_N;
            bit = bit * GRID_N + k % GRID_N;
        }
        const auto cell = grid.cell_of(q[0], q[1], q[2]);
        const auto mask = grid.mask(cell);
        // A cut through the table must never substitute its floor for the
        // original surface. Missing overlying soft tissue is air, however.
        if (pristine && mask != grid.rest_mask(cell) &&
            stop_body(scene, {grid.label(cell), Met::Still}) == StopBody::Bone) return -1;
        if (!(mask >> bit & 1u)) return 0;
        // A reflected scalp is absent here only when the fitted patch is
        // known to be clear of posed bodies. Never invent an intact table.
        if (grid.owner(cell)) {
            const bool lifted = pristine && moved && moved->posed_cell(cell)
                                && stop_body(scene, {grid.label(cell), Met::Still}) == StopBody::Scalp;
            return lifted ? 0 : -1;
        }
        return stop_body(scene, {grid.label(cell), Met::Still}) == StopBody::Bone ? 1 : -1;
    }

    // Fit height above the shaft-normal plane at uncut first hits surrounding
    // this contact. Reject a one-sided or ill-conditioned patch and high relief.
    double angle(const Pose& p, double step, const Contact* contact) const {
        const auto x = rotate(p.quaternion, {1.,0.,0.}), y = rotate(p.quaternion, {0.,1.,0.});
        const auto z = rotate(p.quaternion, {0.,0.,1.});
        // Reject the whole reading if a posed body could obstruct one of
        // the 49 rays. moved_near includes the half diagonal of each cell.
        const Contact* moved = contact && contact->moved_body_revision() >= 2 ? contact : nullptr;
        if (moved && !moved->moved_near({{p.position - z*6., p.position + z*6.}}, {3.6}).empty()) return -1.;
        double n=0., sx=0., sy=0., sz=0., xx=0., yy=0., xy=0., xz=0., yz=0., zz=0.;
        for (int i=-4; i<=4; ++i) for (int j=-4; j<=4; ++j) {
            if (i*i+j*j > 16) continue;
            const double u=.9*i, v=.9*j;
            const auto ray = p.position + x*u + y*v;
            for (double h=-6.; h<=6.; h+=step) {
                const int hit = sample(ray+z*h,true,moved);
                if (!hit) continue;
                // A ray starting in bone has not observed a surface.
                if (hit > 0 && h > -6.) {
                    ++n; sx+=u; sy+=v; sz+=h;
                    xx+=u*u; yy+=v*v; zz+=h*h; xy+=u*v; xz+=u*h; yz+=v*h;
                }
                break;
            }
        }
        if (n < 12 || std::hypot(sx,sy) > n) return -1.;
        xx-=sx*sx/n; yy-=sy*sy/n; zz-=sz*sz/n;
        xy-=sx*sy/n; xz-=sx*sz/n; yz-=sy*sz/n;
        const double det=xx*yy-xy*xy;
        if (det < n*n) return -1.;
        const double a=(xz*yy-yz*xy)/det, b=(yz*xx-xz*xy)/det;
        if (zz-a*xz-b*yz > n*.6*.6) return -1.;
        return std::atan(std::hypot(a,b))*180./M_PI;
    }

    // Only count material actually crossing above the nose, beyond the post or
    // cutter. Require room for the round bottom and an unobstructed throat.
    double overlap(const Capsule& foot, const Capsule& stop, Vec3 axis, double height, double step) const {
        const Vec3 forward = unit(foot.b-foot.a);
        const double reach = dot(foot.b-stop.b,forward)+foot.radius-stop.radius;
        if (reach < step || height < step || reach > 256.*step || height > 4096.*step) return 0.;
        const int count = int(std::ceil(reach/step));
        const double width = reach/count;
        double longest=0., run=0.;
        for (int i=0;i<count;++i) {
            const double u=foot.radius-width*(i+.5);
            const double thick=std::sqrt(std::max(0.,foot.radius*foot.radius-std::max(0.,u)*std::max(0.,u)));
            const auto centre=foot.b+forward*u;
            const auto roof=centre-axis*thick;
            bool covered=false;
            if (sample(centre+axis*thick)!=1 && sample(centre)!=1) {
                // Only the first sub-sample of clearance can establish contact.
                for (double d=0.; d<height; d+=step) {
                    const int hit=sample(roof-axis*d);
                    if (hit<0) { covered=false; break; }
                    if (hit>0) covered=true;
                    if (d>=2.*step && !covered) break;
                }
            }
            run = covered ? run+width : 0.;
            longest = std::max(longest,run);
        }
        return longest;
    }
};

void margin_reading(const World& world, int slot, const Pose& pose, const HandContact& hand, HandView& v) {
    const auto& shape = world.tool_shape(slot);
    const auto& scene = world.scene();
    const auto* grid = world.find<MaterialGrid>();
    if (!grid || !hand.contact || shape.parts.empty()) return;
    const auto sp = scene.spacing();
    const double step = .5*std::min({sp.x,sp.y,sp.z})/GRID_N;
    // Keep observations bounded for arbitrarily fine input spacing.
    if (!(step >= .01)) return;
    const auto table = LocalTable{scene,*grid};
    int index=0, shoe=-1, foot=-1, post=-1, cutter=-1;
    bool burr=false;
    for (int i=0; i<int(shape.parts.size()); ++i) {
        const auto& part=shape.parts[i];
        if (part.form==Form::GuardFoot) { foot=i; shoe=index; }
        if (part.form==Form::GuardPost) post=i;
        if (part.form==Form::SideCutter) cutter=i;
        if (part.form==Form::FlutedBurr) burr=true;
        if (!((shape.flatTube || shape.suctionMouth) && part.role==Role::Working)) ++index;
    }
    if (foot<0 && !burr) return;
    v.softLoad = norm(hand.softForce);
    bool bone=false;
    for (const auto& m : hand.stop.tissue) if (m.kind==Met::Still && stop_body(scene,m)==StopBody::Bone) {
        bone=true;
        if (shoe>=0 && m.solid==shoe) v.footAgainst=true;
    }
    if (burr && bone) v.tableAngle=table.angle(pose,step,world.find<Contact>());
    if (foot<0 || post<0) return;
    const auto caps=posed(shape,pose,v.aperture);
    const auto& f=caps[foot];
    // A force on the shaft is not a force under the foot. Attribute only
    // positive current rows whose closest posed solid is the guard foot.
    if (v.softLoad>0.) {
        const auto* contact=world.find<Contact>();
        const auto* soft=world.find<Soft>();
        const auto solids=tool_solids(shape,pose,v.aperture);
        Vec3 load{};
        if (soft && contact) for (int r=0; r<int(soft->region_count()); ++r) {
            const auto& report=soft->report(r);
            const auto& rows=contact->row_sources(r);
            if (!report.solved || rows.size()!=report.contactForces.size()) continue;
            for (std::size_t k=0; k<rows.size(); ++k) {
                const auto& row=rows[k];
                const double force=report.contactForces[k];
                if (row.slot!=slot || row.placedId || !(force>0.)) continue;
                int nearest=-1;
                double best=std::numeric_limits<double>::infinity();
                for (int i=0;i<int(solids.size());++i) {
                    const double gap=clearance(solids[i],row.world,nullptr);
                    if (gap<best) { best=gap; nearest=i; }
                }
                if (nearest==shoe) load=load-row.normal*force;
            }
        }
        v.footLoad=norm(load);
    }
    if (!bone || hand.tool) return;
    const auto axis=rotate(pose.quaternion,{0.,0.,1.});
    const auto& stop=caps[cutter<0 ? post : cutter];
    const double height=cutter<0 ? v.aperture : norm(stop.b-stop.a);
    const double overlap=table.overlap(f,stop,axis,height,step);
    if (overlap>=step) v.underMm=overlap;
}
}  // namespace

HandView view_of(const World& world, int slot) {
    const auto& hand = world.hands().hand.at(slot);
    const auto& shape = world.tool_shape(slot);
    HandView v;
    const Pose tool = world.tool_pose(slot);
    v.aperture = hand.aperture(shape);
    if (shape.distalCount) v.distal.assign(shape, posed(shape, tool, v.aperture), shape.distalCount);
    if (const auto* grasp = world.find<Grasp>()) {
        const auto& g = grasp->hand(slot);
        v.holding = g.kind;
        v.gripReason = g.reason;
        if (g.holding()) {
            v.heldMaterial = g.material;
            v.heldBody = g.body;
            if (g.kind == "jaw") {
                // g.body alone identifies only the largest contributor to a layered grip.
                if (g.layers.empty()) v.gripContents = g.body ? 2 : 1;
                for (const auto& layer : g.layers) v.gripContents |= layer.body ? 2 : 1;
            }
            v.reaction = g.reaction;
        }
        if (const auto* p = grasp->attached(slot)) {
            v.holding = "placed";
            v.placedId = p->id;
            v.reaction = p->reaction;
        }
    }
    if (const auto* stay = world.find<Stay>()) for (const auto& line : stay->lines()) if (!line.arm && line.hand == slot) {
        v.holding = "stay";
        v.reaction = -1. * line.force;   // the line pulls the hand towards the tissue it holds
    }
    v.slot = slot_name(slot);
    v.instrument = hand.instrument;
    v.position = tool.position;
    v.quaternion = tool.quaternion;
    v.commandPosition = hand.position;
    v.commandQuaternion = hand.quaternion;
    if (const auto* contact = world.find<Contact>()) {
        const auto& c = contact->hand(slot);
        if (c.tracking && hand.inserted && c.instrument == hand.instrument) {
            v.contactForce = c.force;
            v.rigidReaction = c.rigidReaction;
            v.contact = c.contact;
            v.limited = c.limited;
            v.tissueReaction = !c.contact ? 0. : (c.stiff || c.tool) ? norm(c.force) : norm(c.softForce + c.rigidReaction);
            v.softReaction = c.contact ? norm(c.softForce + c.rigidReaction) : 0.;
            v.stopForce = c.contact && (c.stiff || c.tool) ? norm(c.force) : 0.;
            margin_reading(world, slot, tool, c, v);
            v.stiffForce = c.stop.forceN;
            // A sweep can stop just short of the sample it met. Project that
            // witness onto the corresponding solid at the accepted pose.
            std::vector<ToolSolid> solids;
            const auto locate = [&](std::size_t index, const StopWitness& met) {
                if (!met.sample) return;
                if (solids.empty()) solids = tool_solids(shape, tool, v.aperture);
                double nearest = std::numeric_limits<double>::infinity();
                Vec3 point;
                for (std::size_t i = 0; i < solids.size(); ++i) {
                    if (met.solid >= 0 && i != static_cast<std::size_t>(met.solid)) continue;
                    Vec3 normal;
                    const double gap = clearance(solids[i], *met.sample, &normal);
                    if (std::abs(gap) < nearest && norm(normal) > 0.) {
                        nearest = std::abs(gap);
                        point = *met.sample - normal * gap;
                    }
                }
                if (!std::isfinite(nearest)) return;
                const bool shaft = met.kind == Met::Limit
                    ? dot(tool.position - point, rotate(tool.quaternion, Vec3{0., 0., 1.})) > STOP_TIP_MM
                    : (index & 1u) != 0;
                v.stopPoints[index] = HandView::Mark{point, met.label, shaft};
            };
            for (std::size_t end = 0; end < 2; ++end) {
                v.stop[end] = stop_body(world.scene(), c.stop.tissue[end]);
                v.stop[2 + end] = stop_body(world.scene(), c.stop.tool[end]);
                locate(end, c.stop.tissue[end]);
                locate(2 + end, c.stop.tool[end]);
            }
        }
    }
    if (const auto* cutting = world.find<Cutting>()) {
        const auto& c = cutting->hand(slot);
        v.removedSubSamples = c.removedSubSamples;
        // Cutting::book has already intersected this hand's edits (including
        // driven contact punctures) with retained material. A stop, a force
        // or the global tear ledger alone cannot establish removal by a hand.
        for (const auto& [label, count] : c.removedByLabel) {
            if (!count || stop_body(world.scene(), {label, Met::Still}) == StopBody::Bone) continue;
            for (const auto& part : shape.parts) {
                if (part.form == Form::FlutedBurr) v.rotaryLoss = HandView::RotaryLoss::Burr;
                if (part.form == Form::SideCutter) v.rotaryLoss = HandView::RotaryLoss::Flute;
            }
            break;
        }
        const auto& event = cutting->overload(slot);
        if (event.count) {
            v.overloadCount = event.count;
            v.overloadBody = stop_body(world.scene(), {event.label, Met::Still});
            v.overloadTool = event.instrument;
        }
        v.removedCells = c.emptiedCells;
        v.cutLaw = c.law;
        v.cutReason = c.reason;
        v.cutEdgeMm = c.edgeLengthMm;
        v.thrustN = c.rotary.thrust;
        v.feedMmPerSecond = c.rotary.feed;
    }
    v.inserted = hand.inserted;
    v.active = hand.active;
    if (hand.goal) {
        v.hasGoal = true;
        v.goalKind = kind_name(hand.goal->spec.kind);
        v.goalStatus = status_name(hand.goal->status);
        v.goalInputSeq = hand.goal->inputSeq;
    }
    v.queued = hand.queue.size();
    return v;
}

static void tools_of(const World& world, Frame& frame) {
    for (int slot : {LEFT, RIGHT}) frame.hands[slot] = view_of(world, slot);
    if (const auto* grasp = world.find<Grasp>()) for (const auto& p : grasp->placed()) {
        const auto& shape = world.scene().instrument(p.instrument)->shape;
        auto& view = frame.placed.emplace_back();
        view.tool = p;
        view.shape.assign(shape, posed(shape, p.pose, p.aperture), shape.parts.size());
    }
}

Runner::Runner(std::unique_ptr<World> world, bool real_time, bool measure_latency, bool prime, bool pose_lane, int input_admission)
    : world_(std::move(world)), real_time_(real_time), pose_lane_(pose_lane), measure_latency_(measure_latency) {
    if (!world_) throw std::invalid_argument("PHYSICS_RUNNER_INVALID: no world");
#if defined(__APPLE__) && defined(__aarch64__)
    // The calling thread is one of the solve workers. Short, repeated
    // barriers suffer when the pool spills onto efficiency cores. Limit
    // this policy to paced episodes, leaving explicit replay sizes alone.
    if (auto* soft = world_->find<Soft>(); real_time_ && soft && soft->parameters().workers == 4) {
        int performanceCores = 0;
        std::size_t size = sizeof(performanceCores);
        if (sysctlbyname("hw.perflevel0.physicalcpu", &performanceCores, &size, nullptr, 0) == 0 && performanceCores >= 6) {
            auto parameters = soft->parameters();
            parameters.workers = reference_path("runner-three-workers") ? 3 : reference_path("runner-four-workers") ? 4 :
                                 reference_path("runner-five-workers") ? 5 : 6;
            soft->set_parameters(parameters);
        }
    }
#endif
    if (const auto* soft = world_->find<Soft>()) stats_.solveWorkers = soft->parameters().workers;
#if defined(_WIN32)
    if (real_time_) timeBeginPeriod(1);  // paced waits otherwise end on Windows' 15.6 ms timer
#endif
    dwell_waits_ = reference_path("native-dwell-waits");
    on_schedule_ = reference_path("native-tick-on-schedule");
    timed_inputs_ = !reference_path("native-input-immediate");
    if (input_admission && (input_admission < 2 || input_admission > 6))
        throw std::invalid_argument("PHYSICS_RUNNER_INVALID: input admission");
    // Only a controlled mailbox comparison supplies the optional override.
    const auto requested = std::to_string(input_admission);
    const auto* admission = input_admission ? requested.c_str() : world_->scene().setting("RESECTIONLAB_NATIVE_INPUT_ADMISSION");
    stop_on_debt_ = timed_inputs_ && admission && (std::string(admission) == "4" || std::string(admission) == "5" || std::string(admission) == "6") &&
        !reference_path("native-input-block-all") && !reference_path("native-timed-release");
    priority_unload_ = stop_on_debt_ && std::string(admission) == "6";
    unload_on_debt_ = priority_unload_ || (stop_on_debt_ && std::string(admission) == "5");
    rate_ = world_->clock().rateHz;
    if (prime) {
        const auto t0 = std::chrono::steady_clock::now();
        world_->prime();
        primeMs_ = std::chrono::duration<double, std::milli>(std::chrono::steady_clock::now() - t0).count();
    }
    bodySoftRevision_ = world_->find<Rigid>()->body_soft_revision();
    if (const auto* c = world_->find<Contact>(); c && c->version() >= 8) {
        recoverySpeed_ = c->parameters().recoveryMmPerS;
        projectionRevision_ = c->parameters().projectionRevision;
        movedBodyRevision_ = c->moved_body_revision();
    }
    if (const auto* soft = world_->find<Soft>()) {
        sheetRevision_ = soft->parameters().sheetRevision;
        failureRevision_ = soft->parameters().failureRevision;
        for (std::size_t i=0; i<soft->region_count(); ++i)
            baselineRejectedSettles_ += soft->rejected_settles(static_cast<int>(i));
        stats_.softRejectedSettles = baselineRejectedSettles_;
    }
    baseline_ = world_->snapshot();
    ring_.assign(TICK_MS_RING, 0.);
    start_ = anchor_ = clock::now();
    auto first = std::make_shared<Frame>();
    first->worldTicks = world_->clock().ticks;
    first->simSeconds = world_->clock().seconds();
    tools_of(*world_, *first);
    frame_ = std::move(first);
    publish_fields(0, true);
    if (real_time_) {
        running_ = true;
        thread_ = std::thread(&Runner::loop, this);
    }
}

Runner::~Runner() { stop(); }

double Runner::since_start(clock::time_point t) const {
    return std::chrono::duration<double>(t - start_).count();
}

InputAdmission Runner::input_status(std::optional<double> wall) {
    // A stalled tick has not published its lag yet. Count elapsed time up to admission,
    // even during that tick. Only an offline trace may supply the observation time.
    if (wall && (real_time_ || !std::isfinite(*wall) || *wall < 0.))
        throw std::invalid_argument("PHYSICS_INPUT_INVALID: expected offline wall time");
    if (!timed_inputs_) return {};
    std::lock_guard<std::mutex> lock(log_mu_);
    const auto elapsed = paused_at_.value_or(wall.value_or(since_start(clock::now()))) - stats_.pausedWallSeconds;
    const auto owed = std::floor(elapsed * rate_) - static_cast<double>(stats_.ticks);
    if (owed >= static_cast<double>(std::numeric_limits<std::int64_t>::max()))
        throw std::invalid_argument("PHYSICS_INPUT_INVALID: wall time out of range");
    admission_.observe(static_cast<std::int64_t>(std::max(0., owed)));
    return admission_;
}

std::int64_t Runner::post(Command command, std::optional<double> input_wall, bool unloading) {
    Item item;
    item.unloading = priority_unload_ && unloading;
    const bool tracked = real_time_ && command.kind == Command::Kind::SetGoal && command.goal.steering_v2();
    // A tracked acquisition can predate runner creation. Its actual age
    // still counts, even if it waits in the episode's startup mailbox.
    if (input_wall && (!std::isfinite(*input_wall) || (!tracked && *input_wall < 0.)))
        throw std::invalid_argument("PHYSICS_INPUT_INVALID: expected nonnegative input time");
    if (tracked) {
        const double now = since_start(clock::now());
        item.sample_deadline = std::min(input_wall.value_or(now), now) + TRACKED_MAX_AGE_MS / 1000.;
    }
    const bool releasing = command.kind == Command::Kind::SetGoal &&
        (command.goal.kind == GoalKind::Release || command.goal.kind == GoalKind::Deactivate ||
         command.goal.kind == GoalKind::LetGo);
    if (timed_inputs_ && ((command.kind == Command::Kind::SetGoal && !releasing) ||
                          (command.kind == Command::Kind::CancelGoal && command.reason.empty()))) {
        // Internal stops (contact, pause, shutdown) act on the state that triggered them.
        // A clock discrepancy must not let a client hold the live mailbox into the future.
        const auto now = since_start(clock::now());
        item.input_wall = real_time_ ? std::min(input_wall.value_or(now), now) : input_wall.value_or(0.);
    }
    std::lock_guard<std::mutex> lock(mail_mu_);
    if (real_time_ && !running_) throw std::runtime_error("PHYSICS_RUNNER_STOPPED");
    item.seq = command.expiredInputSeq ? -1 - command.expiredInputSeq : ++next_seq_;
    item.command = std::move(command);
    mail_.push_back(std::move(item));
    mail_cv_.notify_one();
    return mail_.back().seq;
}

void Runner::replay(std::vector<LoggedCommand> log) {
    std::lock_guard<std::mutex> lock(mail_mu_);
    auto last = revision_.load() + (real_time_ ? 1 : 0);   // the tick under way has taken its commands
    for (const auto& c : log) {
        const auto kind = c.command.kind;
        if (c.revision < last || (kind != Command::Kind::SetGoal && kind != Command::Kind::CancelGoal &&
                                  (kind != Command::Kind::Pause || &c != &log.back())))
            throw std::invalid_argument("PHYSICS_INPUT_INVALID: a replayed log holds goals, cancellations and a last pause at ticks to come, in order");
        last = c.revision;
        next_seq_ = std::max(next_seq_, c.inputSeq);
    }
    replay_.assign(std::make_move_iterator(log.begin()), std::make_move_iterator(log.end()));
}

void Runner::take_replayed(std::vector<Item>& items) {
    std::lock_guard<std::mutex> lock(mail_mu_);
    for (; !replay_.empty() && replay_.front().revision <= revision_.load(); replay_.pop_front()) {
        Item item;
        item.seq = replay_.front().inputSeq;
        item.command = std::move(replay_.front().command);
        items.push_back(std::move(item));
    }
}

// Admission 6. An overdue hand may disengage at the next boundary even
// behind another hand's scheduled input. Never advance that other input.
// A pending exchange, press or motion of the disengaging hand must neither
// run early nor take effect after the stop. Retire it as a logged cancellation.
bool Runner::take_disengagement(std::vector<Item>& items, double boundary) {
    using Kind = Command::Kind;
    const auto urgent = [&](const Item& i) {
        if (i.read || i.snapshot) return false;
        const auto& c = i.command;
        if (c.kind == Kind::Stop || c.kind == Kind::Pause || c.kind == Kind::Reset) return true;
        if (c.kind == Kind::CancelGoal)
            return !c.reason.empty() || (i.input_wall - boundary) * rate_ + 1e-8 >= 1.;
        return c.kind == Kind::SetGoal &&
            (i.unloading || c.goal.kind == GoalKind::Release || c.goal.kind == GoalKind::LetGo ||
             c.goal.kind == GoalKind::Deactivate ||
             (c.goal.kind == GoalKind::Withdraw && (i.input_wall - boundary) * rate_ + 1e-8 >= 1.));
    };
    const auto stop = std::find_if(mail_.begin(), mail_.end(), urgent);
    if (stop == mail_.end()) return false;
    const auto end = stop->seq;
    const auto& c = stop->command;
    const int slot = c.kind == Kind::CancelGoal ? c.slot : c.kind == Kind::SetGoal ? c.goal.slot : -1;
    auto keep = mail_.begin();
    for (auto it = mail_.begin(); it != stop; ++it) {
        auto& pending = *it;
        const auto& old = pending.command;
        const bool goal = !pending.read && !pending.snapshot && old.kind == Kind::SetGoal;
        const bool cancel = !pending.read && !pending.snapshot && old.kind == Kind::CancelGoal;
        if (slot < 0 || (goal && old.goal.slot == slot) || (cancel && old.slot == slot)) {
            if (goal) pending.cancelledBy = end;
            items.push_back(std::move(pending));
        } else {
            if (keep != it) *keep = std::move(pending);
            ++keep;
        }
    }
    items.push_back(std::move(*stop));
    mail_.erase(keep, std::next(stop));
    return true;
}

void Runner::take_ready(std::vector<Item>& items) {
    // This boundary precedes the tick due at anchor + (revision - anchor_revision) / rate.
    // Keep the rest in sequence, including a release already waiting behind a press. While
    // paying old debt the next tick is due even if the first input is not eligible yet.
    const double boundary = since_start(due());
    // A complete overdue tick would advance a live cutter after key-up. Keep
    // sub-tick input timing and the original four-tick threshold on revision 4.
    const auto stop_debt = unload_on_debt_ ? 1 : InputAdmission::warnTicks;
    while (!mail_.empty()) {
        if (!paused_ && mail_.front().input_wall > boundary) {
            if (!stop_on_debt_) break;
            if (priority_unload_) {
                if (!take_disengagement(items, boundary)) break;
                const auto& taken = items.back().command;
                if (taken.kind == Command::Kind::SetGoal &&
                    (taken.goal.kind == GoalKind::Release || taken.goal.kind == GoalKind::Deactivate)) break;
                continue;
            }
            // A key-up can be seconds in the future on the debt clock. Consume it and any
            // pending motion of that hand together, without sampling an obsolete velocity
            // (e.g. lifting a fine-control modifier just before the direction key).
            // Never advance an exchange, grasp, read or the other hand to make a stop eligible.
            const auto& first = mail_.front().command;
            if (unload_on_debt_ && first.kind == Command::Kind::SetGoal && first.goal.kind == GoalKind::Withdraw &&
                (mail_.front().input_wall - boundary) * rate_ + 1e-8 >= InputAdmission::warnTicks) {
                // A withdrawal is already allowed through the admission gate. Start its
                // ordinary shaft motion now, not after a long timeout on the debt clock.
                items.push_back(std::move(mail_.front()));
                mail_.pop_front();
                continue;
            }
            const int slot = first.kind == Command::Kind::CancelGoal ? first.slot : first.goal.slot;
            auto stop = mail_.begin();
            while (stop != mail_.end() && stop->command.kind == Command::Kind::SetGoal &&
                   stop->command.goal.slot == slot &&
                   (stop->command.goal.kind == GoalKind::Steer || stop->command.goal.kind == GoalKind::Move ||
                    stop->command.goal.kind == GoalKind::Apply)) ++stop;
            if (stop == mail_.end() || stop->command.kind != Command::Kind::CancelGoal ||
                stop->command.slot != slot ||
                (stop->input_wall - boundary) * rate_ + 1e-8 < stop_debt) break;
            // Keep the real input sequence and record the actual applied revision for replay.
            for (auto it = mail_.begin(); it != stop; ++it) items.push_back(std::move(*it));
            mail_.erase(mail_.begin(), stop);
        }
        items.push_back(std::move(mail_.front()));
        mail_.pop_front();
        // A queued key-up must not erase a deliberate one-tick release before it
        // runs. Admission 6 also protects the one-tick power-off operation.
        const auto& last = items.back().command;
        if (unload_on_debt_ && !paused_ && last.kind == Command::Kind::SetGoal &&
            (last.goal.kind == GoalKind::Release || (priority_unload_ && last.goal.kind == GoalKind::Deactivate)) &&
            !mail_.empty() && mail_.front().command.kind == Command::Kind::CancelGoal &&
            mail_.front().command.slot == last.goal.slot &&
            (mail_.front().input_wall - boundary) * rate_ + 1e-8 >= stop_debt) break;
        // Commands behind a resume use the shifted clock, even in the same batch.
        if (real_time_ && timed_inputs_ && items.back().command.kind == Command::Kind::Resume) break;
    }
}

void Runner::stop() {
    if (!real_time_) return;
    {
        std::lock_guard<std::mutex> lock(mail_mu_);
        if (running_) {
            Item item;
            item.seq = ++next_seq_;
            item.command.kind = Command::Kind::Stop;
            mail_.push_back(std::move(item));
            mail_cv_.notify_one();
        }
    }
    if (thread_.joinable() && thread_.get_id() != std::this_thread::get_id()) thread_.join();
}

std::uint64_t Runner::step(std::uint64_t n) {
    if (real_time_) throw std::logic_error("PHYSICS_RUNNER_PACED: step() is for unpaced runners");
    std::lock_guard<std::mutex> single(offline_mu_);
    std::uint64_t ran = 0;
    for (std::uint64_t i = 0; i < n; ++i) {
        std::vector<Item> items;
        {
            std::lock_guard<std::mutex> lock(mail_mu_);
            if (!mail_.empty()) take_ready(items);
        }
        if (apply(items) || paused_) break;
        items.clear();
        take_replayed(items);
        apply(items);
        if (paused_) break;
        run_tick();
        ++ran;
    }
    return ran;
}

Runner::clock::time_point Runner::due() const {
    const double owed = static_cast<double>(revision_.load() - anchor_revision_) / rate_;
    return anchor_ + std::chrono::duration_cast<clock::duration>(std::chrono::duration<double>(owed));
}

Runner::clock::duration Runner::period() const {
    return std::chrono::duration_cast<clock::duration>(std::chrono::duration<double>(1. / rate_));
}

void Runner::loop() {
    thread_id_ = os_thread_id();
    for (;;) {
        std::vector<Item> items;
        {
            std::unique_lock<std::mutex> lock(mail_mu_);
            for (;;) {
                if (!mail_.empty()) {
                    take_ready(items);
                    break;
                }
                if (paused_) {
                    mail_cv_.wait(lock);
                    continue;
                }
                // Tick n is due at anchor + n / rate (n counted from the anchor): owed ticks run back to back.
                const auto next = due() - (fresh_ ? period() : clock::duration{});
                if (clock::now() >= next) break;
                mail_cv_.wait_until(lock, next);
            }
        }
        if (!items.empty()) {
            if (apply(items)) break;
            continue;   // re-check the mailbox, the pause and the due time before ticking
        }
        take_replayed(items);
        apply(items);
        if (!paused_) run_tick();
    }
    {
        std::deque<Item> left;
        {
            std::lock_guard<std::mutex> lock(mail_mu_);
            running_ = false;
            left.swap(mail_);
        }
        // Commands that arrived with or after the stop are not applied; snapshot requests are still answered. A read may post, so the
        // mailbox is free while it runs.
        std::lock_guard<std::mutex> single(offline_mu_);
        for (auto& item : left) {
            if (item.snapshot) item.snapshot->set_value(world_->snapshot());
            if (item.read) answer_read(item);
        }
    }
    {
        std::lock_guard<std::mutex> lock(frame_mu_);
        stopped_ = true;
    }
    frame_cv_.notify_all();
}

void Runner::timed_read(const std::function<void(const World&)>& read, bool paced) {
    const auto start = clock::now();
    std::exception_ptr failure;
    try { read(*world_); } catch (...) { failure = std::current_exception(); }
    const auto end = clock::now();
    using Ms = std::chrono::duration<double, std::milli>;
    const double elapsed = Ms(end-start).count();
    if (paced && !paused_) {
        // Count only the part past the due time. Separate reads do not
        // overlap, and lateness already owed by a previous tick is excluded.
        pendingReadMs_ += elapsed;
        pendingReadLateMs_ += std::max(0., Ms(end - std::max(start,due())).count());
    }
    {
        std::lock_guard<std::mutex> lock(log_mu_);
        ++stats_.worldReads;
        stats_.readMs += elapsed;
        stats_.readMaxMs = std::max(stats_.readMaxMs,elapsed);
    }
    if (failure) std::rethrow_exception(failure);
}

void Runner::answer_read(Item& item) {
    try {
        timed_read(item.read, real_time_ && running_);
        item.read_done->set_value();
    } catch (...) {
        item.read_done->set_exception(std::current_exception());
    }
}

bool Runner::apply(std::vector<Item>& items) {
    bool stop = false, restored = false;
    for (auto& item : items) {
        if (item.snapshot) {
            item.snapshot->set_value(world_->snapshot());
            continue;
        }
        if (item.read) {
            answer_read(item);
            continue;
        }
        if (stop) continue;   // nothing after a stop is applied (or logged)
        auto& c = item.command;
        if (item.cancelledBy) {
            // The requested goal never enters Hands. Publish its terminal
            // outcome, and record the actual world operation for exact replay.
            const int slot = c.goal.slot;
            skipped_goals_.push_back({slot_name(slot), kind_name(c.goal.kind), "cancelled",
                                      "DISENGAGING", item.seq, item.cancelledBy});
            c = {};
            c.kind = Command::Kind::CancelGoal;
            c.slot = slot;
            c.reason = "DISENGAGING";
            item.sample_deadline.reset();
        }
        const auto now = clock::now();
        bool reset = false;
        switch (c.kind) {
            case Command::Kind::SetGoal:
                // Noted in the log, so a replay drops the same dwell and a log without the note replays as it ran.
                if (!dwell_waits_ && world_->hands().over_dwell(c.goal)) c.goal.overDwell = true;
                world_->set_goal(c.goal, item.seq);
                fresh_ |= !on_schedule_ && (c.goal.kind != GoalKind::Apply || c.goal.hasSeconds);
                break;
            case Command::Kind::CancelGoal: world_->cancel_goal(c.slot, item.seq, c.reason); break;
            case Command::Kind::Pause:
                if (!paused_) {
                    paused_ = true;
                    pause_start_ = now;
                    std::lock_guard<std::mutex> lock(log_mu_);
                    paused_at_ = since_start(now);
                }
                break;
            case Command::Kind::Resume: {
                if (timed_inputs_ && !paused_) break;
                clock::duration ahead{};   // a tick that ran early stays paid for
                if (paused_) {
                    paused_ = false;
                    ahead = std::max(ahead, due() - pause_start_ - period());
                    const double paused_for = std::chrono::duration<double>(now - pause_start_).count();
                    std::lock_guard<std::mutex> lock(log_mu_);
                    stats_.pausedWallSeconds += paused_for;
                    paused_at_.reset();
                }
                // Remove only the paused duration. Preserve pre-pause debt and any paid lead.
                if (timed_inputs_) anchor_ += now - pause_start_;
                else {
                    anchor_ = now + ahead;
                    anchor_revision_ = revision_.load();
                }
                pendingReadMs_ = pendingReadLateMs_ = 0.;
                break;
            }
            case Command::Kind::Reset:
                world_->restore(baseline_);
                live_samples_.clear();
                {
                    std::lock_guard<std::mutex> lock(log_mu_);
                    stats_.softRejectedSettles = baselineRejectedSettles_;
                }
                reset = true;
                // The restored fields go out at once (a paused runner publishes them too) and in full.
                publish_fields(revision_.load(), true);
                break;
            case Command::Kind::Stop: stop = true; break;
        }
        if (!c.expiredInputSeq) {
            if (!priority_unload_) last_applied_ = item.seq;
            else if (item.seq == last_applied_ + 1) {
                last_applied_ = item.seq;
                while (applied_ahead_.erase(last_applied_ + 1)) ++last_applied_;
            } else applied_ahead_.insert(item.seq);
        }
        {
            std::lock_guard<std::mutex> lock(log_mu_);
            if (item.sample_deadline)
                live_samples_.push_back({revision_.load(), item.seq, c.goal.slot, *item.sample_deadline});
            log_.push_back({revision_.load(), item.seq, c});
            stats_.commands += 1;
            stats_.resets += reset;
        }
        restored = restored || reset;
    }
    // No tick follows a batch applied while paused, after a reset that left the runner paused or with a stop: report
    // its results (a stop's cancellations too) and the restored hands in a control frame.
    if (paused_ || restored || stop) publish_control();
    return stop;
}

// Record a live expiry at the affected boundary. Never shorten a prior
// command retroactively: a replay can resume at any intermediate snapshot.
// This control belongs to the sample and consumes no new input sequence.
void Runner::expire_samples(double now) {
    const auto revision = revision_.load();
    auto done = [&](const LiveSample& sample) {
        if (revision - sample.revision >= TRACKED_MAX_TICKS) return true;
        if (now < sample.deadline) return false;
        // Negative IDs keep these controls separate from operator input (and -1, no input).
        const auto id = -1 - sample.seq;
        if (world_->cancel_goal(sample.slot, id, TRACKED_EXPIRY)) {
            Command expiry;
            expiry.kind = Command::Kind::CancelGoal;
            expiry.slot = sample.slot;
            expiry.reason = TRACKED_EXPIRY;
            expiry.expiredInputSeq = sample.seq;
            std::lock_guard<std::mutex> lock(log_mu_);
            log_.push_back({revision, id, expiry});
            stats_.commands += 1;
        }
        return true;
    };
    live_samples_.erase(std::remove_if(live_samples_.begin(), live_samples_.end(), done), live_samples_.end());
}

void Runner::run_tick() {
    const auto t0 = clock::now();
    if (!live_samples_.empty()) expire_samples(since_start(t0));
    fresh_ = false;
    TickTiming timing;
    auto previous = t0;
    World::StageObserver completed;
    if (measure_latency_) completed = [&](const Family* family) {
        const auto now = clock::now();
        timing[family ? family->name() : "hands"] += std::chrono::duration<double, std::milli>(now - previous).count();
        previous = now;
    };
    TickResult result = world_->tick(completed);
    const std::uint64_t revision = revision_.load() + 1;
    publish_fields(revision, false);
    const auto t1 = clock::now();
    const double rate = rate_;
    auto frame = std::make_shared<Frame>();
    frame->revision = revision;
    frame->worldTicks = result.ticks;
    frame->simSeconds = result.simSeconds;
    tools_of(*world_, *frame);
    // A control frame can carry the last hand view. Only a new tick emits an injury.
    for (const auto& h : frame->hands)
        if (h.rotaryLoss != HandView::RotaryLoss::None)
            frame->rotaryInjuries.push_back({revision, h.slot, h.instrument, h.rotaryLoss});
    frame->outcomes = std::move(result.outcomes);
    frame->events = std::move(result.events);
    frame->holdEnds = std::move(result.holdEnds);
    if (!skipped_goals_.empty()) {
        frame->events.insert(frame->events.end(), skipped_goals_.begin(), skipped_goals_.end());
        skipped_goals_.clear();
    }
    frame->lastAppliedInputSeq = last_applied_;
    const double workMs = std::chrono::duration<double, std::milli>(t1 - t0).count();
    frame->tickMs = workMs + pendingReadLateMs_;
    if (real_time_) {
        const double wall = std::chrono::duration<double>(t1 - anchor_).count();
        const double sim = static_cast<double>(revision - anchor_revision_) / rate;
        frame->behindTicks = std::max<std::int64_t>(0, static_cast<std::int64_t>(std::floor((wall - sim) * rate)));
    }
    frame->tickStartWall = since_start(t0);
    frame->tickEndWall = since_start(t1);
    frame->paused = paused_;
    frame->serial = ++serial_;
    std::uint64_t fallbacks = 0, rejected = 0, cold = 0, rounds = 0, iterations = 0, settleRejected = 0, awake = 0;
    if (const auto* soft = world_->find<Soft>())
        for (std::size_t i=0; i<soft->region_count(); ++i) {
            const auto& report = soft->report(static_cast<int>(i));
            fallbacks += report.fallback;
            rejected += soft->rejected_settles(static_cast<int>(i));
            cold += static_cast<std::uint64_t>(report.coldRestarts);
            rounds += static_cast<std::uint64_t>(report.rounds);
            iterations += static_cast<std::uint64_t>(report.totalIterations);
            settleRejected += report.settleRejected;
            awake += report.awakeAfterRejectedSettle;
        }
    {
        std::lock_guard<std::mutex> lock(log_mu_);
        stats_.softFallbackTicks += fallbacks != 0;
        stats_.softFallbacks += fallbacks;
        stats_.softRejectedSettles = rejected;
        stats_.softColdRestarts += cold;
        if (real_time_ && timed_inputs_) admission_.observe(frame->behindTicks);
        if (measure_latency_) {
            timing["revision"] = static_cast<double>(revision);
            timing["activeWall"] = frame->tickEndWall - stats_.pausedWallSeconds;
            timing["behindTicks"] = static_cast<double>(frame->behindTicks);
            timing["admissionBlocked"] = admission_.blocked;
            timing["admissionRevision"] = input_admission_revision();
            // Thermal.advance is inside cutting. Keep the historical inclusive
            // family time and expose the subset for exclusive cost tables.
            if (const auto* cutting = world_->find<Cutting>()) timing["thermalMs"] = cutting->timing().heatMs;
            if (const auto* soft = world_->find<Soft>())
                for (std::size_t i = 0; i < soft->region_count(); ++i) {
                    const auto& report = soft->report(static_cast<int>(i));
                    timing["softElements"] += static_cast<double>(report.elements);
                    timing["softRebuilds"] += report.topologyChanged;
                    timing["softTopologyMs"] += report.topologyMs;
                    timing["softContacts"] += report.activeContacts;
                }
            for (const auto& hand : frame->hands) {
                timing[hand.slot + "ReactionN"] = hand.tissueReaction;
                timing[hand.slot + "Inserted"] = hand.inserted;
                timing[hand.slot + "Removed"] = static_cast<double>(hand.removedSubSamples);
            }
            timing["softFallbacks"] = static_cast<double>(fallbacks);
            timing["softRejectedSettles"] = static_cast<double>(rejected);
            // Diagnostics of the failure policy this tick, summed over regions (not state).
            timing["softColdRestarts"] = static_cast<double>(cold);
            timing["softRounds"] = static_cast<double>(rounds);
            timing["softIterations"] = static_cast<double>(iterations);
            timing["softSettleRejected"] = static_cast<double>(settleRejected);
            timing["softAwakeAfterRejectedSettle"] = static_cast<double>(awake);
            timing["tickMs"] = frame->tickMs;
            timing["workMs"] = workMs;
            timing["readMs"] = pendingReadMs_;
            timing["readLateMs"] = pendingReadLateMs_;
            timing["endWall"] = frame->tickEndWall;
            timing["publish"] = std::chrono::duration<double, std::milli>(t1 - previous).count();
            // Diagnostic counts, sampled after the timed tick. A stall without
            // the sleep criterion is never counted as evidence of rest.
            if (const auto* rigid = world_->find<Rigid>()) {
                for (const auto& entry : rigid->bodies()) {
                    const auto& body = entry.second;
                    if (body.instrument.empty()) continue;
                    const auto& impulses = rigid->impulses();
                    const bool contact = rigid->loaded_by_soft(body.id) ||
                        std::any_of(impulses.begin(), impulses.end(), [&](const auto& j) {
                            return j.a == body.id || j.b == body.id;
                        });
                    ++timing[body.asleep ? "releasedAsleep" : contact ? "releasedInContact" : "releasedInFlight"];
                    timing["rigidSoftOverlapMm"] = rigid->soft_overlap();
                    timing["rigidDeepestMm"] = rigid->deepest();
                    timing["rigidStalls"] = static_cast<double>(rigid->stalls());
                }
            }
            timings_.push_back(std::move(timing));
        }
        stats_.ticks = revision;
        stats_.readLateMs += pendingReadLateMs_;
        stats_.readDelayedTicks += pendingReadLateMs_ > 0.;
        pendingReadMs_ = pendingReadLateMs_ = 0.;
        stats_.overruns += frame->tickMs > OVERRUN_MS;
        stats_.maxBehindTicks = std::max(stats_.maxBehindTicks, frame->behindTicks);
        ring_[ring_next_ % TICK_MS_RING] = frame->tickMs;
        ++ring_next_;
        stats_.tickMsMax = std::max(stats_.tickMsMax, frame->tickMs);
        stats_.tickMsMean += (frame->tickMs - stats_.tickMsMean) / static_cast<double>(revision);
    }
    revision_ = revision;
    publish(std::move(frame));
}

void Runner::publish_control() {
    TickResult flushed = world_->flush();
    auto frame = std::make_shared<Frame>();
    frame->revision = revision_.load();
    frame->control = true;
    frame->worldTicks = flushed.ticks;
    frame->simSeconds = flushed.simSeconds;
    tools_of(*world_, *frame);
    frame->outcomes = std::move(flushed.outcomes);
    frame->events = std::move(flushed.events);
    frame->holdEnds = std::move(flushed.holdEnds);
    if (!skipped_goals_.empty()) {
        frame->events.insert(frame->events.end(), skipped_goals_.begin(), skipped_goals_.end());
        skipped_goals_.clear();
    }
    frame->lastAppliedInputSeq = last_applied_;
    frame->tickStartWall = frame->tickEndWall = since_start(clock::now());
    frame->paused = paused_;
    frame->serial = ++serial_;
    publish(std::move(frame));
}

void Runner::publish(std::shared_ptr<Frame> frame) {
    {
        std::lock_guard<std::mutex> lock(frame_mu_);
        if (pose_lane_) {
            frame->poseGeometry = pose_geometry_;
            frame->poseGeneration = pose_generation_;
            if (!frame->control) {
                // Keep each tick's own hands and contact before appending
                // unconsumed event history to the ordinary latest sample.
                if (poses_.size() == 64) poses_.pop_front();
                poses_.push_back(std::make_shared<Frame>(*frame));
            }
        }
        // A reader that was slower than a tick never saw the frame this one replaces. Its outcomes and goal events (a
        // goal's end, an input's effect) are facts a reader must not lose: they join the new frame, in order, so the
        // stream a slow reader gets still holds every event once (a frame itself is only ever the newest state).
        if (frame_ && frame_->serial > delivered_) {
            frame->rotaryInjuries.insert(frame->rotaryInjuries.begin(), frame_->rotaryInjuries.begin(), frame_->rotaryInjuries.end());
            frame->outcomes.insert(frame->outcomes.begin(), frame_->outcomes.begin(), frame_->outcomes.end());
            frame->holdEnds.insert(frame->holdEnds.begin(), frame_->holdEnds.begin(), frame_->holdEnds.end());
            frame->events.insert(frame->events.begin(), frame_->events.begin(), frame_->events.end());
        }
        frame_ = std::move(frame);
    }
    frame_cv_.notify_all();
}

void Runner::publish_fields(std::uint64_t revision, bool full) {
    world_->publish(staging_, revision, full);
    if (pose_lane_) {
        // After a reset the last tick number still names a pre-reset
        // frame. Require the first unit of the new generation.
        if (full) {
            ++pose_generation_;
            pose_geometry_ = revision + 1;
        } else if (staging_.affects_geometry()) {
            pose_geometry_ = revision;
        }
    }
    if (staging_.empty()) return;
    std::lock_guard<std::mutex> lock(frame_mu_);
    fields_.merge(staging_);
    fields_revision_ = revision;
}

std::shared_ptr<const Frame> Runner::wait_sample(std::uint64_t after, double timeout_s, Publication& rows) {
    std::unique_lock<std::mutex> lock(frame_mu_);
    const auto ready = [&] { return frame_ && frame_->serial > after && frame_->revision >= fields_revision_; };
    frame_cv_.wait_for(lock, std::chrono::duration<double>(std::clamp(timeout_s, 0., 86400.)),
                       [&] { return ready() || stopped_; });
    if (!ready()) return {};
    delivered_ = frame_->serial;
    std::swap(rows, fields_);  // flatten after dropping the lock
    return frame_;
}

std::vector<std::shared_ptr<const Frame>> Runner::take_poses(std::uint64_t through_serial) {
    std::vector<std::shared_ptr<const Frame>> result;
    std::lock_guard<std::mutex> lock(frame_mu_);
    result.reserve(poses_.size());
    while (!poses_.empty() && poses_.front()->serial <= through_serial) {
        result.push_back(std::move(poses_.front()));
        poses_.pop_front();
    }
    return result;
}

std::vector<FieldDelta> Runner::take_fields() {
    Publication taken;
    {
        std::lock_guard<std::mutex> lock(frame_mu_);
        std::swap(taken, fields_);
    }
    return taken.take();
}

std::shared_ptr<const Frame> Runner::frame() const {
    std::lock_guard<std::mutex> lock(frame_mu_);
    if (frame_) delivered_ = std::max(delivered_, frame_->serial);
    return frame_;
}

std::shared_ptr<const Frame> Runner::wait_frame(std::uint64_t after_revision, double timeout_s) const {
    std::unique_lock<std::mutex> lock(frame_mu_);
    const auto timeout = std::chrono::duration_cast<clock::duration>(
        std::chrono::duration<double>(std::max(0., std::min(timeout_s, 86400.))));
    frame_cv_.wait_for(lock, timeout, [&] { return (frame_ && frame_->revision > after_revision) || stopped_; });
    if (frame_) delivered_ = std::max(delivered_, frame_->serial);
    return frame_;
}

std::shared_ptr<const Frame> Runner::wait_serial(std::uint64_t after_serial, double timeout_s) const {
    std::unique_lock<std::mutex> lock(frame_mu_);
    const auto timeout = std::chrono::duration_cast<clock::duration>(
        std::chrono::duration<double>(std::max(0., std::min(timeout_s, 86400.))));
    frame_cv_.wait_for(lock, timeout, [&] { return (frame_ && frame_->serial > after_serial) || stopped_; });
    if (frame_) delivered_ = std::max(delivered_, frame_->serial);
    return frame_;
}

std::string Runner::snapshot() {
    if (!real_time_) {
        std::lock_guard<std::mutex> single(offline_mu_);
        return world_->snapshot();
    }
    std::future<std::string> answer;
    {
        std::lock_guard<std::mutex> lock(mail_mu_);
        if (running_) {
            Item item;
            item.snapshot = std::make_shared<std::promise<std::string>>();
            answer = item.snapshot->get_future();
            mail_.push_back(std::move(item));
            mail_cv_.notify_one();
        }
    }
    if (answer.valid()) return answer.get();
    std::lock_guard<std::mutex> single(offline_mu_);
    return world_->snapshot();
}

void Runner::read_world(const std::function<void(const World&)>& read) {
    if (!real_time_) {
        std::lock_guard<std::mutex> single(offline_mu_);
        timed_read(read,false);
        return;
    }
    std::future<void> done;
    {
        std::lock_guard<std::mutex> lock(mail_mu_);
        if (running_) {
            Item item;
            item.read = read;
            item.read_done = std::make_shared<std::promise<void>>();
            done = item.read_done->get_future();
            mail_.push_back(std::move(item));
            mail_cv_.notify_one();
        }
    }
    if (done.valid()) return done.get();
    std::lock_guard<std::mutex> single(offline_mu_);
    timed_read(read,false);
}

std::vector<LoggedCommand> Runner::command_log() const {
    std::lock_guard<std::mutex> lock(log_mu_);
    return log_;
}

std::vector<Runner::TickTiming> Runner::take_timings() {
    std::vector<TickTiming> rows;
    std::lock_guard<std::mutex> lock(log_mu_);
    rows.swap(timings_);
    return rows;
}

Stats Runner::stats() const {
    std::lock_guard<std::mutex> lock(log_mu_);
    Stats s = stats_;
    const std::size_t n = std::min(ring_next_, TICK_MS_RING);
    s.recentTickMs.reserve(n);
    for (std::size_t i = ring_next_ - n; i < ring_next_; ++i) s.recentTickMs.push_back(ring_[i % TICK_MS_RING]);
    s.tickMsP50 = percentile(s.recentTickMs, .5);
    s.tickMsP95 = percentile(s.recentTickMs, .95);
    s.wallSeconds = since_start(clock::now());
    s.simSeconds = static_cast<double>(s.ticks) / rate_;
    s.pythonEntries = 0;
    return s;
}

}  // namespace resectionlab::physics
