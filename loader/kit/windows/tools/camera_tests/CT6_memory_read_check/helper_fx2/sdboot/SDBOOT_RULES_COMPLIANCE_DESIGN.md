# sdboot loader rewrite — compliance with ArcaneLantern/CLAUDE.md rules

Design proposal, 2026-12-01. Target branch: `sdboot-loader`.

Current `fx2hook.c` (HEAD, not the bricked 67eb240) already uses `/sys/kernel/debug/suspend_stats` for its power-on gate, so the CLOCK_MONOTONIC underflow is gone from source. What's still missing: owner-side recovery (Rules A + B), self-removal, and persistent counters. Also need to make sure every write stays inside the two allowed lanes (`/tmp_wbshd/` for RAM, `/etc/fx2boot/` for the counters and the hook's own files).

## What changes

### 1. Hook (`fx2hook.c`) — gate becomes three-way

Current gate: `if (power_on_number() == 0) return;` — a cold boot does nothing. Everything else races on `g<n>`.

New gate, per program:
- **cold boot (n == 0)**: race on `/tmp_wbshd/fx2boot.g0`. The winner forks a minimal cold-boot helper that applies Rule A (see §3). Every other program returns immediately.
- **suspend-resumed boot (n >= 1)**: existing race on `g<n>`. Winner forks the step helper (as today) but the helper now also does the Rule B counter dance.
- Both paths go through the same double-fork + close-all-fds + setsid machinery so the cold-boot helper has no inherited descriptors either.

The hook adds no new flash writes. All state lives in files the helper manages.

### 2. Counters — on flash (`/etc/fx2boot/`)

Two single-line files, one decimal digit each:

- `coldboot_nosd` — count of consecutive cold-boots with no SD card. Rule A trip at `2`.
- `attempt` — count of uncleared helper attempts (any plan, suspend-resume path only). Rule B trip at `2`.

Both files are missing when the count is 0; absence = 0. One increment = `rm -f && echo N > .tmp && mv .tmp final` to stay atomic enough that no reader ever sees a half-written line.

### 3. Cold-boot helper — new (`fx2boot_coldboot.sh`)

Invoked by the hook only on cold boots. Steps:

1. Check SD card presence (same `/dev/mmcb1` / `/dev/mmcb` test the main helper already uses).
2. **If card present**: `rm -f /etc/fx2boot/coldboot_nosd`. Log once, exit.
3. **If card absent**: read `coldboot_nosd`.
   - `0` or missing → write `1`. Log. Exit. (The kit still loads next time; this is the "first no-card boot" the rules describe.)
   - `1` → self-remove (§5). Log that two in a row triggered it.
   - anything else → treat as corrupt, reset to `1` and log.

No step libraries run on the cold-boot path, ever. The script is < 30 lines, no dependencies.

### 4. Main helper (`fx2boot.sh`) — add Rule B

Before any step runs (right after the busy mark, before the firmware check), the helper does:

1. Read `attempt`. If `>= 2`, log "two attempts in a row did not clear: removing the loader", self-remove (§5), exit.
2. Increment `attempt` (write `old+1`).
3. **After all steps have finished successfully**, the helper spawns a tiny background watchdog and exits as today. The watchdog:
   - Polls `pidof im.elf` once per 10s. Needs to see the same PID stay alive for 60 contiguous seconds.
   - On success: `rm -f /etc/fx2boot/attempt`.
   - On failure (im.elf dies, PID changes, or 5 min elapsed): just exit. The next boot will then see the uncleared `attempt`.
   - Backgrounded with `nohup` and `setsid` so the helper's exit doesn't kill it.

If the camera restarts before the watchdog clears the counter, that counts as one "uncleared attempt". Two of those back-to-back = Rule B trip.

SD-card-off path (line 117 today): no counter touched. The rules say "no step is run, nothing changes" — attempt counter stays as-is.

### 5. Self-remove — new shell function in both helpers

