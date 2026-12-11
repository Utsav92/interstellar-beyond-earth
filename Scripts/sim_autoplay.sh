#!/bin/sh
# Play the whole mission with the scripted pilot (AutoDock for the last 40 m) and collect the app's log.
# usage: Scripts/sim_autoplay.sh [speed] [seconds]
cd "$(dirname "$0")/.."
DEV=$(xcrun simctl list devices available | grep "Apple Vision Pro" | head -1 | grep -oE "[0-9A-F-]{36}")
LOG=build/sim_autoplay.log
for try in 1 2 3; do
  xcrun simctl terminate "$DEV" research.interstellar.beyondearth 2>/dev/null
  perl -e 'select(undef,undef,undef,8)'
  xcrun simctl launch --console-pty "$DEV" research.interstellar.beyondearth -autoplay -speed "${1:-4}" >"$LOG" 2>&1 &
  PID=$!
  perl -e 'select(undef,undef,undef,5)'
  grep -q "failed to launch" "$LOG" || break
done
i=0
while [ $i -lt "${2:-300}" ]; do
  grep -q -E "status=[12] " "$LOG" && break
  perl -e 'select(undef,undef,undef,2)'; i=$((i+2))
done
kill $PID 2>/dev/null
grep IBE "$LOG"
