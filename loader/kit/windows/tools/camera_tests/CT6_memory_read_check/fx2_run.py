"""FX2 (ILME-FX2) firmware 1.01: run one of the two READ-ONLY helper libraries, or one write step, and save what it reports.
(Second kit, 2026-11-26: read helper fx2read_v2, the diagnostic ladder's step pair B5/B6, the dump decodes the memory manager's
workspace and the first pages of the crash snapshot image.)
(Fourth kit, 2026-11-26, after L13 + L5 + L16 crashed on MOVIE: read helper fx2read_v4, step pairs H5/H6 (ogh2560_fx2_v1: records whose
first scaler gives 4336x2560) and F16/F17 (fehold_fx2_v1, the fallback's code word); the dump decodes the saved resize view and the
output records at their real address 0x15cdef8.)
(Fifth kit, 2026-11-27, PAL and GitHub issue 5: read helper fx2read_v5 (the check also reports mode 0x880's cells and stored record,
pal_*), step pairs Q5/Q6 (ogsq880_fx2_v1: the squeeze for mode 0x880, the 25p mode of a PAL-set FX2) and P5/P6 (ogh2560880_fx2_v1: the
real rows for mode 0x880); the report says which sensor-side design is in place, whether the camera is set to NTSC or PAL, and warns of
the state the power switch leaves (coprocessor stock, main processor still holding L19).)

  python fx2_run.py check --dry-run | --selftest
  python fx2_run.py dump  --dry-run | --selftest
  python fx2_run.py check --go --firmware-shown 1.01
  python fx2_run.py dump  --go --firmware-shown 1.01 [--clear-result SHA256]
  (write steps: through fx2_apply.py only)

  check   identity of the camera's software and what every site of the open-gate designs holds now: READY / NOT READY
          (the screen step's words are reported as well, not counted: it is optional)
  dump    the same, plus kernel and memory facts, the coprocessor's logs and some of its tables (sensor registers, stored
          records, the scaler's state, the memory manager's records, the display: panel type, fit word, frame tables, de-squeeze words)

Both read-only libraries only read. Each creates one file, its result, on the camera's RAM disk; this script fetches it. The
library is written to the camera's service partition, loaded once, and deleted again in the same session.

The FX2 counterpart of fx3_run.py (the FX3 kit, whose libraries ran on two FX3s), made from it on 2026-11-25 with this camera's
libraries, pins and result reader. The FX2 is the A7 IV's sensor on the A7C II's platform: its write steps are the A7 IV kit's
designs (which work on an A7 IV), ported. Nothing here can send a memory write unless a write step is named with --writes-memory.
"""
import argparse
import collections
import json
import platform
import re
import struct
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "CT1_usb_first_contact"))
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE / "helper"))
sys.path.insert(0, str(HERE / "helper_fx2"))
import ct1_common as c  # noqa: E402
import ct6_level1_run as R  # noqa: E402

FIRMWARE, MODEL, BUILD = "1.01", "ILME-FX2", "fx2_101"
S3 = HERE / "helper_fx2"                       # this kit's folder (the name S3 is kept from s3_run.py)
PINS = {"check": ("libJit_fx2_check.so", "a5bfb54714b684ada9e24076be1a007f77c2caa1b058c89c34d07984760c87cb"),      # fx2read_v5 (2026-11-27, fifth kit: PAL sites)
        "dump": ("libJit_fx2_dump.so", "185ad352b424d77893461be3504aedaada689e2d0f59ca5bb481b04dda046819"),
        # LOCAL 2026-12-04: the watchdog sampler, its own read-only library (helper_fx2/fx2sample.c, reviewed by Claude; zig 0.13.0,
        # v6's flags). Reads 4 pages up to 400 times in <= 2 s. Run it right after a dump, in the same camera state.
        # 2026-12-04 second build: /dev/mem opened O_SYNC as v6 (the first build a284fb14 read a cached buffer: session 2 invalid), plus a
        # page-hash self-check ("pages ... ok" / "INVALID: pages identical").
        "sample": ("libJit_fx2_sample.so", "5c5c3ae8720550ba7cf0cd5d04dab4c70ade18bb30b86b86ec51d5f68078d836"),
        # LOCAL 2026-12-07 (AWG4 research): fx2read_v7mx = the v6 dump + two RAM pages, "rgbmtx" 0x14BF000 (the SET_RGB_MATRIX copy at
        # +0xcde..+0xcf0) and "rawmtx" 0x15E1000 (RawColorMatrix at +0xd78..+0xd98). Read-only. Built from build_v6's header with the two
        # rows added (zig 0.13.0, v6 rebuilt 185ad352 byte for byte first); code identical to v6 apart from address shifts.
        # See FX2_Report/emu/awg4/FINDINGS_AWG4.md and build_v7mx/.
        "dumpmx": ("libJit_fx2_dump_mx.so", "4cc880c51f22cfc01b7a4e1023eb127a82b2952c1ec5e0c673ff36198220b7b1"),
        # LOCAL 2026-12-07 (AWG4 research): fx2read_v7lm = v7mx + 8 RAM pages "lmat" 0x1639000..0x1640FFF = the whole backup block 0x02a4000d
        # (RAM 0x163952C, 0x7000 bytes) that holds the S-Log gamut matrices: table A (S-Gamut3.Cine) at +0x66A0, table B (S-Gamut3) at +0x673C.
        # Read-only. Built from build_v7mx with the one row added (zig 0.13.0; v7mx rebuilt 4cc880c5 byte for byte first; code identical
        # to v7mx apart from address shifts). See FX2_Report/emu/awg4/FINDINGS_AWG4.md section 5 and build_v7lm/.
        "dumplm": ("libJit_fx2_dump_lm.so", "df29fcfac067f59e90c4217575974f0b94fbde0a0b19ede6f92e0392e7a92c59"),
        # LOCAL 2026-12-08 (on-screen message research): fx2osdprobe_v1, READ-ONLY. Prints im.elf's /dev/mem map lines and the two 640x480
        # overlay buffers at physical 0x438996000 / 0x43a734000 (only if im.elf maps them this boot) as runs. Source, build and 15/15 Unicorn
        # check: FX2_Report/emu/og69/osd/. Render with FX2_Report/emu/og69/osd/osd_render.py <session folder>.
        "osdprobe": ("libJit_fx2_osdprobe.so", "c9516aa9c4b73356ff70b9fa70393a9d1e10a53feda09614634f837270506fa4"),
        # LOCAL 2026-12-08 (power-on message, RAM test): fx2msg_v1 = the loader's step X27 (libJit_fx2_X27.so, same bytes). WRITES ONLY THE
        # SCREEN OVERLAY: rows 208..271 of the two 640x480 overlay buffers for 1.5 s, then puts the saved rows back. Nothing else in memory,
        # no setting, no flash. Run here inside im.elf with its default text. Source and 17/17 Unicorn check: FX2_Report/emu/og69/osd/.
        # v2 (2026-12-08): drawn in screen columns (the screen shows buffer column (x + 128) mod 640); v1 was c6759c40 (banner wrapped).
        "osdmsg": ("libJit_fx2_osdmsg.so", "2d97808f182e58f23d1f0ec6b548b8e4adc032e770bd1b77519384c0cbb4612b"),
        # LOCAL 2026-12-08 (corner-badge persistence probe, DeepSeek ram_method/BRAINSTORM.md section 6): fx2badge_v1. WRITES ONLY THE
        # SCREEN OVERLAY: four 100x26 badges near the corners of both overlay buffers, each word ONCE, then reads them back every 10 ms
        # for 5 s and leaves them (the test is whether the camera repaints them). No setting, no flash. Source, build and 21/21 Unicorn
        # check: FX2_Report/emu/og69/osd/badge/.
        "osdbadge": ("libJit_fx2_osdbadge.so", "4a49cd5e1ce185d0e8283514cffe26f412e784c7df2a5be5ea23c303772d73db"),
        # LOCAL 2026-12-08 (settings file on the card): fx2cardprobe_v1, READ-ONLY. Opens the card's raw block nodes /dev/mmcb and /dev/mmcb1
        # O_RDONLY (whole 4 KiB aligned reads, at most 8 MiB), prints the MBR, the exFAT boot sector, the root folder and the first 4 KiB of
        # FX2BOOT/SETTINGS.TXT (any case). Writes nothing to the card. Source, build and 49/49 Unicorn check against macOS-made card images:
        # FX2_Report/emu/og69/sdsettings/probe/ (FINDINGS_CARDPROBE.md).
        "cardprobe": ("libJit_fx2_cardprobe.so", "91460b6c6de68dbcd86318662a7876e1bc2c3dfdd04ad78690fab06aa63dad6d"),
        # LOCAL 2026-12-09 (RAW writer P1/P2, ram_method/RAW_WRITER_FEASIBILITY.md section 6): fx2cardspeed_v1. Source, build and the 76/76
        # Unicorn dry run against a macOS-made exFAT image: FX2_Report/emu/ram_method/cardspeed/.
        # cardread (P1): READ-ONLY. /dev/mmcb1 O_RDONLY|O_DIRECT, up to 1 GiB from 1 GiB in, 1/4/16 MiB blocks, 10 s per block size; MB/s.
        "cardread": ("libJit_fx2_cardread.so", "417e796aa3f3149131dd9ef2ca36523c93c52804daee1210d8c6775d799d3a6f"),
        # cardwrite (P2): WRITES THE MEMORY CARD, only inside RAWCAP.BIN (made by cardspeed/make_rawcap.py): finds it itself (exFAT, read-only),
        # checks its RAWCAP01 header, then up to 1 GiB of a counter pattern in 4 MiB O_DIRECT blocks, 30 s at most; a guard before every
        # write call. Nothing in the camera's memory, settings or flash. Needs --writes-card. Check afterwards with cardspeed/verify_rawcap.py.
        "cardwrite": ("libJit_fx2_cardwrite.so", "a559b645f717ef8a8cf49225856734577986593ef3a8104c9e9937ff4df7bcfc"),
        # LOCAL 2026-12-09 (RAW writer P4, RAW_WRITER_FEASIBILITY.md section 7): fx2rawscan_v1. Source, build and the 76/76 Unicorn dry run
        # (fake /dev/mem with a synthetic Bayer frame + the cardspeed exFAT image): FX2_Report/emu/ram_method/rawscan/.
        # rawscan (P4b): READ-ONLY. /dev/mem O_RDONLY|O_SYNC, ONLY the two memrsv :uc pools, 64 MiB views, aligned 8-byte loads, a SIGBUS
        # guard; a 16 KiB sample per MiB read twice 50 ms apart; one line per tile; stops at 45 s. Analyse with rawscan/rawscan_analyze.py.
        "rawscan": ("libJit_fx2_rawscan.so", "d31d1425caf9978deefe0feafbfb15f2c494952b06903b7cac6b04d2c1ec4fdd"),
        # rawgrab (P4c): WRITES THE MEMORY CARD, only inside RAWCAP.BIN, with cardwrite's guard: copies ONE pool span (the request sector
        # written by rawscan/rawgrab_render.py request; <= 128 MiB, inside one pool) twice, each 4 MiB block ~1 frame apart. Reads memory,
        # never writes it. Needs --writes-card. Then rawscan/rawgrab_render.py render.
        "rawgrab": ("libJit_fx2_rawgrab.so", "bfb4a67f30b8cd810417a52e3b651ed8a15c641cc65261ecaffece0246a25722"),
        # LOCAL 2026-12-09 (P4, after S1 found every frame buffer frozen during the USB session): the DEFERRED scan. Source + the 50/50
        # Unicorn dry run (emu_rawscan.py --deferred): FX2_Report/emu/ram_method/rawscan/. rawscan stays pinned at d31d1425 (ran on the FX2).
        # rawscanlater: READ-ONLY on memory, but it LEAVES A PROCESS RUNNING: writes the scanner (fx2rawscan_later.elf, embedded) to
        # /tmp/fx2rawscan_later, starts it (vfork + setsid + execve, nice 19) and returns. After the USB cable is pulled the scanner waits for
        # the camera to come alive (<= 180 s), 25 s more, scans like rawscan, leaves /tmp_wbshd/fx2rawscan_later.txt and exits. Battery out ends it.
        "rawscanlater": ("libJit_fx2_rawscanlater.so", "0251b28f3a3c4c681ca1b610ef7998141dbaced4860f75c590fff25c2c8d17d2"),
        # rawfetch: READ-ONLY. Copies /tmp_wbshd/fx2rawscan_later.txt (or the unfinished .part) into the result.
        "rawfetch": ("libJit_fx2_rawfetch.so", "a3e4365aa56eb56e331b2824631492a1f2816b60313e9a96225be483f1d6813b")}
