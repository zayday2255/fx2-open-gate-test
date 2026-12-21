/* fx2keyprobe.c -- the loader's button probe X30 (FX2 1.01). (2026-12-08, LOCAL draft; FX2_Report/emu/og69/keyprobe)
 *
 * One question: which words of the camera application change when a button is pressed? (For a later loader that applies its plan
 * when you press a button you choose, instead of at power-on.) Sony's key driver (kmod/input.ko) hands each press to the camera
 * application as a message; its /proc/udm/input entry only looks codes up in its table, so the place to watch is the application.
 *
 * For 74 s it READS an 8 MiB window of appFw.so's .bss in im.elf (offsets 0x8400000..0x8c00000 from appFw.so's base; it holds the
 * STILL/MOVIE words X28 read, 0x86523a0..0x86da398) every 250 ms and logs each 32-bit word that changed: "kp <ms> <offset> <old> <new>".
 * A 176 x 26 badge at the screen's top left tells you what to do, phase by phase (PHASES below): WAIT, HOLD C1, WAIT, HOLD C2, ...
 * The first phase (8 s, "1 WAIT") learns the words that change by themselves; they are not logged after it. A word is logged at most
 * 8 times; after that it is only counted ("muted"). The X28 mode words are read too and logged on change ("mode ..." lines).
 * Before any read it checks the five accessors and two of Sony's getters against appFw.so 1.01 (fx2mode.h), as X28 does; any difference:
 * no word is read (the badge still shows the phases, with "X30" first).
 *
 * Guards for the badge (as X28): exactly one im.elf, whose maps hold an rw /dev/mem view of exactly 0x97000 bytes at EACH overlay
 * buffer; only the badge rectangle (rows 40..65, buffer columns 168..343) of the two buffers is ever written, aligned 8-byte stores.
 * No write to any process, no setting, no flash. The camera's next repaint removes the badge at the end.
 * System calls: openat, read, pread64, write, close, getdents64, mmap (/dev/mem, the two buffers), munmap, nanosleep, clock_gettime.
 * No imports. Output: the kit's result file (created new, O_EXCL, at the END; nothing is done if one is there at the start), at most
 * 240 KiB so the status step (W42, 256 KiB) can read it whole. "DONE: ..." when the words or the badge ran, else "NOTHING TO DO: ...".
 * Detail lines start "kp ", "mode ", "badge " or "!! " so W42 prints them from fx2boot_X30.txt. */
typedef unsigned char u8;
typedef unsigned short u16;
typedef unsigned int u32;
typedef unsigned long u64;
typedef long i64;

#include "fx2boot_mode.h"                     /* SYS/EXP/GEN/SW/KEY _ACC _WORD _LEN, *_acc[], G_SYS, G_GEN, g_*_code[] (gen_mode_h.py) */

#ifndef RESULT_PATH
#define RESULT_PATH "/tmp_wbshd/readcheck_result.txt"
#endif
#define APP_COMM "im.elf"
#define APP_LIB "appFw.so"
#define OSD_W 640U
#define OSD_H 480U
#define OSD_BYTES (OSD_W * OSD_H * 2U)
#define APP_VIEW 0x97000UL
#define SCREEN_X0 128U
#define BADGE_X 40U                           /* screen position; the buffer column is (x + 128) mod 640 = 168 */
#define BADGE_Y 40U
#define BADGE_W 176U                          /* a multiple of 4 pixels: whole 8-byte words; 14 characters at scale 2 */
#define BADGE_H 26U
#define BADGE_WORDS (BADGE_W / 4U)
#define BADGE_CHARS 14U
#define PERIOD_NS 10000000ULL
#define SCAN_EVERY 25                         /* the window every 25th poll: 250 ms */
#define MAX_POLLS 9000
#define WIN_LO 0x8400000UL                    /* appFw.so offsets; .bss is 0x645b7b0..0xa04a130 */
#ifndef WIN_LEN
#define WIN_LEN 0x800000UL                    /* the emulator builds a smaller window too (-DWIN_LEN=...) */
#endif
#define WIN_WORDS (WIN_LEN / 4U)
#define CHUNK 0x10000UL
#define CHUNKS (WIN_LEN / CHUNK)
#define LEARN_MS 8000U                        /* phase 1: the words that change by themselves */
#define NOISE 255U
#define PER_WORD 8U                           /* a word is logged at most 8 times */
#define MAX_EVENTS 5200U
#define MAX_MUTED_LIST 60U
#define C_BG 0x222fU
#define C_BORDER 0xd50fU
#define C_TEXT 0xffffU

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

