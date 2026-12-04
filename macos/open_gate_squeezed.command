#!/bin/bash
# FX2 (firmware 1.01): the squeezed open gate (ran on an FX2, 2026-11-26): the raw write buffer, the full-height sensor step and the rear-screen step. With --movie-check, one read-only dump on MOVIE afterwards. Records the whole 3:2 sensor area squeezed into a 3840x2160 file (stretch the height by 32/27 in the editor: 3840x2560). No output-size or encoder step. Start from a cold boot on STILL.
# WRITES into the camera's memory (not firmware, not settings). A cold boot (battery out for 10 seconds) returns it to stock. The power switch alone does NOT on the FX2: it keeps the encoder step (a mixed state not to record in).
cd "$(dirname "$0")" || exit 1
VERSION="1.0"
printf '\033]0;%s\007' "FX2 open gate open_gate_squeezed - kit $VERSION"
echo "==== FX2 open gate open_gate_squeezed, kit $VERSION: fx2_apply.py 150ae42af976, De-Squeeze menu (--dsq-menu) dsqmenu_fx2_v1 e8737c57dc2a ===="
exec "$PWD/run.sh" apply squeeze "$@"
