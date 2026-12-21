"""Offline only. Execute packaged ARM64 steps in Unicorn with simulated transfers,
then run the resulting FX2 display functions on QEMU Cortex-A15.
Usage: python3 check_hdmi.py /path/to/1.01/cpapp-b.bin
"""

import re, shutil, socket, tempfile, time, subprocess as sp
from elftools.elf.elffile import ELFFile
from zipfile import ZipFile

assert __debug__
qemu = shutil.which("qemu-system-arm")
assert qemu
import sys, json, struct, hashlib
from pathlib import Path
from unicorn import (
    Uc,
    UC_ARCH_ARM64,
    UC_MODE_ARM,
    UC_HOOK_CODE,
    UC_HOOK_INTR,
    UC_PROT_ALL,
    UcError,
)
from unicorn import arm64_const as A

HERE = Path(__file__).resolve().parent
BASE_CP, CP_HI = 0x108000, 0x10000000
LIB_AT, STUBS, STACK_TOP, MMAP_AT = 0x10000000, 0x20000000, 0x30000000, 0x40000000
BUF_PHYS, BUF_HANDLE, RET = 0x450000000, 0x77, 0x2000FFF0
RESULT = "/tmp_wbshd/readcheck_result.txt"
IMG = open(sys.argv[1], "rb").read()
assert (
    hashlib.sha256(IMG).hexdigest()
    == "eba723db657117a36d9593dacf640840aca893c0d6ee5d728de9d1996b8c5e29"
)


def stock_page(a):
    assert BASE_CP <= a < BASE_CP + len(IMG)
    return bytearray(IMG[a - BASE_CP : a - BASE_CP + 4096])


class CpMem:
    def __init__(self):
        self.pages = {}

    def page(self, a):
        a &= ~0xFFF
        if a not in self.pages:
            self.pages[a] = stock_page(a)
        return self.pages[a]

    def read(self, a, n):
        return bytes(self.page(a + k)[(a + k) & 0xFFF] for k in range(n))

    def write(self, a, data):
        for k, v in enumerate(data):
            self.page(a + k)[(a + k) & 0xFFF] = v

    def changed(self):
        """addresses whose byte differs from the stock image (zeros outside it)"""
        out = []
        for a, p in self.pages.items():
            stock = stock_page(a)
            out += [a + i for i in range(4096) if p[i] != stock[i]]
        return out


def load_elf(uc, blob):
    assert (
        blob[:4] == b"\x7fELF"
        and blob[4] == 2
        and struct.unpack_from("<H", blob, 18)[0] == 183
    ), "not an AArch64 ELF64"
    phoff, phnum = (
        struct.unpack_from("<Q", blob, 32)[0],
        struct.unpack_from("<H", blob, 56)[0],
    )
    hi, dyn = 0, None
    for i in range(phnum):
        p_type, _, off, vaddr, _, filesz, memsz, _ = struct.unpack_from(
            "<IIQQQQQQ", blob, phoff + 56 * i
        )
        if p_type == 1:
            hi = max(hi, vaddr + memsz)
        if p_type == 2:
            dyn = (vaddr, memsz)
    uc.mem_map(LIB_AT, (hi + 0xFFFF) & ~0xFFFF, UC_PROT_ALL)
    for i in range(phnum):
        p_type, _, off, vaddr, _, filesz, memsz, _ = struct.unpack_from(
            "<IIQQQQQQ", blob, phoff + 56 * i
        )
        if p_type == 1:
            uc.mem_write(LIB_AT + vaddr, blob[off : off + filesz])
    rd = lambda va, n: bytes(uc.mem_read(LIB_AT + va, n))
    tags = {}
    d = rd(dyn[0], dyn[1])
    for k in range(0, len(d), 16):
        t, v = struct.unpack_from("<qQ", d, k)
        if t == 0:
            break
        tags.setdefault(t, v)
    symtab, strtab = tags[6], tags[5]
    sym_name = (
        lambda idx: rd(
            strtab + struct.unpack_from("<I", rd(symtab + 24 * idx, 24))[0], 64
        )
        .split(b"\0")[0]
        .decode()
    )
    imports = {}
    for start, size in (
        (tags.get(7), tags.get(8)),
        (tags.get(23), tags.get(2)),
    ):  # DT_RELA/RELASZ, DT_JMPREL/PLTRELSZ
        if not start:
            continue
        rel = rd(start, size)
        for k in range(0, size, 24):
            off, info, add = struct.unpack_from("<QQq", rel, k)
            typ, sym = info & 0xFFFFFFFF, info >> 32
            if typ == 1027:  # R_AARCH64_RELATIVE
                val = LIB_AT + add
            elif typ in (1025, 1026, 257):  # GLOB_DAT, JUMP_SLOT, ABS64
                name = sym_name(sym)
                if name not in imports.values():
                    imports[STUBS + 16 * len(imports)] = name
                val = next(a for a, n in imports.items() if n == name) + (
                    add if typ == 257 else 0
                )
            else:
                raise RuntimeError(f"relocation type {typ}")
            uc.mem_write(LIB_AT + off, struct.pack("<Q", val))
    inits = []
    if 25 in tags:  # DT_INIT_ARRAY / DT_INIT_ARRAYSZ
        arr = rd(tags[25], tags[27])
        inits += [struct.unpack_from("<Q", arr, k)[0] for k in range(0, len(arr), 8)]
    if 12 in tags:
        inits.insert(0, LIB_AT + tags[12])
    return imports, [x for x in inits if x]


