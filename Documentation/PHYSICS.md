# Physics model and approximations

Everything here lives in `Core/src/ibe_core.cpp` and is shared by Unreal, the visionOS app, the tests
and the RL trainer. It is a game simulation, not aerospace-grade or certified software.

**Frame.** Station-centred local orbital frame, metres/seconds, right-handed: +X cross-track, +Y radially
outward, +Z backwards along the orbit. Unreal converts with `(-z, x, y) * 100` (`SpaceTypes.h`).

| Item | Model |
|---|---|
| Orbital relative motion | Linearised Clohessy-Wiltshire equations about a circular 420 km orbit (n about 0.00113 rad/s) |
| Integration | Semi-implicit Euler at a fixed 60 Hz |
| Rigid body | 7600 kg dry + propellant; diagonal inertia 18000 / 20000 / 12000 kg m^2; Euler's equations |
| Thrusters | 1600 N per translation axis, 1500 N m per rotation axis, 12 kN main engine; fuel = F / (Isp g0) |
| Collision | Ship: spheres. Station: six axis-aligned boxes. Debris: spheres (static) |
| Docking capture | offset <= 0.25 m, closing 0.02-0.30 m/s, drift <= 0.10 m/s, angle <= 5 deg, rate <= 1 deg/s, powered |
| EVA | Point mass, 0.35 m/s^2 jets, 1.2 m/s cap, 30 m tether, box collision |

**What you see is not exactly the geometry.** The sky and Earth are pre-rendered for the station's
altitude and pitched up 12 degrees so the horizon sits in the window (true value at 420 km: 19.6 degrees
below level). The Sun is fixed and clouds do not move.

**Known simplifications.** Rotation thrusters do not couple into translation; the RCS is not modelled as
individual nozzles; the station never moves; there is no atmosphere, perturbation or eclipse model; the
Earth drawn outside does not rotate with true orbital rate; station interior movement is handrail-style
velocity control, not free-flight physics.
