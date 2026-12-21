/* fx2boot_ui.h -- Sony-native drawing for the loader's on-screen messages (X27 box, X31 hold chip). (2026-12-10, LOCAL;
 * FX2_Report/emu/og69/osd/native/FINDINGS_NATIVE.md)
 *
 * The look is the camera's own: its UI font (Univers OTS-SJ, squeezed 0.78 in the buffer as the camera draws it), its icon font, and
 * its colour table (share/app/color_cmn.uxc): text #dddddd, orange #dd5500, panels in black with alpha (0x99 / 0xcc).
 * The overlay: two 640x480 RGBA4444 buffers (R in the top nibble, alpha in the low one); the screen shows buffer column
 * (x + 128) mod 640 at screen column x. A box is laid out in SCREEN pixels with x0 and w multiples of 4, so every 8-byte word of it
 * is 4 pixels of one buffer row and never straddles the buffer edge (screen 512 = buffer 0).
 *
 * The glitch fix (2026-12-10): only the box's own words are ever written; nothing is saved or written back (the camera repaints its
 * whole overlay every ~130-310 ms, so the box is gone within one repaint after the last refresh); each poll checks 3 sentinel words
 * per box row in each buffer and rewrites the box (only the words that differ) when any of them is not the box's, plus a full compare
 * every UI_FULL_EVERY polls.
 * Freestanding: no library call; the ring uses a float atan approximation (aarch64 FP instructions only). */
#define UI_OSD_W 640U
#define UI_SCREEN_X0 128U
#define UI_MAX_W 600U
#define UI_MAX_H 120U
#define UI_FULL_EVERY 25U

struct ui_glyph { unsigned short off; unsigned char w, h; signed char dx; unsigned char dy; unsigned short adv; };
#include "fx2boot_ui_font.h"

struct ui_font { const struct ui_glyph *g; const u8 *d; u32 line; };
static const struct ui_font UI_T = { ui_t_g, ui_t_d, UI_T_LINE }, UI_S = { ui_s_g, ui_s_d, UI_S_LINE };

/* colours: 4-bit r, g, b */
#define UI_TEXT 0xdU, 0xdU, 0xdU
#define UI_ORANGE 0xdU, 0x5U, 0x0U
#define UI_TRACK 0x4U, 0x4U, 0x4U

static u16 ui_img[UI_MAX_W * UI_MAX_H] __attribute__((aligned(8)));
static u32 ui_x0, ui_y0, ui_w, ui_h;            /* the box, in screen pixels */

static __attribute__((unused)) void ui_panel(u32 x0, u32 y0, u32 w, u32 h, u32 alpha)
{
    ui_x0 = x0; ui_y0 = y0; ui_w = w; ui_h = h;
    for (u32 i = 0; i < w * h; i++) ui_img[i] = (u16)(alpha & 15U);
}
/* paint colour (r,g,b) with coverage cov 0..15 over a pixel (straight alpha, "over") */
static void ui_over(u32 x, u32 y, u32 cov, u32 r, u32 g, u32 b)
{
    if (!cov || x >= ui_w || y >= ui_h) return;
    u16 *p = &ui_img[y * ui_w + x];
    u32 a = *p & 15U, pr = *p >> 12, pg = (*p >> 8) & 15U, pb = (*p >> 4) & 15U;
    u32 keep = a * (15U - cov);                      /* /15 */
    u32 A = cov * 15U + keep;                        /* x15 */
    if (!A) return;
    u32 R = (r * cov * 15U + pr * keep + A / 2) / A, G = (g * cov * 15U + pg * keep + A / 2) / A, B = (b * cov * 15U + pb * keep + A / 2) / A;
    *p = (u16)((R << 12) | (G << 8) | (B << 4) | ((A + 7U) / 15U));
}
static __attribute__((unused)) u32 ui_width(const struct ui_font *f, const char *s)
{
    u32 a = 0;
    for (; *s; s++) if (*s >= 32 && *s < 127) a += f->g[*s - 32].adv;
    return (a + 15U) / 16U;
}
static void ui_glyph_at(const struct ui_glyph *g, const u8 *d, i64 px, i64 top, u32 r, u32 gg, u32 b)
{
    for (u32 y = 0; y < g->h; y++)
        for (u32 x = 0; x < g->w; x++) {
            u32 i = y * g->w + x, v = d[g->off + i / 2U];
            u32 cov = (i & 1U) ? (v & 15U) : (v >> 4);
            i64 X = px + g->dx + (i64)x, Y = top + g->dy + (i64)y;
            if (X >= 0 && Y >= 0) ui_over((u32)X, (u32)Y, cov, r, gg, b);
        }
}
/* text with its pen at x (box pixels) and its line top at y; returns the pen after it */
static __attribute__((unused)) u32 ui_text(const struct ui_font *f, u32 x, u32 y, const char *s, u32 r, u32 g, u32 b)
{
    u32 pen = x * 16U;
    for (; *s; s++) {
        if (*s < 32 || *s >= 127) continue;
        const struct ui_glyph *gl = &f->g[*s - 32];
        ui_glyph_at(gl, f->d, (i64)((pen + 8U) / 16U), (i64)y, r, g, b);
        pen += gl->adv;
    }
    return (pen + 15U) / 16U;
}
static __attribute__((unused)) void ui_icon_warn(u32 x, u32 y)
{
    ui_glyph_at(&ui_i_g[0], ui_i_d, (i64)x, (i64)y, UI_ORANGE);
}
static __attribute__((unused)) u32 ui_icon_width(void) { return (ui_i_g[0].adv + 15U) / 16U; }

