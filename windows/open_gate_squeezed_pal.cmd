@echo off
set "VERSION=1.0"
title FX2 open gate open_gate_squeezed_pal - kit %VERSION%
rem FX2 (firmware 1.01): the squeezed open gate for a PAL-set FX2 (fifth kit): raw write buffer, the PAL sensor step Q5 (mode 0x880, 25p), rear screen. With --movie-check, one read-only dump on MOVIE afterwards. A 3840x2160 file holding the whole 3:2 sensor area squeezed (stretch by 32/27). XAVC S 4K, 25p. Start from a cold boot on STILL. Works on an FX2 set to PAL.
rem WRITES into the camera's memory (not firmware, not settings). A cold boot (battery out for 10 seconds) returns it to stock. The power switch alone does NOT: it keeps the encoder step (a mixed state not to record in).
rem Extra options are passed on, e.g.  --ntsc  --pal  --dsq-menu  --movie-check  --replug  --dry-run  --selftest
cd /d "%~dp0"
echo ==== FX2 open gate open_gate_squeezed_pal, kit %VERSION%: fx2_apply.py 150ae42af976, De-Squeeze menu (--dsq-menu) dsqmenu_fx2_v1 e8737c57dc2a ====
if not exist ".venv\Scripts\python.exe" (
  echo Python environment missing: run setup.cmd first.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -I -B "tools\camera_tests\CT6_memory_read_check\fx2_apply.py" squeeze --pal %*
echo.
echo (FX2 open gate open_gate_squeezed_pal, kit %VERSION%, finished)
pause