# LOCAL fx2read_v6 dump (2026-12-03): v5 + one page ("wdflag", 0x19C4000) for the S-Ele Refresh watchdog's gate byte 0x19c45b8;
# built with zig 0.13.0 (same toolchain rebuilt v5 8ad8e1ff byte for byte). Back to v5: copy helper_fx2/libJit_fx2_dump_v5.so over
# libJit_fx2_dump.so and restore the hash 8ad8e1ff4a341ab2b8ce2118d0ad6a17076d72b3aaa8be33e025cf6159f48345. See FX2_Report/emu/prep/.
# fx2read_v4 (fourth kit, ran on two FX2s 2026-11-26): check 97516ead..., dump f4cb345a...
# fx2read_v3 (third kit, ran on the tester's FX2 2026-11-26): check 696c9be6..., dump 6a234dde...
# fx2read_v2 (second kit, ran on the tester's FX2 2026-11-26): check 9dd469a2..., dump 1f51dc2a...
# the first kit's read helper (fx2read_v1, 2026-11-25; ran on the first tester's FX2): check e3838945..., dump 5008ec3a...
LEVELS = {"check": 101, "dump": 102, "sample": 103, "dumpmx": 104, "dumplm": 105, "osdprobe": 106, "osdmsg": 107, "osdbadge": 108, "cardprobe": 109, "cardread": 110, "cardwrite": 111, "rawscan": 112, "rawgrab": 113, "rawscanlater": 114, "rawfetch": 115}            # numbers outside the A7 IV runner's own levels: none of its level-specific code runs
# THE WRITE STEPS. Each is one library built from the A7 IV helper's write code with this camera's tables (helper_fx2/build_fx2_write.sh).
# They change the running camera's memory until a cold boot. They are run through fx2_apply.py, never by a launcher of the read-only kit,
# and the libraries are not in the published kit unless it was published with --include-write.
WRITE_STEPS = {
    # The A7 IV kit's raw write buffer step (its level 13/14, dmmwb4688_v1): on the FX2, as on the A7 IV, the movie raw write buffer holds the
    # stock 3,958-row stage only (27,864,320 bytes); the full-height stage needs 4,688 rows. Must run first, from a cold boot with the camera on STILL.
    "L13": ("libJit_fx2_L13.so", "c99682a38445ad82974b94527da56f8ac8caec860a7c5b64ae3e6ba2992f1d4f", "apply the raw write buffer dmmwb4688_fx2_v1 (four memory-manager words: the movie raw write buffer holds 4,688 rows)"),
    "L14": ("libJit_fx2_L14.so", "15ec15af57c1590e0b832783c1939c9af41645cf0519a69f72282ad3cd99f991", "put back the raw write buffer dmmwb4688_fx2_v1"),
    "L5": ("libJit_fx2_L5.so", "724174438d0aaeae8c4ba1f611371cade6f7224c11c8b1441bd84e11107cafa9", "apply the sensor-side design ogsq_fx2_v1 (sensor cells, two records, the stored record; the A7 IV's working ogsq_v3)"),
    "L6": ("libJit_fx2_L6.so", "ae85bce19d3d0d73253c03a2fedbdc9e16f2097d5acf751430cf754049a78d5b", "put back the sensor-side design ogsq_fx2_v1"),
    # Second kit (2026-11-26), the diagnostic ladder's test 1: the same levels 5/6 with fhband_fx2_v1 = the A7 IV's fhband_v1 (F658, worked on the
    # A7 IV): the sensor in the same full-height mode as L5 (the 11 cells are L5's), but the picture records keep the stock 16:9 band, so the stage
    # has its stock height. Tells whether the FX2 runs the full-height read-out at all.
    "B5": ("libJit_fx2_B5.so", "23e19cbeac5e4378783abe75a9dde5547ac246912c90b6ec8ea77489a0defefc", "apply the test design fhband_fx2_v1 (full-height read-out with the stock 16:9 band: the A7 IV's fhband_v1)"),
    "B6": ("libJit_fx2_B6.so", "ea9c86281af81203176c9fd2b7d7511a7f85b2c5e6c71df2df0f2434a2eb1377", "put back the test design fhband_fx2_v1"),
    # Fourth kit (2026-11-26), after test 3 (L13 + L5 + L16) crashed on MOVIE entry. The FX2's resize set-up (0x51fbc0) raises the first-scaler
    # size it hands the second scaler to at least the output size (0xbd3a32; only the FX2 and the A1 II have it), so with the 3840x2560 output
    # size it says 4336x2560 while L5's records make the first scaler give 4336x2438 (build/emu_rcinput_fx2.py). H5 = the same levels 5/6 with
    # ogh2560_fx2_v1 = the A7 IV's ogh2560_v1 (F712, F713: works on the A7 IV): L5's sensor cells and stored record, records whose first
    # scaler gives 4336x2560. It takes L5's place.
    "H5": ("libJit_fx2_H5.so", "47be321cecb37fcba26c0e2b7e8017c931ad339d37bf4e131d3d46f3ed6f7bf5", "apply the sensor-side design ogh2560_fx2_v1 (L5's sensor cells and stored record, with records whose first scaler gives 4336x2560: the A7 IV's ogh2560_v1)"),
    "H6": ("libJit_fx2_H6.so", "e459d65ca595895933165fa2b3a78de136789d69e0c825a749f32c4e09a74528", "put back the sensor-side design ogh2560_fx2_v1"),
    # Q5/Q6, P5/P6 (fifth kit, 2026-11-27): PAL. On a PAL-set FX2 4K 25p runs drive mode 0x880 and its stored record comes from the 50 Hz
    # input table, so the 0x8c0 steps (L5, H5) refuse there and these refuse on NTSC. Q = L5 moved to mode 0x880 (the A7 IV's ogsq880_v1, which
    # works on a PAL A7 IV), P = H5 moved to mode 0x880 (the record pair is shared by 0x880 and 0x8c0)
    "Q5": ("libJit_fx2_Q5.so", "04c9fd0fbec1206cb14f11828cffd82e791aa21713b52c4fc332d021cce8f783", "apply the sensor-side design ogsq880_fx2_v1 for PAL (mode 0x880, 25p: sensor cells, two records, the stored record; L5 moved to 0x880)"),
    "Q6": ("libJit_fx2_Q6.so", "7a8ae5846d90d92599df0fcd32ce1cac9bbb2c8cbf6ea9ef79916560600e13e0", "put back the sensor-side design ogsq880_fx2_v1 (PAL)"),
    "P5": ("libJit_fx2_P5.so", "b3b6094d843d59c514e67915019025dba7f23830051648334ee2a81e5f4653d9", "apply the sensor-side design ogh2560880_fx2_v1 for PAL (mode 0x880, 25p: H5 moved to 0x880, records whose first scaler gives 4336x2560)"),
    # K5/K6, J5/J6, K16/K17 (2026-11-27, GitHub issue 7: 5.7K, the A7 IV's real 5760x3840 state F906): the sensor side with records whose
    # first scaler gives 5760x3840 (K = mode 0x8c0, NTSC; J = mode 0x880, PAL), and the output side (four scaler units, the 0x43f buffer, 5760x3840)
    "K5": ("libJit_fx2_K5.so", "fb776e4a4550def3066cd1680ecc981524ffcf8a656a60dd81d100a83393883d", "apply the sensor-side design og57n_fx2_v1 for 5.7K (mode 0x8c0, NTSC: L5's sensor cells and stored record, records whose first scaler gives 5760x3840: the A7 IV's og57n_v1)"),
    "K6": ("libJit_fx2_K6.so", "2acafe84e8a094451e800887d2e07894014cee1f98e01ee39774f86982d1fe8f", "put back the sensor-side design og57n_fx2_v1"),
    "J5": ("libJit_fx2_J5.so", "189f919aabbda9ebfa0fab2c659d9f43f080ec91851f9c3662722cfdef28c805", "apply the sensor-side design og57n880_fx2_v1 for 5.7K on PAL (mode 0x880, 25p: Q5's cells and stored record, the 5760x3840 records)"),
    "J6": ("libJit_fx2_J6.so", "61f5e86de8ae2ec08390dd7a005ae3cd7e0fc791e472a2fb2a5f89cd3449a23f", "put back the sensor-side design og57n880_fx2_v1 (PAL)"),
    "K16": ("libJit_fx2_K16.so", "a175e9a5cf8cc3aff600051316f67146ee1eb829898d94cebef390bfbbaf4252", "apply the output side og57cp_fx2_v3 for 5.7K (four scaler units, a 30.8 MB output buffer as id 0x43f, the output size 5760x3840: five words)"),
    "K17": ("libJit_fx2_K17.so", "a50174f7d2ee8535e4d7a1ee08106055a46d0d54c7f8ce2b6630f8d6ac8659b3", "put back the output side og57cp_fx2_v3"),
    "P6": ("libJit_fx2_P6.so", "5b892e4c904507cf3e610852b06239d77c077164ae4386ffae480cd6b806271f", "put back the sensor-side design ogh2560880_fx2_v1 (PAL)"),
    "L16": ("libJit_fx2_L16.so", "744dd7eb1b8f0cd79fde6f508b39988e9c92bc37ef1f10f30783ce2ae2ee441a", "apply the output size outsz2560_fx2_v1 (one word)"),
    "L17": ("libJit_fx2_L17.so", "d2d62a12fc2f99f69423fa42d96e9650be6c8aba30982b11d281a5925d2e5098", "put back the output size outsz2560_fx2_v1"),
    # Fourth kit, the FALLBACK (with L5, not with H5): the same level 16/17 code with one CODE word of the resize set-up, 0x51fefa
    # `cbz r0, 0x51ff22` -> `b 0x51ff22`, so the override is skipped and the second scaler enlarges 2,438 rows to 2,560 as on the A7 IV.
    "F16": ("libJit_fx2_F16.so", "73a87e6d00be9c5e3b1ba57e15b147f11edba09306254ed2c49e8ae4c9afcad2", "apply the code word fehold_fx2_v1 (the resize set-up keeps the first-scaler size the records give: one word)"),
    "F17": ("libJit_fx2_F17.so", "6cc77afdb1308029b0924af8d03bb3bae562d76a17a54bf4465a5613c42c5d2a", "put back the code word fehold_fx2_v1"),
    # L19/L20: ogfile2560_hs_s_fx2_v2 = the A7 IV's encoder side (101 + 4 sites) + the two MP4 header heights, so tkhd, stsd and Sony's PROF say
    # 3840x2560 (the A7 IV's working ogfile2560_hs_s_v2). L20 puts back either version. N19 = the same without the heights (apply --no-meta).
    "L19": ("libJit_fx2_L19.so", "e2a695989c05bdb4261892f46414d5b9d9bf42e87f30c6103035834beefb3525", "apply the encoder-side design ogfile2560_hs_s_fx2_v2 (101 + 4 sites, and the MP4 headers say 3840x2560: 2 more)"),
    "L20": ("libJit_fx2_L20.so", "decff5bf679512a5004c133d37b6131c93424e4a52c29e570baf884c119eb4eb", "put back the encoder-side design ogfile2560_hs_s_fx2_v2 (or v1)"),
    # 2026-11-27 (GitHub issue 7): the 5.7K encoder side and XAVC S-I 4K
    "K19": ("libJit_fx2_K19.so", "27278ae59a0264df5d410eb2b6b25efffdc984251b042efc366787b01adbac40", "apply the encoder-side design ogfile57r300m1_fx2_v4 for 5.7K (296 + 14 sites: two encoder cores, 300 Mbps on the 100M+ settings, I and P pictures only, the MP4 headers at 5760x3840: the A7 IV's ogfile57r300m1_v4)"),
    "K20": ("libJit_fx2_K20.so", "24c7b0be46f16e7ad93cefce5bb529ff875ea17bb45de56e697a24f21349ea12", "put back the 5.7K encoder-side design ogfile57r300m1_fx2_v4 (or v3)"),
    "M19": ("libJit_fx2_M19.so", "9d78d348f7046a3dd5c5a79d2fc66b58884e603adf20428694a9702334a105da", "apply the encoder-side design ogfile57r300m1_fx2_v3 for 5.7K (as K19, but the MP4 headers keep 3840x2160: --no-meta)"),
    "I19": ("libJit_fx2_I19.so", "2aa88118db758eebc1fb83ec57c60ffb5bd1eea24cd23ea7412d0b2d3157bc66", "apply the encoder-side design ogfilesi2560_fx2_v1: XAVC S-I 4K at 3840x2560 (16 + 1 sites, on top of L19: the A7 IV's ogfilesi2560_v1)"),
    "I20": ("libJit_fx2_I20.so", "1065aa61ecc6db6bf409f8725a72dfbb0ef7d91430d1ee8eb861d1e230c90f9e", "put back the XAVC S-I 4K step ogfilesi2560_fx2_v1"),
    "G19": ("libJit_fx2_G19.so", "a17334c4c18519846b08f0ed27437eec93d4eb510b205022df052fdb20f487aa", "apply the encoder-side design ogfilesi57_fx2_v1: XAVC S-I 4K at 5760x3840 (24 + 1 sites, on top of K19: the A7 IV's ogfilesi57_v1)"),
    "G20": ("libJit_fx2_G20.so", "37f042b8302703a4d133748b71b0f0224fe9d6df53e02219a9c5045367be6899", "put back the XAVC S-I 4K step ogfilesi57_fx2_v1"),
    "N19": ("libJit_fx2_N19.so", "45a68ca583f6f60f05893f6652a1b7d9556870081c4ec127ed0051527f3e8aec", "apply the encoder-side design ogfile2560_hs_s_fx2_v1 (101 + 4 sites; the MP4 headers keep 3840x2160)"),
    # LOCAL DIAGNOSTIC, re-registered from git stash@{0} as Q16/Q17 so it cannot be confused with the SD-boot loader stage
    # that currently owns the name W16 (sdboot/libJit_fx2_W16.so). A 4-byte ram_words site at 0x507dac
    # (08600060 -> 086000bf) turns the Thumb store at 0x507dae (str r0,[r0], r0 = 0) into a NOP, so the S-Ele Refresh
    # watchdog no longer force-crashes after 11 stuck refreshes and the 2560 state can be dumped on MOVIE. Cold boot restores.
    #
    # BUILT AND VERIFIED 2026-12-03: both libraries were rebuilt from recovered/expected_words_wdogoff_fx2_v1.h with zig
    # 0.13.0 (prep/venv_zig) and match these hashes byte for byte. Q16 33b6c37f... is 16232 bytes = the pin AND the library
    # the 2026-11-26 camera run used (CT6_20261126T070352Z_fx2_W16: "site 0x00507dac: written and read back"). Q17 matches
     # the W17 hash in stash@{0}. Provenance: FX2_Report/emu/prep/recovered/PROVENANCE.md.
    "Q16": ("libJit_fx2_Q16.so", "33b6c37f06e27d1fbef960877eb838f2293feac0fe530f06bbf875970856cf55", "LOCAL DIAGNOSTIC: nop the 2560 refresh-watchdog crash at 0x507dae (lets L16 run without the force-exception, for a dump)"),
    "Q17": ("libJit_fx2_Q17.so", "e14a222e2105055aea605f7831187a5e87e2124df1ff2c8e57eb5a30f3df4629", "LOCAL DIAGNOSTIC: put back the refresh-watchdog crash at 0x507dae"),
    # The rear-screen step (optional, on top of the open-gate state): the same level 16/17 code with the screen words. There is no C step: the
    # FX2's own De-Squeeze Display is kept (its ratios are part of S16).
    "S16": ("libJit_fx2_S16.so", "dd8bb759cef4dc8f9b3c63722d3c51036217bb67bda5967c88ca093d8b8f9df0", "apply the screen words lcd32dsq_fx2_v1 (the 3:2 rear screen filled with the whole picture, the focus-frame rectangles, and De-Squeeze Display ratios for a 3:2 picture: 18 words)"),
    "S17": ("libJit_fx2_S17.so", "34075aa0bf39d67ca5623bc0913599fd3c2ada3916bb2ba99d63bc214339b0d8", "put back the screen words lcd32dsq_fx2_v1"),
    # LOCAL (2026-11-27, not from the kit author): the A7 IV kit's nrsoff_v1 at the FX2's address (helper/expected_words_nrsoff_fx2_v1.h:
    # CamNrOnOff 0x1f43381, guarded by the code that reads it). Same level 16/17 code as S16. Not run on any camera.
    # Letter Y since 2026-11-29: it was Z16 / Z17, but the public repo's pull request 18 gave Z16 / Z17 to og6144tcp_fx2_v1 (below),
    # and the public meaning wins. Same libraries, same bytes, only the file names changed.
    "Y16": ("libJit_fx2_Y16.so", "5500ad1164c29d1c18e04208c328d9941502dd1a773eca8f0b389f0e622193ea", "LOCAL: spatial noise reduction off nrsoff_fx2_v1 (the camera's own switch CamNrOnOff, byte 0x1f43381, 0 to 1)"),
    "Y17": ("libJit_fx2_Y17.so", "baf783cce46f43146fdf756a79f5d398ab7cfd73be1667f8855dc244bd34e57e", "LOCAL: put back spatial noise reduction (nrsoff_fx2_v1)"),
    # LOCAL (2026-11-27): the menu's De-Squeeze Display 1.3x shows 2.25:1 (a 3:2 frame through a 1.5x anamorphic lens) instead of S16's
    # 1.95:1 (helper/expected_words_dsq15_fx2_v1.h). On top of S16 only (its stock bytes are S16's). Display only. Not run on any camera.
    "A16": ("libJit_fx2_A16.so", "cd6f420299a297aab6c2df3665e3b799946615a4220f42d5a4f04e87d1119886", "LOCAL: De-Squeeze Display 1.3x entry shows 2.25:1 for 1.5x anamorphic lenses (dsq15_fx2_v1, on top of S16)"),
    "A17": ("libJit_fx2_A17.so", "f190f3c211b501d1ea8291439d2092b254c5be7a4be8844450eaafe1e0ac4764", "LOCAL: put back S16's 1.3x shape (1.95:1)"),
    # LOCAL 2026-12-04: the 1.6x preset (helper/expected_words_dsq16_fx2_v1.h), same two words as A16, d/n 12/5. Built with zig 0.13.0 and
    # the pinned flags (the same build rebuilds A16/A17 byte for byte). Emulator prediction (FX2_Report/emu/stage3_dsq): rear 2.40, EVF 2.41.
    "J16": ("libJit_fx2_J16.so", "1b2c4935c30c8b2e0df86ce51300d86af2e1d0ae9281fb9697fd14e5a5883339", "LOCAL: De-Squeeze Display 1.3x entry shows 2.40:1 for 1.6x anamorphic lenses (dsq16_fx2_v1, on top of S16)"),
    "J17": ("libJit_fx2_J17.so", "dbeba3738edb0b525173b67af49c606f4495551bcccb8b19ae4059bb92da5bda", "LOCAL: put back S16's 1.3x shape (1.95:1) after J16"),
    # LOCAL (2026-11-28, public repo commit 8564d97; folded into this branch 2026-12-04, libraries byte for byte): the viewfinder at 3:2.
    # The 4:3 viewfinder letterboxes the open gate's squeezed 16:9 display picture, but it follows De-Squeeze Display: E16 makes the
    # 1.3x entry 1.5:1 (helper/expected_words_dsq32_fx2_v1.h), so 1.3x shows the true 3:2 frame in the viewfinder and on the rear screen.
    # On top of S16 only; the same two words as A16 and J16 (one of them at a time). Display only.
    "E16": ("libJit_fx2_E16.so", "2358983cf12c11b6d3d25a06bc0f4e926a550453a05abdc2d6b15937b9ca18dc", "LOCAL: De-Squeeze Display 1.3x entry shows 3:2 (1.5:1), the true open-gate shape in the viewfinder (dsq32_fx2_v1, on top of S16)"),
    "E17": ("libJit_fx2_E17.so", "45759dbcb7575166d322a5ac5d7361bd4bc747666baaa105ead402f0ba65c5ee", "LOCAL: put back S16's 1.3x shape (1.95:1) after E16"),
    # LOCAL 2026-12-06: ARRI LogC4 in place of S-Log3 (FX2_Report/emu/logc4: design logc4_fx2_v1, readcheck.c levels 16/17, emu_step.py 19/19).
    # 2026-12-10 (LOCAL, FX2_Report/emu/og69/fastlc4): R16/R17 rebuilt LINE-BATCHED (-DLINE_BATCH, src/line_batch.inc): same sites, guards and
    # passes, one write per 64-byte line: ~227 transfers instead of ~5,400 (camera: ~11 s -> ~0.5 s). emu_fastlc4.py 36/36. Slow pins: c6a23c7b / bf72ae04.
    "R16": ("libJit_fx2_R16.so", "907217bdb8d20736fee83567962b47b914c08336959d92a8337b830aeb264dd3", "LOCAL: ARRI LogC4 in place of S-Log3 (logc4_fx2_v1: the 7 S-Log3 gamma records, 903 output words in coprocessor RAM; set Picture Profile gamma S-Log3)"),
    "R17": ("libJit_fx2_R17.so", "9de8f3ace256b8c3204df969a57ccd5ea07ec1f7ab20a86688f2d779f405e946", "LOCAL: put back the S-Log3 gamma records after R16"),
    # LOCAL 2026-12-07: ARRI Wide Gamut 4 in place of S-Gamut3.Cine (FX2_Report/emu/awg4: design awg4_fx2_v1 = table A of the backup block
    # 0x02a4000d, 39 words at 0x163FBCC; readcheck.c levels 16/17, step/emu_awg4_step.py 19/19; stock bytes = the firmware defaults = this
    # FX2's live block, dumplm 2026-12-07). Table A is in a BACKUP block: if the camera saves it to flash, a power-off does NOT undo C16; C17 does.
    "C16": ("libJit_fx2_C16.so", "7a8ef7d1684f7b481cf634e115dbd6dd0873b37eccba305653faa8f1adf4473f", "LOCAL: ARRI Wide Gamut 4 in place of S-Gamut3.Cine (awg4_fx2_v1: the 13 white-balance matrices of table A, 39 words in coprocessor RAM; set the gamut to S-Gamut3.Cine)"),
    "C17": ("libJit_fx2_C17.so", "c09a812edb5adb610a8730d0f02bd6715471891b9103a11ca472ad1f028949b4", "LOCAL: put back the S-Gamut3.Cine matrices after C16"),
    # LOCAL 2026-12-10 (FX2_Report/emu/red): RED Log3G10 (v3) in place of S-Log3 (O16/O17, design log3g10_fx2_v1: the same 903 words of the 7
    # S-Log3 records as R16, line-batched; check_red_design.py 13/13, step/emu_red_steps.py) and REDWideGamutRGB in place of S-Gamut3.Cine
    # (O18/O19, design rwg_fx2_v1: the same 39 words of table A as C16; step/emu_red_gamut.py). Each refuses the other look's bytes (R16/C16),
    # so LogC4/AWG4 must be put back (R17 C17) before O16 O18, and the other way round. Like C16, O18 outlives a power-off; O19 undoes it.
    "O16": ("libJit_fx2_O16.so", "7e51ff0fd08c7cf6409502ee48474be2941af79ab2d8e1b18d0065577109dc2c", "LOCAL: RED Log3G10 in place of S-Log3 (log3g10_fx2_v1: the 7 S-Log3 gamma records, 903 words in coprocessor RAM, line-batched; R16 must not be on)"),
    "O17": ("libJit_fx2_O17.so", "5e0d1e6a1ff5cba6eebf95ee29e1410ca0d34a1de5ae622cdef2e80e1983f581", "LOCAL: put back the S-Log3 gamma records after O16"),
    "O18": ("libJit_fx2_O18.so", "910da013eaba9be7e7a526f9d9ca0804b8a9876dc4c741fe191e00b4dc4de3a6", "LOCAL: REDWideGamutRGB in place of S-Gamut3.Cine (rwg_fx2_v1: the 13 white-balance matrices of table A, 39 words; C16 must not be on)"),
    "O19": ("libJit_fx2_O19.so", "6278620fc2a8fe469a665b3e1398394a32fe46eb70c35323fb7e231b7a4cb9a6", "LOCAL: put back the S-Gamut3.Cine matrices after O18"),
    # 2026-12-07 (LOCAL, FX2_Report/emu/og69): the public kit's 6.9K coprocessor steps C5/C6/C16/C17, byte for byte, renamed M5/M6/M16/M17
    # because this kit's C16/C17 are the AWG4 steps. 6912x2880 (2.4:1), NOT YET RUN ON AN FX2. emu: og69/step/emu_og69_steps.py (live stock dump).
    "M5": ("libJit_fx2_M5.so", "28733f8fb91126dcb883716937c8b999c559783868e29c1cdde732dfcddbb4dc", "LOCAL (public C5): apply the sensor-side design ogan7008_fx2_v1 for 6.9K (mode 0x8c0, NTSC: every sensor column, rows reduced 1.6 times)"),
    "M6": ("libJit_fx2_M6.so", "2f8f2ae334d64d797a9147a2dde05be726f63f2726a395a8ffff0cd412edf279", "LOCAL (public C6): put back the sensor-side design ogan7008_fx2_v1"),
    "M16": ("libJit_fx2_M16.so", "fe779455fd04cfda545f09c02c40881aeac6038ee5449ca006fd9941daca1645", "LOCAL (public C16): apply the output side ogan69cp_fx2_v1 for 6.9K (four scaler units, the output size 6912x2880)"),
    "M17": ("libJit_fx2_M17.so", "5d8aa485dca267bc510b18e364424988ac05af3dc2cb6571060315e926b67e0a", "LOCAL (public C17): put back the output side ogan69cp_fx2_v1"),
    # 2026-12-07 (LOCAL, FX2_Report/emu/og69/colour): the menu forms of R16/C16. LogC4 on the S-Log2 records (row 28) and AWG4 on table B
    # (S-Gamut3), so the Picture Profile menu switches: Gamma S-Log2 = LogC4, S-Log3 = stock; Color Mode S-Gamut3 = AWG4, S-Gamut3.Cine = stock.
    # readcheck.c levels 16/17; emu_colour_steps.py + emu_gamma_row28.py ALL PASS. NOT RUN ON A CAMERA. Apply C16 (if used) BEFORE G16.
    "I16": ("libJit_fx2_I16.so", "77c7d1a01f7674eac3621ada830e4539b2ce9feedc93b7796f91fa73b90a5359", "LOCAL: ARRI LogC4 in place of S-Log2 (logc4slog2_fx2_v1: the 7 S-Log2 gamma records, 903 words; set Picture Profile gamma S-Log2; S-Log3 stays stock)"),
    "I17": ("libJit_fx2_I17.so", "22e65c2fff595d6d51ad0be1993eaf33b276a23f47dba20541e28731c48ddd77", "LOCAL: put back the S-Log2 gamma records after I16"),
    "G16": ("libJit_fx2_G16.so", "0704a57dc2fe9b44432d72fe1afd50bdbda21c61d19e14b368ddc2e331e80fbd", "LOCAL: ARRI Wide Gamut 4 in place of S-Gamut3 (awg4b_fx2_v1: table B, 39 words; set Color Mode S-Gamut3; S-Gamut3.Cine stays stock)"),
    "G17": ("libJit_fx2_G17.so", "228c43bc8a4e966b1d45e462797300ca4504d4c080b6cdf45a6f75e1a72e3c88", "LOCAL: put back the S-Gamut3 matrices after G16"),
    # 2026-12-07 (LOCAL, FX2_Report/emu/og69/surprise): the 6.9K viewfinder at its true shape. og69 records the whole 3:2 sensor with rows
    # reduced 1.6 times, so with a 1.6x anamorphic lens the picture is 2.4:1; S16 leaves De-Squeeze 2.0x at 3:1. dsq24_fx2_v1 sets the code-5
    # pair to d 12 / n 5 (same mechanism as E16 for 1.3x). On top of S16. Display only. emu_dsq24_shape.py + emu_b16_step.py ALL PASS.
    "B16": ("libJit_fx2_B16.so", "b79b0b44b682924656a1e831043ae786e9f0e487998816b1947a77dc7fa24001", "LOCAL: De-Squeeze Display 2.0x shows 2.4:1, the true shape of 6.9K with a 1.6x anamorphic lens (dsq24_fx2_v1, on top of S16)"),
    "B17": ("libJit_fx2_B17.so", "dfe6d7aa236123d5d2f1b21239da0966dcd499230a1a45642660c5f3ff418cac", "LOCAL: put back S16's 2.0x shape (3:1) after B16"),
    # 2026-12-09 (LOCAL, FX2_Report/emu/og69/hdmi): HDMI at the true 3:2 with De-Squeeze Display 1.3x. The HDMI fit test (0x1fa0c0) scales the
    # 1.3x shape by the double at 0x1fa310 (1.3), so with E16 the HDMI picture is 1920x1280 and spills off; dsqh16_fx2_v1 sets that double
    # to 1.0 (two 4-byte words), so 1080p shows 1624x1080 and 2160p 3240x2160, centred. Rear screen and viewfinder unchanged. Guards: E16
    # applied and the 1.5 double stock. Put back with H17 BEFORE E17. emu_hdmi_fit.py 11/11 + emu_h16_step.py 19/19. NOT RUN ON A CAMERA.
    "H16": ("libJit_fx2_H16.so", "075f20c9b1d6c18ae735323d3a424dfe726364473344400bd0306d15161bc214", "LOCAL: HDMI shows the true 3:2 at De-Squeeze Display 1.3x (dsqh16_fx2_v1: the 1.3 factor of the HDMI fit test set to 1.0; on top of E16)"),
    "H17": ("libJit_fx2_H17.so", "977bcf7dabddcbe23df3051ce6587b91520b10181b94e6b698fb0f484c596ff0", "LOCAL: put back the HDMI 1.3 factor after H16 (run BEFORE E17)"),
    # Pull request 18 of the public repo (a contributor's, merged 2026-11-29; folded into the map the same day, libraries and headers byte for byte):
    # Open gate beyond 5.7K on a PAL FX2 (mode 0x880, XAVC S 4K 25p), og_beyond57k/README.md. Each size: sensor records (5/6), the output
    # words (16/17: output size and, from 6144x4096 up, the three key-0x5f2 output units enlarged), the encoder (19/20). PAL only.
    # 5760x4224 (ran on a PAL FX2 2026-11-28)
    "V5": ("libJit_fx2_V5.so", "113f545bd3d37307991852713e4e32fc79765e9ce7a28e7a03a7b6babca78235", "apply the sensor side og4224n880_fx2_v1 (PAL 0x880: 5.7K cells and stored record, first-stage records 5760x4224)"),
    "V6": ("libJit_fx2_V6.so", "3127f1c06236823eb1e44feb089703d15d1b51f346b877115a5ca29749987304", "put back the sensor side og4224n880_fx2_v1"),
    "V16": ("libJit_fx2_V16.so", "e585ce955b07f78693c83c5066877c7cbc7220edfc72407eecb623d8c22b7230", "apply the output side og4224cp_fx2_v1 (og57cp_fx2_v3 with the output size 5760x4224: same 30.8 MB unit)"),
    "V17": ("libJit_fx2_V17.so", "532bba8fc77e336272d19b7a552babcd2c0c3de87d1d5bc0cdae370504683427", "put back the output side og4224cp_fx2_v1"),
    "V19": ("libJit_fx2_V19.so", "d7ee30470bc96afd2a2f23fa7ce88b2dcf26789488e99f701d3e2bfb57126dd0", "apply the encoder side ogfile4224_fx2_v1 (5.7K encoder with raster heights 4224, first-core rows 2112, MP4 height 4224)"),
    "V20": ("libJit_fx2_V20.so", "28c4a16884a01e854279d510eabb3d7afb876763dc27cd68f0e69492b51d8375", "put back the encoder side ogfile4224_fx2_v1"),
    # 6144x3968 (ran on a PAL FX2 2026-11-28)
    "X5": ("libJit_fx2_X5.so", "94227037a63826752085edca7f1073ac8f9567afed6d0281834b4454ec7f13b4", "apply the sensor side og6144n880_fx2_v1 (PAL 0x880: first-stage records 6144x3968, colpad 10, rowpad 6)"),
    "X6": ("libJit_fx2_X6.so", "3e7c94b25c5c1132e0502bdfdb2f1234429e41d18ee27b3c2c675b49a640c196", "put back the sensor side og6144n880_fx2_v1"),
    "X16": ("libJit_fx2_X16.so", "04a2a62125eb2fbff51561c8e5280d0ae575dda514e3874eb54af77cf7f50d4a", "apply the output side og6144cp_fx2_v1 (output size 6144x3968, same 30.8 MB unit)"),
    "X17": ("libJit_fx2_X17.so", "5bc163305c4ebea792d55b13372312ad7b0c603ba8c3fbd613aa2c27045a2490", "put back the output side og6144cp_fx2_v1"),
    "X19": ("libJit_fx2_X19.so", "bffb6b855cbbd3fef7e9e562ed253c5b262ac7678ae1af4d5a655c6b63f9695f", "apply the encoder side ogfile6144_fx2_v1 (raster 6144x3968, +0x4c 9216, first-core rows 1984, MP4 size 6144x3968)"),
    "X20": ("libJit_fx2_X20.so", "1adf8b908b5c943b120ffcee8787fd9206d8c2b970f9e582b8f83ba9c1e6c97c", "put back the encoder side ogfile6144_fx2_v1"),
    # 6144x4096 (ran on a PAL FX2 2026-11-28)
    "Z5": ("libJit_fx2_Z5.so", "a56a81e88d55f79ffdd4b3da16b5d9c56b2eedb6f52a43e3b15d79dd3f6c1c61", "apply the sensor side og6144tn880_fx2_v1 (PAL 0x880: first-stage records 6144x4096, square pixels)"),
    "Z6": ("libJit_fx2_Z6.so", "fe8405a99199ff165af60a16c8c40b9f08a9964a66c940e90f2a046906b79fe4", "put back the sensor side og6144tn880_fx2_v1"),
    "Z16": ("libJit_fx2_Z16.so", "df908c6afbf67d902231550bf61840bb225157cf45ea1477bab5ceb1d8160d61", "apply the output side og6144tcp_fx2_v1 (output size 6144x4096, output unit 32,505,856 B instead of 30,824,400)"),
    "Z17": ("libJit_fx2_Z17.so", "fbe9986c5bfe2fcbcf3fd8dda5c039e76e88665de7595426de76825bd8165777", "put back the output side og6144tcp_fx2_v1"),
    "Z19": ("libJit_fx2_Z19.so", "ad0978ff51ff52fa6363bc7a13d664d007cd63cb623c95ec894e6feae5875c8b", "apply the encoder side ogfile6144t_fx2_v1 (raster 6144x4096, MP4 size 6144x4096)"),
    "Z20": ("libJit_fx2_Z20.so", "2489ea03d1c3c19a2b60c572188ed5f1e9c17809bc3d86b916570bc2108ddd39", "put back the encoder side ogfile6144t_fx2_v1"),
    # 6528x4224 (ran on a PAL FX2 2026-11-28)
    "T5": ("libJit_fx2_T5.so", "adf336a3982e33ed6d9f0665ac2a165987a04c59943d112d526598e540be4600", "apply the sensor side og6528mn880_fx2_v1 (PAL 0x880: first-stage records 6528x4224, L source width pinned 3548)"),
    "T6": ("libJit_fx2_T6.so", "a79a562a3fa5cc8dab3d21fe09b047274419a1349afaf120fb29437fd5177080", "put back the sensor side og6528mn880_fx2_v1"),
    "T16": ("libJit_fx2_T16.so", "650b6b6dda47b766cb9f9b3fdcfda359006b7d4f32d96e1d9f4eb5d78f092831", "apply the output side og6528mcp_fx2_v1 (output size 6528x4224, output unit 34,734,080 B instead of 30,824,400)"),
    "T17": ("libJit_fx2_T17.so", "a694ede1cdb31e451d33e29e842934e6415d0b0e03d8a325901d720e311ddf8e", "put back the output side og6528mcp_fx2_v1"),
    "T19": ("libJit_fx2_T19.so", "38c9cb854778cd46efcc1ee3184dbdb81bc71395ac5d07ce355bdf0709d9006d", "apply the encoder side ogfile6528m_fx2_v1 (raster 6528x4224, first-core rows 2112, MP4 size 6528x4224)"),
    "T20": ("libJit_fx2_T20.so", "6ab7e0afbf45fc86627402d44ba771d8bdb4c4b2776b34b3cb7dd2345d7143c6", "put back the encoder side ogfile6528m_fx2_v1"),
    # 6528x4288 (ran on a PAL FX2 2026-11-28)
    "D5": ("libJit_fx2_D5.so", "a566e67bd8fc44f2271264544b80369aedaced1000feb2075d4b528a1b13e1b9", "apply the sensor side og6528gn880_fx2_v1 (PAL 0x880: first-stage records 6528x4288, L source width pinned 3548)"),
    "D6": ("libJit_fx2_D6.so", "e214eaac55e93687086044bd5940357aecfdadf0757c31e16c09811e1bae2075", "put back the sensor side og6528gn880_fx2_v1"),
    "D16": ("libJit_fx2_D16.so", "501f4f664622317231561b6757313267fb243a497ef86417ad30427f5cd230f9", "apply the output side og6528gcp_fx2_v1 (output size 6528x4288, output unit 35,258,368 B instead of 30,824,400)"),
    "D17": ("libJit_fx2_D17.so", "03cd0ad02aa8d77993b6252597b5174c41dbd7c0b6a4269ecaf43ace202a3000", "put back the output side og6528gcp_fx2_v1"),
    "D19": ("libJit_fx2_D19.so", "6bffbe076b5f021b772b5dc0f3138492d3a15b9b90cd283c547be92c657425fe", "apply the encoder side ogfile6528g_fx2_v1 (raster 6528x4288, first-core rows 2144, MP4 size 6528x4288)"),
    "D20": ("libJit_fx2_D20.so", "e2d6edd34a9c02aceb65762c04f856ff7099b3af084d261a50fd0ed5d42fe03b", "put back the encoder side ogfile6528g_fx2_v1"),
    # Kit 1.0 (2026-11-29): the A7 IV's De-Squeeze Display menu (dsqmenu_v7) ported to the FX2 1.01 as dsqmenu_fx2_v1 (modding/FX2_PORT_DSQMENU.md,
    # F1259): appFw.so's menu tables in main-processor memory (through /proc/self/mem) and a code block that sets the preview lines S16 sets up.
    # The A7 IV helper's levels 36-38 (readcheck.c unchanged, -DPB_H=helper_pp/expected_pb_dsqmenu_fx2_v1.h, helper_pp/build_pp.sh); U36 is the
    # read-only check of the same sites (map only). After S16, its put back before S17 (fx2_apply.py --dsq-menu). Emulated; NOT RUN on an FX2.
    "U37": ("libJit_fx2_U37.so", "e8737c57dc2afc403cdcaf638615011227081d36b2799ffbd896f46ee24058f6", "apply the De-Squeeze Display menu dsqmenu_fx2_v1 (3:2, 2:1, 2.25:1, 2.39:1, 2.55:1, 1.33V, 1.5V, 1.6V, 1.7V in movie and stills, a custom key)"),
    "U38": ("libJit_fx2_U38.so", "38c82cf261bd55cf7ba2f5da2f0e707f1de758fd5cd768b54c4c0d927ae9affb", "put back the De-Squeeze Display menu dsqmenu_fx2_v1"),
}
# --- loader steps: begin (helper_fx2/sdboot/update_runner.py writes this block)
# The start-up loader, build fx2boot_playkeys_v4h ("sdboot": helper_fx2/sdboot/, modding/FX2_SDBOOT.md). W1..W29, W80..W107 bring its files to the camera's RAM disk
# (/tmp_wbshd, nothing on flash), W50..W53 choose what its helper applies (RAM copy), W30 runs the helper once from RAM, W42 reads its status;
# W40 INSTALLS it on flash (/etc/fx2boot and /etc/ld.so.preload) and W41 removes it. A step in LOADER_FLASH can write the camera's flash:
# it needs --writes-flash besides --writes-memory. A battery change does not undo a flash step; W41 does.
LOADER_STEPS = {
    "W1": ("sdboot/libJit_fx2_W1.so", "e19f29745d02dba20ff543ce7c6ba15007f6079933c7b297cb0927a9526e69b8", "RAM only: bring fx2boot.sh (59123 bytes, piece 1 of 2) of the start-up loader to the camera's RAM disk"),
    "W2": ("sdboot/libJit_fx2_W2.so", "669cffa65fd066c59b3c32f2356f2f347951002d18f408b485c27cd88e291b64", "RAM only: bring fx2boot.sh (59123 bytes, piece 2 of 2) of the start-up loader to the camera's RAM disk"),
    "W3": ("sdboot/libJit_fx2_W3.so", "4e55353de49c5833a0c29634e95e6a13778d31232ea085c888b2503f90a14fed", "RAM only: bring fx2boot_coldboot.sh (3003 bytes) of the start-up loader to the camera's RAM disk"),
    "W4": ("sdboot/libJit_fx2_W4.so", "1b5ba66669f0bc7381a6420e1dc2c276f17213024debfad0de0a064fab29765b", "RAM only: bring fx2cp.so (6136 bytes) of the start-up loader to the camera's RAM disk"),
    "W5": ("sdboot/libJit_fx2_W5.so", "8b6ebeafdd9b1d75bb4b351a3a16852fd05c8de8c50ad36b543587b72ed26c51", "RAM only: bring fx2hook.so (10784 bytes) of the start-up loader to the camera's RAM disk"),
    "W6": ("sdboot/libJit_fx2_W6.so", "ddf0af7237e93229d1ebe8edabb72d7896ea50f5a562e3d4f5a96eb8440ffab1", "RAM only: bring libJit_fx2_X21.so (65072 bytes, piece 1 of 2) of the start-up loader to the camera's RAM disk"),
    "W7": ("sdboot/libJit_fx2_W7.so", "4293ac69e8cd87c09a4e9e5498390d91fb3eb1158edffecbb99103f4a0f32d4b", "RAM only: bring libJit_fx2_X21.so (65072 bytes, piece 2 of 2) of the start-up loader to the camera's RAM disk"),
    "W8": ("sdboot/libJit_fx2_W8.so", "0fd4875a1aec127afcf9ff7e9e254a7a6bfbb7893f725b7fb15946d7f28171b6", "RAM only: bring libJit_fx2_X18.so (26864 bytes) of the start-up loader to the camera's RAM disk"),
    "W9": ("sdboot/libJit_fx2_W9.so", "1d37ee76706687963889a9ae304db74a287b413b9a43cba079b3968b9a5dfd91", "RAM only: bring libJit_fx2_X19.so (27672 bytes) of the start-up loader to the camera's RAM disk"),
    "W10": ("sdboot/libJit_fx2_W10.so", "fc6ba439a06677536d6de2ed91ac8138c79e31b85211bf3ee9a5e8ef5da7a30b", "RAM only: bring libJit_fx2_X20.so (27688 bytes) of the start-up loader to the camera's RAM disk"),
    "W11": ("sdboot/libJit_fx2_W11.so", "efef0c79bfd4ea78302b6ed3e6371ed7dfb66b16d56eadd40d24f200be05dc9b", "RAM only: bring libJit_fx2_X22.so (36912 bytes) of the start-up loader to the camera's RAM disk"),
    "W12": ("sdboot/libJit_fx2_W12.so", "36ce6dcb3c5f59b1c1fd07642c2edbfba02de4d95815e69e3e8900ace798bec9", "RAM only: bring libJit_fx2_X23.so (36920 bytes) of the start-up loader to the camera's RAM disk"),
    "W13": ("sdboot/libJit_fx2_W13.so", "8680fa5126707121f18c04769524f7068df84f9164e0b1b03e491be7af1835aa", "RAM only: bring libJit_fx2_L13.so (19832 bytes) of the start-up loader to the camera's RAM disk"),
    "W14": ("sdboot/libJit_fx2_W14.so", "678441b77976908f14ee17ad22fa24c9f6ad9af470213815d02cac9d4bbba6e7", "RAM only: bring libJit_fx2_H5.so (31680 bytes) of the start-up loader to the camera's RAM disk"),
    "W15": ("sdboot/libJit_fx2_W15.so", "1acb59bad297900db09deb894535912a7591b8d88a7a7b9065ec67f00a216e3a", "RAM only: bring libJit_fx2_P5.so (31696 bytes) of the start-up loader to the camera's RAM disk"),
    "W16": ("sdboot/libJit_fx2_W16.so", "4caaeb6e9bf31d206665f23e417a070c82e827e79be77d09f675fe978787dd3c", "RAM only: bring libJit_fx2_L5.so (31680 bytes) of the start-up loader to the camera's RAM disk"),
    "W17": ("sdboot/libJit_fx2_W17.so", "d44d3d1609a2dbb644ac4928424eff636f176a86fa654dd759694838edd6baa4", "RAM only: bring libJit_fx2_L16.so (16232 bytes) of the start-up loader to the camera's RAM disk"),
    "W18": ("sdboot/libJit_fx2_W18.so", "c287ef84f1213be92c88849b49412c0433b229acdc2404ad82434bf67fc25e2a", "RAM only: bring libJit_fx2_S16.so (17368 bytes) of the start-up loader to the camera's RAM disk"),
    "W19": ("sdboot/libJit_fx2_W19.so", "65bf1b7ee45059712623c9ed1cdb4fb63a84e306e1e15c1082984c4c5d66bf31", "RAM only: bring libJit_fx2_K5.so (31680 bytes) of the start-up loader to the camera's RAM disk"),
    "W20": ("sdboot/libJit_fx2_W20.so", "58d8f056b403f82720bb33e11ec51632b694dc05b8a247ab8bd9fef726725e74", "RAM only: bring libJit_fx2_J5.so (31680 bytes) of the start-up loader to the camera's RAM disk"),
    "W21": ("sdboot/libJit_fx2_W21.so", "71cde273b56db39a64b5205326972b88d46b53edb3c31a8430c594dfd9c63038", "RAM only: bring libJit_fx2_K16.so (16824 bytes) of the start-up loader to the camera's RAM disk"),
    "W22": ("sdboot/libJit_fx2_W22.so", "9e3ecfdef4684b1717a789ed440d06ded39778b310fd09b48f29ac4fd3a671f0", "RAM only: bring libJit_fx2_U37.so (36024 bytes) of the start-up loader to the camera's RAM disk"),
    "W23": ("sdboot/libJit_fx2_W23.so", "62e76d4c8b44343f6b2ec8985a2c24dece2bff91cd24fecee84aec284fa9c832", "RAM only: bring libJit_fx2_E16.so (16472 bytes) of the start-up loader to the camera's RAM disk"),
    "W24": ("sdboot/libJit_fx2_W24.so", "3338175a579713bd9583deb1daf6b2b7be2aab544166d1ceb30ed56dd052c838", "RAM only: bring libJit_fx2_R16.so (29704 bytes) of the start-up loader to the camera's RAM disk"),
    "W25": ("sdboot/libJit_fx2_W25.so", "e6158be99477ee86e3789c308a433e55699bf015e87351d83f8f7b5b51a01dea", "RAM only: bring libJit_fx2_C16.so (16984 bytes) of the start-up loader to the camera's RAM disk"),
    "W26": ("sdboot/libJit_fx2_W26.so", "35d3fb46980381b8e65a90db04b50321807486fcad9b2892e05981de606c4e7c", "RAM only: bring libJit_fx2_X24.so (36912 bytes) of the start-up loader to the camera's RAM disk"),
    "W27": ("sdboot/libJit_fx2_W27.so", "891e0adc85792408ff1a0214dab866073227df0f4460d07ab754f81840f63816", "RAM only: bring libJit_fx2_X25.so (36920 bytes) of the start-up loader to the camera's RAM disk"),
    "W28": ("sdboot/libJit_fx2_W28.so", "4830f1a47e30ecd6a12cb4b54b7870cec1ac88bec13ee054a45bedb94f1d1539", "RAM only: bring libJit_fx2_X26.so (9744 bytes) of the start-up loader to the camera's RAM disk"),
    "W29": ("sdboot/libJit_fx2_W29.so", "d85c0cf925248bf2791eff7bde5b2a53f3b9ab26cba79a47a20fe35279f5ffb8", "RAM only: bring libJit_fx2_M5.so (31680 bytes) of the start-up loader to the camera's RAM disk"),
    "W80": ("sdboot/libJit_fx2_W80.so", "74aa2f0b9f15ac1c860bed1f1035f3149dcb5435ee1484f81e7206741b3bd55e", "RAM only: bring libJit_fx2_M16.so (16840 bytes) of the start-up loader to the camera's RAM disk"),
    "W81": ("sdboot/libJit_fx2_W81.so", "6b2c1b3dd0fbfeb1bf05bd4eeeab33ae3b42c373440c41931f8bb03282343f14", "RAM only: bring libJit_fx2_I16.so (28056 bytes) of the start-up loader to the camera's RAM disk"),
    "W82": ("sdboot/libJit_fx2_W82.so", "210d1dbedc422151ac8f38b35f405521712e5f650afb9cd82182a03312aace66", "RAM only: bring libJit_fx2_G16.so (16984 bytes) of the start-up loader to the camera's RAM disk"),
    "W83": ("sdboot/libJit_fx2_W83.so", "780cfd81a694d2e61719b91c823b9a146323f4c93b9c836d0ac20ad48a4d69fb", "RAM only: bring libJit_fx2_B16.so (16472 bytes) of the start-up loader to the camera's RAM disk"),
    "W84": ("sdboot/libJit_fx2_W84.so", "f5028f4140f92c8f24b80dca58273f45c43e6596663f82e7b746d4fbc1dbd284", "RAM only: bring libJit_fx2_X27.so (45992 bytes) of the start-up loader to the camera's RAM disk"),
    "W85": ("sdboot/libJit_fx2_W85.so", "a79a563a6c726cb243235f70d5080278738271eb8db7600d34f72eecee26137d", "RAM only: bring libJit_fx2_X28.so (29320 bytes) of the start-up loader to the camera's RAM disk"),
    "W86": ("sdboot/libJit_fx2_W86.so", "26e0eaf7db89f87d604f73f116e02205116f8b1555e3dc4d2a0c570f3a4c884d", "RAM only: bring libJit_fx2_R17.so (29704 bytes) of the start-up loader to the camera's RAM disk"),
    "W87": ("sdboot/libJit_fx2_W87.so", "0ae9ce46b2179262e1c3e6a5fe678951b6a74257470a6097126c251b2cb205df", "RAM only: bring libJit_fx2_C17.so (17000 bytes) of the start-up loader to the camera's RAM disk"),
    "W88": ("sdboot/libJit_fx2_W88.so", "58997ae9ae8e52cc38417e616e71a8e4be99274f9ce8a05fce8362163ab6c4df", "RAM only: bring libJit_fx2_X29.so (37168 bytes) of the start-up loader to the camera's RAM disk"),
    "W89": ("sdboot/libJit_fx2_W89.so", "5fc91822e47398962b634cec1ebb31dd2193627dfbdd4366b45374a6322ee515", "RAM only: bring libJit_fx2_X30.so (36088 bytes) of the start-up loader to the camera's RAM disk"),
    "W90": ("sdboot/libJit_fx2_W90.so", "a6a46fb0bacf47d458ae480b1078520f86500338d68ff86f6ba38bcb73a1db11", "RAM only: bring libJit_fx2_X31.so (32544 bytes) of the start-up loader to the camera's RAM disk"),
    "W91": ("sdboot/libJit_fx2_W91.so", "dc7d9a0299c06d7bd82e9875d6bc13dd0239421a469da375b9393df53e4d4d38", "RAM only: bring libJit_fx2_E17.so (16472 bytes) of the start-up loader to the camera's RAM disk"),
    "W92": ("sdboot/libJit_fx2_W92.so", "85eeb0ad3b983aabf1ff7d9ce77a702cb043b60d83a6fa9ec1221c6a93096120", "RAM only: bring libJit_fx2_S17.so (17368 bytes) of the start-up loader to the camera's RAM disk"),
    "W93": ("sdboot/libJit_fx2_W93.so", "9bb935c2c451e185c3154761a9d1b669ab63097cda0287a24176345af9b7573d", "RAM only: bring libJit_fx2_K17.so (16840 bytes) of the start-up loader to the camera's RAM disk"),
    "W94": ("sdboot/libJit_fx2_W94.so", "27a4ddd42ab8406fd78b48c05899079d2022b9769310b77b9ca379106b7b2f1e", "RAM only: bring libJit_fx2_K6.so (31696 bytes) of the start-up loader to the camera's RAM disk"),
    "W95": ("sdboot/libJit_fx2_W95.so", "68e8ad16cc71d4526ffdb698cb8bba68fbbd37621bd5053c91a18963a3dfc76d", "RAM only: bring libJit_fx2_L14.so (19832 bytes) of the start-up loader to the camera's RAM disk"),
    "W96": ("sdboot/libJit_fx2_W96.so", "875f5cc53c9a49094a8ec407c35d55b55d5eadda990e0c906a0f3925ac1c1bb1", "RAM only: bring libJit_fx2_O16.so (29704 bytes) of the start-up loader to the camera's RAM disk"),
    "W97": ("sdboot/libJit_fx2_W97.so", "f283fdc2e1e93ff2438c38d1f986cf6fd064c03c9fe7ef39ba09816311610e93", "RAM only: bring libJit_fx2_O17.so (29704 bytes) of the start-up loader to the camera's RAM disk"),
    "W98": ("sdboot/libJit_fx2_W98.so", "55379b0f29b48c8a3a82fb3e2250da8fd1d51666819b959e93856bfa9be80f43", "RAM only: bring libJit_fx2_O18.so (16984 bytes) of the start-up loader to the camera's RAM disk"),
    "W99": ("sdboot/libJit_fx2_W99.so", "c65faabf7db6a1fb82e3181d76e12f800196b230307cc5ef04a62a51a39b20b6", "RAM only: bring libJit_fx2_O19.so (17000 bytes) of the start-up loader to the camera's RAM disk"),
    "W100": ("sdboot/libJit_fx2_W100.so", "449dc7c56b8572d080898717a2b18d9a117c8cf2e3de85bb8499835b9c0ae0da", "RAM only: bring libJit_fx2_X32.so (22296 bytes) of the start-up loader to the camera's RAM disk"),
    "W101": ("sdboot/libJit_fx2_W101.so", "0f5e8b7038ebb6d58d3f89d6256f73d9c1a24c92fd068f6eccb429280cf51ba7", "RAM only: bring libJit_fx2_X33.so (26856 bytes) of the start-up loader to the camera's RAM disk"),
    "W102": ("sdboot/libJit_fx2_W102.so", "470d5c5fb16e325c7edbf30c4646b66fc97070f36fe8b2f9f47d337ca7f94601", "RAM only: bring libJit_fx2_X34.so (26848 bytes) of the start-up loader to the camera's RAM disk"),
    "W103": ("sdboot/libJit_fx2_W103.so", "91c2866e2e178e4b3b769a53005b47a8bf59ff3a9333f09e4c4d4a8997cc1002", "RAM only: bring libJit_fx2_X35.so (22304 bytes) of the start-up loader to the camera's RAM disk"),
    "W104": ("sdboot/libJit_fx2_W104.so", "7311509fae537ed5a6844f48afe42f4c6d969a43c20936b983f95e34b61d6a72", "RAM only: bring libJit_fx2_X36.so (13632 bytes) of the start-up loader to the camera's RAM disk"),
    "W105": ("sdboot/libJit_fx2_W105.so", "9d3d068d1a527d732967bef80beafa0b4d346b62cab6df669e32811d3e2061fa", "RAM only: bring libJit_fx2_X37.so (36896 bytes) of the start-up loader to the camera's RAM disk"),
    "W106": ("sdboot/libJit_fx2_W106.so", "4cd67eb548c84d14f7fed8347cf3063a863631f98c8bfc2d80aa15793cb02262", "RAM only: bring libJit_fx2_X38.so (36904 bytes) of the start-up loader to the camera's RAM disk"),
    "W107": ("sdboot/libJit_fx2_W107.so", "ff73daf0ca8695691c5a42bdbe2e23a08fdf1fd282312649f962175763b8d31c", "RAM only: bring libJit_fx2_X39.so (12880 bytes) of the start-up loader to the camera's RAM disk"),
    "W108": ("sdboot/libJit_fx2_W108.so", "8ce95a3847904178145e08eae07702ea7252e0259f50835fea67a4f0688e7ffe", "RAM only: bring libJit_fx2_V16.so (16528 bytes) of the start-up loader to the camera's RAM disk"),
    "W109": ("sdboot/libJit_fx2_W109.so", "26955c9503ad56e53b5f7f3567263cb955502f3d3989609d17009f6aa5ae89e2", "RAM only: bring libJit_fx2_V17.so (16512 bytes) of the start-up loader to the camera's RAM disk"),
    "W30": ("sdboot/libJit_fx2_W30.so", "5b6fd612babb097a570cb26f2640cf4174df6057e116f098bab663fd1b019890", "RAM only: start the start-up loader's helper once, now, from the RAM copy (the chosen plan); no flash is written"),
    "W40": ("sdboot/libJit_fx2_W40.so", "1f5091054e4de3df5e500456f866097a95c4a2d6179e8dcae7747ad0f786d1f8", "FLASH: install the start-up loader (copies its checked files to /etc/fx2boot and writes /etc/ld.so.preload)"),
    "W41": ("sdboot/libJit_fx2_W41.so", "dad0fb886afa0389ae0ec5476708cf352e406a9c961af8234d7e379350d3f35e", "FLASH: uninstall the start-up loader (removes /etc/ld.so.preload first, then /etc/fx2boot and earlier research builds' files)"),
    "W42": ("sdboot/libJit_fx2_W42.so", "9a13b9009a6e99951175478e2ea108537a2a08f8038ddfbe001d79891519a60f", "read-only: status of the start-up loader (what is installed, the plan, the helper's last report)"),
    "W50": ("sdboot/libJit_fx2_W50.so", "1d252b0d77c7999e5c02fd08c65bcffaebe116400885867b1368d538f5bdd1c2", "RAM only: choose the helper's plan: check (read-only: reads the coprocessor and encoder sites from outside the camera application)"),
    "W51": ("sdboot/libJit_fx2_W51.so", "ecbcda6732c92a464523d3f1dd6c80a6793210d5b1a9692a93b55e41cb0ddef7", "RAM only: choose the helper's plan: og2560 (the 3840x2560 open gate, 23.98p/24p: L13 H5 L16 X19 S16)"),
    "W52": ("sdboot/libJit_fx2_W52.so", "263e746f50fc7057187e66e7e5b4a6b257fa66dfbf98d3d9bcf8371c13ae9860", "RAM only: choose the helper's plan: og2560pal (the 3840x2560 open gate on a PAL-set camera, 25p: L13 P5 L16 X19 S16)"),
    "W53": ("sdboot/libJit_fx2_W53.so", "09cf2063e1619bfa5962c2245a6cbc9ce1ca49ae6169630a5486d0aad9c389e2", "RAM only: choose the helper's plan: squeeze (the squeezed open gate: X20 L13 L5 S16)"),
    "W54": ("sdboot/libJit_fx2_W54.so", "bff1509e80b10a2abee7296e99e56f482c6e32fd90c9c25410ca1936dc9f843c", "RAM only: choose the helper's plan: og57 (5.7K, 5760x3840 at 300 Mbps on the 100M+ settings, 23.98p/24p: L13 K5 K16 X22 S16)"),
    "W55": ("sdboot/libJit_fx2_W55.so", "8d53ea7d7337546f8968ba9372362751b6b372e64be8bcefcf21954a1580c7aa", "RAM only: choose the helper's plan: og57pal (5.7K on a PAL-set camera, 25p: L13 J5 K16 X22 S16)"),
    "W58": ("sdboot/libJit_fx2_W58.so", "abb19338a45e1e5740ec64b1fa648df996482d18edab94ab3c11997bec7b73cd", "FLASH (one empty file): switch the start-up hook off (/etc/fx2boot/off)"),
    "W59": ("sdboot/libJit_fx2_W59.so", "f415a8467fe6f53bfeceef380844f27e3808f60a38f58ddbfe86261afcb446e3", "FLASH: switch the start-up hook on again (removes /etc/fx2boot/off)"),
    "W60": ("sdboot/libJit_fx2_W60.so", "d444c4190a542f92a2a4308dc094d0a9692dd7f7118a4e0eb921f6cf711313ed", "RAM only: choose the helper's plan: og2560dsq (og2560 + the De-Squeeze Display menu dsqmenu_fx2_v1: L13 H5 L16 X19 S16 U37)"),
    "W61": ("sdboot/libJit_fx2_W61.so", "e345538d66343c62504478d370af9a5b99a0e656322a443edb3d6483e18fbb53", "RAM only: choose the helper's plan: og2560paldsq (og2560pal + the De-Squeeze Display menu: L13 P5 L16 X19 S16 U37)"),
    "W62": ("sdboot/libJit_fx2_W62.so", "f6efec1a47d7ef919212815163363fe09be476592efe9698528dfe37845ead55", "RAM only: choose the helper's plan: og57dsq (og57 + the De-Squeeze Display menu: L13 K5 K16 X22 S16 U37)"),
    "W63": ("sdboot/libJit_fx2_W63.so", "f4ca4f965f864e908a6922d0af6e5c815530633144d900037fdb02392baa9038", "RAM only: choose the helper's plan: og57paldsq (og57pal + the De-Squeeze Display menu: L13 J5 K16 X22 S16 U37)"),
    "W64": ("sdboot/libJit_fx2_W64.so", "4ed3bb33d20fa8a793d382ba5bd471e9e9d40d323b2bff66cf5fdfe9ad80d9c0", "RAM only: choose the helper's plan: og57evf (og57 + the viewfinder at 3:2 through De-Squeeze Display 1.3x, E16: L13 K5 K16 X22 S16 E16)"),
    "W65": ("sdboot/libJit_fx2_W65.so", "a8625479a46c8f3490881fca64ac7b56f87d27c130b99de730a79338edfc79d6", "RAM only: choose the helper's plan: og57palevf (og57pal + the viewfinder at 3:2, E16: L13 J5 K16 X22 S16 E16)"),
    "W66": ("sdboot/libJit_fx2_W66.so", "6048603aea7f6ecde9fab2720618fb487255a5dc7ee10a1494cf3960edf6e9b8", "RAM only: choose the helper's plan: og57evflogc4 (og57evf + ARRI LogC4 in place of S-Log3, R16: L13 K5 K16 X22 S16 E16 R16)"),
    "W67": ("sdboot/libJit_fx2_W67.so", "491cd38d9335033b311db90185593edd38ecf4b177e7e45edc9c2f8169c6119a", "RAM only: choose the helper's plan: og57evflc4awg4 (og57evflogc4 + ARRI Wide Gamut 4 in place of S-Gamut3.Cine, C16: L13 K5 K16 X22 S16 E16 R16 C16)"),
    "W68": ("sdboot/libJit_fx2_W68.so", "a98814fba94bbef6c8c61f5ef8f5ee6a3e7534df47fff74b85beb5ebab336508", "RAM only: choose the helper's plan: og69 (6.9K, 6912x2880 2.4:1 for 1.6x anamorphic lenses, 23.98p/24p; NOT YET RUN ON AN FX2: -X23 L13 M5 M16 X24 S16 B16)"),
    "W69": ("sdboot/libJit_fx2_W69.so", "3e76720436287d986d54804d135fecbceb636224eeef8b2f1b5b10ea4871cbc7", "RAM only: choose the helper's plan: og69lc4awg4 (og69 + ARRI LogC4 + AWG4, R16 C16: -X23 L13 M5 M16 X24 S16 B16 R16 C16)"),
    "W70": ("sdboot/libJit_fx2_W70.so", "2f14748036a7db4b973e94a00b5006c918bf453be692f8a8662a24201ef633be", "RAM only: choose the helper's plan: menu (Sony's De-Squeeze Display picks at power-on: 2.0x = og69 6.9K, Off / 1.3x = og57evf 5.7K)"),
    "W71": ("sdboot/libJit_fx2_W71.so", "a7d7e71f4d2b2a24bd3cb3ca668bcfddc1b286740d5f9a4bf605f0ddaa57583e", "RAM only: choose the helper's plan: menulc4awg4 (as menu, with ARRI LogC4 + AWG4 on both: 2.0x = og69lc4awg4, Off / 1.3x = og57evflc4awg4)"),
    "W72": ("sdboot/libJit_fx2_W72.so", "d87562ee32a21ccf0f901c6249ee6dce64b2793ac5960916c5ad1aad681adbfe", "RAM only: choose the helper's plan: menuall (De-Squeeze picks 2.0x = 6.9K / Off, 1.3x = 5.7K; Picture Profile picks the look: S-Log2 = LogC4, S-Gamut3 = AWG4, S-Log3 / S-Gamut3.Cine = stock; I16 G16)"),
    "W73": ("sdboot/libJit_fx2_W73.so", "153b456892e137d2268f29676f61b3ac2797279b1e4e2624ef2b30f334018e82", "RAM only: choose the helper's plan: og57lc4probe (og57evflc4awg4 with the read-only card check X29 first, then the mode probe X28: 30 s of the STILL/MOVIE words and a mode badge on the screen; X29, L13 K5 K16 X22 S16 E16 R16 C16, X28)"),
    "W74": ("sdboot/libJit_fx2_W74.so", "08088cc7fffa9fd53f854d68b507a8f4ef97b1db581cd447217a2b4cd9b934b2", "RAM only: choose the helper's plan: cardsel (FX2BOOT/SETTINGS.TXT on the card picks at power-on, read by X29: gate=57k|off, log=logc4|slog3, gamut=awg4|sgamut3cine, probe=keys|off (keys: the button probe X30 after the plan, 74 s), trigger=power|keys (keys: nothing at power-on; hold C1 2 s in STILL = open gate, C2 = colour, C3 = RED Log3G10 + REDWideGamutRGB, hold again = back to stock; key watcher X31); no file = og57evflc4awg4; anything not understood = stock: L13 K5 K16 X22 S16 E16 + R16|R17 + C16|C17)"),
    "W75": ("sdboot/libJit_fx2_W75.so", "3168a096156fc29618b970b760b75efd86301deaa967ca77d668d640cdb5459e", "RAM only: choose the helper's plan: keysdsq (cardsel's trigger=keys baked in, no card / no SETTINGS.TXT: 5.7K open gate on C1, LogC4+AWG4 on C2, RED Log3G10 + REDWideGamutRGB on C3, each on a 2 s hold in STILL; hold again = back to stock; key watcher X31)"),
    "W76": ("sdboot/libJit_fx2_W76.so", "94f236dba6114c9831d9d34214b1a218ee0945af731c9a450f447d955dab3785", "RAM only: choose the helper's plan: play57 (isolated 5.7K playback: X36 mode guard, X22 K19, X32 PL19, X33 PL29; STILL only, never record; playback put-back X34 X35 X23)"),
    "W77": ("sdboot/libJit_fx2_W77.so", "2c2a65bd963779ec73874f50e8200792060f5454adf51308894780c3f800d7a6", "RAM only: choose the helper's plan: playkeys (guarded playback from STILL with four prerequisites, C1 recording gate, C2/C3 looks)"),
}
LOADER_STAGE = ("W1", "W2", "W3", "W4", "W5", "W6", "W7", "W8", "W9", "W10", "W11", "W12", "W13", "W14", "W15", "W16", "W17", "W18", "W19", "W20", "W21", "W22", "W23", "W24", "W25", "W26", "W27", "W28", "W29", "W80", "W81", "W82", "W83", "W84", "W85", "W86", "W87", "W88", "W89", "W90", "W91", "W92", "W93", "W94", "W95", "W96", "W97", "W98", "W99", "W100", "W101", "W102", "W103", "W104", "W105", "W106", "W107", "W108", "W109")
LOADER_PLANS = {"check": "W50", "og2560": "W51", "og2560pal": "W52", "squeeze": "W53", "og57": "W54", "og57pal": "W55", "og2560dsq": "W60", "og2560paldsq": "W61", "og57dsq": "W62", "og57paldsq": "W63", "og57evf": "W64", "og57palevf": "W65", "og57evflogc4": "W66", "og57evflc4awg4": "W67", "og69": "W68", "og69lc4awg4": "W69", "menu": "W70", "menulc4awg4": "W71", "menuall": "W72", "og57lc4probe": "W73", "cardsel": "W74", "keysdsq": "W75", "play57": "W76", "playkeys": "W77"}                                    # plan name: the step that chooses it
LOADER_FLASH = ("W40", "W41", "W58", "W59")
LOADER_BUILD = "fx2boot_playkeys_v4h"
# --- loader steps: end
WRITE_STEPS.update(LOADER_STEPS)
PINS.update({k: v[:2] for k, v in WRITE_STEPS.items()})
LEVELS.update({k: {"L": 200, "S": 300, "N": 500, "B": 700, "H": 800, "F": 900, "Q": 1000, "P": 1100, "K": 1200, "J": 1300, "I": 1400, "G": 1500, "M": 1600, "V": 1700, "A": 1800, "X": 1900, "Z": 2100, "T": 2300, "D": 2500, "U": 2600, "Y": 2700, "E": 2800, "R": 2900, "C": 3000, "O": 3100, "W": 3500}[k[0]] + int(k[1:])
               for k in WRITE_STEPS})
