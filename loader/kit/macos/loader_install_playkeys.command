#!/bin/bash
# FX2 1.01, v4 playkeys. Install on a verified stock body only.
cd "$(dirname "$0")" || exit 1
if [[ ${1:-} = --dry-run ]]; then
  exec "$PWD/run.sh" batch loader_install_playkeys --dry-run
fi
echo "Experimental build. Complete a separate RAM trial and startup safety review before installation."
echo "THIS CHANGES THE CAMERA'S FLASH. A battery change does not undo it; loader_uninstall does."
read -r -p "Type FLASH to go on: " OK
[ "$OK" = FLASH ] || { echo "Nothing was sent."; read -r -p "Press Return to close. "; exit 1; }
read -r -p "Firmware version shown in the camera's menu (Setup, Version), e.g. 1.01: " FWV
[ "$FWV" = 1.01 ] || { echo "Only firmware 1.01 is supported."; exit 1; }
exec "$PWD/run.sh" batch loader_install_playkeys --go --writes-flash --firmware-shown "$FWV" "$@"
