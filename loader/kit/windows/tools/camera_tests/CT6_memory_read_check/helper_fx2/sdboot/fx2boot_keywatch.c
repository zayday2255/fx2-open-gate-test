/* fx2keywatch.c -- the loader's key watcher X31 (FX2 1.01). (2026-12-08, LOCAL draft; FX2_Report/emu/og69/keytrigger/DESIGN_KEYTRIGGER.md)
 *
 * The plan cardsel with trigger=keys applies nothing at power-on. This step waits for the user instead: hold C1 for 2 s = the open gate,
 * hold C2 for 2 s = the colour (ARRI LogC4 + AWG4, as SETTINGS.TXT's log/gamut say). It never applies anything itself: it ends with
 * "FIRE c1" or "FIRE c2" and the loader's shell runs the steps, the same steps and checks as a power-on plan. Toggle (2026-12-08, user:
 * "both keys"): the shell keeps which features are on and says so in the arm file; a hold of a key whose feature is on puts it back
 * (the shell runs the put-back steps); the badge says C1 GATE OFF / C2 LOOK OFF for those.
 * v3 (2026-12-10, FX2_Report/emu/og69/osd/native; user: "look like native sony ui", "when i press and hold can we do a loading
 * animation?"): the badge is a Sony-native chip (fx2boot_ui.h: the camera's Univers font, #dddddd on black with alpha) with a
 * loading ring that fills clockwise in the camera's orange over the 2 s hold (48 steps, redrawn as it fills); while it is up it is
 * checked every 1 ms (3 sentinel words a row, a full compare every 25 polls) and only the words a repaint changed are rewritten.
 * The watcher's rules, reads and outcome are unchanged.
 *
 * The key words: Sony's per-key "held" words in appFw.so's .bss, found by the button probe X30 on this camera (2026-12-08 ~23:35Z):
 * C1 at +0x86c0808, C2 at +0x86c0830, C3 at +0x86c0858 (0x28 apart), 0 -> 1 on press, 1 -> 0 on release. The mode: X28's system_mode
 * word +0x86523a0 (2 STILL, 3 MOVIE, 4/5 playback).
 *
 * Rules:
 *  - A hold counts at 2 s. A key held when the watch starts must be released first. A tap does nothing.
 *  - It fires only in STILL (sys 2): every proven apply is made in STILL, before the movie pipeline is built.
 *  - v5 (2026-12-11, user: "I use some of those buttons for changing my settings while shooting video"): outside STILL (MOVIE,
 *    playback) the keys belong to the camera: no ring, nothing armed, nothing fires later. A key still down when the camera comes
 *    back to STILL must be released first. (v4 armed a 2 s MOVIE hold and fired it at the next switch to STILL.)
 *  - One key per run: the shell runs the steps (on or off) and starts X31 again with the new state (the arm file).
 *  - It stops (STOP: ...) when a newer power-on's helper has started (its own mark /tmp_wbshd/fx2boot.g<run> is gone), when the camera
 *    application's memory cannot be read, or when the code checks (X28's 7, appFw.so 1.01) differ. Stopping applies nothing.
 * Reads: /tmp_wbshd/fx2boot_X31.arm ("arm <keys> on <keys>|- run <n>", written by the shell), /proc (im.elf), its maps, 0x54 bytes of key words and
 * 4 bytes of mode every 100 ms, the run mark every 1 s. Writes: a chip at the screen's top left (screen 40,40, 40 rows high, at most
 * 600 wide; aligned 8-byte stores of its own words only; only while a hold is under way in STILL) and, at the end, its own report
 * /tmp_wbshd/fx2boot_X31.txt (never the kit's result file). No setting, no flash, no write to any process.
 * System calls: openat, read, pread64, write, close, getdents64, mmap (/dev/mem, the two buffers), munmap, nanosleep, clock_gettime. */
typedef unsigned char u8;
typedef unsigned short u16;
typedef unsigned int u32;
typedef unsigned long u64;
typedef long i64;

#include "fx2boot_mode.h"                       /* SYS/EXP/GEN/SW/KEY _ACC _WORD _LEN, *_acc[], G_SYS, G_GEN, g_*_code[] (gen_mode_h.py) */

