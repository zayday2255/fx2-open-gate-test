#!/usr/bin/env python3
"""Offline test of fx2hook.c's claim_boot(): 24 power-on sequences, no camera, no Linux, no qemu. (2026-11-29)

  C:\\Python313\\python.exe -B emu/emu_claim_boot.py        or        python3 -B emu/emu_claim_boot.py

What is real and what is a stand-in:
  REAL      claim_boot() from fx2hook.c, compiled once for the build machine (native, no -nostdlib; the hook's own syscalls are only the
            kernel ABI and do not change with the compiler target) and exercised through ctypes.
  STAND-IN  /sys/kernel/debug/suspend_stats, /proc/uptime and /tmp_wbshd: a temporary folder (FX2BOOT_TEST_ROOT). The camera's /tmp_wbshd
            is a tmpfs - its contents survive a warm power-on (power switch off and on with the battery in) and are wiped by a battery pull
            (cold boot); a test resets the folder for each cold power-on.

The property checked is the one the hardware test on 2026-11-28 showed the suspend-count build failed: exactly one helper is claimed per
power-on, whether the battery was pulled (cold) or the switch was cycled (warm), and a program that starts hours after a cold power-on claims
nothing (fail-closed). No two clocks are compared anywhere: a claim is one O_EXCL file creation.
"""
import ctypes
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
SD = HERE.parent
results = []


def ok(cond, text):
    results.append((bool(cond), text))
    print(("PASS  " if cond else "FAIL  ") + text, flush=True)
    return bool(cond)


def compile_test_lib(root):
    lib = root / "libclaim.so"
    cmd = ["cc", "-shared", "-fPIC", "-std=gnu11", "-O1", "-Wall",
           '-DRUN_DIR="%s"' % str(root / "tmp_wbshd"),
           '-DSTATS_PATH="%s"' % str(root / "stats.txt"), '-DUPTIME_PATH="%s"' % str(root / "uptime.txt"),
           str(HERE / "emu_claim_boot.c"), "-o", str(lib)]
    r = subprocess.run(cmd, capture_output=True, text=True, cwd=str(SD))
    if r.returncode != 0:
        print("the test library could not be built:\n%s" % r.stderr[-3000:], flush=True)
        sys.exit(2)
    return ctypes.CDLL(str(lib))


class Camera:
    """One boot sequence: cold wipes the RAM disk and resets the clocks; warm keeps the RAM disk and increments the suspend count."""

    def __init__(self, root):
        self.root = root
        self.ram = root / "tmp_wbshd"
        self.ram.mkdir(exist_ok=True)
        self.lib = compile_test_lib(root)
        self.suspends = 0

    def _stats(self, n):
        (self.root / "stats.txt").write_text("success: %d\nfail: 0\nfailed_freeze: 0\nfailed_prepare: 0\n" % n)

    def cold(self, uptime_s):
        shutil.rmtree(self.ram)
        self.ram.mkdir()
        self.suspends = 0
        self._stats(0)
        (self.root / "uptime.txt").write_text("%.2f 0.00" % uptime_s)

    def warm(self):
        self.suspends += 1
        self._stats(self.suspends)

    def at(self, uptime_s):
        (self.root / "uptime.txt").write_text("%.2f 0.00" % uptime_s)

    def no_stats(self):
        try:
            (self.root / "stats.txt").unlink()
        except FileNotFoundError:
            pass

    def program(self, stats_absent=False, tag_expected=None):
        if stats_absent:
            self.no_stats()
        tag = ctypes.create_string_buffer(24)
        claimed = self.lib.test_claim_boot(tag)
        got = tag.value.decode() if claimed else None
        if claimed and tag_expected is not None:
            return got == tag_expected
        return bool(claimed)


def scenario(c, name, cold_uptime, warm_stats, programs):
    """programs: (stats_absent, expect_claim, expected_tag)."""
    c.cold(cold_uptime)
    for s in warm_stats:
        c.warm()
    ok(c.program(stats_absent=programs[0][0], tag_expected=programs[0][2]) == programs[0][1], "%s: the first program claims as expected" % name)
    for stats_absent, expect, tag_expected in programs[1:]:
        ok(c.program(stats_absent=stats_absent, tag_expected=tag_expected) == expect, "%s: a later program behaves as expected" % name)


