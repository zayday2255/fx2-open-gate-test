#!/bin/bash
# FX2 1.01 compatibility check. Does not apply a plan or install a loader.
set -eu
cd "$(dirname "$0")"
if [[ ${1:-} = --dry-run ]]; then
  exec "$PWD/run.sh" run check --dry-run
fi
[[ $# = 0 ]] || { echo "Unexpected arguments. Nothing sent."; exit 1; }
read -r -p "Firmware version shown by the camera: " fw
[[ "$fw" = 1.01 ]] || { echo "Only firmware 1.01 is supported."; exit 1; }
exec "$PWD/run.sh" run check --go --firmware-shown "$fw"
