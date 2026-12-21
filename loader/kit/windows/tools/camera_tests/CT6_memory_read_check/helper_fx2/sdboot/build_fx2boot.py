"""Build the FX2 1.01 start-up loader ("sdboot") and its kit steps. Offline; nothing is sent anywhere. (2026-11-28)

  C:\\Python313\\python.exe -B build_fx2boot.py [--regen]

What it makes, in this folder:
  fx2boot_mp_gen.c            the kit's level 18/19/20 (helper/readcheck.c) for a process OUTSIDE the camera application: readcheck.c with
                              the exact text changes listed in MP_EDITS below, each of which must match exactly once. It is written once and
                              kept (readcheck.c is shared with other kits and changes); --regen makes it again from today's readcheck.c.
  libJit_fx2_X18 / X19 / X20  that source at level 18 (read-only), 19 (apply) and 20 (put back), with the encoder design of the kit's L19 / L20
  fx2cp.so                    fx2cp.c: the three coprocessor-transfer functions for a process of its own (soname libsencore.so)
  fx2boot_manifest.h          the build's name, the helper's files with size and SHA-256, the plans
  fx2hook.so                  fx2hook.c: the start-up hook (it holds the manifest)
  fx2boot_hookfile.h          the hook's own size and SHA-256, for the install step
  put/*.h, libJit_fx2_W<n>.so the kit steps: W1.. bring one piece of one file to the camera's RAM disk; W30 run now (RAM only); W40 install,
                              W41 uninstall, W42 status; W50.. choose a plan (RAM); W58 / W59 off switch
  fx2boot_pins.json           every kit step with its file, SHA-256, size and one-line description (fx2_run.py holds the same pins)
The step libraries the helper runs (check, L13, H5, P5, L5, L16, S16) are the kit's own files from ..; their SHA-256 must be the kit's pins.
The compiler is the kit's (zig cc, work\\venv_zig), with the kit's flags.
"""
import hashlib
import json
import os
import struct
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
BASELINE = HERE / "baseline"                        # binary steps of the proven 47d3bce loader
BASELINE_PINS = json.loads((BASELINE / "sha256.json").read_text(encoding="utf8"))
KIT = HERE.parent                                  # helper_fx2
HELPER = KIT.parent / "helper"
ROOT = KIT.parents[2]                              # a7iv_map, or the published tools folder
# The compiler: the author's venv under the map by default; ZIG_CC overrides it (a plain zig cc on any platform gives the same bytes).
ZIG = (os.environ["ZIG_CC"].split() if os.environ.get("ZIG_CC") else
       [str(ROOT / "work/venv_zig/Scripts/python.exe"), "-m", "ziglang", "cc"])
DEV = ROOT / "work/extracted/fx2_101/0700_part_image/dev"
BUILD = "fx2boot_playkeys_v4h"
LIMIT = 65520                                      # the largest library the service file-write command takes
CHUNK = 56000                                      # bytes of a file one carrier step holds
FLAGS = ["-target", "aarch64-linux-gnu", "-std=gnu11", "-O1", "-Wall", "-Wextra", "-Werror", "-fPIC", "-shared", "-nostdlib", "-ffreestanding",
         "-fno-stack-protector", "-fno-builtin", "-fno-asynchronous-unwind-tables", "-Wl,--no-undefined", "-Wl,-z,now", "-g0", "-s",
         "-Wl,-z,max-page-size=4096"]
MP_DESIGN_H = "expected_mp_ogfile2560_hs_s_fx2_v2.h"       # the kit's L19
# X22: the kit's K19 (the 5.7K encoder side, 300 Mbps, MP4 headers at 5760x3840) built for a process outside the camera application.
# Its own design header, so it never shares a table with X19's 4K one (382 sites here against 151).
MP_DESIGN57_H = "expected_mp_ogfile57r300m1_fx2_v4.h"     # the kit's K19
# X24 / X25 (2026-12-07, LOCAL): the public kit's 6.9K encoder step C19 / C20 (6912x2880, 300 Mbps) for a process outside the camera
# application. Its header is rebuilt from K19's by FX2_Report/emu/og69/step/make_mp69.py (the public og_beyond57k method); built at
# levels 19/20 it gives the public C19 / C20 byte for byte, so the design is the public one.
MP_DESIGN69_H = "expected_mp_ogfile69r300m1_fx2_v4.h"
KIT_STEPS = ("L13", "H5", "P5", "L5", "L16", "S16", "K5", "J5", "K16", "E16", "R16", "C16", "M5", "M16", "I16", "G16", "B16",
             "R17", "C17",
             "E17", "S17", "K17", "K6", "L14",
             "O16", "O17", "O18", "O19")   # E17..L14: 2026-12-08 (LOCAL, og69/keytrigger): the gate put-back for the C1 toggle; the kit's own libraries the helper runs (R17 / C17, 2026-12-08: the colour put-back, colour_back in fx2boot.sh)
# The `check` plan is X21 alone: the kit's read-only check built to run from outside the camera application (GitHub issue #16). It
# replaces "check X18", which said NOT READY from outside because the check looked for libmpr.so in its own process. X18 is kept in the
# build (the encoder side's read-only verdict on its own), but no plan uses it.
# og57 / og57pal are the kit's 5.7K plans (5760x3840, 300 Mbps on the 100M and higher settings): the same order as fx2_apply.py's.
PLANS = {"check": "X21", "og2560": "L13 H5 L16 X19 S16", "og2560pal": "L13 P5 L16 X19 S16", "squeeze": "X20 L13 L5 S16",
         "og57": "L13 K5 K16 X22 S16", "og57pal": "L13 J5 K16 X22 S16",
         # 2026-12-02: the De-Squeeze Display menu (kit 1.0, U37, dsqmenu_fx2_v1) added to each open-gate plan as the last step.
         # fx2_apply.py --dsq-menu: "U37 drives the preview lines S16 sets up, so with --dsq-menu it goes last, after S16".
         "og2560dsq": "L13 H5 L16 X19 S16 U37", "og2560paldsq": "L13 P5 L16 X19 S16 U37",
         "og57dsq": "L13 K5 K16 X22 S16 U37", "og57paldsq": "L13 J5 K16 X22 S16 U37",
         # 2026-12-04: 5.7K with the viewfinder at its true 3:2 shape (E16, dsq32_fx2_v1, public repo 8564d97): E16 sets S16's De-Squeeze
         # Display 1.3x words to 3:2, so with 1.3x set both screens show the whole frame unsqueezed. Display only. E16 goes after S16.
         "og57evf": "L13 K5 K16 X22 S16 E16", "og57palevf": "L13 J5 K16 X22 S16 E16",
         # 2026-12-06 (LOCAL draft): og57evf + ARRI LogC4 in place of S-Log3 (R16, logc4_fx2_v1, FX2_Report/emu/logc4). R16 goes last.
         "og57evflogc4": "L13 K5 K16 X22 S16 E16 R16",
         # 2026-12-07 (LOCAL): og57evflogc4 + ARRI Wide Gamut 4 in place of S-Gamut3.Cine (C16, awg4_fx2_v1, FX2_Report/emu/awg4). C16 goes last.
         "og57evflc4awg4": "L13 K5 K16 X22 S16 E16 R16 C16",
         # 2026-12-08 (LOCAL, FX2_Report/emu/og69/osd/mode): og57evflc4awg4, then the mode probe X28 (30 s; fx2boot.sh runs it after the plan)
         "og57lc4probe": "L13 K5 K16 X22 S16 E16 R16 C16",
         # 2026-12-08 (LOCAL, FX2_Report/emu/og69/sdsettings/DESIGN_CARDSEL.md): FX2BOOT/SETTINGS.TXT on the card picks the steps (X29 reads
         # it; fx2boot.sh's cardsel block: gate 57k/off, log logc4/slog3, gamut awg4/sgamut3cine; defaults = og57evflc4awg4; errors = stock)
         "cardsel": "X29",
         # 2026-12-10 (LOCAL, FX2_Report/emu/loader_dsq): keysdsq = cardsel's trigger=keys baked in (no card, no SETTINGS.TXT): gate=57k
         # (C1 = open gate + AF-keeping de-squeeze, U37), LogC4+AWG4 on C2, RED on C3. C1 fires on a double-tap then a 2 s hold (X31 v5).
         # STEPS is cosmetic: key_mode (fx2boot.sh) does everything and exits before the step loop.
         "keysdsq": "X31",
         # Playback only; the combined plan below puts playback back before entering the recording gate.
         "play57": "X36 X22 X32 X33",
         "playkeys": "X36 X23",
         # 2026-12-07 (LOCAL, FX2_Report/emu/og69): 6.9K (6912x2880, public og69: M5/M16 = public C5/C16, X24 = public C19 outside the
         # application). "-X23" = the 5.7K design's put-back first, allowed to refuse (fx2boot.sh). NOT YET RUN ON AN FX2.
         "og69": "-X23 L13 M5 M16 X24 S16 B16", "og69lc4awg4": "-X23 L13 M5 M16 X24 S16 B16 R16 C16",
         # the menu plans: X26 reads Sony's De-Squeeze Display at power-on: 2.0x = 6.9K, Off / 1.3x = 5.7K (fx2boot.sh select)
         "menu": "X26", "menulc4awg4": "X26",
         # menuall: as menu, plus the PP-menu colour steps (I16 LogC4 on S-Log2, G16 AWG4 on S-Gamut3; S-Log3 / S-Gamut3.Cine stay stock)
         "menuall": "X26"}     # as fx2boot.sh
