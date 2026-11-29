/*
 * fx2hook: the start-up hook of the FX2 1.01 loader. The camera's dynamic loader (glibc 2.25) reads /etc/ld.so.preload for every program it
 * starts and loads the libraries named there; this is the one named there. Its constructor runs in each such program, before the program's
 * own code.
 *
 * What the camera does at power-on decides what this can do (modding/FX2_SDBOOT.md):
 *   - The camera application (im.elf) is NOT started at power-on. It is part of the memory image the firmware ships (nflasha5) and is put back
 *     as it was; after a switch-off with the battery in it is kept in memory. So this library is never loaded into it, and nothing here tries.
 *   - Small helper programs ARE started after every power-on (the Bluetooth start script and its tools, among others). This library is loaded
 *     into each of them. The first one after a power-on starts the loader's helper once, as a process of its own; all others return at once.
 *
 * Both kinds of power-on must start one helper and no more:
 *   - Warm power-on (power switch off and on, battery in): the coprocessor steps go back to stock while /tmp_wbshd and the encoder step stay
 *     in memory, and /sys/kernel/debug/suspend_stats increments ("success: 1", "success: 2", ...). One program creates /tmp_wbshd/fx2boot.g<n>
 *     with O_EXCL and starts the helper; every other sees it exists and returns.
 *   - Cold power-on (battery out and in): /tmp_wbshd starts empty and suspend_stats reads 0 (or is absent in a private mount namespace). Inside
 *     the first 60 seconds of /proc/uptime only, one program creates /tmp_wbshd/fx2boot.cold with O_EXCL and starts the helper; fx2boot.sh
 *     cleans fx2boot.g* only, so fx2boot.cold stays on the RAM disk for the life of the battery session (including later warm boots, preventing
 *     processes in namespaces without suspend_stats from claiming a second run) and is wiped automatically when the battery is pulled. Past
 *     60 seconds of uptime a cold claim is refused (fail-closed).
 *
 * The second child belongs to nobody. It closes every descriptor it inherited, makes its own session, checks that the installed files are
 * exactly this build's (size and SHA-256 of each, from the list compiled in) and that /etc/fx2boot/off is absent, and only then runs the
 * helper script with the camera's own shell. Anything not as expected: one line in /tmp_wbshd/fx2boot.log and it ends. It writes no flash.
 *
 * No library is used and nothing is imported (build_fx2boot.py checks).
 *
 * WARNING: a damaged or truncated copy of this file kills every program the camera starts. It is NOT ignored: the dynamic loader reads
 * /etc/ld.so.preload before any check of ours. The installer therefore never writes it in place - it writes a second name, reads it
 * back, checks its SHA-256, and only then renames it into position.
 */
#include "fx2boot_sys.h"
#include "fx2boot_manifest.h"            /* FX2BOOT_BUILD, struct fx2boot_file, fx2boot_files[] (build_fx2boot.py) */

#ifndef HOOK_DIR
#define HOOK_DIR "/etc/fx2boot"
#endif
#ifndef RUN_DIR
#define RUN_DIR "/tmp_wbshd"
#endif
#ifndef STATS_PATH
#define STATS_PATH "/sys/kernel/debug/suspend_stats"
#endif
#ifndef UPTIME_PATH
#define UPTIME_PATH "/proc/uptime"
#endif
#define COLD_MARK RUN_DIR "/fx2boot.cold"
#define COLD_WINDOW_MS 60000UL           /* 60 s from cold boot; past this window a cold claim does nothing */
#define LOG RUN_DIR "/fx2boot.log"
#define SHELL "/bin/busybox"
#define MAX_FILE (256 * 1024)

static void say(const char *a, const char *b)
{
    i64 fd = sys_open(LOG, O_WRONLY | O_CREAT | O_APPEND, 0600);
    if (fd < 0) return;
    sys_write(fd, "hook: ", 6);
    sys_write(fd, a, slen(a));
    sys_write(fd, b, slen(b));
    sys_write(fd, "\n", 1);
    sys_close(fd);
}

/* The number after "success: " at the start of suspend_stats; 0 on a cold boot or when the file is not there. */
static u64 power_on_number(void)
{
    static const char want[] = "success: ";
    char b[32];
    u64 v = 0, k = sizeof want - 1;
    i64 fd = sys_open(STATS_PATH, O_RDONLY, 0);
    if (fd < 0) return 0;
    i64 n = sys_read(fd, b, sizeof b);
    sys_close(fd);
    if (n < (i64)k + 1) return 0;
    for (u64 i = 0; i < k; i++) if (b[i] != want[i]) return 0;
    if (b[k] < '0' || b[k] > '9') return 0;
    for (; k < (u64)n && b[k] >= '0' && b[k] <= '9'; k++) {
        if (v > 100000000UL) return 0;
        v = v * 10 + (u64)(b[k] - '0');
    }
    return v;
}

