"""Offline v4 fault injection around the current packaged transition sequence.

Only temporary trees and the shipped model libraries are used. The shell helper
is path-relocated by its own test fixture. No camera or actual flash is used.
"""
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile
import json, subprocess, sys, re
if not __debug__: raise SystemExit('requires assertions')
v=Path(__file__).resolve().parent
sd=v/'archive-verify/Sony-FX2-Open-Gate-Loader-v4-Quiet-HDMI-Lab/windows/tools/camera_tests/CT6_memory_read_check/helper_fx2/sdboot'
test=sd/'emu/flow/test_fx2boot_flow.py'
with ZipFile(v/'Sony-FX2-Open-Gate-Loader-v4-Quiet-HDMI-Lab.zip') as z:
    for p in [test,sd/'fx2boot.sh',sd/'fx2boot_pins.json',test.with_name('stub_step.py'),test.with_name('camera_applets.txt')]:
        assert p.read_bytes()==z.read(p.relative_to(v/'archive-verify').as_posix())
# Reuse only make(), without rerunning the release's 227 cases.
source=test.read_text().split('\ndef run(')[0]
ns={'__file__':str(test)}
sys.argv=[str(test),str(sd)]
exec(compile(source,str(test),'exec'),ns)
make=ns['make']
n=0
def exercise(label,change=None,**kw):
    global n
    with TemporaryDirectory(prefix='fx2_v4_offline_') as tmp:
        root=Path(tmp)
        d=make(root,'playkeys',kit_result='existing result\n',**kw)
        helper=root/'fx2boot.sh'
        body=helper.read_text()
        assert str(root) in body and 'PATH='+str(root)+'/bin' in body
        # No original root target may survive the model's substitutions.
        assert not re.search(r'(?<![A-Za-z0-9_])/(?:etc/|tmp_wbshd|dev/mmcb|version[.]txt|bin/busybox true)',body.replace(str(root),'VIRTUAL'))
        if change:change(root)
        p=subprocess.run(['dash',str(helper),str(d),'7','fx2boot_playkeys_v4h'],
             cwd=root,capture_output=True,text=True,timeout=30)
        assert not p.stderr.strip(),(label,p.stderr)
        log=(root/'tmp/fx2boot.log').read_text()
        st=json.loads((root/'state.json').read_text())
        assert (root/'tmp/readcheck_result.txt').read_text()=='existing result\n',label
        assert not (root/'tmp/fx2boot.busy').exists(),label
        a=d/'attempt'
        result=dict(ran=st['ran'],log=log,st=st,code=p.returncode,
                    counter=a.read_text().strip() if a.exists() else None,
                    hook=(root/'etc/ld.so.preload').exists(),directory=d.exists(),
                    armed=(root/'tmp/fx2boot_X31.arm').exists())
    n+=1
    return result

def steps(r): return [x for x in r['ran'] if x not in ('X27','X31')]
for count in (None,2,3):
    r=exercise('card out',card=False,attempt=count,enc='57',gam='rwg',lc4='log3g10')
    assert not steps(r) and not r['armed'] and r['hook'] and r['directory']
    assert r['counter']==(None if count is None else str(count))
    assert 'remove the battery' in r['log'] and 'do not record' in r['log']
    assert r['st']['enc']=='57' and r['st']['gam']=='rwg'
print('PASS card absent, no capture/reader activity, no claim of restoring retained colour or encoder, counter untouched')
for value in ('unknown','',None):
    def version(root):
        f=root/'version.txt'
        if value is None:f.unlink()
        else:f.write_text(value)
    r=exercise('firmware',version,attempt=3)
    assert r['hook'] and r['directory'] and r['counter']=='3' and not r['ran']
    assert 'version.txt' in r['log']
print('PASS missing, empty and unsupported version refused before any modeled step')
r=exercise('three previous failures',attempt=3)
assert not r['ran'] and not r['hook'] and not r['directory'] and 'SELF-REMOVE: done' in r['log']
print('PASS three pending attempts on a valid card-present start remove the simulated hook and folder')
r=exercise('last successful attempt',attempt=2)
assert r['hook'] and r['directory'] and r['counter'] is None and 'X31' in r['ran']
print('PASS successful startup clears two pending attempts')
for event in (['stop'],['cut']*3,['c1']):
    r=exercise('lost watcher',x31=['play',*event])
    assert not r['armed'] and 'do not record' in r['log'].lower() and 'X22' not in r['ran'],(event,r)
    assert 'v4 back ready' not in r['log']
print('PASS lost, truncated or unexpected watcher event in playback never reactivates recording')
# This is the C1+RED route. For every transition library in turn, make
# that precise invocation refuse. Some steps run earlier during initialization.
events=['c1','c2','c3','play','back']
r=exercise('reference transition',x31=events)
assert 'v4 back ready, capture keys 13' in r['log'] and r['st']['enc']=='57'
seq=steps(r)
a=seq.index('X39')
exp='X39 O17 O19 V17 E17 S17 X23 K17 K6 L14 X39 X37 X32 X33 X39 X36 X34 X35 X38 X36 L13 K5 K16 X22 S16 E16 V16 O16 O18 X36'.split()
assert seq[a:]==exp,(seq,a,exp)
for j,step in enumerate(exp,a):
    fail=step+'@'+str(seq[:j+1].count(step))
    r=exercise(fail,x31=events+['c1'],fail=[fail])
    actual=steps(r)
    assert actual[:j+1]==seq[:j+1],(fail,actual,seq)
    assert not r['armed'] and r['hook'] and r['counter']=='1' and r['code']!=0,(fail,r)
    assert 'do not record' in r['log'].lower() and 'v4 back ready' not in r['log'],(fail,r)
    assert r['st']['msg'][-1]=='DO NOT RECORD',(fail,r['st']['msg'])
    assert 'X31: c1 off:' not in r['log']
    messages=r['st']['msg']
    if 'PLAYBACK READY' in messages:
        assert '5.7K READY' not in messages[messages.index('PLAYBACK READY')+1:]
    expected_cleanup={'X37':['X38'],'X32':['X35','X38'],'X33':['X34','X35','X38']}
    assert actual[j+1:]==expected_cleanup.get(step,[]),(fail,actual[j+1:])
    print('PASS refused',fail,'blocked the next key, remaining steps',actual[j+1:])
for event in ("V16:refused", "V16:cut"):
    r=exercise("C1 HDMI apply failure",x31=["c1","stop"],fail=[event])
    assert not r["st"].get("gate") and r["st"]["enc"]=="stock",r
    assert "C1 FAILED: GATE OFF" in r["st"]["msg"],r
    if event.endswith("cut"):
        assert steps(r)[-7:]==["V17","E17","S17","X23","K17","K6","L14"]
for events,fail in [(["c1"],"V17@1"),(["c1","c1"],"V17@2")]:
    r=exercise("HDMI restore failure",x31=events,fail=[fail])
    assert r["code"] and r["st"]["msg"][-1]=="DO NOT RECORD" and not r["armed"],r
print("PASS C1 refusal, lost result, startup and C1-off restore failures")
print('PASS',n,'modeled cases. These checks do not establish physical boot, flash recovery or any hardware outcome.')