#define REPORT "/tmp_wbshd/fx2boot_X31.txt"
#define ARM_FILE "/tmp_wbshd/fx2boot_X31.arm"
#define MARK_HEAD "/tmp_wbshd/fx2boot.g"
#define KEYS_LO 0x86c0808UL                   /* C1's held word (X30 camera run 1); C2 +0x28, C3 +0x50 */
#define KEY_STRIDE 0x28UL
#define KEYS_LEN (2U * KEY_STRIDE + 4U)       /* 0x54: C1 .. C3 */
#define NKEYS 3                               /* C1, C2 and C3 (v4 2026-12-10: C3 = the RED look, FX2_Report/emu/red) */
#define FAST_NS 1000000ULL                    /* 1 ms while the chip is up (the camera repaints over it every ~130-310 ms) */
#define SLOW_NS 100000000ULL                  /* 100 ms otherwise */
#define KEY_EVERY_MS 100U
#define MARK_EVERY_MS 1000U
#define HOLD_MS 2000U
#define SHOW_MS 300U
#define SYS_STILL 2U
#define MAX_KW 120U
#define F_REPORT (1 | 0x40 | 0x200)           /* O_WRONLY | O_CREAT | O_TRUNC: its own report, made new each run */
#define APP_COMM "im.elf"
#define APP_LIB "appFw.so"
#define OSD_W 640U
#define OSD_H 480U
#define OSD_BYTES (OSD_W * OSD_H * 2U)
#define APP_VIEW 0x97000UL
#define SCREEN_X0 128U
#define CHIP_X 40U                            /* screen position, a multiple of 4 */
#define CHIP_Y 40U
#define CHIP_H 40U
#define RING_STEPS 48U                        /* the ring fills in 48 steps over the 2 s hold (~42 ms each) */

#define NR_openat 56
#define NR_close 57
#define NR_getdents64 61
#define NR_read 63
#define NR_write 64
#define NR_pread64 67
#define NR_nanosleep 101
#define NR_clock_gettime 113
#define NR_munmap 215
#define NR_mmap 222
#define AT_FDCWD (-100)
#define F_RDONLY 0
#define F_DIR (0 | 0x4000)
#define F_RDWR_SYNC (2 | 0x101000)
#define F_NEW (1 | 0x40 | 0x80)

static i64 sc(i64 n, i64 a, i64 b, i64 c, i64 d, i64 e, i64 f)
{
    register i64 x8 __asm__("x8") = n;
    register i64 x0 __asm__("x0") = a;
    register i64 x1 __asm__("x1") = b;
    register i64 x2 __asm__("x2") = c;
    register i64 x3 __asm__("x3") = d;
    register i64 x4 __asm__("x4") = e;
    register i64 x5 __asm__("x5") = f;
    __asm__ volatile("svc #0" : "+r"(x0) : "r"(x8), "r"(x1), "r"(x2), "r"(x3), "r"(x4), "r"(x5) : "memory", "cc");
    return x0;
}
static i64 sys_open(const char *p, int flags, int mode) { return sc(NR_openat, AT_FDCWD, (i64)p, flags, mode, 0, 0); }
static i64 sys_read(int fd, void *b, u64 n) { return sc(NR_read, fd, (i64)b, (i64)n, 0, 0, 0); }
static i64 sys_pread(int fd, void *b, u64 n, u64 at) { return sc(NR_pread64, fd, (i64)b, (i64)n, (i64)at, 0, 0); }
static i64 sys_close(int fd) { return sc(NR_close, fd, 0, 0, 0, 0, 0); }
static i64 sys_mmap_rw(int fd, u64 len, u64 off)
{
    i64 r = sc(NR_mmap, 0, (i64)len, 3, 1, fd, (i64)off);
    return (r < 0 && r > -4096) ? -1 : r;
}
static void sys_munmap(i64 p, u64 len) { sc(NR_munmap, p, (i64)len, 0, 0, 0, 0); }
struct ts_ { long long sec; long long nsec; };
static u64 now_ns(void)
{
    struct ts_ t;
    if (sc(NR_clock_gettime, 1, (i64)&t, 0, 0, 0, 0) < 0) return 0;
    return (u64)t.sec * 1000000000ULL + (u64)t.nsec;
}
static void sleep_ns(u64 ns)
{
    struct ts_ t; t.sec = (long long)(ns / 1000000000ULL); t.nsec = (long long)(ns % 1000000000ULL);
    sc(NR_nanosleep, (i64)&t, 0, 0, 0, 0, 0);
}

