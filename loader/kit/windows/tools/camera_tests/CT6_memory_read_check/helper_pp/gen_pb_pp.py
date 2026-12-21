r"""Write expected_pb_<design>.h for CT6 levels 36 (check), 37 (apply) and 38 (put back) of helper/readcheck.c (unchanged, built with -DPB_H)
for a menu design of the A7C II menu branch (build/build_dsqmenu_pp.py; first: dsqmenu_fx2_v1, FX2 1.01). The A7 IV's generator
(helper/gen_expected.py --pb) is that body's: its rows are 0x80 bytes in appFw's first segment. On this branch:
  seg0   the file's first 16 bytes (guard); the custom-key table's sites (first segment, VA = file offset), with the table's tab count and the
         Display Option group's header as guards; the count last
  data   the rows (0xb8 bytes, RELRO): a guard per row (+0x00..+0x08, its option number twice), its sites (text / help ids, value + setting);
         the label slots (kind 2: the file's text id or a runtime id the block writes; their "changed" bytes are the file's, so the one write
         level 37 makes to a slot still holding the file's id writes those same bytes); the leaf's guards (+0x00..+0x10, +0x60..+0x70) and its
         sites, the count last. VA = file offset + the segment's delta (0x10000, asserted from the program headers)
  ptr    the leaf's rows and callbacks, the borrowed rows' conditions, the nine inhibit functions: R_AARCH64_RELATIVE slots, stock = load base
         + their addend
  tree   the option->group and event->menu-id maps, each value checked against the start-up array the map is built from
  block  the design's code block
No site or guard byte is the target of a relocation (.rela.dyn and .rela.plt checked); no two entries overlap.

  C:\Python313\python.exe -B -P camera_tests\CT6_memory_read_check\helper_pp\gen_pb_pp.py dsqmenu_fx2_v1
"""
import hashlib
import json
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
MAP = HERE.parents[2]
sys.path.insert(0, str(MAP / "build"))
import locate_file  # noqa: E402
import build_dsqmenu_pp as BP  # noqa: E402  (the build table)

GENERATORS = {"build/build_dsqmenu_pp.py"}


