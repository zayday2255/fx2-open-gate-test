@echo off
set "VERSION=1.0"
title FX2 open gate open_gate_3840x2560_dsq_menu - kit %VERSION%
rem FX2 (firmware 1.01): THE 3840x2560 OPEN GATE WITH THE DE-SQUEEZE DISPLAY MENU: open_gate_3840x2560_test plus one more step (U37, dsqmenu_fx2_v1): MENU > Display Option > De-Squeeze Display with 3:2, 2:1, 2.25:1, 2.39:1, 2.55:1 and 1.33V / 1.5V / 1.6V / 1.7V (for a lens turned 90 degrees), in movie and on stills (one setting for both), on a custom key. Set Sony's own De-Squeeze Display Off first: if it is on, the first choice in the new menu sets it to Off through Sony's own code (that one setting stays Off after a battery pull). NTSC or PAL as the check reads it. Start from a cold boot on STILL. The menu step is NOT YET RUN ON AN FX2 (the A7 IV's build with seven choices works on an A7 IV).
rem WRITES into the camera's memory (not firmware, not settings). A cold boot (battery out for 10 seconds) returns it to stock. The power switch alone does NOT: it keeps the encoder step (a mixed state not to record in).
rem Extra options are passed on, e.g.  --ntsc  --pal  --dsq-menu  --movie-check  --replug  --dry-run  --selftest
cd /d "%~dp0"
echo ==== FX2 open gate open_gate_3840x2560_dsq_menu, kit %VERSION%: fx2_apply.py 150ae42af976, De-Squeeze menu (--dsq-menu) dsqmenu_fx2_v1 e8737c57dc2a ====
if not exist ".venv\Scripts\python.exe" (
  echo Python environment missing: run setup.cmd first.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -I -B "tools\camera_tests\CT6_memory_read_check\fx2_apply.py" og2560 --dsq-menu %*
echo.
echo (FX2 open gate open_gate_3840x2560_dsq_menu, kit %VERSION%, finished)
pause