# Pull request 19 of the public repo (a contributor's, merged 2026-11-29; folded into the map the same day, libraries byte for byte):
# Steps that change one instruction of appFw.so's in-memory code (helper_fx2/rdhevc.c, s25hevc.c): XAVC S 4K 4:2:2 10-bit records
# HEVC (VideoParamComb 2 -> 7) on its native sensor drive, so a PAL FX2 gets 4K 25p HEVC (see hevc25p.md). Each helper checks a
# SHA-256 of the whole function, the word and its code mapping before it writes, and reads the word back. Battery out undoes it.
APP_CODE_STEPS = {
    "rdD": ("libJit_fx2_rdD.so", "ce3d2e38c04657dea0d8673901b62520684bb3a627d1a44c1f316eaf6dc0a88e"),    # record VPC 2 -> 7 (appFw+0x390fa3c)
    "rdE": ("libJit_fx2_rdE.so", "8d7c06c3d3790b94e2600cb9a6972e7a45ea688f8030342d4c794c722ccbcdc3"),    # put back
    "s25D": ("libJit_fx2_s25D.so", "be3e0cec51f727c910aa2538483b36e7c30497877ef73f8449993e66540b3dcd"),  # status/remaining VPC 2 -> 7 (appFw+0x390890c)
    "s25E": ("libJit_fx2_s25E.so", "83cf7e522ba272eafd847a672c3d352c520126194a7751a7153af513b95c849e"),  # put back
}
PINS.update(APP_CODE_STEPS)
LEVELS.update({k: 195 + i for i, k in enumerate(APP_CODE_STEPS)})
WHICH = "check"
FULL_HEIGHT_COLUMN = 5          # the register-matrix column of the full-height read-out (ogsq_fx2_v1's S0: mode 0x8c0 column 6 -> 5, as on the A7 IV)