class Run:
    def __init__(self, libbytes, cp, allowed, lose=None, result_exists=False):
        self.cp, self.allowed, self.lose = cp, allowed, lose
        self.bad, self.n_writes, self.out, self.fds, self.next_fd = (
            None,
            0,
            bytearray(),
            {},
            3,
        )
        self.maps, self.result_exists = {}, result_exists
        uc = self.uc = Uc(UC_ARCH_ARM64, UC_MODE_ARM)
        uc.mem_map(STUBS, 0x10000, UC_PROT_ALL)
        uc.mem_write(STUBS, b"\xc0\x03\x5f\xd6" * 0x4000)  # ret
        uc.mem_map(STACK_TOP - 0x100000, 0x100000, UC_PROT_ALL)
        uc.mem_map(MMAP_AT, 0x100000, UC_PROT_ALL)
        self.imports, self.inits = load_elf(uc, libbytes)
        uc.hook_add(UC_HOOK_CODE, self.on_import, begin=STUBS, end=STUBS + 0xFFFF)
        uc.hook_add(UC_HOOK_INTR, self.on_svc)

    def x(self, n):
        return self.uc.reg_read(getattr(A, f"UC_ARM64_REG_X{n}"))

    def stop(self, why):
        self.bad = self.bad or why
        self.uc.emu_stop()

    def cstr(self, va):
        return bytes(self.uc.mem_read(va, 256)).split(b"\0")[0].decode("latin1")

    def phys_va(self, phys):
        for va, (p, n) in self.maps.items():
            if p <= phys < p + n:
                return va + (phys - p)
        return None

    def on_import(self, uc, addr, size, _):
        name, ret = self.imports.get(addr), 0
        if name == "_Z9dmm_allocjPj":
            uc.mem_write(self.x(1), struct.pack("<I", BUF_HANDLE))
            ret = BUF_PHYS
        elif name == "_Z8dmm_freej":
            pass
        elif name == "sen_dma_transfer":
            d, src, dst, n = (
                self.x(0) & 0xFFFFFFFF,
                self.x(1),
                self.x(2),
                self.x(3) & 0xFFFFFFFF,
            )
            cpa, bufa = (src, dst) if d == 0 else (dst, src)
            if (
                d not in (0, 1)
                or bufa != BUF_PHYS
                or cpa & 63
                or n & 63
                or not 0 < n <= 4096
                or cpa < BASE_CP
                or cpa + n > CP_HI
            ):
                return self.stop(
                    f"transfer not whole lines to/from the buffer: dir {d} src {src:#x} dst {dst:#x} n {n}"
                )
            va = self.phys_va(BUF_PHYS)
            if va is None:
                return self.stop("transfer before the buffer is mapped")
            if d == 0:
                uc.mem_write(va, self.cp.read(cpa, n))
            else:
                data, now = bytes(uc.mem_read(va, n)), self.cp.read(cpa, n)
                for k in range(n):
                    if data[k] != now[k] and data[k] not in self.allowed.get(
                        cpa + k, ()
                    ):
                        return self.stop(
                            f"write changes {cpa + k:#x} to {data[k]:#x}: not a listed site's stock or new byte"
                        )
                self.n_writes += 1
                if self.lose != self.n_writes:
                    self.cp.write(cpa, data)
        elif name in (
            "__cxa_finalize",
            "__gmon_start__",
            "_ITM_registerTMCloneTable",
            "_ITM_deregisterTMCloneTable",
        ):
            pass
        else:
            return self.stop(f"call of an unexpected import {name!r}")
        uc.reg_write(A.UC_ARM64_REG_X0, ret & 0xFFFFFFFFFFFFFFFF)

    def on_svc(self, uc, intno, _):
        nr, r = self.x(8), 0
        if nr == 56:  # openat
            path, flags = self.cstr(self.x(1)), self.x(2)
            if path == "/dev/mem":
                r = self.next_fd
                self.fds[r] = "mem"
                self.next_fd += 1
            elif path == RESULT and flags & 0x40:
                if self.result_exists:
                    r = -17
                else:
                    r = self.next_fd
                    self.fds[r] = "result"
                    self.next_fd += 1
            else:
                r = -2
        elif nr == 63:  # read
            r = 0 if self.fds.get(self.x(0)) else -9
        elif nr == 64:  # write
            fd, b, n = self.x(0), self.x(1), self.x(2)
            if self.fds.get(fd) == "result":
                self.out += bytes(uc.mem_read(b, n))
                r = n
            else:
                r = -9
        elif nr == 57:
            r = 0 if self.fds.pop(self.x(0), None) else -9
        elif nr == 61:
            r = -9
        elif nr == 175:
            r = 0
        elif nr == 222:  # mmap
            ln, fd, off = self.x(1), self.x(4), self.x(5)
            if (
                self.fds.get(fd) != "mem"
                or not (off <= BUF_PHYS < off + ln)
                or ln > 0x10000
            ):
                return self.stop(
                    f"mmap of something other than the buffer: fd {fd} off {off:#x} len {ln:#x}"
                )
            va = MMAP_AT + 0x10000 * len(self.maps)
            self.maps[va] = (off, ln)
            r = va
        elif nr == 215:
            self.maps.pop(self.x(0), None)
        else:
            return self.stop(f"unexpected syscall {nr}")
        uc.reg_write(A.UC_ARM64_REG_X0, r & 0xFFFFFFFFFFFFFFFF)

    def go(self):
        for f in self.inits:
            self.uc.reg_write(A.UC_ARM64_REG_SP, STACK_TOP - 0x1000)
            self.uc.reg_write(A.UC_ARM64_REG_X30, RET)
            try:
                self.uc.emu_start(f, RET, count=500_000_000)
            except UcError as e:
                self.bad = (
                    self.bad
                    or f"emulation error {e} at {self.uc.reg_read(A.UC_ARM64_REG_PC):#x}"
                )
            if self.bad:
                break
            if self.uc.reg_read(A.UC_ARM64_REG_PC) != RET:
                self.bad = "the constructor did not return"
        return self, self.out.decode("utf8", "replace")


