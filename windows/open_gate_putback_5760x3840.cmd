@echo off
set "VERSION=1.0"
title FX2 open gate open_gate_putback_5760x3840 - kit %VERSION%
rem FX2 (firmware 1.01): put back the 5760x3840 (5.7K) state without a cold boot: screen, encoder side, output side, sensor step, raw write buffer (NTSC or PAL as the newest check reads it).
rem WRITES into the camera's memory (not firmware, not settings). A cold boot (battery out for 10 seconds) returns it to stock. The power switch alone does NOT: it keeps the encoder step (a mixed state not to record in).
rem Extra options are passed on, e.g.  --ntsc  --pal  --dsq-menu  --movie-check  --replug  --dry-run  --selftest
cd /d "%~dp0"
echo ==== FX2 open gate open_gate_putback_5760x3840, kit %VERSION%: fx2_apply.py 150ae42af976, De-Squeeze menu (--dsq-menu) dsqmenu_fx2_v1 e8737c57dc2a ====
if not exist ".venv\Scripts\python.exe" (
  echo Python environment missing: run setup.cmd first.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -I -B "tools\camera_tests\CT6_memory_read_check\fx2_apply.py" putback-57 %*
echo.
echo (FX2 open gate open_gate_putback_5760x3840, kit %VERSION%, finished)
pause