/* Milliseconds since boot from /proc/uptime ("0.87 ..."), or 0 when unreadable. Milliseconds because the first program of a cold boot can
 * run before 1.00 s, where whole seconds would truncate to 0. */
static u64 uptime_ms(void)
{
    char b[48];
    u64 whole = 0, frac = 0;
    int digits = 0;
    i64 fd = sys_open(UPTIME_PATH, O_RDONLY, 0);
    if (fd < 0) return 0;
    i64 n = sys_read(fd, b, sizeof b);
    sys_close(fd);
    if (n < 1) return 0;
    i64 i = 0;
    for (; i < n && b[i] >= '0' && b[i] <= '9'; i++) {
        if (whole > 100000000UL) return 0;
        whole = whole * 10 + (u64)(b[i] - '0');
        digits++;
    }
    if (digits && i < n && b[i] == '.') {
        u64 mul = 100;
        for (i++; i < n && b[i] >= '0' && b[i] <= '9' && mul; i++) {
            frac += (u64)(b[i] - '0') * mul;
            mul /= 10;
        }
    }
    if (!digits) return 0;
    u64 ms = whole * 1000UL + frac;
    return ms ? ms : 1UL;                /* "0.00" is still a readable early boot, distinct from 0 = unreadable */
}

/* 1 when this process claims the current power-on; `tag` (at least 24 bytes) receives "0" for a cold boot or the suspend count for a warm one.
 * Pure O_EXCL file creation - no clock subtraction and no comparison between two clocks. */
static int claim_boot(char *tag)
{
    char name[64];
    u64 n = power_on_number();
    if (n > 0) {
        utoa(n, tag);
        if (!join(name, sizeof name, RUN_DIR "/fx2boot.g", tag)) return 0;
        i64 fd = sys_open(name, O_WRONLY | O_CREAT | O_EXCL, 0600);
        if (fd < 0) return 0;
        sys_close(fd);
        return 1;
    }
    if (sys_exists(COLD_MARK)) return 0;
    u64 up = uptime_ms();
    if (!up || up > COLD_WINDOW_MS) return 0;
    i64 fd = sys_open(COLD_MARK, O_WRONLY | O_CREAT | O_EXCL, 0600);
    if (fd < 0) return 0;
    char ms[24];
    utoa(up, ms);
    sys_write(fd, ms, slen(ms));
    sys_close(fd);
    tag[0] = '0';
    tag[1] = 0;
    return 1;
}

static int installed_as_built(void)
{
    char path[160];
    u8 got[32];
    for (u64 i = 0; i < sizeof fx2boot_files / sizeof fx2boot_files[0]; i++) {
        const struct fx2boot_file *f = &fx2boot_files[i];
        if (!join(path, sizeof path, HOOK_DIR "/", f->name)) return 0;
        if (sha_file(path, MAX_FILE, got) != (i64)f->size || !same(got, f->sha256, 32)) { say("not this build's file, nothing started: ", f->name); return 0; }
    }
    return 1;
}

static void helper(const char *number) __attribute__((noreturn));
static void helper(const char *number)
{
    for (int fd = 0; fd < 1024; fd++) sys_close(fd);                 /* nothing of the program that started us stays open (its pipes above all) */
    if (sys_open("/dev/null", O_RDWR, 0) == 0) { sc(NR_dup3, 0, 1, 0, 0, 0, 0); sc(NR_dup3, 0, 2, 0, 0, 0, 0); }
    sc(NR_setsid, 0, 0, 0, 0, 0, 0);
    if (sys_exists(HOOK_DIR "/off")) say("switched off by " HOOK_DIR "/off; nothing started, power-on ", number);
    else if (installed_as_built()) {
        const char *argv[] = { "busybox", "sh", HOOK_DIR "/fx2boot.sh", HOOK_DIR, number, FX2BOOT_BUILD, 0 };    /* the applet is named, not implied by argv[0] */
        const char *envp[] = { "PATH=/sbin:/bin:/usr/sbin:/usr/bin", "HOME=/", 0 };
        sc(NR_execve, (i64)SHELL, (i64)argv, (i64)envp, 0, 0, 0);
        say("the shell could not be started; power-on ", number);
    }
    sc(NR_exit_group, 0, 0, 0, 0, 0, 0);
    for (;;) { }
}

#ifndef FX2HOOK_TEST_NO_CTOR
__attribute__((constructor)) static void fx2hook(void)
{
    char tag[24];
    if (!claim_boot(tag)) return;
    i64 pid = sc(NR_clone, SIGCHLD, 0, 0, 0, 0, 0);
    if (pid == 0) {
        if (sc(NR_clone, SIGCHLD, 0, 0, 0, 0, 0) == 0) helper(tag);
        sc(NR_exit_group, 0, 0, 0, 0, 0, 0);
    }
    if (pid > 0) sc(NR_wait4, pid, 0, 0, 0, 0, 0);
}
#endif
