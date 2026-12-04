"""Check the contributed FX2 design nrsoff_fx2_v1 (spatial noise reduction off; kit steps Y16 / Y17, named Z16 / Z17 until 2026-11-29, when the
public repo's pull request 18 gave Z16 / Z17 to og6144tcp_fx2_v1) against the 1.01 firmware, and write its
design record. 2026-11-28. The design came as a hand-written header from a contributor (helper/expected_words_nrsoff_fx2_v1.h, branch
sdboot-loader of the test repo); it is the FX2 counterpart of the A7 IV's nrsoff_v1 (build/build_nr_words.py, modding/NR_TEST.md), which works
on an A7 IV (F1057 / F1058).

  C:\\Python313\\python.exe -B build/check_nrsoff_fx2.py        (the Python that has Unicorn)

What it checks, in cpapp-b.bin of ILME-FX2 1.01 (loaded at 0x108000):
  1. the header's two guards are the image's bytes, and decode to what the header says: MOVW/MOVT r6 = 0x1f431f0 at 0x9a8164, and
     LDRB.W r1, [r1, #0x191] at 0x3b9e48;
  2. the one call of the job 0x3b9c14 is the BL at 0x9a832e, and the stored pseudocode of the caller hands the job the base 0x1f431f0 and
     hands the flag-block reader 0x3983f8 the block 0x1f43380 (the A7 IV's caller: block 0x1a39188, flag byte 0x1a39189);
  3. the stored pseudocode of the flag-block reader shows the A7 IV's cases: commands 0x9c, 0xf6, 0xf7, 0xf8, 0xfa write block bytes 0 to 4;
  4. the flag word 0x1f43380 lies beyond the image (zero from start-up), as the header's stock bytes say;
  5. the job run as a pure function in Unicorn with the flag byte at 0, 1, 2 and 3, and with the FX2's second switch (base + 0x1a2) set:
     which output bytes each value leaves.
Then it compares the header with the record it writes: modding/designs/nrsoff_fx2_v1.json. Evidence: evidence/fx2/nrsoff_fx2_check.json.
What it cannot show: what the hardware does with the stage's enables at 0 (on the A7 IV: noise x1.45, less smudging), and whether the host
ever sends command 0xf6 on an FX2.
"""
import json
import struct
import subprocess
import sys
from pathlib import Path

from unicorn import Uc, UC_ARCH_ARM, UC_MODE_ARM, UC_HOOK_CODE, UC_HOOK_MEM_UNMAPPED, UcError
from unicorn import arm_const as A

ROOT = Path(__file__).resolve().parent.parent
IMAGE = ROOT / "work/extracted/fx2_101/0700_part_image/dev/nflasha8/cpapp-b.bin"
HEADER = ROOT / "camera_tests/CT6_memory_read_check/helper/expected_words_nrsoff_fx2_v1.h"
BASE = 0x108000
JOB, CALL, CALLER, READER, LOG = 0x3B9C14, 0x9A832E, 0x9A8142, 0x3983F8, 0xBDED5A
IN, AUX, BLOCK = 0x1F431F0, 0x1F43630, 0x1F43380          # as the caller passes them; the flag block is IN + 0x190
FLAG, SECOND = BLOCK + 1, IN + 0x1A2
OUT, STK, STOP, TOP = 0x3000000, 0x30000000, 0x0F000000, 0x4000000
checks = []


def ok(cond, text):
    checks.append({"ok": bool(cond), "what": text})
    print(("ok   " if cond else "FAIL ") + text)
    return bool(cond)


def imm16(b):
    """The 16-bit immediate and register of a T32 MOVW / MOVT (4 bytes)."""
    h1, h2 = struct.unpack("<HH", b)
    return ((h1 & 0xF) << 12) | (((h1 >> 10) & 1) << 11) | (((h2 >> 12) & 7) << 8) | (h2 & 0xFF), (h2 >> 8) & 0xF, h1 & 0xFBF0


def bl_target(b, at):
    h1, h2 = struct.unpack("<HH", b)
    s, j1, j2 = (h1 >> 10) & 1, (h2 >> 13) & 1, (h2 >> 11) & 1
    v = (s << 24) | ((~(j1 ^ s) & 1) << 23) | ((~(j2 ^ s) & 1) << 22) | ((h1 & 0x3FF) << 12) | ((h2 & 0x7FF) << 1)
    return (at + 4 + (v - (1 << 25) if s else v)) & 0xFFFFFFFF, h1 & 0xF800, h2 & 0xD000


def pseudo(build, addr):
    r = subprocess.run([sys.executable, "-B", str(ROOT / "query.py"), "decomp", hex(addr), "cpapp-b.bin", "--build", build, "--limit", "100000"],
                       capture_output=True, text=True, cwd=str(ROOT))
    return r.stdout


