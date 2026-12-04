#!/bin/bash
# Build CT6 levels 36 (check), 37 (apply) and 38 (put back) for a menu design of the A7C II menu branch from the UNCHANGED helper/readcheck.c
# with -DPB_H (2026-11-29; FX2 1.01: dsqmenu_fx2_v1, modding/FX2_PORT_DSQMENU.md). Run gen_pb_pp.py first.
# usage: build_pp.sh [design] [prefix]     default dsqmenu_fx2_v1 -> ../helper_fx2/libJit_fx2_U36.so, U37.so, U38.so (step letter U)
# Flags are those of helper/rebuild.sh and helper_fx2/build_fx2_write.sh; levels 36 to 38 call nothing outside themselves (no libsencore).
set -e
H="$(cd "$(dirname "$0")" && pwd)"
D="${1:-dsqmenu_fx2_v1}"
OUT="${2:-$H/../helper_fx2/libJit_fx2_U}"
cd "$H/../helper"
CC=(../../../work/venv_zig/Scripts/python.exe -m ziglang cc -target aarch64-linux-gnu -std=gnu11 -O1 -Wall -Wextra -Werror -fPIC -shared -nostdlib -ffreestanding
    -fno-stack-protector -fno-builtin -fno-asynchronous-unwind-tables -Wl,-soname,libJit.so -Wl,--no-undefined -Wl,-z,now -g0 -s -Wl,-z,max-page-size=4096)
for L in 36 37 38; do
  "${CC[@]}" -DLEVEL=$L "-DPB_H=\"../helper_pp/expected_pb_$D.h\"" readcheck.c -o "$OUT$L.so"
  echo "$(sha256sum "$OUT$L.so" | cut -d' ' -f1) $(stat -c %s "$OUT$L.so") level $L $D"
done
