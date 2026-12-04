#!/bin/bash
# FX2 (firmware 1.01): THE 3840x2560 OPEN GATE FOR A PAL-SET FX2 (fifth kit; WORKS on an FX2 set to PAL, GitHub issue 5): raw write buffer, the PAL sensor step P5 (mode 0x880, 25p), output size, encoder side with the MP4 headers, rear screen. With --movie-check, one read-only dump on MOVIE afterwards. XAVC S 4K, 25p (a PAL FX2's XAVC HS 4K is 50p only). Start from a cold boot on STILL.
# WRITES into the camera's memory (not firmware, not settings). A cold boot (battery out for 10 seconds) returns it to stock. The power switch alone does NOT on the FX2: it keeps the encoder step (a mixed state not to record in).
cd "$(dirname "$0")" || exit 1
VERSION="1.0"
printf '\033]0;%s\007' "FX2 open gate open_gate_3840x2560_pal - kit $VERSION"
echo "==== FX2 open gate open_gate_3840x2560_pal, kit $VERSION: fx2_apply.py 150ae42af976, De-Squeeze menu (--dsq-menu) dsqmenu_fx2_v1 e8737c57dc2a ===="
exec "$PWD/run.sh" apply og2560 --pal "$@"