```sh
self_remove() {
    say "SELF-REMOVE: unlinking /etc/ld.so.preload"
    rm -f /etc/ld.so.preload || say "SELF-REMOVE: unlink failed, continuing"
    sync 2>/dev/null
    # from here on the next cold boot runs stock. Cleanup is not required for safety.
    say "SELF-REMOVE: removing /etc/fx2boot/ files"
    for f in /etc/fx2boot/*; do
        case "$f" in
            /etc/fx2boot/\*) ;;  # no match; the glob stays literal
            *) rm -f "$f" ;;
        esac
    done
    rmdir /etc/fx2boot 2>/dev/null
    say "SELF-REMOVE: done; next cold boot is stock"
}
```

Order is critical: `/etc/ld.so.preload` goes first with a single `rm -f` (one unlink syscall, atomic). Everything after is housekeeping; if power drops mid-way, the hook is already gone from the boot chain.

### 6. What the hook could write, and what it will NOT write

| Write | Allowed by rules | We do it? |
|---|---|---|
| `/tmp_wbshd/fx2boot.*` (RAM) | yes (loader's own files) | yes, unchanged |
| `/etc/fx2boot/coldboot_nosd` | yes (counter on own flash partition) | yes, new |
| `/etc/fx2boot/attempt` | yes (counter on own flash partition) | yes, new |
| `/etc/ld.so.preload` unlink | yes (removal) | yes, on self-remove |
| `/etc/fx2boot/*` unlink | yes (removal) | yes, on self-remove |
| Any other flash write | NO | never |

All other paths — `/dev/nflasha*`, `/dev/mmcb*` as a block device for writes, `/etc/anything-else`, `/setting/*`, `Backup.bin`, kernel/firmware writers, mount/unmount — are untouched by both helpers and the hook.

### 7. Emulation

Every change is covered by `emu/emu_fx2boot.py` extensions:
- cold-boot path, SD absent, counter 0 → counter becomes 1, no changes to flash hook, loader stays.
- cold-boot path, SD absent, counter 1 → self-remove runs, `/etc/ld.so.preload` goes missing, `/etc/fx2boot/` goes empty.
- cold-boot path, SD present → counter is cleared if set.
- suspend-resume path, SD present, plan runs, im.elf stays 60s → `attempt` is cleared.
- suspend-resume path, plan runs, im.elf dies at 30s → `attempt` stays at 1; next boot counter sees 1 (safe); boot after that if same pattern → removes.
- suspend-resume path, `attempt` already at 2 at start → self-remove, no steps.

Running `pins_for_runner.py --check` must still pass after all source edits.

### 8. What this does NOT change

- The CLOCK_MONOTONIC underflow — already gone in HEAD source.
- The `power_on_number()` logic — unchanged.
- The step libraries (`libJit_fx2_*.so`) — unchanged.
- The kit's USB install/uninstall path — unchanged.
- The commit `67eb240` binary that's on the bricked camera — still broken; this is only about future installs.

### 9. Open question

The rules say: "A switch-off and switch-on with the battery in is a suspend and resume on these bodies and may not count." If a user does the "battery out, card out, power on" gesture twice but between them does a quick battery-in cycle, does that reset? Reading of the rule says yes — the second boot is still a cold boot, still no SD, so still eligible. The counter doesn't care about the sequence in between, only the unbroken run of no-card cold boots.

The watchdog's 60s uptime check also assumes the camera app (im.elf) is the only indicator. If a power user runs the camera primarily over tethered capture without opening im.elf, the watchdog never clears `attempt`. The rules don't address this; the safe outcome is self-removal, which is arguably correct.

## Ready to implement?

The change spans:
- `fx2hook.c` (+~40 lines: cold-boot helper fork path)
- `fx2boot.sh` (+~30 lines: Rule B check, attempt counter, watchdog spawn)
- `fx2boot_coldboot.sh` (new, ~30 lines)
- `fx2boot_sys.h` (no change — already has unlink, open, rename, mkdir)
- `build_fx2boot.py` (needs to include the new sh file in the manifest hash)
- `emu/emu_fx2boot.py` (+~100 lines: scenario tests above)

Nothing goes on the camera until the emulator passes all scenarios. **Do NOT install until `pins_for_runner.py --check` passes AND every scenario in §7 is green in emulation.**
