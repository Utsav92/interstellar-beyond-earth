#!/bin/sh
# usage: Scripts/unreal.sh build | import | test | play [args]
set -e
cd "$(dirname "$0")/.."
UE="${UE_ROOT:-$HOME/EUreal/UE_5.8}"
PROJ="$PWD/UnrealGame/InterstellarBeyondEarth.uproject"
mkdir -p build
case "$1" in
  build)  "$UE/Engine/Build/BatchFiles/Mac/Build.sh" InterstellarBeyondEarthEditor Mac Development -Project="$PROJ" -NoHotReload ;;
  import) # generated content only: re-importing over it would keep stale materials
          rm -rf UnrealGame/Content/Spacecraft/OdysseyX1 UnrealGame/Content/Spacecraft/AntennaModule \
                 UnrealGame/Content/SpaceStations/MeridianStation UnrealGame/Content/Planets/SkyDome UnrealGame/Content/Planets/EarthCap
          "$UE/Engine/Binaries/Mac/UnrealEditor-Cmd" "$PROJ" -run=pythonscript -script="$PWD/UnrealGame/Scripts/import_assets.py" -unattended -nop4 -abslog="$PWD/build/ue_import.log" >/dev/null ;;
  test)   "$UE/Engine/Binaries/Mac/UnrealEditor-Cmd" "$PROJ" -game -nullrhi -nosound -unattended -IbeAutoplay -IbeSpeed=20 -IbeExitOnEnd -abslog="$PWD/build/ue_test.log" >/dev/null
          grep -E "IBE_" build/ue_test.log; grep -q "IBE_RESULT status=1" build/ue_test.log ;;
  unit)   "$UE/Engine/Binaries/Mac/UnrealEditor-Cmd" "$PROJ" -nullrhi -nosound -unattended -ExecCmds="Automation RunTests Interstellar; Quit" -abslog="$PWD/build/ue_unit.log" >/dev/null
          grep -E "Test Completed|mismatch|TEST COMPLETE" build/ue_unit.log; grep -q "Result={Success}" build/ue_unit.log ;;
  play)   shift; "$UE/Engine/Binaries/Mac/UnrealEditor.app/Contents/MacOS/UnrealEditor" "$PROJ" -game -windowed -ResX=1600 -ResY=900 -ExecCmds="sg.TextureQuality 3, sg.AntiAliasingQuality 3, r.ScreenPercentage 100" "$@" ;;
  *) echo "usage: $0 build|import|test|unit|play"; exit 2 ;;
esac
