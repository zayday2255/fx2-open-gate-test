/* fx2mode.c -- the loader's mode probe X28 (FX2 1.01). (2026-12-08, LOCAL draft; FX2_Report/emu/og69/osd/mode)
 *
 * Two questions in one 30 s run, after the loader's plan has finished (fx2boot.sh, plan og57evflc4awg4probe):
 *   1. Which words in the camera application change when the STILL / MOVIE / S&Q switch moves? It READS five candidates found offline
 *      (../movie/FINDINGS_MOVIE.md) every 100 ms and logs every change with its time: system_mode, exposure_mode, general_shooting_mode,
 *      shoot_mode_switch_position and the 12 raw bytes of the switch key. Before it trusts them it compares the five accessors (20 bytes
 *      each) and two of Sony's getters (60 and 64 bytes) in im.elf's memory with appFw.so 1.01 (fx2mode.h, generated from the file).
 *      Any difference: no word is read (the badge still runs, showing "X28").
 *   2. Does a badge stay visible on the live-view screen if it is redrawn whenever the camera paints over it? (The probe fx2badge_v1
 *      showed the camera repaints the whole overlay within 133 / 236 ms, so a badge drawn once does not stay.) One badge, 100 x 26
 *      pixels at screen (40,40), top left, shows the mode the words give: STILL, MOVIE, S+Q, PLAY, or "?" for a value it does not know.
 *      Every 10 ms it compares the badge rectangle in each of the two overlay buffers with the badge and rewrites only the 8-byte words
 *      that differ. It counts the repaints it undid ("wipes") and how many polls found the badge intact.
 * At the end it writes nothing more: the camera's next repaint removes the badge.
 *
 * Guards for the badge (as X27, fx2boot_msg.c): exactly one im.elf, whose maps hold an rw /dev/mem view of exactly 0x97000 bytes at
 * EACH overlay buffer (640 x 480 RGBA4444 at physical 0x438996000 / 0x43a734000); only the badge rectangle (rows 40..65, buffer
 * columns 168..267) of the two buffers is ever written, aligned 8-byte stores. No write to any process, no setting, no flash.
 * System calls: openat, read, pread64, write, close, getdents64, mmap (/dev/mem, the two buffers), munmap, nanosleep, clock_gettime.
 * No imports. Output: the kit's result file (created new, O_EXCL, at the END of the 30 s; nothing is done if one is there at the start), "DONE: ..." when either half ran, else "NOTHING TO DO: ...".
 * Detail lines start "mode ", "badge " or "!! " so the loader's status step (W42) prints them from fx2boot_X28.txt. */
typedef unsigned char u8;
typedef unsigned short u16;
typedef unsigned int u32;
typedef unsigned long u64;
typedef long i64;

#include "fx2boot_mode.h"                     /* SYS/EXP/GEN/SW/KEY _ACC _WORD _LEN, *_acc[], G_SYS, G_GEN, g_*_code[] (gen_mode_h.py) */

#define RESULT_PATH "/tmp_wbshd/readcheck_result.txt"
#define APP_COMM "im.elf"
#define APP_LIB "appFw.so"
#define OSD_W 640U
#define OSD_H 480U
#define OSD_BYTES (OSD_W * OSD_H * 2U)
#define APP_VIEW 0x97000UL
#define SCREEN_X0 128U
#define BADGE_X 40U                           /* screen position; the buffer column is (x + 128) mod 640 = 168 */
#define BADGE_Y 40U
#define BADGE_W 100U                          /* a multiple of 4 pixels: whole 8-byte words */
#define BADGE_H 26U
#define BADGE_WORDS (BADGE_W / 4U)
#define RUN_NS 30000000000ULL
#define PERIOD_NS 10000000ULL
#define WORD_EVERY 10                          /* the words every 10th poll: 100 ms */
#define MAX_POLLS 4000
#define MAX_EVENTS 300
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

/* ---- output: kept in memory and written to the result file only at the end (run), so a camera switched off during the 30 s leaves
 * no result file behind for the next power-on's loader to trip over */