PAYLOAD = ("fx2boot.sh", "fx2boot_coldboot.sh", "fx2cp.so", "fx2hook.so", "libJit_fx2_X21.so", "libJit_fx2_X18.so", "libJit_fx2_X19.so", "libJit_fx2_X20.so",
           "libJit_fx2_X22.so", "libJit_fx2_X23.so", "libJit_fx2_L13.so", "libJit_fx2_H5.so", "libJit_fx2_P5.so", "libJit_fx2_L5.so", "libJit_fx2_L16.so",
           "libJit_fx2_S16.so", "libJit_fx2_K5.so", "libJit_fx2_J5.so", "libJit_fx2_K16.so", "libJit_fx2_U37.so", "libJit_fx2_E16.so", "libJit_fx2_R16.so", "libJit_fx2_C16.so",
           "libJit_fx2_X24.so", "libJit_fx2_X25.so", "libJit_fx2_X26.so", "libJit_fx2_M5.so", "libJit_fx2_M16.so", "libJit_fx2_I16.so", "libJit_fx2_G16.so", "libJit_fx2_B16.so",
           "libJit_fx2_X27.so",      # 2026-12-08 (LOCAL): the power-on message, last so the carriers before it keep their numbers
           "libJit_fx2_X28.so",      # 2026-12-08 (LOCAL): the mode probe (og57lc4probe only), after X27 for the same reason: new carrier W84
           # 2026-12-08 (LOCAL, FX2_Report/emu/og69/putback): the colour put-back steps (the kit's R17 / C17), last: new carriers W85, W86
           "libJit_fx2_R17.so", "libJit_fx2_C17.so",
           # 2026-12-08 (LOCAL, FX2_Report/emu/og69/sdsettings): the power-on card check (og57lc4probe only), last: new carrier W87
           "libJit_fx2_X29.so",
           # 2026-12-08 (LOCAL, FX2_Report/emu/og69/keyprobe): the button probe (plan cardsel with probe=keys), last: new carrier W88
           "libJit_fx2_X30.so",
           # 2026-12-08 (LOCAL, FX2_Report/emu/og69/keytrigger): the key watcher (plan cardsel with trigger=keys), last: new carrier W89
           "libJit_fx2_X31.so",
           # 2026-12-08 (LOCAL, og69/keytrigger): the kit's gate put-back steps for the C1 toggle (with X23), last: new carriers W90..W94
           "libJit_fx2_E17.so", "libJit_fx2_S17.so", "libJit_fx2_K17.so", "libJit_fx2_K6.so", "libJit_fx2_L14.so",
           # 2026-12-10 (LOCAL, FX2_Report/emu/red): C3 = RED Log3G10 + REDWideGamutRGB (O16 O18) and its put-back (O17 O19), last: new carriers
           # W95..W98 (the last four of the W80..W98 overflow range)
           "libJit_fx2_O16.so", "libJit_fx2_O17.so", "libJit_fx2_O18.so", "libJit_fx2_O19.so",
           "libJit_fx2_X32.so", "libJit_fx2_X33.so", "libJit_fx2_X34.so", "libJit_fx2_X35.so", "libJit_fx2_X36.so",
           "libJit_fx2_X37.so", "libJit_fx2_X38.so", "libJit_fx2_X39.so", "libJit_fx2_V16.so", "libJit_fx2_V17.so")
CTL = (("W30", "MODE_RUN", None, "RAM only: start the start-up loader's helper once, now, from the RAM copy (the chosen plan); no flash is written"),
       ("W40", "MODE_INSTALL", None, "FLASH: install the start-up loader (copies its checked files to /etc/fx2boot and writes /etc/ld.so.preload)"),
       ("W41", "MODE_UNINSTALL", None, "FLASH: uninstall the start-up loader (removes /etc/ld.so.preload first, then /etc/fx2boot and earlier research builds' files)"),
       ("W42", "MODE_STATUS", None, "read-only: status of the start-up loader (what is installed, the plan, the helper's last report)"),
       ("W50", "MODE_PLAN", "check", "RAM only: choose the helper's plan: check (read-only: reads the coprocessor and encoder sites from outside the camera application)"),
       ("W51", "MODE_PLAN", "og2560", "RAM only: choose the helper's plan: og2560 (the 3840x2560 open gate, 23.98p/24p: L13 H5 L16 X19 S16)"),
       ("W52", "MODE_PLAN", "og2560pal", "RAM only: choose the helper's plan: og2560pal (the 3840x2560 open gate on a PAL-set camera, 25p: L13 P5 L16 X19 S16)"),
       ("W53", "MODE_PLAN", "squeeze", "RAM only: choose the helper's plan: squeeze (the squeezed open gate: X20 L13 L5 S16)"),
       ("W54", "MODE_PLAN", "og57", "RAM only: choose the helper's plan: og57 (5.7K, 5760x3840 at 300 Mbps on the 100M+ settings, 23.98p/24p: L13 K5 K16 X22 S16)"),
       ("W55", "MODE_PLAN", "og57pal", "RAM only: choose the helper's plan: og57pal (5.7K on a PAL-set camera, 25p: L13 J5 K16 X22 S16)"),
       ("W58", "MODE_OFF", None, "FLASH (one empty file): switch the start-up hook off (/etc/fx2boot/off)"),
       ("W59", "MODE_ON", None, "FLASH: switch the start-up hook on again (removes /etc/fx2boot/off)"),
       ("W60", "MODE_PLAN", "og2560dsq", "RAM only: choose the helper's plan: og2560dsq (og2560 + the De-Squeeze Display menu dsqmenu_fx2_v1: L13 H5 L16 X19 S16 U37)"),
       ("W61", "MODE_PLAN", "og2560paldsq", "RAM only: choose the helper's plan: og2560paldsq (og2560pal + the De-Squeeze Display menu: L13 P5 L16 X19 S16 U37)"),
       ("W62", "MODE_PLAN", "og57dsq", "RAM only: choose the helper's plan: og57dsq (og57 + the De-Squeeze Display menu: L13 K5 K16 X22 S16 U37)"),
       ("W63", "MODE_PLAN", "og57paldsq", "RAM only: choose the helper's plan: og57paldsq (og57pal + the De-Squeeze Display menu: L13 J5 K16 X22 S16 U37)"),
       ("W64", "MODE_PLAN", "og57evf", "RAM only: choose the helper's plan: og57evf (og57 + the viewfinder at 3:2 through De-Squeeze Display 1.3x, E16: L13 K5 K16 X22 S16 E16)"),
       ("W65", "MODE_PLAN", "og57palevf", "RAM only: choose the helper's plan: og57palevf (og57pal + the viewfinder at 3:2, E16: L13 J5 K16 X22 S16 E16)"),
       ("W66", "MODE_PLAN", "og57evflogc4", "RAM only: choose the helper's plan: og57evflogc4 (og57evf + ARRI LogC4 in place of S-Log3, R16: L13 K5 K16 X22 S16 E16 R16)"),
       ("W67", "MODE_PLAN", "og57evflc4awg4", "RAM only: choose the helper's plan: og57evflc4awg4 (og57evflogc4 + ARRI Wide Gamut 4 in place of S-Gamut3.Cine, C16: L13 K5 K16 X22 S16 E16 R16 C16)"),
       ("W68", "MODE_PLAN", "og69", "RAM only: choose the helper's plan: og69 (6.9K, 6912x2880 2.4:1 for 1.6x anamorphic lenses, 23.98p/24p; NOT YET RUN ON AN FX2: -X23 L13 M5 M16 X24 S16 B16)"),
       ("W69", "MODE_PLAN", "og69lc4awg4", "RAM only: choose the helper's plan: og69lc4awg4 (og69 + ARRI LogC4 + AWG4, R16 C16: -X23 L13 M5 M16 X24 S16 B16 R16 C16)"),
       ("W70", "MODE_PLAN", "menu", "RAM only: choose the helper's plan: menu (Sony's De-Squeeze Display picks at power-on: 2.0x = og69 6.9K, Off / 1.3x = og57evf 5.7K)"),
       ("W71", "MODE_PLAN", "menulc4awg4", "RAM only: choose the helper's plan: menulc4awg4 (as menu, with ARRI LogC4 + AWG4 on both: 2.0x = og69lc4awg4, Off / 1.3x = og57evflc4awg4)"),
       ("W72", "MODE_PLAN", "menuall", "RAM only: choose the helper's plan: menuall (De-Squeeze picks 2.0x = 6.9K / Off, 1.3x = 5.7K; Picture Profile picks the look: S-Log2 = LogC4, S-Gamut3 = AWG4, S-Log3 / S-Gamut3.Cine = stock; I16 G16)"),
       ("W73", "MODE_PLAN", "og57lc4probe", "RAM only: choose the helper's plan: og57lc4probe (og57evflc4awg4 with the read-only card check X29 first, then the mode probe X28: 30 s of the STILL/MOVIE words and a mode badge on the screen; X29, L13 K5 K16 X22 S16 E16 R16 C16, X28)"),
       ("W74", "MODE_PLAN", "cardsel", "RAM only: choose the helper's plan: cardsel (FX2BOOT/SETTINGS.TXT on the card picks at power-on, read by X29: gate=57k|off, log=logc4|slog3, gamut=awg4|sgamut3cine, probe=keys|off (keys: the button probe X30 after the plan, 74 s), trigger=power|keys (keys: nothing at power-on; hold C1 2 s in STILL = open gate, C2 = colour, C3 = RED Log3G10 + REDWideGamutRGB, hold again = back to stock; key watcher X31); no file = og57evflc4awg4; anything not understood = stock: L13 K5 K16 X22 S16 E16 + R16|R17 + C16|C17)"),
       # 2026-12-10 (LOCAL, FX2_Report/emu/loader_dsq): keysdsq = cardsel's trigger=keys baked in, no card. 2026-12-11: de-squeeze (U37) + double-tap dropped; C1 = 5.7K gate on a 2 s hold.
       ("W75", "MODE_PLAN", "keysdsq", "RAM only: choose the helper's plan: keysdsq (cardsel's trigger=keys baked in, no card / no SETTINGS.TXT: 5.7K open gate on C1, LogC4+AWG4 on C2, RED Log3G10 + REDWideGamutRGB on C3, each on a 2 s hold in STILL; hold again = back to stock; key watcher X31)"),
       ("W76", "MODE_PLAN", "play57", "RAM only: choose the helper's plan: play57 (isolated 5.7K playback: X36 mode guard, X22 K19, X32 PL19, X33 PL29; STILL only, never record; playback put-back X34 X35 X23)"),
       ("W77", "MODE_PLAN", "playkeys", "RAM only: choose the helper's plan: playkeys (guarded playback from STILL with four prerequisites, C1 recording gate, C2/C3 looks)"))

