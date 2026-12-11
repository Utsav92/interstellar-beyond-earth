# Platform support (checked 2026-12-11)

Mac: Apple M5 Pro, 24 GB, macOS 27.0 · Xcode 27.2 · visionOS 27.2 SDK and Simulator · Unreal Engine 5.8.4
(`~/EUreal/UE_5.8`, installed build) · Blender 5.2.3.

**Unreal on visionOS.** The installed engine has `Engine/Platforms/VisionOS` and precompiled
**device (arm64)** intermediates only. No visionOS-Simulator libraries were found, so Unreal cannot be
built for the Vision Pro Simulator with this install (that needs an engine source build, which would not
fit in the ~14 GB of free disk). A headset build was not attempted: there is no device or signing identity.

**Consequently** the Simulator experience is a native SwiftUI + RealityKit app that shares the C++
simulation core, mission data and Blender assets with the Unreal target. It is not an Unreal video stream.

| Feature | Unreal (Mac) | visionOS Simulator |
|---|---|---|
| Mission 01, all 10 objectives | yes | yes |
| 6-DOF flight, 3 modes, PD autopilot, docking rules | yes | yes |
| EVA with tether, repairs, emergency return | yes (no markers) | yes |
| Station interior and crew member | no (exterior view from inside the station volume) | yes (static crew figure, one line) |
| Pre-rendered Earth and sky, textured models | yes | yes |
| 3D cockpit model | no | yes |
| Interactive 3D cockpit switches | no (keyboard) | yes |
| AutoDock neural pilot | no | yes (Core ML) |
| NOVA, solar system map, hangar, AI lab, comfort settings, audio | no | yes |
| Save / load | yes (F5/F9) | yes (auto + manual) |
| Gamepad | mapped, untested | mapped |