def main(name):
    design = json.loads((MAP / ("modding/designs/%s.json" % name)).read_text(encoding="utf8"))
    assert design["design"] == name and design["generated_by"] in GENERATORS and design["library"] == "appFw.so"
    build = design["build"]
    BT = BP.BUILDS[build]
    assert BT["design"] == name
    lib = locate_file.locate(build, "appFw.so").read_bytes()
    assert design["artifact_sha256"]["appFw.so"] == hashlib.sha256(lib).hexdigest(), "the design was made from another appFw.so"
    phoff, phentsize, phnum = struct.unpack_from("<Q", lib, 0x20)[0], *struct.unpack_from("<HH", lib, 0x36)
    ph = [struct.unpack_from("<IIQQQQQQ", lib, phoff + k * phentsize) for k in range(phnum)]
    loads = [p for p in ph if p[0] == 1]
    seg0, seg1 = loads
    assert seg0[2] == 0 and seg0[3] == 0 and len(loads) == 2
    delta = seg1[3] - seg1[2]
    assert delta == int(design["rw_delta"], 16) == 0x10000
    relro = next(p for p in ph if p[0] == 0x6474E552)                   # PT_GNU_RELRO: the rows and the leaf must be in it
    dyn = next(p for p in ph if p[0] == 2)
    dt = {}
    for k in range(dyn[5] // 16):
        tag, val = struct.unpack_from("<qQ", lib, dyn[2] + 16 * k)
        if tag == 0:
            break
        dt.setdefault(tag, val)
    relocated, relative = set(), {}
    for k in range(dt[8] // 24):
        r_off, r_info, r_add = struct.unpack_from("<QQq", lib, dt[7] + 24 * k)
        relocated.update(range(r_off, r_off + 8))
        if r_info == 0x403:
            relative[r_off] = r_add
    if 0x17 in dt:
        for k in range(dt[2] // 24):
            o = struct.unpack_from("<Q", lib, dt[0x17] + 24 * k)[0]
            relocated.update(range(o, o + 8))
    ds_of = lambda va: va - delta
    in_relro = lambda va, n: relro[3] <= va and va + n <= relro[3] + relro[5]
    rb = design["row_bytes"]
    rows = {int(a): int(v, 16) for a, v in design["rows"].items()}
    aliases = design["aliases"]
    assert sorted(rows) == sorted(aliases)
    leaf = int(design["leaf"]["descriptor"], 16)
    guards0 = [(0, lib[:16])]
    s0, ds_sites, guardsd = [], [], []
    row_of = lambda va: next(a for a, r in rows.items() if r <= va < r + rb)
    for p in design["patches"]:
        va, foff = int(p["va"], 16), int(p["file_off"], 16)
        old, new = bytes.fromhex(p["old"]), bytes.fromhex(p["new"])
        assert p["binary"] == "appFw.so" and not p["code"] and len(old) == len(new) <= 16 and old != new
        assert not relocated & set(range(va, va + len(old))), "a site is the target of a relocation: " + hex(va)
        if p["kind"] == "M-ckey":
            assert va == foff and foff + len(old) <= seg0[5] and lib[foff:foff + len(old)] == old
            s0.append((va, 1, old, new))
        elif p["kind"] == "M-row":
            assert va == foff + delta and in_relro(va, len(old)) and lib[foff:foff + len(old)] == old
            a = row_of(va)
            assert (va - rows[a], len(old)) in ((0x08, 4), (0x10, 4), (0x60, 8)), hex(va)
            ds_sites.append((va, 1, old, new, foff))
            guardsd.append((rows[a], 0, lib[ds_of(rows[a]):ds_of(rows[a]) + 8], b"", ds_of(rows[a])))
        elif p["kind"] in ("M-desc", "M-leaf-data"):
            assert va == foff + delta and in_relro(va, len(old)) and lib[foff:foff + len(old)] == old and leaf <= va < leaf + 0xC0
            ds_sites.append((va, 1, old, new, foff))
            for o in (0, 0x60):
                guardsd.append((leaf + o, 0, lib[ds_of(leaf + o):ds_of(leaf + o) + 16], b"", ds_of(leaf + o)))
        else:
            raise SystemExit("unknown patch kind %r" % p["kind"])
    ck = [p for p in design["patches"] if p["kind"] == "M-ckey"]
    cnt = int(ck[-1]["va"], 16)
    assert struct.unpack_from("<I", lib, cnt)[0] + 1 == struct.unpack_from("<I", bytes.fromhex(ck[-1]["new"]))[0], "the custom-key count is the last of its sites"
    table = min(int(p["va"], 16) for p in ck)                           # the slot; the table and group header from the design's notes are asserted
    guards0 += [(cnt - 8, lib[cnt - 8:cnt])]                            # the group's header {menu group, title}
    ck_table = BT["ck"]["table"]
    assert struct.unpack_from("<I", lib, ck_table)[0] == BT["ck"]["tabs"] and ck_table < table and cnt == BT["ck"]["count"]
    guards0 += [(ck_table, lib[ck_table:ck_table + 4])]
    labels = []
    for p in design["label_slots"]:
        va, foff, old = int(p["va"], 16), int(p["file_off"], 16), bytes.fromhex(p["old"])
        assert p["kind"] == "M-label" and va == foff + delta and in_relro(va, 4) and lib[foff:foff + 4] == old and old[3] == 2
        a = row_of(va)
        assert va - rows[a] in (0x08, 0x10)
        assert not relocated & set(range(va, va + 4))
        labels.append((va, 2, old, old, foff))
        guardsd.append((rows[a], 0, lib[ds_of(rows[a]):ds_of(rows[a]) + 8], b"", ds_of(rows[a])))
    # data order: guards (sorted, one per row / leaf range), the row sites, the label slots, then the leaf's sites (its count last)
    leaf_sites = [s for s in ds_sites if leaf <= s[0] < leaf + 0xC0]
    row_sites = sorted((s for s in ds_sites if s not in leaf_sites), key=lambda s: s[0])
    assert [s[0] - leaf for s in leaf_sites][-1] == 0x54
    td = sorted({g[0]: g for g in guardsd}.values(), key=lambda g: g[0]) + row_sites + labels + leaf_sites
    for g in {g[0]: g for g in guardsd}.values():
        assert struct.unpack_from("<i", g[2], 0)[0] == struct.unpack_from("<i", g[2], 4)[0] or g[0] in (leaf, leaf + 0x60), hex(g[0])
    t0 = sorted({a: (a, 0, b, b"") for a, b in guards0}.values(), key=lambda e: e[0]) + s0
    # pointers
    blk = design["block"]
    block = bytes.fromhex(blk["image"])
    assert len(block) == blk["bytes"] and hashlib.sha256(block).hexdigest() == blk["sha256"]
    magic, version = struct.unpack_from("<II", block, 0)
    e_avail, e_get, e_set, e_commit, rows_off, nrows, e_cond = struct.unpack_from("<7I", block, 24)
    assert magic == int(blk["magic"], 16) and version == 1 and block[8:24] == bytes(16) and nrows == len(aliases)
    assert (e_avail, e_get, e_set, e_commit, e_cond) == tuple(blk["entries"][k] for k in ("avail", "get", "set", "commit", "cond"))
    assert rows_off == blk["rows_off"] and rows_off + rb * nrows == len(block) and blk["code_bytes"] <= rows_off
    assert all(x % 4 == 0 and x < blk["code_bytes"] for x in (e_avail, e_get, e_set, e_commit, e_cond))
    want_off = {"rows": rows_off, "getter": e_get, "setter": e_set, "commit": e_commit, "availability": e_avail, "inhibit": e_avail, "condition": e_cond}
    ptrs = []
    for p in design["pointers"]:
        va, foff, old_t, new_off = int(p["va"], 16), int(p["file_off"], 16), int(p["old_target"], 16), p["new"]["block"]
        assert va == foff + delta and va in relative and relative[va] == old_t and va % 8 == 0, "not a RELATIVE pointer to its stock target: " + hex(va)
        assert struct.unpack_from("<Q", lib, foff)[0] in (0, old_t) and in_relro(va, 8)
        role = p["role"]
        assert want_off[role] == new_off, p
        if role in ("condition", "inhibit"):
            a = row_of(va)
            assert va - rows[a] == {"condition": 0x58, "inhibit": 0x98}[role] and (role != "condition" or a in aliases[3:])
        else:
            assert va - leaf == {"rows": 0x58, "getter": 0x78, "setter": 0x80, "commit": 0x88, "availability": 0xA8}[role]
        ptrs.append((va, foff, old_t, new_off))
    assert [p[0] - leaf for p in ptrs[:5]] == [0x58, 0x78, 0x80, 0x88, 0xA8], "pointer order: rows, the callbacks, then the rest"
    roles = [p["role"] for p in design["pointers"]]
    assert sorted(q[0] for q, r in zip(ptrs, roles) if r == "inhibit") == sorted(rows[a] + 0x98 for a in aliases), "the nine inhibit functions"
    assert sorted(q[0] for q, r in zip(ptrs, roles) if r == "condition") == sorted(rows[a] + 0x58 for a in aliases[3:]), "the six conditions"
    # the block's rows: each the file's row with the design's row sites applied (labels not: they are made at run time)
    patched = bytearray(lib)
    for va, kind, old, new, foff in row_sites:
        patched[foff:foff + len(new)] = new
    for k, a in enumerate(aliases):
        f = ds_of(rows[a])
        assert struct.unpack_from("<ii", patched, f) == (a, a)
        assert block[rows_off + rb * k:rows_off + rb * (k + 1)] == bytes(patched[f:f + rb]), "block row %d is not option %d as designed" % (k, a)
    # trees
    TREE_SRC = {BT["group_container"]: (BT["group_array"], BT["options"], "option->group"),
                BT["event_container"]: (BT["event_array"], BT["event_pairs"], "event->menu id")}
    trees = []
    for t in design["trees"]:
        c = int(t["container"], 16)
        arr, n, what = TREE_SRC[c]
        pairs = [struct.unpack_from("<ii", lib, arr + 8 * k) for k in range(n)]
        assert min(k for k, _ in pairs) >= 0, "a negative key: the signed walk would not be the map's order"
        assert [v for k, v in pairs if k == t["key"]] == [t["old"]], "the %s array does not hold key %#x once with %d" % (what, t["key"], t["old"])
        assert seg1[3] + seg1[5] <= c and c + 0x30 <= seg1[3] + seg1[6], "the tree container is not in appFw's .bss"
        trees.append((c, t["key"], t["old"], t["new"]))
    # overlaps and relocations
    srt = sorted((e[0], len(e[2])) for e in t0)
    assert all(srt[k][0] + srt[k][1] <= srt[k + 1][0] for k in range(len(srt) - 1)), "seg0 entries overlap"
    srt = sorted([(e[0], len(e[2])) for e in td] + [(p[0], 8) for p in ptrs])
    assert all(srt[k][0] + srt[k][1] <= srt[k + 1][0] for k in range(len(srt) - 1)), "data entries overlap"
    for a, k, b, *_ in t0 + td:
        assert not relocated & set(range(a, a + len(b))), "a guard or site is the target of a relocation: " + hex(a)
    hx = lambda b: ", ".join("0x%02x" % x for x in b.ljust(16, b"\0"))
    out = ["/* Generated by gen_pb_pp.py %s from modding/designs/%s.json (build/build_dsqmenu_pp.py). Do not edit. */" % (name, name),
           "/* appFw.so %s... (%s). kind 1: a site of the design; kind 0: a guard, bytes that must be as in the file; kind 2: a label slot "
           "(data segment: its changed bytes are the file's). */" % (design["artifact_sha256"]["appFw.so"][:16], design["camera"]),
           '#define PB_DESIGN "%s"' % name,
           '#define PB_LIB "appFw.so"',
           "#define PB_N_S0 %d" % len(t0),
           "#define PB_N_DS %d" % len(td),
           "#define PB_N_PTR %d" % len(ptrs),
           "#define PB_N_TREE %d" % len(trees),
           *(["#define PB_MAX 64                         /* more than 32 entries in a table */"] if max(len(t0), len(td), len(ptrs), len(trees)) > 32 else []),
           "static const struct pb_site pb_s0[%d] = {       /* the mapping with file offset 0: virtual address = file offset; apply order */" % len(t0)]
    assert max(len(t0), len(td), len(ptrs), len(trees)) <= 64
    out += ["    { 0x%x, %d, %d, { %s }, { %s } }," % (a, len(o), k, hx(o), hx(n)) for a, k, o, n in t0]
    out += ["};", "static const struct pb_site pb_ds[%d] = {       /* the data segment: virtual address = file offset + 0x10000 */" % len(td)]
    out += ["    { 0x%x, %d, %d, { %s }, { %s } }," % (a, len(o), k, hx(o), hx(n)) for a, k, o, n, _ in td]
    out += ["};", "static const volatile u32 pb_ds_foff[%d] = { %s };   /* each data entry's file offset */" % (len(td), ", ".join("0x%x" % e[4] for e in td)),
            "static const struct pb_ptr pb_ptr[%d] = {       /* apply order; va, file offset, stock target, offset in the block */" % len(ptrs)]
    out += ["    { 0x%x, 0x%x, 0x%x, 0x%x }," % p for p in ptrs]
    out += ["};", "static const volatile struct pb_treev pb_trees[%d] = {     /* std::map containers in .bss: container, key, stock value, new value "
            "(volatile: kept in the file) */" % len(trees)]
    out += ["    { 0x%x, %d, %d, %d }," % t for t in trees]
    out += ["};", "#define PB_BLOCK_BYTES %dUL" % len(block),
            "static const u8 pb_block[%d] = {   /* the code block, sha256 %s; the helper writes +8 (load base) and +16 (data page) */"
            % (len(block), hashlib.sha256(block).hexdigest()[:16])]
    out += ["    " + ", ".join("0x%02x" % x for x in block[k:k + 16]) + "," for k in range(0, len(block), 16)]
    out.append("};")
    (HERE / ("expected_pb_%s.h" % name)).write_text("\n".join(out) + "\n", encoding="utf8", newline="\n")
    print("expected_pb_%s.h: seg0 %d (%d sites), data %d (%d sites, %d label slots), %d pointers, %d tree values, block %d bytes"
          % (name, len(t0), len(s0), len(td), len(row_sites) + len(leaf_sites), len(labels), len(ptrs), len(trees), len(block)))


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "dsqmenu_fx2_v1")
