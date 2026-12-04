@echo off
set "VERSION=1.0"
title FX2 open gate test6_real_rows_output_size - kit %VERSION%
rem FX2 (firmware 1.01): TEST 6 (fourth kit): test 5 plus the output size (3840x2560). With --movie-check, one read-only dump on MOVIE afterwards. A DIAGNOSTIC STEP ONLY: do NOT press REC (no encoder step yet; on an FX2 a recording in this state froze the camera until the battery was pulled). SteadyShot Off. Start from a cold boot on STILL. NOT YET RUN ON AN FX2.
rem WRITES into the camera's memory (not firmware, not settings). A cold boot (battery out for 10 seconds) returns it to stock. The power switch alone does NOT: it keeps the encoder step (a mixed state not to record in).
rem Extra options are passed on, e.g.  --ntsc  --pal  --dsq-menu  --movie-check  --replug  --dry-run  --selftest
cd /d "%~dp0"
echo ==== FX2 open gate test6_real_rows_output_size, kit %VERSION%: fx2_apply.py 150ae42af976, De-Squeeze menu (--dsq-menu) dsqmenu_fx2_v1 e8737c57dc2a ====
if not exist ".venv\Scripts\python.exe" (
  echo Python environment missing: run setup.cmd first.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -I -B "tools\camera_tests\CT6_memory_read_check\fx2_apply.py" test6 %*
echo.
echo (FX2 open gate test6_real_rows_output_size, kit %VERSION%, finished)
pause