def write_result(data):
    """The facts of a write step's result (the A7 IV helper's report format)."""
    import hashlib
    text = data.decode("utf8", "replace")
    lines = text.split("\n")
    pick = lambda start: next((ln for ln in lines if ln.startswith(start)), None)
    outcome = ("UNDO INCOMPLETE" if pick("!! UNDO INCOMPLETE") or pick("UNDO INCOMPLETE") else "DONE" if pick("DONE: ") else "NOTHING TO DO" if pick("NOTHING TO DO") else
               "NOT DONE (everything put back)" if pick("NOT DONE: ") else "NOTHING WRITTEN" if any("nothing is written" in ln for ln in lines) else "UNKNOWN")
    problems = [ln for ln in lines if ln.startswith("!!")]
    return {"bytes": len(data), "sha256": hashlib.sha256(data).hexdigest(), "header_ok": lines[0].startswith("readcheck 1 level %s" % WHICH[1:]),
            "euid": "see the result", "sections": [ln for ln in lines if ln.startswith("== ")], "problems": len(problems),
            "complete": any(ln.startswith("== done") for ln in lines[-3:]),
            "s3": {"step": WHICH, "what": WRITE_STEPS[WHICH][2], "outcome": outcome, "ok": outcome in ("DONE", "NOTHING TO DO"),
                   "outcome_line": pick("DONE: ") or pick("NOTHING TO DO") or pick("NOT DONE: ") or pick("!! UNDO INCOMPLETE") or pick("UNDO INCOMPLETE"), "problem_lines": problems,
                   # a loader step's result is its report (what is installed, the helper's log): it is shown whole, printable characters only
                   "text": [ln for ln in "".join(ch if ch == "\n" or " " <= ch <= "~" else "." for ch in text[:20000]).split("\n")[2:] if ln] if WHICH in LOADER_STEPS else None}}