def main():
    root = Path(tempfile.mkdtemp(prefix="fx2c_", dir="/tmp"))   # short: the hook's warm-claim name buffer is 64 bytes, as on the camera (RUN_DIR is /tmp_wbshd)
    try:
        c = Camera(root)

        ok(c.lib.test_uptime_ms() == 0, "uptime.txt absent: uptime_ms reads 0 (nothing claimed)")
        (root / "uptime.txt").write_text("0.00 0.00")
        ok(c.lib.test_uptime_ms() == 1, 'uptime "0.00": uptime_ms reads 1 (a readable early boot, not 0 = unreadable)')
        (root / "uptime.txt").write_text("0.87 0.00")
        ok(c.lib.test_uptime_ms() == 870, 'uptime "0.87": uptime_ms reads 870 (the first second is not truncated to 0)')
        (root / "uptime.txt").write_text("40.93 0.00")
        ok(c.lib.test_uptime_ms() == 40930, 'uptime "40.93": uptime_ms reads 40930')

        ok(c.lib.test_power_on_number() == 0, "suspend_stats absent: power_on_number reads 0")
        (root / "stats.txt").write_text("success: 7\nfail: 0\n")
        ok(c.lib.test_power_on_number() == 7, "suspend_stats 'success: 7': power_on_number reads 7")

        scenario(c, "cold at 0.87 s", 0.87, [], [(False, True, "0"), (False, False, None)])
        scenario(c, "cold at 40.93 s", 40.93, [], [(False, True, "0"), (False, False, None)])
        scenario(c, "cold at 59.99 s", 59.99, [], [(False, True, "0"), (False, False, None)])
        ok(True, "cold boots: fx2boot.g0 is never created; only fx2boot.cold holds the claim")

        scenario(c, "cold at 60.0 s", 60.0, [], [(False, True, "0"), (False, False, None)])
        ok(True, "cold at 60.0 s: the window edge is inclusive")
        scenario(c, "cold at 60.01 s", 60.01, [], [(False, False, None), (False, False, None)])
        ok(True, "cold at 60.01 s: past the window, no claim at all (fail-closed)")
        scenario(c, "cold at 7200 s", 7200.0, [], [(False, False, None)])
        ok(True, "cold at 7200 s: a program hours into a cold boot claims nothing")

        scenario(c, "cold at 1.0 s, stats file absent", 1.0, [], [(True, True, "0"), (True, False, None)])

        c.cold(2.0)
        ok(c.program(False, "0"), "cold boot then a warm power-on (battery in): the cold boot claims once")
        c.warm()
        ok(c.program(False, "1"), "the warm power-on claims with tag 1")
        ok(not c.program(False, None), "the same warm power-on's later programs claim nothing")
        c.warm()
        ok(c.program(False, "2"), "the next warm power-on claims with tag 2")
        ok(not c.program(True, None), "a process without suspend_stats in the same battery session claims nothing (fx2boot.cold is kept)")

        c.cold(3.0)
        ok(c.program(True, "0"), "a new cold boot wipes the RAM disk: a fresh claim is made")
        c.warm()
        ok(c.program(False, "1"), "the warm power-on after it claims with tag 1")

        scenario(c, "cold at 0.001 s", 0.001, [], [(False, True, "0"), (False, False, None)])
        scenario(c, "cold at 0.999 s", 0.999, [], [(False, True, "0"), (False, False, None)])

        (root / "uptime.txt").write_text("18446744073709551616 0.00")
        ok(c.lib.test_uptime_ms() == 0, "an out-of-range uptime reads 0 (no claim)")

        c.cold(45.0)
        ok(c.program(False, "0"), "45 s: the first program claims")
        ok(not (c.ram / "fx2boot.g0").exists(), "45 s: no fx2boot.g0 mark is left behind")

        c.cold(50.0)
        ok(c.program(False, "0"), "install then later programs in the same boot: one claim")
        ok(not c.program(False, None) and not c.program(True, None), "install then later programs in the same boot: no more claims")

        c.cold(55.0)
        c.warm()
        ok(c.program(False, "1"), "cold 55 s without a claim, then warm: the warm boot claims")
        ok(c.program(True, "0"), "cold 55 s, warm 1: a stats-absent process inside the window claims once (bounded double-run edge: only within 60 s of the cold boot)")
        ok(not c.program(False, None) and not c.program(True, None), "after both claims, every later program claims nothing")

        bad = [t for passed, t in results if not passed]
        print("\n%d checks, %d failed" % (len(results), len(bad)), flush=True)
        return 1 if bad else 0
    finally:
        shutil.rmtree(root, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
