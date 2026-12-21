"""Dirty disposable copies, never the kit. Require refusal before any device use."""
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile
import subprocess as sp
import hashlib
if not __debug__:raise RuntimeError('assertions required')
D=Path(__file__).resolve().parent
zipname=D/'Sony-FX2-Open-Gate-Loader-v4-Quiet-HDMI-Lab.zip'
import sys
venv=sys.executable
def verify(file,cmd=None):
    r=sp.run([venv,'-I','-B',file,*(['--check'] if not cmd else [cmd,'--dry-run'])],capture_output=True,text=True,timeout=30)
    return r.returncode,r.stdout+r.stderr
with TemporaryDirectory(prefix='loader-controls-') as tmp:
    with ZipFile(zipname) as z:z.extractall(tmp)
    kit=Path(tmp)/'Sony-FX2-Open-Gate-Loader-v4-Quiet-HDMI-Lab'
    tools=kit/'windows/tools/camera_tests/CT6_memory_read_check'
    sd=tools/'helper_fx2/sdboot'
    audit=sd/'pins_for_runner.py'
    assert verify(audit)[0]==0
    for name in ['libJit_fx2_V16.so','libJit_fx2_V17.so','fx2boot.sh','fx2hook.so','libJit_fx2_X31.so','libJit_fx2_X37.so','libJit_fx2_X38.so','libJit_fx2_X39.so','libJit_fx2_W30.so','libJit_fx2_W107.so','libJit_fx2_W108.so','libJit_fx2_W109.so']:
        p=sd/name
        clean=p.read_bytes()
        bad=bytearray(clean)
        bad[len(bad)//2]^=1
        p.write_bytes(bad)
        code,log=verify(audit)
        assert code!=0 and ('not the one' in log or 'size and SHA-256' in log or 'manifest' in log),(code,log)
        print('PASS rejected modified',name)
        if name in ('libJit_fx2_W30.so','libJit_fx2_W107.so','libJit_fx2_W108.so','libJit_fx2_W109.so'):
            code,log=verify(tools/'fx2_batch.py','loader_try_playkeys')
            assert code!=0 and ('SHA' in log or 'pinned' in log or 'match' in log or 'hash' in log),(code,log[-300:])
            print('PASS batch runner independently rejected modified',name)
        p.write_bytes(clean)
    assert verify(audit)[0]==0
    assert hashlib.sha256(zipname.read_bytes()).hexdigest()==(D/'Sony-FX2-Open-Gate-Loader-v4-Quiet-HDMI-Lab.zip.sha256').read_text().split()[0]
    print('PASS restored control, original archive checksum unchanged')
