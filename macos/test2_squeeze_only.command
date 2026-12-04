#!/bin/bash
# FX2 (firmware 1.01): DIAGNOSTIC TEST 2 (second kit): the raw write buffer and the full-height sensor step only (the A7 IV's two-step squeezed baseline). With --movie-check, one read-only dump on MOVIE afterwards. Start from a cold boot on STILL.
# WRITES into the camera's memory (not firmware, not settings). A cold boot (battery out for 10 seconds) returns it to stock. The power switch alone does NOT on the FX2: it keeps the encoder step (a mixed state not to record in).
cd "$(dirname "$0")" || exit 1
VERSION="1.0"
printf '\033]0;%s\007' "FX2 open gate test2_squeeze_only - kit $VERSION"
echo "==== FX2 open gate test2_squeeze_only, kit $VERSION: fx2_apply.py 150ae42af976, De-Squeeze menu (--dsq-menu) dsqmenu_fx2_v1 e8737c57dc2a ===="
exec "$PWD/run.sh" apply test2 "$@"
