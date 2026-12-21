/* fx2boot_msg.c -- the loader's on-screen message X27 (FX2 1.01), v3: Sony-native. (2026-12-08, LOCAL draft; FX2_Report/emu/og69/osd;
 * v3 2026-12-10: FX2_Report/emu/og69/osd/native/FINDINGS_NATIVE.md, user: "look like native sony ui" + "they glitch a little bit")
 *
 * Draws a message box in the middle of the FX2's screen for about 1.5 s, in the camera's own style: a black panel with alpha, the
 * camera's UI font (Univers, from its firmware) in #dddddd, a second line where the message needs one, and Sony's warning triangle for
 * warnings (fx2boot_ui.h). fx2boot.sh is unchanged: it still passes its fixed upper-case texts in FX2MSG; the table below turns each
 * into the box's text. Any other text is drawn as given.
 * The overlay: two 640 x 480 RGBA4444 buffers (R in the top nibble, alpha in the low one) at physical 0x438996000 / 0x43a734000.
 * Found in 120 camera sessions' maps and confirmed by the read-only probe fx2osdprobe_v1 on 2026-12-08 (CT6_20261208T053157Z).
 *
 * Guards, before any write (unchanged from v2):
 *   - exactly one process is named im.elf, and its maps hold a /dev/mem view of exactly 0x97000 bytes at EACH of the two addresses
 *     (the camera application itself shows them this boot); otherwise "NOTHING TO DO" and no write at all;
 *   - only the box's own 8-byte words are ever written (at most 600 x 120 pixels, centred, rows 180..299 at most).
 * v3 changes (the glitches): v2 froze a full-width strip of 64 rows (buffer 0's rows, copied into both buffers every 5 ms) and wrote
 * rows saved 1.5 s earlier back at the end. v3 writes only the box, checks it every 1 ms (3 sentinel words per row, a full compare
 * every 25 polls) and rewrites only the words the camera's repaint changed, and writes NOTHING back: the camera's next repaint
 * (every ~130-310 ms, measured by osdbadge 2026-12-08) takes the box away.
 *
 * It runs in `busybox true` (the start-up loader, LD_PRELOAD, like X26). System calls: openat, read, write, close, getdents64, mmap
 * (/dev/mem, PROT_READ|PROT_WRITE, MAP_SHARED, the two addresses only, 0x96000 bytes), munmap, nanosleep, clock_gettime. No imports.
 * It writes the kit's result file (created new, O_EXCL).
 *
 * Limit: the box says the loader finished its steps. It does NOT prove the recording is LogC4 (a power-switch resume can still give
 * S-Log3); zebra (lower limit 75%) on a blown-out highlight is the check for that. */
#define RESULT_PATH "/tmp_wbshd/readcheck_result.txt"
#define APP_COMM "im.elf"
#define OSD_W 640U
#define OSD_H 480U
#define OSD_BYTES (OSD_W * OSD_H * 2U)
#define APP_VIEW 0x97000UL
#define SHOW_NS 1500000000ULL
#define PERIOD_NS 1000000ULL
#define MAX_PASSES 4000U
#define MAX_CHARS 40
#define DEFAULT_MSG "LOGC4 AWG4 5.7K"

typedef unsigned char u8;
typedef unsigned short u16;
typedef unsigned int u32;
typedef unsigned long u64;
typedef long i64;

#define NR_openat 56
#define NR_close 57
#define NR_getdents64 61
#define NR_read 63
#define NR_write 64
#define NR_nanosleep 101
#define NR_clock_gettime 113
#define NR_munmap 215
#define NR_mmap 222
#define AT_FDCWD (-100)
#define F_RDONLY 0
#define F_DIR (0 | 0x4000)
#define F_RDWR_SYNC (2 | 0x101000)          /* O_RDWR | O_SYNC: an uncached view, as the kit's /dev/mem reads */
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
static i64 sys_close(int fd) { return sc(NR_close, fd, 0, 0, 0, 0, 0); }
static i64 sys_mmap_rw(int fd, u64 len, u64 off)
{
    i64 r = sc(NR_mmap, 0, (i64)len, 3 /* PROT_READ|PROT_WRITE */, 1 /* MAP_SHARED */, fd, (i64)off);
    return (r < 0 && r > -4096) ? -1 : r;
}
static void sys_munmap(i64 p, u64 len) { sc(NR_munmap, p, (i64)len, 0, 0, 0, 0); }
struct ts_ { long long sec; long long nsec; };
static u64 now_ns(void)
{
    struct ts_ t;
    if (sc(NR_clock_gettime, 1 /* CLOCK_MONOTONIC */, (i64)&t, 0, 0, 0, 0) < 0) return 0;
    return (u64)t.sec * 1000000000ULL + (u64)t.nsec;
}
static void sleep_ns(u64 ns)
{
    struct ts_ t; t.sec = (long long)(ns / 1000000000ULL); t.nsec = (long long)(ns % 1000000000ULL);
    sc(NR_nanosleep, (i64)&t, 0, 0, 0, 0, 0);
}