def words_of(h):
    al = {}
    for a, o, n in re.findall(r"\{ (0x[0-9a-f]+), \{ ([^}]*) \}, \{ ([^}]*) \} \}", h):
        for k, (x, y) in enumerate(zip(o.split(","), n.split(","))):
            al[int(a, 16) + k] = (int(x, 16), int(y, 16))
    return al


def assemble(d, name, src):
    s = d / (name + ".s")
    o = d / (name + ".o")
    s.write_text(".syntax unified\n.cpu cortex-a15\n.text\n" + src)
    sp.run(["clang", "-target", "arm-none-eabi", "-c", s, "-o", o], check=True)
    with o.open("rb") as f:
        e = ELFFile(f)
        assert not e.get_section_by_name(".rel.text")
        return e.get_section_by_name(".text").data()


def compute(requests, variants):
    src = bytearray()
    for k, w, h, pan, asp in requests:
        fn = 0x300000 + 0x1000 * k
        src += struct.pack("<IIHHBBH", fn + 1, fn + 0x201, w, h, pan, asp, 0)
    assert 0 < len(requests) < 1024
    code = f"""
.arm
 add r0,pc,#1
 bx r0
.thumb
 ldr sp,=0x3f00000
 ldr r4,=0x2000000
 ldr r5,=0x2100000
 movw r6,#{len(requests)}
 sub sp,#16
loop:
 ldrb r0,[r4,#12]
 ldrb r1,[r4,#13]
 ldr r12,[r4]
 blx r12
 str r0,[sp]
 str r0,[r5,#8]
 movs r0,#0
 str r0,[sp,#4]
 str r5,[sp,#8]
 ldr r1,[r4,#8]
 ldrb r2,[r4,#12]
 ldrb r3,[r4,#13]
 ldr r12,[r4,#4]
 blx r12
 add r4,#16
 add r5,#12
 subs r6,#1
 bne loop
 ldr r0,=0x56444631
 str r0,[r5]
done:
 wfi
 b done
.ltorg
"""
    with tempfile.TemporaryDirectory() as td:
        d = Path(td)
        args = [
            qemu,
            "-M",
            "none",
            "-cpu",
            "cortex-a15",
            "-m",
            "64M",
            "-display",
            "none",
            "-nic",
            "none",
            "-nodefaults",
        ]

        def put(addr, b):
            p = d / f"b{addr:x}"
            p.write_bytes(b)
            args.extend(
                ["-device", f"loader,file={p.name},addr={addr:#x},force-raw=on"]
            )

        put(0x100000, assemble(d, "entry", code))
        put(0x2000000, src)
        for i, (a, b) in enumerate(variants):
            put(0x300000 + 4096 * i, a)
            put(0x300200 + 4096 * i, b)
        args += [
            "-device",
            "loader,addr=0x100000,cpu-num=0",
            "-qmp",
            "unix:v.sock,server=on,wait=off",
        ]
        proc = sp.Popen(args, cwd=d, stderr=sp.PIPE)
        try:
            for _ in range(220):
                if proc.poll() != None:
                    raise RuntimeError(proc.stderr.read())
                if (d / "v.sock").exists():
                    break
                time.sleep(0.012)
            with socket.socket(socket.AF_UNIX) as s:
                s.settimeout(4)
                s.connect(str(d / "v.sock"))
                fp = s.makefile("rb")
                fp.readline()

                def cmd(name, **kw):
                    s.sendall(
                        json.dumps({"execute": name, "arguments": kw}).encode() + b"\n"
                    )
                    while True:
                        a = json.loads(fp.readline())
                        if "error" in a:
                            raise RuntimeError(a)
                        if "return" in a:
                            return a["return"]

                cmd("qmp_capabilities")
                for _ in range(32):
                    time.sleep(0.015)
                    cmd(
                        "pmemsave",
                        val=0x2100000,
                        size=len(requests) * 12 + 4,
                        filename="out",
                    )
                    out = (d / "out").read_bytes()
                    if out[-4:] == struct.pack("<I", 0x56444631):
                        break
                else:
                    raise RuntimeError(
                        cmd(
                            "human-monitor-command",
                            **{"command-line": "info registers"},
                        )
                    )
                cmd("quit")
        finally:
            if proc.poll() == None:
                proc.terminate()
            proc.wait(timeout=4)
    rows = []
    for i, (mode, w, h, pan, asp) in enumerate(requests):
        x, y, dw, dh, ft = struct.unpack_from("<hhHHI", out, 12 * i)
        rows.append(
            dict(
                path=mode,
                out=[w, h],
                panel=pan,
                aspect=asp,
                fit=ft,
                rect=[x, y, dw, dh],
            )
        )
    return rows