def header_rows():
    h = HEADER.read_text(encoding="utf8")
    words = h.split("ram_words[] = {")[1].split("};")[0]
    guards = h.split("ram_guards[] = {")[1].split("};")[0]
    nums = lambda s: [int(x, 16) if x.strip().startswith("0x") else int(x) for x in s.replace("{", " ").replace("}", " ").split(",") if x.strip()]
    w = [nums(row) for row in words.strip().split("\n") if row.strip()]
    g = [nums(row) for row in guards.strip().split("\n") if row.strip()]
    return [(r[0], bytes(r[1:5]), bytes(r[5:9])) for r in w], [(r[0], bytes(r[2:2 + r[1]])) for r in g]


class Emu:
    def __init__(self, img):
        self.img = img
        uc = self.uc = Uc(UC_ARCH_ARM, UC_MODE_ARM)
        uc.mem_map(0x100000, TOP - 0x100000)
        uc.mem_map(STK, 0x20000)
        uc.mem_map(STOP, 0x1000)
        uc.reg_write(A.UC_ARM_REG_C1_C0_2, uc.reg_read(A.UC_ARM_REG_C1_C0_2) | (0xF << 20))
        uc.reg_write(A.UC_ARM_REG_FPEXC, 0x40000000)
        self.logs, self.faults = [], []
        uc.hook_add(UC_HOOK_CODE, self._log, begin=LOG, end=LOG)
        uc.hook_add(UC_HOOK_MEM_UNMAPPED, lambda u, acc, addr, sz, val, _: (self.faults.append(hex(addr)), False)[1])

    def _log(self, u, addr, sz, _):
        try:
            s = bytes(u.mem_read(u.reg_read(A.UC_ARM_REG_R0), 90)).split(b"\0")[0].decode("latin1")
        except UcError:
            s = "?"
        self.logs.append(s)
        u.reg_write(A.UC_ARM_REG_PC, u.reg_read(A.UC_ARM_REG_LR))

    def run(self, flag, second=0, seed=0):
        uc = self.uc
        uc.mem_write(0x100000, bytes(TOP - 0x100000))
        uc.mem_write(BASE, self.img)
        if seed:                                              # RAM beyond the image is not all zero on a camera: a fixed pattern as well
            import random
            rnd = random.Random(seed)
            end = (BASE + len(self.img) + 0xFFF) & ~0xFFF
            uc.mem_write(end, bytes(rnd.randrange(256) for _ in range(0x2100000 - end)))
            uc.mem_write(IN, bytes(0x600))                    # the calculation's own input block: as a camera starts with it
        uc.mem_write(OUT, b"\xAA" * 0x200)
        uc.mem_write(FLAG, bytes([flag]))
        uc.mem_write(SECOND, bytes([second]))
        self.logs, self.faults = [], []
        uc.reg_write(A.UC_ARM_REG_SP, STK + 0x1F000)
        for r, v in zip((A.UC_ARM_REG_R0, A.UC_ARM_REG_R1, A.UC_ARM_REG_R2, A.UC_ARM_REG_R3), (OUT, IN, IN, AUX)):
            uc.reg_write(r, v)
        uc.reg_write(A.UC_ARM_REG_LR, STOP | 1)
        err = None
        try:
            uc.emu_start(JOB | 1, STOP, count=20_000_000)
        except UcError as e:
            err = "%s at pc %#x" % (e, uc.reg_read(A.UC_ARM_REG_PC))
        out = bytes(uc.mem_read(OUT, 0x20))
        return {"flag": flag, "second_switch": second, "seed": seed, "error": err, "faults": self.faults[:4], "log": self.logs[:2], "out_0x00_0x14": out[:0x14].hex(),
                "block_after": bytes(uc.mem_read(BLOCK, 8)).hex()}


