r"""Levels 36 (check), 37 (apply) and 38 (put back) built from the unchanged helper/readcheck.c for a menu design of the A7C II menu branch,
run in Unicorn on a model of the FX2's im.elf (2026-11-29, dsqmenu_fx2_v1, modding/FX2_PORT_DSQMENU.md). Offline; no camera.

The port of helper/emu_pb.py (which it imports, unchanged, for the generic parts: the memory model, the pread64 / pwrite64 / mmap model of
/proc/self/mem and /proc/self/maps, the run of the real library through emu_built.Run, and expected(): what readcheck.c's pb_level writes
for a given memory). What is the FX2's here:
  layout   appFw.so 1.01 at 0x7f50220000 as an FX2 tester's /proc/self/maps showed it (2026-11-25): r-xp from file offset 0, a ---p gap, RELRO
           r--p from file offset 0x4f5b000 (the rows and the leaf), rw-p from 0x5b80000, .bss anonymous; pages from the update's own file with
           every RELATIVE relocation applied
  trees    the option->group map 0x7cb77b0 (5433 keys) and the event->menu-id multimap 0x7cb7870 (580 pairs) built from Sony's own start-up arrays
  labels   in the data segment (kind 2 entries of pb_ds): the levels write a slot that holds the file's id with those same bytes at apply, put
           a runtime id back to the file's at put back
Each case compares the whole result file with expected() and the model's memory afterwards with what it must hold.

  C:\Python313\python.exe -B -P camera_tests\CT6_memory_read_check\helper_pp\emu_pb_pp.py dsqmenu_fx2_v1
      (the libraries ..\helper_fx2\libJit_fx2_U36.so, U37.so, U38.so); writes evidence/fx2/dsqmenu_fx2_v1_helper_emu.json
"""
import bisect
import copy
import json
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
MAP = HERE.parents[2]
sys.path.insert(0, str(HERE.parent / "helper"))
sys.path.insert(0, str(MAP / "build"))
import emu_pb as EP  # noqa: E402
import locate_file  # noqa: E402
import build_dsqmenu_pp as BP  # noqa: E402

E = EP.E
PAGE = 0x1000
APP_BASE = 0x7F50220000                       # an FX2 tester's /proc/self/maps, 2026-11-25 (evidence/fx2/tester_2026-11-25)
NODES = 0x00600000
x = EP.x
STOCK, TARGET, OTHER = EP.STOCK, EP.TARGET, EP.OTHER
LIBS = {"dsqmenu_fx2_v1": ("fx2_101", HERE.parent / "helper_fx2" / "libJit_fx2_U%d.so")}
_APP = {}