APP_HELPERS = r'''/* ---- FX2 start-up loader, "outside" build (helper_fx2/sdboot/build_fx2boot.py). This library does NOT run inside the camera application: it
 * finds the one process named APP_COMM and reaches that process's MP_LIB through /proc/<pid>/maps and /proc/<pid>/mem, where the kit's level
 * reads /proc/self/maps and this process's own memory. The av-cam.bin part (physical memory) and every rule of the level are the kit's. */
#define APP_COMM "im.elf"
static char app_maps[48], app_mem[48];
static i64 app_pid;
static int app_pm = -1;

/* `len` bytes of the camera application's memory at `addr`, through its memory file (pread64, number 67). */
__attribute__((noinline)) static int app_get(u64 addr, u8 *out, u32 len)
{
    return app_pm >= 0 && sc(67, app_pm, (i64)out, (i64)len, (i64)addr, 0, 0) == (i64)len;
}

static void app_path(char *dst, const char *pid, const char *tail)
{
    static const char head[] = TEST_ROOT "/proc/";
    u64 k = 0;
    for (u64 i = 0; head[i]; i++) dst[k++] = head[i];
    for (u64 i = 0; pid[i] && i < 11; i++) dst[k++] = pid[i];
    for (u64 i = 0; tail[i]; i++) dst[k++] = tail[i];
    dst[k] = 0;
}

/* 1 when exactly one process is named APP_COMM; app_pid, app_maps and app_mem are then set. */
static int app_find(void)
{
    static u8 d[4096];
    static char one[16];
    static const char want[] = APP_COMM;
    char p[48], c[24];
    int count = 0;
    i64 fd = sys_open("/proc", F_DIR, 0), n;
    if (fd < 0) return 0;
    while ((n = sc(NR_getdents64, fd, (i64)d, sizeof d, 0, 0, 0)) > 0)
        for (i64 q = 0; q < n; ) {
            const char *nm = (const char *)d + q + 19;
            u64 len = 0; int digits = 1;
            for (; nm[len]; len++) if (nm[len] < '0' || nm[len] > '9') digits = 0;
            if (digits && len > 0 && len < 12) {
                app_path(p, nm, "/comm");
                i64 cf = sys_open(p, F_RDONLY, 0);
                if (cf >= 0) {
                    i64 r = sys_read((int)cf, c, sizeof c - 1);
                    sys_close((int)cf);
                    if (r > 0 && c[r - 1] == '\n') r--;
                    int eq = r == (i64)(sizeof want - 1);
                    for (i64 k = 0; eq && k < r; k++) if (c[k] != want[k]) eq = 0;
                    if (eq) { if (!count) for (u64 k = 0; k <= len; k++) one[k] = nm[k]; count++; }
                }
            }
            q += *(const unsigned short *)(d + q + 16);
        }
    sys_close((int)fd);
    if (count != 1) return count > 1 ? -1 : 0;
    app_pid = 0;
    for (u64 k = 0; one[k]; k++) app_pid = app_pid * 10 + (one[k] - '0');
    app_path(app_maps, one, "/maps");
    app_path(app_mem, one, "/mem");
    return 1;
}

#if LEVEL == 18
/* The MP_LIB table against the camera application's memory: each entry is read through the memory file, then judged as mp_check judges one. */
static int app_lm_check(u64 lo, u64 hi, struct mp_tally *y)
{
    int all = 1;
    i64 pm = sys_open(app_mem, F_RDONLY, 0);
    if (pm < 0) { puts_("!! the camera application's memory file could not be opened "); putnum(pm); puts_("\n"); return 0; }
    app_pm = (int)pm;
    const struct mp_site *e = mp_lm;
    for (u64 i = 0; i < sizeof mp_lm / sizeof mp_lm[0]; i++, e++) {
        u8 got[16];
        if (e->len > 16 || e->off + e->len > hi - lo || !app_get(lo + e->off, got, e->len)) {
            puts_("  lm entry "); mp_putx(e->off); puts_(" !! could not be read from the camera application's memory\n"); y->other++; all = 0; continue;
        }
        mp_check("lm", e, 1, got, e->off, e->len, y);
    }
    sys_close((int)pm);
    app_pm = -1;
    return all;
}
#endif

'''
MP_LINE = '/* One line of /proc/self/maps: "start-end perms offset dev inode path". Taken when the path ends with /MP_LIB and the offset is 0. */'
LM_PASS1 = r'''/* Pass 1 for the MP_LIB table of the camera application: each entry's bytes are read through its memory file, then judged by mp_pass1 as one
 * entry is (as mp_ld_pass1 does for the data segment). Nothing is written. */
__attribute__((noinline)) static int app_lm_pass1(u64 lo, u64 hi, u32 *n_todo)
{
    const struct mp_site *e = mp_lm;
    for (u64 i = 0; i < sizeof mp_lm / sizeof mp_lm[0]; i++, e++) {
        u8 got[16];
        mp_do_lm[i] = 0;
        if (e->len > 16 || e->off + e->len > hi - lo) return mp_refuse("lm", e, "lies outside the range that may be read");
        if (!app_get(lo + e->off, got, e->len)) return mp_refuse("lm", e, "cannot be read from the camera application's memory");
        if (!mp_pass1("lm", e, 1, &mp_do_lm[i], got, e->off, e->len, -1, n_todo)) return 0;
    }
    return 1;
}

'''
MP_RUN = "static void mp_run(volatile u8 *av, int fd, int pm, u64 lo, u64 hi)\n{"
# (old text, new text, how many times the old text must occur)
MP_EDITS = (
    (MP_LINE, APP_HELPERS + MP_LINE, 1),
    ('static int mp_find_lib(u64 *lo, u64 *hi, char *perms)\n{\n    static u8 buf[4096];\n    static char line[512];\n'
     '    u64 n = 0; int found = 0, over = 0;\n    i64 fd = sys_open(TEST_ROOT "/proc/self/maps", F_RDONLY, 0);',
     'static int mp_find_lib(u64 *lo, u64 *hi, char *perms)\n{\n    static u8 buf[4096];\n    static char line[512];\n'
     '    u64 n = 0; int found = 0, over = 0;\n    i64 fd = sys_open(app_maps, F_RDONLY, 0);                 /* outside build: the camera application\'s list */', 1),
    ('static int mp_lm_is(u64 lo, const struct mp_site *e, const u8 *bytes)\n{\n    const volatile u8 *mem = (const volatile u8 *)lo;\n'
     '    for (u32 k = 0; k < e->len; k++) if (mem[e->off + k] != bytes[k]) return 0;\n    return 1;\n}',
     'static int mp_lm_is(u64 lo, const struct mp_site *e, const u8 *bytes)\n{\n    u8 got[16];                                             /* outside build: read back through the memory file */\n'
     '    if (e->len > 16 || !app_get(lo + e->off, got, e->len)) return 0;\n    return mp_eq(got, bytes, e->len);\n}', 1),
    (MP_RUN, LM_PASS1 + MP_RUN, 1),
    ('    if (!mp_pass1("lm", mp_lm, n_lm, mp_do_lm, (const volatile u8 *)lo, 0, hi - lo, -1, &n_todo)) return;',
     '    if (!app_lm_pass1(lo, hi, &n_todo)) return;', 1),
    ('    if (!mp_find_lib(&lo, &hi, perms)) puts_("!! " MP_LIB " is not in this process\'s list of mappings; nothing is written\\n");\n'
     '    else if (perms[0] != \'r\') puts_("!! the mapping of " MP_LIB " is not readable; nothing is written\\n");\n'
     '    else {\n'
     '        i64 pm = sys_open(TEST_ROOT "/proc/self/mem", F_RDWR, 0);\n'
     '        if (pm < 0) { puts_("!! /proc/self/mem open failed "); putnum(pm); puts_("; nothing is written\\n"); }\n'
     '        else {\n',
     '    if (app_find() != 1) { puts_("!! not exactly one process is named " APP_COMM " (see above); nothing is written\\n"); }\n'
     '    else if (!mp_find_lib(&lo, &hi, perms)) puts_("!! " MP_LIB " is not in the camera application\'s list of mappings; nothing is written\\n");\n'
     '    else if (perms[0] != \'r\') puts_("!! the mapping of " MP_LIB " is not readable; nothing is written\\n");\n'
     '    else {\n'
     '        i64 pm = sys_open(app_mem, F_RDWR, 0);\n'
     '        if (pm < 0) { puts_("!! the camera application\'s memory file could not be opened "); putnum(pm); puts_("; nothing is written\\n"); }\n'
     '        else {\n'
     '            app_pm = (int)pm;\n'
     '            puts_("outside build: the camera application is process "); putnum(app_pid); puts_("; its " MP_LIB " is reached through its memory file\\n");\n', 1),
    ('    if (!mp_find_lib(&lo, &hi, perms)) puts_("!! " MP_LIB " is not in this process\'s list of mappings\\n");\n'
     '    else {\n',
     '    if (app_find() != 1) { puts_("!! not exactly one process is named " APP_COMM " (see above)\\n"); }\n'
     '    else if (!mp_find_lib(&lo, &hi, perms)) puts_("!! " MP_LIB " is not in the camera application\'s list of mappings\\n");\n'
     '    else {\n'
     '        puts_("outside build: the camera application is process "); putnum(app_pid); puts_("\\n");\n', 1),
    ('        else { mp_check("lm", mp_lm, n_lm, (const u8 *)lo, 0, hi - lo, &lm); lm_read = 1; }     /* this process\'s own memory, inside that mapping only */',
     '        else lm_read = app_lm_check(lo, hi, &lm);                /* outside build: the camera application\'s memory, entry by entry */', 1),
    ('''    if (!mp_find_lib(&lo, &hi, perms) || perms[0] != 'r') { puts_("!! " MP_LIB " is not in this process's list of readable mappings; nothing is written\\n"); return 0; }
    for (u64 i = 0; i < sizeof mp_lm / sizeof mp_lm[0]; i++) {
        const struct mp_site *e = &mp_lm[i];
        if (e->off + e->len > hi - lo || !ad_eq(e->kind ? e->changed : e->stock, (const volatile u8 *)(lo + e->off), e->len))
            return ad_refuse(MP_LIB, e->off, "is not as the step " MP_DESIGN " leaves it");
    }''',
     '''    if (app_find() != 1 || !mp_find_lib(&lo, &hi, perms) || perms[0] != 'r') { puts_("!! " MP_LIB " is not in the camera application's readable mappings; nothing is written\\n"); return 0; }
    i64 pm = sys_open(app_mem, F_RDONLY, 0);
    if (pm < 0) { puts_("!! the camera application's memory is unreadable; nothing is written\\n"); return 0; }
    app_pm = (int)pm;
    for (u64 i = 0; i < sizeof mp_lm / sizeof mp_lm[0]; i++) {
        const struct mp_site *e = &mp_lm[i];
        u8 got[16];
        if (e->len > sizeof got || e->off + e->len > hi - lo || !app_get(lo + e->off, got, e->len) || !ad_eq(e->kind ? e->changed : e->stock, got, e->len)) {
            sys_close((int)pm); app_pm = -1;
            return ad_refuse(MP_LIB, e->off, "is not as the step " MP_DESIGN " leaves it");
        }
    }
    sys_close((int)pm); app_pm = -1;''', 1),
)