/* the phases: the badge text and when each ends (ms from the start) */
struct phase { u32 end_ms; const char *text; };
static const struct phase PHASES[] = {
    {  8000, "1 WAIT" },
    { 14000, "2 HOLD C1" },
    { 20000, "3 WAIT" },
    { 26000, "4 HOLD C2" },
    { 32000, "5 WAIT" },
    { 38000, "6 HOLD C3" },
    { 44000, "7 WAIT" },
    { 50000, "8 MOVIE" },
    { 56000, "9 STILL" },
    { 62000, "10 PLAY" },
    { 68000, "11 PLAY" },
    { 74000, "12 DONE" },
};
#define NPHASES (sizeof PHASES / sizeof PHASES[0])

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

/* ---- output: kept in memory and written to the result file only at the end (run) */
#define OBUF (240U * 1024U)
static char obuf[OBUF];
static u64 olen, ocap = OBUF - 2048;                    /* the last 2 KiB are kept for the summary and the "== done" line */
static void put(const char *s, u64 n)
{
    while (n && olen < ocap) { obuf[olen++] = *s++; n--; }
}
static void puts_(const char *s) { u64 n = 0; while (s[n]) n++; put(s, n); }
static void putnum(u64 v)
{
    char t[24]; int i = 23; t[i] = 0;
    do { t[--i] = (char)('0' + v % 10); v /= 10; } while (v);
    puts_(t + i);
}
static void puthex(u64 v, int width)                    /* no "0x"; zero-padded to width */
{
    static const char d[] = "0123456789abcdef";
    char t[20]; int i = 19; t[i] = 0;
    do { t[--i] = d[v & 15]; v >>= 4; width--; } while (v || width > 0);
    puts_(t + i);
}
static void putx(u64 v) { puts_("0x"); puthex(v, 1); }

/* ---- a 5x7 font (as X27, fx2boot_msg.c): rows top to bottom, bit 4 = left column */
static const u8 *glyph(char c)
{
    static const u8 sp[7] = {0, 0, 0, 0, 0, 0, 0};
    static const u8 dig[10][7] = {
        {0x0e, 0x11, 0x13, 0x15, 0x19, 0x11, 0x0e}, {0x04, 0x0c, 0x04, 0x04, 0x04, 0x04, 0x0e}, {0x0e, 0x11, 0x01, 0x02, 0x04, 0x08, 0x1f},
        {0x1f, 0x02, 0x04, 0x02, 0x01, 0x11, 0x0e}, {0x02, 0x06, 0x0a, 0x12, 0x1f, 0x02, 0x02}, {0x1f, 0x10, 0x1e, 0x01, 0x01, 0x11, 0x0e},
        {0x06, 0x08, 0x10, 0x1e, 0x11, 0x11, 0x0e}, {0x1f, 0x01, 0x02, 0x04, 0x08, 0x08, 0x08}, {0x0e, 0x11, 0x11, 0x0e, 0x11, 0x11, 0x0e},
        {0x0e, 0x11, 0x11, 0x0f, 0x01, 0x02, 0x0c}};
    static const u8 alpha[26][7] = {
        {0x0e, 0x11, 0x11, 0x1f, 0x11, 0x11, 0x11}, {0x1e, 0x11, 0x11, 0x1e, 0x11, 0x11, 0x1e}, {0x0e, 0x11, 0x10, 0x10, 0x10, 0x11, 0x0e},
        {0x1c, 0x12, 0x11, 0x11, 0x11, 0x12, 0x1c}, {0x1f, 0x10, 0x10, 0x1e, 0x10, 0x10, 0x1f}, {0x1f, 0x10, 0x10, 0x1e, 0x10, 0x10, 0x10},
        {0x0e, 0x11, 0x10, 0x17, 0x11, 0x11, 0x0f}, {0x11, 0x11, 0x11, 0x1f, 0x11, 0x11, 0x11}, {0x0e, 0x04, 0x04, 0x04, 0x04, 0x04, 0x0e},
        {0x07, 0x02, 0x02, 0x02, 0x02, 0x12, 0x0c}, {0x11, 0x12, 0x14, 0x18, 0x14, 0x12, 0x11}, {0x10, 0x10, 0x10, 0x10, 0x10, 0x10, 0x1f},
        {0x11, 0x1b, 0x15, 0x15, 0x11, 0x11, 0x11}, {0x11, 0x11, 0x19, 0x15, 0x13, 0x11, 0x11}, {0x0e, 0x11, 0x11, 0x11, 0x11, 0x11, 0x0e},
        {0x1e, 0x11, 0x11, 0x1e, 0x10, 0x10, 0x10}, {0x0e, 0x11, 0x11, 0x11, 0x15, 0x12, 0x0d}, {0x1e, 0x11, 0x11, 0x1e, 0x14, 0x12, 0x11},
        {0x0f, 0x10, 0x10, 0x0e, 0x01, 0x01, 0x1e}, {0x1f, 0x04, 0x04, 0x04, 0x04, 0x04, 0x04}, {0x11, 0x11, 0x11, 0x11, 0x11, 0x11, 0x0e},
        {0x11, 0x11, 0x11, 0x11, 0x11, 0x0a, 0x04}, {0x11, 0x11, 0x11, 0x15, 0x15, 0x15, 0x0a}, {0x11, 0x11, 0x0a, 0x04, 0x0a, 0x11, 0x11},
        {0x11, 0x11, 0x0a, 0x04, 0x04, 0x04, 0x04}, {0x1f, 0x01, 0x02, 0x04, 0x08, 0x10, 0x1f}};
    static const u8 plus[7] = {0, 0x04, 0x04, 0x1f, 0x04, 0x04, 0};
    if (c >= '0' && c <= '9') return dig[c - '0'];
    if (c >= 'A' && c <= 'Z') return alpha[c - 'A'];
    if (c == '+') return plus;
    return sp;
}

