#!/bin/sh
# Build, install and launch on the visionOS Simulator.  usage: Scripts/run_sim.sh [-demo <name> | -autoplay [-speed N]]
set -e
cd "$(dirname "$0")/.."
python3 Scripts/gen_xcodeproj.py >/dev/null
DEVICE=$(xcrun simctl list devices available | grep "Apple Vision Pro" | head -1 | grep -oE "[0-9A-F-]{36}")
xcrun simctl boot "$DEVICE" 2>/dev/null || true
xcrun simctl bootstatus "$DEVICE" >/dev/null
xcodebuild -project VisionOS/SimulatorExperience/Interstellar.xcodeproj -scheme Interstellar \
  -destination "id=$DEVICE" -derivedDataPath build/xr -quiet build
xcrun simctl install "$DEVICE" build/xr/Build/Products/Debug-xrsimulator/Interstellar.app
xcrun simctl launch --terminate-running-process "$DEVICE" research.interstellar.beyondearth "$@"
