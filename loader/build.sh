#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
root=$PWD
export PATH="$root/kit/macos/.venv/bin:$PATH"
export ZIG_CC="python3 -m ziglang cc"
cd kit/windows/tools/camera_tests/CT6_memory_read_check/helper_fx2/sdboot
python3 -B build_fx2boot.py >"$root/build.log"
python3 -B pins_for_runner.py >"$root/pins.txt"
python3 -B - "$root/pins.txt" <<'PY'
import json,sys,re
from pathlib import Path
p=Path('../../fx2_run.py')
s=p.read_text()
i=s.index('LOADER_STEPS = {');j=s.index('LOADER_PLANS = {',i)
s=s[:i]+Path(sys.argv[1]).read_text()+s[j:]
s=re.sub(r'fx2boot_playkeys_v[23]',json.loads(Path('fx2boot_pins.json').read_text())['build'],s)
p.write_text(s)
PY
python3 -B pins_for_runner.py --check
