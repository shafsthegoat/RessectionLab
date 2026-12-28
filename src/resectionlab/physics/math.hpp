// Small vector and quaternion arithmetic of the native physics world.
//
// Millimetres and seconds in the patient RAS+ frame; quaternions are xyzw as in the Python state. Every function
// mirrors the NumPy expression of its Python reference (surgical_live_loop._rotate, _unit, _qmul, _arc, _turn)
// operation by operation, so the results agree to rounding (the recipe forbids fused multiply-add).
#pragma once

#include <algorithm>
#include <cmath>

#if defined(_MSC_VER) && !defined(__clang__)
#include <intrin.h>
// The GCC/Clang bit builtins this world uses; as there, the argument of a ctz is never zero.
inline int __builtin_ctzll(unsigned long long v) { unsigned long i; _BitScanForward64(&i, v); return static_cast<int>(i); }
inline int __builtin_ctz(unsigned v) { return __builtin_ctzll(v); }
inline int __builtin_popcountll(unsigned long long v) { return static_cast<int>(__popcnt64(v)); }
#endif

namespace resectionlab::physics {

struct Vec3 {
    double x = 0., y = 0., z = 0.;
};

struct Quat {
    double x = 0., y = 0., z = 0., w = 1.;
};

inline Vec3 operator+(Vec3 a, Vec3 b) { return {a.x + b.x, a.y + b.y, a.z + b.z}; }
inline Vec3 operator-(Vec3 a, Vec3 b) { return {a.x - b.x, a.y - b.y, a.z - b.z}; }
inline Vec3 operator*(Vec3 a, double s) { return {a.x * s, a.y * s, a.z * s}; }
inline Vec3 operator*(double s, Vec3 a) { return {s * a.x, s * a.y, s * a.z}; }
inline double dot(Vec3 a, Vec3 b) { return a.x * b.x + a.y * b.y + a.z * b.z; }
inline Vec3 cross(Vec3 a, Vec3 b) {
    return {a.y * b.z - a.z * b.y, a.z * b.x - a.x * b.z, a.x * b.y - a.y * b.x};
}
inline double norm(Vec3 a) { return std::sqrt(dot(a, a)); }
inline bool any_nonzero(Vec3 a) { return a.x != 0. || a.y != 0. || a.z != 0.; }

inline double dot(Quat a, Quat b) { return a.x * b.x + a.y * b.y + a.z * b.z + a.w * b.w; }
inline Quat operator-(Quat a) { return {-a.x, -a.y, -a.z, -a.w}; }
inline double norm(Quat a) { return std::sqrt(dot(a, a)); }

// v + 2 u x (u x v + w v): the rotation of ``v`` by unit quaternion ``q``.
inline Vec3 rotate(Quat q, Vec3 v) {
    const Vec3 u{q.x, q.y, q.z};
    return v + 2. * cross(u, cross(u, v) + q.w * v);
}

// q / max|q|, then / its norm (the scaling first keeps tiny and huge inputs finite). A zero input gives NaN, as the
// reference does; callers refuse a zero quaternion before it reaches here.
inline Quat unit(Quat q) {
    const double m = std::max(std::max(std::fabs(q.x), std::fabs(q.y)), std::max(std::fabs(q.z), std::fabs(q.w)));
    q = {q.x / m, q.y / m, q.z / m, q.w / m};
    const double n = norm(q);
    return {q.x / n, q.y / n, q.z / n, q.w / n};
}

inline Vec3 unit(Vec3 v) {
    const double m = std::max(std::max(std::fabs(v.x), std::fabs(v.y)), std::fabs(v.z));
    v = {v.x / m, v.y / m, v.z / m};
    const double n = norm(v);
    return {v.x / n, v.y / n, v.z / n};
}

inline Quat qmul(Quat a, Quat b) {
    return {a.w * b.x + a.x * b.w + a.y * b.z - a.z * b.y, a.w * b.y - a.x * b.z + a.y * b.w + a.z * b.x,
            a.w * b.z + a.x * b.y - a.y * b.x + a.z * b.w, a.w * b.w - a.x * b.x - a.y * b.y - a.z * b.z};
}

// The shortest rotation taking unit vector ``u`` to unit vector ``v``.
inline Quat arc(Vec3 u, Vec3 v) {
    const double c = dot(u, v);
    if (c < -1. + 1e-9) {
        Vec3 axis = cross(u, {1., 0., 0.});
        if (norm(axis) < 1e-6) axis = cross(u, {0., 1., 0.});
        const Vec3 a = unit(axis);
        return {a.x, a.y, a.z, 0.};
    }
    const Vec3 w = cross(u, v);
    return unit(Quat{w.x, w.y, w.z, 1. + c});
}

struct Turn {
    Quat q;
    double angle = 0.;
};

// ``q0`` turned toward ``q1`` by at most ``max_angle`` radians along the shortest arc, and the angle turned.
inline Turn turn_toward(Quat q0, Quat q1, double max_angle) {
    q0 = unit(q0);
    q1 = unit(q1);
    double d = dot(q0, q1);
    if (d < 0) {
        q1 = -q1;
        d = -d;
    }
    const double angle = 2. * std::acos(std::min(1., d));
    if (angle <= max_angle) return {q1, angle};
    const double half = angle / 2., t = max_angle / angle;
    const double a = std::sin((1. - t) * half), b = std::sin(t * half), s = std::sin(half);
    const Quat mixed{(a * q0.x + b * q1.x) / s, (a * q0.y + b * q1.y) / s, (a * q0.z + b * q1.z) / s,
                     (a * q0.w + b * q1.w) / s};
    return {unit(mixed), max_angle};
}

}  // namespace resectionlab::physics