/* ---- the badge */
static u16 img[BADGE_H * BADGE_W] __attribute__((aligned(8)));
static void make_badge(const char *t)
{
    for (u32 y = 0; y < BADGE_H; y++)
        for (u32 x = 0; x < BADGE_W; x++)
            img[y * BADGE_W + x] = (u16)((y < 2 || y >= BADGE_H - 2 || x < 2 || x >= BADGE_W - 2) ? C_BORDER : C_BG);
    u32 len = 0; while (t[len] && len < BADGE_CHARS) len++;
    const u32 scale = 2, adv = 6 * scale, tw = len ? len * adv - scale : 0;
    u32 x0 = (BADGE_W - tw) / 2, y0 = (BADGE_H - 7 * scale) / 2;
    for (u32 k = 0; k < len; k++) {
        const u8 *g = glyph(t[k]);
        for (u32 ry = 0; ry < 7; ry++)
            for (u32 rx = 0; rx < 5; rx++)
                if (g[ry] & (0x10 >> rx))
                    for (u32 sy = 0; sy < scale; sy++)
                        for (u32 sx = 0; sx < scale; sx++)
                            img[(y0 + ry * scale + sy) * BADGE_W + x0 + k * adv + rx * scale + sx] = (u16)C_TEXT;
    }
}
static u32 bcol(void) { return (BADGE_X + SCREEN_X0) % OSD_W; }
static volatile u64 *word_at(i64 base, u32 y, u32 col) { return (volatile u64 *)(base + (i64)((y * OSD_W + col) * 2U)); }
static u64 img_word(u32 y, u32 w) { return *(const u64 *)&img[y * BADGE_W + w * 4U]; }
/* compare the badge rectangle of one buffer with the badge; rewrite only the words that differ; return how many differed */
static u32 refresh(i64 base)
{
    u32 n = 0;
    for (u32 y = 0; y < BADGE_H; y++)
        for (u32 w = 0; w < BADGE_WORDS; w++) {
            volatile u64 *p = word_at(base, BADGE_Y + y, bcol() + w * 4U);
            u64 want = img_word(y, w);
            if (*p != want) { *p = want; n++; }
        }
    return n;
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

/* ---- the X28 mode words */
struct words { u32 sys, exp, gen, sw; u8 key[KEY_LEN]; };
static int read_words(int pm, struct words *v)
{
    return sys_pread(pm, &v->sys, 4, lib_lo + SYS_WORD) == 4 && sys_pread(pm, &v->exp, 4, lib_lo + EXP_WORD) == 4
        && sys_pread(pm, &v->gen, 4, lib_lo + GEN_WORD) == 4 && sys_pread(pm, &v->sw, 4, lib_lo + SW_WORD) == 4
        && sys_pread(pm, v->key, KEY_LEN, lib_lo + KEY_WORD) == KEY_LEN;
}
static int words_differ(const struct words *a, const struct words *b)
{
    if (a->sys != b->sys || a->exp != b->exp || a->gen != b->gen || a->sw != b->sw) return 1;
    for (int k = 0; k < KEY_LEN; k++) if (a->key[k] != b->key[k]) return 1;
    return 0;
}
static void put_words(const struct words *v)
{
    puts_("sys "); putnum(v->sys); puts_(" exp "); putnum(v->exp); puts_(" gen "); putnum(v->gen); puts_(" sw "); putnum(v->sw);
    puts_(" key");
    for (int k = 0; k < KEY_LEN; k++) { if (k % 4 == 0) puts_(" "); puthex(v->key[k], 2); }
    puts_("\n");
}

/* ---- the window */
static u32 snap[WIN_WORDS];                 /* the window as last read */
static u8 cnt[WIN_WORDS];                   /* changes logged per word after phase 1; NOISE = changed in phase 1 */
static u32 cbuf[CHUNK / 4];
static u8 chunk_bad[CHUNKS];
static u32 noise_words, events, dropped, muted_words, bad_chunks, scans;
/* read the window; first = fill snap only. Returns the number of chunks read. */
static u32 scan(int pm, int first, u32 t_ms, int learning)
{
    u32 good = 0;
    for (u32 c = 0; c < CHUNKS; c++) {
        if (chunk_bad[c]) continue;
        if (sys_pread(pm, cbuf, CHUNK, lib_lo + WIN_LO + (u64)c * CHUNK) != (i64)CHUNK) {
            chunk_bad[c] = 1; bad_chunks++;
            puts_("!! kp chunk "); puthex(WIN_LO + (u64)c * CHUNK, 7); puts_(" unreadable; skipped from now on\n");
            continue;
        }
        good++;
        u32 *s = snap + c * (CHUNK / 4);
        if (first) { for (u32 i = 0; i < CHUNK / 4; i++) s[i] = cbuf[i]; continue; }
        for (u32 i = 0; i < CHUNK / 4; i++) {
            if (s[i] == cbuf[i]) continue;
            u32 w = c * (CHUNK / 4) + i, old = s[i];
            s[i] = cbuf[i];
            if (cnt[w] == NOISE) continue;
            if (learning) { cnt[w] = NOISE; noise_words++; continue; }
            if (cnt[w] < NOISE - 1) cnt[w]++;
            if (cnt[w] > PER_WORD) { if (cnt[w] == PER_WORD + 1) muted_words++; continue; }
            if (events >= MAX_EVENTS) { dropped++; continue; }
            puts_("kp "); putnum(t_ms); puts_(" "); puthex(WIN_LO + (u64)w * 4U, 7); puts_(" "); puthex(old, 8); puts_(" "); puthex(cbuf[i], 8); puts_("\n");
            events++;
        }
    }
    return good;
}

static void level(void)
{
    puts_("== level 30: the button probe: an 8 MiB window of the camera application read every 250 ms for 74 s, with prompts on the screen\n");
    int f = app_find();
    if (f != 1) { puts_(f ? "NOTHING TO DO: more than one process is named " APP_COMM "\n" : "NOTHING TO DO: no process is named " APP_COMM "\n"); return; }
    if (!read_app_maps()) { puts_("NOTHING TO DO: the camera application's maps are not readable\n"); return; }

    /* half 1: the window, after the code checks */
    int words_ok = 0;
    i64 pm = -1;
    if (!lib_seen) puts_("kp: " APP_LIB " (offset 0, readable) is not in the camera application's maps; nothing is read\n");
    else if (lib_hi - lib_lo <= SW_ACC + sizeof sw_acc) puts_("kp: the " APP_LIB " mapping is too small for 1.01; nothing is read\n");
    else if (!rw_covers(lib_lo + WIN_LO, lib_lo + WIN_LO + WIN_LEN)) puts_("!! kp: the window is not inside the camera application's rw memory; nothing is read\n");
    else if ((pm = sys_open(app_mem, F_RDONLY, 0)) < 0) puts_("kp: the camera application's memory file could not be opened; nothing is read\n");
    else {
        puts_("kp: " APP_LIB " at "); putx(lib_lo); puts_("-"); putx(lib_hi); puts_("; window "); putx(lib_lo + WIN_LO); puts_(" + "); putx(WIN_LEN); puts_("\n");
        words_ok = same((int)pm, lib_lo + SYS_ACC, sys_acc, sizeof sys_acc, "system_mode accessor")
                 & same((int)pm, lib_lo + EXP_ACC, exp_acc, sizeof exp_acc, "exposure_mode accessor")
                 & same((int)pm, lib_lo + GEN_ACC, gen_acc, sizeof gen_acc, "general_shooting_mode accessor")
                 & same((int)pm, lib_lo + SW_ACC, sw_acc, sizeof sw_acc, "shoot_mode_switch_position accessor")
                 & same((int)pm, lib_lo + KEY_ACC, key_acc, sizeof key_acc, "switch key accessor")
                 & same((int)pm, lib_lo + G_SYS, g_sys_code, sizeof g_sys_code, "Sony's system_mode getter")
                 & same((int)pm, lib_lo + G_GEN, g_gen_code, sizeof g_gen_code, "Sony's general_shooting_mode getter");
        if (!words_ok) { puts_("kp: code differs from 1.01; nothing is read\n"); sys_close((int)pm); pm = -1; }
    }

    /* half 2: the badge, after the overlay guard */
    i64 m[2] = { -1, -1 };
    if (!view_seen[0] || !view_seen[1]) {
        puts_("badge: the camera application does not show both overlay buffers this boot (");
        puts_(view_seen[0] ? "first yes" : "first no"); puts_(view_seen[1] ? ", second yes); no badge\n" : ", second no); no badge\n");
    } else {
        i64 mfd = sys_open("/dev/mem", F_RDWR_SYNC, 0);
        if (mfd < 0) puts_("badge: /dev/mem not opened; no badge\n");
        else {
            m[0] = sys_mmap_rw((int)mfd, OSD_BYTES, osd_phys[0]);
            m[1] = m[0] == -1 ? -1 : sys_mmap_rw((int)mfd, OSD_BYTES, osd_phys[1]);
            sys_close((int)mfd);
            if (m[1] == -1) { if (m[0] != -1) sys_munmap(m[0], OSD_BYTES); m[0] = -1; puts_("badge: mmap of the overlay failed; no badge\n"); }
        }
    }
    int osd_ok = m[0] != -1;
    if (!words_ok && !osd_ok) { puts_("NOTHING TO DO: neither the window nor the overlay could be used\n"); return; }
    if (osd_ok) {
        puts_("badge: screen "); putnum(BADGE_X); puts_(","); putnum(BADGE_Y); puts_(" = buffer columns "); putnum(bcol());
        puts_(".."); putnum(bcol() + BADGE_W - 1); puts_(" rows "); putnum(BADGE_Y); puts_(".."); putnum(BADGE_Y + BADGE_H - 1);
        puts_(" of both buffers; refreshed every 10 ms\n");
    }

    struct words cur, last;
    int have = 0, wfail = 0;
    u32 polls = 0, ph = 0, wipes = 0;
    u64 worst_scan = 0;
    make_badge(words_ok ? PHASES[0].text : "X30");
    puts_("kp phase 1 0 "); puts_(PHASES[0].text); puts_("\n");
    u64 start = now_ns(), t = 0;
    if (words_ok) {
        u64 a = now_ns();
        if (!scan((int)pm, 1, 0, 1)) { puts_("!! kp: no chunk of the window could be read; the window stops\n"); wfail = 1; }
        worst_scan = now_ns() - a;
    }
    for (;;) {
        t = now_ns() - start;
        u32 t_ms = (u32)(t / 1000000ULL);
        while (ph + 1 < NPHASES && t_ms >= PHASES[ph].end_ms) {
            ph++;
            make_badge(words_ok ? PHASES[ph].text : "X30");
            puts_("kp phase "); putnum(ph + 1); puts_(" "); putnum(t_ms); puts_(" "); puts_(PHASES[ph].text); puts_("\n");
        }
        if (words_ok && !wfail && polls % SCAN_EVERY == 0 && polls) {
            u64 a = now_ns();
            if (!scan((int)pm, 0, t_ms, t_ms < LEARN_MS)) { puts_("!! kp t "); putnum(t_ms); puts_(": the window could not be read (the camera application gone?); it stops\n"); wfail = 1; }
            else scans++;
            u64 d = now_ns() - a;
            if (d > worst_scan) worst_scan = d;
            if (!wfail) {
                if (!read_words((int)pm, &cur)) { puts_("mode t "); putnum(t_ms); puts_(" ms: the words could not be read\n"); }
                else if (!have || words_differ(&cur, &last)) {
                    puts_("mode t "); putnum(t_ms); puts_(have ? " ms change: " : " ms first: "); put_words(&cur);
                    last = cur; have = 1;
                }
            }
        }
        if (osd_ok)
            for (int b = 0; b < 2; b++) if (refresh(m[b]) && polls) wipes++;
        polls++;
        if (t_ms >= PHASES[NPHASES - 1].end_ms || polls >= MAX_POLLS) break;
        sleep_ns(PERIOD_NS);
    }
    if (pm >= 0) sys_close((int)pm);
    ocap = OBUF - 256;                                   /* the summary may use the reserve */
    if (words_ok) {
        puts_("kp summary: scans "); putnum(scans); puts_(", slowest scan "); putnum(worst_scan / 1000000ULL); puts_(" ms, words that changed in phase 1 (not logged) ");
        putnum(noise_words); puts_(", changes logged "); putnum(events); puts_(", not logged (log full) "); putnum(dropped);
        puts_(", words muted after "); putnum(PER_WORD); puts_(" changes "); putnum(muted_words); puts_(", unreadable chunks "); putnum(bad_chunks); puts_("\n");
        u32 listed = 0;
        for (u32 w = 0; w < WIN_WORDS && listed < MAX_MUTED_LIST; w++)
            if (cnt[w] != NOISE && cnt[w] > PER_WORD) { puts_("kp muted "); puthex(WIN_LO + (u64)w * 4U, 7); puts_(" "); putnum(cnt[w]); puts_("\n"); listed++; }
    }
    if (osd_ok) {
        puts_("badge: rewritten after a repaint at "); putnum(wipes); puts_(" polls of "); putnum(polls); puts_("\n");
        sys_munmap(m[0], OSD_BYTES);
        sys_munmap(m[1], OSD_BYTES);
    }
    puts_("DONE: ");
    if (words_ok) { puts_("window read "); putnum(scans); puts_(" times, "); putnum(events); puts_(" changes logged"); }
    else puts_("window not read");
    puts_(osd_ok ? "; prompts shown " : "; no prompts"); if (osd_ok) { putnum(t / 1000000ULL); puts_(" ms"); }
    puts_(" ("); putnum(polls); puts_(" polls)\n");
}

static void run(void)
{
    i64 fd = sys_open(RESULT_PATH, F_RDONLY, 0);
    if (fd >= 0) { sys_close((int)fd); return; }        /* a result file is already there: do nothing at all */
    puts_("fx2read fx2keyprobe_v1 X30 for ILME-FX2 1.01; reads 8 MiB of the camera application; writes only a 176x26 badge on the screen overlay\n");
    level();
    ocap = OBUF;
    puts_("== done\n");
    fd = sys_open(RESULT_PATH, F_NEW, 0600);           /* O_EXCL: if one appeared meanwhile, it is left alone */
    if (fd < 0) return;
    for (u64 at = 0; at < olen; ) {
        i64 w = sc(NR_write, fd, (i64)(obuf + at), (i64)(olen - at), 0, 0, 0);
        if (w <= 0) break;
        at += (u64)w;
    }
    sys_close((int)fd);
}

__attribute__((constructor)) static void fx2keyprobe_ctor(void) { run(); }
