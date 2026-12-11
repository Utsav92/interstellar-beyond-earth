# INTERSTELLAR: Beyond Earth

Original space exploration game. One playable mission, **Orbital Rendezvous** (10 objectives: power up,
find the station, fly in, dock, board, recover data, spacewalk repairs, return).

Two front ends share one C++ simulation core:

- **Apple Vision Pro Simulator**: native SwiftUI + RealityKit app (full feature set).
- **Mac**: Unreal Engine 5.8 project (flight, docking, EVA, keyboard/HUD; see `Documentation/PLATFORMS.md`).

![Cockpit](Documentation/Screenshots/visionos_cockpit.png)

**[Watch the 2-minute demo](Documentation/Demo/interstellar_demo.mp4)** (Simulator capture, scripted pilot, fast motion).

Earth surface imagery: NASA Earth Observatory (Blue Marble: Next Generation). Not endorsed by NASA.

## Run

```sh
Scripts/run_sim.sh                 # build, install and open on the Vision Pro Simulator
Scripts/unreal.sh build && Scripts/unreal.sh import && Scripts/unreal.sh play
```

Generated art is in the repository's `SharedAssets/`; Unreal's `Content/` is rebuilt from it by `unreal.sh import`. To rebuild it (needs numpy and Pillow, and Blender):

```sh
Scripts/fetch_nasa.sh && python3 Scripts/make_textures.py
/Applications/Blender.app/Contents/MacOS/Blender --background --python Scripts/make_assets.py
```

## Demo video

`Documentation/Demo/interstellar_demo.mp4` (2 minutes, fast motion). To remake it:
`Scripts/run_sim.sh`, then `Scripts/record_demo.sh && python3 Scripts/make_demo.py` (needs Pillow). `--voice` adds macOS system-voice narration,
for personal copies only.

## Test

```sh
Scripts/test.sh                    # simulation core
Scripts/unreal.sh test             # whole mission, headless Unreal
Scripts/unreal.sh unit             # Unreal unit tests
Scripts/sim_autoplay.sh 4 420      # whole mission in the Vision Pro Simulator
```

## Controls

Look and pinch the cockpit switches and on-screen thrust buttons. Keyboard: WASD/RF translate,
arrows and Q/E rotate, 1-5 switches, P pause. A gamepad is mapped.

## AI

AutoDock is a small PPO policy trained on this simulator and run with Core ML. On 500 held-out starts
it docked every time (28 s, 15.6 kg fuel); the classical autopilot also docked every time, slower but
with less fuel (127 s, 8.6 kg). The SAC comparison failed (0 % success). These are simulation results
only. NOVA is a scripted assistant, not a language model.

## Not built

Launch, Moon, Mars, Saturn, black hole, exoplanet, abandoned ship, procedural universe, voice input,
and nine of the ten planned models (`Documentation/ML_ROADMAP.md`). Nothing has run on a physical
Vision Pro, so there are no headset performance or comfort results. Gamepad and audio have not been
checked by a person.

More: `Documentation/ARCHITECTURE.md`, `PHYSICS.md`, `ASSET_LICENSES.md`.
