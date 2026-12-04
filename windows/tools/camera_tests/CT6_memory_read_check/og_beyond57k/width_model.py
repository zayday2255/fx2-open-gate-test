#!/usr/bin/env python3
"""FX2 1.01 first-stage split planner (full-width mode 0x880), rebuilt from the recdump stock records and the two designs.
params(W, H) computes the planner's geometry with the rules decoded 2026-11-28 (see NOTES.md, "recdump RESULT"). Imported by
gen_width_records.py; run alone it checks the rules against og57n880 (5760x3840) and ogsq880 (4336x2438) anchor words."""
import json, struct, math
from pathlib import Path

CROP_W, MARGIN, READOUT_W, FIRST_W, SEAM = 7008, 12, 7032, 7040, 22
CROP_H, N_IN = 4672, 4688
DES = Path(__file__).resolve().parents[3] / "modding" / "designs"


def ru(x, m): return -(-x // m) * m
def rd(x, m): return (x // m) * m


def params(W, H):
    p = {"W": W, "H": H, "Wh": W / 2}
    hs = round(4096 * CROP_W / W); p["hstep"] = hs
    s0 = ((CROP_W - 1) * 4096 - (W - 1) * hs) // 2
    c = 0
    while s0 + MARGIN * 4096 - (c + 2) * hs >= 0: c += 2
    p["colpad"] = c
    p["L_phase"] = s0 + MARGIN * 4096 - c * hs
    vs = round(4096 * CROP_H / H); p["vstep"] = vs
    r = 0
    while ((N_IN - 1) * 4096 - (H + 2 * (r + 2) - 1) * vs) // 2 >= 0: r += 2
    p["rowpad"] = r
    p["Nout"] = H + 2 * r
    p["v_phase"] = ((N_IN - 1) * 4096 - (p["Nout"] - 1) * vs) // 2
    Lc = ru(W // 2 if W % 2 == 0 else W // 2 + 1, 64); p["L_cols"] = Lc; p["R_cols"] = W - Lc
    p["L_out"] = Lc + c + SEAM; p["R_out"] = p["R_cols"] + SEAM + c
    rpos = MARGIN * 4096 + s0 + (Lc - SEAM) * hs
    p["R_src"] = rd((rpos - 5 * 4096) // 4096, 4)      # >= 5 px before the first R sample, 4-aligned (all 5 known R_src are 4-aligned)
    p["R_phase"] = rpos - p["R_src"] * 4096
    p["L_srcw"] = ru(math.ceil((p["L_phase"] + (p["L_out"] - 1) * hs) / 4096 + 5 - 1e-9), 4)
    p["R_srcw"] = min(ru(math.ceil((p["R_phase"] + (p["R_out"] - 1) * hs) / 4096 + 5 - 1e-9), 4), READOUT_W - p["R_src"])
    p["L_read"] = ru(p["L_srcw"] + 32, 64)
    p["R_read_start"] = rd(p["R_src"] - 32, 64)
    p["R_read_w"] = FIRST_W - p["R_read_start"]
    return p


def record(name, addr):
    for q in json.load(open(DES / name))["patches"]:
        if q.get("kind") == "R" and q.get("addr") == addr:
            return bytes.fromhex(q["new"])


ANCH = {"L": {0x77e: "L_srcw", 0x782: "L_out", 0x786: "hstep", 0x788: "L_phase", 0x184: "colpad", 0x186: "rowpad", 0x12c: "L_read",
              0x784: "vstep", 0x780: "Nout", 0x78c: "v_phase"},
        "R": {0x77e: "R_srcw", 0x782: "R_out", 0x786: "hstep", 0x788: "R_phase", 0x144: "R_src", 0x128: "R_read_start",
              0x12c: "R_read_w", 0x784: "vstep", 0x780: "Nout", 0x78c: "v_phase"}}

if __name__ == "__main__":
    bad = 0
    for (W, H, f) in ((4336, 2438, "ogsq880_fx2_v1.json"), (5760, 3840, "og57n880_fx2_v1.json")):
        p = params(W, H)
        for side, addr in (("L", "0xdf9958"), ("R", "0xdfa510")):
            b = record(f, addr)
            for o, k in ANCH[side].items():
                v = struct.unpack_from("<H", b, o)[0]
                if v != p[k]: bad += 1; print(f"  MISMATCH {W}x{H} {side} +0x{o:x} {k}: design {v} model {p[k]}")
        print(f"{W}x{H}: colpad {p['colpad']} rowpad {p['rowpad']} hstep {p['hstep']} L_cols {p['L_cols']} R_cols {p['R_cols']}")
    print("anchor words:", "ALL MATCH" if not bad else f"{bad} mismatches")
    for W, H in ((6144, 3968), (6528, 4320)):
        p = params(W, H); print(f"{W}x{H}:", {k: p[k] for k in ("hstep", "colpad", "rowpad", "L_cols", "R_cols", "L_phase", "R_src", "R_phase", "L_srcw", "R_srcw", "L_read", "R_read_start", "R_read_w", "vstep", "Nout", "v_phase")})
