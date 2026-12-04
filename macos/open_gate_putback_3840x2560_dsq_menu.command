#!/bin/bash
# FX2 (firmware 1.01): put back open_gate_3840x2560_dsq_menu without a cold boot: set the De-Squeeze menu to 3:2 first. The menu (U38), then screen, encoder side, output size, sensor step, raw write buffer.
# WRITES into the camera's memory (not firmware, not settings). A cold boot (battery out for 10 seconds) returns it to stock. The power switch alone does NOT on the FX2: it keeps the encoder step (a mixed state not to record in).
cd "$(dirname "$0")" || exit 1
VERSION="1.0"
printf '\033]0;%s\007' "FX2 open gate open_gate_putback_3840x2560_dsq_menu - kit $VERSION"
echo "==== FX2 open gate open_gate_putback_3840x2560_dsq_menu, kit $VERSION: fx2_apply.py 150ae42af976, De-Squeeze menu (--dsq-menu) dsqmenu_fx2_v1 e8737c57dc2a ===="
exec "$PWD/run.sh" apply putback-2560 --dsq-menu "$@"
