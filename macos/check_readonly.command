#!/bin/bash
# FX2 (firmware 1.01): read-only check of the open-gate sites. Verdict READY / NOT READY.
# READ-ONLY: nothing in the camera's memory or settings is changed. Extra options are passed on, e.g.  --dry-run  --selftest
cd "$(dirname "$0")" || exit 1
VERSION="1.0"
printf '\033]0;%s\007' "FX2 open gate check - kit $VERSION"
echo "==== FX2 open gate check, kit $VERSION (read-only) ===="
read -r -p "Firmware version shown in the camera's menu (Setup, Version), e.g. 1.01: " FWV
echo "The results go to windows/camera_private (newest folder). Zip that folder and send it back."
exec "$PWD/run.sh" run check --go --firmware-shown "$FWV" "$@"
