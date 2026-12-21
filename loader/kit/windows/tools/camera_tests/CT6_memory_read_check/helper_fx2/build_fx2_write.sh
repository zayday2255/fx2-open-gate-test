#!/bin/bash
# Build the FX2 1.01 write libraries from the A7 IV helper's source (helper/readcheck.c), with this build's tables and constants
# (FX2 port, 2026-11-25). Run gen_fx2_write.py first.
# usage: build_fx2_write.sh        (writes libJit_fx2_<step>.so into this folder and prints SHA-256, size, step)
# Flags are those of helper/rebuild.sh. Differences from an A7 IV build: the headers of gen_fx2_write.py, the FX2 1.01 libsencore.so to link
# against, and these constants (modding/FX2_PORT.md):
#   L13/L14  the DMM server's page of pointers 0x192f000: workspace +0xc28, unit objects +0x77c (modding/FX2_PORT_DMM_SIZE.md); the four
#            words of dmmwb4688_fx2_v1 with the A7 IV / A7C II texts (fit: two units of 33,003,520 bytes in the parent key 0x6fa)
#   L5/L6    IMAGER 0x1750860 (0xa0d74c returns it; = A7C II 0x18aeb8c), drive-parameter pointer at control +0x6ac (the FX2's control
#            object puts every field 8 bytes on from the A7C II's +0x684: the constructor block 0xa0fab6 stores it at 0xa0fbe8), stored
#            record 0x170 bytes (0xa10ae2)
#   L19/L20, N19   av-cam.bin at physical 0x401000000 (kemco.txt: memrsv=0x01000000@0x401000000:ex, as the A7 IV and A7C II)
# Steps as in the FX3 kit, plus the A7 IV kit's raw write buffer: L = open gate (13/14 raw write buffer, 5/6 sensor side, 16/17 output size,
# 19/20 encoder side with the MP4 header heights), N19 = the encoder side without the heights (--no-meta; put back by L20),
# S = the screen words (16/17). No C step (the FX2's own De-Squeeze Display is kept) and no P step (the FX2's av-cam opens playback
# decodes with the A7 IV's 8K channel: modding/FX2_PORT_ENCODER.md).
set -e
H="$(cd "$(dirname "$0")" && pwd)"
SEN="$H/../../../work/extracted/fx2_101/0700_part_image/dev/nflasha15/lib/libsencore.so"
cd "$H/../helper"
CC=(../../../work/venv_zig/Scripts/python.exe -m ziglang cc -target aarch64-linux-gnu -std=gnu11 -O1 -Wall -Wextra -Werror -fPIC -shared -nostdlib -ffreestanding
    -fno-stack-protector -fno-builtin -fno-asynchronous-unwind-tables -Wl,-soname,libJit.so -Wl,--no-undefined -Wl,-z,now -g0 -s -Wl,-z,max-page-size=4096)
for L in 13 14; do
  "${CC[@]}" -DLEVEL=$L '-DDMM_SITES_H="expected_dmm_dmmwb4688_fx2_v1.h"' -DDMM_GLOBALS=0x0192f000UL -DG_WORKSPACE=0xc28U -DG_UNITS=0x77cU \
    readcheck.c "$SEN" -o "$H/libJit_fx2_L$L.so"
done
for L in 5 6; do
  "${CC[@]}" -DLEVEL=$L '-DSITES_H="expected_sites_ogsq_fx2_v1.h"' '-DDESIGN_LABEL="ogsq_fx2_v1"' -DIMAGER=0x1750860UL -DCTRL_DRVPARAM=0x6acU -DREC=0x170U \
    readcheck.c "$SEN" -o "$H/libJit_fx2_L$L.so"
done
# B5/B6 (second kit, 2026-11-26): the same levels 5/6 with fhband_fx2_v1, the A7 IV's fhband_v1 (full-height read-out, the stock 16:9 band),
# test 1 of the diagnostic ladder after the first FX2 test crashed on movie entry
for L in 5 6; do
  "${CC[@]}" -DLEVEL=$L '-DSITES_H="expected_sites_fhband_fx2_v1.h"' '-DDESIGN_LABEL="fhband_fx2_v1"' -DIMAGER=0x1750860UL -DCTRL_DRVPARAM=0x6acU -DREC=0x170U \
    readcheck.c "$SEN" -o "$H/libJit_fx2_B$L.so"