def main():
    img = IMAGE.read_bytes()
    at = lambda a, n: img[a - BASE:a - BASE + n]
    words, guards = header_rows()
    ok(len(words) == 1 and words[0] == (BLOCK, bytes(4), bytes([0, 1, 0, 0])), "the header changes one word: 0x%x, 00 00 00 00 to 00 01 00 00 (the second byte, 0x%x, 0 to 1)" % (BLOCK, FLAG))
    ok(all(at(a, len(b)) == b for a, b in guards) and [a for a, b in guards] == [0x9A8164, 0x3B9E44], "the header's two guards (0x9a8164, 0x3b9e44) are the 1.01 image's bytes")
    (lo, r_lo, op_lo), (hi, r_hi, op_hi) = imm16(at(0x9A8164, 4)), imm16(at(0x9A8168, 4))
    ok(op_lo == 0xF240 and op_hi == 0xF2C0 and r_lo == r_hi == 6 and (hi << 16 | lo) == IN, "0x9a8164: MOVW / MOVT r6 = 0x%x (the calculation's block)" % (hi << 16 | lo))
    h1, h2 = struct.unpack("<HH", at(0x3B9E48, 4))
    ok(h1 == 0xF891 and h2 == 0x1191, "0x3b9e48: LDRB.W r1, [r1, #0x191]: the job reads byte base + 0x191 = 0x%x" % (IN + 0x191))
    ok(IN + 0x191 == FLAG and IN + 0x190 == BLOCK, "base + 0x190 is the flag block 0x%x; its second byte is the one the job reads" % BLOCK)
    tgt, o1, o2 = bl_target(at(CALL, 4), CALL)
    ok(o1 == 0xF000 and o2 == 0xD000 and tgt == JOB, "0x9a832e is a BL to the job 0x%x" % tgt)
    calls = [a for a in range(BASE, BASE + len(img) - 4, 2) if img[a - BASE + 1] & 0xF8 == 0xF0 and img[a - BASE + 3] & 0xD0 == 0xD0 and bl_target(at(a, 4), a)[0] == JOB]
    ok(calls == [CALL], "it is the only BL to the job in the image (%s)" % [hex(c) for c in calls])
    pc, pr, pj = pseudo("fx2_101", CALLER), pseudo("fx2_101", READER), pseudo("fx2_101", JOB)
    ok("FUN_003983f8(0x1f43380,param_1)" in pc and "FUN_003b9c14(param_2 + 0xbec,&DAT_01f431f0,&DAT_01f431f0,0x1f43630)" in pc,
       "stored pseudocode of the caller 0x9a8142: the reader gets the block 0x1f43380, the job gets the base 0x1f431f0 twice and 0x1f43630")
    a7 = pseudo("a7iv_602", 0x843B68)
    ok("FUN_0031bf70(0x1a39188,param_1)" in a7 and "FUN_00339d78(param_2 + 0xcc4,DAT_01a39189,&DAT_01a39080,0x1a39360)" in a7,
       "the A7 IV's caller 0x843b68 has the same shape: reader with the block 0x1a39188, job with the byte 0x1a39189 (the design that works on that camera)")
    cases = ("case 0xf6:\n        param_1[1] = ", "case 0xf7:\n        param_1[2] = ", "case 0xf8:\n        param_1[3] = ", "case 0xfa:\n        param_1[4] = ", "if (iVar3 == 0x9c) {\n        *param_1 = ")
    a7r = pseudo("a7iv_602", 0x31BF70)
    ok(all(c in pr for c in cases) and all(c in a7r for c in cases),
       "the flag-block reader 0x3983f8 is the A7 IV's 0x31bf70: commands 0x9c, 0xf6, 0xf7, 0xf8, 0xfa write block bytes 0 to 4 (0xf6: the byte of this design)")
    ok("*(char *)(param_2 + 0x191)" in pj and "*(char *)(param_2 + 0x1a2) != '\\x01'" in pj,
       "stored pseudocode of the job: it tests the byte at +0x191, inside a test of a second byte at +0x1a2 (0x%x) that the A7 IV's job does not have" % SECOND)
    end = BASE + len(img)
    ok(BLOCK >= end, "the flag word 0x%x lies beyond the image (it ends at 0x%x): zero from start-up, as the header's stock bytes say" % (BLOCK, end))

    e = Emu(img)
    runs = [e.run(f, seed=s) for s in (0, 78) for f in (0, 1, 2, 3)] + [e.run(0, second=1, seed=s) for s in (0, 78)]
    by = {(r["flag"], r["second_switch"], r["seed"]): r for r in runs}
    ok(all(not r["error"] and not r["faults"] for r in runs), "the job ran to its return in all %d runs (flag 0, 1, 2, 3 and the second switch; RAM zero and a fixed pattern)" % len(runs))
    zero = lambda r: r["out_0x00_0x14"][:24] == "00" * 12 and r["out_0x00_0x14"][36:40] == "0000"
    ok(all(zero(by[(1, 0, s)]) for s in (0, 78)), "flag 1: the job leaves output bytes 0 to 11 and the half-word +0x12 at 0 (the A7 IV's off state)")
    ok(all(not zero(by[(f, 0, s)]) and by[(f, 0, s)]["out_0x00_0x14"][14:16] == "01" for f in (0, 2) for s in (0, 78)),
       "flag 0 and flag 2: the normal path (output byte 7 = 1, the enables are computed): %s" % sorted({by[(0, 0, s)]["out_0x00_0x14"] for s in (0, 78)}))
    ok(all(by[(0, 0, s)]["out_0x00_0x14"] == by[(2, 0, s)]["out_0x00_0x14"] for s in (0, 78)), "flag 2 gives the same output as flag 0 (only 1 is 'off')")
    ok(all(any("CamNrOnOff" in x for x in by[(3, 0, s)]["log"]) for s in (0, 78)) and not any(by[(f, 0, s)]["log"] for f in (0, 1, 2) for s in (0, 78)),
       "flag 3: the job prints its 'CamNrOnOff = 0x%x' error line; flags 0, 1, 2 print nothing")
    ok(all(zero(by[(0, 1, s)]) for s in (0, 78)), "the FX2's second switch (0x%x = 1) alone gives the same off state; the design leaves it at 0" % SECOND)
    ok(all(r["block_after"][:8] == "00%02x0000" % r["flag"] for r in runs), "the job does not write the flag block")

    record = {
        "design": "nrsoff_fx2_v1", "build": "fx2_101", "camera": "ILME-FX2 (FX2), firmware 1.01", "kind": "ram_words",
        "title": "FX2 1.01: spatial noise reduction off: the firmware's own developer switch CamNrOnOff (byte 0x1f43381), 0 to 1",
        "artifact": "cpapp-b.bin 1.01 (ILME-FX2), RAM only: the picture calculation's flag block 0x1f43380 (beyond the image: zero from start-up)",
        "generated_by": "a contributor's hand-written header (helper/expected_words_nrsoff_fx2_v1.h, branch sdboot-loader of ArcaneLantern/fx2-open-gate-test, 2026-11-27); "
                        "this record and its checks: build/check_nrsoff_fx2.py",
        "ported_from": "nrsoff_v1 (A7 IV 6.02, byte 0x1a39189; works on that camera, F1057 / F1058: noise x1.45, less smudging). The header's own "
                       "comment says the A7 IV original has not run on a camera: that was so when the contributor wrote it",
        "table": "flag block 0x1f43380 of the picture calculation 0x9a8142 (its data block is 0x1f431f0): +0 SHD, +1 CAMNR, +2 YAP, +3 LIM28, +4 LGA "
                 "(YC commands 0x9c, 0xf6, 0xf7, 0xf8, 0xfa, written by 0x3983f8)",
        "summary": {"sites": 1, "bytes": 4, "effect": "CAMNRS::job_YC_CalcParam 0x3b9c14 reads the byte at each picture calculation; with 1 it leaves the stage's "
                    "output bytes 0 to 11 and the half-word +0x12 at 0 (emulated), as the A7 IV's job does",
                    "difference_from_the_a7iv": "the FX2's job reads the byte itself through the block's base (the A7 IV's caller passes the value); the FX2's job "
                    "also has a second switch at base + 0x1a2 (0x1f43392) with the same effect, which this design leaves alone; the guards are two code words, "
                    "where the A7 IV's design guards the next flag word",
                    "not_known": "what the FX2's hardware does with the enables at 0 (no register writers were traced on the FX2); whether the host ever sends "
                    "command 0xf6 (it would overwrite the byte)"},
        "status": "Not run on any FX2 (2026-11-28).",
        "sites": [{"ram_address": "0x%x" % a, "old": o.hex(), "new": n.hex(), "note": "bytes 0x1f43380..83: SHD, CAMNR, YAP, LIM28 flags; CAMNR (0x1f43381) 0 to 1"} for a, o, n in words],
        "guards": [{"ram_address": "0x%x" % a, "bytes": b.hex(), "note": note} for (a, b), note in zip(guards, (
            "MOVW / MOVT r6 = 0x1f431f0 in the calculation 0x9a8142: ties the block's address to this firmware",
            "the job's read of the flag: (branch,) LDR r1, [sp, #0x18]; LDRB.W r1, [r1, #0x191]"))],
    }
    out = {"about": "nrsoff_fx2_v1 (Y16 / Y17) checked against ILME-FX2 1.01 by build/check_nrsoff_fx2.py", "runs": runs, "checks": checks,
           "passed": sum(1 for c in checks if c["ok"]), "failed": sum(1 for c in checks if not c["ok"])}
    (ROOT / "evidence/fx2/nrsoff_fx2_check.json").write_text(json.dumps(out, indent=1) + "\n", encoding="utf8", newline="\n")
    print("%d passed, %d failed" % (out["passed"], out["failed"]))
    if out["failed"]:
        raise SystemExit("nothing is written to modding/designs")
    (ROOT / "modding/designs/nrsoff_fx2_v1.json").write_text(json.dumps(record, indent=1) + "\n", encoding="utf8", newline="\n")
    print("wrote modding/designs/nrsoff_fx2_v1.json")


if __name__ == "__main__":
    main()
