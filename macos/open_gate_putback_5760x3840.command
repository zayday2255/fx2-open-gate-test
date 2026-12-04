#!/bin/bash
# FX2 (firmware 1.01): put back the 5760x3840 (5.7K) state without a cold boot: screen, encoder side, output side, sensor step, raw write buffer (NTSC or PAL as the newest check reads it).
# WRITES into the camera's memory (not firmware, not settings). A cold boot (battery out for 10 seconds) returns it to stock. The power switch alone does NOT on the FX2: it keeps the encoder step (a mixed state not to record in).
cd "$(dirname "$0")" || exit 1
VERSION="1.0"
printf '\033]0;%s\007' "FX2 open gate open_gate_putback_5760x3840 - kit $VERSION"
echo "==== FX2 open gate open_gate_putback_5760x3840, kit $VERSION: fx2_apply.py 150ae42af976, De-Squeeze menu (--dsq-menu) dsqmenu_fx2_v1 e8737c57dc2a ===="
exec "$PWD/run.sh" apply putback-57 "$@"