/* clockwise angle from 12 o'clock as a fraction of a turn (0..1); |error| < 0.0015 turn */
static float ui_turn(float dx, float dy)
{
    float ax = dx < 0 ? -dx : dx, ay = dy < 0 ? -dy : dy;
    float mn = ax < ay ? ax : ay, mx = ax < ay ? ay : ax;
    if (mx == 0.0f) return 0.0f;
    float a = mn / mx, s = a * a;
    float t = ((-0.0464964749f * s + 0.15931422f) * s - 0.327622764f) * s * a + a;   /* atan(a), radians, 0..pi/4 */
    if (ay > ax) t = 1.57079637f - t;                 /* angle from the x axis in the first quadrant */
    /* screen: x right, y down; clockwise from 12 o'clock */
    float q;
    if (dx >= 0 && dy < 0) q = 1.57079637f - t;       /* top right */
    else if (dx >= 0) q = 1.57079637f + t;            /* bottom right */
    else if (dy >= 0) q = 4.71238898f - t;            /* bottom left */
    else q = 4.71238898f + t;                         /* top left */
    return q * 0.159154943f;
}
/* the loading ring: centre (cx, cy) and radius in SCREEN pixels (squeezed 0.78 in x like the text, so it is round on the screen),
 * a grey track and an orange arc from 12 o'clock clockwise to frac (0..1); 4x4 samples per pixel */
static __attribute__((unused)) void ui_ring(float cx, float cy, float r, float th, float frac)
{
    float ro = r, ri = r - th;
    u32 x0 = (u32)(cx - ro * 0.78f - 1.0f), x1 = (u32)(cx + ro * 0.78f + 2.0f), y0 = (u32)(cy - ro - 1.0f), y1 = (u32)(cy + ro + 2.0f);
    for (u32 y = y0; y < y1; y++)
        for (u32 x = x0; x < x1; x++) {
            u32 on = 0, in = 0;
            for (u32 sy = 0; sy < 4; sy++)
                for (u32 sx = 0; sx < 4; sx++) {
                    float dx = ((float)x + ((float)sx + 0.5f) / 4.0f - cx) / 0.78f, dy = (float)y + ((float)sy + 0.5f) / 4.0f - cy;
                    float d2 = dx * dx + dy * dy;
                    if (d2 > ro * ro || d2 < ri * ri) continue;
                    in++;
                    if (ui_turn(dx, dy) < frac) on++;
                }
            if (in) ui_over(x, y, (in * 15U + 8U) / 16U, UI_TRACK);
            if (on) ui_over(x, y, (on * 15U + 8U) / 16U, UI_ORANGE);
        }
}

/* ---- the overlay side: whole 8-byte words of the box only */
static volatile u64 *ui_word(i64 base, u32 y, u32 w)
{
    u32 col = (ui_x0 + w * 4U + UI_SCREEN_X0) % UI_OSD_W;
    return (volatile u64 *)(base + (i64)(((ui_y0 + y) * UI_OSD_W + col) * 2U));
}
static u64 ui_want(u32 y, u32 w) { return *(const u64 *)&ui_img[y * ui_w + w * 4U]; }
/* 1 = the 3 sentinel words of every row hold the box */
static __attribute__((unused)) int ui_intact(i64 base)
{
    u32 nw = ui_w / 4U;
    for (u32 y = 0; y < ui_h; y++) {
        u32 s[3] = { 0, nw / 2U, nw - 1U };
        for (u32 k = 0; k < 3; k++) if (*ui_word(base, y, s[k]) != ui_want(y, s[k])) return 0;
    }
    return 1;
}
/* compare the whole box; rewrite only the words that differ; returns how many */
static __attribute__((unused)) u32 ui_refresh(i64 base)
{
    u32 n = 0, nw = ui_w / 4U;
    for (u32 y = 0; y < ui_h; y++)
        for (u32 w = 0; w < nw; w++) {
            volatile u64 *p = ui_word(base, y, w);
            u64 want = ui_want(y, w);
            if (*p != want) { *p = want; n++; }
        }
    return n;
}