done
# H5/H6 (fourth kit, 2026-11-26): the same levels 5/6 with ogh2560_fx2_v1, the A7 IV's ogh2560_v1 (ogsq_v3 with records whose first-stage
# scaler gives 4336x2560). On the FX2 the output size 3840x2560 needs it: the resize set-up raises the first-scaler size it hands on to
# the output size (modding/FX2_PORT.md, "Why L16 crashed")
for L in 5 6; do
  "${CC[@]}" -DLEVEL=$L '-DSITES_H="expected_sites_ogh2560_fx2_v1.h"' '-DDESIGN_LABEL="ogh2560_fx2_v1"' -DIMAGER=0x1750860UL -DCTRL_DRVPARAM=0x6acU -DREC=0x170U \
    readcheck.c "$SEN" -o "$H/libJit_fx2_H$L.so"
done
# Q5/Q6 and P5/P6 (fifth kit, 2026-11-27, PAL): the same levels 5/6 for mode 0x880, the drive mode of 4K 25p on a PAL-set FX2 (its stored
# record comes from the 50 Hz input table, so the 0x8c0 libraries refuse there). Q = ogsq880_fx2_v1 (squeeze: L5 moved to 0x880, the A7 IV's
# ogsq880_v1), P = ogh2560880_fx2_v1 (real rows: H5 moved to 0x880; the record pair is shared by 0x880 and 0x8c0)
for L in 5 6; do
  "${CC[@]}" -DLEVEL=$L '-DSITES_H="expected_sites_ogsq880_fx2_v1.h"' '-DDESIGN_LABEL="ogsq880_fx2_v1"' -DIMAGER=0x1750860UL -DCTRL_DRVPARAM=0x6acU -DREC=0x170U     readcheck.c "$SEN" -o "$H/libJit_fx2_Q$L.so"
  "${CC[@]}" -DLEVEL=$L '-DSITES_H="expected_sites_ogh2560880_fx2_v1.h"' '-DDESIGN_LABEL="ogh2560880_fx2_v1"' -DIMAGER=0x1750860UL -DCTRL_DRVPARAM=0x6acU -DREC=0x170U     readcheck.c "$SEN" -o "$H/libJit_fx2_P$L.so"
done
# K5/K6 and J5/J6 (2026-11-27, GitHub issue 7: 5.7K): the same levels 5/6 with og57n_fx2_v1 (mode 0x8c0, NTSC) and og57n880_fx2_v1 (mode
# 0x880, PAL): the A7 IV's og57n_v1 / og57n880_v1, the squeeze designs' cells and stored records with records whose first scaler gives 5760x3840
for L in 5 6; do
  "${CC[@]}" -DLEVEL=$L '-DSITES_H="expected_sites_og57n_fx2_v1.h"' '-DDESIGN_LABEL="og57n_fx2_v1"' -DIMAGER=0x1750860UL -DCTRL_DRVPARAM=0x6acU -DREC=0x170U \
    readcheck.c "$SEN" -o "$H/libJit_fx2_K$L.so"
  "${CC[@]}" -DLEVEL=$L '-DSITES_H="expected_sites_og57n880_fx2_v1.h"' '-DDESIGN_LABEL="og57n880_fx2_v1"' -DIMAGER=0x1750860UL -DCTRL_DRVPARAM=0x6acU -DREC=0x170U \
    readcheck.c "$SEN" -o "$H/libJit_fx2_J$L.so"
