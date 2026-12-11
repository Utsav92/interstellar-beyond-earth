// INTERSTELLAR: Beyond Earth - shared simulation core (plain C API).
// Used by the visionOS app (Swift), the Unreal module, the tests and the RL trainer.
//
// Frame: station-centred local orbital (Hill) frame, SI units, right-handed.
//   +X = right (cross-track), +Y = up (radially away from Earth),
//   +Z = backwards along the orbit. The station docking port is at the origin
//   and faces +Z. A ship with identity attitude points its nose at -Z.
#ifndef IBE_CORE_H
#define IBE_CORE_H

#include <stdint.h>
#include <stdbool.h>

#ifdef __cplusplus
extern "C" {
#endif

typedef struct { double x, y, z; } IbeVec3;
typedef struct { double x, y, z, w; } IbeQuat;

typedef enum { IBE_MODE_ARCADE = 0, IBE_MODE_ASSISTED = 1, IBE_MODE_SIMULATION = 2 } IbeFlightMode;
typedef enum { IBE_LOC_COCKPIT = 0, IBE_LOC_STATION = 1, IBE_LOC_EVA = 2 } IbeLocation;
typedef enum { IBE_STATUS_ACTIVE = 0, IBE_STATUS_SUCCESS = 1, IBE_STATUS_FAILED = 2 } IbeStatus;

typedef enum {
    IBE_FAIL_NONE = 0, IBE_FAIL_HULL, IBE_FAIL_FUEL, IBE_FAIL_OXYGEN,
    IBE_FAIL_LOST, IBE_FAIL_TIME
} IbeFailure;

typedef enum {
    IBE_CMD_TOGGLE_POWER = 0, IBE_CMD_TOGGLE_NAV, IBE_CMD_LOCK_TARGET,
    IBE_CMD_TOGGLE_AUTOPILOT, IBE_CMD_CYCLE_MODE, IBE_CMD_TOGGLE_STABILISE,
    IBE_CMD_ARM_ENGINE, IBE_CMD_ENTER_STATION, IBE_CMD_EXIT_AIRLOCK,
    IBE_CMD_ENTER_AIRLOCK, IBE_CMD_BOARD_SHIP, IBE_CMD_EMERGENCY_RETURN,
    IBE_CMD_UNDOCK, IBE_CMD_TOGGLE_AI_PILOT, IBE_CMD_COUNT
} IbeCommand;

// Events raised by the last step/command, for audio and UI feedback.
enum {
    IBE_EVT_OBJECTIVE = 1 << 0, IBE_EVT_DOCKED = 1 << 1, IBE_EVT_CONTACT_REJECTED = 1 << 2,
    IBE_EVT_COLLISION = 1 << 3, IBE_EVT_ITEM = 1 << 4, IBE_EVT_SUCCESS = 1 << 5,
    IBE_EVT_FAILED = 1 << 6, IBE_EVT_SWITCH = 1 << 7
};

// EVA / interior tasks (bits of IbeSim.tasks).
enum {
    IBE_TASK_DATA = 1 << 0,      // station data core recovered
    IBE_TASK_PART = 1 << 1,      // floating antenna module recovered
    IBE_TASK_COLLAR = 1 << 2,    // docking collar inspected
    IBE_TASK_ANTENNA = 1 << 3,   // antenna repaired (needs the module)
    IBE_TASK_ARRAY = 1 << 4      // solar array connector restored
};

#define IBE_OBJECTIVE_COUNT 10

// -1..1 axes. translate: x right, y up, z back (negative = forward).
// rotate: x pitch (+ nose up), y yaw (+ nose left), z roll (+ left).
typedef struct {
    IbeVec3 translate;
    IbeVec3 rotate;
    double throttle;   // main engine 0..1 (needs arming)
    int32_t interact;  // held: scan / repair / pick up
} IbeInput;

typedef struct {
    // limits and tuning (overridable from mission JSON via ibe_set_param)
    double dockMaxOffset, dockMaxAxialSpeed, dockMinAxialSpeed, dockMaxLateralSpeed;
    double dockMaxAngleDeg, dockMaxRateDeg;
    double fuelStart, oxygenStartSec, timeLimitSec, resourceDrain; // drain 0 = exploration mode
    double startX, startY, startZ;
} IbeParams;

typedef struct {
    uint32_t version;
    IbeParams params;

    IbeVec3 pos, vel;     // ship centre
    IbeQuat att;          // body -> frame
    IbeVec3 omega;        // body rates, rad/s
    double fuel;          // kg
    double battery;       // 0..1
    double oxygen;        // ship oxygen, seconds
    double hull;          // 0..1

    int32_t power, nav, targetLocked, autopilot, stabilise, engineArmed, docked;
    int32_t mode;         // IbeFlightMode
    int32_t location;     // IbeLocation

    IbeVec3 crewPos, crewVel;   // astronaut (station interior or EVA)
    double crewYaw;             // radians about +Y
    double suitOxygen;          // seconds
    double suitBattery;         // 0..1
    int32_t emergencyReturn;

    uint32_t tasks;
    double taskProgress;        // 0..1 for the held interaction
    int32_t taskActive;         // bit being worked on, or 0

    uint32_t objectives;        // bit i = objective i complete
    double alignHold;
    double time;
    int32_t status;             // IbeStatus
    int32_t failure;            // IbeFailure
    int32_t score;
    int32_t contactReason;      // last rejected docking: 0 none,1 offset,2 fast,3 slow,4 lateral,5 angle,6 rate,7 no power
    uint32_t events;
    int32_t aiPilot;            // external learned policy has the controls (inputs used raw)
    double thrustLevel;         // 0..1, for audio/vfx
    double rcsLevel;
} IbeSim;

// Docking instrument readout, derived from state.
typedef struct {
    double range;        // port-to-port distance, m
    double offsetX, offsetY; // lateral offset of ship port from docking axis, m
    double axialSpeed;   // closing speed, m/s (positive = approaching)
    double lateralSpeed; // m/s
    double angleDeg;     // attitude error
    double rateDeg;      // body rate, deg/s
    int32_t withinLimits;
} IbeDocking;

void ibe_default_params(IbeParams *p);
bool ibe_set_param(IbeParams *p, const char *name, double value);
void ibe_reset(IbeSim *s, const IbeParams *p);
void ibe_step(IbeSim *s, const IbeInput *in, double dt);

// Returns true if accepted. `why` (may be NULL) receives a short explanation.
bool ibe_command(IbeSim *s, IbeCommand cmd, char *why, int whyLen);

IbeDocking ibe_docking(const IbeSim *s);
int ibe_current_objective(const IbeSim *s);          // 0..9, or 10 when all done
const char *ibe_objective_title(int index);
const char *ibe_failure_text(int failure);
const char *ibe_contact_text(int reason);

// World geometry shared with renderers.
int ibe_station_box_count(void);
void ibe_station_box(int index, IbeVec3 *centre, IbeVec3 *half);
int ibe_debris_count(void);
void ibe_debris(int index, IbeVec3 *centre, double *radius);
IbeVec3 ibe_task_position(uint32_t task);
IbeVec3 ibe_airlock_inside(void);
IbeVec3 ibe_airlock_outside(void);
IbeVec3 ibe_hatch_position(void);
IbeVec3 ibe_rotate(IbeQuat q, IbeVec3 v);

// NOVA: deterministic, state-grounded assistant. May execute a validated command.
void ibe_nova(IbeSim *s, const char *query, char *reply, int replyLen);

// Scripted pilot/astronaut that plays Mission 01 through the public inputs only.
void ibe_bot(IbeSim *s, IbeInput *out);

// Versioned save blob.
int ibe_save_size(void);
void ibe_save(const IbeSim *s, void *buffer);
bool ibe_load(IbeSim *s, const void *buffer, int len);

// The conventional (PD guidance) autopilot's command for the current state.
void ibe_guidance(const IbeSim *s, IbeInput *out);

// AutoDock reinforcement-learning environment: 6-DOF thruster control.
#define IBE_RL_OBS 19
#define IBE_RL_ACT 6
#define IBE_RL_SUBSTEPS 15   // 60 Hz physics steps per policy decision
void ibe_rl_reset(IbeSim *s, uint64_t seed, double difficulty);
void ibe_rl_observe(const IbeSim *s, float obs[IBE_RL_OBS]);
// action: tx ty tz pitch yaw roll in -1..1. *done: 0 running, 1 docked, 2 failed.
float ibe_rl_step(IbeSim *s, const float action[IBE_RL_ACT], int *done);

#ifdef __cplusplus
}
#endif
#endif
