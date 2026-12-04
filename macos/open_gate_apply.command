#!/bin/bash
# FX2 (firmware 1.01): apply the A7 IV's default state ported to the FX2: 3840x2560 open gate, MP4 headers at 3840x2560, and the 3:2 rear screen filled, with De-Squeeze Display set for it (five steps in one USB connection). ON THE FX2 THIS CRASHES ON MOVIE ENTRY (2026-11-25, 2026-11-26): use open_gate_squeezed, or the fourth kit's open_gate_3840x2560_test.
# WRITES into the camera's memory (not firmware, not settings). A cold boot (battery out for 10 seconds) returns it to stock. The power switch alone does NOT on the FX2: it keeps the encoder step (a mixed state not to record in).
cd "$(dirname "$0")" || exit 1
VERSION="1.0"
printf '\033]0;%s\007' "FX2 open gate open_gate_apply - kit $VERSION"
echo "==== FX2 open gate open_gate_apply, kit $VERSION: fx2_apply.py 150ae42af976, De-Squeeze menu (--dsq-menu) dsqmenu_fx2_v1 e8737c57dc2a ===="
exec "$PWD/run.sh" apply apply "$@"