done
for L in 16 17; do
  # K16/K17 (5.7K): og57cp_fx2_v3, the A7 IV's og57cp_v3 (four scaler units, the 0x43f output buffer, the output size 5760x3840), in L16's place
  "${CC[@]}" -DLEVEL=$L '-DWORDS_H="expected_words_og57cp_fx2_v3.h"' readcheck.c "$SEN" -o "$H/libJit_fx2_K$L.so"
  "${CC[@]}" -DLEVEL=$L '-DWORDS_H="expected_words_outsz2560_fx2_v1.h"' readcheck.c "$SEN" -o "$H/libJit_fx2_L$L.so"
  "${CC[@]}" -DLEVEL=$L '-DWORDS_H="expected_words_lcd32dsq_fx2_v1.h"' readcheck.c "$SEN" -o "$H/libJit_fx2_S$L.so"
  # F16/F17 (fourth kit, the fallback): fehold_fx2_v1, one code word of the resize set-up
  "${CC[@]}" -DLEVEL=$L '-DWORDS_H="expected_words_fehold_fx2_v1.h"' readcheck.c "$SEN" -o "$H/libJit_fx2_F$L.so"
  # A16/A17 (pull request 10 of the test repo, a contributor's step; folded in 2026-11-28): dsq15_fx2_v1, the 1.3x de-squeeze entry at
  # 2.25:1, on top of S16. The header is the contributor's (hand-written, not from gen_fx2_write.py). The pinned A16 / A17 were built from
  # the readcheck.c of the repo's commit ccfae57 and rebuild byte for byte from it; today's readcheck.c gives other bytes, as for every step.
  "${CC[@]}" -DLEVEL=$L '-DWORDS_H="expected_words_dsq15_fx2_v1.h"' readcheck.c "$SEN" -o "$H/libJit_fx2_A$L.so"
  # Y16/Y17 (a contributor's step, taken in 2026-11-28 after build/check_nrsoff_fx2.py): nrsoff_fx2_v1, the A7 IV's nrsoff_v1 at the FX2's
  # address (CamNrOnOff, byte 0x1f43381). Hand-written header; the pinned libraries rebuild byte for byte from the repo's commit ccfae57.
  # Named Z16/Z17 until 2026-11-29; the public repo's pull request 18 gave Z16/Z17 to og6144tcp_fx2_v1 (the recipes below).
  "${CC[@]}" -DLEVEL=$L '-DWORDS_H="expected_words_nrsoff_fx2_v1.h"' readcheck.c "$SEN" -o "$H/libJit_fx2_Y$L.so"
done
for L in 19 20; do
  "${CC[@]}" -DLEVEL=$L '-DMP_H="expected_mp_ogfile2560_hs_s_fx2_v2.h"' -DAVCAM_PHYS=0x401000000UL readcheck.c -o "$H/libJit_fx2_L$L.so"
done
"${CC[@]}" -DLEVEL=19 '-DMP_H="expected_mp_ogfile2560_hs_s_fx2_v1.h"' -DAVCAM_PHYS=0x401000000UL readcheck.c -o "$H/libJit_fx2_N19.so"
# 2026-11-27 (GitHub issue 7): K19/K20 = ogfile57r300m1_fx2_v4 (5.7K encoder side: two cores, 300 Mbps on the 100M+ settings, I and P pictures
# only, the HEVC edit list at 0, the MP4 headers at 5760x3840); M19 = ogfile57r300m1_fx2_v3 (the same without the MP4 size: --no-meta; put back
# by K20); I19/I20 = ogfilesi2560_fx2_v1 (XAVC S-I 4K at 3840x2560, on top of L19); G19/G20 = ogfilesi57_fx2_v1 (S-I at 5760x3840, on top of K19)
for L in 19 20; do
  "${CC[@]}" -DLEVEL=$L '-DMP_H="expected_mp_ogfile57r300m1_fx2_v4.h"' -DAVCAM_PHYS=0x401000000UL readcheck.c -o "$H/libJit_fx2_K$L.so"
  "${CC[@]}" -DLEVEL=$L '-DMP_H="expected_mp_ogfilesi2560_fx2_v1.h"' -DAVCAM_PHYS=0x401000000UL readcheck.c -o "$H/libJit_fx2_I$L.so"
  "${CC[@]}" -DLEVEL=$L '-DMP_H="expected_mp_ogfilesi57_fx2_v1.h"' -DAVCAM_PHYS=0x401000000UL readcheck.c -o "$H/libJit_fx2_G$L.so"