def app_parts(build):
    if build not in _APP:
        lib = locate_file.locate(build, "appFw.so").read_bytes()
        phoff, phentsize, phnum = struct.unpack_from("<Q", lib, 0x20)[0], *struct.unpack_from("<HH", lib, 0x36)
        ph = [struct.unpack_from("<IIQQQQQQ", lib, phoff + k * phentsize) for k in range(phnum)]
        loads = [p for p in ph if p[0] == 1]
        relro = next(p for p in ph if p[0] == 0x6474E552)
        dyn = next(p for p in ph if p[0] == 2)
        dt = {}
        for k in range(dyn[5] // 16):
            tag, val = struct.unpack_from("<qQ", lib, dyn[2] + 16 * k)
            if tag == 0:
                break
            dt.setdefault(tag, val)
        rel = sorted((o, a) for o, i, a in struct.iter_unpack("<QQq", lib[dt[7]:dt[7] + dt[8]]) if i == 0x403)
        _APP[build] = dict(lib=lib, seg0=loads[0], seg1=loads[1], relro=relro, rel_off=[o for o, _ in rel], rel=rel)
    return _APP[build]


def app_model(mem, build, base=APP_BASE):
    A = app_parts(build)
    lib, seg0, seg1, ro, rel = A["lib"], A["seg0"], A["seg1"], A["rel_off"], A["rel"]
    up = lambda v: (v + 0xFFF) & ~0xFFF
    end0 = up(seg0[5])
    v1, f1, fsz, msz = seg1[3], seg1[2], seg1[5], seg1[6]
    file_end, mem_end = v1 + fsz, up(v1 + msz)
    relro_end = up(A["relro"][3] + A["relro"][5])
    rw_end = up(file_end)
    assert (end0, v1 & ~0xFFF, relro_end, rw_end) == (0x4F5B000, 0x4F6B000, 0x5B90000, 0x645C000), "not the layout the FX2 tester's maps showed"

    def src(p):
        va = p - base
        if va < end0:
            return lib[va:va + PAGE].ljust(PAGE, b"\0")
        b = bytearray(lib[va - (v1 - f1):va - (v1 - f1) + PAGE].ljust(PAGE, b"\0"))
        if va + PAGE > file_end:
            cut = max(0, file_end - va)
            b[cut:] = bytes(PAGE - cut)
        k = bisect.bisect_left(ro, va)
        while k < len(ro) and ro[k] < va + PAGE:
            o, add = rel[k]
            if o + 8 <= va + PAGE:
                b[o - va:o - va + 8] = struct.pack("<Q", base + add)
            k += 1
        return bytes(b)
    path = "/usr/lib/appFw.so"
    mem.add(base, base + end0, "r-xp", 0, path, src, 14410)
    mem.add(base + end0, base + (v1 & ~0xFFF), "---p", end0, path, None, 14410)
    mem.add(base + (v1 & ~0xFFF), base + relro_end, "r--p", f1 & ~0xFFF, path, src, 14410)
    mem.add(base + relro_end, base + rw_end, "rw-p", relro_end - (v1 - f1), path, src, 14410)
    mem.add(base + rw_end, base + mem_end, "rw-p", 0, "", src)


def tree_model(mem, build, container, drop=(), values=None, base=APP_BASE):
    """A balanced std::map / multimap at the container from Sony's own start-up array (equal keys kept in order)."""
    T = BP.BUILDS[build]
    arr, n = {T["group_container"]: (T["group_array"], T["options"]), T["event_container"]: (T["event_array"], T["event_pairs"])}[container]
    area = NODES + (0 if container == T["group_container"] else 0x80000)
    app = app_parts(build)["lib"]
    pairs = sorted((struct.unpack_from("<ii", app, arr + 8 * k) for k in range(n)), key=lambda kv: kv[0])
    pairs = [(k, (values or {}).get(k, v)) for k, v in pairs if k not in drop]
    keys = [k for k, _ in pairs]
    vals = [v for _, v in pairs]
    addr = {i: area + 0x30 * i for i in range(len(keys))}

    def put(a, data):
        for i, b in enumerate(data):
            mem.page((a + i) & ~0xFFF)[(a + i) & 0xFFF] = b
    hdr = base + container + 8

    def build_(lo, hi, parent):
        if lo >= hi:
            return 0
        mid = (lo + hi) // 2
        nd = addr[mid]
        left, right = build_(lo, mid, nd), build_(mid + 1, hi, nd)
        put(nd, struct.pack("<IIQQQii", 1, 0, parent, left, right, keys[mid], vals[mid]))
        return nd
    root = build_(0, len(keys), hdr)
    put(hdr, struct.pack("<IIQQQQ", 0, 0, root, addr[0] if keys else hdr, addr[len(keys) - 1] if keys else hdr, len(keys)))


_CAMERA = {}


def camera(build, app=True, tree=True, group_drop=(), group_values=None, event_values=None):
    T = BP.BUILDS[build]
    key = (build, app, tree, tuple(group_drop), tuple(sorted((group_values or {}).items())), tuple(sorted((event_values or {}).items())))
    if key not in _CAMERA:
        mem = EP.Mem()
        mem.add(0x00400000, 0x00409000, "r-xp", 0, "/usr/bin/im.elf", None, 79884)
        mem.add(0x00418000, 0x00419000, "r--p", 0x8000, "/usr/bin/im.elf", None, 79884)
        mem.add(0x00419000, 0x0041A000, "rw-p", 0x9000, "/usr/bin/im.elf", None, 79884)
        mem.add(0x0041A000, 0x01675000, "rw-p", 0, "[heap]")
        if app:
            app_model(mem, build)
            if tree:
                tree_model(mem, build, T["group_container"], drop=group_drop, values=group_values)
                tree_model(mem, build, T["event_container"], values=event_values)
        mem.add(0x7F819A0000, 0x7F81BFB000, "r-xp", 0, "/usr/lib/libObj.so", None, 34866)
        mem.add(0x7F83A90000, 0x7F83AF0000, "r-xp", 0, "/usr/lib/libsencore.so", None, 84001)
        mem.add(0x7FC4CC5000, 0x7FC4CE6000, "rw-p", 0, "[stack]")
        _CAMERA[key] = mem
    return copy.deepcopy(_CAMERA[key])


def header(design):
    keep = EP.HERE
    EP.HERE = HERE
    try:
        return EP.header(design)
    finally:
        EP.HERE = keep


def main(design=None):
    design = design or (sys.argv[1] if len(sys.argv) > 1 else "dsqmenu_fx2_v1")
    build, pat = LIBS[design]
    T = BP.BUILDS[build]
    libs = {L: Path(str(pat) % L).read_bytes() for L in (36, 37, 38)}
    H = header(design)
    D = json.loads((MAP / "modding" / "designs" / (design + ".json")).read_text(encoding="utf8"))
    results = []
    fail = []

    def ok(cond, text):
        print(("PASS  " if cond else "FAIL  ") + text)
        results.append({"check": text, "ok": bool(cond)})
        if not cond:
            fail.append(text)
    files = E.tree()
    files["/proc/self/mem"] = b""
    dirs = {"/tmp_wbshd", "/sys/module/liro/parameters", "/proc/driver/pcie"}
    lo = APP_BASE
    labels = [e for e in H["ds"] if e["kind"] == 2]
    sites1 = [e for e in H["s0"] + H["ds"] if e["kind"] == 1]

    def run(level, mem, fl=None, faults=None):
        fl = fl if fl is not None else files
        m_run, m_want = copy.deepcopy(mem), copy.deepcopy(mem)
        for mm in (m_run, m_want):
            for k, v in (faults or {}).items():
                setattr(mm, k, copy.deepcopy(v))
        r = EP.PbRun(libs[level], level, fl, dirs, m_run).go()
        f2 = dict(fl)
        f2["/proc/self/maps"] = mem.maps_text()
        want, m_after = EP.expected(level, m_want, H, f2)
        return r, r.writes.get(E.RESULT, b""), want, m_after

    def case(label, level, mem, fl=None, faults=None, extra=None):
        r, got, want, m_after = run(level, mem, fl, faults)
        same = got == want
        if not same:
            g, w = got.decode("latin-1").splitlines(), want.decode("latin-1").splitlines()
            k = next((i for i in range(min(len(g), len(w))) if g[i] != w[i]), min(len(g), len(w)))
            print("      first difference at line %d:\n        got  %r\n        want %r" % (k, g[k] if k < len(g) else None, w[k] if k < len(w) else None))
        ok(r.bad is None and same and EP.mem_equal(r.mem, m_after) and not r.fds and list(r.writes) == [E.RESULT]
           and (extra(r, got) if extra else True), "%s: level %d%s" % (label, level, "" if r.bad is None else " (%s)" % r.bad))
        return r, got

    def sites_hold(mem, which, labels_="stock"):
        lab = lambda e, b: b == e["stock"] if labels_ == "stock" else b[3] == 1
        ok_ = all(lab(e, mem.read(lo + e["off"], e["len"])) if e["kind"] == 2 else mem.read(lo + e["off"], e["len"]) == (e[which] if e["kind"] else e["stock"])
                  for e in H["s0"] + H["ds"])
        vals = [struct.unpack("<Q", mem.read(lo + p["va"], 8))[0] for p in H["ptr"]]
        if which == "stock":
            ok_ &= vals == [lo + p["old"] for p in H["ptr"]]
        else:
            b = vals[0] - H["ptr"][0]["new"]
            ok_ &= vals == [b + p["new"] for p in H["ptr"]] and b & 0xFFF == 0
            img = mem.read(b, len(H["block"]))
            ok_ &= img[:8] == H["block"][:8] and img[24:] == H["block"][24:] and struct.unpack_from("<Q", img, 8)[0] == lo
            dp = struct.unpack_from("<Q", img, 16)[0]
            rg = mem.region(b)
            ok_ &= rg is not None and rg[2] == "r-xp" and rg[5] == "" and mem.region(dp)[2] == "rw-p" and mem.read(dp, 16) == bytes(16)
        for t in H["trees"]:
            nd = EP.node_of(mem, t["va"], t["key"], base=lo)
            ok_ &= bool(nd) and mem.read(nd + 0x24, 4) == struct.pack("<i", t["old"] if which == "stock" else t["new"])
        return ok_

    def with_runtime_labels(mem, rt=0x1000042):
        m = copy.deepcopy(mem)
        for e in labels:
            m.write(lo + e["off"], struct.pack("<I", rt))
        return m
    stock = camera(build)
    print("model: appFw.so at %#x; %d first-segment entries, %d data entries (%d label slots), %d pointers, %d tree values, block %d bytes"
          % (lo, len(H["s0"]), len(H["ds"]), len(labels), len(H["ptr"]), len(H["trees"]), len(H["block"])))
    ok(sites_hold(stock, "stock"), "the model's stock memory holds every site's stock bytes (pointers = load base + their targets, tree values %s)"
       % [t["old"] for t in H["trees"]])
    ok(all(lo + e["off"] >= lo + 0x4F6B000 and stock.region(lo + e["off"])[2] == "r--p" for e in H["ds"]),
       "every data entry (rows, label slots, leaf) is in the RELRO mapping r--p")

    # 1. a stock camera
    case("stock camera, check: READY, nothing written", 36, stock,
         extra=lambda r, g: b"verdict: READY" in g and not r.pwrites_pb and not r.mmaps and r.pm_opens == [0])
    r, got = case("stock camera, apply: DONE", 37, stock, extra=lambda r, g: b"DONE: every site holds the target bytes (apply)" in g
                  and sites_hold(r.mem, "changed") and len(r.mmaps) == 2 and r.pm_opens == [2])
    applied = r.mem
    order = [w[0] for w in r.pwrites_pb]
    blk_at = struct.unpack("<Q", r.mem.read(lo + H["ptr"][0]["va"], 8))[0] - H["ptr"][0]["new"]
    tnodes = [EP.node_of(stock, t["va"], t["key"], base=lo) + 0x24 for t in H["trees"]]
    want_order = ([lo + e["off"] for e in H["s0"] if e["kind"] == 1] + tnodes + [blk_at, blk_at + 8] + [lo + p["va"] for p in H["ptr"]]
                  + [lo + e["off"] for e in H["ds"] if e["kind"]])
    ok(order == want_order, "apply writes in the design's order: the custom-key sites (its count last), the tree values, the block (image, then its "
                            "two words), the pointers in table order, the data segment (row sites, the label slots with the file's own bytes, the "
                            "leaf's events, key screen and count last)")
    ok(all(d == e["stock"] for (a, d), e in zip([w for w in r.pwrites_pb if w[0] in [lo + e["off"] for e in labels]], labels)),
       "the %d label-slot writes of the apply write the file's ids (no change)" % len(labels))
    ok(all(r.mem.read(a, 4) == struct.pack("<i", t["new"]) for a, t in zip(tnodes, H["trees"])),
       "each tree write went to the value of the node of its key: %s" % [t["key"] for t in H["trees"]])
    case("applied, the block has not made its labels yet: check PARTLY APPLIED (the label slots still the file's ids count as stock)", 36, applied,
         extra=lambda r, g: b"verdict: PARTLY APPLIED" in g and g.count(b" FILE ") == len(labels) and not r.pwrites_pb)
    case("applied, apply again before the labels: the label slots written with their own bytes again, DONE", 37, applied,
         extra=lambda r, g: b"DONE: every site holds the target bytes (apply)" in g and len(r.pwrites_pb) == len(labels) and not r.mmaps
         and sites_hold(r.mem, "changed"))
    rt = with_runtime_labels(applied)
    case("applied, the block made its labels: check APPLIED, the label slots RUNTIME", 36, rt,
         extra=lambda r, g: b"verdict: APPLIED" in g and g.count(b" RUNTIME 42000001") == len(labels))
    case("that state, apply: NOTHING TO DO", 37, rt, extra=lambda r, g: b"NOTHING TO DO" in g and not r.pwrites_pb and not r.mmaps)
    r, got = case("that state, put back: DONE, the label slots back to the file's ids", 38, rt,
                  extra=lambda r, g: b"DONE: every site holds the target bytes (put back)" in g and sites_hold(r.mem, "stock"))
    back = r.mem
    order = [w[0] for w in r.pwrites_pb]
    ok(order == [lo + e["off"] for e in H["ds"] if e["kind"]] + [lo + p["va"] for p in reversed(H["ptr"])] + tnodes[::-1]
       + [lo + e["off"] for e in reversed(H["s0"]) if e["kind"] == 1],
       "put back writes in the reverse order: the data segment (row sites, label slots, leaf), the pointers last to first, the tree values last "
       "to first, the custom-key sites last to first (its count first)")
    ok(any(rg[2] == "r-xp" and rg[5] == "" for rg in back.regions), "put back leaves the block mapped (nothing may still be running in it)")
    r, got = case("applied (labels not made), put back: DONE", 38, applied, extra=lambda r, g: sites_hold(r.mem, "stock")
                  and len(r.pwrites_pb) == len(sites1) + len(H["ptr"]) + len(H["trees"]))
    case("put back, check: READY again", 36, back, extra=lambda r, g: b"verdict: READY" in g)
    case("stock camera, put back: NOTHING TO DO", 38, stock, extra=lambda r, g: b"NOTHING TO DO" in g and not r.pwrites_pb)
    r, got = case("apply after a put back: a new block, the old one stays", 37, back,
                  extra=lambda r, g: b"block made at " in g and sites_hold(r.mem, "changed") and len([rg for rg in r.mem.regions if rg[2] == "r-xp" and rg[5] == ""]) == 2)
    case("that state, check: PARTLY APPLIED with the new block (labels the file's)", 36, r.mem, extra=lambda r, g: b"verdict: PARTLY APPLIED" in g)
    case("that state, put back: DONE", 38, r.mem, extra=lambda r, g: sites_hold(r.mem, "stock"))
    only = copy.deepcopy(stock)
    for e in labels:
        only.write(lo + e["off"], struct.pack("<I", 0x1000042))
    case("only the label slots hold runtime ids (an earlier run's): check PARTLY APPLIED", 36, only, extra=lambda r, g: b"verdict: PARTLY APPLIED" in g)
    case("that state, put back: the label slots go back", 38, only, extra=lambda r, g: sites_hold(r.mem, "stock") and len(r.pwrites_pb) == len(labels))

    # 2. partly applied (an apply interrupted after the custom-key sites)
    part = copy.deepcopy(stock)
    for e in H["s0"]:
        if e["kind"] == 1:
            part.write(lo + e["off"], e["changed"])
    case("custom-key sites only applied, check: PARTLY APPLIED", 36, part, extra=lambda r, g: b"PARTLY APPLIED" in g)
    case("custom-key sites only applied, apply: completes", 37, part, extra=lambda r, g: sites_hold(r.mem, "changed"))
    case("custom-key sites only applied, put back: back", 38, part, extra=lambda r, g: sites_hold(r.mem, "stock"))

    # 3. the camera is not as the design expects: nothing is written
    def refused(label, mem, text, fl=None):
        for L in (36, 37, 38):
            case("%s (%s)" % (label, EP.VERB[L]), L, mem, fl,
                 extra=lambda r, g: text in g and not r.pwrites_pb and not r.mmaps and (b"NOT READY" in g or b"refused" in g or b"nothing is written" in g))
    g0 = next(e for e in H["s0"] if not e["kind"] and e["off"])
    m = copy.deepcopy(stock)
    m.write(lo + g0["off"], bytes([g0["stock"][0] ^ 1]))
    refused("a first-segment guard differs (the custom-key table)", m, b" DIFFERS ")
    gd = next(e for e in H["ds"] if not e["kind"])
    m = copy.deepcopy(stock)
    m.write(lo + gd["off"], bytes([gd["stock"][0] ^ 1]))
    refused("a row's guard differs (its option number)", m, b" DIFFERS ")
    s = next(e for e in H["s0"] if e["kind"] == 1)
    m = copy.deepcopy(stock)
    m.write(lo + s["off"], bytes([s["stock"][0] ^ 0x40]))
    refused("a custom-key site holds other bytes", m, b" OTHER ")
    s = next(e for e in H["ds"] if e["kind"] == 1)
    m = copy.deepcopy(stock)
    m.write(lo + s["off"], bytes([s["stock"][0] ^ 0x40]))
    refused("a row site holds other bytes", m, b" OTHER ")
    m = with_runtime_labels(applied)
    m.write(lo + labels[0]["off"], struct.pack("<I", 0x2000005))
    refused("a label slot holds a Sony id that is not the file's", m, b" OTHER ")
    m = copy.deepcopy(stock)
    m.regions = [rg for rg in m.regions if not rg[5].endswith("/appFw.so")]
    refused("the file is not mapped", m, b"is not in this process's list of mappings")
    refused("no /proc/self/mem", stock, b"!! /proc/self/mem open failed -2; nothing is written", {k: v for k, v in files.items() if k != "/proc/self/mem"})
    m = copy.deepcopy(stock)
    for rg in m.regions:
        if rg[2] == "r--p" and rg[5].endswith("appFw.so"):
            rg[6] = False
    refused("the data segment's line is missing from the list of mappings", m, b"!! not in a readable mapping of appFw.so at its file offset")
    m = copy.deepcopy(stock)
    for rg in m.regions:
        if rg[2] == "r--p" and rg[5].endswith("appFw.so"):
            rg[3] += 0x1000
    refused("the data segment is mapped from another file offset", m, b"!! not in a readable mapping of appFw.so at its file offset")
    m = copy.deepcopy(stock)
    m.write(lo + H["ptr"][2]["va"], struct.pack("<Q", lo + 0x1234560))
    refused("a pointer holds another value (the setter)", m, b" OTHER\n")
    pc = next(p for p, d in zip(H["ptr"], D["pointers"]) if d["role"] == "condition")
    m = copy.deepcopy(stock)
    m.write(lo + pc["va"], struct.pack("<Q", lo + 0x1F31ABC))
    refused("a borrowed row's condition already points at another function", m, b" OTHER\n")
    m = copy.deepcopy(applied)
    b = struct.unpack("<Q", m.read(lo + H["ptr"][0]["va"], 8))[0] - H["ptr"][0]["new"]
    m.write(b + 0x100, bytes([m.read(b + 0x100, 1)[0] ^ 1]))
    refused("the pointers lead to a block that is not the design's (one byte differs)", m, b" OTHER\n")
    m = copy.deepcopy(applied)
    m.write(b + D["block"]["rows_off"] + 0x60, b"\x07")
    refused("the block's own row array differs (one value)", m, b" OTHER\n")
    m = camera(build, group_drop=[T["donors"][0]])
    refused("the group tree has no node of key %d" % T["donors"][0], m, b" !! not found\n")
    m = camera(build, group_values={T["donors"][0]: 999})
    refused("the node of key %d holds another value" % T["donors"][0], m, b" value 999 OTHER\n")
    m = camera(build, event_values={T["ev_on"]: 1033})
    refused("the event node %#x holds another menu id" % T["ev_on"], m, b" value 1033 OTHER\n")

    # 4. a write fails: everything this run touched is put back
    first = lo + sites1[0]["off"]
    case("the first write fails", 37, stock, faults={"pwrite_fail": {first: 1}}, extra=lambda r, g: b"NOT DONE" in g and sites_hold(r.mem, "stock") and not r.mmaps)
    last = lo + [e for e in H["ds"] if e["kind"] == 1][-1]["off"]
    case("the last write (the leaf's count) fails", 37, stock, faults={"pwrite_fail": {last: 1}},
         extra=lambda r, g: b"NOT DONE" in g and sites_hold(r.mem, "stock"))
    case("a write is reported done and changes nothing (the count)", 37, stock, faults={"pwrite_lost": {last}},
         extra=lambda r, g: b"NOT DONE" in g and sites_hold(r.mem, "stock"))
    case("a write fails and never landed: its undo needs no write", 37, stock, faults={"pwrite_fail": {last: 5}},
         extra=lambda r, g: b"NOT DONE" in g and b"UNDO INCOMPLETE" not in g and sites_hold(r.mem, "stock"))
    case("a label slot's write fails at apply: all undone", 37, stock, faults={"pwrite_fail": {lo + labels[3]["off"]: 1}},
         extra=lambda r, g: b"NOT DONE" in g and sites_hold(r.mem, "stock"))
    case("put back: the write fails and never landed", 38, applied, faults={"pwrite_fail": {last: 5}},
         extra=lambda r, g: b"NOT DONE" in g and b"UNDO INCOMPLETE" not in g and sites_hold(r.mem, "changed"))
    case("a write fails, and the undo of the one before it fails too", 37, stock, faults={"pwrite_fail": {lo + sites1[1]["off"]: 1}, "pwrite_fail_from": {first: 1}},
         extra=lambda r, g: b"UNDO INCOMPLETE" in g and b"!! undo seg0 site " in g)
    case("the third pointer write fails", 37, stock, faults={"pwrite_fail": {lo + H["ptr"][2]["va"]: 1}},
         extra=lambda r, g: b"NOT DONE" in g and sites_hold(r.mem, "stock"))
    case("the last pointer (an inhibit function) write fails", 37, stock, faults={"pwrite_fail": {lo + H["ptr"][-1]["va"]: 1}},
         extra=lambda r, g: b"NOT DONE" in g and sites_hold(r.mem, "stock"))
    case("the block's code mapping is refused", 37, stock, faults={"mmap_fail": {1}},
         extra=lambda r, g: b"could not be made (no mapping)" in g and b"NOT DONE" in g and sites_hold(r.mem, "stock")
         and not [rg for rg in r.mem.regions if not rg[5] and rg[0] >= EP.ANON0])
    case("the block's data page is refused", 37, stock, faults={"mmap_fail": {2}},
         extra=lambda r, g: b"could not be made (no mapping)" in g and sites_hold(r.mem, "stock") and not [rg for rg in r.mem.regions if not rg[5] and rg[0] >= EP.ANON0])
    case("put back: the second pointer write fails", 38, applied, faults={"pwrite_fail": {lo + H["ptr"][3]["va"]: 1}},
         extra=lambda r, g: b"NOT DONE" in g and sites_hold(r.mem, "changed"))
    rtm = with_runtime_labels(applied)
    case("put back: the last label slot's write fails and keeps failing: UNDO INCOMPLETE (its undo writes the data entry's changed bytes, the "
         "file's id, and that write fails too; the A7 IV's first-segment slots undo to what they held); every other site back to the design's, "
         "that slot keeps its runtime id, the label slots before it hold the file's ids", 38, rtm, faults={"pwrite_fail": {lo + labels[-1]["off"]: 5}},
         extra=lambda r, g: b"UNDO INCOMPLETE" in g and b"!! undo data site " in g
         and all(r.mem.read(lo + e["off"], e["len"]) == (e["changed"] if e["kind"] == 1 else e["stock"]) for e in H["s0"] + H["ds"] if e not in labels)
         and all(r.mem.read(lo + e["off"], 4) == e["stock"] for e in labels[:-1]) and r.mem.read(lo + labels[-1]["off"], 4) == struct.pack("<I", 0x1000042)
         and sites_hold(r.mem, "changed", labels_="stock") is False)
    case("put back: a pointer write fails after the label slots went back: the undo writes the label slots' changed bytes (the file's ids)", 38, rtm,
         faults={"pwrite_fail": {lo + H["ptr"][-1]["va"]: 1}},
         extra=lambda r, g: b"NOT DONE" in g and b"UNDO INCOMPLETE" not in g and all(r.mem.read(lo + e["off"], 4) == e["stock"] for e in labels))

    # 5. the run itself
    r = EP.PbRun(libs[37], 37, {**files, E.RESULT: b"keep"}, dirs, copy.deepcopy(stock)).go()
    ok(not r.writes and len(r.calls) == 1 and not r.pwrites_pb and not r.mmaps, "with a result already present it opens nothing else and writes nothing")
    r = EP.PbRun(libs[37], 37, files, dirs - {"/tmp_wbshd"}, copy.deepcopy(stock)).go()
    ok(not r.writes and len(r.calls) == 1 and not r.pwrites_pb, "without the RAM disk folder it does nothing")
    out = MAP / ("evidence/fx2/%s_helper_emu.json" % design)
    out.write_text(json.dumps({"generated_by": "camera_tests/CT6_memory_read_check/helper_pp/emu_pb_pp.py", "design": design,
                               "libraries": {L: {"sha256": __import__("hashlib").sha256(libs[L]).hexdigest(), "bytes": len(libs[L])} for L in libs},
                               "appfw_base": hex(lo), "checks": results}, indent=1) + "\n", encoding="utf8", newline="\n")
    if fail:
        raise SystemExit("%d check(s) failed" % len(fail))
    print("all %d checks passed" % len(results))


if __name__ == "__main__":
    main()
