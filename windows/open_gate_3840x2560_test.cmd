@echo off
set "VERSION=1.0"
title FX2 open gate open_gate_3840x2560_test - kit %VERSION%
rem FX2 (firmware 1.01): THE 3840x2560 OPEN GATE (fourth kit; WORKS on an FX2 set to NTSC, GitHub issue 5): raw write buffer, sensor step H5 (first scaler 4336x2560), output size, encoder side with the MP4 headers, rear screen. With --movie-check, one read-only dump on MOVIE afterwards. 3840x2560 clips of the whole 3:2 sensor area. XAVC HS 4K or XAVC S 4K, 23.98p (on a PAL-set camera it takes the PAL step P5: XAVC S 4K, 25p). SteadyShot Off for a first run. Start from a cold boot on STILL.
rem WRITES into the camera's memory (not firmware, not settings). A cold boot (battery out for 10 seconds) returns it to stock. The power switch alone does NOT: it keeps the encoder step (a mixed state not to record in).
rem Extra options are passed on, e.g.  --ntsc  --pal  --dsq-menu  --movie-check  --replug  --dry-run  --selftest
cd /d "%~dp0"
echo ==== FX2 open gate open_gate_3840x2560_test, kit %VERSION%: fx2_apply.py 150ae42af976, De-Squeeze menu (--dsq-menu) dsqmenu_fx2_v1 e8737c57dc2a ====
if not exist ".venv\Scripts\python.exe" (
  echo Python environment missing: run setup.cmd first.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -I -B "tools\camera_tests\CT6_memory_read_check\fx2_apply.py" og2560 %*
echo.
echo (FX2 open gate open_gate_3840x2560_test, kit %VERSION%, finished)
pause