/* ---- output: kept in memory, written to the report at the end */
#define OBUF (16U * 1024U)
static char obuf[OBUF];
static u64 olen, ocap = OBUF - 1024;
static void put(const char *s, u64 n) { while (n && olen < ocap) { obuf[olen++] = *s++; n--; } }
static void puts_(const char *s) { u64 n = 0; while (s[n]) n++; put(s, n); }
static void putnum(u64 v)
{
    char t[24]; int i = 23; t[i] = 0;
    do { t[--i] = (char)('0' + v % 10); v /= 10; } while (v);
    puts_(t + i);
}
static void puthex(u64 v, int width)
{
    static const char d[] = "0123456789abcdef";
    char t[20]; int i = 19; t[i] = 0;
    do { t[--i] = d[v & 15]; v >>= 4; width--; } while (v || width > 0);
    puts_(t + i);
}
static void putx(u64 v) { puts_("0x"); puthex(v, 1); }
static u32 kw_lines;
static int kw(u64 t_ms)                       /* starts a "kw <ms> " line; 0 when the event log is full */
{
    if (kw_lines >= MAX_KW) return 0;
    kw_lines++;
    puts_("kw "); putnum(t_ms); puts_(" ");
    return 1;
}

/* ---- the chip (fx2boot_ui.h): text in the camera's font; while a key is held, a loading ring in front that fills over the 2 s */
#include "fx2boot_ui.h"
static void make_chip(const char *t, int ring, u32 step)
{
    u32 pad = 12U, rw = ring ? 30U : 0U, tw = ui_width(&UI_S, t);
    u32 w = (pad + rw + tw + pad + 3U) & ~3U;
    if (w > UI_MAX_W) w = UI_MAX_W;
    ui_panel(CHIP_X, CHIP_Y, w, CHIP_H, 0x9U);
    if (ring) ui_ring((float)(pad + 9U), 20.0f, 12.0f, 3.0f, (float)step / (float)RING_STEPS);
    ui_text(&UI_S, pad + rw, 5U, t, UI_TEXT);
}

