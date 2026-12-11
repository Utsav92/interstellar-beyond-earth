# Architecture

```
SharedGameplayData/*.json ─┐
Core/ (C++17, C API) ──────┼──> VisionOS app (Swift, RealityKit, Core ML)
                           ├──> UnrealGame (C++ module)
                           ├──> Tests/core_tests.cpp
                           └──> AICompanion/autodock (Python ctypes)  ──> AutoDockPolicy.mlpackage
Scripts/make_assets.py (Blender) ──> SharedAssets (USDZ for RealityKit, glTF for Unreal)
```

Simulation state is one plain struct (`IbeSim`). Renderers read it and send `IbeInput` and validated
`IbeCommand`s; they never change objectives themselves. That is why the Unreal run and the native test
finish Mission 01 with the same time, fuel and score.

The one exception is the visionOS station "Go: ..." teleport and snap-turn comfort controls, which set the
astronaut position/yaw directly.

### Where the brief's component list lives
| Brief | Implementation |
|---|---|
| SpacecraftFlight, Docking, LifeSupport, ResourceManagement, PlanetaryGravity, MissionManager | `ibe_core.cpp` |
| SpacecraftPawn, SpatialInput | `ASpacecraftPawn` (Unreal), `GameModel` (visionOS) |
| SpaceGameMode, HUD | `ASpaceGameMode`, `ASpaceHUD` |
| AICompanion | `ibe_nova` (scripted, grounded in state) |
| SaveGameManager | `ibe_save` / `ibe_load` (versioned blob) plus per-platform file handling |
| AstronautCharacter, Inventory, ScientificScanner | not separate classes; only the EVA movement and task flags exist |

There are no Blueprints or UMG assets: the Unreal scene, input and HUD are built in C++.