# ---- the read-only check (fx2read.c) for a process OUTSIDE the camera application: libJit_fx2_X21 (GitHub issue #16) -------------
# Inside the camera application the check reads libmpr.so where it is mapped in its own process. The loader's helper is a process of its
# own, so every libmpr.so site reads "NOT MAPPED" and the check says NOT READY on a stock camera (issue #16: X18 said READY in the same
# second). These edits point the same reads at the camera application's maps and memory - the pair X18 uses - and change nothing else:
# the same sites, the same guards, the same verdict rule, the same result file.
OUT_HELPERS = r'''/* ---- FX2 start-up loader, "outside" build of the read-only check (helper_fx2/sdboot/build_fx2boot.py, X21). Like the encoder levels'
 * outside build: this library does NOT run inside the camera application. The map list it reads is the camera application's, and the bytes
 * of a mapped library are read through that process's memory file, where the kit's check reads its own. The coprocessor part is unchanged. */
#define APP_COMM "im.elf"
#ifndef TEST_ROOT
#define TEST_ROOT ""                       /* fx2read.c has no host-test prefix; this build reads the camera's real paths */
#endif
static char app_maps[48], app_mem[48];
static i64 app_pid;
static int app_pm = -1;

/* `len` bytes of the camera application's memory at `addr`, through its memory file (pread64, number 67). A read, never a write. */
__attribute__((noinline)) static int app_get(u64 addr, u8 *out, u32 len)
{
    return app_pm >= 0 && sc(67, app_pm, (i64)out, (i64)len, (i64)addr, 0, 0) == (i64)len;
}

static void app_path(char *dst, const char *pid, const char *tail)
{
    static const char head[] = "/proc/";
    u64 k = 0;
    for (u64 i = 0; head[i]; i++) dst[k++] = head[i];
    for (u64 i = 0; pid[i] && i < 11; i++) dst[k++] = pid[i];
    for (u64 i = 0; tail[i]; i++) dst[k++] = tail[i];
    dst[k] = 0;
}

/* 1 when exactly one process is named APP_COMM; app_pid, app_maps and app_mem are then set. A caller outside the check treats 0 as
 * "no camera application" and -1 as "more than one" (as the write steps do: there would be no telling which is the camera). */
static int app_find(void)
{
    static u8 d[4096];
    static char one[16];
    static const char want[] = APP_COMM;
    char p[48], c[24];
    int count = 0;
    i64 fd = sys_open("/proc", F_DIR, 0), n;
    if (fd < 0) return 0;
    while ((n = sc(NR_getdents64, fd, (i64)d, sizeof d, 0, 0, 0)) > 0)
        for (i64 q = 0; q < n; ) {
            const char *nm = (const char *)d + q + 19;
            u64 len = 0; int digits = 1;
            for (; nm[len]; len++) if (nm[len] < '0' || nm[len] > '9') digits = 0;
            if (digits && len > 0 && len < 12) {
                app_path(p, nm, "/comm");
                i64 cf = sys_open(p, F_RDONLY, 0);
                if (cf >= 0) {
                    i64 r = sys_read((int)cf, c, sizeof c - 1);
                    sys_close((int)cf);
                    if (r > 0 && c[r - 1] == '\n') r--;
                    int eq = r == (i64)(sizeof want - 1);
                    for (i64 k = 0; eq && k < r; k++) if (c[k] != want[k]) eq = 0;
                    if (eq) { if (!count) for (u64 k = 0; k <= len; k++) one[k] = nm[k]; count++; }
                }
            }
            q += *(const unsigned short *)(d + q + 16);
        }
    sys_close((int)fd);
    if (count != 1) return count > 1 ? -1 : 0;
    app_pid = 0;
    for (u64 k = 0; one[k]; k++) app_pid = app_pid * 10 + (one[k] - '0');
    app_path(app_maps, one, "/maps");
    app_path(app_mem, one, "/mem");
    return 1;
}
'''

