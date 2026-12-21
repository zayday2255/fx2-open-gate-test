#!/bin/bash
# FX2 1.01. Single-session trial. The W30 branch uses a RAM-only counter.
set -eu
cd "$(dirname "$0")"
if [[ ${1:-} = --dry-run ]]; then
  exec "$PWD/run.sh" batch loader_try_playkeys --dry-run
fi
[[ $# = 0 ]] || { echo "Unexpected arguments. Nothing sent."; exit 1; }
echo "Experimental FX2 v4. This runs the loader in RAM and changes the live camera state."
echo "Use a fresh battery start in STILL with no startup loader installed."
echo "Wait for the READY banner. Never switch to MOVIE while playback is active."
read -r -p "Type RAM to continue: " ok
[[ "$ok" = RAM ]] || { echo "Nothing sent."; exit 1; }
read -r -p "Firmware version shown by the camera: " fw
[[ "$fw" = 1.01 ]] || { echo "Only firmware 1.01 is supported."; exit 1; }
exec "$PWD/run.sh" batch loader_try_playkeys --go --firmware-shown "$fw"
