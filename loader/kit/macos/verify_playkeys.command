#!/bin/bash
# Offline integrity and batch simulation only. Never open a USB session.
set -euo pipefail
cd "$(dirname "$0")"
py="$PWD/.venv/bin/python"
tools="$PWD/../windows/tools/camera_tests/CT6_memory_read_check"
if [[ ! -x "$py" ]]; then
  echo "Run setup.command in this folder first."
  exit 1
fi
"$py" -I -B "$tools/helper_fx2/sdboot/pins_for_runner.py" --check
for plan in loader_status loader_try_playkeys loader_install_playkeys loader_off loader_on loader_uninstall; do
  "$py" -I -B "$tools/fx2_batch.py" "$plan" --dry-run
done
echo "PASS. All six offline plans completed. No camera connection was used."
