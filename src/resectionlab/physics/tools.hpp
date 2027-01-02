// Immutable instrument assemblies, local millimetres with +Z toward tissue. All posed rows stay in part order.
#pragma once

#include <array>
#include <cstdint>
#include <optional>
#include <string>
#include <vector>

#include "math.hpp"

namespace resectionlab::physics {

struct Capsule;  // grid.hpp
struct Pose;     // hands.hpp
class Writer;

// Published byte codes: append only. Names and physical classifications live together in tools.cpp.
enum class Role : std::uint8_t { Working, Shaft };
enum class Form : std::uint8_t {
    Shaft, Chuck, FlutedBurr, SideCutter, GuardPost, GuardFoot, BladeHeel, BladePoint, AspirationLumen,
    FlatAnnularTip, SuctionLumen, IrrigationNozzle, Pivot, ScissorEdge, BluntToe, PaddleStrip, BluntHook,
    ProbeTip, DriverBit, InsulatedArm, Electrode, ForcepsArm, SerratedJaw, GrippingCup, FineJaw, ClipSeat,
    DressingJaw, NeedleJaw, ProximalShank, LeverArm, FingerLoop, SpringGrip, AngledNeck, ValveGrip,
    MotorHandpiece, UltrasonicHandpiece, FlatHandle, PencilGrip, DriverGrip, Count
};
enum class ToolFlag : std::uint8_t { Blunt, SharpEdge, RotaryCutter, Electrode, Jaw, Suction, Irrigation };
Role tool_role(const std::string& name);
Form tool_form(const std::string& name);
const char* role_name(Role role);
const char* form_name(Form form);
ToolFlag tool_flag(Form form);
const char* flag_name(ToolFlag flag);

struct ToolPart {
    Vec3 a0, a1, b0, b1;  // a(x) = a0 + x*a1, likewise b, x the opening in mm
    double radius;
    Role role;
    Form form;
};

// Exact finite cylinder, axis from start to the flat distal face at end. Revision 2 has a closed bore for contact.
struct Tube {
    Vec3 start, end;
    double innerRadius, outerRadius;
    bool openBore;
    double length() const { return norm(end - start); }
};

struct ToolShape {
    std::string instrument, profileId;
    std::vector<ToolPart> parts;
    std::size_t distalCount = 0;  // the prefix up to the handle assembly
    double minAperture = 0., maxAperture = 0., defaultAperture = 0.;
    std::optional<Tube> flatTube, suctionMouth;
    // ``edgeSplitRevision`` 2 (cutting.hpp 1b): the sharp parts are a thin sheet in their own plane, half this thick at the edge
    // and wider by this much per mm behind it. Derived from the instrument's declared numbers, so not archived.
    double splitEdgeMm = 0., splitSlope = 0.;
    bool splits() const { return splitEdgeMm > 0.; }
    void validate() const;
    void save(Writer& w) const;
};

std::vector<Capsule> posed(const ToolShape& shape, const Pose& pose, double aperture);
Tube posed(const Tube& tube, const Pose& pose);
// A circular throat between the ram and its fixed shoe. The endpoints
// give the two opposed faces of a finite cylinder, in admitted world mm.
Capsule punch_throat(const ToolShape& shape, const Pose& pose, double opening);
std::vector<Capsule> swept(const ToolShape& shape, const Pose& start, const Pose& end, double prior, double aperture);
// Minimum signed capsule clearance in mm, +infinity for an empty set. Exact tube tests are separate.
double tool_distance(const std::vector<Capsule>& left, const std::vector<Capsule>& right);

struct ToolRows {
    std::vector<std::array<double, 7>> capsules;
    std::vector<std::array<std::uint8_t, 2>> codes;  // role, form
    void assign(const ToolShape& shape, const std::vector<Capsule>& parts, std::size_t count);
};

}  // namespace resectionlab::physics
