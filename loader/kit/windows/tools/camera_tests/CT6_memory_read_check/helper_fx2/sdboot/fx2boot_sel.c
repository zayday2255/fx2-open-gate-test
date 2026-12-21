/* fx2boot_sel.c: the start-up loader's selector X26 (FX2 1.01). READ-ONLY. (2026-12-07, LOCAL draft; FX2_Report/emu/og69)
 *
 * Loaded into `busybox true` by fx2boot.sh, OUTSIDE the camera application, like the loader's X18..X25. It reads ONE word of the camera
 * application (im.elf): Sony's De-Squeeze Display setting (0x7ef) as the model keeps it, so a Sony menu item picks the loader's plan at
 * power-on. Sony's own getter 0x1ee31dc reads it through the accessor 0x2bf4768: appFw.so + 0x8645430 + 0x23158 = appFw.so + 0x8668588
 * (.bss). Values (the menu rows 3169 / 3170 / 3171, +0x60): 0 Off, 1 1.3x, 2 2.0x.
 *
 * Before it trusts the word it compares the getter's whole code (56 bytes) and the accessor's (20 bytes) in im.elf's memory with
 * appFw.so 1.01 (fx2boot_sel.h, generated from the file). Any difference, a missing or second im.elf, an unreadable word, or a value
 * other than 0, 1 or 2 gives "SELECT none".
 *
 * It writes ONE file, the kit's result file, created new (O_EXCL; if one is there it does nothing). It writes nothing else anywhere:
 * no write to any process, no mapping call, no ioctl, no coprocessor transfer, no library call (no imports at all).
 * Output: "verdict: SELECT <0|1|2|none>" and a line "SELECT <...>", then the kit's "== done" line. */
typedef unsigned char u8;
typedef unsigned int u32;
typedef unsigned long u64;
typedef long i64;

#include "fx2boot_sel.h"                   /* SEL_GETTER, SEL_ACC, SEL_WORD, sel_getter[], sel_acc[] (gen_sel_h.py) */

#define RESULT_PATH "/tmp_wbshd/readcheck_result.txt"
#define APP_COMM "im.elf"
#define APP_LIB "appFw.so"

#define NR_openat 56
#define NR_close 57
#define NR_getdents64 61
#define NR_read 63
#define NR_write 64
#define NR_pread64 67
#define AT_FDCWD (-100)
#define F_RDONLY 0
#define F_DIR (0 | 0x4000)                 /* O_RDONLY | O_DIRECTORY (arm64 value) */
#define F_NEW (1 | 0x40 | 0x80)            /* O_WRONLY | O_CREAT | O_EXCL */

static i64 sc(i64 n, i64 a, i64 b, i64 c, i64 d)
{
    register i64 x8 __asm__("x8") = n;
    register i64 x0 __asm__("x0") = a;
    register i64 x1 __asm__("x1") = b;
    register i64 x2 __asm__("x2") = c;
    register i64 x3 __asm__("x3") = d;
    __asm__ volatile("svc #0" : "+r"(x0) : "r"(x8), "r"(x1), "r"(x2), "r"(x3) : "memory", "cc");
    return x0;
}
static i64 sys_open(const char *p, int flags, int mode) { return sc(NR_openat, AT_FDCWD, (i64)p, flags, mode); }
static i64 sys_read(int fd, void *b, u64 n) { return sc(NR_read, fd, (i64)b, (i64)n, 0); }
static i64 sys_close(int fd) { return sc(NR_close, fd, 0, 0, 0); }

/* ---- output: the result file only */
static int out_fd = -1;
static u64 out_total;
static void put(const char *s, u64 n)
{
    while (out_fd >= 0 && n) {
        i64 w = sc(NR_write, out_fd, (i64)s, (i64)n, 0);
        if (w <= 0) { out_fd = -1; return; }
        s += w; n -= (u64)w; out_total += (u64)w;
    }
}
static void puts_(const char *s) { u64 n = 0; while (s[n]) n++; put(s, n); }
static void putnum(i64 v)
{
    char t[24]; int i = 23; int neg = v < 0; u64 u = neg ? (u64)(-v) : (u64)v;
    t[i] = 0;
    do { t[--i] = (char)('0' + u % 10); u /= 10; } while (u);
    if (neg) t[--i] = '-';
    puts_(t + i);
}
static void putx(u64 v)
{
    static const char d[] = "0123456789abcdef";
    char t[19]; int i = 18; t[i] = 0;
    do { t[--i] = d[v & 15]; v >>= 4; } while (v);
    t[--i] = 'x'; t[--i] = '0';
    puts_(t + i);
}

/* ---- the camera application: exactly one process named APP_COMM */
static char app_maps[48], app_mem[48];
static i64 app_pid;

static void app_path(char *dst, const char *pid, const char *tail)
{
    static const char head[] = "/proc/";
    u64 k = 0;
    for (u64 i = 0; head[i]; i++) dst[k++] = head[i];
    for (u64 i = 0; pid[i] && i < 11; i++) dst[k++] = pid[i];
    for (u64 i = 0; tail[i]; i++) dst[k++] = tail[i];
    dst[k] = 0;
}

