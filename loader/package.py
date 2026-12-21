"""Create a local reproducible kit with no personal material or unrelated camera binaries."""
from pathlib import Path
import zipfile,hashlib,sys,json
if not __debug__: raise RuntimeError("assertions required")
a=Path(__file__).resolve().parent
root=a/'kit'
stem='Sony-FX2-Open-Gate-Loader-v4-Quiet-HDMI-Lab'
out=a/(stem+'.zip')
sd=Path('windows/tools/camera_tests/CT6_memory_read_check/helper_fx2/sdboot')
m=json.loads((root/sd/'fx2boot_pins.json').read_text())
assert m['build']=='fx2boot_playkeys_v4h'
allowed=set(m['files']) | {v['file'] for v in m['steps'].values()}
files={}
for f in sorted(root.rglob('*')):
    p=f.relative_to(root)
    if f.is_symlink() or not f.is_file() or set(p.parts)&{'.venv','__pycache__','.DS_Store','camera_private','.git'}: continue
    if sd/'put' in p.parents: continue
    if 'emu' in p.parts and p.parent!=sd/'emu/flow': continue
    if f.suffix=='.so':
        if p.parent==sd:
            assert p.name in allowed,p
        elif p.parent!=sd/'baseline' and p!=sd.parent/'libJit_fx2_check.so': continue
    assert f.suffix.lower() in ('.md','.command','.sh','.py','.json','.c','.txt','.xml','.so','.h') or p.name=='LICENSE',p
    b=f.read_bytes()
    assert b'/Users/' not in b and b'BEGIN PRIVATE KEY' not in b and b'BEGIN OPENSSH' not in b,p
    files[p]=b
for p in ('macos/requirements.txt','windows/requirements.txt','macos/verify_playkeys.command','LICENSE'):
    assert Path(p) in files
for label,v in m['files'].items():assert hashlib.sha256(files[sd/label]).hexdigest()==v['sha256']
for step,v in m['steps'].items():assert hashlib.sha256(files[sd/v['file']]).hexdigest()==v['sha256']
with zipfile.ZipFile(out,'w') as z:
    for p,b in files.items():
        info=zipfile.ZipInfo(stem+'/'+p.as_posix(),(2026,12,20,0,0,0))
        mode=0o755 if p.suffix in ('.command','.sh') else 0o644
        info.create_system=3
        info.external_attr=(0o100000|mode)<<16
        z.writestr(info,b,compress_type=zipfile.ZIP_DEFLATED,compresslevel=7)
with zipfile.ZipFile(out) as z:
    assert z.testzip() is None
    for i in z.infolist():assert z.read(i)==files[Path(i.filename).relative_to(stem)]
    print(len(z.infolist()),'verified archive entries,',out.stat().st_size,'bytes')
out.with_suffix('.zip.sha256').write_text(hashlib.sha256(out.read_bytes()).hexdigest()+'  '+out.name+'\n')
