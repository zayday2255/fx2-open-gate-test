#!/bin/bash
# FX2 (firmware 1.01): THE 3840x2560 OPEN GATE WITH XAVC S-I 4K: open_gate_3840x2560_test plus one encoder step for XAVC S-I 4K (AVC intra 4:2:2 10-bit) at 3840x2560 (I19). 23.98p (PAL: 25p). Start from a cold boot on STILL. The S-I step is NOT YET RUN ON AN FX2.
# WRITES into the camera's memory (not firmware, not settings). A cold boot (battery out for 10 seconds) returns it to stock. The power switch alone does NOT on the FX2: it keeps the encoder step (a mixed state not to record in).
cd "$(dirname "$0")" || exit 1
VERSION="1.0"
printf '\033]0;%s\007' "FX2 open gate open_gate_3840x2560_si_test - kit $VERSION"
echo "==== FX2 open gate open_gate_3840x2560_si_test, kit $VERSION: fx2_apply.py 150ae42af976, De-Squeeze menu (--dsq-menu) dsqmenu_fx2_v1 e8737c57dc2a ===="
exec "$PWD/run.sh" apply og2560si "$@"