/* ---- the camera application: one im.elf; its maps give appFw.so's base and the overlay views (as X28) */
static char app_maps[48], app_mem[48];
static void app_path(char *dst, const char *pid, const char *tail)
{
    static const char head[] = "/proc/";
    u64 k = 0;
    for (u64 i = 0; head[i]; i++) dst[k++] = head[i];
    for (u64 i = 0; pid[i] && i < 11; i++) dst[k++] = pid[i];
    for (u64 i = 0; tail[i]; i++) dst[k++] = tail[i];
    dst[k] = 0;
}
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
            unsigned short rl = *(const unsigned short *)(d + q + 16);
            if (!rl) break;
            q += rl;
        }
    sys_close((int)fd);
    if (count != 1) return count > 1 ? -1 : 0;
    app_path(app_maps, one, "/maps");
    app_path(app_mem, one, "/mem");
    return 1;
}
static int hexval(const char **s, u64 *v)
{
    u64 x = 0; int n = 0;
    for (;; (*s)++, n++) {
        char ch = **s;
        if (ch >= '0' && ch <= '9') x = x * 16 + (u64)(ch - '0');
        else if (ch >= 'a' && ch <= 'f') x = x * 16 + (u64)(ch - 'a' + 10);
        else break;
        if (n > 16) return 0;
    }
    *v = x;
    return n > 0;
}
static const u64 osd_phys[2] = { 0x438996000UL, 0x43a734000UL };
static int view_seen[2], lib_seen;
static u64 lib_lo, lib_hi;
/* the rw anonymous mappings, kept to check the window lies inside them (after lib_lo is known) */
#define MAX_RW 64
static u64 rw_a[MAX_RW], rw_b[MAX_RW];
static u32 rw_n;
static int ends_with(const char *s, u64 n, const char *t)
{
    u64 m = 0; while (t[m]) m++;
    if (n < m) return 0;
    for (u64 k = 0; k < m; k++) if (s[n - m + k] != t[k]) return 0;
    return 1;
}
static void maps_line(const char *s, u64 n)
{
    u64 a, b, off;
    const char *p = s;
    int mem = ends_with(s, n, " /dev/mem"), lib = ends_with(s, n, "/" APP_LIB);
    if (!hexval(&p, &a) || *p++ != '-' || !hexval(&p, &b) || *p++ != ' ' || b <= a) return;
    int r = p[0] == 'r', w = p[1] == 'w';
    p += 4;
    if (*p++ != ' ' || !hexval(&p, &off)) return;
    if (mem && r && w) for (int i = 0; i < 2; i++) if (off == osd_phys[i] && b - a == APP_VIEW) view_seen[i] = 1;
    if (lib && r && off == 0 && !lib_seen) { lib_seen = 1; lib_lo = a; lib_hi = b; }
    /* only the rw mappings in appFw.so's own span (its data and .bss follow its code in the maps; the camera has hundreds of others) */
    if (r && w && !mem && lib_seen && a >= lib_lo && a < lib_lo + 0xb000000UL && rw_n < MAX_RW) { rw_a[rw_n] = a; rw_b[rw_n] = b; rw_n++; }
}
static int read_app_maps(void)
{
    static u8 buf[4096];
    static char line[512];
    u64 n = 0; int over = 0;
    i64 fd = sys_open(app_maps, F_RDONLY, 0);
    if (fd < 0) return 0;
    for (;;) {
        i64 r = sys_read((int)fd, buf, sizeof buf);
        if (r <= 0) break;
        for (i64 i = 0; i < r; i++) {
            char ch = (char)buf[i];
            if (ch != '\n') { if (n + 1 < sizeof line) line[n++] = ch; else over = 1; continue; }
            if (!over) maps_line(line, n);
            n = 0; over = 0;
        }
    }
    sys_close((int)fd);
    return 1;
}
/* is [a, b) covered by the rw mappings (adjacent ones joined)? */
static int rw_covers(u64 a, u64 b)
{
    while (a < b) {
        int moved = 0;
        for (u32 i = 0; i < rw_n; i++) if (rw_a[i] <= a && a < rw_b[i]) { a = rw_b[i]; moved = 1; break; }
        if (!moved) return 0;
    }
    return 1;
}
static int same(int pm, u64 at, const u8 *want, u32 len, const char *what)
{
    u8 got[64];
    int ok = len <= sizeof got && sys_pread(pm, got, len, at) == (i64)len;
    for (u32 k = 0; ok && k < len; k++) if (got[k] != want[k]) ok = 0;
    puts_(ok ? "code check: " : "!! code check: "); puts_(what); puts_(" at "); putx(at); puts_(ok ? " SAME as appFw.so 1.01\n" : " DIFFERS (or unreadable)\n");
    return ok;
}

/* ---- the arm file and the run mark */
static int route, event; /* 1 shooting, 2 playback, 0 legacy */
static int armed[NKEYS], on[NKEYS];
static u64 run_no;
static char mark[48];
static int read_arm(void)
{
    char b[64];
    i64 fd = sys_open(ARM_FILE, F_RDONLY, 0), n;
    if (fd < 0) return 0;
    n = sys_read((int)fd, b, sizeof b - 1);
    sys_close((int)fd);
    if (n <= 0) return 0;
    b[n] = 0;
    /* "arm <keys> on <keys>|- run <n>\n": keys = 1..3 of '1' '2' '3', each once; the "on" keys must be armed */
    const char *p = b;
    static const char a[] = "arm ", o[] = " on ", r[] = " run ";
    for (int i = 0; a[i]; i++) if (*p++ != a[i]) return 0;
    int any = 0;
    while (*p >= '1' && *p <= '3') { int k = *p - '1'; if (armed[k]) return 0; armed[k] = 1; any = 1; p++; }
    if (!any) return 0;
    for (int i = 0; o[i]; i++) if (*p++ != o[i]) return 0;
    if (*p == '-') p++;
    else {
        any = 0;
        while (*p >= '1' && *p <= '3') { int k = *p - '1'; if (on[k] || !armed[k]) return 0; on[k] = 1; any = 1; p++; }
        if (!any) return 0;
    }
    for (int i = 0; r[i]; i++) if (*p++ != r[i]) return 0;
    u64 v = 0; int dg = 0;
    while (*p >= '0' && *p <= '9' && dg < 12) { v = v * 10 + (u64)(*p - '0'); p++; dg++; }
    if (*p == ' ' && (p[1] == 'S' || p[1] == 'P')) {
        route = p[1] == 'S' ? 1 : 2;
        p += 2;
    }
    if (!dg || (*p != '\n' && *p != 0)) return 0;
    run_no = v;
    u64 k = 0;
    for (u64 i = 0; MARK_HEAD[i]; i++) mark[k++] = MARK_HEAD[i];
    char t[24]; int i = 23; t[i] = 0;
    do { t[--i] = (char)('0' + v % 10); v /= 10; } while (v);
    for (; t[i]; i++) mark[k++] = t[i];
    mark[k] = 0;
    return 1;
}
static int mark_there(void)
{
    i64 fd = sys_open(mark, F_RDONLY, 0);
    if (fd < 0) return 0;
    sys_close((int)fd);
    return 1;
}

