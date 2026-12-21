#!/usr/bin/env python3
"""Flow test of the draft loader's fx2boot.sh (2026-12-07, FX2_Report/emu/og69; 2026-12-08 copy with the key watcher X31 cases, keytrigger/flow_keytrigger; 2026-12-08 copy with the button probe X30 cases, keyprobe/flow_keyprobe; 2026-12-08 copy with the X28 probe cases, osd/flow_x28; 2026-12-08 copy with the colour put-back, putback/flow_c17). Offline; no camera.

The script runs under dash (a POSIX shell close to the camera's busybox ash) in a scratch folder: its absolute paths (/tmp_wbshd,
/etc/fx2boot, /version.txt, /dev/mmcb1, /etc/ld.so.preload) are rewritten into that folder, PATH gets stub `pidof` and `sleep`, and
`/bin/busybox true` (the step runner) is replaced by stub_step.py, which plays each step from a model:
  - the encoder side: stock, 57 (5.7K design) or 69 (6.9K design). X22/X24 apply, X23/X25 put back, with the rules of the kit's level 19/20:
    apply on stock -> DONE, on its own design -> NOTHING TO DO, on the other design -> refused (the 156 sites hold neither);
    put back on its own design -> DONE, on stock -> NOTHING TO DO, on the other design -> refused;
  - coprocessor steps: DONE unless the scenario makes one refuse;
  - X26: "SELECT <answer>" from the scenario (or no result file at all).
Each scenario checks the log's END line, the encoder state after the run and the Rule B counter.

usage: python3 test_fx2boot_flow.py <draft sdboot folder>
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

SD = Path(sys.argv[1]).resolve()
HERE = Path(__file__).resolve().parent
SRC = (SD / "fx2boot.sh").read_text()
LIBS = [json.loads((SD / "fx2boot_pins.json").read_text())["files"]]


def make(t, plan, enc="stock", sel="2", card=True, attempt=None, fail=(), x26_result=True, no_x27=False, x27_noresult=False, kit_result=None, no_x28=False, x28_noresult=False, gam="stock", lc4="stock", no_c17=False, no_red=False, x29="found", no_x29=False, no_x30=False, x30_noresult=False, x31=(), no_x31=False, mark=True, mode="still", pl19=False, pl29=False):
    d = t / "etc/fx2boot"
    for p in (t / "tmp", d, t / "dev", t / "bin"):
        p.mkdir(parents=True, exist_ok=True)
    for n in LIBS[0]:
        (d / n).write_bytes(b"x")
    (d / "plan").write_text(plan + "\n")
    if attempt is not None:
        (d / "attempt").write_text("%d\n" % attempt)
    (t / "etc/ld.so.preload").write_text("/etc/fx2boot/fx2hook.so\n")
    (t / "version.txt").write_text("45002_02.2025101101\n")
    if card:
        (t / "dev/mmcb1").write_text("")
    (t / "state.json").write_text(json.dumps({"enc": enc, "sel": sel, "fail": list(fail), "x26_result": x26_result, "ran": [], "x27_noresult": x27_noresult, "x28_noresult": x28_noresult, "gam": gam, "lc4": lc4, "x29": x29, "x30_noresult": x30_noresult, "x31": list(x31), "mode": mode, "pl19": pl19, "pl29": pl29}))
    if mark:                              # 2026-12-08 (keytrigger): fx2hook's mark of this power-on (run 7)
        (t / "tmp/fx2boot.g7").write_text("")
    if no_x27:
        (d / "libJit_fx2_X27.so").unlink()
    if no_x28:
        (d / "libJit_fx2_X28.so").unlink()
    if no_x29:
        (d / "libJit_fx2_X29.so").unlink()
    if no_x30:
        (d / "libJit_fx2_X30.so").unlink()
    if no_x31:
        (d / "libJit_fx2_X31.so").unlink()
    if no_c17:
        (d / "libJit_fx2_R17.so").unlink(); (d / "libJit_fx2_C17.so").unlink()
    if no_red:                            # 2026-12-10 (red): an install without the RED steps (C3 not armed)
        for n in ("O16", "O17", "O18", "O19"):
            (d / ("libJit_fx2_%s.so" % n)).unlink()
    if kit_result is not None:
        (t / "tmp/readcheck_result.txt").write_text(kit_result)
    bb = '#!/bin/sh\nexec "%s" "%s" "%s" "$@"\n' % (sys.executable, HERE / "stub_step.py", t)
    for name, body in (("pidof", "#!/bin/sh\necho 345\n"), ("sleep", "#!/bin/sh\nexit 0\n"), ("sync", "#!/bin/sh\nexit 0\n"), ("bb", bb),
                       ("usleep", "#!/bin/sh\nexec /bin/sleep 0.2\n")):    # 2026-12-08: card_check polls with usleep 200000
        (t / "bin" / name).write_text(body); os.chmod(t / "bin" / name, 0o755)
    # 2026-12-07: PATH holds ONLY the commands the FX2's own busybox has (camera_applets.txt, read from the 1.01 rootfs /bin/busybox),
    # linked to this machine's versions. A command the camera lacks (the `head` of the first menulc4awg4 install) now fails here too.
    for name in (HERE / "camera_applets.txt").read_text().split():
        if (t / "bin" / name).exists(): continue
        for d0 in ("/usr/bin", "/bin", "/usr/sbin", "/sbin"):
            if os.path.exists(f"{d0}/{name}"): os.symlink(f"{d0}/{name}", t / "bin" / name); break
    s = SRC
    for old, new in (("/tmp_wbshd", f"{t}/tmp"), ("/etc/fx2boot", f"{t}/etc/fx2boot"), ("/etc/ld.so.preload", f"{t}/etc/ld.so.preload"),
                     ("/version.txt", f"{t}/version.txt"), ("/dev/mmcb", f"{t}/dev/mmcb"),
                     ("PATH=/sbin:/bin:/usr/sbin:/usr/bin", f"PATH={t}/bin"),
                     ("/bin/busybox true", f"{t}/bin/bb true"),
                     ("/proc/$1/stat", f"{t}/proc/$1/stat")):        # 2026-12-08: card_check's zombie test, modelled by the stub
        assert old in s, old
        s = s.replace(old, new)
    (t / "fx2boot.sh").write_text(s)
    return d


def run(name, plan, want_end, want_enc, want_attempt, want_ran=None, want_msg="any", want_seq=None, want_busy_at_x28=None, want_colour=None, want_log=(), want_x29=None, want_x30=None, want_x31=None, want_arms=None, want_gate=None, want_busy_left=False, pre=None, want_play=None, **kw):
    # 2026-12-08 (stage banners): want_ran is compared with the message steps (X27) left out; want_msg is the list of banner texts in order
    # ("any" = not checked); want_seq, when given, is the whole run with X27 in place.
    t = Path(tempfile.mkdtemp(prefix="fx2flow_"))
    try:
        d = make(t, plan, **kw)
        if pre: pre(t)                    # 2026-12-11: a scripted RAM-disk state before the helper starts (a leftover busy mark, ...)
        p = subprocess.run(["dash", str(t / "fx2boot.sh"), str(d), "7", "fx2boot_v1"], capture_output=True, text=True, timeout=60)
        log = (t / "tmp/fx2boot.log").read_text() if (t / "tmp/fx2boot.log").exists() else ""
        st = json.loads((t / "state.json").read_text())
        end = [l for l in log.splitlines() if ": END" in l]
        att = (d / "attempt").read_text().strip() if (d / "attempt").exists() else None
        msgs = st.get("msg", [])
        kit = kw.get("kit_result")
        ok = (bool(end) and want_end in end[-1] and st["enc"] == want_enc and att == want_attempt
              and (want_ran is None or [x for x in st["ran"] if x not in ("X27", "X28", "X29", "X30", "X31")] == want_ran.split()) and not p.stderr.strip()
              and (want_msg == "any" or msgs == want_msg)
              and (want_seq is None or [x for x in st["ran"] if x != "X29" or "X29" in want_seq] == want_seq.split())
              and all(w in log for w in want_log)
              and (want_x29 is None or (st["ran"][:1] == ["X29"]) == want_x29)
              and (want_x30 is None or ("X30" in st["ran"]) == want_x30)
              and (want_x31 is None or st["ran"].count("X31") == want_x31)
              and (not want_x31 or st.get("busy_at_x31") == [False] * want_x31)
              and (want_arms is None or st.get("arms") == want_arms)
              and (want_x30 is not True or (st["ran"][-1:] == ["X30"] and st.get("busy_at_x30") is False and st.get("kit_at_x30") is False))
              and (want_x29 is not True or (st.get("x29_busy") is True))
              and (kit is None or (t / "tmp/readcheck_result.txt").read_text() == kit)
              and (want_busy_at_x28 is None or st.get("busy_at_x28") == want_busy_at_x28)
              and (want_colour is None or (st.get("lc4"), st.get("gam")) == want_colour)
              and (want_gate is None or sorted(st.get("gate", [])) == sorted(want_gate))
              and (want_play is None or (st["pl19"], st["pl29"]) == want_play)
              and (t / "tmp/fx2boot.busy").exists() == want_busy_left)
        print(("PASS  " if ok else "FAIL  ") + f"{name}: enc {kw.get('enc', 'stock')} -> {st['enc']}, attempt {att}, ran {' '.join(st['ran'])}"
              + (f", message {msgs}" if msgs else "") + (f", gate {st.get('gate')}" if st.get("gate") else ""))
        if not ok:
            print("   want end ~", repr(want_end), "enc", want_enc, "attempt", want_attempt, "ran", want_ran)
            print("   " + "\n   ".join(log.splitlines()[-14:]))
            if p.stderr.strip():
                print("   stderr:", p.stderr.strip()[:500])
        return ok
    finally:
        shutil.rmtree(t, ignore_errors=True)


R = []
LC = "L13 M5 M16 X24 S16 B16 R16 C16"
K7 = "L13 K5 K16 X22 S16 E16 R16 C16"
# the menu plan with colour: each De-Squeeze answer on each encoder state
R.append(run("menulc4awg4, 2.0x, stock camera", "menulc4awg4", "every step done", "69", None, "X26 X23 " + LC, enc="stock", sel="2"))
R.append(run("menulc4awg4, 2.0x, 6.9K left in place", "menulc4awg4", "every step done", "69", None, "X26 X23 " + LC, enc="69", sel="2"))
R.append(run("menulc4awg4, 2.0x, 5.7K left in place", "menulc4awg4", "every step done", "69", None, "X26 X23 " + LC, enc="57", sel="2"))
R.append(run("menulc4awg4, 1.3x, 6.9K left in place", "menulc4awg4", "every step done", "57", None, "X26 X25 " + K7, enc="69", sel="1"))
R.append(run("menulc4awg4, Off, 5.7K left in place", "menulc4awg4", "every step done", "57", None, "X26 X25 " + K7, enc="57", sel="0"))
R.append(run("menulc4awg4, Off, stock camera", "menulc4awg4", "every step done", "57", None, "X26 X25 " + K7, enc="stock", sel="0"))
# no usable answer: nothing applied, both designs back to stock, counter untouched
R.append(run("menulc4awg4, SELECT none, 6.9K left in place", "menulc4awg4", "nothing applied, the encoder side is stock", "stock", None,
             "X26 X23 X25 X23" + " R17 C17", enc="69", sel="none"))
R.append(run("menulc4awg4, SELECT none, 5.7K left in place", "menulc4awg4", "nothing applied, the encoder side is stock", "stock", None,
             "X26 X23 X25" + " R17 C17", enc="57", sel="none"))
R.append(run("menulc4awg4, the selector leaves no result", "menulc4awg4", "nothing applied, the encoder side is stock", "stock", None,
             "X26 X23 X25" + " R17 C17", enc="57", x26_result=False))
R.append(run("menulc4awg4, SELECT none with an old attempt count 2", "menulc4awg4", "nothing applied", "stock", "2", enc="stock", sel="none", attempt=2))
# failures inside a branch: the plan's own put-back step, the Rule B counter left at 1
R.append(run("menulc4awg4, 2.0x, M16 refuses", "menulc4awg4", "the encoder side is stock", "stock", "1", "X26 X23 L13 M5 M16 X25" + " R17 C17", enc="57", sel="2", fail=["M16"]))
R.append(run("menulc4awg4, 2.0x, S16 refuses after X24", "menulc4awg4", "the encoder side is stock", "stock", "1", "X26 X23 L13 M5 M16 X24 S16 X25" + " R17 C17", enc="stock", sel="2", fail=["S16"]))
R.append(run("menulc4awg4, 1.3x, C16 refuses", "menulc4awg4", "the encoder side is stock", "stock", "1", "X26 X25 " + K7 + " X23" + " R17 C17", enc="stock", sel="1", fail=["C16"]))
R.append(run("menulc4awg4, 2.0x, the 5.7K put-back reports UNDO INCOMPLETE", "menulc4awg4", "the plan was not finished", "57", "1", "X26 X23", enc="57", sel="2", fail=["X23:undo"]))
R.append(run("menulc4awg4, Rule B count 3: self-remove before the selector", "menulc4awg4", "", "57", None, "", enc="57", sel="2", attempt=3)
         if False else True)   # Rule B removal prints no END line; checked separately below
# the SD card as the switch: both designs back to stock
R.append(run("card out, plan menulc4awg4, 6.9K in place", "menulc4awg4", "the encoder side is stock (X23 and X25)", "stock", None, "X23 X25 X23" + " R17 C17", enc="69", card=False))
R.append(run("card out, plan menulc4awg4, 5.7K in place", "menulc4awg4", "the encoder side is stock (X23 and X25)", "stock", None, "X23 X25" + " R17 C17", enc="57", card=False))
R.append(run("card out, plan og57evflc4awg4, 6.9K in place", "og57evflc4awg4", "the encoder side is stock (X23 and X25)", "stock", None, "X23 X25 X23" + " R17 C17", enc="69", card=False))
R.append(run("card out, plan og2560 (4K): X20 as before", "og2560", "the encoder side is stock", "stock", None, "X20" + " R17 C17", enc="stock", card=False))
# the fixed plans
R.append(run("og69lc4awg4 on a 5.7K camera", "og69lc4awg4", "every step done", "69", None, "X23 " + LC, enc="57"))
R.append(run("og69 on a stock camera", "og69", "every step done", "69", None, "X23 L13 M5 M16 X24 S16 B16", enc="stock"))
R.append(run("menu (no colour), 2.0x", "menu", "every step done", "69", None, "X26 X23 L13 M5 M16 X24 S16 B16", enc="stock", sel="2"))
R.append(run("menu (no colour), 1.3x", "menu", "every step done", "57", None, "X26 X25 L13 K5 K16 X22 S16 E16", enc="69", sel="1"))
R.append(run("og57evflc4awg4 (the installed plan) unchanged on a 5.7K camera", "og57evflc4awg4", "every step done", "57", None, K7, enc="57"))

# menuall: De-Squeeze picks the resolution, the Picture Profile picks the look (I16 LogC4 on S-Log2, G16 AWG4 on S-Gamut3)
MA = "L13 M5 M16 X24 S16 B16 I16 G16"
MK = "L13 K5 K16 X22 S16 E16 I16 G16"
R.append(run("menuall, 2.0x, stock camera", "menuall", "every step done", "69", None, "X26 X23 " + MA, enc="stock", sel="2"))
R.append(run("menuall, 2.0x, 5.7K left in place", "menuall", "every step done", "69", None, "X26 X23 " + MA, enc="57", sel="2"))
R.append(run("menuall, 1.3x, 6.9K left in place", "menuall", "every step done", "57", None, "X26 X25 " + MK, enc="69", sel="1"))
R.append(run("menuall, Off, stock camera", "menuall", "every step done", "57", None, "X26 X25 " + MK, enc="stock", sel="0"))
R.append(run("menuall, SELECT none, 6.9K left in place", "menuall", "nothing applied, the encoder side is stock", "stock", None,
             "X26 X23 X25 X23" + " R17 C17", enc="69", sel="none"))
R.append(run("menuall, 1.3x, G16 refuses", "menuall", "the encoder side is stock", "stock", "1", "X26 X25 " + MK + " X23" + " R17 C17", enc="stock", sel="1", fail=["G16"]))
R.append(run("menuall, 2.0x, I16 refuses", "menuall", "the encoder side is stock", "stock", "1", "X26 X23 L13 M5 M16 X24 S16 B16 I16 X25" + " R17 C17", enc="stock", sel="2", fail=["I16"]))
R.append(run("menuall, 2.0x, B16 refuses (S16 shape not as expected)", "menuall", "the encoder side is stock", "stock", "1", "X26 X23 L13 M5 M16 X24 S16 B16 X25" + " R17 C17", enc="stock", sel="2", fail=["B16"]))
R.append(run("card out, plan menuall, 6.9K in place", "menuall", "the encoder side is stock (X23 and X25)", "stock", None, "X23 X25 X23" + " R17 C17", enc="69", card=False))


# ---- 2026-12-08: the on-screen banners (X27), in stages
OG, LA, F, DNR = "5.7K OPEN GATE", "ARRI LOGC4 + AWG4", "LOADER FAILED: STOCK", "DO NOT RECORD"
R.append(run("msg: og57evflc4awg4 (the installed plan): OPEN GATE after E16, then LOGC4 + AWG4 after C16", "og57evflc4awg4", "every step done", "57", None,
             K7, [OG, LA], "L13 K5 K16 X22 S16 E16 X27 R16 C16 X27", enc="57"))
R.append(run("msg: og57evflogc4: OPEN GATE, then ARRI LOGC4 after R16", "og57evflogc4", "every step done", "57", None,
             "L13 K5 K16 X22 S16 E16 R16", [OG, "ARRI LOGC4"], "L13 K5 K16 X22 S16 E16 X27 R16 X27", enc="stock"))
R.append(run("msg: menulc4awg4 1.3x: the 5.7K branch's two banners", "menulc4awg4", "every step done", "57", None, "X26 X25 " + K7, [OG, LA], enc="stock", sel="1"))
R.append(run("msg: menulc4awg4 2.0x: the 6.9K branch's two banners", "menulc4awg4", "every step done", "69", None, "X26 X23 " + LC,
             ["6.9K OPEN GATE", LA], "X26 X23 L13 M5 M16 X24 S16 B16 X27 R16 C16 X27", enc="stock", sel="2"))
R.append(run("msg: menu 1.3x (no colour): one banner", "menu", "every step done", "57", None, "X26 X25 L13 K5 K16 X22 S16 E16", [OG], enc="stock", sel="1"))
R.append(run("msg: og2560: one banner", "og2560", "every step done", "stock", None, "L13 H5 L16 X19 S16", ["OPEN GATE 3840X2560"], enc="stock"))
R.append(run("msg: menuall 1.3x: OPEN GATE after E16, nothing after G16", "menuall", "every step done", "57", None, "X26 X25 " + MK if False else "X26 X25 L13 K5 K16 X22 S16 E16 I16 G16",
             [OG], "X26 X25 L13 K5 K16 X22 S16 E16 X27 I16 G16", enc="stock", sel="1"))
R.append(run("msg: X27 refuses -> both stages tried, plan still done, counter cleared", "og57evflc4awg4", "every step done", "57", None, K7, "any",
             "L13 K5 K16 X22 S16 E16 X27 R16 C16 X27", enc="57", fail=["X27"]))
R.append(run("msg: X27 leaves no result -> plan still done", "og57evflc4awg4", "every step done", "57", None, K7, [OG, LA], enc="57", x27_noresult=True))
R.append(run("msg: X27 library absent -> plan done, no banner", "og57evflc4awg4", "every step done", "57", None, K7, [], K7, enc="57", no_x27=True))
R.append(run("msg: the kit's result file is set aside and put back unchanged around the banners", "og57evflc4awg4", "every step done", "57", None, K7,
             [OG, LA], enc="57", kit_result="readcheck 1 level 102\nkit session\n== done\n"))
R.append(run("msg: C16 refuses after OPEN GATE -> put back, LOADER FAILED: STOCK", "og57evflc4awg4", "the encoder side is stock", "stock", "1", K7 + " X23" + " R17 C17",
             [OG, F], "L13 K5 K16 X22 S16 E16 X27 R16 C16 X23 R17 C17 X27", enc="stock", fail=["C16"]))
R.append(run("msg: R16 refuses -> LOADER FAILED: STOCK after the OPEN GATE banner", "og57evflc4awg4", "the encoder side is stock", "stock", "1",
             "L13 K5 K16 X22 S16 E16 R16 X23" + " R17 C17", [OG, F], enc="stock", fail=["R16"]))
R.append(run("msg: K16 refuses before any banner -> only LOADER FAILED: STOCK", "og57evflc4awg4", "the encoder side is stock", "stock", "1",
             "L13 K5 K16 X23" + " R17 C17", [F], enc="stock", fail=["K16"]))
R.append(run("msg: C16 refuses and the put-back refuses too -> DO NOT RECORD", "og57evflc4awg4", "do not record", "57", "1",
             K7 + " X23", [OG, DNR], enc="stock", fail=["C16", "X23"]))
R.append(run("msg: a put-back step reports UNDO INCOMPLETE -> DO NOT RECORD", "menulc4awg4", "UNDO INCOMPLETE", "57", "1", "X26 X23", [DNR],
             enc="57", sel="2", fail=["X23:undo"]))
R.append(run("msg: card out, encoder put back -> no banner", "og57evflc4awg4", "the encoder side is stock (X23 and X25)", "stock", None, "X23 X25" + " R17 C17", [], enc="57", card=False))
R.append(run("msg: card out, put-back fails -> DO NOT RECORD", "og57evflc4awg4", "do not record", "57", None, "X23", [DNR], enc="57", card=False, fail=["X23:undo"]))
R.append(run("msg: selector gives no answer -> no banner", "menulc4awg4", "nothing applied, the encoder side is stock", "stock", None, "X26 X23 X25" + " R17 C17", [], enc="57", sel="none"))

# ---- 2026-12-08: the mode probe X28 (plan og57lc4probe = og57evflc4awg4, then X28 once every step is done)
P = "og57lc4probe"
R.append(run("probe: og57lc4probe on a 5.7K camera: og57evflc4awg4's steps and banners, then X28 last, busy mark gone first", P, "every step done", "57", None,
             K7, [OG, LA], "L13 K5 K16 X22 S16 E16 X27 R16 C16 X27 X28", want_busy_at_x28=False, enc="57"))
R.append(run("probe: og57lc4probe on a stock camera", P, "every step done", "57", None, K7, [OG, LA], "L13 K5 K16 X22 S16 E16 X27 R16 C16 X27 X28", enc="stock"))
R.append(run("probe: X28 refuses -> plan still done, counter cleared", P, "every step done", "57", None, K7, [OG, LA],
             "L13 K5 K16 X22 S16 E16 X27 R16 C16 X27 X28", enc="57", fail=["X28"]))
R.append(run("probe: X28 leaves no result -> plan still done", P, "every step done", "57", None, K7, [OG, LA], enc="57", x28_noresult=True))
R.append(run("probe: X28 library absent -> plan done, no X28", P, "every step done", "57", None, K7, [OG, LA], "L13 K5 K16 X22 S16 E16 X27 R16 C16 X27", enc="57", no_x28=True))
R.append(run("probe: the kit's result file is put back unchanged after X28 (and X28 still runs)", P, "every step done", "57", None, K7, [OG, LA],
             "L13 K5 K16 X22 S16 E16 X27 R16 C16 X27 X28", enc="57",
             kit_result="readcheck 1 level 102\nkit session\n== done\n"))
R.append(run("probe: C16 refuses -> put back, LOADER FAILED: STOCK, no X28", P, "the encoder side is stock", "stock", "1", K7 + " X23" + " R17 C17", [OG, F],
             "L13 K5 K16 X22 S16 E16 X27 R16 C16 X23 R17 C17 X27", enc="stock", fail=["C16"]))
R.append(run("probe: card out, 6.9K in place -> both designs back, no X28", P, "the encoder side is stock (X23 and X25)", "stock", None, "X23 X25 X23" + " R17 C17", [], "X23 X25 X23 R17 C17", enc="69", card=False))
R.append(run("probe: og57evflc4awg4 (the installed plan) still runs no X28", "og57evflc4awg4", "every step done", "57", None, K7, [OG, LA],
             "L13 K5 K16 X22 S16 E16 X27 R16 C16 X27", enc="57"))


# ---- 2026-12-08 (og69/putback): the colour put-back. The AWG4 matrices (C16) outlive a power-off; R16 does not, but a plan that stops after it
# leaves LogC4. Every end that says "stock" now runs R17 then C17 after the encoder put-back. want_colour = (log curve, gamut) after the run.
SS = ("stock", "stock")
R.append(run("colour: card out, AWG4 kept from an earlier power-on -> C17 puts S-Gamut3.Cine back", "og57lc4probe", "the colour is stock (R17 C17)", "stock", None,
             "X23 X25 R17 C17", [], "X23 X25 R17 C17", want_colour=SS, enc="57", card=False, gam="awg4"))
R.append(run("colour: card out, plan og2560 (no colour steps), AWG4 left by an earlier plan -> put back too", "og2560", "the colour is stock (R17 C17)", "stock", None,
             "X20 R17 C17", [], want_colour=SS, enc="stock", card=False, gam="awg4"))
R.append(run("colour: card out, C17 refuses -> DO NOT RECORD, run the USB undo", "og57lc4probe", "awg4_undo_usb", "stock", None,
             "X23 X25 R17 C17 O19", [DNR], want_colour=("stock", "awg4"), enc="57", card=False, gam="awg4", fail=["C17", "O19"]))
R.append(run("colour: C16 refuses after R16 -> R17 puts S-Log3 back, C17 has nothing to do, LOADER FAILED: STOCK", "og57lc4probe", "the colour is stock (R17 C17)", "stock", "1",
             K7 + " X23 R17 C17", [OG, F], "L13 K5 K16 X22 S16 E16 X27 R16 C16 X23 R17 C17 X27", want_colour=SS, enc="stock", fail=["C16"]))
R.append(run("colour: C16 and C17 both refuse (table A unknown) -> DO NOT RECORD", "og57lc4probe", "do not record", "stock", "1",
             K7 + " X23 R17 C17 O19", [OG, DNR], want_colour=("stock", "stock"), enc="stock", fail=["C16", "C17", "O19"]))
R.append(run("colour: K16 refuses on a camera that kept AWG4 -> C17 DONE, LOADER FAILED: STOCK", "og57lc4probe", "the colour is stock (R17 C17)", "stock", "1",
             "L13 K5 K16 X23 R17 C17", [F], want_colour=SS, enc="stock", gam="awg4", fail=["K16"]))
R.append(run("colour: selector with no answer on a camera that kept AWG4 -> C17 DONE", "menulc4awg4", "the colour is stock (R17 C17)", "stock", None,
             "X26 X23 X25 R17 C17", [], want_colour=SS, enc="57", sel="none", gam="awg4"))
R.append(run("colour: the normal power-on with AWG4 kept (C16 NOTHING TO DO) -> no put-back, LogC4 + AWG4 on", "og57lc4probe", "every step done", "57", None,
             K7, [OG, LA], "L13 K5 K16 X22 S16 E16 X27 R16 C16 X27 X28", want_colour=("logc4", "awg4"), enc="57", gam="awg4"))
R.append(run("colour: an install without R17/C17 -> card out says the colour was not checked", "og57lc4probe", "the colour is not checked", "stock", None,
             "X23 X25", [], want_colour=("stock", "awg4"), enc="57", card=False, gam="awg4", no_c17=True))


# ---- 2026-12-08: the power-on card check X29 (og57lc4probe only, right after the plan is read, read-only, its outcome never changes the plan)
S7 = "X29 L13 K5 K16 X22 S16 E16 X27 R16 C16 X27 X28"
R.append(run("card: X29 runs FIRST, finds SETTINGS.TXT, its lines in the log; the plan as before", P, "every step done", "57", None, K7, [OG, LA], S7,
             want_x29=True, want_log=("X29: the card check reads the SD card", "X29: done", "    found FX2BOOT/SETTINGS.TXT", "    txt plan=og57lc4probe",
                                      "    fs exfat partoff 32768", "    == reads blocks 5"), enc="stock"))
R.append(run("card: no FX2BOOT folder on the card -> logged, plan unchanged", P, "every step done", "57", None, K7, [OG, LA], S7,
             want_x29=True, want_log=("X29: done", "    no FX2BOOT folder"), enc="57", x29="nofile"))
R.append(run("card: a read error -> its !! line logged, plan unchanged", P, "every step done", "57", None, K7, [OG, LA], S7,
             want_x29=True, want_log=("X29: done", "    !! pread at 0x1000 returned -5"), enc="stock", x29="error"))
R.append(run("card: the report is cut short -> logged as not complete, plan unchanged", P, "every step done", "57", None, K7, [OG, LA], S7,
             want_x29=True, want_log=("X29: the report is not complete",), enc="stock", x29="cut"))
R.append(run("card: X29 exits with no report (zombie seen in /proc) -> logged at once, plan unchanged", P, "every step done", "57", None, K7, [OG, LA], S7,
             want_x29=True, want_log=("X29: the card check left no report",), enc="stock", x29="none"))
R.append(run("card: X29 never returns -> stopped after 10 s, plan unchanged", P, "every step done", "57", None, K7, [OG, LA], S7,
             want_x29=True, want_log=("X29: no answer in 10 s: stopped",), enc="stock", x29="hang"))
R.append(run("card: an install without X29 -> one log line, plan unchanged", P, "every step done", "57", None, K7, [OG, LA],
             "L13 K5 K16 X22 S16 E16 X27 R16 C16 X27 X28", want_x29=False, want_log=("X29: ", "is absent (an install before the card check)"), enc="stock", no_x29=True))
R.append(run("card: the kit's result file is there at power-on -> X29 still reports, the kit's file comes back unchanged", P, "every step done", "57", None,
             K7, [OG, LA], S7, want_x29=True, want_log=("    found FX2BOOT/SETTINGS.TXT",), enc="stock", kit_result="fx2read old session\n== done\n"))
R.append(run("card: a failed plan after X29 -> put-back as before (X29 changes nothing)", P, "the colour is stock (R17 C17)", "stock", "1",
             "L13 K5 K16 X23 R17 C17", want_x29=True, want_log=("X29: done",), enc="stock", fail=["K16"]))
R.append(run("card: other plans never run X29 (og57evflc4awg4)", "og57evflc4awg4", "every step done", "57", None, K7, want_x29=False, enc="57"))
R.append(run("card: card out -> no X29 (the switch is off before the plan is read)", P, "the colour is stock", "stock", None, "X23 X25 R17 C17", want_x29=False, enc="57", card=False))


# ---- 2026-12-08: the plan cardsel (DESIGN_CARDSEL.md): FX2BOOT/SETTINGS.TXT picks the steps; X29's checked key lines only
C, B6 = "cardsel", "L13 K5 K16 X22 S16 E16"
RC = "O17 O19 "                          # 2026-12-10 (red): red_clear before a cardsel power-on plan (NOTHING TO DO on a camera without the RED look)
DEF = "key gate 57k|key log logc4|key gamut awg4|keys end 3"
STK, ERR = "SETTINGS: STOCK", "SETTINGS ERROR: STOCK"
R.append(run("cardsel: the three default keys, stock camera -> og57evflc4awg4's steps and banners", C, "every step done", "57", None, RC + B6 + " R16 C16", [OG, LA],
             want_x29=True, want_colour=("logc4", "awg4"), want_log=("settings (FX2BOOT/SETTINGS.TXT): gate=57k log=logc4 gamut=awg4 probe=off -> " + B6 + " R16 C16",
             "    key gate 57k", "    keys end 3"), enc="stock", x29="keys:" + DEF))
R.append(run("cardsel: no FX2BOOT folder -> defaults", C, "every step done", "57", None, RC + B6 + " R16 C16", [OG, LA], want_x29=True,
             want_log=("settings (defaults: no FX2BOOT/SETTINGS.TXT): gate=57k log=logc4 gamut=awg4",), enc="57", x29="nofile"))
for k, why in (("hang", "X29: no answer in 10 s"), ("cut", "X29: the report is not complete"), ("none", "X29: the card check left no report"),
               ("error", "!! pread at 0x1000")):
    R.append(run("cardsel: card check %s -> defaults" % k, C, "every step done", "57", None, RC + B6 + " R16 C16", [OG, LA], want_x29=True,
                 want_log=(why, "defaults: ") if k != "error" else (why, "defaults: no FX2BOOT/SETTINGS.TXT"), enc="stock", x29=k))
R.append(run("cardsel: an install without X29 -> defaults", C, "every step done", "57", None, RC + B6 + " R16 C16", [OG, LA], want_x29=False,
             want_log=("defaults: the card check gave no complete report",), enc="stock", no_x29=True))
R.append(run("cardsel: logc4 + sgamut3cine, AWG4 kept from before -> C17 puts it back", C, "every step done", "57", None, RC + B6 + " R16 C17",
             [OG, "LOGC4 + S-GAMUT3.CINE"], want_x29=True, want_colour=("logc4", "stock"), enc="57", gam="awg4",
             x29="keys:key gate 57k|key log logc4|key gamut sgamut3cine|keys end 3"))
R.append(run("cardsel: slog3 + awg4, stock camera", C, "every step done", "57", None, RC + B6 + " R17 C16", [OG, "S-LOG3 + AWG4"], want_x29=True,
             want_colour=("stock", "awg4"), enc="stock", x29="keys:key log slog3|key gamut awg4|keys end 2"))
R.append(run("cardsel: slog3 + sgamut3cine, LogC4 + AWG4 left in place -> both put back", C, "every step done", "57", None, RC + B6 + " R17 C17",
             [OG, "S-LOG3 + S-GAMUT3.CINE"], want_x29=True, want_colour=("stock", "stock"), enc="57", gam="awg4", lc4="logc4",
             x29="keys:key log slog3|key gamut sgamut3cine|keys end 2"))
R.append(run("cardsel: only log=slog3 -> gate and gamut default", C, "every step done", "57", None, RC + B6 + " R17 C16", [OG, "S-LOG3 + AWG4"],
             want_x29=True, enc="stock", x29="keys:key log slog3|keys end 1"))
R.append(run("cardsel: 5.7K + AWG4 kept, defaults -> every step done (C16 nothing to do)", C, "every step done", "57", None, RC + B6 + " R16 C16", [OG, LA],
             want_x29=True, want_colour=("logc4", "awg4"), enc="57", gam="awg4", x29="keys:" + DEF))
# gate=off and errors: nothing applied, both designs + the colour back to stock, the counter untouched
R.append(run("cardsel: gate=off on a 5.7K + AWG4 camera -> stock, SETTINGS: STOCK", C, "nothing applied, the encoder side is stock, the colour is stock", "stock",
             None, "X23 X25 R17 C17", [STK], want_x29=True, want_colour=("stock", "stock"), want_log=("gate=off probe=off: nothing is applied",), enc="57", gam="awg4",
             x29="keys:key gate off|keys end 1"))
for name, keys, why in (
        ("an unknown key", "keyerr line 2 unknown key|key gate 57k|keys end 1", "settings: SETTINGS.TXT line 2 unknown key: nothing is applied"),
        ("RTF", "keyerr rtf|keys end 0", "settings: SETTINGS.TXT rtf: nothing is applied"),
        ("log=slog2", "key log slog2|keys end 1", "settings: log=slog2 is not logc4 or slog3"),
        ("gate=6.9k", "key gate 6.9k|keys end 1", "settings: gate=6.9k is not 57k or off"),
        ("gamut=s-gamut3.cine", "key gamut s-gamut3.cine|keys end 1", "settings: gamut=s-gamut3.cine is not awg4 or sgamut3cine"),
        ("no keys end (file not read)", "key gate 57k", "settings: the settings file could not be read")):
    R.append(run("cardsel: %s -> stock, SETTINGS ERROR: STOCK" % name, C, "nothing applied, the encoder side is stock", "stock", None, "X23 X25 R17 C17", [ERR],
                 want_x29=True, want_colour=("stock", "stock"), want_log=(why,), enc="57", gam="awg4", lc4="logc4", x29="keys:" + keys))
R.append(run("cardsel: the old test file (found, no key lines) -> stock", C, "nothing applied", "stock", None, "X23 X25 R17 C17", [ERR], want_x29=True,
             want_log=("the settings file could not be read",), enc="57", x29="found"))
R.append(run("cardsel: an error with an old attempt count 2 -> count untouched", C, "nothing applied", "stock", "2", "X23 X25 R17 C17", [ERR],
             enc="stock", attempt=2, x29="keys:keyerr rtf|keys end 0"))
R.append(run("cardsel: gate=off, the 5.7K put-back says UNDO INCOMPLETE -> do not record", C, "do not record", "57", None, "X23", [DNR],
             enc="57", fail=["X23:undo"], x29="keys:key gate off|keys end 1"))
R.append(run("cardsel: gate=off, C17 and O19 refuse -> do not record, run the USB undo", C, "awg4_undo_usb", "stock", None, "X23 X25 R17 C17 O19", [DNR],
             enc="57", gam="awg4", fail=["C17", "O19"], x29="keys:key gate off|keys end 1"))
# failures inside the chosen steps and the card switch: unchanged behaviour
R.append(run("cardsel: K16 refuses -> encoder + colour back, LOADER FAILED: STOCK, count 1", C, "the colour is stock (R17 C17)", "stock", "1",
             RC + "L13 K5 K16 X23 R17 C17", [F], enc="stock", fail=["K16"], x29="keys:" + DEF))
R.append(run("cardsel: R17 refuses on slog3 -> encoder back, colour unknown -> DO NOT RECORD", C, "logc4_undo_usb", "stock", "1",
             RC + B6 + " R17 X23 R17 O17", [OG, DNR], enc="stock", fail=["R17", "O17"], x29="keys:key log slog3|keys end 1"))
R.append(run("cardsel: card out, 5.7K + AWG4 kept -> no X29, everything back", C, "the colour is stock (R17 C17)", "stock", None, "X23 X25 R17 C17",
             want_x29=False, want_colour=("stock", "stock"), enc="57", gam="awg4", card=False))

# ---- 2026-12-08 (og69/keyprobe): probe=keys runs the button probe X30 last (after the put-backs or after the plan), busy mark gone,
# the kit's result file aside; probe=off or no probe key: never; a probe value not in the list: stock, no X30
R.append(run("keyprobe: gate=off probe=keys on a 5.7K + AWG4 camera -> stock, SETTINGS: STOCK, then X30 last", C,
             "nothing applied, the encoder side is stock, the colour is stock", "stock", None, "X23 X25 R17 C17", [STK], want_x29=True, want_x30=True,
             want_colour=("stock", "stock"), want_log=("gate=off probe=keys: nothing is applied", "X30: the button probe runs for 74 s",
             "X30: DONE: window read 287 times"), enc="57", gam="awg4", x29="keys:key gate off|key probe keys|keys end 2"))
R.append(run("keyprobe: defaults + probe=keys -> every step done, then X30 last", C, "every step done", "57", None, RC + B6 + " R16 C16", [OG, LA],
             want_x29=True, want_x30=True, want_colour=("logc4", "awg4"), want_log=("gate=57k log=logc4 gamut=awg4 probe=keys -> " + B6 + " R16 C16",
             "Rule B: plan ok"), enc="stock", x29="keys:key probe keys|keys end 1"))
R.append(run("keyprobe: probe=off -> no X30", C, "every step done", "57", None, RC + B6 + " R16 C16", [OG, LA], want_x29=True, want_x30=False,
             want_log=("probe=off -> ",), enc="stock", x29="keys:key probe off|keys end 1"))
R.append(run("keyprobe: no probe key (the default file) -> no X30", C, "every step done", "57", None, RC + B6 + " R16 C16", [OG, LA], want_x29=True, want_x30=False,
             enc="stock", x29="keys:" + DEF))
R.append(run("keyprobe: probe=maybe -> stock, SETTINGS ERROR: STOCK, no X30", C, "nothing applied, the encoder side is stock", "stock", None, "X23 X25 R17 C17", [ERR],
             want_x29=True, want_x30=False, want_log=("settings: probe=maybe is not keys or off",), enc="57", x29="keys:key probe maybe|keys end 1"))
R.append(run("keyprobe: probe=keys with an unknown key -> stock, no X30", C, "nothing applied", "stock", None, "X23 X25 R17 C17", [ERR], want_x29=True,
             want_x30=False, enc="57", x29="keys:key probe keys|keyerr line 3 unknown key|keys end 1"))
R.append(run("keyprobe: X30 leaves no result -> noted, the plan stands", C, "every step done", "57", None, RC + B6 + " R16 C16", [OG, LA], want_x29=True,
             want_x30=True, want_log=("X30: the step left no result", "X30: none; the plan stands all the same"), enc="stock",
             x29="keys:key probe keys|keys end 1", x30_noresult=True))
R.append(run("keyprobe: an install without X30 -> noted, the plan stands", C, "every step done", "57", None, RC + B6 + " R16 C16", [OG, LA], want_x29=True,
             want_x30=False, want_log=("libJit_fx2_X30.so is absent", "X30: absent; the plan stands all the same"), enc="stock",
             x29="keys:key probe keys|keys end 1", no_x30=True))
R.append(run("keyprobe: probe=keys but K16 refuses -> put-back as before, no X30", C, "the colour is stock (R17 C17)", "stock", "1",
             RC + "L13 K5 K16 X23 R17 C17", [F], want_x30=False, enc="stock", fail=["K16"], x29="keys:key probe keys|keys end 1"))
R.append(run("keyprobe: the kit's result file there at power-on -> X30 runs with it aside, it comes back unchanged", C, "every step done", "57", None,
             RC + B6 + " R16 C16", [OG, LA], want_x29=True, want_x30=True, enc="stock", x29="keys:key probe keys|keys end 1",
             kit_result="fx2read old session\n== done\n"))
R.append(run("keyprobe: gate=off probe=keys, kit file there -> X30 with it aside, file back", C, "nothing applied", "stock", None, "X23 X25 R17 C17", [STK],
             want_x29=True, want_x30=True, enc="stock", x29="keys:key gate off|key probe keys|keys end 2", kit_result="fx2read old session\n== done\n"))
R.append(run("keyprobe: other plans never run X30 (og57lc4probe)", "og57lc4probe", "every step done", "57", None, K7, want_x30=False, enc="stock"))
R.append(run("keyprobe: card out, plan cardsel -> no X29, no X30", C, "the colour is stock", "stock", None, "X23 X25 R17 C17", want_x29=False, want_x30=False,
             enc="57", card=False))


def rule_b():
    t = Path(tempfile.mkdtemp(prefix="fx2flow_"))
    try:
        d = make(t, "menulc4awg4", enc="57", sel="2", attempt=3)
        subprocess.run(["dash", str(t / "fx2boot.sh"), str(d), "7", "fx2boot_v1"], capture_output=True, text=True, timeout=60)
        log = (t / "tmp/fx2boot.log").read_text()
        st = json.loads((t / "state.json").read_text())
        ok = "Rule B: three uncleared" in log and not (t / "etc/ld.so.preload").exists() and st["ran"] == []
        print(("PASS  " if ok else "FAIL  ") + "menulc4awg4 with Rule B count 3: the loader removes itself before the selector runs; no step ran")
        return ok
    finally:
        shutil.rmtree(t, ignore_errors=True)


R[R.index(True)] = rule_b()

# ---- 2026-12-08 (og69/keytrigger): trigger=keys. At power-on the camera is put back to stock (as gate=off) and HOLD C1 OR C2 is shown;
# the key watcher X31 (stubbed: x31 = its outcomes in order; "stop" once they run out) waits with the busy mark gone and the kit's file
# back; FIRE c1 runs the gate steps (or, when the gate is on, its put-back), FIRE c2 the colour steps (or R17/C17); STOP ends the watch;
# a newer power-on ends this helper untouched. Toggle (user: "both keys"): hold again = back to stock.
G6, G6X = "L13 K5 K16 X22 S16 E16", "E17 S17 X23 K17 K6 L14"
G6D = G6                                  # 2026-12-11: U37 dropped from C1 again (it refused from the loader on camera); C1 = the gate only
PB = "X23 X25 R17 C17"                    # stock_both + colour_back on a camera that kept 5.7K + AWG4
# 2026-12-10 (red): C3 is armed whenever the RED steps are installed, so the banners and arm lines name it
HK, HC1, HC2 = "HOLD C1, C2 OR C3", "HOLD C1 OR C3", "HOLD C2 OR C3"
GO, LO = "OPEN GATE OFF", "ARRI LOOK OFF"
DEFK = "key trigger keys|keys end 1"
A0, A1, A2, A12 = "arm 123 on - run 7", "arm 123 on 1 run 7", "arm 123 on 2 run 7", "arm 123 on 12 run 7"
R.append(run("keys: C1 then C2 -> gate, then LogC4 + AWG4; counter cleared", C, "key actions: c1:on c2:on; on now: open gate + colour", "57", None,
             PB + " " + G6D + " R16 C16", [HK, OG, LA], want_x29=True, want_x31=3, want_arms=[A0, A1, A12], want_colour=("logc4", "awg4"),
             want_log=("trigger=keys gate=57k log=logc4 gamut=awg4: nothing at power-on", "X31: c1 on -> " + G6D, "X31: c2 on -> R16 C16",
                       "    kw 6100 FIRE c1"), enc="57", gam="awg4", x29="keys:" + DEFK, x31=["c1", "c2"]))
R.append(run("keys toggle: C1 on, C1 off -> the gate put-back E17 S17 X23 K17 K6 L14, OPEN GATE OFF, stock", C, "key actions: c1:on c1:off; on now: nothing (stock);", "stock", None,
             PB + " " + G6D + " " + G6X, [HK, OG, GO], want_x31=3, want_arms=[A0, A1, A0], want_colour=("stock", "stock"),
             want_log=("X31: c1 off -> " + G6X, "X31: c1 off: every step done"), enc="stock", x29="keys:" + DEFK, x31=["c1", "c1"]))
R.append(run("keys toggle: C2 on, C2 off -> R17 C17, ARRI LOOK OFF", C, "key actions: c2:on c2:off", "stock", None, PB + " R16 C16 R17 C17", [HK, LA, LO],
             want_x31=3, want_arms=[A0, A2, A0], want_colour=("stock", "stock"), enc="stock", x29="keys:" + DEFK, x31=["c2", "c2"]))
R.append(run("keys toggle: on, off, on again for both -> gate + look on at the end", C, "key actions: c1:on c2:on c1:off c2:off c1:on c2:on; on now: open gate + colour",
             "57", None, PB + " " + G6D + " R16 C16 " + G6X + " R17 C17 " + G6D + " R16 C16", [HK, OG, LA, GO, LO, OG, LA], want_x31=7,
             want_arms=[A0, A1, A12, A2, A0, A1, A12], want_colour=("logc4", "awg4"), enc="stock", x29="keys:" + DEFK, x31=["c1", "c2", "c1", "c2", "c1", "c2"]))
R.append(run("keys toggle: gate off fails at K17 -> DO NOT RECORD, battery out", C, "C1's put-back stopped at K17", "stock", "1",
             PB + " " + G6D + " E17 S17 X23 K17", [HK, OG, DNR], want_x31=2, want_log=("the camera is between open gate and stock",),
             enc="stock", x29="keys:" + DEFK, x31=["c1", "c1"], fail=["K17"]))
R.append(run("keys toggle: look off fails at C17 -> DO NOT RECORD, USB undo", C, "C2's put-back stopped at C17", "stock", "1",
             PB + " R16 C16 R17 C17", [HK, LA, DNR], want_x31=2, want_colour=("stock", "awg4"), enc="stock", x29="keys:" + DEFK, x31=["c2", "c2"], fail=["C17@2"]))
R.append(run("keys: C2 first, then the watch stops -> colour only, encoder stock", C, "key actions: c2:on", "stock", None, PB + " R16 C16",
             [HK, LA], want_x31=2, want_arms=[A0, A2], want_colour=("logc4", "awg4"), enc="57", gam="awg4", x29="keys:" + DEFK, x31=["c2", "stop"]))
R.append(run("keys: nothing held, the watch stops -> stock, nothing applied", C, "key actions: none", "stock", None, PB, [HK], want_x31=1,
             want_colour=("stock", "stock"), want_log=("X31: STOP: the camera application's memory",), enc="57", gam="awg4", x29="keys:" + DEFK, x31=["stop"]))
R.append(run("keys: a newer power-on's helper starts -> this one ends, touching nothing", C, "a newer power-on's helper has started", "stock", None, PB, [HK],
             want_x31=1, enc="57", x29="keys:" + DEFK, x31=["newer"], kit_result="fx2read old session\n== done\n"))
R.append(run("keys: a newer power-on while the gate is on -> ends untouched (the resume put the camera back)", C, "a newer power-on's helper has started", "57", None,
             PB + " " + G6D, [HK, OG], want_x31=2, enc="stock", x29="keys:" + DEFK, x31=["c1", "newer"]))
R.append(run("keys: gate=off -> only C2 armed; C2 on, C2 off", C, "key actions: c2:on c2:off", "stock", None, PB + " R16 C16 R17 C17", [HC2, LA, LO], want_x31=3,
             want_arms=["arm 23 on - run 7", "arm 23 on 2 run 7", "arm 23 on - run 7"], enc="57", x29="keys:key gate off|key trigger keys|keys end 2", x31=["c2", "c2"]))
R.append(run("keys: log=slog3 gamut=sgamut3cine -> only C1 armed; C1 -> gate, colour stock", C, "key actions: c1:on", "57", None, PB + " " + G6D, [HC1, OG],
             want_x31=2, want_arms=["arm 13 on - run 7", "arm 13 on 1 run 7"], want_colour=("stock", "stock"), enc="stock",
             x29="keys:key log slog3|key gamut sgamut3cine|key trigger keys|keys end 3", x31=["c1"]))
R.append(run("keys: log=logc4 gamut=sgamut3cine, C2 on/off -> R16, then R17; ARRI LOGC4 / ARRI LOOK OFF", C, "key actions: c2:on c2:off", "stock", None,
             PB + " R16 R17", [HC2, "ARRI LOGC4", LO], want_x31=3, want_colour=("stock", "stock"), enc="stock",
             x29="keys:key gate off|key gamut sgamut3cine|key trigger keys|keys end 3", x31=["c2", "c2"]))
R.append(run("keys: only C1 armed, a FIRE c2 report is not taken -> the watch ends", C, "key actions: none", "stock", None, PB, [HC1], want_x31=1,
             want_log=("FIRE c2 for a key that is not armed",), enc="stock", x29="keys:key log slog3|key gamut sgamut3cine|key trigger keys|keys end 3", x31=["c2"]))
R.append(run("keys: gate=off slog3 sgamut3cine -> nothing to arm: stock, no X31", C, "nothing applied", "stock", None, PB, [STK], want_x31=0,
             want_log=("no key has anything to do",), enc="57", gam="awg4", no_red=True,
             x29="keys:key gate off|key log slog3|key gamut sgamut3cine|key trigger keys|keys end 4"))
# 2026-12-11 (stability): a failed "on" puts back exactly what it applied (newest first), shows C1 FAILED: GATE OFF, puts the Rule B counter
# back, and the watch goes on (before: only X23 + R17 C17, L13 K5 left applied, LOADER FAILED: STOCK, counter 1, the watch ended)
R.append(run("keys: C1 fires but K16 refuses -> K6 L14 undo L13 K5, C1 FAILED: GATE OFF, counter back, watch goes on (C2 then works)", C,
             "key actions: c1:failed c2:on; on now: colour", "stock", None, PB + " L13 K5 K16 K6 L14 R16 C16", [HK, "C1 FAILED: GATE OFF", LA], want_x31=3,
             want_gate=[], want_colour=("logc4", "awg4"), enc="57", gam="awg4", fail=["K16"], x29="keys:" + DEFK, x31=["c1", "c2"]))
R.append(run("keys: Rule B count 2 at power-on, C1 fires and finishes -> counter cleared", C, "key actions: c1:on", "57", None, PB + " " + G6D, [HK, OG],
             want_x31=2, enc="stock", attempt=2, x29="keys:" + DEFK, x31=["c1", "stop"]))
R.append(run("keys: Rule B count 2, nothing fires -> counter left at 2", C, "key actions: none", "stock", "2", PB, [HK], want_x31=1, enc="stock", attempt=2,
             x29="keys:" + DEFK, x31=["stop"]))
R.append(run("keys: the kit's result file there -> back while watching, aside while firing, back at the end", C, "key actions: c1:on c1:off", "stock", None,
             PB + " " + G6D + " " + G6X, [HK, OG, GO], want_x31=3, enc="stock", x29="keys:" + DEFK, x31=["c1", "c1"], kit_result="fx2read old session\n== done\n"))
R.append(run("keys: X31's report cut short once -> retried, the watch goes on", C, "key actions: none", "stock", None, PB, [HK], want_x31=2,
             want_log=("X31: no complete report (1 of 3)",), enc="57", x29="keys:" + DEFK, x31=["cut"]))
R.append(run("keys: X31's report cut short 3 times in a row -> the watch ends, nothing applied", C, "key actions: none", "stock", None, PB, [HK], want_x31=3,
             want_log=("no complete report, 3 times in a row",), enc="57", x29="keys:" + DEFK, x31=["cut", "cut", "cut"]))
R.append(run("keys: a FIRE c4 report is not taken -> the watch ends", C, "key actions: none", "stock", None, PB, [HK], want_x31=1, enc="57",
             x29="keys:" + DEFK, x31=["fire_c4"]))
R.append(run("keys: an install without X31 -> stock, nothing applied", C, "no key watcher", "stock", None, PB, [HK], want_x31=0, enc="57",
             x29="keys:" + DEFK, no_x31=True))
R.append(run("keys: trigger=keys with probe=keys -> SETTINGS ERROR: STOCK, no X31, no X30", C, "nothing applied", "stock", None, PB, [ERR], want_x31=0,
             want_x30=False, want_log=("trigger=keys and probe=keys cannot be used together",), enc="57",
             x29="keys:key probe keys|key trigger keys|keys end 2"))
R.append(run("keys: trigger=c1 -> SETTINGS ERROR: STOCK, no X31", C, "nothing applied", "stock", None, PB, [ERR], want_x31=0,
             want_log=("trigger=c1 is not power or keys",), enc="57", x29="keys:key trigger c1|keys end 1"))
R.append(run("keys: trigger=power -> the power-on plan as before, no X31", C, "every step done", "57", None, RC + G6 + " R16 C16", [OG, LA], want_x31=0,
             want_log=("-> L13 K5 K16 X22 S16 E16 R16 C16 (trigger=power)",), enc="stock", x29="keys:key trigger power|keys end 1"))
R.append(run("keys: card out with trigger=keys on the card -> no X29, no X31, everything back", C, "the colour is stock", "stock", None, PB,
             want_x29=False, want_x31=0, enc="57", gam="awg4", card=False, x31=["c1"]))

# ---- 2026-12-10 (FX2_Report/emu/red): C3 = RED Log3G10 + REDWideGamutRGB (O16 O18; off O17 O19). C2 and C3 share the records and table A:
# a hold of one while the other is on runs the other's put-back first, in the same fire. The colour model refuses the other look's bytes.
RL, RLO = "RED LOG3G10 + RWG", "RED LOOK OFF"
A3, A13 = "arm 123 on 3 run 7", "arm 123 on 13 run 7"
R.append(run("red: C3 -> O16 O18, RED LOG3G10 + RWG; counter cleared", C, "key actions: c3:on; on now: RED look", "stock", None, PB + " O16 O18",
             [HK, RL], want_x31=2, want_arms=[A0, A3], want_colour=("log3g10", "rwg"), want_log=("X31: c3 on -> O16 O18", "X31: c3 on: every step done"),
             enc="57", gam="awg4", x29="keys:" + DEFK, x31=["c3"]))
R.append(run("red: C3 on, C3 off -> O17 O19, RED LOOK OFF, stock", C, "key actions: c3:on c3:off", "stock", None, PB + " O16 O18 O17 O19",
             [HK, RL, RLO], want_x31=3, want_arms=[A0, A3, A0], want_colour=("stock", "stock"), enc="stock", x29="keys:" + DEFK, x31=["c3", "c3"]))
R.append(run("red: C2 on, then C3 -> R17 C17 first, then O16 O18 (one fire)", C, "key actions: c2:on c3:on; on now: RED look", "stock", None,
             PB + " R16 C16 R17 C17 O16 O18", [HK, LA, RL], want_x31=3, want_arms=[A0, A2, A3], want_colour=("log3g10", "rwg"),
             want_log=("X31: c3 on -> R17 C17 O16 O18",), enc="stock", x29="keys:" + DEFK, x31=["c2", "c3"]))
R.append(run("red: C3 on, then C2 -> O17 O19 first, then R16 C16 (one fire)", C, "key actions: c3:on c2:on; on now: colour", "stock", None,
             PB + " O16 O18 O17 O19 R16 C16", [HK, RL, LA], want_x31=3, want_arms=[A0, A3, A2], want_colour=("logc4", "awg4"),
             want_log=("X31: c2 on -> O17 O19 R16 C16",), enc="stock", x29="keys:" + DEFK, x31=["c3", "c2"]))
R.append(run("red: C1 then C3 -> open gate + RED look", C, "on now: open gate + RED look", "57", None, PB + " " + G6D + " O16 O18", [HK, OG, RL],
             want_x31=3, want_arms=[A0, A1, A13], want_colour=("log3g10", "rwg"), enc="stock", x29="keys:" + DEFK, x31=["c1", "c3"]))
R.append(run("red: C3, C2, C3, C3 -> RED, ARRI, RED, then stock", C, "key actions: c3:on c2:on c3:on c3:off", "stock", None,
             PB + " O16 O18 O17 O19 R16 C16 R17 C17 O16 O18 O17 O19", [HK, RL, LA, RL, RLO], want_x31=5, want_arms=[A0, A3, A2, A3, A0],
             want_colour=("stock", "stock"), enc="stock", x29="keys:" + DEFK, x31=["c3", "c2", "c3", "c3"]))
R.append(run("red: power-on with RWG kept in table A (trigger=keys) -> C17 refuses, O19 puts it back", C, "key actions: none", "stock", None,
             "X23 X25 R17 C17 O19", [HK], want_x31=1, want_colour=("stock", "stock"), want_log=("O19: the RED look's put-back, as the ARRI one refused",),
             enc="stock", gam="rwg", x29="keys:" + DEFK, x31=["stop"]))
R.append(run("red: resume with Log3G10 + RWG kept (trigger=keys) -> O17 and O19 put both back", C, "key actions: none", "stock", None,
             "X23 X25 R17 O17 C17 O19", [HK], want_x31=1, want_colour=("stock", "stock"), enc="57", gam="rwg", lc4="log3g10", x29="keys:" + DEFK, x31=["stop"]))
R.append(run("red: card out with RWG kept -> the colour is put back (O19)", C, "the colour is stock (RED put back: O19)", "stock", None,
             "X23 X25 R17 C17 O19", want_x29=False, want_x31=0, want_colour=("stock", "stock"), enc="57", gam="rwg", card=False))
R.append(run("red: trigger=power defaults with RWG kept -> red_clear O19, then LogC4 + AWG4", C, "every step done", "57", None, RC + G6 + " R16 C16",
             [OG, LA], want_x31=0, want_colour=("logc4", "awg4"), enc="stock", gam="rwg", x29="keys:key trigger power|keys end 1"))
R.append(run("red: trigger=power, red_clear meets AWG4 -> O19 refused (nothing written), C16 nothing to do", C, "every step done", "57", None,
             RC + G6 + " R16 C16", [OG, LA], want_x31=0, want_colour=("logc4", "awg4"), want_log=("O19: refused = the RED look is not there",),
             enc="57", gam="awg4", x29="keys:key trigger power|keys end 1"))
R.append(run("red: trigger=power, red_clear UNDO -> do not record, nothing else runs", C, "do not record", "stock", None, "O17 O19", [DNR],
             want_x31=0, enc="stock", gam="rwg", fail=["O19:undo"], x29="keys:key trigger power|keys end 1"))
R.append(run("red: C2 on, C3 hold, O16 refuses -> colour all back (R17 C17), C3 FAILED: LOOK OFF, counter back, watch goes on", C,
             "key actions: c2:on c3:failed; on now: nothing (stock)", "stock", None, PB + " R16 C16 R17 C17 O16 R17 C17",
             [HK, LA, "C3 FAILED: LOOK OFF"], want_x31=3, want_colour=("stock", "stock"), enc="stock", fail=["O16"], x29="keys:" + DEFK, x31=["c2", "c3"]))
R.append(run("red: C3 off fails at O19 -> C3's put-back stopped, DO NOT RECORD", C, "C3's put-back stopped at O19", "stock", "1",
             PB + " O16 O18 O17 O19", [HK, RL, DNR], want_x31=2, want_colour=("stock", "rwg"), enc="stock", fail=["O19@1"],
             x29="keys:" + DEFK, x31=["c3", "c3"]))
R.append(run("red: gate=off slog3 sgamut3cine -> only C3 armed: HOLD C3: RED LOOK; C3 on", C, "key actions: c3:on", "stock", None, PB + " O16 O18",
             ["HOLD C3: RED LOOK", RL], want_x31=2, want_arms=["arm 3 on - run 7", "arm 3 on 3 run 7"], want_colour=("log3g10", "rwg"), enc="57", gam="awg4",
             x29="keys:key gate off|key log slog3|key gamut sgamut3cine|key trigger keys|keys end 4", x31=["c3"]))
R.append(run("red: an install without the RED steps -> HOLD C1 OR C2, arm 12 (as before)", C, "key actions: none", "stock", None, PB, ["HOLD C1 OR C2"],
             want_x31=1, want_arms=["arm 12 on - run 7"], enc="57", gam="awg4", no_red=True, x29="keys:" + DEFK, x31=["stop"]))
R.append(run("red: an install without the RED steps, a FIRE c3 report is not taken", C, "key actions: none", "stock", None, PB, ["HOLD C1 OR C2"],
             want_x31=1, want_log=("FIRE c3 for a key that is not armed",), enc="57", no_red=True, x29="keys:" + DEFK, x31=["fire_c3"]))
R.append(run("red: a bare FIRE c3 report -> C3 on", C, "key actions: c3:on", "stock", None, PB + " O16 O18", [HK, RL], want_x31=2,
             want_colour=("log3g10", "rwg"), enc="57", x29="keys:" + DEFK, x31=["fire_c3"]))

# ---- 2026-12-10 (LOCAL, FX2_Report/emu/loader_dsq): keysdsq = cardsel's trigger=keys baked in, no card. No X29 runs; trigger/gate/colour
# are baked (gate=57k, logc4, awg4), not read. C1 loads on a double-tap then a 2 s hold (the gesture is internal to X31; the shell sees the
# same FIRE c1). The downstream key_mode machinery is the cardsel trigger=keys path already covered above; these cover the baked branch.
R.append(run("keysdsq: no card, trigger=keys baked; C1 fires the 5.7K open gate", "keysdsq", "key actions: c1:on", "57", None,
             want_x29=False, want_x31=2, want_arms=[A0, A1],
             want_log=("baked in (no card)", "trigger=keys gate=57k log=logc4 gamut=awg4", "X31: c1 on -> " + G6D, "    kw 6100 FIRE c1"),
             enc="57", gam="awg4", x31=["c1"]))
R.append(run("keysdsq: no card -> X29 is never run, even when nothing fires", "keysdsq", "key actions: none", "stock", None,
             want_x29=False, want_x31=1, want_log=("baked in (no card)", "X31: STOP"), enc="stock", x31=["stop"]))
R.append(run("keysdsq: C1 on then C1 off -> gate applied, then its put-back (toggle)", "keysdsq", "key actions: c1:on c1:off", "stock", None,
             want_x29=False, want_x31=3, want_arms=[A0, A1, A0], want_log=("X31: c1 on -> " + G6D, "X31: c1 off -> " + G6X),
             enc="57", gam="awg4", x31=["c1", "c1"]))

# ---- 2026-12-11 (LOCAL, stability review): a failed key action, the card switch for keysdsq, and leftover helpers.
import time as _time
def _busy(text):
    return lambda t: (t / "tmp/fx2boot.busy").write_text(text + "\n")
GF = "C1 FAILED: GATE OFF"
R.append(run("stab: keysdsq C1, S16 refuses -> X23 K17 K6 L14 put back the four applied steps; gate empty, counter back", "keysdsq",
             "key actions: c1:failed", "stock", None, PB + " L13 K5 K16 X22 S16 X23 K17 K6 L14", [HK, GF], want_x31=2, want_gate=[],
             want_arms=[A0, A0], want_log=("X31: c1 on: stopped at S16 (refused); everything it applied is put back",),
             enc="57", gam="awg4", fail=["S16"], x31=["c1"]))
R.append(run("stab: keysdsq C1 fails at E16 once, the next C1 hold applies the gate", "keysdsq", "key actions: c1:failed c1:on", "57", None,
             PB + " L13 K5 K16 X22 S16 E16 S17 X23 K17 K6 L14 " + G6, [HK, GF, OG], want_x31=3, want_gate=["L13", "K5", "K16", "S16", "E16"],
             want_arms=[A0, A0, A1], enc="57", gam="awg4", fail=["E16@1"], x31=["c1", "c1"]))
R.append(run("stab: keysdsq C1 fails, then its put-back K6 refuses -> DO NOT RECORD, battery out; counter left at 1", "keysdsq",
             "its put-back stopped at K6", "stock", "1", PB + " L13 K5 K16 X22 S16 X23 K17 K6", [HK, DNR], want_x31=1,
             enc="57", gam="awg4", fail=["S16", "K6"], x31=["c1"]))
R.append(run("stab: keysdsq C1, K16 reports UNDO INCOMPLETE -> nothing more is written, DO NOT RECORD", "keysdsq", "(UNDO INCOMPLETE): do not record",
             "stock", "1", PB + " L13 K5 K16", [HK, DNR], want_x31=1, enc="57", fail=["K16:undo"], x31=["c1"]))
R.append(run("stab: keysdsq C1, K16's result cut short (it wrote) -> its own put-back K17 first, then K6 L14", "keysdsq", "key actions: c1:failed",
             "stock", None, PB + " L13 K5 K16 K17 K6 L14", [HK, GF], want_x31=2, want_gate=[], enc="57", fail=["K16:cut"], x31=["c1"]))
R.append(run("stab: Rule B count 2 at power-on, C1 fails cleanly -> counter back to 2, not 3", "keysdsq", "key actions: c1:failed", "stock", "2",
             PB + " L13 K5 K16 K6 L14", [HK, GF], want_x31=2, want_gate=[], enc="57", attempt=2, fail=["K16"], x31=["c1"]))
R.append(run("stab: keysdsq C2, C16 refuses -> R17 undoes R16, colour_back; C2 FAILED: LOOK OFF", "keysdsq", "key actions: c2:failed", "stock", None,
             PB + " R16 C16 R17 R17 C17", [HK, "C2 FAILED: LOOK OFF"], want_x31=2, want_colour=("stock", "stock"), enc="57", gam="awg4",
             fail=["C16"], x31=["c2"]))
R.append(run("stab: keysdsq gate on, then C2 fails -> the gate stays on (encoder 57, gate intact)", "keysdsq", "key actions: c1:on c2:failed", "57", None,
             PB + " " + G6 + " R16 C16 R17 R17 C17", [HK, OG, "C2 FAILED: LOOK OFF"], want_x31=3, want_gate=["L13", "K5", "K16", "S16", "E16"],
             want_colour=("stock", "stock"), enc="57", gam="awg4", fail=["C16"], x31=["c1", "c2"]))
R.append(run("stab: keysdsq with the card out -> the switch is off: X23 X25 R17 C17 put back (was: nothing done)", "keysdsq",
             "the encoder side is stock (X23 and X25); the colour is stock (R17 C17)", "stock", None, PB, want_x31=0,
             want_colour=("stock", "stock"), enc="57", gam="awg4", card=False))
R.append(run("stab: a busy mark of power-on 6 (frozen by the switch) -> this power-on's helper goes on", "keysdsq", "key actions: none", "stock", None, PB,
             [HK], want_x31=1, want_log=("the busy mark is power-on 6's (frozen by the switch)",), enc="57",
             pre=_busy("%d 6" % int(_time.time())), x31=["stop"]))
R.append(run("stab: a fresh busy mark of this power-on -> another helper is at work, nothing done", "keysdsq", "nothing is done", "57", None, "",
             want_x31=0, want_busy_left=True, enc="57", pre=_busy("%d 7" % int(_time.time()))))
R.append(run("stab: a fresh busy mark in the old format (time only) -> another helper is at work, nothing done", "keysdsq", "nothing is done", "57", None, "",
             want_x31=0, want_busy_left=True, enc="57", pre=_busy("%d" % int(_time.time()))))
R.append(run("stab: a helper whose run mark is gone (resumed after a newer power-on) runs no step", "keysdsq",
             "X23 not run: a newer power-on's helper has started", "57", None, "", want_x31=0, want_busy_left=True, enc="57", mark=False))

R.append(run("play57: stock to playback-only", "play57", "every step done", "57", None,
             "X36 X22 X32 X33", ["5.7K PLAYBACK READY"], want_play=(True, True)))
R.append(run("play57: already applied", "play57", "every step done", "57", None,
             "X36 X22 X32 X33", ["5.7K PLAYBACK READY"], enc="57", pl19=True, pl29=True, want_play=(True, True)))
R.append(run("play57: MOVIE at startup refuses before writing", "play57", "playback apply stopped", "stock", "1",
             "X36", ["DO NOT RECORD"], mode="movie", want_play=(False, False)))
R.append(run("play57: PL19 fails, K19 goes back", "play57", "playback apply stopped", "stock", "1",
             "X36 X22 X32 X35 X23", ["DO NOT RECORD"], fail=["X32"], want_play=(False, False)))
R.append(run("play57: PL29 fails, reverse put-back", "play57", "playback apply stopped", "stock", "1",
             "X36 X22 X32 X33 X34 X35 X23", ["DO NOT RECORD"], fail=["X33"], want_play=(False, False)))
R.append(run("play57: card out demands battery removal", "play57", "remove the battery for 10 s", "57", None,
             "", ["DO NOT RECORD"], card=False, enc="57", pl19=True, pl29=True, want_play=(True, True)))

R.append(run("playkeys: boots stock", "playkeys", "key actions: none", "stock", None,
             want_play=(False, False), want_gate=[], want_msg=["START READY"], want_x31=1, want_arms=["arm 1 on - run 7 S"], x31=["stop"]))
R.append(run("playkeys: reboot clears a retained ARRI look", "playkeys", "key actions: none", "stock", None,
             want_play=(False, False), want_colour=("stock", "stock"), want_x31=1,
             lc4="logc4", gam="awg4", x31=["stop"]))
R.append(run("playkeys: reboot clears a retained RED look", "playkeys", "key actions: none", "stock", None,
             want_play=(False, False), want_colour=("stock", "stock"), want_x31=1,
             lc4="log3g10", gam="rwg", x31=["stop"]))
R.append(run("playkeys: C1 arms recording", "playkeys", "key actions: c1:on", "57", None,
             want_play=(False, False), want_gate=["L13", "K5", "K16", "S16", "E16", "V16"], want_x31=2,
             want_arms=["arm 1 on - run 7 S", "arm 123 on 1 run 7 S"], x31=["c1"]))
R.append(run("playkeys: C1 twice restores stock", "playkeys", "key actions: c1:on c1:off", "stock", None,
             want_play=(False, False), want_gate=[], want_x31=3,
             want_arms=["arm 1 on - run 7 S", "arm 123 on 1 run 7 S", "arm 1 on - run 7 S"], x31=["c1", "c1"]))
R.append(run("playkeys: C2 ignored with gate off", "playkeys", "key actions: none", "stock", None,
             want_play=(False, False), want_colour=("stock", "stock"), want_x31=1,
             want_log=("FIRE c2 for a key that is not armed",), x31=["c2"]))
R.append(run("playkeys: recording look is put back on gate off", "playkeys", "key actions: c1:on c2:on c1:off", "stock", None,
             want_play=(False, False), want_gate=[], want_colour=("stock", "stock"), want_x31=4, want_msg=["START READY","GATE ON","ARRI ON","GATE OFF"], x31=["c1", "c2", "c1"]))
R.append(run("playkeys: RED look is put back on gate off", "playkeys", "key actions: c1:on c3:on c1:off", "stock", None,
             want_play=(False, False), want_gate=[], want_colour=("stock", "stock"), want_x31=4, want_msg=["START READY","GATE ON","RED ON","GATE OFF"], x31=["c1", "c3", "c1"]))
R.append(run("playkeys: playback put-back refusal stops C1", "playkeys", "do not record", "reader", "1",
             want_play=(True, True), want_x31=2, fail=["X34"], x31=["play","back"]))
R.append(run("playkeys: recording gate failure restores stock", "playkeys", "key actions: c1:failed", "stock", None,
             want_play=(False, False), want_gate=[], want_x31=2, fail=["S16"], x31=["c1"]))
R.append(run("playkeys: playback restore refusal stops after gate put-back", "playkeys", "do not record", "stock", "1",
             want_play=(False, False), want_gate=[], want_x31=2, fail=["X32"], x31=["c1","play"]))

for keys, colour in [([],("stock","stock")), (["c1"],("stock","stock")), (["c1","c2"],("logc4","awg4")), (["c1","c2","c3"],("log3g10","rwg"))]:
    R.append(run("v4 round trip "+str(keys),"playkeys","key actions:", "57" if keys else "stock",None,
        want_play=(False,False),want_gate=["L13","K5","K16","S16","E16","V16"] if keys else [],want_colour=colour,
        want_msg=["START READY"] + [{"c1":"GATE ON","c2":"ARRI ON","c3":"RED ON"}[k] for k in keys] +
                 ["PLAYBACK READY", "5.7K READY" if keys else "STOCK READY"],
        want_x31=len(keys)+3,x31=keys+["play","back"],want_log=("v4 play ready","v4 back ready")))
# In addition to the final state, check exactly which steps ran. A full K19
# in the browser would otherwise also appear to restore successfully.
startup = "X36 V17 O17 O19 R17 C17 X23"
entry = "X39 X37 X32 X33 X39"
leave = "X36 X34 X35 X38 X36"
R.append(run("v4 reader is isolated and can run twice", "playkeys", "key actions: none", "stock", None,
             " ".join([startup,entry,leave,entry,leave]), want_play=(False,False), want_x31=5, x31=["play","back"]*2))
for m in ("movie", "sq", "unknown"):
    R.append(run("v4 unsafe startup "+m, "playkeys", "do not record", "stock", "1", "X36",
                 want_colour=("logc4","awg4"), lc4="logc4",gam="awg4", mode=m, want_x31=0))
for bad,trace,enc,words in [
    ("X39", "X39", "stock", (False,False)),
    ("X37", "X39 X37 X38", "stock", (False,False)),
    ("X32", "X39 X37 X32 X35 X38", "stock", (False,False)),
    ("X33", "X39 X37 X32 X33 X34 X35 X38", "stock", (False,False)),
    ("X39@2", entry, "reader", (True,True)),
    ("X36@2", entry+" X36", "reader", (True,True)),
    ("X34", entry+" X36 X34", "reader", (True,True)),
    ("X35", entry+" X36 X34 X35", "reader", (True,False)),
    ("X38", entry+" X36 X34 X35 X38", "reader", (False,False)),
    ("X36@3", entry+" "+leave, "stock", (False,False)),
    ("X37:undo", "X39 X37", "stock", (False,False)),
]:
    R.append(run("v4 refuses at "+bad, "playkeys", "do not record", enc, "1", startup+" "+trace,
                 want_play=words, want_gate=[], x31=["play","back","c1"], fail=[bad]))
def _transient_app_fork(t):
    p=t / "bin/pidof"
    p.write_text("#!/bin/sh\nn=0; [ -f \""+str(t)+"/pid-count\" ] && read n < \""+str(t)+"/pid-count\"\nn=$((n + 1)); echo $n > \""+str(t)+"/pid-count\"\nif [ $n -le 2 ]; then echo '345 346'; else echo 345; fi\n")
    p.chmod(0o755)
R.append(run("playkeys: transient application fork waits before applying", "playkeys", "key actions: none", "stock", None,
             want_play=(False, False), want_x31=1, pre=_transient_app_fork, x31=["stop"]))

# Exercise USB trials with the literal W30 argument, and verify that the
# installed tree (or its absence) is unchanged for both success and refusal.
def trial(case):
    with tempfile.TemporaryDirectory(prefix="fx2playram_") as tmp:
        t=Path(tmp)
        seq=["c1","c2","c3","play","back","c1","stop"]
        d=make(t, "playkeys", x31=seq, mark=False, fail=["X32"] if case=="apply failure" else [])
        ram=t/"tmp/fx2boot"
        d.rename(ram)
        if case!="installed hook": (t/"etc/ld.so.preload").unlink()
        if case=="installed directory": d.mkdir()
        if case!="missing claim": (t/"tmp/fx2boot.g0").touch()
        if case=="active mark": (t/"tmp/fx2boot.g7").touch()
        if case=="busy": (t/"tmp/fx2boot.busy").write_text("1 3")
        if case=="armed": (t/"tmp/fx2boot_X31.arm").write_text("arm 1 on - run 3 S")
        if case=="old attempt": (ram/"attempt").write_text("3")
        def snapshot():
            return {p.relative_to(t): (p.read_bytes() if p.is_file() else None) for p in (t/"etc").rglob("*")}
        before=snapshot()
        cmd=["dash", str(t/"fx2boot.sh"), str(ram), "usb", "fx2boot_playkeys_v4h", "now"]
        result=subprocess.run(cmd,capture_output=True,text=True,timeout=60)
        st=json.loads((t/"state.json").read_text())
        log=(t/"tmp/fx2boot.log").read_text()
        ok=not result.stderr.strip() and snapshot()==before
        if case=="success":
            ok &= (not result.returncode and "v4 play ready, capture keys 13" in log and "v4 back ready, capture keys 13" in log
                   and "arm 123 on 13 run 0 P" in st["arms"] and not (ram/"attempt").exists()
                   and st["enc"]=="stock" and not st.get("gate") and not st["pl19"] and not st["pl29"])
        elif case=="apply failure":
            ok &= (result.returncode!=0 and (ram/"attempt").read_text().strip()=="1" and "do not record" in log
                   and st["enc"]=="stock" and not st.get("gate") and not st["pl19"] and not st["pl29"])
        else:
            ok &= (result.returncode!=0 and not st["ran"] and "END:" in log)
        print(("PASS" if ok else "FAIL"),"playkeys RAM trial",case)
        if not ok: print(result.returncode,result.stderr[-500:],log[-1200:])
        return ok
for trial_case in ("success","apply failure","missing claim","active mark","busy","armed","old attempt","installed directory","installed hook"):
    R.append(trial(trial_case))
print("ALL PASS (%d)" % len(R) if all(R) else "%d FAILED" % R.count(False))
sys.exit(0 if all(R) else 1)