OUT_ID_OLD = ('    puts_("== identity: files of this process\\n");\n'
              '    for (u64 i = 0; i < sizeof id_files / sizeof id_files[0]; i++) {\n'
              '        char path[200]; path[0] = 0;\n'
              '        u64 at = mapped_at(id_files[i].name, 0, path, sizeof path);\n'
              '        puts_("file "); puts_(id_files[i].name);\n'
              '        if (!path[0]) { puts_("  NOT MAPPED in this process\\n"); n_other++; continue; }')
OUT_ID_NEW = ('    puts_("== identity: files of the camera application, process "); putnum(app_pid); puts_("\\n");\n'
              '    for (u64 i = 0; i < sizeof id_files / sizeof id_files[0]; i++) {\n'
              '        char path[200]; path[0] = 0;\n'
              '        u64 at = mapped_at(id_files[i].name, 0, path, sizeof path);\n'
              '        puts_("file "); puts_(id_files[i].name);\n'
              '        if (!path[0]) { puts_("  NOT MAPPED in the camera application\\n"); n_other++; continue; }')

OUT_MP_OLD = ('    puts_("== main-processor sites: libmpr.so in this process\\n");\n'
              '    for (u64 i = 0; i < sizeof lm_sites / sizeof lm_sites[0]; i++) {\n'
              '        const struct mp_site *e = &lm_sites[i];\n'
              '        u64 at = mapped_at("/libmpr.so", e->offset, 0, 0);\n'
              '        puts_("lm "); putaddr(e->offset);\n'
              '        if (!at || !mapped_at("/libmpr.so", e->offset + e->length - 1, 0, 0)) { puts_("  NOT MAPPED\\n"); n_other++; continue; }\n'
              '        puts_(" at "); putaddr(at);\n'
              '        mp_report(e, (const u8 *)at);\n'
              '    }')
OUT_MP_NEW = ('    puts_("== main-processor sites: libmpr.so in the camera application\\n");\n'
              '    for (u64 i = 0; i < sizeof lm_sites / sizeof lm_sites[0]; i++) {\n'
              '        const struct mp_site *e = &lm_sites[i];\n'
              '        u8 got[16];\n'
              '        u64 at = mapped_at("/libmpr.so", e->offset, 0, 0);\n'
              '        puts_("lm "); putaddr(e->offset);\n'
              '        if (!at || !mapped_at("/libmpr.so", e->offset + e->length - 1, 0, 0)) { puts_("  NOT MAPPED\\n"); n_other++; continue; }\n'
              '        if (e->length > 16 || !app_get(at, got, e->length)) { puts_("  !! cannot be read from the camera application\'s memory\\n"); n_other++; continue; }\n'
              '        puts_(" at "); putaddr(at);\n'
              '        mp_report(e, got);\n'
              '    }')

# (old text, new text, how many times the old text must occur)
OUT_EDITS = (
    ('static i64 sys_munmap(void *p, u64 len) { return sc(NR_munmap, (i64)p, (i64)len, 0, 0, 0, 0); }',
     'static i64 sys_munmap(void *p, u64 len) { return sc(NR_munmap, (i64)p, (i64)len, 0, 0, 0, 0); }\n\n' + OUT_HELPERS, 1),
    # the map list: the camera application's (its memory file is opened here too, for the two reads below)
    ('    maps_len = read_all("/proc/self/maps", maps, sizeof maps);',
     '    { int a_ = app_find();                                   /* outside build: the camera application\'s list of mappings */\n'
     '      if (a_ != 1) { app_say(a_); n_other++; }\n'
     '      else { app_pm = (int)sys_open(app_mem, F_RDONLY, 0); maps_len = read_all(app_maps, maps, sizeof maps); } }', 1),
    # app_say: placed here, where puts_ already exists (OUT_HELPERS sit before the output helpers)
    ('/* ------------------------------------------------------------------ B: identity of the files */',
     '/* ------------------------------------------------------------------ B: identity of the files */\n'
     '/* The line a map-list read that could not be made prints: which of the two reasons it was. */\n'
     'static void app_say(int found)\n'
     '{\n'
     '    if (found == 0) puts_("!! the camera application (a process named " APP_COMM ") was not found\\n");\n'
     '    else if (found < 0) puts_("!! more than one process is named " APP_COMM ": it is not known which one is the camera\\n");\n'
     '    else puts_("!! the camera application\'s list of mappings could not be read\\n");\n'
     '}', 1),
    (OUT_ID_OLD, OUT_ID_NEW, 1),
    (OUT_MP_OLD, OUT_MP_NEW, 1),
    ('    mp_part();',
     '    mp_part();\n'
     '    if (app_pm >= 0) { sys_close(app_pm); app_pm = -1; }', 1),
)

def sha(b):
    return hashlib.sha256(b).hexdigest()


def cc(args, out):
    if out.name in BASELINE_PINS and out.name not in ("libJit_fx2_X31.so", "libJit_fx2_X27.so"):
        b = (BASELINE / out.name).read_bytes()
        assert sha(b) == BASELINE_PINS[out.name], out.name
        out.write_bytes(b)
        return b
    r = subprocess.run(ZIG + args + ["-o", str(out)], capture_output=True, text=True, cwd=str(HERE))
    if r.returncode:
        raise SystemExit("STOP: the compiler failed for %s:\n%s\n%s" % (out.name, r.stdout[-3000:], r.stderr[-6000:]))
    for stray in (out.with_suffix(".lib"), out.with_suffix(".pdb")):
        stray.unlink(missing_ok=True)
    return out.read_bytes()


def elf_dyn(b):
    """DT_NEEDED names, soname, undefined and defined dynamic symbol names, init_array size."""
    e_phoff, = struct.unpack_from("<Q", b, 32)
    e_shoff, = struct.unpack_from("<Q", b, 40)
    e_phentsize, e_phnum, e_shentsize, e_shnum = struct.unpack_from("<HHHH", b, 54)
    phs = [struct.unpack_from("<IIQQQQQQ", b, e_phoff + i * e_phentsize) for i in range(e_phnum)]
    loads = [(p[3], p[2], p[5]) for p in phs if p[0] == 1]
    v2o = lambda va: next(va - v + o for v, o, n in loads if v <= va < v + n)
    dyn, needed = {}, []
    for p in phs:
        if p[0] == 2:
            for k in range(0, p[5], 16):
                tag, val = struct.unpack_from("<qQ", b, p[2] + k)
                if tag == 0:
                    break
                needed.append(val) if tag == 1 else dyn.setdefault(tag, val)
    st = v2o(dyn[5]) if 5 in dyn else None
    s = lambda o: b[st + o:b.index(b"\0", st + o)].decode()
    und, defd = [], []
    nsym = 0
    for i in range(e_shnum):
        sh = struct.unpack_from("<IIQQQQIIQQ", b, e_shoff + i * e_shentsize)
        if sh[1] == 11:
            nsym = sh[5] // 24
    if not nsym and 4 in dyn:
        nsym = struct.unpack_from("<I", b, v2o(dyn[4]) + 4)[0]
    if 6 in dyn:
        so = v2o(dyn[6])
        for i in range(1, nsym):
            name, info, other, shndx, value, size = struct.unpack_from("<IBBHQQ", b, so + i * 24)
            (und if shndx == 0 else defd).append(s(name))
    return {"needed": [s(o) for o in needed], "soname": s(dyn[14]) if 14 in dyn else None, "undefined": sorted(und), "defined": sorted(defd),
            "init_array": dyn.get(27, 0), "fini_array": dyn.get(28, 0)}