sd = Path("windows/tools/camera_tests/CT6_memory_read_check/helper_fx2/sdboot")
archive = HERE / "Sony-FX2-Open-Gate-Loader-v4-Quiet-HDMI-Lab.zip"
with ZipFile(archive) as z:

    def get(n):
        return z.read(str(Path(archive.stem) / sd / n))

    pins = json.loads(get("fx2boot_pins.json"))
    libs = {}
    for tag in ("S16", "S17", "E16", "E17", "V16", "V17"):
        name = "libJit_fx2_" + tag + ".so"
        libs[tag] = get(name)
        assert hashlib.sha256(libs[tag]).hexdigest() == pins["files"][name]["sha256"]
    allowed = {}
    for k, f in [("S", "lcd32dsq"), ("E", "dsq32")]:
        path = sd.parent.parent / "helper" / ("expected_words_" + f + "_fx2_v1.h")
        allowed[k] = words_of(z.read(str(Path(archive.stem) / path)).decode())
allowed["V"] = {0x1F9E9D: (209, 224), 0x1F9EF0: (0, 2), 0x1FA340: (7, 3)}


def run(cp, tag, expect="DONE:", **kw):
    r, t = Run(libs[tag], cp, allowed[tag[0]], **kw).go()
    assert not r.bad and expect in t, (tag, r.bad, t[-600:])
    return r.n_writes


