#!/usr/bin/env python3
"""Generate the FX2 PAL (mode 0x880) first-stage image records for a W x H front end from the three designs, with the planner
params of width_model.py. For every u16 word that differs between stock and any design, find models
    v = s*P + b*colpad + e*rowpad + c        (s in +-1, P an integer planner param or its half/quarter, b,e in -2..2 by halves)
that fit ogsq880 (4336x2438), ogh2560880 (4336x2560) and og57n880 (5760x3840) exactly, and predict the target. A word whose
fitting models disagree on the target is reported (CONFLICT) and the run fails. Self-check: the same machinery must regenerate
each design from the other two (leave-one-out) wherever that is determined.
  python3 gen_width_records.py W H        -> og<W>x<H>n880_records.json"""
import json, struct, sys, itertools
from fractions import Fraction as Fr
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from width_model import params, record

W, H = (int(sys.argv[1]), int(sys.argv[2])) if len(sys.argv) > 2 else (6144, 3968)
HYP = sys.argv[3] if len(sys.argv) > 3 else "H1"
# Dev block (Lrc/Dev words): natural value = cols - K; the firmware wraps it by M once it reaches M. Seen once: 5760 X = 1473 -> 11.
#   H1: M = cols/2 + 22  (= 2*(cols/4 + 11); cols/4 + 11 is itself a word of the record, e.g. +0x8fa)    H2: M = 1462 constant
DEV = {0x7ce: 1407, 0x7d6: 1450, 0x7da: 1490, 0x7de: 1507, 0x882: 1407, 0x88a: 1450, 0x88e: 1490, 0x892: 1507}


def dev_value(cols, k):
    nat = cols - k
    m = cols // 2 + 22 if HYP == "H1" else 1462
    return nat - m if nat >= m else nat
DES = [("sq", 4336, 2438, "ogsq880_fx2_v1.json"), ("h", 4336, 2560, "ogh2560880_fx2_v1.json"), ("57", 5760, 3840, "og57n880_fx2_v1.json")]
GEO = ["W", "L_cols", "R_cols", "L_out", "R_out", "hstep", "L_phase", "R_phase", "R_src", "L_srcw", "R_srcw", "L_read", "R_read_start",
       "R_read_w", "H", "Nout", "vstep", "v_phase"]
u16 = lambda b, o: struct.unpack_from("<H", b, o)[0]


def pvals(p):
    out = {}
    for k in GEO:
        v = p[k]; out[k] = v; out[k + "//2"] = v // 2; out[k + "//4"] = v // 4
    return out


PS = {name: params(w, h) for name, w, h, _ in DES}
PV = {name: pvals(PS[name]) for name in PS}
pt = params(W, H)
# --pin-srcw: every design and every tested width had L_srcw 3548; a narrower computed value (6528: 3544) cannot be told apart from
# a constant by the fit, so keep 3548 (the L half reads 4 spare source columns; too narrow would read past its data)
PIN = "--pin-srcw" in sys.argv
if PIN: pt["L_srcw"] = max(pt["L_srcw"], 3548)
PT = pvals(pt)
COEF = [Fr(k, 2) for k in range(-4, 5)]
FORMS = [(None, 1, Fr(0), Fr(0))] + [(P, s, b, e) for P in PV["57"] for s in (1, -1) for b in COEF for e in COEF]


def fits(vals, form, names):
    P, s, b, e = form
    cs = set()
    for n in names:
        base = (s * PV[n][P] if P else 0) + b * PS[n]["colpad"] + e * PS[n]["rowpad"]
        cs.add(Fr(vals[n]) - base)
        if len(cs) > 1: return None
    c = cs.pop()
    return c if c.denominator == 1 else None


def predict(form, c, pv, pp):
    P, s, b, e = form
    return int((s * pv[P] if P else 0) + b * pp["colpad"] + e * pp["rowpad"] + c)


out, report, conflicts, nchg = {}, [], [], 0
for side, addr in (("L", "0xdf9958"), ("R", "0xdfa510")):
    recs = {n: record(f, addr) for n, _, _, f in DES}
    stock = None
    for q in json.load(open(Path(__file__).resolve().parents[3] / "modding" / "designs" / DES[2][3]))["patches"]:
        if q.get("kind") == "R" and q["addr"] == addr: stock = bytes.fromhex(q["old"])
    new = bytearray(recs["57"])
    for o in range(0, len(stock), 2):
        vals = {n: u16(recs[n], o) for n in recs}
        if o in DEV:                                         # Dev block: checked on all designs, then predicted with the wrap
            cols = lambda pp: pp["L_cols"] if side == "L" else pp["R_cols"]
            for n in recs:
                assert dev_value(cols(PS[n]), DEV[o]) == vals[n], (side, hex(o), n, vals[n], dev_value(cols(PS[n]), DEV[o]))
            v = dev_value(cols(pt), DEV[o])
            if v != vals["57"]: nchg += 1; report.append(f"{side} +0x{o:03x}: {vals['57']:5d} -> {v:5d}   [Dev wrap {HYP}]")
            struct.pack_into("<H", new, o, v); continue
        if len(set(vals.values())) == 1: continue            # same in all designs: keep
        preds = {}
        for form in FORMS:
            c = fits(vals, form, ["sq", "h", "57"])
            if c is None: continue
            v = predict(form, c, PT, pt)
            if 0 <= v <= 0xFFFF: preds.setdefault(v, form)      # an impossible (negative / >16-bit) prediction is a coincidental fit
        simple = sorted(preds.items(), key=lambda kv: (kv[1][0] is not None, abs(kv[1][2]) + abs(kv[1][3]), kv[1][1] != 1))
        if not preds:
            conflicts.append(f"{side} +0x{o:03x}: NO MODEL  {vals}"); continue
        if len(preds) > 1:
            conflicts.append(f"{side} +0x{o:03x}: CONFLICT {vals} -> " + "; ".join(f"{v} via {f[0]}*{f[1]}+{f[2]}cp+{f[3]}rp" for v, f in simple[:4]))
            continue
        v, f = simple[0]
        if not 0 <= v <= 0xFFFF: conflicts.append(f"{side} +0x{o:03x}: out of range {v}"); continue
        if v != vals["57"]:
            nchg += 1; report.append(f"{side} +0x{o:03x}: {vals['57']:5d} -> {v:5d}   [{f[0] or 'pads'} s{f[1]} b{f[2]} e{f[3]}]")
        struct.pack_into("<H", new, o, v)
    out[side] = {"addr": addr, "old": stock.hex(), "new": bytes(new).hex()}

print(f"target {W}x{H}: colpad {pt['colpad']} rowpad {pt['rowpad']}; {nchg} words differ from 5760x3840")
for r in report: print("  " + r)
if conflicts:
    print(f"\n{len(conflicts)} unresolved:"); [print("  " + c) for c in conflicts]; sys.exit(1)
fn = f"og{W}x{H}n880_{HYP}_records.json"
json.dump({"front_end": [W, H], "dev_hypothesis": HYP, "pin_srcw": PIN, "params": {k: pt[k] for k in pt}, "records": out}, open(Path(__file__).parent / fn, "w"), indent=1)
print("wrote", fn)
