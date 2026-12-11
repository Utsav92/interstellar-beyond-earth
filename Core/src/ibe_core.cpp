// Shared simulation core. See ibe_core.h for frame and unit conventions.
//
// Approximations (documented in Documentation/PHYSICS.md):
//  * Relative orbital motion uses the linearised Clohessy-Wiltshire equations
//    about a circular 420 km orbit.
//  * Fixed-step semi-implicit Euler. Rigid body with diagonal inertia.
//  * Collision shapes: ship = spheres, station = axis-aligned boxes.
//  * Dry mass is constant; thrust is not throttled by tank pressure.
#include "../include/ibe_core.h"

#include <algorithm>
#include <cmath>
#include <cstdio>
#include <cstring>
#include <cctype>
#include <string>

namespace {

constexpr uint32_t kVersion = 1;
constexpr double kPi = 3.14159265358979323846;
constexpr double kMu = 3.986004418e14;              // m^3/s^2
constexpr double kOrbitRadius = 6371000.0 + 420000.0;
const double kN = std::sqrt(kMu / (kOrbitRadius * kOrbitRadius * kOrbitRadius)); // rad/s
constexpr double kG0 = 9.80665;
constexpr double kDryMass = 7600.0;
constexpr double kRcsForce = 1600.0;                // N per axis
constexpr double kMainForce = 12000.0;              // N
constexpr double kRcsIsp = 290.0, kMainIsp = 320.0;
constexpr double kTorque = 1500.0;                  // N m per axis
const IbeVec3 kInertia = {18000, 20000, 12000};     // kg m^2
constexpr double kPortOffset = 4.0;                 // docking port ahead of centre
constexpr double kHullRadius = 2.5;
constexpr double kEvaThrustAccel = 0.35;            // m/s^2
constexpr double kEvaMaxSpeed = 1.2;
constexpr double kReach = 2.0;
constexpr double kTether = 30.0;
constexpr double kCrewRadius = 0.5;

struct Box { IbeVec3 c, h; };
const Box kStation[] = {
    {{0, 0, -8}, {2.5, 2.5, 8}},       // pressurised hub (port face at z = 0)
    {{0, 0, -14}, {22, 0.5, 0.5}},     // truss
    {{16, 0, -14}, {5, 10, 0.2}},      // solar array +X
    {{-16, 0, -14}, {5, 10, 0.2}},     // solar array -X
    {{0, -3.2, -5}, {1.2, 0.8, 1.2}},  // observation cupola
    {{0, 3.7, -12.5}, {0.2, 1.2, 0.2}} // antenna mast
};
struct Ball { IbeVec3 c; double r; };
const Ball kDebris[] = {
    {{9, 3, 55}, 1.2}, {{-11, -4, 80}, 1.6}, {{4, -9, 110}, 1.0}, {{-7, 8, 40}, 0.8}
};

// ---- vector helpers -------------------------------------------------------
IbeVec3 add(IbeVec3 a, IbeVec3 b) { return {a.x + b.x, a.y + b.y, a.z + b.z}; }
IbeVec3 sub(IbeVec3 a, IbeVec3 b) { return {a.x - b.x, a.y - b.y, a.z - b.z}; }
IbeVec3 mul(IbeVec3 a, double k) { return {a.x * k, a.y * k, a.z * k}; }
double dot(IbeVec3 a, IbeVec3 b) { return a.x * b.x + a.y * b.y + a.z * b.z; }
double len(IbeVec3 a) { return std::sqrt(dot(a, a)); }
IbeVec3 cross(IbeVec3 a, IbeVec3 b) {
    return {a.y * b.z - a.z * b.y, a.z * b.x - a.x * b.z, a.x * b.y - a.y * b.x};
}
double clamp(double v, double lo, double hi) { return std::min(hi, std::max(lo, v)); }
double unit(double v) { return std::isfinite(v) ? clamp(v, -1, 1) : 0; }
IbeVec3 unit3(IbeVec3 v) { return {unit(v.x), unit(v.y), unit(v.z)}; }
IbeVec3 limit(IbeVec3 v, double m) { double l = len(v); return l > m && l > 0 ? mul(v, m / l) : v; }

IbeVec3 rot(IbeQuat q, IbeVec3 v) {
    IbeVec3 u = {q.x, q.y, q.z};
    IbeVec3 t = mul(cross(u, v), 2);
    return add(add(v, mul(t, q.w)), cross(u, t));
}
IbeQuat conj(IbeQuat q) { return {-q.x, -q.y, -q.z, q.w}; }
void integrate(IbeQuat &q, IbeVec3 w, double dt) {
    IbeQuat d = {
        q.w * w.x + q.y * w.z - q.z * w.y,
        q.w * w.y + q.z * w.x - q.x * w.z,
        q.w * w.z + q.x * w.y - q.y * w.x,
        -q.x * w.x - q.y * w.y - q.z * w.z};
    q.x += 0.5 * d.x * dt; q.y += 0.5 * d.y * dt; q.z += 0.5 * d.z * dt; q.w += 0.5 * d.w * dt;
    double n = std::sqrt(q.x * q.x + q.y * q.y + q.z * q.z + q.w * q.w);
    q.x /= n; q.y /= n; q.z /= n; q.w /= n;
}
// Rotation vector (body frame) that would bring the attitude to identity.
IbeVec3 attitudeError(IbeQuat q) {
    IbeQuat e = conj(q);
    if (e.w < 0) e = {-e.x, -e.y, -e.z, -e.w};
    IbeVec3 v = {e.x, e.y, e.z};
    double s = len(v);
    if (s < 1e-9) return {0, 0, 0};
    return mul(v, 2 * std::atan2(s, e.w) / s);
}

IbeVec3 cwAccel(IbeVec3 p, IbeVec3 v) {
    return {-kN * kN * p.x,
            3 * kN * kN * p.y - 2 * kN * v.z,
            2 * kN * v.y};
}

// Push a sphere out of a box; returns impact speed along the normal (>0 on hit).
double resolveBox(IbeVec3 &p, IbeVec3 &v, double r, const Box &b, double restitution) {
    IbeVec3 d = sub(p, b.c);
    IbeVec3 q = {clamp(d.x, -b.h.x, b.h.x), clamp(d.y, -b.h.y, b.h.y), clamp(d.z, -b.h.z, b.h.z)};
    IbeVec3 n = sub(d, q);
    double dist = len(n);
    if (dist >= r) return 0;
    if (dist < 1e-6) {  // centre inside the box: leave by the nearest face
        double px = b.h.x - std::fabs(d.x), py = b.h.y - std::fabs(d.y), pz = b.h.z - std::fabs(d.z);
        if (px <= py && px <= pz) n = {d.x < 0 ? -1.0 : 1.0, 0, 0};
        else if (py <= pz) n = {0, d.y < 0 ? -1.0 : 1.0, 0};
        else n = {0, 0, d.z < 0 ? -1.0 : 1.0};
        p = add(p, mul(n, std::min(px, std::min(py, pz)) + r));
    } else {
        n = mul(n, 1 / dist);
        p = add(p, mul(n, r - dist));
    }
    double vn = dot(v, n);
    if (vn < 0) { v = sub(v, mul(n, (1 + restitution) * vn)); return -vn; }
    return 0;
}

void damage(IbeSim &s, double speed) {
    if (speed < 0.05) return;
    s.hull = std::max(0.0, s.hull - 0.12 * speed * speed - 0.01);
    s.events |= IBE_EVT_COLLISION;
}

void fail(IbeSim &s, IbeFailure f) {
    if (s.status != IBE_STATUS_ACTIVE) return;
    s.status = IBE_STATUS_FAILED;
    s.failure = f;
    s.autopilot = 0; s.aiPilot = 0;
    s.events |= IBE_EVT_FAILED;
}

// Guidance shared by the autopilot and the bot: returns body-frame commands.
void guidance(const IbeSim &s, IbeInput &out) {
    IbeVec3 port = add(s.pos, rot(s.att, {0, 0, -kPortOffset}));
    IbeVec3 e = attitudeError(s.att);
    IbeVec3 r = sub(mul(e, 0.6), mul(s.omega, 3.0));
    out.rotate = {unit(r.x * 4), unit(r.y * 4), unit(r.z * 4)};

    double lat = std::hypot(port.x, port.y);
    IbeVec3 want = {clamp(-port.x * 0.08, -0.6, 0.6), clamp(-port.y * 0.08, -0.6, 0.6), 0};
    // Hold at 20 m until centred and aligned, then creep in.
    bool aligned = lat < 0.15 && len(e) < 0.04 && std::hypot(s.vel.x, s.vel.y) < 0.06;
    double hold = (aligned || port.z < 18) ? 0.0 : 20.0;
    double dz = port.z - hold;
    double speed = hold > 0 ? clamp(dz * 0.05, -0.5, 1.6) : clamp(0.05 + port.z * 0.025, 0.12, 0.8);
    if (port.z < 18 && lat > 0.6 + port.z * 0.1) speed = -0.2; // back off and re-centre
    want.z = -speed;
    IbeVec3 a = sub(mul(sub(want, s.vel), 1.2), cwAccel(s.pos, s.vel));
    IbeVec3 body = rot(conj(s.att), a);
    double scale = (kDryMass + s.fuel) / kRcsForce;
    out.translate = unit3(mul(body, scale));
    out.throttle = 0;
}

void stepShip(IbeSim &s, const IbeInput &raw, double dt) {
    IbeInput in = raw;
    in.translate = unit3(in.translate);
    in.rotate = unit3(in.rotate);
    in.throttle = clamp(std::isfinite(in.throttle) ? in.throttle : 0, 0, 1);

    s.thrustLevel = 0; s.rcsLevel = 0;
    if (s.docked) { s.vel = {0, 0, 0}; s.omega = {0, 0, 0}; return; }

    bool control = s.power && s.fuel > 0 && s.location == IBE_LOC_COCKPIT;
    if (s.autopilot) {
        if (control && s.nav && s.targetLocked) guidance(s, in);
        else s.autopilot = 0;
    }
    if (s.aiPilot && !(control && s.nav && s.targetLocked)) s.aiPilot = 0;
    double mass = kDryMass + s.fuel;
    IbeVec3 force = {0, 0, 0}, torque = {0, 0, 0};
    double rcsUse = 0;
    if (control) {
        IbeVec3 t = in.translate, r = in.rotate;
        bool raw = s.autopilot || s.aiPilot;
        if (!raw && s.mode == IBE_MODE_ARCADE) {
            // sticks command velocity / rate; hands off means "hold still"
            IbeVec3 wantV = rot(s.att, mul(t, 1.5));
            IbeVec3 bodyErr = rot(conj(s.att), sub(wantV, s.vel));
            t = unit3(mul(bodyErr, mass / kRcsForce * 1.5));
            IbeVec3 wantW = mul(r, 0.2);
            r = unit3(mul(sub(wantW, s.omega), 12));
        } else if (!raw && s.stabilise && s.mode != IBE_MODE_SIMULATION) {
            // rate damping on the axes the pilot is not using
            if (r.x == 0) r.x = unit(-s.omega.x * 12);
            if (r.y == 0) r.y = unit(-s.omega.y * 12);
            if (r.z == 0) r.z = unit(-s.omega.z * 12);
        }
        force = rot(s.att, mul(t, kRcsForce));
        torque = mul(r, kTorque);
        rcsUse = std::fabs(t.x) + std::fabs(t.y) + std::fabs(t.z)
               + 0.25 * (std::fabs(r.x) + std::fabs(r.y) + std::fabs(r.z));
        s.rcsLevel = clamp(rcsUse, 0, 1);
        if (s.engineArmed && in.throttle > 0) {
            force = add(force, rot(s.att, {0, 0, -kMainForce * in.throttle}));
            s.thrustLevel = in.throttle;
        }
        double flow = rcsUse * kRcsForce / (kRcsIsp * kG0) + s.thrustLevel * kMainForce / (kMainIsp * kG0);
        s.fuel = std::max(0.0, s.fuel - flow * dt * s.params.resourceDrain);
    }

    IbeVec3 acc = add(mul(force, 1 / mass), cwAccel(s.pos, s.vel));
    s.vel = add(s.vel, mul(acc, dt));
    s.pos = add(s.pos, mul(s.vel, dt));

    // Euler's equations, diagonal inertia
    IbeVec3 w = s.omega;
    IbeVec3 Iw = {kInertia.x * w.x, kInertia.y * w.y, kInertia.z * w.z};
    IbeVec3 net = sub(torque, cross(w, Iw));
    s.omega = add(w, mul({net.x / kInertia.x, net.y / kInertia.y, net.z / kInertia.z}, dt));
    integrate(s.att, s.omega, dt);

    // ---- docking contact ----
    IbeVec3 nose = rot(s.att, {0, 0, -kPortOffset});
    IbeVec3 port = add(s.pos, nose);
    if (port.z <= 0 && port.z > -1.5 && std::hypot(port.x, port.y) < 1.5) {
        IbeDocking d = ibe_docking(&s);
        int reason = 0;
        if (!s.power) reason = 7;
        else if (std::hypot(port.x, port.y) > s.params.dockMaxOffset) reason = 1;
        else if (d.axialSpeed > s.params.dockMaxAxialSpeed) reason = 2;
        else if (d.axialSpeed < s.params.dockMinAxialSpeed) reason = 3;
        else if (d.lateralSpeed > s.params.dockMaxLateralSpeed) reason = 4;
        else if (d.angleDeg > s.params.dockMaxAngleDeg) reason = 5;
        else if (d.rateDeg > s.params.dockMaxRateDeg) reason = 6;
        if (reason == 0) {
            s.docked = 1; s.autopilot = 0; s.aiPilot = 0; s.contactReason = 0;
            s.att = {0, 0, 0, 1}; s.omega = {0, 0, 0}; s.vel = {0, 0, 0};
            s.pos = {0, 0, kPortOffset};
            s.events |= IBE_EVT_DOCKED;
        } else {
            s.contactReason = reason;
            s.events |= IBE_EVT_CONTACT_REJECTED;
            double impact = std::max(0.0, -s.vel.z);
            if (impact > s.params.dockMaxAxialSpeed) damage(s, impact);
            s.vel.z = std::max(0.08, impact * 0.5);   // spring ring pushes back
            s.pos.z += -port.z + 0.02;
        }
        return;
    }

    // ---- structural collisions: nose and hull spheres ----
    for (const Box &b : kStation) {
        double hit = resolveBox(s.pos, s.vel, kHullRadius, b, 0.3);
        IbeVec3 tip = add(s.pos, rot(s.att, {0, 0, -kPortOffset + 0.4}));
        bool inCorridor = std::hypot(tip.x, tip.y) < 1.5 && tip.z > -0.5;
        if (!inCorridor) {
            IbeVec3 moved = tip;
            double h2 = resolveBox(moved, s.vel, 0.4, b, 0.3);
            s.pos = add(s.pos, sub(moved, tip));
            hit = std::max(hit, h2);
        }
        damage(s, hit);
    }
    for (const Ball &d : kDebris) {
        IbeVec3 n = sub(s.pos, d.c);
        double dist = len(n), reach = d.r + kHullRadius;
        if (dist < reach && dist > 1e-6) {
            n = mul(n, 1 / dist);
            s.pos = add(s.pos, mul(n, reach - dist));
            double vn = dot(s.vel, n);
            if (vn < 0) { s.vel = sub(s.vel, mul(n, 1.4 * vn)); damage(s, -vn); }
        }
    }
}

void stepCrew(IbeSim &s, const IbeInput &raw, double dt) {
    IbeVec3 t = unit3(raw.translate);
    s.crewYaw = std::remainder(s.crewYaw + unit(raw.rotate.y) * 0.9 * dt, 2 * kPi);
    double cy = std::cos(s.crewYaw), sy = std::sin(s.crewYaw);
    IbeVec3 wish = {t.x * cy + t.z * sy, t.y, -t.x * sy + t.z * cy};

    if (s.location == IBE_LOC_STATION) {
        // handrail-assisted movement inside the module
        s.crewVel = mul(wish, 1.4);
        s.crewPos = add(s.crewPos, mul(s.crewVel, dt));
        s.crewPos = {clamp(s.crewPos.x, -1.8, 1.8), clamp(s.crewPos.y, -1.3, 1.3),
                     clamp(s.crewPos.z, -14.5, -0.6)};
        return;
    }

    IbeVec3 acc = mul(limit(wish, 1), kEvaThrustAccel);
    bool jets = s.suitBattery > 0;
    if (s.emergencyReturn) {
        IbeVec3 goal = ibe_airlock_outside();
        IbeVec3 want = limit(mul(sub(goal, s.crewPos), 0.4), 1.0);
        // route over or under the hub instead of through it
        if (s.crewPos.x < 3.2 && std::fabs(s.crewPos.y) < 3.4 && s.crewPos.z < 0.8)
            want = {0.2, s.crewPos.y >= 0 ? 0.8 : -0.8, 0};
        else if (s.crewPos.x < 3.2 && len(sub(goal, s.crewPos)) > 2)
            want = {0.9, 0, 0};
        acc = limit(mul(sub(want, s.crewVel), 2), kEvaThrustAccel * 1.5);
    } else if (!jets) {
        acc = {0, 0, 0};
    } else if (len(wish) < 0.05 && s.stabilise) {
        acc = limit(mul(s.crewVel, -2), kEvaThrustAccel);
    }
    s.suitBattery = std::max(0.0, s.suitBattery - len(acc) * dt * 0.004 * s.params.resourceDrain);
    s.crewVel = limit(add(s.crewVel, mul(add(acc, cwAccel(s.crewPos, s.crewVel)), dt)), kEvaMaxSpeed);
    s.crewPos = add(s.crewPos, mul(s.crewVel, dt));

    for (const Box &b : kStation) resolveBox(s.crewPos, s.crewVel, kCrewRadius, b, 0.1);
    if (s.docked)  // the docked ship is also solid
        resolveBox(s.crewPos, s.crewVel, kCrewRadius, {{0, 0, 4}, {2.2, 2.2, 4}}, 0.1);

    // safety tether to the airlock
    IbeVec3 d = sub(s.crewPos, ibe_airlock_outside());
    double dist = len(d);
    if (dist > kTether) {
        IbeVec3 n = mul(d, 1 / dist);
        s.crewPos = add(ibe_airlock_outside(), mul(n, kTether));
        double vn = dot(s.crewVel, n);
        if (vn > 0) s.crewVel = sub(s.crewVel, mul(n, vn));
    }
    if (s.emergencyReturn && len(sub(s.crewPos, ibe_airlock_outside())) < 1.0) {
        s.emergencyReturn = 0;
        s.crewVel = {0, 0, 0};
    }
}

void stepTasks(IbeSim &s, const IbeInput &in, double dt) {
    uint32_t candidate = 0;
    double duration = 2;
    auto near = [&](uint32_t task) { return len(sub(s.crewPos, ibe_task_position(task))) < kReach; };
    if (s.location == IBE_LOC_STATION) {
        if (!(s.tasks & IBE_TASK_DATA) && near(IBE_TASK_DATA)) { candidate = IBE_TASK_DATA; duration = 3; }
    } else if (s.location == IBE_LOC_EVA) {
        if (!(s.tasks & IBE_TASK_PART) && near(IBE_TASK_PART)) { candidate = IBE_TASK_PART; duration = 0.5; }
        else if (!(s.tasks & IBE_TASK_COLLAR) && near(IBE_TASK_COLLAR)) candidate = IBE_TASK_COLLAR;
        else if (!(s.tasks & IBE_TASK_ANTENNA) && (s.tasks & IBE_TASK_PART) && near(IBE_TASK_ANTENNA)) { candidate = IBE_TASK_ANTENNA; duration = 3; }
        else if (!(s.tasks & IBE_TASK_ARRAY) && near(IBE_TASK_ARRAY)) { candidate = IBE_TASK_ARRAY; duration = 3; }
    }
    if (!candidate || !in.interact || s.emergencyReturn) {
        s.taskProgress = 0; s.taskActive = 0;
        return;
    }
    if ((uint32_t)s.taskActive != candidate) { s.taskActive = (int32_t)candidate; s.taskProgress = 0; }
    s.taskProgress += dt / duration;
    if (s.taskProgress >= 1) {
        s.tasks |= candidate;
        s.taskProgress = 0; s.taskActive = 0;
        s.events |= IBE_EVT_ITEM;
    }
}

void evaluateObjectives(IbeSim &s, double dt) {
    IbeDocking d = ibe_docking(&s);
    bool alignedNow = d.range < 30 && std::hypot(d.offsetX, d.offsetY) < 0.6 && d.angleDeg < s.params.dockMaxAngleDeg;
    s.alignHold = alignedNow ? s.alignHold + dt : 0;
    const uint32_t evaAll = IBE_TASK_PART | IBE_TASK_COLLAR | IBE_TASK_ANTENNA | IBE_TASK_ARRAY;
    while (true) {
        int i = ibe_current_objective(&s);
        bool done = false;
        switch (i) {
            case 0: done = s.power; break;
            case 1: done = s.nav; break;
            case 2: done = s.targetLocked; break;
            case 3: done = s.docked || d.range < 30; break;
            case 4: done = s.docked || s.alignHold > 1.5; break;
            case 5: done = s.docked; break;
            case 6: done = s.location != IBE_LOC_COCKPIT; break;
            case 7: done = s.tasks & IBE_TASK_DATA; break;
            case 8: done = (s.tasks & evaAll) == evaAll; break;
            case 9: done = s.location == IBE_LOC_COCKPIT; break;
            default: break;
        }
        if (!done) break;
        s.objectives |= 1u << i;
        s.events |= IBE_EVT_OBJECTIVE;
    }
    if (ibe_current_objective(&s) == IBE_OBJECTIVE_COUNT && s.status == IBE_STATUS_ACTIVE) {
        s.status = IBE_STATUS_SUCCESS;
        double fuelFrac = s.params.fuelStart > 0 ? s.fuel / s.params.fuelStart : 0;
        double timeFrac = clamp(1 - s.time / s.params.timeLimitSec, 0, 1);
        s.score = (int32_t)std::lround(1000 + 600 * fuelFrac + 400 * timeFrac + 500 * s.hull);
        s.events |= IBE_EVT_SUCCESS;
    }
}

bool say(char *why, int n, const char *text) {
    if (why && n > 0) std::snprintf(why, (size_t)n, "%s", text);
    return true;
}
bool deny(char *why, int n, const char *text) { say(why, n, text); return false; }

}  // namespace