def reference():
    return json.loads((S3 / "fx2_reference.json").read_text(encoding="utf8"))


def expected():
    return json.loads((S3 / "fx2_expected.json").read_text(encoding="utf8"))


# ------------------------------------------------------------ reading a result

def check_result(data):
    """The facts of a result file. Keys the A7 IV runner prints, plus this helper's own under "s3"."""
    if WHICH in WRITE_STEPS:
        return write_result(data)
    text = data.decode("utf8", "replace")
    lines = text.split("\n")
    head = lines[0] if lines else ""
    count = lambda pat: sum(1 for ln in lines if re.search(pat, ln))
    verdict = next((ln for ln in lines if ln.startswith("VERDICT ")), "no verdict line")
    pages = {}
    for ln in lines:
        if ln.startswith("cppage "):
            _, name, addr, hx = ln.split(" ", 3)
            pages[int(addr, 16)] = (name, bytes.fromhex(hx.strip()))
    sites = []
    for ln in lines:
        m = re.match(r"site (\S+) (0x[0-9a-f]+) len (\d+)(?: bytes (?:differing from stock )?(\S+))?  (STOCK|TARGET|TEST2?|OTHER.*|NOT READ)$", ln)
        if m:
            sites.append({"name": m.group(1), "address": m.group(2), "length": int(m.group(3)), "shown": m.group(4), "state": m.group(5)})
    # v5: the bytes the helper prints for a large site that is neither stock nor a design's (line "other <name> <hex>"): the stored records,
    # whose run-time bytes always differ on a camera, are judged by the design's own bytes from these
    other_bytes = {}
    for ln in lines:
        if ln.startswith("other ") and ln.count(" ") == 2:
            _, n_, hx_ = ln.split(" ")
            if re.fullmatch(r"[0-9a-f]+", hx_):
                other_bytes[n_] = hx_
    s3 = {"raw_lines": lines if WHICH in ("osdprobe", "osdmsg", "osdbadge", "cardprobe", "cardread", "cardwrite", "rawscan", "rawgrab", "rawscanlater", "rawfetch") else [], "header": head, "verdict": verdict, "ready": verdict.startswith("VERDICT READY"),
          "identity_same": count(r"SAME as the 1\.01 update$"), "identity_differs": count(r"DIFFERS from the 1\.01 update$"),
          "coprocessor_sites": sites, "libmpr_sites": [ln for ln in lines if ln.startswith("lm ")],
          # 2026-11-27: the bytes of each main-processor site, so that a state other than the 4K design's (5.7K: K19 / M19) can be named
          "avcam_bytes": {m.group(1): m.group(2) for m in (re.match(r"av (0x[0-9a-f]+) bytes ([0-9a-f]+)  ", ln) for ln in lines) if m},
          "libmpr_bytes": {m.group(1): m.group(2) for m in (re.match(r"lm (0x[0-9a-f]+) at 0x[0-9a-f]+ bytes ([0-9a-f]+)  ", ln) for ln in lines) if m},
          "avcam_stock": count(r"^av .*  STOCK$"), "avcam_target": count(r"^av .*  TARGET$"), "avcam_other": count(r"^av .*  OTHER$"),
          "avcam_guards": [ln for ln in lines if ln.startswith("guard ")], "problem_lines": [ln for ln in lines if ln.startswith("!!")],
          "pages": len(pages), "other_bytes": {k: v for k, v in other_bytes.items() if "stored_record" in k or k.startswith("record_")}}
    cmd = re.search(r"== file /proc/cmdline\n(.*?)\n== end", text, re.S)
    ver = re.search(r"== file /proc/version\n(.*?)\n== end", text, re.S)
    s3["kernel_command_line"], s3["kernel_version"] = (cmd.group(1).strip() if cmd else None), (ver.group(1).strip() if ver else None)
    if pages:
        s3["decoded"] = decode_pages(pages)
        # v4: the first-scaler size the saved resize view holds, against the one the picture records in place give
        rv, rd = s3["decoded"].get("resize_view"), reference().get("record_designs", {})
        states = set(record_states(s3).values())
        if rv and len(states) == 1 and next(iter(states)) in rd:
            info = rd[next(iter(states))]
            rv.update(records_in_place=info["design"], first_scaler_by_records=info["first_scaler"], sizes_agree=rv["first_scaler"] == info["first_scaler"])
    if WHICH == "osdprobe":                         # LOCAL 2026-12-08: the probe's own completeness stands in for the dump's VERDICT line
        s3["ready"] = head.startswith("fx2read fx2osdprobe_v1 ") and "ILME-FX2 1.01" in head and "== done" in lines
    if WHICH == "cardprobe":                        # LOCAL 2026-12-08: the probe's own completeness stands in for the dump's VERDICT line
        s3["ready"] = head.startswith("fx2read fx2cardprobe_v1 ") and "ILME-FX2 1.01" in head and "== done" in lines
    if WHICH == "cardread":                         # LOCAL 2026-12-09: READY = all three passes measured
        s3["ready"] = (head.startswith("fx2read fx2cardspeed_v1 cardread ") and "ILME-FX2 1.01" in head and "== done" in lines
                       and "OUTCOME MEASURED" in lines)
    if WHICH == "cardwrite":                        # LOCAL 2026-12-09: READY = the whole 1 GiB written ("STOPPED" / "NOTHING WRITTEN" are not)
        s3["ready"] = (head.startswith("fx2read fx2cardspeed_v1 cardwrite ") and "ILME-FX2 1.01" in head and "== done" in lines
                       and any(ln.startswith("DONE: wrote ") for ln in lines))
    if WHICH == "rawscan":                          # LOCAL 2026-12-09: READY = both pools scanned to the end
        s3["ready"] = (head.startswith("fx2read fx2rawscan_v1 rawscan ") and "ILME-FX2 1.01" in head and "== done" in lines
                       and "OUTCOME SCANNED" in lines)
    if WHICH == "rawscanlater":                     # LOCAL 2026-12-09: READY = the scanner runs (its .part file appeared)
        s3["ready"] = (head.startswith("fx2read fx2rawscan_v1 rawscanlater ") and "ILME-FX2 1.01" in head and "== done" in lines
                       and "OUTCOME ARMED" in lines)
    if WHICH == "rawfetch":                         # LOCAL 2026-12-09: READY = a finished deferred scan was fetched
        s3["ready"] = (head.startswith("fx2read fx2rawscan_v1 rawfetch ") and "ILME-FX2 1.01" in head and "== done" in lines
                       and any(ln.startswith("== deferred result ") for ln in lines) and "OUTCOME SCANNED" in lines)
    if WHICH == "rawgrab":                          # LOCAL 2026-12-09: READY = the whole span grabbed twice
        s3["ready"] = (head.startswith("fx2read fx2rawscan_v1 rawgrab ") and "ILME-FX2 1.01" in head and "== done" in lines
                       and any(ln.startswith("DONE: grabbed ") for ln in lines))
    if WHICH == "osdmsg":                           # LOCAL 2026-12-08: READY = the message was drawn and the rows put back ("NOTHING TO DO" is not)
        s3["ready"] = (head.startswith("fx2read fx2msg_v2 ") and "ILME-FX2 1.01" in head and "== done" in lines
                       and any(ln.startswith("DONE: message shown ") for ln in lines))
    if WHICH == "osdbadge":                         # LOCAL 2026-12-08: READY = the badges were drawn and read back ("NOTHING TO DO" is not)
        s3["ready"] = (head.startswith("fx2read fx2badge_v1 ") and "ILME-FX2 1.01" in head and "== done" in lines
                       and any(ln.startswith("DONE: badges drawn once ") for ln in lines))
    if WHICH == "sample":
        # LOCAL 2026-12-04: the sampler prints "s<n> <t_ns> <15-byte hex>" lines (1222d08 u8, cfc0, cfc4, cfc8 u32 LE, b8, b9) and one summary
        samples = []
        for ln in lines:
            m = re.match(r"s(\d+) (\d+) ([0-9a-f]{30})$", ln)
            if m:
                b = bytes.fromhex(m.group(3))
                samples.append({"n": int(m.group(1)), "t_ns": int(m.group(2)), "gate1": b[0], "cfc0": int.from_bytes(b[1:5], "little"),
                                "cfc4": int.from_bytes(b[5:9], "little"), "cfc8": int.from_bytes(b[9:13], "little"), "b8": b[13], "b9": b[14]})
        summary = next((ln for ln in lines if ln.startswith("sampler ")), None)
        s3["sampler"] = {"summary": summary, "count": len(samples), "first": samples[0] if samples else None, "last": samples[-1] if samples else None,
                         "cfc0_values": sorted({x["cfc0"] for x in samples}), "cfc4_values": sorted({x["cfc4"] for x in samples}),
                         "gate1_values": sorted({x["gate1"] for x in samples}), "b8_values": sorted({x["b8"] for x in samples}),
                         "page_lines": sum(1 for ln in lines if ln.startswith("samplepage ")),
                         "hash_checks": sum(1 for ln in lines if ln.startswith("pages ")),
                         "invalid": any("INVALID" in ln for ln in lines)}
        # a run is good only if it finished, no read failed, the page-hash self-check ran and never saw two different pages identical
        s3["ready"] = (summary is not None and "stopped: a read failed" not in summary and "== done" in lines
                       and s3["sampler"]["hash_checks"] > 0 and not s3["sampler"]["invalid"])
        if s3["sampler"]["invalid"]:
            s3["problem_lines"].append("!! sampler self-check: INVALID (two different pages read back identical: cached view)")
    import hashlib
    return {"bytes": len(data), "sha256": hashlib.sha256(data).hexdigest(), "header_ok": head.startswith("fx2read ") and "ILME-FX2 1.01" in head, "euid": "not read",
            "sections": [ln for ln in lines if ln.startswith("== ")], "problems": len(s3["problem_lines"]), "complete": "== done" in lines[-3:],
            "s3": s3, "_pages": pages}