#define OBUF 65536U
static char obuf[OBUF];
static u64 olen, ocap = OBUF - 64;                      /* the last 64 bytes are kept for the "== done" line */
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
static void putx(u64 v)
{
    static const char d[] = "0123456789abcdef";
    char t[19]; int i = 18; t[i] = 0;
    do { t[--i] = d[v & 15]; v >>= 4; } while (v);
    t[--i] = 'x'; t[--i] = '0';
    puts_(t + i);
}

/* ---- a 5x7 font: the glyphs the badge uses */
static const u8 *glyph(char c)
{
    static const u8 sp[7] = {0, 0, 0, 0, 0, 0, 0};
    static const u8 gS[7] = {0x0f, 0x10, 0x10, 0x0e, 0x01, 0x01, 0x1e}, gT[7] = {0x1f, 0x04, 0x04, 0x04, 0x04, 0x04, 0x04};
    static const u8 gI[7] = {0x0e, 0x04, 0x04, 0x04, 0x04, 0x04, 0x0e}, gL[7] = {0x10, 0x10, 0x10, 0x10, 0x10, 0x10, 0x1f};
    static const u8 gM[7] = {0x11, 0x1b, 0x15, 0x15, 0x11, 0x11, 0x11}, gO[7] = {0x0e, 0x11, 0x11, 0x11, 0x11, 0x11, 0x0e};
    static const u8 gV[7] = {0x11, 0x11, 0x11, 0x11, 0x11, 0x0a, 0x04}, gE[7] = {0x1f, 0x10, 0x10, 0x1e, 0x10, 0x10, 0x1f};
    static const u8 gQ[7] = {0x0e, 0x11, 0x11, 0x11, 0x15, 0x12, 0x0d}, gP[7] = {0x1e, 0x11, 0x11, 0x1e, 0x10, 0x10, 0x10};
    static const u8 gA[7] = {0x0e, 0x11, 0x11, 0x1f, 0x11, 0x11, 0x11}, gY[7] = {0x11, 0x11, 0x0a, 0x04, 0x04, 0x04, 0x04};
    static const u8 gX[7] = {0x11, 0x11, 0x0a, 0x04, 0x0a, 0x11, 0x11}, g2[7] = {0x0e, 0x11, 0x01, 0x02, 0x04, 0x08, 0x1f};
    static const u8 g8[7] = {0x0e, 0x11, 0x11, 0x0e, 0x11, 0x11, 0x0e}, plus[7] = {0, 0x04, 0x04, 0x1f, 0x04, 0x04, 0};
    static const u8 qm[7] = {0x0e, 0x11, 0x01, 0x02, 0x04, 0, 0x04};
    switch (c) {
    case 'S': return gS; case 'T': return gT; case 'I': return gI; case 'L': return gL; case 'M': return gM; case 'O': return gO;
    case 'V': return gV; case 'E': return gE; case 'Q': return gQ; case 'P': return gP; case 'A': return gA; case 'Y': return gY;
    case 'X': return gX; case '2': return g2; case '8': return g8; case '+': return plus; case '?': return qm;
    default: return sp;
    }
}