extern "C" {

void ibe_default_params(IbeParams *p) {
    *p = IbeParams{};
    p->dockMaxOffset = 0.25; p->dockMaxAxialSpeed = 0.30; p->dockMinAxialSpeed = 0.02;
    p->dockMaxLateralSpeed = 0.10; p->dockMaxAngleDeg = 5; p->dockMaxRateDeg = 1.0;
    p->fuelStart = 120; p->oxygenStartSec = 3600; p->timeLimitSec = 1200; p->resourceDrain = 1;
    p->startX = 12; p->startY = -6; p->startZ = 150;
}

bool ibe_set_param(IbeParams *p, const char *name, double v) {
    struct { const char *n; double *f; } table[] = {
        {"dockMaxOffset", &p->dockMaxOffset}, {"dockMaxAxialSpeed", &p->dockMaxAxialSpeed},
        {"dockMinAxialSpeed", &p->dockMinAxialSpeed}, {"dockMaxLateralSpeed", &p->dockMaxLateralSpeed},
        {"dockMaxAngleDeg", &p->dockMaxAngleDeg}, {"dockMaxRateDeg", &p->dockMaxRateDeg},
        {"fuelStart", &p->fuelStart}, {"oxygenStartSec", &p->oxygenStartSec},
        {"timeLimitSec", &p->timeLimitSec}, {"resourceDrain", &p->resourceDrain},
        {"startX", &p->startX}, {"startY", &p->startY}, {"startZ", &p->startZ}};
    for (auto &e : table)
        if (name && std::strcmp(name, e.n) == 0 && std::isfinite(v)) { *e.f = v; return true; }
    return false;
}

void ibe_reset(IbeSim *s, const IbeParams *p) {
    IbeParams params;
    if (p) params = *p; else ibe_default_params(&params);
    std::memset(s, 0, sizeof *s);
    s->version = kVersion;
    s->params = params;
    s->pos = {params.startX, params.startY, params.startZ};
    // slight initial misalignment: yaw 6 degrees, pitch -3 degrees
    s->att = {0, 0, 0, 1};
    integrate(s->att, {-0.052, 0.105, 0}, 1.0);
    s->fuel = params.fuelStart;
    s->battery = 1; s->hull = 1;
    s->oxygen = params.oxygenStartSec;
    s->suitOxygen = 900; s->suitBattery = 1;
    s->stabilise = 1;
    s->mode = IBE_MODE_ASSISTED;
}

void ibe_step(IbeSim *s, const IbeInput *input, double dt) {
    s->events = 0;
    if (s->status != IBE_STATUS_ACTIVE || !(dt > 0)) return;
    dt = std::min(dt, 0.05);
    IbeInput none{};
    const IbeInput &in = input ? *input : none;
    s->time += dt;

    if (s->location == IBE_LOC_COCKPIT) stepShip(*s, in, dt);
    else { s->thrustLevel = 0; s->rcsLevel = 0; stepCrew(*s, in, dt); stepTasks(*s, in, dt); }

    double drain = s->params.resourceDrain;
    if (s->docked) s->battery = std::min(1.0, s->battery + dt / 600);   // station power
    else if (s->power) s->battery = std::max(0.0, s->battery - dt / 3600 * drain);
    if (s->battery <= 0) { s->power = 0; s->nav = 0; }
    if (s->location == IBE_LOC_EVA) s->suitOxygen = std::max(0.0, s->suitOxygen - dt * drain);
    else {
        s->suitOxygen = std::min(900.0, s->suitOxygen + dt * 10);
        s->suitBattery = std::min(1.0, s->suitBattery + dt / 30);
        if (!s->docked) s->oxygen = std::max(0.0, s->oxygen - dt * drain);
    }

    evaluateObjectives(*s, dt);

    if (s->hull <= 0) fail(*s, IBE_FAIL_HULL);
    else if (!s->docked && s->fuel <= 0) fail(*s, IBE_FAIL_FUEL);
    else if (s->oxygen <= 0 || s->suitOxygen <= 0) fail(*s, IBE_FAIL_OXYGEN);
    else if (!s->docked && len(s->pos) > 1000) fail(*s, IBE_FAIL_LOST);
    else if (s->time > s->params.timeLimitSec && s->status == IBE_STATUS_ACTIVE) fail(*s, IBE_FAIL_TIME);
}

bool ibe_command(IbeSim *s, IbeCommand cmd, char *why, int n) {
    if (s->status != IBE_STATUS_ACTIVE) return deny(why, n, "Mission is over. Restart to continue.");
    bool seat = s->location == IBE_LOC_COCKPIT;
    s->events = 0;
    auto done = [&](const char *msg) { s->events |= IBE_EVT_SWITCH; return say(why, n, msg); };
    switch (cmd) {
        case IBE_CMD_TOGGLE_POWER:
            if (!seat) return deny(why, n, "You need to be in the pilot seat.");
            if (!s->power && s->battery <= 0) return deny(why, n, "Battery is flat.");
            s->power = !s->power;
            if (!s->power) { s->nav = 0; s->autopilot = 0; s->aiPilot = 0; s->engineArmed = 0; }
            return done(s->power ? "Spacecraft systems online." : "Spacecraft systems off.");
        case IBE_CMD_TOGGLE_NAV:
            if (!seat || !s->power) return deny(why, n, "Power up the spacecraft first.");
            s->nav = !s->nav;
            if (!s->nav) { s->autopilot = 0; s->aiPilot = 0; s->targetLocked = 0; }
            return done(s->nav ? "Navigation computer active." : "Navigation off.");
        case IBE_CMD_LOCK_TARGET:
            if (!seat || !s->nav) return deny(why, n, "Navigation must be active.");
            s->targetLocked = 1;
            return done("Target locked: Meridian research station.");
        case IBE_CMD_TOGGLE_AUTOPILOT:
            if (s->autopilot) { s->autopilot = 0; return done("Autopilot disengaged."); }
            if (!seat || !s->power || !s->nav || !s->targetLocked)
                return deny(why, n, "Autopilot needs power, navigation and a locked target.");
            if (s->docked) return deny(why, n, "Already docked.");
            if (s->mode == IBE_MODE_SIMULATION) return deny(why, n, "Autopilot is disabled in simulation mode.");
            if (s->fuel <= 0) return deny(why, n, "No fuel.");
            s->autopilot = 1; s->aiPilot = 0;
            return done("Autopilot engaged.");
        case IBE_CMD_TOGGLE_AI_PILOT:
            if (s->aiPilot) { s->aiPilot = 0; return done("AutoDock disengaged. You have control."); }
            if (!seat || !s->power || !s->nav || !s->targetLocked)
                return deny(why, n, "AutoDock needs power, navigation and a locked target.");
            if (s->docked) return deny(why, n, "Already docked.");
            if (s->mode == IBE_MODE_SIMULATION) return deny(why, n, "AutoDock is disabled in simulation mode.");
            if (ibe_docking(s).range > 50) return deny(why, n, "AutoDock was trained inside 50 m. Get closer first.");
            if (-s->vel.z > 0.95) return deny(why, n, "Closing too fast for AutoDock. Slow below 0.9 m/s.");
            s->aiPilot = 1; s->autopilot = 0;
            return done("AutoDock neural pilot engaged.");
        case IBE_CMD_CYCLE_MODE:
            s->mode = (s->mode + 1) % 3;
            if (s->mode == IBE_MODE_SIMULATION) { s->autopilot = 0; s->aiPilot = 0; }
            return done(s->mode == 0 ? "Arcade flight mode." : s->mode == 1 ? "Assisted simulation mode." : "Full simulation mode.");
        case IBE_CMD_TOGGLE_STABILISE:
            s->stabilise = !s->stabilise;
            return done(s->stabilise ? "Stabilisation on." : "Stabilisation off.");
        case IBE_CMD_ARM_ENGINE:
            if (!seat || !s->power) return deny(why, n, "Power up the spacecraft first.");
            if (s->docked) return deny(why, n, "Main engine is inhibited while docked.");
            s->engineArmed = !s->engineArmed;
            return done(s->engineArmed ? "Main engine armed." : "Main engine safe.");
        case IBE_CMD_ENTER_STATION:
            if (!seat) return deny(why, n, "You have already left the cockpit.");
            if (!s->docked) return deny(why, n, "Dock with the station first.");
            s->location = IBE_LOC_STATION; s->engineArmed = 0;
            s->crewPos = ibe_hatch_position(); s->crewVel = {0, 0, 0}; s->crewYaw = 0;
            return done("Hatch open. Welcome aboard Meridian.");
        case IBE_CMD_EXIT_AIRLOCK:
            if (s->location != IBE_LOC_STATION) return deny(why, n, "The airlock is inside the station.");
            if (len(sub(s->crewPos, ibe_airlock_inside())) > kReach) return deny(why, n, "Move to the airlock hatch first.");
            s->location = IBE_LOC_EVA;
            s->crewPos = ibe_airlock_outside(); s->crewVel = {0, 0, 0};
            return done("Airlock cycled. Tether attached.");
        case IBE_CMD_ENTER_AIRLOCK:
            if (s->location != IBE_LOC_EVA) return deny(why, n, "You are not outside.");
            if (len(sub(s->crewPos, ibe_airlock_outside())) > kReach) return deny(why, n, "Return to the airlock first.");
            s->location = IBE_LOC_STATION; s->emergencyReturn = 0;
            s->crewPos = ibe_airlock_inside(); s->crewVel = {0, 0, 0};
            return done("Airlock repressurised.");
        case IBE_CMD_BOARD_SHIP:
            if (s->location != IBE_LOC_STATION) return deny(why, n, "Board from inside the station.");
            if (len(sub(s->crewPos, ibe_hatch_position())) > kReach) return deny(why, n, "Move to the docking hatch first.");
            s->location = IBE_LOC_COCKPIT; s->crewPos = {0, 0, 0};
            return done("Back in the pilot seat.");
        case IBE_CMD_EMERGENCY_RETURN:
            if (s->location != IBE_LOC_EVA) return deny(why, n, "You are not outside.");
            s->emergencyReturn = 1;
            return done("Emergency return: the suit is flying you to the airlock.");
        case IBE_CMD_UNDOCK:
            if (!seat || !s->docked || !s->power) return deny(why, n, "Undocking needs a docked, powered spacecraft.");
            s->docked = 0; s->pos.z += 0.05; s->vel = {0, 0, 0.12};
            return done("Undocked.");
        default:
            return deny(why, n, "Unknown command.");
    }
}

IbeDocking ibe_docking(const IbeSim *s) {
    IbeDocking d{};
    IbeVec3 port = add(s->pos, rot(s->att, {0, 0, -kPortOffset}));
    d.range = len(port);
    d.offsetX = port.x; d.offsetY = port.y;
    d.axialSpeed = -s->vel.z;
    d.lateralSpeed = std::hypot(s->vel.x, s->vel.y);
    d.angleDeg = len(attitudeError(s->att)) * 180 / kPi;
    d.rateDeg = len(s->omega) * 180 / kPi;
    d.withinLimits = std::hypot(port.x, port.y) <= s->params.dockMaxOffset
        && d.axialSpeed <= s->params.dockMaxAxialSpeed && d.axialSpeed >= s->params.dockMinAxialSpeed
        && d.lateralSpeed <= s->params.dockMaxLateralSpeed && d.angleDeg <= s->params.dockMaxAngleDeg
        && d.rateDeg <= s->params.dockMaxRateDeg;
    return d;
}

int ibe_current_objective(const IbeSim *s) {
    int i = 0;
    while (i < IBE_OBJECTIVE_COUNT && (s->objectives & (1u << i))) i++;
    return i;
}

const char *ibe_objective_title(int i) {
    static const char *t[] = {
        "Start spacecraft systems", "Activate navigation", "Locate Meridian station",
        "Approach within 30 m", "Align the docking mechanism", "Complete docking",
        "Enter the station", "Recover the mission data", "Inspect and repair outside (EVA)",
        "Return to the spacecraft"};
    return i >= 0 && i < IBE_OBJECTIVE_COUNT ? t[i] : "Mission complete";
}

const char *ibe_failure_text(int f) {
    static const char *t[] = {"", "Hull breach", "Propellant exhausted", "Oxygen depleted",
                              "Lost contact with the station", "Mission window closed"};
    return f >= 0 && f <= 5 ? t[f] : "";
}

const char *ibe_contact_text(int r) {
    static const char *t[] = {"", "off centre", "closing too fast", "closing too slowly",
                              "sliding sideways", "misaligned", "still rotating", "docking system unpowered"};
    return r >= 0 && r <= 7 ? t[r] : "";
}

int ibe_station_box_count(void) { return (int)(sizeof kStation / sizeof kStation[0]); }
void ibe_station_box(int i, IbeVec3 *c, IbeVec3 *h) {
    if (i < 0 || i >= ibe_station_box_count()) return;
    *c = kStation[i].c; *h = kStation[i].h;
}
int ibe_debris_count(void) { return (int)(sizeof kDebris / sizeof kDebris[0]); }
void ibe_debris(int i, IbeVec3 *c, double *r) {
    if (i < 0 || i >= ibe_debris_count()) return;
    *c = kDebris[i].c; *r = kDebris[i].r;
}

IbeVec3 ibe_task_position(uint32_t task) {
    switch (task) {
        case IBE_TASK_DATA: return {0, 0, -13.5};
        case IBE_TASK_PART: return {6, 4, -3};
        case IBE_TASK_COLLAR: return {0, 3.2, -1.5};
        case IBE_TASK_ANTENNA: return {0, 3.4, -11};
        case IBE_TASK_ARRAY: return {9, 1.4, -14};
        default: return {0, 0, 0};
    }
}
IbeVec3 ibe_airlock_inside(void) { return {1.8, 0, -6}; }
IbeVec3 ibe_airlock_outside(void) { return {3.8, 0, -6}; }
IbeVec3 ibe_hatch_position(void) { return {0, 0, -1}; }
IbeVec3 ibe_rotate(IbeQuat q, IbeVec3 v) { return rot(q, v); }
void ibe_guidance(const IbeSim *s, IbeInput *out) { *out = IbeInput{}; guidance(*s, *out); }

void ibe_nova(IbeSim *s, const char *query, char *reply, int n) {
    std::string q = query ? query : "";
    for (char &c : q) c = (char)std::tolower((unsigned char)c);
    auto has = [&](const char *w) { return q.find(w) != std::string::npos; };
    char buf[400];
    IbeDocking d = ibe_docking(s);
    int obj = ibe_current_objective(s);
    const char *where = s->location == IBE_LOC_COCKPIT ? (s->docked ? "docked at Meridian, in the Odyssey-X1 cockpit" : "in the Odyssey-X1 cockpit")
                      : s->location == IBE_LOC_STATION ? "inside Meridian station" : "outside the station on a tether";

    if (has("autopilot") && (has("activate") || has("engage") || has("turn on") || has("start"))) {
        if (s->autopilot) { say(reply, n, "Autopilot is already engaged."); return; }
        ibe_command(s, IBE_CMD_TOGGLE_AUTOPILOT, reply, n);
        return;
    }
    if (has("autopilot") && (has("off") || has("disengage") || has("stop"))) {
        if (!s->autopilot) { say(reply, n, "Autopilot is already off."); return; }
        ibe_command(s, IBE_CMD_TOGGLE_AUTOPILOT, reply, n);
        return;
    }
    if (has("mars") || has("moon") || has("jupiter") || has("saturn")) {
        say(reply, n, "That destination is on the solar system map, but no flight to it is playable in this build.");
        return;
    }
    if (has("where")) {
        std::snprintf(buf, sizeof buf, "We are %s, in a 420 km Earth orbit. The docking port is %.0f m away.", where, d.range);
    } else if (has("objective") || has("next") || has("what should")) {
        if (s->status == IBE_STATUS_FAILED) std::snprintf(buf, sizeof buf, "The mission failed: %s. Restart to try again.", ibe_failure_text(s->failure));
        else std::snprintf(buf, sizeof buf, obj < IBE_OBJECTIVE_COUNT ? "Objective %d of 10: %s." : "All objectives are complete.", obj + 1, ibe_objective_title(obj));
    } else if (has("dock")) {
        if (s->docked) std::snprintf(buf, sizeof buf, "We are already docked.");
        else std::snprintf(buf, sizeof buf, "Dock with offset under %.2f m, closing speed %.2f-%.2f m/s and angle under %.0f degrees. Now: offset %.2f m, closing %.2f m/s, angle %.1f degrees.",
            s->params.dockMaxOffset, s->params.dockMinAxialSpeed, s->params.dockMaxAxialSpeed, s->params.dockMaxAngleDeg,
            std::hypot(d.offsetX, d.offsetY), d.axialSpeed, d.angleDeg);
    } else if (has("fuel")) {
        std::snprintf(buf, sizeof buf, "Propellant: %.0f of %.0f kg.", s->fuel, s->params.fuelStart);
    } else if (has("oxygen")) {
        std::snprintf(buf, sizeof buf, "Ship oxygen %.0f minutes, suit oxygen %.0f minutes.", s->oxygen / 60, s->suitOxygen / 60);
    } else if (has("power") || has("battery")) {
        std::snprintf(buf, sizeof buf, "Ship battery %.0f percent. %s", s->battery * 100,
            s->docked ? "It is recharging from station power." : s->power ? "It drains while systems are on." : "Systems are off, so it is not draining.");
    } else if (has("earth") || has("planet") || has("seeing") || has("outside")) {
        std::snprintf(buf, sizeof buf, "Below us is Earth, mean radius 6371 km. At 420 km altitude one orbit takes about %.0f minutes. Meridian station is fictional.", 2 * kPi / kN / 60);
    } else if (has("nearest") || has("research")) {
        std::snprintf(buf, sizeof buf, "The nearest research location is Meridian station, %.0f m away.", d.range);
    } else {
        std::snprintf(buf, sizeof buf, "I can answer about location, objectives, docking, fuel, oxygen, power and Earth, or engage the autopilot.");
    }
    say(reply, n, buf);
}

void ibe_bot(IbeSim *s, IbeInput *out) {
    *out = IbeInput{};
    if (s->status != IBE_STATUS_ACTIVE) return;
    auto flyTo = [&](IbeVec3 target) {
        IbeVec3 want = limit(mul(sub(target, s->crewPos), 0.45), 0.9);
        IbeVec3 a = mul(sub(want, s->crewVel), s->location == IBE_LOC_EVA ? 4.0 : 1.0);
        IbeVec3 w = s->location == IBE_LOC_EVA ? limit(mul(a, 1 / kEvaThrustAccel), 1) : limit(want, 1);
        // inputs are yaw-relative: undo the astronaut's heading
        double cy = std::cos(s->crewYaw), sy = std::sin(s->crewYaw);
        out->translate = {w.x * cy - w.z * sy, w.y, w.x * sy + w.z * cy};
        return len(sub(target, s->crewPos));
    };
    int obj = ibe_current_objective(s);
    if (s->location == IBE_LOC_COCKPIT) {
        if (obj <= 5) {
            if (!s->power) ibe_command(s, IBE_CMD_TOGGLE_POWER, nullptr, 0);
            else if (!s->nav) ibe_command(s, IBE_CMD_TOGGLE_NAV, nullptr, 0);
            else if (!s->targetLocked) ibe_command(s, IBE_CMD_LOCK_TARGET, nullptr, 0);
            else if (!s->autopilot && !s->docked) {
                if (s->mode == IBE_MODE_SIMULATION) ibe_command(s, IBE_CMD_CYCLE_MODE, nullptr, 0);
                ibe_command(s, IBE_CMD_TOGGLE_AUTOPILOT, nullptr, 0);
            }
        } else if (obj == 6) ibe_command(s, IBE_CMD_ENTER_STATION, nullptr, 0);
        return;
    }
    if (s->location == IBE_LOC_STATION) {
        if (!(s->tasks & IBE_TASK_DATA)) { if (flyTo(ibe_task_position(IBE_TASK_DATA)) < 1) out->interact = 1; }
        else if (obj == 8) { if (flyTo(ibe_airlock_inside()) < 1) ibe_command(s, IBE_CMD_EXIT_AIRLOCK, nullptr, 0); }
        else {
            // back along the module centreline to the docking hatch
            IbeVec3 t = ibe_hatch_position();
            if (std::fabs(s->crewPos.x) > 0.5) t = {0, 0, s->crewPos.z};
            flyTo(t);
            if (len(sub(s->crewPos, ibe_hatch_position())) < 1) ibe_command(s, IBE_CMD_BOARD_SHIP, nullptr, 0);
        }
        return;
    }
    const uint32_t order[] = {IBE_TASK_PART, IBE_TASK_COLLAR, IBE_TASK_ANTENNA, IBE_TASK_ARRAY};
    for (uint32_t task : order) {
        if (s->tasks & task) continue;
        if (flyTo(ibe_task_position(task)) < 1.2) out->interact = 1;
        return;
    }
    if (flyTo(ibe_airlock_outside()) < 1) ibe_command(s, IBE_CMD_ENTER_AIRLOCK, nullptr, 0);
}

int ibe_save_size(void) { return (int)sizeof(IbeSim); }
void ibe_save(const IbeSim *s, void *buffer) { std::memcpy(buffer, s, sizeof *s); }
bool ibe_load(IbeSim *s, const void *buffer, int n) {
    if (!buffer || n != (int)sizeof(IbeSim)) return false;
    IbeSim t;
    std::memcpy(&t, buffer, sizeof t);
    if (t.version != kVersion || !std::isfinite(t.pos.x + t.pos.y + t.pos.z + t.fuel + t.time)) return false;
    if (t.location < 0 || t.location > 2 || t.mode < 0 || t.mode > 2) return false;
    t.events = 0;
    *s = t;
    return true;
}

// ---- reinforcement learning (AutoDock) -------------------------------------
void ibe_rl_reset(IbeSim *s, uint64_t seed, double difficulty) {
    uint64_t x = seed * 0x9E3779B97F4A7C15ull + 1;
    auto rnd = [&]() {  // xorshift, -1..1
        x ^= x << 13; x ^= x >> 7; x ^= x << 17;
        return (double)(x % 2000001) / 1000000.0 - 1.0;
    };
    for (int i = 0; i < 8; i++) rnd();
    ibe_reset(s, nullptr);
    double k = clamp(difficulty, 0, 1);
    double z = 5 + 45 * k * (0.5 + 0.5 * std::fabs(rnd())) + rnd() * 2;
    s->pos = {rnd() * (0.3 + 5 * k), rnd() * (0.3 + 5 * k), z + kPortOffset};
    // half the starts arrive already closing, as after an autopilot handover
    double closing = rnd() > 0 ? std::fabs(rnd()) * std::min(0.9, 0.03 * z + 0.05) * k : 0;
    s->vel = {rnd() * 0.1 * k, rnd() * 0.1 * k, rnd() * 0.1 * k - closing};
    s->att = {0, 0, 0, 1};
    double a = 0.17 * k;   // up to about 10 degrees per axis
    integrate(s->att, {rnd() * a, rnd() * a, rnd() * a}, 1.0);
    s->omega = {rnd() * 0.01 * k, rnd() * 0.01 * k, rnd() * 0.01 * k};
    s->power = s->nav = s->targetLocked = 1;
    s->aiPilot = 1;
    s->params.timeLimitSec = 150;
}

void ibe_rl_observe(const IbeSim *s, float o[IBE_RL_OBS]) {
    IbeDocking d = ibe_docking(s);
    double z = s->pos.z - kPortOffset;
    IbeVec3 e = attitudeError(s->att);
    int i = 0;
    auto put = [&](double v) { o[i++] = (float)clamp(v, -5, 5); };
    put(d.offsetX / 5); put(d.offsetY / 5); put(z / 35);
    put(s->vel.x / 0.4); put(s->vel.y / 0.4); put(s->vel.z / 0.4);
    // fine-scale copies so the policy can resolve the final centimetres
    put(clamp(d.offsetX / 0.5, -1, 1)); put(clamp(d.offsetY / 0.5, -1, 1)); put(clamp(z / 4, -1, 1));
    put(e.x / 0.2); put(e.y / 0.2); put(e.z / 0.2);
    put(s->omega.x / 0.03); put(s->omega.y / 0.03); put(s->omega.z / 0.03);
    put(s->vel.x / 0.1); put(s->vel.y / 0.1);
    put(d.range / 35);
    put(s->params.fuelStart > 0 ? s->fuel / s->params.fuelStart : 0);
}

float ibe_rl_step(IbeSim *s, const float a[IBE_RL_ACT], int *done) {
    auto potential = [&]() {
        double z = s->pos.z - kPortOffset;
        IbeDocking d = ibe_docking(s);
        double lat = std::hypot(d.offsetX, d.offsetY);
        double want = -clamp(0.07 + z * 0.03, 0.1, 0.8);   // slower near the port
        return -(0.08 * std::fabs(z) + 0.4 * lat + 1.0 * std::fabs(s->vel.z - want)
                 + 1.0 * std::hypot(s->vel.x, s->vel.y)
                 + 2.0 * len(attitudeError(s->att)) + 4.0 * len(s->omega));
    };
    *done = 0;
    IbeInput in{};
    in.translate = {a[0], a[1], a[2]};
    in.rotate = {a[3], a[4], a[5]};
    double before = potential();
    for (int i = 0; i < IBE_RL_SUBSTEPS && !*done; i++) {
        ibe_step(s, &in, 1.0 / 60);
        if (s->docked) *done = 1;
        else if ((s->events & (IBE_EVT_CONTACT_REJECTED | IBE_EVT_COLLISION))
                 || s->status != IBE_STATUS_ACTIVE || s->pos.z > 70
                 || s->pos.z < kPortOffset - 0.5) *done = 2;
    }
    double effort = 0;
    for (int i = 0; i < IBE_RL_ACT; i++) { double u = unit(a[i]); effort += u * u; }
    float reward = (float)(-0.005 - 0.002 * effort);
    if (*done == 1) reward += 20;
    else {
        reward += (float)(potential() - before);
        if (*done == 2) reward -= 5;
    }
    return reward;
}

}  // extern "C"
