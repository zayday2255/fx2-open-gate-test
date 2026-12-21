"""Run the packaged combined-loader section with the packaged helper."""
from pathlib import Path
import sys
sd=Path('archive-verify/Sony-FX2-Open-Gate-Loader-v4-Quiet-HDMI-Lab/windows/tools/camera_tests/CT6_memory_read_check/helper_fx2/sdboot').resolve()
test=sd/'emu/flow/test_fx2boot_flow.py'
sys.argv=[str(test),str(sd)]
source=test.read_text()
code=source[:source.index('R = []')]+'R = []\n'+source[source.index('R.append(run("playkeys: boots stock"'):]
exec(compile(code,str(test),'exec'),{'__file__':str(test)})