def decode_pages(pages):
    """What the dump's coprocessor pages say, set against the firmware file's tables."""
    ref, out = reference(), {}

    def mem(addr, n):
        b = bytearray()
        while n:
            page = pages.get(addr & ~0xFFF)
            if page is None:
                return None
            take = min(n, 4096 - (addr & 0xFFF))
            b += page[1][addr & 0xFFF:(addr & 0xFFF) + take]
            addr, n = addr + take, n - take
        return bytes(b)

    # the sensor register shadow against each column of the register matrix (the A7 IV sensor's: 24-byte rows, one byte per column)
    rows = [(a, bytes.fromhex(h)) for a, h in ref["matrix"]]
    ncol = max(ref["column_map"]) + 1
    shadow = [(a, mem(a, 1)) for a, _ in rows]
    if all(v is not None for _, v in shadow):
        score = [sum(1 for (a, cols), (_, v) in zip(rows, shadow) if cols[k] == v[0]) for k in range(ncol)]
        best = max(range(ncol), key=lambda k: score[k])
        users = [ref["mode_ids"][i] for i, col in enumerate(ref["column_map"]) if col == best]
        out["sensor_registers"] = {"rows": len(rows), "rows_equal_per_column": score, "closest_column": best, "modes_using_it": users,
                                   "rows_differing_from_it": [[i, hex(a), cols[best], v[0]] for i, ((a, cols), (_, v)) in enumerate(zip(rows, shadow)) if cols[best] != v[0]][:64],
                                   "register_row0": shadow[0][1][0],
                                   "full_height_column": FULL_HEIGHT_COLUMN}
    # the matrix itself as the camera holds it
    m0 = int(ref["matrix_address"], 16)
    got = mem(m0, 24 * len(rows))
    if got is not None:
        want = b"".join(struct.pack("<I", a) + cols for a, cols in rows)
        out["matrix_equals_file"] = got == want
    # the stored drive-parameter records against the emulated ones
    r0, size = int(ref["records_address"], 16), ref["record_size"]
    recs = {}
    for i, mid in enumerate(ref["mode_ids"]):
        b = mem(r0 + i * size, size)
        if b is None:
            continue
        emu = bytes.fromhex(ref["emulated_stock_records"][mid])
        diff = [o for o in range(size) if b[o] != emu[o]]
        recs[mid] = {"index": i, "all_zero": not any(b), "bytes_differing_from_emulation": len(diff), "offsets": [hex(o) for o in diff[:48]], "record": b.hex()}
    out["stored_records"] = recs
    sd = ref["stored_record_design"]
    v = recs.get(sd["mode"])
    if v:
        b, st, dz = bytes.fromhex(v["record"]), bytes.fromhex(sd["stock"]), bytes.fromhex(sd["design"])
        offs = [k for k in range(size) if st[k] != dz[k]]
        out["stored_record_design_bytes"] = {"stock": sum(b[k] == st[k] for k in offs), "design": sum(b[k] == dz[k] for k in offs), "of": len(offs)}
    # v5 (PAL): mode 0x880's record against the PAL designs' stock (the 50 Hz one) and design bytes
    sp = ref.get("stored_record_design_pal")
    v = recs.get(sp["mode"]) if sp else None
    if v:
        b, st, dz = bytes.fromhex(v["record"]), bytes.fromhex(sp["stock"]), bytes.fromhex(sp["design"])
        offs = [k for k in range(size) if st[k] != dz[k]]
        out["stored_record_design_pal_bytes"] = {"stock": sum(b[k] == st[k] for k in offs), "design": sum(b[k] == dz[k] for k in offs), "of": len(offs)}
    t = mem(int(ref["size_table_address"], 16), 128)
    if t is not None:
        out["size_table"] = [list(struct.unpack_from("<HHI", t, 8 * k)) for k in range(16)]
    # The resize state. The A7 IV's second scaler block (0x145091c: in w, in h, start x, y, w-1, h-1, fractions) moved on the FX2 with a changed
    # layout (build/port_addr.py a7iv_602 fx2_101: its neighbours went to 0x190cf38.. and 0x190d014, not by one shift), so the dump's pages are
    # searched for the sizes that matter instead; the resize working structure is read where the FX2's code builds it (0x15e4298 / 0x15e42d0).
    st_ = {}
    seen = {}
    pairs = {(7008, 4672), (7008, 3942), (7032, 4688), (7032, 3958), (4336, 2438), (4336, 2560), (3840, 2560), (3840, 2160), (1920, 1080),
             (2176, 2438), (2160, 2438), (1928, 2560), (1912, 2560)}
    for addr, (name, blob) in sorted(pages.items()):
        if name not in ("resizestate", "resizework"):
            continue
        for o in range(0, 4096 - 3, 2):
            p = struct.unpack_from("<HH", blob, o)
            if p in pairs:
                seen.setdefault("%dx%d" % p, []).append(hex(addr + o))
    st_["where_sizes_occur"] = {k: v[:40] for k, v in sorted(seen.items())}
    se = mem(0x190EA40, 0x20)
    if se is not None:
        st_["resize_settings_0x190ea40"] = se.hex()
    if any(n in ("resizestate", "resizework") for n, _ in pages.values()):
        out["scaler_state"] = st_
    # the memory manager's RAM copy: the raw write buffer's four words
    rb = ref.get("raw_write_buffer", [])
    if rb and all(mem(int(w["address"], 16), 4) is not None for w in rb):
        got = [mem(int(w["address"], 16), 4).hex() for w in rb]
        out["raw_write_buffer_words"] = {"stock": sum(g == w["stock"] for g, w in zip(got, rb)), "new": sum(g == w["new"] for g, w in zip(got, rb)),
                                         "other": sum(g not in (w["stock"], w["new"]) for g, w in zip(got, rb))}
    # The display (modding/FX2_PORT_SCREEN.md): panel-type bytes 0x19d98cc (rear; 3 = a 3:2 panel, 2 = 4:3, 1 = 16:9; 4 or more counts as 1)
    # and 0x19d99fc (viewfinder). Fit words of a 16:9 picture 0x1f9ee8 (4:3 panel) / 0x1f9eec (3:2 panel): 3 letterbox, 0 fill (screen step).
    disp = {}
    types = mem(0x19D98CC, 1), mem(0x19D99FC, 1)
    if None not in types:
        name = {1: "16:9", 2: "4:3", 3: "3:2"}
        rear, evf = (1 if types[0][0] >= 4 else types[0][0]), (1 if types[1][0] >= 4 else types[1][0])
        disp["panel_types"] = {"rear_0x19d98cc": types[0][0], "rear_aspect": name.get(rear, "none"), "viewfinder_0x19d99fc": types[1][0], "viewfinder_aspect": name.get(evf, "none")}
    fit = mem(0x1F9EE8, 8)
    if fit is not None:
        disp["fit_16x9_picture"] = {"on_4x3_panel": struct.unpack_from("<I", fit, 0)[0], "on_3x2_panel": struct.unpack_from("<I", fit, 4)[0]}
    frames = {}
    for t in (0xF796D4, 0xF7974C, 0xF797C4):
        b = mem(t, 0x78)
        if b is not None:
            frames[hex(t)] = {"row%d" % r: list(struct.unpack_from("<4H", b, 8 * (5 * r + 3))) for r in range(3)}
    if frames:
        disp["frame_rectangles_16x9_picture"] = frames
    sw = ref.get("screen_words", [])
    if sw and all(mem(int(w["address"], 16), 4) is not None for w in sw):
        got = [mem(int(w["address"], 16), 4).hex() for w in sw]
        disp["screen_words"] = {"stock": sum(g == w["stock"] for g, w in zip(got, sw)), "new": sum(g == w["new"] for g, w in zip(got, sw)),
                                "other": sum(g not in (w["stock"], w["new"]) for g, w in zip(got, sw))}
        dsq = [w for w in sw if w["note"].startswith("de-squeeze")]
        if dsq:
            g2 = [mem(int(w["address"], 16), 4).hex() for w in dsq]
            disp["desqueeze_words"] = "stock" if all(g == w["stock"] for g, w in zip(g2, dsq)) else "3:2 picture (screen step applied)" if all(g == w["new"] for g, w in zip(g2, dsq)) else "mixed or unknown"
    if disp:
        out["display"] = disp
    # v2: the memory manager's workspace (build/dmm_dump.py's layout; unit objects of 0x50 bytes at +0x107e0). Live objects are those of the
    # divisions in force; objects of divisions merged back keep their contents for a while: what was opened lately (e.g. the last movie look).
    dm = ref.get("dmm")
    g = mem(int(dm["workspace_pointer"], 16), 4) if dm else None
    if dm and g is not None:
        ws = struct.unpack("<I", g)[0]
        units = ws + dm["units_at"]
        raw = mem(units, dm["objects"] * dm["object_bytes"]) if ws == int(dm["workspace_expected"], 16) else None
        w = {"workspace": hex(ws), "as_expected": raw is not None}
        if raw is not None:
            objs, by_addr = [], {}
            for i in range(dm["objects"]):
                o = raw[i * 0x50:(i + 1) * 0x50]
                flags = struct.unpack_from("<H", o, 2)[0]
                base = struct.unpack_from("<Q", o, 8)[0]
                off, size = struct.unpack_from("<II", o, 0x10)
                parent, key, owner = struct.unpack_from("<III", o, 0x20)
                group = struct.unpack_from("<I", o, 0x30)[0]
                if size == 0 and key == 0:
                    continue
                by_addr[units + i * 0x50] = key
                objs.append({"n": i, "key": key, "address": base + off, "size": size, "owner": owner, "split": bool(flags & 1), "group": group, "parent": parent})
            split = {units + o["n"] * 0x50 for o in objs if o["split"]}
            live = [o for o in objs if not o["parent"] or o["parent"] in split]
            hraw = mem(ws, dm["handles"] * dm["handle_bytes"]) or b""
            hid = {}
            for h in range(len(hraw) // 0x40):
                mem_id = struct.unpack_from("<I", hraw, h * 0x40)[0]
                if mem_id != 0xFFFFFFFF and any(struct.unpack_from("<12I", hraw, h * 0x40 + 0x10)):
                    hid[ws + h * 0x40] = mem_id
            ids = dm["ids_by_key"]
            name = lambda k: "%#x (ids %s)" % (k, ", ".join(ids.get(hex(k), [])) or "-")
            w["live_objects"] = [{"key": name(o["key"]), "size": o["size"], "in_use": o["owner"] != 0,
                                  "opened_as": hex(hid[o["owner"]]) if o["owner"] in hid else None,
                                  "divided_as_group": hex(o["group"]) if o["split"] and o["group"] < 0x400 else None} for o in live]
            left = collections.Counter((o["key"], o["size"]) for o in objs if o not in live)
            w["left_over_objects"] = [{"key": name(k), "size": s, "count": n} for (k, s), n in sorted(left.items())]
            w["left_over_divisions"] = sorted({"%#x as group %#x" % (o["key"], o["group"]) for o in objs if o not in live and 0 < o["group"] < 0x400})
            # the raw write buffer: id 0x43e is key 0x57f (27,864,320 stock, 33,003,520 with L13); id 0x608 is key 0x6a3 (27,864,320, not changed)
            sizes = lambda key: sorted({o["size"] for o in objs if o["key"] == key})
            w["raw_write_buffer_units_seen"] = {"0x57f (id 0x43e)": sizes(0x57F), "0x6a3 (id 0x608)": sizes(0x6A3), "0x704 (id 0x63d)": sizes(0x704)}
        out["memory_manager"] = w
    # v4: the saved resize view (0x15cd520, what 0x51fbc0 filled last): its flag bytes, the first stage, the crop, the first-scaler size it
    # hands the second scaler, the output size and the drive mode; and the margin words 0xbd6f34 can return
    rvf = ref.get("resize_view")
    b = mem(int(rvf["address"], 16), rvf["bytes"]) if rvf else None
    if b is not None:
        pair = lambda o: list(struct.unpack_from("<HH", b, o))
        out["resize_view"] = {"address": rvf["address"], "flags": list(b[:rvf["flags"]]), "follows_output_size": bool(b[5]), "first_stage": pair(rvf["first_stage_at"]),
                              "crop": pair(rvf["crop_at"]), "first_scaler": pair(rvf["first_scaler_at"]), "output": pair(rvf["output_at"]),
                              "mode": hex(struct.unpack_from("<I", b, rvf["mode_at"])[0]), "bytes": b.hex()}
    mw = ref.get("margin_words")
    if mw:
        words, sw_ = mem(int(mw["address"], 16), 2 * mw["count"]), mem(int(mw["switch"], 16), 4)
        if words is not None and sw_ is not None:
            out["margin_words"] = {"address": mw["address"], "words": list(struct.unpack("<%dH" % mw["count"], words)), "switch": struct.unpack("<I", sw_)[0]}
    # v3: the saved output records (the copy the output-buffer chooser 0x51cb38 reads; v4: at 0x15cdef8, where 0xbc75de says they are, not at
    # 0x15cd7e0): size, format code, type, and the picture bytes against the buffer the chooser would take
    orf = ref.get("output_records")
    if orf:
        first = int(orf["first_record"], 16)
        recs_out = []
        for k in range(orf["records"]):
            b = mem(first + orf["stride"] * k, orf["stride"])
            if b is None:
                recs_out = None
                break
            w, h = struct.unpack_from("<HH", b, orf["w_at"])
            code = struct.unpack_from("<I", b, orf["code_at"])[0]
            typ = struct.unpack_from("<I", b, orf["type_at"])[0]
            factor = orf["factor_by_code"].get(str(code))
            recs_out.append({"record": k, "w": w, "h": h, "format_code": code, "type": typ, "picture_bytes": int(w * h * factor) if factor else None,
                             "bytes_at_3840x2560": int(3840 * 2560 * factor) if factor else None})
        if recs_out is not None:
            out["output_records"] = recs_out
    # the coprocessor's kprint log (0xe0000, kept across a restart without power loss): its exception record, if any (GitHub issue 5 part 4:
    # the restart after a frame-rate change left "ip/sp/lr/pc", "Running Task", "cause", "DFAR" lines; pc 0x507dae = the forced exception
    # "FW: S-Ele Refresh ng force exception" at 0x507da0, a pipeline stage still busy after 11 frames)
    kp = b"".join(blob for _, (name, blob) in sorted(pages.items()) if name == "kprint")
    if kp:
        rec = {"pcs": []}
        for s in (x.decode("ascii", "replace") for x in re.findall(rb"[ -~\t]{4,}", kp)):
            m = re.search(r"lr: (0x[0-9a-f]+)\s+pc: (0x[0-9a-f]+)", s)
            if m:
                rec["pcs"].append(m.group(2))
                rec.setdefault("lr", m.group(1))
            for key, pat in (("task", r"Running Task: (\S+)"), ("cause", r"cause: \d+\(([^)]+)\)"), ("dfar", r"DFAR: (0x[0-9a-f]+)"),
                             ("firmware", r"FirmVer: (\S+)")):
                m = re.search(pat, s)
                if m:
                    rec.setdefault(key, m.group(1))
            if "Snapshot Debug Image Saved" in s:
                rec["snapshot_saved"] = True
        rec["exception"] = bool(rec["pcs"])
        rec["forced_refresh_exception"] = any(int(x, 16) in (0x507DAE, 0x507DAC) for x in rec["pcs"])
        out["kprint"] = rec
    # v2: the snapshot debug image's first pages (its format is not known): the tag, whether anything is there, and its printable strings
    sn = ref.get("snapshot")
    if sn:
        a0 = int(sn["address"], 16)
        head = mem(a0, 0x3200)
        if head is not None:
            strings = re.findall(rb"[ -~]{6,}", head)
            out["snapshot_head"] = {"address": sn["address"], "all_zero": not any(head), "first_bytes": head[:64].hex(),
                                    "tag_found": sn["tag"].encode() in head, "nonzero_bytes": sum(1 for x in head if x),
                                    "strings": [s.decode("ascii", "replace") for s in strings[:40]]}
    return out


# ------------------------------------------------------------ the A7 IV runner, pointed at this camera

def known_answer(session, camera):
    want = (S3 / "DeviceInfo.xml").read_bytes()
    there, data = R.read(camera, R.KNOWN_PATH)
    if not there or data != want:
        raise c.StopTest("DeviceInfo.xml is not the file of the 1.01 update (%s); nothing else is sent"
                         % ("the camera returned no file" if not there else "%d bytes, SHA-256 %s" % (len(data), c.sha256(data)[:16])))
    session.say("Known-answer read: DeviceInfo.xml equals the 1.01 file (the A7 IV, A7C II, FX3 and others have the same file: the helper itself checks which camera this is)")


def run_helper(data):
    """What loading the uploaded bytes gives on a model FX2: the real AArch64 code in Unicorn if it is installed, else a canned text."""
    if WHICH in WRITE_STEPS:                        # the write libraries are emulated by helper_fx2/emu_fx2_write.py; here only the session flow is simulated
        text = "readcheck 1 level %s\neuid 0\n== level %s\nDONE: every site holds the target bytes (canned)\n== done, bytes written before this line: 0\n" % (WHICH[1:], WHICH[1:])
        return text.encode(), "canned"
    if WHICH == "osdprobe":                         # LOCAL 2026-12-08: modelled by FX2_Report/emu/og69/osd/emu_osdprobe.py; here only the session flow
        text = ("fx2read fx2osdprobe_v1 osdprobe for ILME-FX2 1.01; read-only\n== maps\nmap 7e28a1e000-7e28f1e000 rw-s 438996000 00:06 2057 /dev/mem\n"
                "osd 438996000 640 480 rgba4444\n0000*307200\nosdend 438996000 pixels 307200 nonzero 0 fnv 00000000\n"
                "osd 43a734000 640 480 rgba4444\n!! im.elf has no /dev/mem view at this address this boot: not read\n== done\n")
        return text.encode(), "canned"
    if WHICH == "osdbadge":                         # LOCAL 2026-12-08: modelled by FX2_Report/emu/og69/osd/badge/emu_badge.py; here only the session flow
        text = ("fx2read fx2badge_v1 osdbadge for ILME-FX2 1.01; writes only 4 small badges on the screen overlay, once\n"
                "== level 28: corner badges drawn once, then read back (persistence probe)\n"
                "summary b0 TL: first change none, most differing 0, at the end 0 (badge intact)\n"
                "DONE: badges drawn once and left in place; read back 5000 ms (500 polls) in both buffers 0x438996000 0x43a734000\n== done\n")
        return text.encode(), "canned"
    if WHICH == "cardprobe":                        # LOCAL 2026-12-08: modelled by FX2_Report/emu/og69/sdsettings/probe/emu_cardprobe.py; here only the session flow
        text = ("fx2read fx2cardprobe_v1 cardprobe for ILME-FX2 1.01; read-only\n== nodes\nnode /dev/mmcb mode 060600 rdev 179:0 block\n"
                "node /dev/mmcb1 mode 060600 rdev 179:1 block\npart  179        0  124903424 mmcb\npart  179        1  124887040 mmcb1\n"
                "== whole /dev/mmcb\nmbrsig 55aa\nmbrpart 0 type 07 boot 00 lba 32768 sectors 249774080\n"
                "== partition /dev/mmcb1\nbootsig 55aa\nfs exfat partoff 32768 vollen 249774080 fatoff 16384 fatlen 7680 heapoff 32768 "
                "clusters 975672 root 4 serial 1a2b3c4d rev 0100 flags 0000 bps_shift 9 spc_shift 8 nfats 1\ncluster_bytes 131072\n"
                "== dir root\nitem dir attr 0010 clus 5 size 131072 nofatchain 1 name \"PRIVATE\"\n"
                "item dir attr 0010 clus 9 size 131072 nofatchain 1 name \"FX2BOOT\"\ndirend root items 2 entries 9 clusters 1\n"
                "== dir FX2BOOT\nitem file attr 0020 clus 10 size 12 nofatchain 1 name \"SETTINGS.TXT\"\ndirend FX2BOOT items 1 entries 3 clusters 1\n"
                "found FX2BOOT/SETTINGS.TXT\ntext bytes 12 of 12\ntxt gamut=awg4\n== reads blocks 5 max_us 900 total_us 3000\n== done\n")
        return text.encode(), "canned"
    if WHICH in ("cardread", "cardwrite"):          # LOCAL 2026-12-09: modelled by FX2_Report/emu/ram_method/cardspeed/emu_cardspeed.py (its dry-run results)
        path = Path(__file__).resolve().parents[5] / "FX2_Report" / "emu" / "ram_method" / "cardspeed" / ("dryrun_%s_result.txt" % WHICH)
        if path.exists():
            return path.read_bytes(), "canned"
        text = ("fx2read fx2cardspeed_v1 %s for ILME-FX2 1.01; canned\n%s== done\n"
                % (WHICH, "OUTCOME MEASURED\n" if WHICH == "cardread" else "DONE: wrote 1073741824 bytes inside RAWCAP.BIN\n"))
        return text.encode(), "canned"
    if WHICH in ("rawscanlater", "rawfetch"):       # LOCAL 2026-12-09: modelled by emu_rawscan.py --deferred (its dry-run results)
        path = Path(__file__).resolve().parents[5] / "FX2_Report" / "emu" / "ram_method" / "rawscan" / "dryrun" / ("%s_result.txt" % WHICH)
        if path.exists():
            return path.read_bytes(), "canned"
        text = ("fx2read fx2rawscan_v1 %s for ILME-FX2 1.01; canned\n%s== done\n"
                % (WHICH, "OUTCOME ARMED\n" if WHICH == "rawscanlater" else "== deferred result x\nOUTCOME SCANNED\n"))
        return text.encode(), "canned"
    if WHICH in ("rawscan", "rawgrab"):             # LOCAL 2026-12-09: modelled by FX2_Report/emu/ram_method/rawscan/emu_rawscan.py (its dry-run results)
        path = Path(__file__).resolve().parents[5] / "FX2_Report" / "emu" / "ram_method" / "rawscan" / "dryrun" / ("%s_result.txt" % WHICH)
        if path.exists():
            return path.read_bytes(), "canned"
        text = ("fx2read fx2rawscan_v1 %s for ILME-FX2 1.01; canned\n%s== done\n"
                % (WHICH, "OUTCOME SCANNED\n" if WHICH == "rawscan" else "DONE: grabbed 8388608 bytes twice inside RAWCAP.BIN\n"))
        return text.encode(), "canned"
    if WHICH == "osdmsg":                           # LOCAL 2026-12-08: modelled by FX2_Report/emu/og69/osd/emu_msg.py; here only the session flow
        text = ("fx2read fx2msg_v2 osdmsg for ILME-FX2 1.01; writes only the screen overlay\n== level 27 (power-on message)\n"
                "message: LOGC4 AWG4 5.7K\nDONE: message shown 1500 ms (300 passes), rows 208..271 put back in both buffers 0x438996000 0x43a734000\n"
                "== done\n")
        return text.encode(), "canned"
    if WHICH == "sample":                           # LOCAL 2026-12-04: no Unicorn model of the sampler; the session flow is simulated with a canned result
        text = ("fx2read fx2sample_v7 sample for ILME-FX2 1.01; read-only\n== sampler\ns0 0 000000000000000000000000000000\n"
                "pages first 0 0020220100000000:11111111 0050d80000000000:22222222 00c0900100000000:33333333 00409c0100000000:44444444 ok\n"
                "sampler 1 samples, 8 page reads, 1000 ns first read, 5000000 ns total\n== done\n")
        return text.encode(), "canned"
    try:
        import emu_fx2
    except Exception:
        text = "fx2read fx2read_v5 %s for ILME-FX2 1.01; read-only\n== file /proc/version\nLinux (simulated)\n\n== end 18 bytes\n== summary\nVERDICT READY (canned)\n== done\n" % WHICH
        return text.encode(), "canned"
    r, text = emu_fx2.run(bytes(data))
    if r.bad:
        raise AssertionError("the emulated helper stopped: %s" % r.bad)
    return text.encode(), "emulated"


def make_sim(lib, files=None, fault=None):
    sim = _make_sim(lib, files, fault)
    if "/usr/share/pmbp/DeviceInfo.xml" not in (files or {}):
        sim.fs["/usr/share/pmbp/DeviceInfo.xml"] = (S3 / "DeviceInfo.xml").read_bytes()
    return sim


def use(which):
    """Point the runner's module state at one of this camera's libraries."""
    global WHICH
    WHICH = which
    name, sha = PINS[which]
    if not (S3 / name).is_file():
        raise SystemExit("%s is not in this kit%s. Nothing was sent." % (name, " (the write steps are not published yet)" if which in WRITE_STEPS else ""))
    R.LEVEL, R.DESIGN, R.LIB, R.LIB_SHA256 = LEVELS[which], "og4k_data_v1", S3 / name, sha
    R.check_result, R.known_answer, R.run_helper, R.make_sim = check_result, known_answer, run_helper, make_sim
    c.EXPECTED_FIRMWARE = FIRMWARE
    return R.library()


_make_sim = R.make_sim


def selftest(lib):
    done = []

    def check(cond, what):
        if not cond:
            raise AssertionError("self-test failed: " + what)
        done.append(what)

    W, D = "SET_FILE2", "FILE_DELETE2"
    s, sim, stopped = R.simulate(lib, R.body_run)
    r = s.results.get("ct6", {})
    check(not stopped and not sim.unexpected and R.sent(s).count(W) == 1 and R.sent(s).count(D) == 1, "normal run: one write, one delete, nothing off the list")
    check(R.sent(s).index(D) < len(R.sent(s)) - 2 and R.sent(s)[-1] == "GET_FILE2", "normal run: the delete comes before the result is read")
    check(R.LIB_PATH.decode() not in sim.fs and sim.loads == 1, "normal run: the library was loaded once and is gone afterwards")
    f = r.get("result", {}).get("s3", {})
    if WHICH in WRITE_STEPS:
        check(f.get("ok") and r["result"]["header_ok"], "normal run: the step's result is read as DONE")
    else:
        check(f.get("ready") and not f.get("identity_differs"), "normal run: the %s helper reports a stock 1.01 camera as READY" % sim.how)
    if sim.how == "emulated":
        want_sites = [x for x in expected()["cp_sites"] if not (WHICH == "dump" and x.get("check_only")) and WHICH not in APP_CODE_STEPS]     # v5: pal_* in the check only
        check(len(f["coprocessor_sites"]) == len(want_sites) and f["avcam_stock"] == 101 and len(f["libmpr_sites"]) == expected()["lm_sites"] == 6,
              "normal run: every coprocessor site, 6 libmpr (4 rows, 2 MP4 header heights) and 101 av-cam sites are reported")
        check(sum(1 for x in f["coprocessor_sites"] if x["name"].startswith("rawbuf_") and x["state"] == "STOCK") == 4,
              "normal run: the raw write buffer's four memory-manager words are reported STOCK")
        if WHICH == "dump":
            d = f.get("decoded", {})
            check(d.get("matrix_equals_file") and len(d.get("stored_records", {})) == 32 and d.get("size_table"), "dump: the pages decode (matrix, 32 records, size table)")
            check(d.get("raw_write_buffer_words") == {"stock": 4, "new": 0, "other": 0}, "dump: the raw write buffer's words decode as stock")
            mm = d.get("memory_manager", {})
            check(mm.get("as_expected") and mm.get("raw_write_buffer_units_seen", {}).get("0x57f (id 0x43e)") == [33003520]
                  and any(o["opened_as"] == "0x43e" for o in mm.get("live_objects", [])) and mm.get("left_over_objects"),
                  "dump: the memory manager's workspace decodes (model: a 0x43e unit of 33,003,520 bytes open, a left-over 0x6a3 object)")
            check(d.get("snapshot_head", {}).get("all_zero") is True, "dump: the snapshot area's first pages are read (all zero in the model)")
            orr = d.get("output_records") or []
            check([(r["w"], r["h"], r["format_code"]) for r in orr] == [(3840, 2160, 2), (1920, 1080, 2), (1920, 1080, 2), (3840, 2160, 2)],
                  "dump: the saved output records decode (model: 3840x2160 / 1920x1080 x2 / 3840x2160, format code 2)")
            rv = d.get("resize_view", {})
            check(rv.get("flags", [])[4:6] == [1, 1] and rv.get("first_scaler") == [4336, 2438] and rv.get("output") == [3840, 2160] and rv.get("mode") == "0x8c0"
                  and rv.get("records_in_place") == "stock" and rv.get("sizes_agree") is True and d.get("margin_words", {}).get("words") == [0] * 8,
                  "dump: the saved resize view decodes (model: first scaler 4336x2438 as the stock records give, output 3840x2160) and the margin words read")
            dp = d.get("display", {})
            check(dp.get("fit_16x9_picture") == {"on_4x3_panel": 3, "on_3x2_panel": 3}
                  and all(v == {"row0": [0, 60, 640, 360], "row1": [0, 38, 640, 404], "row2": [0, 60, 640, 360]} for v in dp.get("frame_rectangles_16x9_picture", {"x": 0}).values())
                  and len(dp.get("frame_rectangles_16x9_picture", {})) == 3 and dp.get("desqueeze_words") == "stock"
                  and dp.get("screen_words") == {"stock": 18, "new": 0, "other": 0} and "panel_types" in dp,
                  "dump: the display pages decode (fit words, the three tables' rows, de-squeeze words, the 18 screen words, panel types)")
        cs = camera_state(f)
        check(cs["family"].startswith("NTSC") and cs["sensor_side"] == "none (stock)" and cs["encoder_side"] == "stock" and not cs["warning"],
              "normal run: the report reads the model as an NTSC camera with nothing applied, no warning")
        g = dict(f, coprocessor_sites=[dict(x) for x in f["coprocessor_sites"]], avcam_stock=0, avcam_target=101, avcam_other=0)
        check(camera_state(g)["warning"] is not None, "the power-switch state (coprocessor stock, L19 applied): the report warns")
        for x in g["coprocessor_sites"]:
            if re.match(r"(pal_)?S\d+$", x["name"]) or x["name"] in ("record_left", "record_right", "pal_stored_record"):
                x["state"] = "TARGET" if x["name"].startswith("pal_") or x["name"].startswith("record_") else x["state"]
            if x["name"] == "pal_stored_record":
                x["state"] = "TARGET"
        if WHICH == "check":
            check(camera_state(g)["sensor_side"].startswith("Q5") and camera_state(g)["family"].startswith("PAL") and not camera_state(g)["warning"],
                  "a PAL camera with Q5 and L19 (model): read as Q5 on PAL, no warning")
            import emu_fx2
            r_, text_ = emu_fx2.run(bytes(lib), applied=True, enc="ogfile57r300m1_fx2_v4")
            cs_ = camera_state(check_result(text_.encode())["s3"])
            check(not r_.bad and cs_["encoder_side"].startswith("applied (K19"), "the emulated check with the 5.7K encoder step: read as K19 (%s)" % cs_["encoder_side"])
            r_, text_ = emu_fx2.run(bytes(lib), test="og57n_fx2_v1")
            cs_ = camera_state(check_result(text_.encode())["s3"])
            check(not r_.bad and cs_["sensor_side"].startswith("K5 ") and cs_["family"].startswith("NTSC"),
                  "the emulated check with the 5.7K sensor step (og57n_fx2_v1): read as K5 on NTSC (%s)" % cs_["sensor_side"])
            for pal, want in (("stock", "none (stock)"), ("squeeze", "Q5 "), ("real", "P5 ")):
                r_, text_ = emu_fx2.run(bytes(lib), pal=pal)
                cs_ = camera_state(check_result(text_.encode())["s3"])
                check(not r_.bad and cs_["family"].startswith("PAL") and cs_["sensor_side"].startswith(want),
                      "the emulated check on a PAL-set FX2's own records (%s): read as PAL, sensor side %s" % (pal, cs_["sensor_side"]))
    s, sim, stopped = R.simulate(lib, R.body_run, files={R.LIB_PATH.decode(): b"someone else's"})
    check(stopped and W not in R.sent(s) and D not in R.sent(s), "a foreign libJit.so on the camera: stops, nothing written, nothing deleted")
    s, sim, stopped = R.simulate(lib, R.body_run, files={"/tmp_wbshd/readcheck_result.txt": b"old"})
    check(stopped and W not in R.sent(s), "a result already on the RAM disk: stops, nothing written")
    s, sim, stopped = R.simulate(lib, R.body_run, files={"/tmp/jbusy": b""})
    check(stopped and W not in R.sent(s), "/tmp/jbusy present: stops, nothing written")
    s, sim, stopped = R.simulate(lib, R.body_run, files={"/usr/share/pmbp/DeviceInfo.xml": b"<other camera/>"})
    check(stopped and len(R.sent(s)) == 2, "another DeviceInfo.xml: stops after the known-answer read")
    s, sim, stopped = R.simulate(lib, R.body_run, fault="load")
    check(stopped and R.sent(s).count(D) == 1 and R.LIB_PATH.decode() not in sim.fs, "a camera that cannot load the library: it is still deleted")
    check(len(R.refusals(lib)) == 15, "the guard refuses the 15 listed packets (changed library, other paths, backup, flash and debug writes ...)")
    return done


def margin_name(rv):
    """Which SteadyShot margin word a resize view's first-scaler request implies: 0xbd6f34's words are 7208 (SteadyShot Active, 11%) and
    19660 (Dynamic Active, 30%) on every FX2 dump (GitHub issue 5: 4336x2877 with Active, 5486x3658 with Dynamic Active, for 2,560 rows)."""
    rows, out = rv["first_scaler"][1], rv["output"][1]
    if not rows or rows <= out:
        return "none"
    m = round(65536 * (1 - out / rows))
    for word, name in ((7208, "SteadyShot Active, 11%"), (19660, "SteadyShot Dynamic Active, 30%")):
        if abs(m - word) <= 40:
            return name
    return "margin word about %d of 65536" % m


def record_states(f):
    """The two picture records' states: the site's own (STOCK / TARGET / TEST / TEST2), or K57 when the bytes the helper printed for an OTHER
    record are the 5.7K records (og57n_fx2_v1 / og57n880_fx2_v1: no site design of the helper, recognised by SHA-256 on the PC)."""
    import hashlib
    k57 = reference().get("record_designs", {}).get("K57", {}).get("sha256", [])
    out = {}
    for x in f["coprocessor_sites"]:
        if x["name"] in ("record_left", "record_right"):
            s = x["state"]
            hx = f.get("other_bytes", {}).get(x["name"])
            if s.startswith("OTHER") and hx and k57 and hashlib.sha256(bytes.fromhex(hx)).hexdigest() == k57[0 if x["name"] == "record_left" else 1]:
                s = "K57"
            out[x["name"]] = s
    return out


def output_size(f):
    """The movie size table's 4K output word as the check shows it: stock 3840x2160, L16's 3840x2560 or K16's 5760x3840."""
    x = next((x for x in f["coprocessor_sites"] if x["name"] == "outsize"), None)
    if not x:
        return None
    if x["state"] == "STOCK":
        return "3840x2160 (stock)"
    if x["state"] == "TARGET":
        return "3840x2560 (L16)"
    return {"8016000f": "5760x3840 (K16, 5.7K)"}.get(x.get("shown") or "", "other (%s)" % x.get("shown"))


def camera_state(f):
    """v5: which sensor-side design the coprocessor sites show, whether the camera is set to NTSC or PAL, the encoder side's state, and a
    warning for the state the power switch leaves on an FX2 (GitHub issue 5: it restarts the coprocessor, so every coprocessor site is
    stock again, but the main processor keeps L19's sites)."""
    st = {x["name"]: x["state"] for x in f["coprocessor_sites"]}
    cells = {st[k] for k in st if re.match(r"S\d+$", k)}
    pal = {st[k] for k in st if re.match(r"pal_S\d+$", k)}
    recs = set(record_states(f).values()) or {None}
    d = f.get("decoded") or {}
    ref = reference()

    def by_design_bytes(name, key):
        """STOCK / TARGET / OTHER for a stored record from the design's own bytes; the site's state when it is already one of those."""
        s = st.get(name)
        if s in ("STOCK", "TARGET", "TEST", "TEST2"):
            return s
        hx, sd = f.get("other_bytes", {}).get(name), ref.get(key)
        if not hx or not sd:
            return None
        b, st_, dz = bytes.fromhex(hx), bytes.fromhex(sd["stock"]), bytes.fromhex(sd["design"])
        offs = [k for k in range(len(st_)) if st_[k] != dz[k]]
        if len(b) != len(st_):
            return None
        return "STOCK" if all(b[k] == st_[k] for k in offs) else "TARGET" if all(b[k] == dz[k] for k in offs) else "OTHER"
    ntsc_rec, pal_rec = by_design_bytes("stored_record", "stored_record_design"), by_design_bytes("pal_stored_record", "stored_record_design_pal")
    full = lambda x: x and x["of"] and (x["stock"] == x["of"] or x["design"] == x["of"])
    if pal_rec in ("STOCK", "TARGET") or full(d.get("stored_record_design_pal_bytes")):
        family = "PAL (mode 0x880's stored record is the 50 Hz one: 25p; use the PAL steps)"
    elif ntsc_rec in ("STOCK", "TARGET", "TEST", "TEST2") or full(d.get("stored_record_design_bytes")):
        family = "NTSC (mode 0x8c0's stored record is the 23.98p one: use the NTSC steps)"
    else:
        family = "not known from this result"
    one = lambda s: next(iter(s)) if len(s) == 1 else None
    pal_d = d.get("stored_record_design_pal_bytes")
    from_dump = not pal and pal_d and pal_d["of"] and pal_d["design"] == pal_d["of"]   # a dump: mode 0x880's cells are not read, its record is
    c_, p_, r_ = one(cells), one(pal) if pal else "TARGET" if from_dump else "STOCK", one(recs)
    sensor = {("STOCK", "STOCK", "STOCK"): "none (stock)",
              ("TARGET", "STOCK", "TARGET"): "L5 ogsq_fx2_v1 (NTSC squeeze)",
              ("TARGET", "STOCK", "TEST2"): "H5 ogh2560_fx2_v1 (NTSC real rows)",
              ("TEST", "STOCK", "TEST"): "B5 fhband_fx2_v1 (band test)",
              ("STOCK", "TARGET", "TARGET"): "Q5 ogsq880_fx2_v1 (PAL squeeze)",
              ("STOCK", "TARGET", "TEST2"): "P5 ogh2560880_fx2_v1 (PAL real rows)",
              ("TARGET", "STOCK", "K57"): "K5 og57n_fx2_v1 (NTSC 5.7K)",
              ("STOCK", "TARGET", "K57"): "J5 og57n880_fx2_v1 (PAL 5.7K)"}.get((c_, p_, r_))
    if sensor and from_dump and p_ == "TARGET":
        sensor += " (from mode 0x880's stored record and the picture records: a dump does not read mode 0x880's cells)"
    if sensor is None and not pal and c_ == "STOCK" and r_ in ("TARGET", "TEST2", "K57"):
        sensor = "the records of a PAL step (Q5/P5) with mode 0x8c0's cells stock: a PAL design, if this is a dump (the dump does not read mode 0x880's cells)"
    if sensor is None:
        sensor = "MIXED (cells %s, PAL cells %s, records %s)" % (sorted(x for x in cells if x), sorted(x for x in pal if x) or "-", sorted(x for x in recs if x))
    enc57 = None                                  # 2026-11-27: the 5.7K encoder side, named from the printed bytes
    for word, stt in ref.get("encoder_states", {}).items():
        if f.get("avcam_bytes") and f.get("avcam_bytes") == stt["av"] and f.get("libmpr_bytes") == stt["lm"]:
            enc57 = word
    encoder = ("applied (%s, 5.7K: %s)" % (enc57, ref["encoder_states"][enc57]["design"]) if enc57 else
               "applied (L19)" if f["avcam_target"] and not f["avcam_stock"] and not f["avcam_other"] else
               "stock" if f["avcam_stock"] and not f["avcam_target"] and not f["avcam_other"] else
               "not read" if not (f["avcam_stock"] or f["avcam_target"] or f["avcam_other"]) else
               "MIXED (%d stock, %d applied, %d other)" % (f["avcam_stock"], f["avcam_target"], f["avcam_other"]))
    raw = {st[k] for k in st if k.startswith("rawbuf_")}
    warn = None
    if (f["avcam_target"] or enc57) and sensor.startswith("none") and raw == {"STOCK"}:
        warn = ("WARNING: the encoder side (L19) is still applied but every coprocessor site is stock. This is what the FX2's power switch "
                "leaves: it restarts the image processor, not the main processor. Do not record in this state. Take the battery out for 10 "
                "seconds (everything stock), or run the putback, then apply again.")
    return {"family": family, "sensor_side": sensor, "encoder_side": encoder, "warning": warn, "stored_record_0x8c0": ntsc_rec, "stored_record_0x880": pal_rec}


def report(session, facts, which):
    f = facts["s3"]
    if which in WRITE_STEPS:
        lines = ["FX2 1.01 step %s: %s" % (which, f["what"]), "OUTCOME: %s" % f["outcome"], str(f["outcome_line"])] + ["  " + ln for ln in f["problem_lines"]]
        if f.get("text"):
            lines += ["the step's report:"] + ["  " + ln for ln in f["text"]]
        session.save_bytes("fx2_report.txt", ("\n".join(lines) + "\n").encode())
        for ln in lines:
            session.say(ln)
        return
    if which == "osdbadge":                         # LOCAL 2026-12-08
        lines = ["FX2 1.01 osdbadge (screen overlay only), %s" % time.strftime("%Y-%m-%d %H:%M:%S"), f["header"],
                 "OUTCOME: %s" % ("badges drawn once and read back for 5 s (left on screen)" if f["ready"] else "NOT DRAWN (see the lines below)")]
        lines += [ln for ln in f.get("raw_lines", []) if ln.startswith(("badge ", "before ", "t ", "summary ", "outside ", "events ", "DONE:", "NOTHING TO DO", "!!"))]
        session.save_bytes("fx2_report.txt", ("\n".join(lines) + "\n").encode())
        for ln in lines:
            session.say(ln)
        return
    if which == "cardprobe":                        # LOCAL 2026-12-08: the whole raw result is kept; the report lists what the card holds
        raw = f.get("raw_lines", [])
        found = "found FX2BOOT/SETTINGS.TXT" in raw
        why = next((ln for ln in raw if ln.startswith(("no FX2BOOT", "no card nodes", "fs fat", "fs unknown"))), None)
        lines = ["FX2 1.01 cardprobe (read-only), %s" % time.strftime("%Y-%m-%d %H:%M:%S"), f["header"],
                 "OUTCOME: %s" % ("probe ran to the end; " + ("FX2BOOT/SETTINGS.TXT FOUND" if found else "settings file NOT found (%s)" % why)
                                  if f["ready"] else "probe stopped early (see the lines below)")]
        lines += [ln for ln in raw if ln.startswith(("node ", "part ", "mbrpart ", "fs ", "cluster_bytes ", "== dir ", "item ", "dirend ",
                                                     "found ", "no ", "text bytes ", "txt ", "== reads ", "!!"))]
        session.save_bytes("fx2_report.txt", ("\n".join(lines) + "\n").encode())
        for ln in lines:
            session.say(ln)
        return
    if which in ("cardread", "cardwrite"):          # LOCAL 2026-12-09: the whole raw result is kept (verify_rawcap.py reads it)
        raw = f.get("raw_lines", [])
        if which == "cardread":
            out = "measured (MB/s per block size below)" if f["ready"] else "NOT measured (see the lines below)"
        else:
            out = next((ln for ln in raw if ln.startswith(("DONE: wrote", "STOPPED after", "NOTHING WRITTEN"))), "stopped early (see the lines below)")
        lines = ["FX2 1.01 %s, %s" % (which, time.strftime("%Y-%m-%d %H:%M:%S")), f["header"], "OUTCOME: %s" % out]
        lines += [ln for ln in raw if ln.startswith(("node ", "size ", "open ", "pass ", "kmsg", "OUTCOME ", "contiguous", "range ", "header ",
                                                     "written ", "sectors ", "speed ", "MBps ", "readback", "stop ", "!!"))]
        if which == "cardwrite":
            lines.append("Next: card into the Mac, then python3 FX2_Report/emu/ram_method/cardspeed/verify_rawcap.py after /Volumes/<card> "
                         "--result %s" % (Path(session.dir) / "readcheck_result.txt" if getattr(session, "dir", None) else "<this session folder>/readcheck_result.txt"))
        session.save_bytes("fx2_report.txt", ("\n".join(lines) + "\n").encode())
        for ln in lines:
            session.say(ln)
        return
    if which in ("rawscanlater", "rawfetch"):       # LOCAL 2026-12-09: the deferred scan
        raw = f.get("raw_lines", [])
        res = Path(session.dir) / "readcheck_result.txt" if getattr(session, "dir", None) else "<this session folder>/readcheck_result.txt"
        out = next((ln[8:] for ln in reversed(raw) if ln.startswith("OUTCOME ")), "no OUTCOME line (see the lines below)")
        if which == "rawscanlater":
            keep = ("binary ", "spawned ", "scanner ", "!!", "OUTCOME ")
            nxt = ("Next: UNPLUG the USB cable now. Within 20 s put the camera in the state to scan (STILL, or the MOVIE switch; RAW Output set "
                   "beforehand). Leave it alone for 2 minutes (the scanner waits for live view, then 25 s, then ~6 s of scanning). Then plug "
                   "in and open session_rawfetch.command." if f["ready"] else
                   "Next: nothing is running. Read the lines above; a busy .part means: battery out, then try again.")
        else:
            keep = ("== deferred", "pid ", "p ", "live ", "scan at", "memguard", "!!", "tiles ", "faults ", "stop ", "OUTCOME ")
            nxt = "Next: python3 FX2_Report/emu/ram_method/rawscan/rawscan_analyze.py S2=%s (label it S1/S2/S3 by camera state)" % res
        lines = ["FX2 1.01 %s, %s" % (which, time.strftime("%Y-%m-%d %H:%M:%S")), f["header"], "OUTCOME: %s" % out]
        lines += [ln for ln in raw if ln.startswith(keep)] + [nxt]
        session.save_bytes("fx2_report.txt", ("\n".join(lines) + "\n").encode())
        for ln in lines:
            session.say(ln)
        return
    if which in ("rawscan", "rawgrab"):             # LOCAL 2026-12-09: the whole raw result is kept (rawscan_analyze.py / rawgrab_render.py read it)
        raw = f.get("raw_lines", [])
        res = Path(session.dir) / "readcheck_result.txt" if getattr(session, "dir", None) else "<this session folder>/readcheck_result.txt"
        if which == "rawscan":
            out = next((ln[8:] for ln in raw if ln.startswith("OUTCOME ")), "no OUTCOME line (see the lines below)")
            keep = ("map ", "maps ", "memguard", "!!", "tiles ", "faults ", "stop ", "OUTCOME ")
            nxt = "Next: python3 FX2_Report/emu/ram_method/rawscan/rawscan_analyze.py S2=%s (label it S1/S2/S3 by camera state)" % res
        else:
            out = next((ln for ln in raw if ln.startswith(("DONE: grabbed", "STOPPED after", "NOTHING WRITTEN"))), "stopped early (see the lines below)")
            keep = ("node ", "contiguous", "range ", "header ", "request ", "grab ", "blk ", "memguard", "kmsg", "written ", "speed ", "readback",
                    "stop ", "!!")
            nxt = ("Next: card into the Mac, then python3 FX2_Report/emu/ram_method/rawscan/rawgrab_render.py render /Volumes/<card> --result %s "
                   "--out <folder>" % res)
        lines = ["FX2 1.01 %s, %s" % (which, time.strftime("%Y-%m-%d %H:%M:%S")), f["header"], "OUTCOME: %s" % out]
        lines += [ln for ln in raw if ln.startswith(keep)] + [nxt]
        session.save_bytes("fx2_report.txt", ("\n".join(lines) + "\n").encode())
        for ln in lines:
            session.say(ln)
        return
    if which == "osdmsg":                           # LOCAL 2026-12-08
        lines = ["FX2 1.01 osdmsg (screen overlay only), %s" % time.strftime("%Y-%m-%d %H:%M:%S"), f["header"],
                 "OUTCOME: %s" % ("message drawn and rows put back" if f["ready"] else "NOT DRAWN (see the lines below)")]
        lines += [ln for ln in f.get("raw_lines", []) if ln.startswith(("message:", "DONE:", "NOTHING TO DO", "!!"))]
        session.save_bytes("fx2_report.txt", ("\n".join(lines) + "\n").encode())
        for ln in lines:
            session.say(ln)
        return
    if which == "osdprobe":                         # LOCAL 2026-12-08: the raw result is the record; render it with og69/osd/osd_render.py
        lines = ["FX2 1.01 osdprobe (read-only), %s" % time.strftime("%Y-%m-%d %H:%M:%S"), f["header"]]
        lines += [ln for ln in f.get("raw_lines", []) if ln.startswith(("osd ", "osdend ", "!!"))]
        session.save_bytes("fx2_report.txt", ("\n".join(lines) + "\n").encode())
        for ln in lines:
            session.say(ln)
        return
    if which == "sample":                           # LOCAL 2026-12-04
        sp = f.get("sampler", {})
        lines = ["FX2 1.01 sample, %s" % time.strftime("%Y-%m-%d %H:%M:%S"), f["header"], str(sp.get("summary")),
                 "samples: %d (page lines %d)" % (sp.get("count", 0), sp.get("page_lines", 0)),
                 "self-check: %s (%d page-hash lines)" % ("INVALID: cached view, do not use" if sp.get("invalid") else
                                                          ("ok" if sp.get("hash_checks") else "MISSING"), sp.get("hash_checks", 0)),
                 "counter 0x190cfc0 values seen: %s" % sp.get("cfc0_values"), "neighbour 0x190cfc4 values seen: %s" % sp.get("cfc4_values"),
                 "gate 1 byte 0x1222d08 values seen: %s" % sp.get("gate1_values"), "flag 0x19c45b8 values seen: %s" % sp.get("b8_values"),
                 "first: %s" % sp.get("first"), "last: %s" % sp.get("last")]
        lines += ["problem lines:"] + ["  " + ln for ln in f["problem_lines"]] if f["problem_lines"] else ["no problem lines"]
        session.save_bytes("fx2_report.txt", ("\n".join(lines) + "\n").encode())
        for ln in lines:
            session.say(ln)
        return
    lines = ["FX2 1.01 %s, %s" % (which, time.strftime("%Y-%m-%d %H:%M:%S")), f["header"], f["verdict"],
             "identity: %d same, %d differ" % (f["identity_same"], f["identity_differs"]),
             "kernel: %s" % f["kernel_version"], "command line: %s" % f["kernel_command_line"]]
    for s in f["coprocessor_sites"]:
        lines.append("  coprocessor %-16s %s len %-4d %s%s" % (s["name"], s["address"], s["length"], s["state"], "" if s["shown"] is None else "  (" + s["shown"] + ")"))
    lines += ["  " + ln for ln in f["libmpr_sites"]] + ["  " + ln for ln in f["avcam_guards"]]
    lines.append("  av-cam.bin sites: %d stock, %d target, %d other" % (f["avcam_stock"], f["avcam_target"], f["avcam_other"]))
    lines += ["problem lines:"] + ["  " + ln for ln in f["problem_lines"]] if f["problem_lines"] else ["no problem lines"]
    cs = camera_state(f)                          # v5
    lines[3:3] = ["camera set to: %s" % cs["family"], "sensor side in place: %s" % cs["sensor_side"], "output size (4K class): %s" % output_size(f),
                  "encoder side: %s" % cs["encoder_side"]] + \
                 ([cs["warning"]] if cs["warning"] else [])
    d = f.get("decoded")
    if d:
        sr = d.get("sensor_registers")
        if sr:
            lines.append("sensor register shadow: closest matrix column %d (%d of %d rows equal; modes %s); register row 0 holds %d (column %d is the full-height read-out)"
                         % (sr["closest_column"], sr["rows_equal_per_column"][sr["closest_column"]], sr["rows"], ", ".join(sr["modes_using_it"]), sr["register_row0"], sr["full_height_column"]))
        lines.append("register matrix equals the file: %s" % d.get("matrix_equals_file"))
        zero = [m for m, v in d.get("stored_records", {}).items() if v["all_zero"]]
        same = [m for m, v in d.get("stored_records", {}).items() if not v["bytes_differing_from_emulation"]]
        lines.append("stored drive-parameter records: %d read, %d equal to the emulated ones, %d all zero" % (len(d.get("stored_records", {})), len(same), len(zero)))
        v = d.get("stored_records", {}).get("0x8c0")
        if v:
            lines.append("  mode 0x8c0: %d bytes differ from the emulation at %s" % (v["bytes_differing_from_emulation"], ", ".join(v["offsets"])))
        if d.get("stored_record_design_bytes"):
            lines.append("  mode 0x8c0, the design's %(of)d bytes: %(stock)d stock, %(design)d as the design" % d["stored_record_design_bytes"])
        if d.get("stored_record_design_pal_bytes"):          # v5
            lines.append("  mode 0x880 (PAL 25p), the PAL designs' %(of)d bytes: %(stock)d stock (50 Hz), %(design)d as the design" % d["stored_record_design_pal_bytes"])
        if d.get("size_table"):
            lines.append("movie size table: " + "; ".join("%dx%d id %#x" % tuple(r) for r in d["size_table"]))
        if d.get("raw_write_buffer_words"):
            lines.append("raw write buffer words (memory manager): %(stock)d stock, %(new)d applied, %(other)d other" % d["raw_write_buffer_words"])
        mm = d.get("memory_manager")
        if mm:
            lines.append("memory manager workspace %s (%s)" % (mm["workspace"], "decoded" if mm["as_expected"] else "NOT at the expected address: not decoded"))
            if mm.get("as_expected"):
                lines.append("  raw write buffer units seen (live or left over): %s" % mm["raw_write_buffer_units_seen"])
                for o in mm["live_objects"]:
                    if o["in_use"] or o["divided_as_group"]:
                        lines.append("  live: key %s size %d%s%s" % (o["key"], o["size"], ", open as %s" % o["opened_as"] if o["opened_as"] else "",
                                                                   ", divided as group %s" % o["divided_as_group"] if o["divided_as_group"] else ""))
                for o in mm["left_over_objects"][:30]:
                    lines.append("  left over: key %s size %d x %d" % (o["key"], o["size"], o["count"]))
                if mm["left_over_divisions"]:
                    lines.append("  left-over divisions: %s" % ", ".join(mm["left_over_divisions"][:20]))
        for r in d.get("output_records") or []:
            lines.append("output record %d: %dx%d, format code %d, type %d; picture %s bytes (at 3840x2560: %s; buffers 0x2d9 / 0x4c4 hold 13,271,040)"
                         % (r["record"], r["w"], r["h"], r["format_code"], r["type"], r["picture_bytes"], r["bytes_at_3840x2560"]))
        rv = d.get("resize_view")
        if rv:
            lines.append("resize view %s: flag bytes +4/+5 = %d/%d (%s); first stage %dx%d, crop %dx%d, first scaler %dx%d, output %dx%d, mode %s"
                         % (rv["address"], rv["flags"][4], rv["flags"][5], "the first-scaler size follows the output size" if rv["follows_output_size"] else "no override",
                            *rv["first_stage"], *rv["crop"], *rv["first_scaler"], *rv["output"], rv["mode"]))
            if "records_in_place" in rv:
                mode_ok = rv["mode"] in ("0x8c0", "0x880")       # the 4K 23.98p / 25p modes; another mode = the view of the last mode run (e.g. STILL)
                lines.append("  the picture records in place (%s) give a first scaler of %dx%d: %s"
                             % (rv["records_in_place"], *rv["first_scaler_by_records"],
                                "the view agrees" if rv["sizes_agree"] else
                                "the view is of mode %s, not the 4K movie mode (0x8c0 / 0x880): the camera was not on MOVIE at 4K when it was saved, "
                                "so the two are not compared" % rv["mode"] if not mode_ok else
                                # issue 5: with SteadyShot Active / Dynamic Active the view's first scaler is raised by a margin word (4336x2877
                                # and 5486x3658 for 2,560 rows) and the camera records clean 3840x2560 files; without a margin a difference was
                                # the L5 + L16 crash
                                "the view DIFFERS, by more than the output needs: a SteadyShot margin (%s), which runs on FX2s with og2560" % margin_name(rv)
                                if rv["first_scaler"][1] > max(rv["output"][1], rv["first_scaler_by_records"][1]) and rv["output"][1] <= rv["first_scaler_by_records"][1] else
                                "the view DIFFERS (the second scaler is handed a size the first scaler does not deliver; "
                                "the view may also be left from an earlier state)"))
        mw = d.get("margin_words")
        if mw:
            # Pull request 6, second version: the switch alone does not tell (SteadyShot Active applied 7208 with switch 3, GitHub issue 5),
            # so judge from the view: the override stores max(records' first scaler, output / (1 - margin)), so a margin is in use when the
            # view exceeds both.
            fs = rv and "records_in_place" in rv and (rv["first_scaler"][1], rv["output"][1], rv["first_scaler_by_records"][1])
            note = ("margin in use: the view asks the first scaler for %d rows for %d output rows, %.1f%% (%s)" % (fs[0], fs[1], 100.0 * (1 - fs[1] / fs[0]), margin_name(rv))
                    if fs and fs[0] > max(fs[1], fs[2])
                    else "no margin in use: the view's first scaler is no larger than the records or the output give" if fs
                    else "whether one is in use shows in the resize view")
            lines.append("resize margin words at %s: %s; switch %d (%s)"
                         % (mw["address"], ", ".join(str(x) for x in mw["words"]), mw["switch"], note))
        fh = next((x for x in f["coprocessor_sites"] if x["name"] == "fehold"), None)
        if fh:
            lines.append("fallback code word (fehold_fx2_v1) at %s: %s" % (fh["address"], fh["state"]))
        kr = d.get("kprint")
        if kr:
            if kr["exception"]:
                lines.append("kprint (kept across a restart without power loss): an EXCEPTION RECORD: task %s, %s, pc %s, lr %s, DFAR %s%s%s"
                             % (kr.get("task", "?"), kr.get("cause", "?"), ", ".join(kr["pcs"]), kr.get("lr", "?"), kr.get("dfar", "?"),
                                "; the forced 'S-Ele Refresh ng' exception (a pipeline stage still busy after 11 frames: the camera restarted)"
                                if kr["forced_refresh_exception"] else "", "; snapshot saved" if kr.get("snapshot_saved") else ""))
            else:
                lines.append("kprint: no exception record")
        sh = d.get("snapshot_head")
        if sh:
            # the area always holds some bytes (12,800 non-zero on a camera that never crashed in this power-on); only the tag marks a saved image
            lines.append("snapshot debug image at %s: %s; %d non-zero bytes in its first pages; first bytes %s"
                         % (sh["address"], "all zero" if sh["all_zero"] else "a SAVED SNAPSHOT (tag SOLID_SSHOT found: kept across a restart without power loss)"
                            if sh["tag_found"] else "no snapshot (no SOLID_SSHOT tag; the bytes there are other data)", sh["nonzero_bytes"], sh["first_bytes"][:48]))
            for s in (sh["strings"][:20] if sh["tag_found"] else []):
                lines.append("  snapshot string: %s" % s[:120])
        ss = d.get("scaler_state")
        if ss:
            lines.append("resize state (pages ported from the A7 IV's by code reference; the block's layout is not confirmed, so sizes are searched):")
            for k, v in ss.get("where_sizes_occur", {}).items():
                lines.append("  %s at %s%s" % (k, ", ".join(v[:10]), " ..." if len(v) > 10 else ""))
            if "resize_settings_0x190ea40" in ss:
                lines.append("  module settings 0x190ea40: %s" % ss["resize_settings_0x190ea40"])
        dp = d.get("display")
        if dp:
            lines.append("display (what the screen step changes):")
            if "panel_types" in dp:
                t = dp["panel_types"]
                lines.append("  panel types: rear %d (%s), viewfinder %d (%s)" % (t["rear_0x19d98cc"], t["rear_aspect"], t["viewfinder_0x19d99fc"], t["viewfinder_aspect"]))
            if "fit_16x9_picture" in dp:
                ft = dp["fit_16x9_picture"]
                lines.append("  a 16:9 picture: fit word on a 4:3 panel %d, on a 3:2 panel %d (3 letterbox, 0 fill)" % (ft["on_4x3_panel"], ft["on_3x2_panel"]))
            if "desqueeze_words" in dp:
                lines.append("  De-Squeeze Display ratio and crop words: %s" % dp["desqueeze_words"])
            if "screen_words" in dp:
                lines.append("  screen step words: %(stock)d stock, %(new)d applied, %(other)d other" % dp["screen_words"])
            for t, rw in dp.get("frame_rectangles_16x9_picture", {}).items():
                lines.append("  frame table %s: row 0 %s, row 1 %s, row 2 %s" % (t, rw["row0"], rw["row1"], rw["row2"]))
    session.save_bytes("fx2_report.txt", ("\n".join(lines) + "\n").encode())
    for ln in lines[:8] + lines[-6:]:
        session.say(ln)


def last_saved_sha():
    """The SHA-256 of the result the newest saved session of this kit fetched, or None."""
    root = c.PRIVATE_ROOT
    if not root.is_dir():
        return None
    for folder in sorted((p for p in root.iterdir() if p.is_dir() and p.name.startswith("CT6_")), reverse=True):
        try:
            return json.loads((folder / "manifest.json").read_text(encoding="utf8"))["results"]["ct6"]["result"]["sha256"]
        except (OSError, KeyError, TypeError, ValueError):
            continue
    return None


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("which", choices=sorted(PINS))
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--go", action="store_true")
    ap.add_argument("--remove-only", action="store_true")
    ap.add_argument("--clear-result", metavar="SHA256", help="first delete the result file of an earlier run from the RAM disk, only if its SHA-256 is this")
    ap.add_argument("--firmware-shown")
    ap.add_argument("--writes-memory", action="store_true", help="needed for a write step (%s): it changes the running camera's memory" % ", ".join(WRITE_STEPS))
    ap.add_argument("--writes-flash", action="store_true", help="needed besides --writes-memory for a start-up loader step that can write the camera's flash "
                    "(%s): a battery change does not undo it, the uninstall step W41 does" % ", ".join(LOADER_FLASH))
    ap.add_argument("--writes-card", action="store_true", help="needed for cardwrite / rawgrab: they write the memory card (only inside RAWCAP.BIN)")
    a = ap.parse_args()
    if a.which == "cardwrite" and a.go and not (a.dry_run or a.selftest) and not a.writes_card:   # LOCAL 2026-12-09
        raise SystemExit("cardwrite writes the memory card (up to 1 GiB, only inside RAWCAP.BIN, after checking its header). It needs --writes-card. "
                         "Nothing was sent.")
    if a.which == "rawgrab" and a.go and not (a.dry_run or a.selftest) and not a.writes_card:     # LOCAL 2026-12-09
        raise SystemExit("rawgrab writes the memory card (two copies of up to 128 MiB, only inside RAWCAP.BIN, after checking its header and request). "
                         "It needs --writes-card. Nothing was sent.")
    if a.which in WRITE_STEPS and a.go and not (a.dry_run or a.selftest) and not a.writes_memory:
        raise SystemExit("%s is a write step: %s. It needs --writes-memory as well. Use fx2_apply.py. Nothing was sent." % (a.which, WRITE_STEPS[a.which][2]))
    if a.which in LOADER_FLASH and a.go and not (a.dry_run or a.selftest) and not a.writes_flash:
        raise SystemExit("%s can write the camera's FLASH: %s. A battery change does not undo that; the uninstall step (W41) does. "
                         "It needs --writes-flash as well. Use the start-up loader's launchers. Nothing was sent." % (a.which, WRITE_STEPS[a.which][2]))
    if a.which == "osdbadge" and a.go and not (a.dry_run or a.selftest) and not a.writes_memory:   # LOCAL 2026-12-08
        raise SystemExit("osdbadge draws four small badges on the screen overlay once and leaves them. It needs --writes-memory. Nothing was sent.")
    if a.which == "osdmsg" and a.go and not (a.dry_run or a.selftest) and not a.writes_memory:     # LOCAL 2026-12-08
        raise SystemExit("osdmsg draws on the screen overlay for 1.5 s (rows 208..271, put back afterwards). It needs --writes-memory. Nothing was sent.")
    lib = use(a.which)
    if a.dry_run or a.selftest:
        if a.selftest:                              # --dry-run and --selftest win over --go (the launchers always pass --go): nothing is sent
            for line in selftest(lib):
                print("PASS  " + line)
            print("all checks passed; nothing was sent to any device")
        else:
            print("\n".join(R.dry_run_lines(lib)))
        return
    if not a.go or a.firmware_shown != FIRMWARE:
        raise SystemExit("A live run needs --go and --firmware-shown %s (the version the camera's menu shows). Nothing was sent." % FIRMWARE)
    R.refusals(lib)
    selftest(lib)                                   # the flow must pass on the simulated camera on the day, before the real one
    import ct1_stage2_service as service
    # A result left on the RAM disk by the run before stops a new run. Without --clear-result the newest result saved on this PC is named: the
    # runner deletes the camera's file only if its SHA-256 is that one, i.e. only a result already here.
    R.CLEAR_SHA = a.clear_result or last_saved_sha()
    body = R.body_remove_only if a.remove_only else R.body_run
    with c.Session("remove_only" if a.remove_only else "fx2_%s" % a.which, test="CT6") as session:
        session.results.update(firmware_shown_on_camera=a.firmware_shown, model=MODEL, which=a.which, library_sha256=PINS[a.which][1],
                               pc={"platform": platform.platform(), "python": sys.version.split()[0]})
        inner = service.connect(session)
        try:
            R.service_session(session, inner, lambda cam: body(session, cam, lib), lib)
            facts = session.results.get("ct6", {}).get("result")
            if facts and not a.remove_only:
                pages = facts.pop("_pages", {})
                for addr, (name, blob) in sorted(pages.items()):
                    session.save_bytes("cp_%s_%08x.bin" % (name, addr), blob)
                report(session, facts, a.which)
        finally:
            time.sleep(3)
            c.print_pnp(session, "after the stop request")
            out = session.results.get("ct6", {})
            print("Library sent: %s. On the camera now: %s." % (
                "yes" if out.get("library_sent") else "no",
                {False: "no (confirmed)", True: "YES", None: "not sent" if not out.get("library_sent") and not a.remove_only else "UNKNOWN"}[out.get("library_on_camera_after")]))
            if a.which in WRITE_STEPS:
                print("This was a WRITE step. A cold boot (battery out for 10 seconds) undoes everything written. The power switch alone does NOT: on the FX2 it puts the image processor's steps back but keeps the encoder step (L19), a mixed state not to record in (GitHub issue 5). Keep the camera on between steps; to undo, use the putback or take the battery out.")
            elif a.which == "rawscanlater":           # LOCAL 2026-12-09
                print("Memory was not changed, but a scanner PROCESS was left running on the camera (it ends itself within ~4.5 min; battery out ends it at once). Unplug the USB cable now.")
            else:
                print("Nothing on the camera was changed. Unplug and replug the USB cable before another run; a cold boot (battery out) clears the result file.")


if __name__ == "__main__":
    main()