def routines(cp):
    return cp.read(0x1F9E98, 0xA0), cp.read(0x1FA328, 0x104)


cp = CpMem()
assert run(cp, "V17", "NOTHING TO DO") == 0
assert run(cp, "V16", "nothing is written") == 0
images = [routines(cp)]
for cycle in range(2):
    for tag in ["S16", "E16"]:
        run(cp, tag)
    before = set(cp.changed())
    images.append(routines(cp))
    assert run(cp, "V16") == 3
    assert set(cp.changed()) - before == set(allowed["V"])
    assert run(cp, "V16", "NOTHING TO DO") == 0
    images.append(routines(cp))
    assert run(cp, "V17") == 3 and set(cp.changed()) == before
    assert run(cp, "V17", "NOTHING TO DO") == 0
    for tag in ["E17", "S17"]:
        run(cp, tag)
    assert not cp.changed()
    images.append(routines(cp))
print("PASS two display apply/restore cycles, stock bytes restored")
requests = [
    (k, w, h, p, a)
    for k in range(len(images))
    for w, h in [(1920, 1080), (3840, 2160)]
    for p in range(3)
    for a in range(6)
]
rows = compute(requests, images)
idx = {(r["path"], *r["out"], r["panel"], r["aspect"]): r["rect"] for r in rows}
for w, h in [(1920, 1080), (3840, 2160)]:
    full = [0, 0, w, h]
    target = [(w - 3 * h // 2) // 2, 0, 3 * h // 2, h]
    for k in (2, 5):
        assert idx[k - 1, w, h, 2, 2] == full
        assert idx[k, w, h, 2, 2] == target
        for p in range(3):
            for a in range(6):
                assert idx[k + 1, w, h, p, a] == idx[0, w, h, p, a]
                if (p, a) != (2, 2):
                    assert idx[k, w, h, p, a] == idx[k - 1, w, h, p, a], (k, w, p, a)
        assert idx[k + 1, w, h, 2, 2] == full
    print("PASS QEMU", w, h, "C1 on", target, "C1 off", full)
print("PASS", len(rows), "QEMU fit and aspect calculations")

# An unknown site or mismatched layout routine must stop the entire step.
# A lost transfer must roll back earlier writes in the same transaction.
guards = [0x1F9E98, 0x1F9EA0, 0x1F9EC4, 0x1FA328, 0x1FA338, 0x1FA344, 0x1FA376]
for step in ("V16", "V17"):
    cp = CpMem()
    for tag in ("S16", "E16"):
        run(cp, tag)
    if step == "V17":
        run(cp, "V16")
    for address in guards + list(allowed["V"]) + ([0x1FA164] if step == "V16" else []):
        saved = cp.read(address, 1)
        cp.write(address, bytes([saved[0] ^ 128]))
        assert run(cp, step, "nothing is written") == 0
        cp.write(address, saved)
    for loss in (1, 2, 3):
        prior = {a: cp.read(a, 1) for a in allowed["V"]}
        run(cp, step, "NOT DONE:", lose=loss)
        assert all(cp.read(a, 1) == b for a, b in prior.items())
    print(
        "PASS", step, "foreign bytes refused and each of three lost writes rolled back"
    )
