#include "../Core/include/ibe_core.h"
#include <cmath>
#include <cstdio>
#include <cstring>
#include <string>
#include <vector>

static int failures = 0, checks = 0;
#define CHECK(x) do { checks++; if (!(x)) { failures++; std::printf("  FAIL line %d: %s\n", __LINE__, #x); } } while (0)

static void run(IbeSim &s, const IbeInput &in, double seconds) {
    for (int i = 0; i < (int)(seconds * 60); i++) ibe_step(&s, &in, 1.0 / 60);
}
static IbeSim fresh() { IbeSim s; ibe_reset(&s, nullptr); return s; }
static IbeSim powered() {
    IbeSim s = fresh();
    ibe_command(&s, IBE_CMD_TOGGLE_POWER, nullptr, 0);
    return s;
}
// ship placed just short of the port, perfectly aligned, closing at `speed`
static IbeSim nearPort(double speed, double offset = 0) {
    IbeSim s = powered();
    s.att = {0, 0, 0, 1};
    s.pos = {offset, 0, 4.05};
    s.vel = {0, 0, -speed};
    return s;
}

int main() {
    IbeInput none{};

    // controls do nothing without power
    { IbeSim s = fresh(); IbeInput in{}; in.translate = {1, 0, 0}; run(s, in, 2);
      CHECK(std::fabs(s.vel.x) < 0.01); CHECK(s.fuel == 120); }
    // powered RCS accelerates at F/m and burns propellant
    { IbeSim s = powered(); s.att = {0, 0, 0, 1}; s.mode = IBE_MODE_SIMULATION; IbeInput in{}; in.translate = {1, 0, 0}; run(s, in, 5);
      CHECK(std::fabs(s.vel.x - 5 * 1600.0 / 7900.0) < 0.05); CHECK(s.fuel < 118 && s.fuel > 115); }
    // simulation mode keeps drifting; arcade mode stops
    { IbeSim s = powered(); s.mode = IBE_MODE_SIMULATION; s.vel = {0.5, 0, 0}; run(s, none, 10); CHECK(s.vel.x > 0.45);
      IbeSim a = powered(); a.mode = IBE_MODE_ARCADE; a.vel = {0.5, 0, 0}; run(a, none, 10); CHECK(std::fabs(a.vel.x) < 0.05); }
    // rate damping in assisted mode
    { IbeSim s = powered(); s.omega = {0.05, 0.05, 0.05}; run(s, none, 15);
      CHECK(std::sqrt(s.omega.x * s.omega.x + s.omega.y * s.omega.y + s.omega.z * s.omega.z) < 0.002); }
    // yaw input turns the nose left
    { IbeSim s = powered(); s.att = {0, 0, 0, 1}; IbeInput in{}; in.rotate = {0, 1, 0}; run(s, in, 3);
      CHECK(ibe_rotate(s.att, {0, 0, -1}).x < -0.05); }
    // main engine needs arming and pushes forward
    { IbeSim s = powered(); s.att = {0, 0, 0, 1}; IbeInput in{}; in.throttle = 1; run(s, in, 1); CHECK(std::fabs(s.vel.z) < 0.01);
      CHECK(ibe_command(&s, IBE_CMD_ARM_ENGINE, nullptr, 0)); run(s, in, 1); CHECK(s.vel.z < -1.0); }
    // orbital drift: a radial offset drifts backwards along-track (Clohessy-Wiltshire)
    { IbeSim s = fresh(); s.pos = {0, 100, 200}; s.vel = {0, 0, 0}; run(s, none, 300);
      CHECK(s.pos.y > 101); CHECK(std::fabs(s.vel.z) > 0.001); }

    // docking succeeds within limits
    { IbeSim s = nearPort(0.15); run(s, none, 2); CHECK(s.docked); }
    // ...and is rejected for each violated limit
    { IbeSim s = nearPort(0.6); run(s, none, 0.3); CHECK(!s.docked); CHECK(s.contactReason == 2); CHECK(s.hull < 1); }
    { IbeSim s = nearPort(0.15, 0.8); run(s, none, 0.6); CHECK(!s.docked); CHECK(s.contactReason == 1); }
    { IbeSim s = nearPort(0.15); s.power = 0; run(s, none, 0.6); CHECK(!s.docked); CHECK(s.contactReason == 7); }
    { IbeSim s = nearPort(0.15); s.att = {0, std::sin(0.1), 0, std::cos(0.1)};
      s.pos = {4 * std::sin(0.2), 0, 4 * std::cos(0.2) + 0.05}; run(s, none, 0.6); CHECK(!s.docked); CHECK(s.contactReason == 5); }
    // pressing buttons never docks from range
    { IbeSim s = powered(); ibe_command(&s, IBE_CMD_TOGGLE_NAV, nullptr, 0); ibe_command(&s, IBE_CMD_LOCK_TARGET, nullptr, 0);
      CHECK(!s.docked); CHECK(!ibe_command(&s, IBE_CMD_ENTER_STATION, nullptr, 0)); CHECK(ibe_current_objective(&s) == 0);
      run(s, none, 0.1); CHECK(ibe_current_objective(&s) == 3); }

    // collisions damage the hull; hard impact fails the mission
    { IbeSim s = fresh(); s.pos = {0, 8, -8}; s.vel = {0, -1.0, 0}; run(s, none, 6); CHECK(s.hull < 0.95); CHECK(s.pos.y > 2.4); }
    { IbeSim s = fresh(); s.pos = {0, 8, -8}; s.vel = {0, -5.0, 0}; run(s, none, 3);
      CHECK(s.status == IBE_STATUS_FAILED); CHECK(s.failure == IBE_FAIL_HULL); }
    // other failure conditions
    { IbeSim s = powered(); s.fuel = 0.5; s.mode = IBE_MODE_SIMULATION; IbeInput in{}; in.translate = {0, 1, 0}; run(s, in, 3);
      CHECK(s.failure == IBE_FAIL_FUEL); }
    { IbeSim s = fresh(); s.time = 1200; run(s, none, 1); CHECK(s.failure == IBE_FAIL_TIME); }
    { IbeSim s = fresh(); s.pos = {0, 0, 1100}; run(s, none, 0.1); CHECK(s.failure == IBE_FAIL_LOST); }
    // exploration mode: no depletion
    { IbeParams p; ibe_default_params(&p); CHECK(ibe_set_param(&p, "resourceDrain", 0)); CHECK(!ibe_set_param(&p, "nope", 1));
      IbeSim s; ibe_reset(&s, &p); ibe_command(&s, IBE_CMD_TOGGLE_POWER, nullptr, 0);
      IbeInput in{}; in.translate = {0, 1, 0}; run(s, in, 5); CHECK(s.fuel == 120); CHECK(s.battery == 1); }
    // non-finite input is ignored
    { IbeSim s = powered(); IbeInput in{}; in.translate = {NAN, INFINITY, 0}; in.throttle = NAN; run(s, in, 1);
      CHECK(std::isfinite(s.pos.x + s.pos.y + s.fuel)); }

    // full mission, played through the public inputs
    IbeSim s = fresh();
    int lastObj = 0; bool savedAtEva = false; std::vector<unsigned char> blob(ibe_save_size());
    for (int i = 0; i < 60 * 1200 && s.status == IBE_STATUS_ACTIVE; i++) {
        IbeInput in; ibe_bot(&s, &in); ibe_step(&s, &in, 1.0 / 60);
        int o = ibe_current_objective(&s);
        if (o != lastObj) {
            std::printf("  t=%6.1fs  objective %d done (%s)  fuel=%.0f hull=%.2f\n", s.time, lastObj + 1,
                        ibe_objective_title(lastObj), s.fuel, s.hull);
            lastObj = o;
        }
        if (!savedAtEva && s.location == IBE_LOC_EVA) { ibe_save(&s, blob.data()); savedAtEva = true; }
    }
    std::printf("  mission status=%d score=%d time=%.1fs fuel=%.1fkg\n", s.status, s.score, s.time, s.fuel);
    CHECK(s.status == IBE_STATUS_SUCCESS); CHECK(s.score > 1000); CHECK(s.hull > 0.9);

    // save/load resumes mid-mission and can still be finished
    { IbeSim r = fresh(); CHECK(savedAtEva); CHECK(ibe_load(&r, blob.data(), (int)blob.size()));
      CHECK(r.location == IBE_LOC_EVA); CHECK(r.docked);
      for (int i = 0; i < 60 * 600 && r.status == IBE_STATUS_ACTIVE; i++) { IbeInput in; ibe_bot(&r, &in); ibe_step(&r, &in, 1.0 / 60); }
      CHECK(r.status == IBE_STATUS_SUCCESS);
      CHECK(!ibe_load(&r, blob.data(), 12)); blob[0] ^= 0xFF; CHECK(!ibe_load(&r, blob.data(), (int)blob.size())); }

    // EVA: tether limit, emergency return, antenna needs the part
    { IbeSim e = fresh(); e.docked = 1; e.location = IBE_LOC_EVA; e.crewPos = ibe_airlock_outside(); e.stabilise = 0;
      IbeInput in{}; in.translate = {1, 0, 0}; run(e, in, 120);
      IbeVec3 a = ibe_airlock_outside(); CHECK(std::hypot(e.crewPos.x - a.x, e.crewPos.y - a.y) <= 30.01);
      e.crewPos = {-6, 1, -9}; e.crewVel = {0, 0, 0};
      CHECK(ibe_command(&e, IBE_CMD_EMERGENCY_RETURN, nullptr, 0)); run(e, none, 90); CHECK(!e.emergencyReturn);
      CHECK(ibe_command(&e, IBE_CMD_ENTER_AIRLOCK, nullptr, 0)); }
    { IbeSim e = fresh(); e.docked = 1; e.location = IBE_LOC_EVA; e.crewPos = ibe_task_position(IBE_TASK_ANTENNA);
      IbeInput in{}; in.interact = 1; run(e, in, 5); CHECK(!(e.tasks & IBE_TASK_ANTENNA)); }

    // NOVA answers from state and refuses invalid commands
    { IbeSim n = fresh(); char r[400];
      ibe_nova(&n, "Activate the autopilot", r, sizeof r); CHECK(!n.autopilot); CHECK(std::strstr(r, "needs power") != nullptr);
      ibe_nova(&n, "What is our next objective?", r, sizeof r); CHECK(std::strstr(r, "Start spacecraft systems") != nullptr);
      ibe_nova(&n, "fuel?", r, sizeof r); CHECK(std::strstr(r, "120 of 120") != nullptr);
      ibe_nova(&n, "Set the navigation target to Mars", r, sizeof r); CHECK(std::strstr(r, "no flight") != nullptr);
      CHECK(n.objectives == 0); }

    std::printf("%d checks, %d failures\n", checks, failures);
    return failures ? 1 : 0;
}