/* 1 when exactly one process is named APP_COMM (app_pid, app_maps, app_mem set); 0 when none; -1 when more than one */
static int app_find(void)
{
    static u8 d[4096];
    static char one[16];
    static const char want[] = APP_COMM;
    char p[48], c[24];
    int count = 0;
    i64 fd = sys_open("/proc", F_DIR, 0), n;
    if (fd < 0) return 0;
    while ((n = sc(NR_getdents64, fd, (i64)d, sizeof d, 0)) > 0)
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
    app_pid = 0;
    for (u64 k = 0; one[k]; k++) app_pid = app_pid * 10 + (one[k] - '0');
    app_path(app_maps, one, "/maps");
    app_path(app_mem, one, "/mem");
    return 1;
}

/* ---- /proc/<pid>/maps: the line of APP_LIB with file offset 0 gives its load base (its first segment has virtual address 0) */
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
static int lib_line(const char *s, u64 n, u64 *lo, u64 *hi)
{
    static const char want[] = "/" APP_LIB;
    u64 w = sizeof want - 1, a, b, off;
    const char *p = s;
    if (n < w) return 0;
    for (u64 k = 0; k < w; k++) if (s[n - w + k] != want[k]) return 0;
    if (!hexval(&p, &a) || *p++ != '-' || !hexval(&p, &b) || *p++ != ' ') return 0;
    if (p[0] != 'r') return 0;                                   /* readable */
    p += 4;
    if (*p++ != ' ' || !hexval(&p, &off) || off != 0 || b <= a) return 0;
    *lo = a; *hi = b;
    return 1;
}
static int find_lib(u64 *lo, u64 *hi)
{
    static u8 buf[4096];
    static char line[512];
    u64 n = 0; int found = 0, over = 0;
    i64 fd = sys_open(app_maps, F_RDONLY, 0);
    if (fd < 0) return 0;
    for (;;) {
        i64 r = sys_read((int)fd, buf, sizeof buf);
        if (r <= 0) break;
        for (i64 i = 0; i < r; i++) {
            char ch = (char)buf[i];
            if (ch != '\n') { if (n + 1 < sizeof line) line[n++] = ch; else over = 1; continue; }
            line[n] = 0;
            if (!over && !found && lib_line(line, n, lo, hi)) found = 1;
            n = 0; over = 0;
        }
    }
    sys_close((int)fd);
    return found;
}

static int same(int pm, u64 at, const u8 *want, u32 len, const char *what)
{
    u8 got[64];
    int ok = len <= sizeof got && sc(NR_pread64, pm, (i64)got, (i64)len, (i64)at) == (i64)len;
    for (u32 k = 0; ok && k < len; k++) if (got[k] != want[k]) ok = 0;
    puts_("code check: "); puts_(what); puts_(" at "); putx(at); puts_(ok ? " SAME as appFw.so 1.01\n" : " DIFFERS (or unreadable)\n");
    return ok;
}

static void level(void)
{
    u64 lo = 0, hi = 0;
    i64 sel = -1;
    puts_("== level 26: the loader's selector, read-only: Sony's De-Squeeze Display (setting 0x7ef) in the camera application\n");
    int f = app_find();
    if (f != 1) { puts_(f ? "!! more than one process is named " APP_COMM "\n" : "!! no process is named " APP_COMM "\n"); goto end; }
    puts_("camera application: process "); putnum(app_pid); puts_("\n");
    if (!find_lib(&lo, &hi)) { puts_("!! " APP_LIB " (offset 0, readable) is not in its list of mappings\n"); goto end; }
    puts_(APP_LIB " at "); putx(lo); puts_("-"); putx(hi); puts_("\n");
    if (hi - lo <= SEL_ACC + sizeof sel_acc) { puts_("!! that mapping is too small for appFw.so 1.01\n"); goto end; }
    i64 pm = sys_open(app_mem, F_RDONLY, 0);
    if (pm < 0) { puts_("!! its memory file could not be opened "); putnum(pm); puts_("\n"); goto end; }
    int ok = same((int)pm, lo + SEL_GETTER, sel_getter, sizeof sel_getter, "Sony's De-Squeeze getter")
           & same((int)pm, lo + SEL_ACC, sel_acc, sizeof sel_acc, "its accessor");
    if (ok) {
        u32 v = 0;
        if (sc(NR_pread64, pm, (i64)&v, 4, (i64)(lo + SEL_WORD)) != 4) puts_("!! the De-Squeeze word could not be read\n");
        else {
            puts_("De-Squeeze word at "); putx(lo + SEL_WORD); puts_(" = "); putnum(v);
            puts_(v == 0 ? " (Off)\n" : v == 1 ? " (1.3x)\n" : v == 2 ? " (2.0x)\n" : " (not a value of Sony's menu)\n");
            if (v <= 2) sel = v;
        }
    }
    sys_close((int)pm);
end:
    puts_("verdict: SELECT "); if (sel < 0) puts_("none"); else putnum(sel); puts_("\n");
    puts_("SELECT "); if (sel < 0) puts_("none"); else putnum(sel); puts_("\n");
}

static void run(void)
{
    i64 fd = sys_open(RESULT_PATH, F_NEW, 0600);      /* O_EXCL: if a result is already there, do nothing at all */
    if (fd < 0) return;
    out_fd = (int)fd;
    puts_("readcheck 1 level 26\n");
    level();
    puts_("== done, bytes written before this line: "); putnum((i64)out_total); puts_("\n");
    sys_close(out_fd);
    out_fd = -1;
}

__attribute__((constructor)) static void sel_ctor(void) { run(); }