/* ---- output: the result file only */
static int out_fd = -1;
static void put(const char *s, u64 n)
{
    while (out_fd >= 0 && n) {
        i64 w = sc(NR_write, out_fd, (i64)s, (i64)n, 0, 0, 0);
        if (w <= 0) { out_fd = -1; return; }
        s += w; n -= (u64)w;
    }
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

/* ---- the message text */
static char msg[MAX_CHARS + 1];
static void read_msg(void)
{
    static u8 env[4096];
    static const char key[] = "FX2MSG=";
    const char *def = DEFAULT_MSG;
    u64 n = 0, k;
    i64 fd = sys_open("/proc/self/environ", F_RDONLY, 0);
    if (fd >= 0) {
        i64 r;
        while (n < sizeof env - 1 && (r = sys_read((int)fd, env + n, sizeof env - 1 - n)) > 0) n += (u64)r;
        sys_close((int)fd);
    }
    env[n] = 0;
    for (u64 at = 0; at < n; ) {                          /* NUL-separated NAME=value entries */
        const char *e = (const char *)env + at;
        u64 len = 0; while (at + len < n && e[len]) len++;
        int match = len >= sizeof key - 1;
        for (k = 0; match && k < sizeof key - 1; k++) if (e[k] != key[k]) match = 0;
        if (match) { def = e + sizeof key - 1; break; }
        at += len + 1;
    }
    for (k = 0; k < MAX_CHARS && def[k]; k++) {
        char c = def[k];
        msg[k] = c;
    }
    msg[k] = 0;
}

/* ---- the box */
#include "fx2boot_ui.h"
/* fx2boot.sh's texts (stage_text, key_mode, finish, give_up, the settings ends) -> the box's title, second line, warning */
struct nat { const char *in, *title, *sub; int warn; };
/* Shorten only the combined loader's routine confirmations. */
static const struct nat quick[] = {
    { "START READY", "Ready", 0, 0 },
    { "PLAYBACK READY", "Playback Ready", 0, 0 },
    { "STOCK READY", "Shooting Ready", 0, 0 },
    { "5.7K READY", "5.7K Ready", 0, 0 },
    { "GATE ON", "5.7K Open Gate", 0, 0 },
    { "GATE OFF", "Open Gate Off", 0, 0 },
    { "ARRI ON", "ARRI Look", 0, 0 },
    { "RED ON", "RED Look", 0, 0 },
    { "LOOK OFF", "Look Off", 0, 0 },
};
static u64 show_ns;
static const struct nat NAT[] = {
    { "5.7K OPEN GATE", "5.7K Open Gate", 0, 0 },
    { "6.9K OPEN GATE", "6.9K Open Gate", 0, 0 },
    { "OPEN GATE 3840X2560", "Open Gate 3840x2560", 0, 0 },
    { "SQUEEZED OPEN GATE", "Squeezed Open Gate", 0, 0 },
    { "ARRI LOGC4", "ARRI LogC4", 0, 0 },
    { "ARRI LOGC4 + AWG4", "ARRI LogC4 + AWG4", 0, 0 },
    { "LOGC4 + S-GAMUT3.CINE", "LogC4 + S-Gamut3.Cine", 0, 0 },
    { "S-LOG3 + AWG4", "S-Log3 + AWG4", 0, 0 },
    { "S-LOG3 + S-GAMUT3.CINE", "S-Log3 + S-Gamut3.Cine", 0, 0 },
    { "AWG4", "AWG4", 0, 0 },
    { "OPEN GATE OFF", "Open Gate Off", 0, 0 },
    { "ARRI LOOK OFF", "ARRI Look Off", 0, 0 },
    { "RED LOG3G10 + RWG", "RED Log3G10 + RWG", 0, 0 },          /* v4 2026-12-10: C3 (FX2_Report/emu/red) */
    { "RED LOOK OFF", "RED Look Off", 0, 0 },
    { "HOLD C1, C2 OR C3", "Hold C1, C2 or C3", "C1 Open Gate  C2 ARRI  C3 RED", 0 },
    { "HOLD C1 OR C3", "Hold C1 or C3", "C1 Open Gate   C3 RED Look", 0 },
    { "HOLD C2 OR C3", "Hold C2 or C3", "C2 ARRI Look   C3 RED Look", 0 },
    { "HOLD C3: RED LOOK", "Hold C3: RED Look", 0, 0 },
    { "HOLD C1 OR C2", "Hold C1 or C2", "C1 Open Gate   C2 ARRI Look", 0 },
    { "HOLD C1: OPEN GATE", "Hold C1: Open Gate", 0, 0 },
    { "HOLD C2: ARRI LOOK", "Hold C2: ARRI Look", 0, 0 },
    { "FX2 LOADER DONE", "FX2 Loader Done", 0, 0 },
    { "LOGC4 AWG4 5.7K", "ARRI LogC4 + AWG4", "5.7K Open Gate", 0 },
    { "LOADER FAILED: STOCK", "Loader Failed", "The camera is back to stock.", 1 },
    { "DO NOT RECORD", "Do Not Record", "Settings not put back. Run loader_status.", 1 },
    { "SETTINGS ERROR: STOCK", "Settings Error", "SETTINGS.TXT not used. Camera is stock.", 1 },
    { "SETTINGS: STOCK", "Loader Off", "The camera is stock.", 0 },
};
static int same_text(const char *a, const char *b) { while (*a && *a == *b) { a++; b++; } return *a == *b; }
static char title[MAX_CHARS + 1];
static void compose(void)
{
    const char *sub = 0;
    int warn = 0;
    u32 k = 0;
    const char *t = msg;
    for (u32 i = 0; i < sizeof NAT / sizeof NAT[0]; i++)
        if (same_text(msg, NAT[i].in)) { t = NAT[i].title; sub = NAT[i].sub; warn = NAT[i].warn; break; }
    show_ns = SHOW_NS;
    for (u32 i = 0; i < sizeof quick / sizeof quick[0]; i++)
        if (same_text(msg, quick[i].in)) {
            t = quick[i].title;
            show_ns = 650000000ULL;
            break;
        }
    for (; k < MAX_CHARS && t[k]; k++) title[k] = t[k];
    title[k] = 0;
    u32 iw = warn ? ui_icon_width() + 8U : 0;
    while (k > 0 && ui_width(&UI_T, title) + iw + 48U > UI_MAX_W) title[--k] = 0;    /* never wider than the box can be */
    u32 tw = ui_width(&UI_T, title), sw = sub ? ui_width(&UI_S, sub) : 0;
    u32 w = (tw + iw > sw ? tw + iw : sw) + 48U;
    w = (w + 3U) & ~3U;
    if (w < 160U) w = 160U;
    if (w > UI_MAX_W) w = UI_MAX_W;
    u32 h = sub ? 112U : 70U;
    ui_panel((320U - w / 2U) & ~3U, 240U - h / 2U, w, h, warn ? 0xcU : 0x9U);
    u32 x = (w - tw - iw) / 2U;
    if (warn) { ui_icon_warn(x, 16U); x += iw; }
    ui_text(&UI_T, x, 12U, title, UI_TEXT);
    if (sub) ui_text(&UI_S, (w - sw) / 2U, 64U, sub, UI_TEXT);
}

/* ---- the camera application and its /dev/mem views */
static char app_maps[48];
static void app_path(char *dst, const char *pid, const char *tail)
{
    static const char head[] = "/proc/";
    u64 k = 0;
    for (u64 i = 0; head[i]; i++) dst[k++] = head[i];
    for (u64 i = 0; pid[i] && i < 11; i++) dst[k++] = pid[i];
    for (u64 i = 0; tail[i]; i++) dst[k++] = tail[i];
    dst[k] = 0;
}
static int app_find(void)                     /* 1 = exactly one im.elf (app_maps set), 0 = none, -1 = more than one */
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
static int view_seen[2];
static void maps_line(const char *s, u64 n)
{
    static const char tail[] = " /dev/mem";
    u64 t = sizeof tail - 1, a, b, off;
    if (n < t) return;
    for (u64 k = 0; k < t; k++) if (s[n - t + k] != tail[k]) return;
    const char *p = s;
    if (!hexval(&p, &a) || *p++ != '-' || !hexval(&p, &b) || *p++ != ' ') return;
    if (p[0] != 'r' || p[1] != 'w') return;
    p += 4;
    if (*p++ != ' ' || !hexval(&p, &off)) return;
    for (int i = 0; i < 2; i++) if (off == osd_phys[i] && b - a == APP_VIEW) view_seen[i] = 1;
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

static void level(void)
{
    puts_("== level 27: the loader's message on the screen overlay (v3: Sony-native box, only its own words, nothing written back)\n");
    read_msg();
    puts_("message: "); puts_(msg); puts_("\n");
    int f = app_find();
    if (f != 1) { puts_(f ? "NOTHING TO DO: more than one process is named " APP_COMM "\n" : "NOTHING TO DO: no process is named " APP_COMM "\n"); return; }
    if (!read_app_maps()) { puts_("NOTHING TO DO: the camera application's maps are not readable\n"); return; }
    if (!view_seen[0] || !view_seen[1]) {
        puts_("NOTHING TO DO: the camera application does not show both overlay buffers this boot (");
        puts_(view_seen[0] ? "first yes" : "first no"); puts_(view_seen[1] ? ", second yes)\n" : ", second no)\n");
        return;
    }
    puts_("overlay: both buffers are mapped by the camera application (0x97000 bytes each)\n");
    compose();
    puts_("box: \""); puts_(title); puts_("\" at screen "); putnum(ui_x0); puts_(","); putnum(ui_y0); puts_(" size "); putnum(ui_w); puts_("x"); putnum(ui_h); puts_("\n");
    i64 mfd = sys_open("/dev/mem", F_RDWR_SYNC, 0);
    if (mfd < 0) { puts_("NOTHING TO DO: /dev/mem not opened\n"); return; }
    i64 m[2];
    m[0] = sys_mmap_rw((int)mfd, OSD_BYTES, osd_phys[0]);
    m[1] = m[0] == -1 ? -1 : sys_mmap_rw((int)mfd, OSD_BYTES, osd_phys[1]);
    sys_close((int)mfd);
    if (m[0] == -1 || m[1] == -1) {
        if (m[0] != -1) sys_munmap(m[0], OSD_BYTES);
        puts_("NOTHING TO DO: mmap of the overlay failed\n");
        return;
    }
    u64 start = now_ns(), last = start, gap = 0, passes = 0, words = 0, undone[2] = { 0, 0 };
    for (;;) {
        for (int b = 0; b < 2; b++)
            if (passes % UI_FULL_EVERY == 0 || !ui_intact(m[b])) {
                u32 n = ui_refresh(m[b]);
                if (n) { words += n; if (passes) undone[b]++; }
            }
        passes++;
        u64 t = now_ns();
        if (t - last > gap) gap = t - last;
        last = t;
        if (t - start >= show_ns || passes >= MAX_PASSES) break;
        sleep_ns(PERIOD_NS);
    }
    u64 took = now_ns() - start;
    sys_munmap(m[0], OSD_BYTES);
    sys_munmap(m[1], OSD_BYTES);
    puts_("DONE: message shown "); putnum(took / 1000000ULL); puts_(" ms ("); putnum(passes); puts_(" passes, camera repaints undone ");
    putnum(undone[0]); puts_("/"); putnum(undone[1]); puts_(", "); putnum(words); puts_(" words written, longest poll gap ");
    putnum(gap / 1000ULL); puts_(" us); nothing written back: the camera's next repaint clears the box ");
    putx(osd_phys[0]); puts_(" "); putx(osd_phys[1]); puts_("\n");
}

static void run(void)
{
    i64 fd = sys_open(RESULT_PATH, F_NEW, 0600);
    if (fd < 0) return;
    out_fd = (int)fd;
    puts_("fx2read fx2msg_v4 osdmsg for ILME-FX2 1.01; writes only the screen overlay\n");
    level();
    puts_("== done\n");
    sys_close((int)fd);
    out_fd = -1;
}

__attribute__((constructor)) static void fx2msg_ctor(void) { run(); }
