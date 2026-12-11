#!/bin/sh
# Record the guided tour in the Vision Pro Simulator (build/demo/tour.mov + tour.log).
# The player's save and profile are backed up first and put back afterwards.
set -e
cd "$(dirname "$0")/.."
DEV=$(xcrun simctl list devices available | grep "Apple Vision Pro" | head -1 | grep -oE "[0-9A-F-]{36}")
APP=research.interstellar.beyondearth
OUT=build/demo; mkdir -p $OUT; rm -rf $OUT/documents $OUT/tour.mov $OUT/tour.log
xcrun simctl terminate "$DEV" $APP 2>/dev/null || true
DATA=$(xcrun simctl get_app_container "$DEV" $APP data)
cp -R "$DATA/Documents" $OUT/documents
perl -e 'select(undef,undef,undef,6)'
xcrun simctl io "$DEV" recordVideo --codec h264 --force $OUT/tour.mov 2>$OUT/record.log &
REC=$!
until grep -q "Recording started" $OUT/record.log 2>/dev/null; do perl -e 'select(undef,undef,undef,0.05)'; done
python3 -c 'import time; print(time.time())' >$OUT/start.txt
xcrun simctl launch --console-pty "$DEV" $APP -tour >$OUT/tour.log 2>&1 &
PID=$!
i=0
while [ $i -lt 400 ]; do
  grep -q " done " $OUT/tour.log && break
  [ $i -eq 40 ] && ! grep -q "^TOUR" $OUT/tour.log && break
  perl -e 'select(undef,undef,undef,1)'; i=$((i+1))
done
kill -INT $REC; wait $REC || true
kill $PID 2>/dev/null || true
xcrun simctl terminate "$DEV" $APP 2>/dev/null || true
DATA=$(xcrun simctl get_app_container "$DEV" $APP data)
rm -rf "$DATA/Documents"; cp -R $OUT/documents "$DATA/Documents"
grep -E "TOUR|status=[12] |manual override|failed" $OUT/tour.log
