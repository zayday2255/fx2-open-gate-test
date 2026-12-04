#!/bin/bash
# FX2 (firmware 1.01): the squeezed open gate for a PAL-set FX2 (fifth kit): raw write buffer, the PAL sensor step Q5 (mode 0x880, 25p), rear screen. With --movie-check, one read-only dump on MOVIE afterwards. A 3840x2160 file holding the whole 3:2 sensor area squeezed (stretch by 32/27). XAVC S 4K, 25p. Start from a cold boot on STILL. Works on an FX2 set to PAL.
# WRITES into the camera's memory (not firmware, not settings). A cold boot (battery out for 10 seconds) returns it to stock. The power switch alone does NOT on the FX2: it keeps the encoder step (a mixed state not to record in).
cd "$(dirname "$0")" || exit 1
VERSION="1.0"
printf '\033]0;%s\007' "FX2 open gate open_gate_squeezed_pal - kit $VERSION"
echo "==== FX2 open gate open_gate_squeezed_pal, kit $VERSION: fx2_apply.py 150ae42af976, De-Squeeze menu (--dsq-menu) dsqmenu_fx2_v1 e8737c57dc2a ===="
exec "$PWD/run.sh" apply squeeze --pal "$@"