def check_freestanding(name, b, soname, needs=None):
    """The kit's rule for a library it sends: no import, one constructor, and no bigger than one file write. X21 is the exception
    that is not an exception at all: like the kit's own check it takes the three coprocessor calls from libsencore.so, which
    fx2cp.so stands in for, so `needs` names that one library and the three symbols."""
    d = elf_dyn(b)
    if needs:
        assert d["needed"] == [needs[0]] and d["undefined"] == sorted(needs[1]), "%s needs %s / imports %s" % (name, d["needed"], d["undefined"])
    else:
        assert not d["needed"] and not d["undefined"], "%s needs %s / imports %s" % (name, d["needed"], d["undefined"])
    assert d["soname"] == soname and d["init_array"] == 8 and not d["fini_array"], "%s: soname %s, init_array %d" % (name, d["soname"], d["init_array"])
    assert len(b) <= LIMIT, "%s is %d bytes: over the %d the camera's file-write command takes" % (name, len(b), LIMIT)


def c_bytes(b):
    return ", ".join("0x%02x" % x for x in b)


def main():
    regen = "--regen" in sys.argv
    sys.path.insert(0, str(KIT.parent))
    import fx2_run                                                         # the kit's pins
    gen = HERE / "fx2boot_mp_gen.c"
    src = HELPER / "readcheck.c"
    if regen or not gen.is_file():
        text = src.read_bytes().decode("utf8").replace("\r\n", "\n")
        for old, new, count in MP_EDITS:
            if text.count(old) != count:
                raise SystemExit("STOP: readcheck.c holds %d times (wanted %d) the text\n%s" % (text.count(old), count, old[:300]))
            text = text.replace(old, new)
        head = ("/* GENERATED by helper_fx2/sdboot/build_fx2boot.py from helper/readcheck.c (SHA-256 %s). Do not edit.\n"
                " * It is readcheck.c with the %d text changes of MP_EDITS: levels 18 to 20 for a process OUTSIDE the camera application. */\n"
                % (sha(src.read_bytes()), len(MP_EDITS)))
        gen.write_bytes((head + text).encode("utf8"))
        print("generated", gen.name)
    pins = {}

    def pin(step, name, data, what):
        pins[step] = {"file": name, "sha256": sha(data), "size": len(data), "what": what}

    mp_flags = FLAGS + ["-Wl,-soname,libJit.so", "-I", str(HELPER), '-DMP_H="%s"' % MP_DESIGN_H, "-DAVCAM_PHYS=0x401000000UL"]
    x18 = cc(mp_flags + ["-DLEVEL=18", gen.name], HERE / "libJit_fx2_X18.so")
    x19 = cc(mp_flags + ["-DLEVEL=19", gen.name], HERE / "libJit_fx2_X19.so")
    x20 = cc(mp_flags + ["-DLEVEL=20", gen.name], HERE / "libJit_fx2_X20.so")
    for n, b in (("X18", x18), ("X19", x19), ("X20", x20)):
        check_freestanding(n, b, "libJit.so")
    pin("X18", "libJit_fx2_X18.so", x18, "the kit's level 18 for a process outside the camera application: reads the encoder-side sites of ogfile2560_hs_s_fx2_v2 (read-only)")
    pin("X19", "libJit_fx2_X19.so", x19, "the kit's level 19 for a process outside the camera application: applies the encoder-side design ogfile2560_hs_s_fx2_v2 (as L19)")

    pin("X20", "libJit_fx2_X20.so", x20, "the kit's level 20 for a process outside the camera application: puts back the encoder-side design ogfile2560_hs_s_fx2_v2 (as L20)")

    # X22 / X23: the kit's K19 / K20 (5.7K encoder side) for a process outside the camera application. Same levels, own design header.
    mp57_flags = FLAGS + ["-Wl,-soname,libJit.so", "-I", str(HELPER), '-DMP_H="%s"' % MP_DESIGN57_H, "-DAVCAM_PHYS=0x401000000UL"]
    x22 = cc(mp57_flags + ["-DLEVEL=19", gen.name], HERE / "libJit_fx2_X22.so")
    x23 = cc(mp57_flags + ["-DLEVEL=20", gen.name], HERE / "libJit_fx2_X23.so")
    for n, b in (("X22", x22), ("X23", x23)):
        check_freestanding(n, b, "libJit.so")
    pin("X22", "libJit_fx2_X22.so", x22, "the kit's level 19 for a process outside the camera application: applies the 5.7K encoder-side design ogfile57r300m1_fx2_v4 (as K19)")
    pin("X23", "libJit_fx2_X23.so", x23, "the kit's level 20 for a process outside the camera application: puts back the 5.7K encoder-side design ogfile57r300m1_fx2_v4 (as K20)")

    # PL19 needs only four of the K19 outputs. Enforce stock for all other
    # K19 entries during browsing and leave X22/X23 unchanged for capture.
    from playback_profile import generate
    profile_h = HERE / "expected_mp_playback_profile_fx2_v1.h"
    profile_h.write_text(generate(HELPER), encoding="ascii")
    profile_flags = FLAGS + ["-Wl,-soname,libJit.so", "-I", str(HELPER), '-DMP_H="%s"' % profile_h.name, "-DAVCAM_PHYS=0x401000000UL"]
    # The verified PR37 playback steps. X32/X35 access im.elf's libmpr.so from this helper process, as X22/X23 do.
    # X33/X34 touch only av-cam.bin's guarded code/data sites and run unchanged from the public readcheck.c.
    play_flags = FLAGS + ["-Wl,-soname,libJit.so", "-I", str(HELPER), '-DMP_H="expected_mp_play57_fx2_v1.h"', "-DAVCAM_PHYS=0x401000000UL"]
    ad_flags = FLAGS + ["-Wl,-soname,libJit.so", "-I", str(HELPER), '-DAD_H="expected_ad_play57end_fx2_v1.h"', '-DMP_H="expected_mp_play57_fx2_v1.h"', "-DAVCAM_PHYS=0x401000000UL"]
    for name, level, flags, source, purpose in (
        ("X37", 19, profile_flags, gen.name, "apply four guarded playback prerequisites, leave recording tables stock"),
        ("X38", 20, profile_flags, gen.name, "restore the four guarded playback prerequisites"),
        ("X32", 19, play_flags, gen.name, "apply PL19's guarded playback word outside im.elf"),
        ("X35", 20, play_flags, gen.name, "put back PL20's guarded playback word outside im.elf"),
        ("X33", 29, ad_flags, gen.name, "apply PL29's guarded end-of-clip code"),
        ("X34", 30, ad_flags, gen.name, "put back PL30's guarded end-of-clip code"),
    ):
        data = cc(flags + ["-DLEVEL=%d" % level, source], HERE / ("libJit_fx2_%s.so" % name))
        check_freestanding(name, data, "libJit.so")
        pin(name, "libJit_fx2_%s.so" % name, data, "play57: " + purpose)

    # X24 / X25 (2026-12-07, LOCAL): the public 6.9K encoder step C19 / C20 for a process outside the camera application. Same levels, own header.
    mp69_flags = FLAGS + ["-Wl,-soname,libJit.so", "-I", str(HELPER), '-DMP_H="%s"' % MP_DESIGN69_H, "-DAVCAM_PHYS=0x401000000UL"]
    x24 = cc(mp69_flags + ["-DLEVEL=19", gen.name], HERE / "libJit_fx2_X24.so")
    x25 = cc(mp69_flags + ["-DLEVEL=20", gen.name], HERE / "libJit_fx2_X25.so")
    for n, b in (("X24", x24), ("X25", x25)):
        check_freestanding(n, b, "libJit.so")
    pin("X24", "libJit_fx2_X24.so", x24, "LOCAL: the kit's level 19 for a process outside the camera application: applies the 6.9K encoder-side design ogfile69r300m1_fx2_v4 (as the public C19)")
    pin("X25", "libJit_fx2_X25.so", x25, "LOCAL: the kit's level 20 for a process outside the camera application: puts back the 6.9K encoder-side design ogfile69r300m1_fx2_v4 (as the public C20)")

    # X26 (2026-12-07, LOCAL): the menu plans' selector, fx2boot_sel.c: reads Sony's De-Squeeze Display word in the camera application
    # (read-only; no import, no write anywhere but the result file). fx2boot_sel.h is generated from appFw.so by og69/selector/gen_sel_h.py.
    x26 = cc(FLAGS + ["-Wl,-soname,libJit.so", "fx2boot_sel.c"], HERE / "libJit_fx2_X26.so")
    check_freestanding("X26", x26, "libJit.so")
    pin("X26", "libJit_fx2_X26.so", x26, "LOCAL: the menu plans' selector, read-only: Sony's De-Squeeze Display setting in the camera application (0 Off, 1 1.3x, 2 2.0x)")

    # X27 v3 (2026-12-10, LOCAL, FX2_Report/emu/og69/osd/native): Sony-native box (fx2boot_ui.h, fx2boot_ui_font.h); emu_native_msg.py 23/23.
    # X27 (2026-12-08, LOCAL, FX2_Report/emu/og69/osd): the power-on message, fx2boot_msg.c. Draws a banner naming the plan on the screen
    # overlay (rows 208..271 of the two 640x480 RGBA4444 buffers im.elf maps from /dev/mem) for 1.5 s, then puts the saved rows back.
    # No import; writes nothing else but its result file. v2 (2026-12-08): drawn in screen columns (+128 mod 640); zig 0.17.1 gives 2d97808f... (17/17 emulated). v1 c6759c40 wrapped on screen.
    x27 = cc(FLAGS + ["-Wl,-soname,libJit.so", "fx2boot_msg.c"], HERE / "libJit_fx2_X27.so")
    check_freestanding("X27", x27, "libJit.so")
    if not all(label in x27 for label in (b"START READY", b"Shooting Ready", b"ARRI ON")):
        raise SystemExit("Missing quiet confirmations in built X27")
    pin("X27", "libJit_fx2_X27.so", x27, "LOCAL: the on-screen message (v3, 2026-12-10, Sony-native): 650 ms confirmations and 1.5 s warnings in the camera's own font, centred on the screen overlay; writes only the box's own words, nothing written back; writes nothing else")

    # X28 (2026-12-08, LOCAL, FX2_Report/emu/og69/osd/mode): the mode probe, fx2boot_mode.c (= mode/fx2mode.c, emu_mode.py 21/21). Reads five
    # words of the camera application (after checking 5 accessors + 2 getters against appFw.so 1.01) every 100 ms for 30 s, and keeps a
    # 100x26 badge at the screen's top left in both overlay buffers (rows 40..65, buffer columns 168..267; only words that differ are
    # rewritten). No import; writes nothing else but its result file. Run only by the plan og57lc4probe, after the plan is done.
    x28 = cc(FLAGS + ["-Wl,-soname,libJit.so", "fx2boot_mode.c"], HERE / "libJit_fx2_X28.so")
    check_freestanding("X28", x28, "libJit.so")
    pin("X28", "libJit_fx2_X28.so", x28, "LOCAL: the mode probe: 30 s of five STILL/MOVIE words (read only) and a 100x26 mode badge on the screen overlay (rows 40..65); writes nothing else")

    # X29 (2026-12-08, LOCAL, FX2_Report/emu/og69/sdsettings/probe): the power-on card check, fx2boot_card.c (= probe/fx2cardprobe.c, the
    # kit's USB probe "cardprobe", built with its own report file and label; emu_cardprobe.py 49/49 for both). READ-ONLY: opens /dev/mmcb and
    # /dev/mmcb1 O_RDONLY, whole 4 KiB aligned reads, at most 8 MiB; writes only /tmp_wbshd/fx2boot_X29.txt. Run only by og57lc4probe, right
    # after the plan is read, in a process of its own with a 10 s limit (fx2boot.sh card_check); its outcome never changes the plan.
    x29 = cc(FLAGS + ["-Wl,-soname,libJit.so", '-DRESULT_PATH="/tmp_wbshd/fx2boot_X29.txt"', '-DWHO="X29"', "fx2boot_card.c"], HERE / "libJit_fx2_X29.so")
    check_freestanding("X29", x29, "libJit.so")
    pin("X29", "libJit_fx2_X29.so", x29, "LOCAL: the power-on card check, read-only: the SD card's MBR, exFAT fields, root folder and FX2BOOT/SETTINGS.TXT; writes only its report")

    # X30 (2026-12-08, LOCAL, FX2_Report/emu/og69/keyprobe): the button probe, fx2boot_keyprobe.c (= keyprobe/fx2keyprobe.c, emu_keyprobe.py).
    # Reads an 8 MiB window of appFw.so's .bss in im.elf (offsets 0x8400000..0x8c00000, after the same 7 code checks as X28) every 250 ms for
    # 74 s and logs each word that changes; a 176x26 badge at the top left shows the phase prompts (rows 40..65, buffer columns 168..343).
    # No import; writes nothing else but its result file (<= 240 KiB). Run only by the plan cardsel when SETTINGS.TXT says probe=keys.
    x30 = cc(FLAGS + ["-Wl,-soname,libJit.so", "fx2boot_keyprobe.c"], HERE / "libJit_fx2_X30.so")
    check_freestanding("X30", x30, "libJit.so")
    pin("X30", "libJit_fx2_X30.so", x30, "LOCAL: the button probe: 74 s of an 8 MiB window of the camera application (read only), phase prompts in a 176x26 badge on the screen overlay (rows 40..65); writes nothing else")

    # X31 v3 (2026-12-10, LOCAL, FX2_Report/emu/og69/osd/native): Sony-native chip + loading ring; emu_native_keywatch.py 61/61.
    # X31 (2026-12-08, LOCAL, FX2_Report/emu/og69/keytrigger): the key watcher, fx2boot_keywatch.c (= keytrigger/fx2keywatch.c, emu_keywatch.py).
    # After the same 7 code checks as X28, reads C1/C2/C3's held words (appFw+0x86c0808, 0x54 bytes) and the system_mode word every 100 ms
    # until C1 or C2 is held 2 s in STILL (or armed in MOVIE/playback, then STILL); ends with FIRE c1|c2 or STOP. Badge prompts at the top
    # left (rows 40..65). Writes only its own report /tmp_wbshd/fx2boot_X31.txt. Run only by the plan cardsel when SETTINGS.TXT says trigger=keys.
    x31 = cc(FLAGS + ["-Wl,-soname,libJit.so", "fx2boot_keywatch.c"], HERE / "libJit_fx2_X31.so")
    check_freestanding("X31", x31, "libJit.so")
    pin("X31", "libJit_fx2_X31.so", x31, "LOCAL: the key watcher (v4, 2026-12-13; persistent Sony-native status strip, camera repaint recovery, loading ring over the 2 s hold): C1/C2/C3 held words and automatic playback events + the mode word of the camera application (read only) until a 2 s hold in STILL; the chip on the screen overlay (screen 40,40, 40 rows); writes only its own report")

    x36 = cc(FLAGS + ["-Wno-unused-function", "-Wno-unused-variable", "-DPLAY57_GUARD", "-Wl,-soname,libJit.so", "fx2boot_mode.c"], HERE / "libJit_fx2_X36.so")
    check_freestanding("X36", x36, "libJit.so")
    x39 = cc(FLAGS + ["-Wno-unused-function", "-Wno-unused-variable", "-DPLAY57_GUARD", "-DBROWSER_GUARD", "-Wl,-soname,libJit.so", "fx2boot_mode.c"], HERE / "libJit_fx2_X39.so")
    check_freestanding("X39", x39, "libJit.so")
    pin("X39", "libJit_fx2_X39.so", x39, "playkeys: read-only stable playback check, rejects MOVIE and S&Q")
    pin("X36", "libJit_fx2_X36.so", x36, "play57: read-only, guard-checked mode snapshot; requires STILL before any playback step")

    cp_args = ["-target", "aarch64-linux-gnu", "-std=gnu11", "-O1", "-Wall", "-Wextra", "-Werror", "-fPIC", "-shared", "-nostdlib", "-ffreestanding",
             "-fno-stack-protector", "-fno-builtin", "-fno-asynchronous-unwind-tables", "-Wl,--no-undefined", "-Wl,-z,now", "-g0", "-s",
             "-Wl,-z,max-page-size=4096", "-Wl,-soname,libsencore.so", "fx2cp.c", str(DEV / "nflasha15/lib/libosal_uipc.so"), str(DEV / "nflasha7/lib/libc-2.25.so")]
    # The extracted Sony libraries are private and absent from a published checkout. Reuse only the already pinned local bridge.
    cp = (cc(cp_args, HERE / "fx2cp.so") if all(Path(p).is_file() for p in cp_args[-2:])
          else (BASELINE / "fx2cp.so").read_bytes())
    assert sha(cp) == BASELINE_PINS["fx2cp.so"]
    (HERE / "fx2cp.so").write_bytes(cp)
    d = elf_dyn(cp)
    want_und = ["close", "ioctl", "open", "osal_dynamic_id", "osal_free_msg", "osal_rcv_msg_tmo", "osal_set_msg_src", "osal_snd_msg", "osal_snd_sync_msg",
                "osal_valloc_msg_wait", "write"]
    assert d["needed"] == ["libosal_uipc.so", "libc.so.6"] and d["soname"] == "libsencore.so", d
    assert d["undefined"] == want_und, d["undefined"]
    assert set(d["defined"]) >= {"_Z9dmm_allocjPj", "_Z8dmm_freej", "sen_dma_transfer"} and not d["init_array"], d

    # X21: the kit's read-only check, for a process outside the camera application (GitHub issue #16). Generated from the kit's own
    # fx2read.c, so the sites and guards it reads cannot drift from the ones the kit checks. It takes the coprocessor functions from
    # fx2cp.so, as the step libraries do.
    rgen = HERE / "fx2boot_read_out_gen.c"
    rsrc = KIT / "fx2read.c"
    if regen or not rgen.is_file():
        text = rsrc.read_bytes().decode("utf8").replace("\r\n", "\n")
        for old, new, count in OUT_EDITS:
            if text.count(old) != count:
                raise SystemExit("STOP: fx2read.c holds %d times (wanted %d) the text\n%s" % (text.count(old), count, old[:300]))
            text = text.replace(old, new)
        head = ("/* GENERATED by helper_fx2/sdboot/build_fx2boot.py from helper_fx2/fx2read.c (SHA-256 %s). Do not edit.\n"
                " * It is fx2read.c with the %d text changes of OUT_EDITS: the read-only check for a process OUTSIDE the camera application. */\n"
                % (sha(rsrc.read_bytes()), len(OUT_EDITS)))
        rgen.write_bytes((head + text).encode("utf8"))
        print("generated", rgen.name)
    x21 = cc(FLAGS + ["-Wl,-soname,libJit.so", "-I", str(KIT), "-DAVCAM_PHYS=0x401000000UL",
                      rgen.name, str(HERE / "fx2cp.so")], HERE / "libJit_fx2_X21.so")
    # the three coprocessor calls resolve from fx2cp.so at load time, exactly as the kit's check takes them from libsencore.so
    check_freestanding("X21", x21, "libJit.so", needs=("libsencore.so", ["_Z8dmm_freej", "_Z9dmm_allocjPj", "sen_dma_transfer"]))
    pin("X21", "libJit_fx2_X21.so", x21, "the kit's read-only check for a process outside the camera application: the same sites, guards and verdict as the check, read from the camera application's memory (GitHub issue #16)")
    # what the kit's step libraries import from libsencore.so must all be here
    for level in (16, 17):
        tag = "V%d" % level
        name = "libJit_fx2_%s.so" % tag
        blob = cc(FLAGS + ["-Wl,-soname,libJit.so", "-DLEVEL=%d" % level,
                           '-DWORDS_H="hdmi_32.h"', gen.name, str(HERE / "fx2cp.so")], HERE / name)
        check_freestanding(tag, blob, "libJit.so", needs=("libsencore.so", ["_Z8dmm_freej", "_Z9dmm_allocjPj", "sen_dma_transfer"]))
        pin(tag, name, blob, "C1 clean HDMI 3:2 " + ("apply" if level == 16 else "restore"))
    for step in KIT_STEPS:
        # Standalone kits carry these same pinned files in sdboot only.
        source = KIT / ("libJit_fx2_%s.so" % step)
        if not source.exists():
            source = HERE / source.name
        b = source.read_bytes()
        assert sha(b) == fx2_run.PINS[step][1], "%s is not the kit's pinned file" % step
        k = elf_dyn(b)
        assert k["needed"] in ([], ["libsencore.so"]) and set(k["undefined"]) <= set(d["defined"]), (step, k["needed"], k["undefined"])
        (HERE / ("libJit_fx2_%s.so" % step)).write_bytes(b)               # the helper's copy: byte for byte the kit's

    files = [n for n in PAYLOAD if n != "fx2hook.so"]
    rows = []
    for n in files:
        b = (HERE / n).read_bytes()
        if n == "fx2boot.sh":
            assert b"\r" not in b, "fx2boot.sh must have LF line ends"
            for plan, steps in PLANS.items():
                assert ('    %s) STEPS="%s" ;;' % (plan, steps)).encode() in b, "fx2boot.sh and PLANS differ for %s" % plan
        if n == "fx2boot_coldboot.sh":
            assert b"\r" not in b, "fx2boot_coldboot.sh must have LF line ends"
        assert len(n) < 40 and len(b) <= 256 * 1024
        rows.append('    { "%s", %d, { %s } },' % (n, len(b), c_bytes(hashlib.sha256(b).digest())))
    (HERE / "fx2boot_manifest.h").write_text(
        "/* GENERATED by build_fx2boot.py. The files of build %s that the helper uses, with size and SHA-256. Do not edit. */\n" % BUILD
        + '#define FX2BOOT_BUILD "%s"\n' % BUILD
        + "struct fx2boot_file { char name[40]; unsigned int size; unsigned char sha256[32]; };\n"
        + "static const struct fx2boot_file fx2boot_files[] = {\n" + "\n".join(rows) + "\n};\n"
        + "__attribute__((unused)) static const char fx2boot_plans[][16] = { %s };\n" % ", ".join('"%s"' % p for p in PLANS), encoding="utf8", newline="\n")
    hook = cc(FLAGS + ["-Wl,-soname,fx2hook.so", "fx2hook.c"], HERE / "fx2hook.so")
    check_freestanding("fx2hook.so", hook, "fx2hook.so")
    (HERE / "fx2boot_hookfile.h").write_text(
        "/* GENERATED by build_fx2boot.py. The start-up hook of build %s. Do not edit. */\n" % BUILD
        + 'static const struct fx2boot_file fx2boot_hook = { "fx2hook.so", %d, { %s } };\n' % (len(hook), c_bytes(hashlib.sha256(hook).digest())),
        encoding="utf8", newline="\n")

    put_dir = HERE / "put"
    put_dir.mkdir(exist_ok=True)
    for old in list(put_dir.glob("*.h")) + [p for p in HERE.glob("libJit_fx2_W*.so")]:
        old.unlink()
    step = 0
    order = []
    for n in PAYLOAD:
        b = (HERE / n).read_bytes()
        parts = [(o, b[o:o + CHUNK]) for o in range(0, len(b), CHUNK)]
        for k, (off, chunk) in enumerate(parts):
            step += 1
            wn = step if step < 30 else 80 + (step - 30)
            name = "W%d" % wn
            h = put_dir / ("put_%s.h" % name)
            h.write_text("/* GENERATED by build_fx2boot.py: %s, bytes %d to %d of %d. Do not edit. */\n" % (n, off, off + len(chunk), len(b))
                         + '#define PUT_NAME "%s"\n#define PUT_TOTAL %dUL\n#define PUT_OFFSET %dUL\n' % (n, len(b), off)
                         + "static const u8 put_bytes[%d] = { %s };\n" % (len(chunk), c_bytes(chunk)), encoding="utf8", newline="\n")
            lib = cc(FLAGS + ["-Wl,-soname,libJit.so", "-DLEVEL=%d" % wn, '-DPUT_H="put/%s"' % h.name, "fx2boot_put.c"], HERE / ("libJit_fx2_%s.so" % name))
            check_freestanding(name, lib, "libJit.so")
            piece = "" if len(parts) == 1 else ", piece %d of %d" % (k + 1, len(parts))
            pin(name, "libJit_fx2_%s.so" % name, lib, "RAM only: bring %s (%d bytes%s) of the start-up loader to the camera's RAM disk" % (n, len(b), piece))
            order.append(name)
    assert step < 60, "carrier range W80..W109 exhausted"
    for name, mode, plan, what in CTL:
        extra = ['-DPLAN_NAME="%s"' % plan] if plan else []
        lib = cc(FLAGS + ["-Wl,-soname,libJit.so", "-DLEVEL=%s" % name[1:], "-DMODE=%s" % mode] + extra + ["fx2boot_ctl.c"], HERE / ("libJit_fx2_%s.so" % name))
        check_freestanding(name, lib, "libJit.so")
        pin(name, "libJit_fx2_%s.so" % name, lib, what)
    out = {"build": BUILD, "readcheck_c_sha256_of_generated_source": gen.read_text(encoding="utf8").split("SHA-256 ")[1].split(")")[0],
           "stage_order": order, "plans": PLANS,
           "files": {n: {"sha256": sha((HERE / n).read_bytes()), "size": (HERE / n).stat().st_size} for n in PAYLOAD}, "steps": pins}
    (HERE / "fx2boot_pins.json").write_text(json.dumps(out, indent=1) + "\n", encoding="utf8", newline="\n")
    for k, v in pins.items():
        print("%-4s %s %6d  %s" % (k, v["sha256"], v["size"], v["file"]))
    print("payload:", ", ".join("%s %d" % (n, (HERE / n).stat().st_size) for n in PAYLOAD))
    print("stage order:", " ".join(order))
    return 0


if __name__ == "__main__":
    sys.exit(main())