done
"${CC[@]}" -DLEVEL=19 '-DMP_H="expected_mp_ogfile57r300m1_fx2_v3.h"' -DAVCAM_PHYS=0x401000000UL readcheck.c -o "$H/libJit_fx2_M19.so"
# Pull request 18 of the public repo (a contributor's, merged 2026-11-29): open gate beyond 5.7K on PAL (../og_beyond57k/README.md). One letter per
# size: V 5760x4224, X 6144x3968, Z 6144x4096, T 6528x4224, D 6528x4288; 5/6 sensor side (mode 0x880), 16/17 output words, 19/20 encoder side.
# The headers are the contributor's (og_beyond57k/make_og_headers.py). The pinned libraries were built from the readcheck.c of the repo's commit
# ccfae57 and rebuild byte for byte from it with this compiler and these flags (checked 2026-11-29); today's readcheck.c gives other bytes.
for spec in "V og4224n880 og4224cp ogfile4224" "X og6144n880 og6144cp ogfile6144" "Z og6144tn880 og6144tcp ogfile6144t" "T og6528mn880 og6528mcp ogfile6528m" "D og6528gn880 og6528gcp ogfile6528g"; do
  set -- $spec
  for L in 5 6; do
    "${CC[@]}" -DLEVEL=$L "-DSITES_H=\"expected_sites_$2_fx2_v1.h\"" "-DDESIGN_LABEL=\"$2_fx2_v1\"" -DIMAGER=0x1750860UL -DCTRL_DRVPARAM=0x6acU -DREC=0x170U \
      readcheck.c "$SEN" -o "$H/libJit_fx2_$1$L.so"
  done
  for L in 16 17; do "${CC[@]}" -DLEVEL=$L "-DWORDS_H=\"expected_words_$3_fx2_v1.h\"" readcheck.c "$SEN" -o "$H/libJit_fx2_$1$L.so"; done
  for L in 19 20; do "${CC[@]}" -DLEVEL=$L "-DMP_H=\"expected_mp_$4_fx2_v1.h\"" -DAVCAM_PHYS=0x401000000UL readcheck.c -o "$H/libJit_fx2_$1$L.so"; done
done
cd "$H"
# Pull request 19 of the public repo (merged 2026-11-29): HEVC at 25p on PAL (../hevc25p.md). rdhevc.c / s25hevc.c include fx2read.c (built
# with FX2READ_NO_CTOR) and change one instruction of appFw.so's code; -DHS_MODE=1 applies, 0 puts back. They rebuild byte for byte (2026-11-29).
"${CC[@]}" -DDUMP=0 -DHS_MODE=1 rdhevc.c "$SEN" -o "$H/libJit_fx2_rdD.so"
"${CC[@]}" -DDUMP=0 -DHS_MODE=0 rdhevc.c "$SEN" -o "$H/libJit_fx2_rdE.so"
"${CC[@]}" -DDUMP=0 -DHS_MODE=1 s25hevc.c "$SEN" -o "$H/libJit_fx2_s25D.so"
"${CC[@]}" -DDUMP=0 -DHS_MODE=0 s25hevc.c "$SEN" -o "$H/libJit_fx2_s25E.so"
for N in L13 L14 L5 L6 B5 B6 H5 H6 Q5 Q6 P5 P6 K5 K6 J5 J6 K16 K17 L16 L17 F16 F17 L19 L20 N19 K19 K20 M19 I19 I20 G19 G20 S16 S17 A16 A17 Y16 Y17 \
         V5 V6 V16 V17 V19 V20 X5 X6 X16 X17 X19 X20 Z5 Z6 Z16 Z17 Z19 Z20 T5 T6 T16 T17 T19 T20 D5 D6 D16 D17 D19 D20 rdD rdE s25D s25E; do
  echo "$(sha256sum libJit_fx2_$N.so | cut -d' ' -f1) $(stat -c %s libJit_fx2_$N.so) $N"
done