static const char *const LABEL[2][NKEYS] = { { "C1  Open Gate", "C2  ARRI Look", "C3  RED Look" },
                                              { "C1  Open Gate Off", "C2  ARRI Look Off", "C3  RED Look Off" } };
struct kst { int need_release; u64 since; int counted; };
static struct kst ks[NKEYS];
static const char *fire_why;
static int fire_key;                          /* 1 or 2 once fired */

static void level(void)
{
    puts_("== level 31: the key watcher: hold C1 (open gate) or C2 (colour) for 2 s in STILL\n");
    if (!read_arm()) { puts_("STOP: the arm file " ARM_FILE " is absent or not \"arm <keys> on <keys>|- run <n>\"\n"); return; }
    puts_("kw: armed"); for (int k = 0; k < NKEYS; k++) if (armed[k]) { puts_(" C"); putnum((u64)k + 1); puts_(on[k] ? " (on: a hold puts it back)" : ""); }
    puts_("; run "); putnum(run_no); puts_(" (mark "); puts_(mark); puts_(")\n");
    if (!mark_there()) { puts_("STOP: the run mark is gone: a newer power-on's helper has started\n"); return; }
    int f = app_find();
    if (f != 1) { puts_(f ? "STOP: more than one process is named " APP_COMM "\n" : "STOP: no process is named " APP_COMM "\n"); return; }
    if (!read_app_maps()) { puts_("STOP: the camera application's maps are not readable\n"); return; }
    if (!lib_seen) { puts_("STOP: " APP_LIB " is not in the camera application's maps\n"); return; }
    if (lib_hi - lib_lo <= SW_ACC + sizeof sw_acc) { puts_("STOP: the " APP_LIB " mapping is too small for 1.01\n"); return; }
    if ((route && (!rw_covers(lib_lo + EXP_WORD, lib_lo + EXP_WORD + 4) || !rw_covers(lib_lo + SW_WORD, lib_lo + SW_WORD + 4))) || !rw_covers(lib_lo + KEYS_LO, lib_lo + KEYS_LO + KEYS_LEN) || !rw_covers(lib_lo + SYS_WORD, lib_lo + SYS_WORD + 4)) {
        puts_("STOP: the key or mode words are not inside the camera application's rw memory\n"); return;
    }
    i64 pm = sys_open(app_mem, F_RDONLY, 0);
    if (pm < 0) { puts_("STOP: the camera application's memory file could not be opened\n"); return; }
    int ok = same((int)pm, lib_lo + SYS_ACC, sys_acc, sizeof sys_acc, "system_mode accessor")
           & same((int)pm, lib_lo + EXP_ACC, exp_acc, sizeof exp_acc, "exposure_mode accessor")
           & same((int)pm, lib_lo + GEN_ACC, gen_acc, sizeof gen_acc, "general_shooting_mode accessor")
           & same((int)pm, lib_lo + SW_ACC, sw_acc, sizeof sw_acc, "shoot_mode_switch_position accessor")
           & same((int)pm, lib_lo + KEY_ACC, key_acc, sizeof key_acc, "switch key accessor")
           & same((int)pm, lib_lo + G_SYS, g_sys_code, sizeof g_sys_code, "Sony's system_mode getter")
           & same((int)pm, lib_lo + G_GEN, g_gen_code, sizeof g_gen_code, "Sony's general_shooting_mode getter");
    if (!ok) { sys_close((int)pm); puts_("STOP: code differs from 1.01\n"); return; }

    /* the badge: only after the overlay guard (as X28/X30); without it the watcher still works, with no badge */
    i64 m[2] = { -1, -1 };
    if (view_seen[0] && view_seen[1]) {
        i64 mfd = sys_open("/dev/mem", F_RDWR_SYNC, 0);
        if (mfd >= 0) {
            m[0] = sys_mmap_rw((int)mfd, OSD_BYTES, osd_phys[0]);
            m[1] = m[0] == -1 ? -1 : sys_mmap_rw((int)mfd, OSD_BYTES, osd_phys[1]);
            sys_close((int)mfd);
            if (m[1] == -1) { if (m[0] != -1) sys_munmap(m[0], OSD_BYTES); m[0] = -1; }
        }
    }
    int osd_ok = m[0] != -1;
    puts_(osd_ok ? "kw: chip at screen 40,40 (rows 40..79; Sony-native, loading ring over the 2 s hold)\n" : "kw: no chip this boot (overlay guard)\n");

    u64 start = now_ns(), next_key = 0, next_mark = MARK_EVERY_MS, t_ms = 0, polls = 0, reads = 0, holds = 0, wipes = 0;
    int first = 1, odd_said = 0;
    u64 ignored = 0;
    u32 sys = 0, prev = 0, stable = 0, exp = 0, sw = 0;
    const char *shown = 0;
    int shown_ring = 0, full = 0;
    u32 shown_step = 0;
    u64 redraws = 0;
    for (;;) {
        t_ms = (now_ns() - start) / 1000000ULL;
        if (t_ms >= next_mark) {
            next_mark = t_ms + MARK_EVERY_MS;
            if (!mark_there()) { puts_("STOP: the run mark is gone: a newer power-on's helper has started\n"); break; }
        }
        if (t_ms >= next_key) {
            next_key = t_ms + KEY_EVERY_MS;
            u32 kv[KEYS_LEN / 4];
            if (sys_pread((int)pm, kv, KEYS_LEN, lib_lo + KEYS_LO) != (i64)KEYS_LEN || sys_pread((int)pm, &sys, 4, lib_lo + SYS_WORD) != 4) {
                if (kw(t_ms)) puts_("the camera application's memory could not be read\n");
                puts_("STOP: the camera application's memory could not be read (gone?)\n"); break;
            }
            reads++;
            if (route) {
                if (sys_pread((int)pm, &sw, 4, lib_lo + SW_WORD) != 4 ||
                    sys_pread((int)pm, &exp, 4, lib_lo + EXP_WORD) != 4) {
                    puts_("STOP: mode verification unavailable\n"); break;
                }
                if (sw == 2 || (exp >= 17 && exp <= 26) || exp == 28 || exp == 29) sys = 0;
                stable = sys == prev ? stable + 1 : 1;
                prev = sys;
                if (stable >= 3 && ((route == 1 && (sys == 4 || sys == 5)) ||
                                    (route == 2 && sys == SYS_STILL))) {
                    event = route;
                    break;
                }
                if (route == 2) sys = 0;
            }
            for (int k = 0; k < NKEYS; k++) {
                u32 v = kv[(u64)k * KEY_STRIDE / 4];
                if (v > 1 && !odd_said) { odd_said = 1; if (kw(t_ms)) { puts_("C"); putnum((u64)k + 1); puts_(" word holds "); putx(v); puts_(" (not 0 or 1): taken as not held\n"); } }
                int held = v == 1;
                if (first) { ks[k].need_release = held; if (held && armed[k] && kw(t_ms)) { puts_("C"); putnum((u64)k + 1); puts_(" is held at the start: it must be released first\n"); } }
                if (!held) {
                    if (ks[k].since && armed[k] && !ks[k].counted && kw(t_ms)) { puts_("C"); putnum((u64)k + 1); puts_(" up after "); putnum(t_ms - ks[k].since); puts_(" ms: too short, nothing\n"); }
                    ks[k].need_release = 0; ks[k].since = 0; ks[k].counted = 0; continue;
                }
                if (!armed[k]) continue;
                if (sys != SYS_STILL) {                       /* v5: outside STILL the key is the camera's; it must be let go before it counts */
                    if (!ks[k].need_release) { ignored++; if (kw(t_ms)) { puts_("C"); putnum((u64)k + 1); puts_(" pressed with sys "); putnum(sys); puts_(" (not STILL): ignored\n"); } }
                    ks[k].need_release = 1; ks[k].since = 0; ks[k].counted = 0; continue;
                }
                if (ks[k].need_release || ks[k].counted) continue;
                if (!ks[k].since) ks[k].since = t_ms ? t_ms : 1;
                if (t_ms - ks[k].since < HOLD_MS) continue;
                ks[k].counted = 1; holds++;
                fire_key = k + 1; fire_why = "held 2 s in STILL";
                break;
            }
            first = 0;
            if (fire_key) {
                if (osd_ok) { make_chip(LABEL[on[fire_key - 1]][fire_key - 1], 1, RING_STEPS); ui_refresh(m[0]); ui_refresh(m[1]); }   /* the ring closes */
                if (kw(t_ms)) { puts_("FIRE c"); putnum((u64)fire_key); puts_(" ("); puts_(fire_why); puts_(", sys "); putnum(sys); puts_(")\n"); }
                break;
            }
        }
        /* the chip due now; while a key is held, its ring shows how far the 2 s hold has come */
        const char *want = 0;
        int ring = 0;
        u32 step = 0;
        for (int k = 0; k < NKEYS; k++)
            if (armed[k] && ks[k].since && !ks[k].counted && t_ms - ks[k].since >= SHOW_MS) {
                u64 e = t_ms - ks[k].since;
                want = LABEL[on[k]][k]; ring = 1; step = e >= HOLD_MS ? RING_STEPS : (u32)(e * RING_STEPS / HOLD_MS);
            }
        if (osd_ok && want) {
            if (want != shown || ring != shown_ring || step != shown_step) {
                make_chip(want, ring, step); shown = want; shown_ring = ring; shown_step = step; full = 1; redraws++;
            }
            for (int b = 0; b < 2; b++)
                if (full || polls % UI_FULL_EVERY == 0 || !ui_intact(m[b])) { if (ui_refresh(m[b]) && !full) wipes++; }
            full = 0;
        } else shown = 0;
        polls++;
        sleep_ns(osd_ok && want ? FAST_NS : SLOW_NS);
    }
    sys_close((int)pm);
    if (osd_ok) { sys_munmap(m[0], OSD_BYTES); sys_munmap(m[1], OSD_BYTES); }
    ocap = OBUF - 128;
    puts_("kw summary: watched "); putnum(t_ms); puts_(" ms, "); putnum(polls); puts_(" polls, "); putnum(reads); puts_(" key reads, ");
    putnum(holds); puts_(" holds of 2 s, presses ignored outside STILL "); putnum(ignored); puts_(", chip redraws "); putnum(redraws); puts_(", camera repaints undone "); putnum(wipes); puts_("\n");
    if (event && mark_there()) {
        puts_(event == 1 ? "FIRE play\n" : "FIRE back\n");
        puts_("DONE: stable mode "); putnum(sys); puts_("\n");
    }
    if (fire_key) {
        puts_("FIRE c"); putnum((u64)fire_key); puts_("\n");
        puts_("DONE: C"); putnum((u64)fire_key); puts_(" "); puts_(fire_why); puts_(" after "); putnum(t_ms); puts_(" ms of watching\n");
    }
}

static void run(void)
{
    puts_("fx2read fx2keywatch_v5 X31 for ILME-FX2 1.01; reads the camera application's key and mode words; writes only its chip on the screen overlay\n");
    level();
    ocap = OBUF;
    puts_("== done\n");
    i64 fd = sys_open(REPORT, F_REPORT, 0600);
    if (fd < 0) return;
    for (u64 at = 0; at < olen; ) {
        i64 w = sc(NR_write, fd, (i64)(obuf + at), (i64)(olen - at), 0, 0, 0);
        if (w <= 0) break;
        at += (u64)w;
    }
    sys_close((int)fd);
}

__attribute__((constructor)) static void fx2keywatch_ctor(void) { run(); }