/* ---- the badge */
static u16 img[BADGE_H * BADGE_W] __attribute__((aligned(8)));
static const char *shown = "";
static void make_badge(const char *t)
{
    for (u32 y = 0; y < BADGE_H; y++)
        for (u32 x = 0; x < BADGE_W; x++)
            img[y * BADGE_W + x] = (u16)((y < 2 || y >= BADGE_H - 2 || x < 2 || x >= BADGE_W - 2) ? C_BORDER : C_BG);
    u32 len = 0; while (t[len] && len < 7) len++;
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
    shown = t;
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

/* ---- the camera application: one im.elf; its maps give appFw.so's base and the overlay views */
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
    if (!mem && !lib) return;
    if (!hexval(&p, &a) || *p++ != '-' || !hexval(&p, &b) || *p++ != ' ' || b <= a) return;
    int r = p[0] == 'r', w = p[1] == 'w';
    p += 4;
    if (*p++ != ' ' || !hexval(&p, &off)) return;
    if (mem && r && w) for (int i = 0; i < 2; i++) if (off == osd_phys[i] && b - a == APP_VIEW) view_seen[i] = 1;
    if (lib && r && off == 0 && !lib_seen) { lib_seen = 1; lib_lo = a; lib_hi = b; }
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
static int same(int pm, u64 at, const u8 *want, u32 len, const char *what)
{
    u8 got[64];
    int ok = len <= sizeof got && sys_pread(pm, got, len, at) == (i64)len;
    for (u32 k = 0; ok && k < len; k++) if (got[k] != want[k]) ok = 0;
    puts_(ok ? "code check: " : "!! code check: "); puts_(what); puts_(" at "); putx(at); puts_(ok ? " SAME as appFw.so 1.01\n" : " DIFFERS (or unreadable)\n");
    return ok;
}

/* ---- the words */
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
static int is_sq(u32 e) { return (e >= 17 && e <= 26) || e == 28 || e == 29; }
static const char *label(const struct words *v)
{
    if (v->sw == 2 || is_sq(v->exp)) return "S+Q";
    if (v->sys == 2) return "STILL";
    if (v->sys == 3) return "MOVIE";
    if (v->sys == 4 || v->sys == 5) return "PLAY";
    return "?";
}
static void put_words(const struct words *v)
{
    puts_("sys "); putnum(v->sys); puts_(" exp "); putnum(v->exp); puts_(" gen "); putnum(v->gen); puts_(" sw "); putnum(v->sw);
    puts_(" key");
    static const char hx[] = "0123456789abcdef";
    for (int k = 0; k < KEY_LEN; k++) {
        char t[4] = { ' ', hx[v->key[k] >> 4], hx[v->key[k] & 15], 0 };
        puts_(k % 4 ? t + 1 : t);
    }
    puts_(" -> "); puts_(label(v)); puts_("\n");
}

static void level(void)
{
#ifdef PLAY57_GUARD
#ifdef BROWSER_GUARD
    puts_("== playkeys: guarded playback snapshot\n");
#else
    puts_("== play57: guarded STILL-mode snapshot before playback patches\n");
#endif
    if (app_find() != 1 || !read_app_maps() || !lib_seen || lib_hi - lib_lo <= SW_ACC + sizeof sw_acc) {
        puts_("NOT DONE: the camera application or its 1.01 mode mapping is unavailable\n"); return;
    }
    i64 pm = sys_open(app_mem, F_RDONLY, 0);
    if (pm < 0) { puts_("NOT DONE: the mode words cannot be read\n"); return; }
    int code_ok = same((int)pm, lib_lo + SYS_ACC, sys_acc, sizeof sys_acc, "system_mode accessor")
                & same((int)pm, lib_lo + EXP_ACC, exp_acc, sizeof exp_acc, "exposure_mode accessor")
                & same((int)pm, lib_lo + GEN_ACC, gen_acc, sizeof gen_acc, "general_shooting_mode accessor")
                & same((int)pm, lib_lo + SW_ACC, sw_acc, sizeof sw_acc, "shoot_mode_switch_position accessor")
                & same((int)pm, lib_lo + KEY_ACC, key_acc, sizeof key_acc, "switch key accessor")
                & same((int)pm, lib_lo + G_SYS, g_sys_code, sizeof g_sys_code, "Sony's system_mode getter")
                & same((int)pm, lib_lo + G_GEN, g_gen_code, sizeof g_gen_code, "Sony's general_shooting_mode getter");
    struct words first, second;
    int read_ok = 0;
    u32 waited = 0;
    if (code_ok) for (;;) {
        read_ok = read_words((int)pm, &first);
        if (!read_ok) break;
        sleep_ns(100000000ULL);
        read_ok = read_words((int)pm, &second);
        if (!read_ok) break;
#ifdef BROWSER_GUARD
        break;  /* A changed state invalidates this particular event. */
#else
        if (first.sys == 2 && second.sys == 2 && first.sw != 2 && second.sw != 2
            && !is_sq(first.exp) && !is_sq(second.exp)) break;
        /* The app exists before its mode is initialized; playback may also be
         * restored at resume. Wait for live view, retaining all code guards.
         * MOVIE / S&Q refuse immediately. Never apply while recording. */
        if (first.sys == 3 || second.sys == 3 || first.sw == 2 || second.sw == 2
            || is_sq(first.exp) || is_sq(second.exp) || waited >= 120) break;
        sleep_ns(1000000000ULL);
        waited++;
#endif
    }
    puts_("mode wait seconds: "); putnum(waited); puts_("\n");
    sys_close((int)pm);
    if (!read_ok) { puts_("NOT DONE: the guarded mode words cannot be read\n"); return; }
    puts_("first mode: "); put_words(&first);
    puts_("second mode: "); put_words(&second);
#ifdef BROWSER_GUARD
    if ((first.sys != 4 && first.sys != 5) || first.sys != second.sys || first.sw == 2 || second.sw == 2
        || is_sq(first.exp) || is_sq(second.exp)) {
        puts_("NOT DONE: playback mode changed or unsafe dial, nothing written\n"); return;
    }
    puts_("DONE: stable playback mode\n");
#else
    if (first.sys != 2 || second.sys != 2 || first.sw == 2 || second.sw == 2 || is_sq(first.exp) || is_sq(second.exp)) {
        puts_("NOT DONE: playback patches require stable STILL mode; nothing is written\n"); return;
    }
    puts_("DONE: stable STILL mode, before any playback step\n");
#endif
#else
    puts_("== level 28: the STILL/MOVIE words, read every 100 ms, and a mode badge kept on the screen for 30 s\n");
    int f = app_find();
    if (f != 1) { puts_(f ? "NOTHING TO DO: more than one process is named " APP_COMM "\n" : "NOTHING TO DO: no process is named " APP_COMM "\n"); return; }
    if (!read_app_maps()) { puts_("NOTHING TO DO: the camera application's maps are not readable\n"); return; }

    /* half 1: the words, after the code checks */
    int words_ok = 0;
    i64 pm = -1;
    if (!lib_seen) puts_("mode: " APP_LIB " (offset 0, readable) is not in the camera application's maps; no word is read\n");
    else if (lib_hi - lib_lo <= SW_ACC + sizeof sw_acc) puts_("mode: the " APP_LIB " mapping is too small for 1.01; no word is read\n");
    else if ((pm = sys_open(app_mem, F_RDONLY, 0)) < 0) puts_("mode: the camera application's memory file could not be opened; no word is read\n");
    else {
        puts_("mode: " APP_LIB " at "); putx(lib_lo); puts_("-"); putx(lib_hi); puts_("\n");
        words_ok = same((int)pm, lib_lo + SYS_ACC, sys_acc, sizeof sys_acc, "system_mode accessor")
                 & same((int)pm, lib_lo + EXP_ACC, exp_acc, sizeof exp_acc, "exposure_mode accessor")
                 & same((int)pm, lib_lo + GEN_ACC, gen_acc, sizeof gen_acc, "general_shooting_mode accessor")
                 & same((int)pm, lib_lo + SW_ACC, sw_acc, sizeof sw_acc, "shoot_mode_switch_position accessor")
                 & same((int)pm, lib_lo + KEY_ACC, key_acc, sizeof key_acc, "switch key accessor")
                 & same((int)pm, lib_lo + G_SYS, g_sys_code, sizeof g_sys_code, "Sony's system_mode getter")
                 & same((int)pm, lib_lo + G_GEN, g_gen_code, sizeof g_gen_code, "Sony's general_shooting_mode getter");
        if (!words_ok) { puts_("mode: code differs from 1.01; no word is read\n"); sys_close((int)pm); pm = -1; }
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
    if (!words_ok && !osd_ok) { puts_("NOTHING TO DO: neither the words nor the overlay could be used\n"); return; }
    if (osd_ok) {
        puts_("badge: screen "); putnum(BADGE_X); puts_(","); putnum(BADGE_Y); puts_(" = buffer columns "); putnum(bcol());
        puts_(".."); putnum(bcol() + BADGE_W - 1); puts_(" rows "); putnum(BADGE_Y); puts_(".."); putnum(BADGE_Y + BADGE_H - 1);
        puts_(" of both buffers; refreshed every 10 ms for 30 s\n");
    }

    struct words cur, last;
    int have = 0, wfail = 0;
    u32 events = 0, dropped = 0, changes = 0, reads = 0, polls = 0;
    static u32 wipes[2], intact[2], longest_gap[2];
    static u64 first_wipe[2], last_wipe[2], words_written[2];
    make_badge(words_ok ? "?" : "X28");
    u64 start = now_ns(), t = 0;
    for (;;) {
        t = now_ns() - start;
        if (words_ok && !wfail && polls % WORD_EVERY == 0) {
            if (!read_words((int)pm, &cur)) {
                wfail = 1;
                puts_("mode t "); putnum(t / 1000000ULL); puts_(" ms: the words could not be read (the camera application gone?); words stop\n");
            } else {
                reads++;
                if (!have || words_differ(&cur, &last)) {
                    if (have) changes++;
                    if (events < MAX_EVENTS) { puts_("mode t "); putnum(t / 1000000ULL); puts_(have ? " ms change: " : " ms first: "); put_words(&cur); events++; }
                    else dropped++;
                    last = cur; have = 1;
                    const char *l = label(&cur);
                    if (l != shown) make_badge(l);
                }
            }
        }
        if (osd_ok)
            for (int b = 0; b < 2; b++) {
                u32 d = refresh(m[b]);
                if (polls == 0) continue;               /* the first poll draws the badge; it is not a wipe */
                if (d) {
                    wipes[b]++;
                    words_written[b] += d;
                    if (!first_wipe[b]) first_wipe[b] = t ? t : 1;
                    if (last_wipe[b] && t - last_wipe[b] > longest_gap[b]) longest_gap[b] = (u32)((t - last_wipe[b]) / 1000000ULL);
                    last_wipe[b] = t ? t : 1;
                } else intact[b]++;
            }
        polls++;
        if (t >= RUN_NS || polls >= MAX_POLLS) break;
        sleep_ns(PERIOD_NS);
    }
    if (pm >= 0) sys_close((int)pm);
    if (have) { puts_("mode at the end: "); put_words(&last); }
    if (dropped) { puts_("mode changes not printed: "); putnum(dropped); puts_("\n"); }
    if (osd_ok) {
        for (int b = 0; b < 2; b++) {
            puts_("badge b"); putnum((u64)b); puts_(": wipes "); putnum(wipes[b]); puts_(", intact at "); putnum(intact[b]);
            puts_(" of "); putnum(polls ? polls - 1 : 0); puts_(" polls, first wipe ");
            if (first_wipe[b]) { putnum(first_wipe[b] / 1000000ULL); puts_(" ms"); } else puts_("none");
            puts_(", longest gap between wipes "); putnum(longest_gap[b]); puts_(" ms, words rewritten "); putnum(words_written[b]); puts_("\n");
        }
        sys_munmap(m[0], OSD_BYTES);
        sys_munmap(m[1], OSD_BYTES);
    }
    puts_("DONE: ");
    if (words_ok) { puts_("words read "); putnum(reads); puts_(" times, "); putnum(changes); puts_(" changes"); }
    else puts_("words not read");
    if (osd_ok) { puts_("; badge kept "); putnum(t / 1000000ULL); puts_(" ms, wipes "); putnum(wipes[0]); puts_("/"); putnum(wipes[1]); }
    else puts_("; no badge");
    puts_(" ("); putnum(polls); puts_(" polls)\n");
#endif
}

static void run(void)
{
    i64 fd = sys_open(RESULT_PATH, F_RDONLY, 0);
    if (fd >= 0) { sys_close((int)fd); return; }        /* a result file is already there: do nothing at all */
    puts_("fx2read fx2mode_v1 X28 for ILME-FX2 1.01; reads 5 words of the camera application; writes only a 100x26 badge on the screen overlay\n");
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

__attribute__((constructor)) static void fx2mode_ctor(void) { run(); }
