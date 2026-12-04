/* dsqmenu_pp: the code block behind the De-Squeeze Display menu item on the A7C II menu branch (the FX2 1.01's appFw.so now; the A7C II
 * becomes a build entry of build/build_dsqmenu_pp.py later). Built by build/build_dsqmenu_pp.py, which writes pool.h for one build;
 * modding/FX2_PORT_DSQMENU.md.
 *
 * The A7 IV's dsqmenu_v7 (build/dsqmenu_v7/menu.c, modding/DSQMENU_V7.md) ported, same nine states and the same n/d:
 *   0 3:2 (fill)   1 2:1   2 2.25:1   3 2.4:1   4 2.55:1   (letterbox)   5 1.33V   6 1.5V   7 1.6V   8 1.7V   (pillarbox, a lens turned 90 degrees)
 * one setting for movie and stills (system modes 3 and 2), greyed in any other mode; the getter shows the state of the mode the camera is in
 * (movie: line B; stills: the constants SK). What is not the A7 IV's:
 *   lines    every coprocessor word at the build's own address (pool.h), checked against its cpapp-b.bin and its fit and ratio functions run
 *            in Unicorn. Line B is the branch's conditional form (`it eq; moveq.w lr, #n` / `it eq; moveq r0, #d`: the ratio function takes
 *            100/235 instead when a flag argument is set, which this block leaves alone). A word pair that straddles two 64-byte lines is two
 *            descriptors (one word each). There is no C3 routine on this body: the block alone writes the movie lines; the screen step (on
 *            the FX2 lcd32dsq_fx2_v1) leaves line A and the frame entries in the 3:2 state, so without it line A holds no state and the movie
 *            lines are refused (the stills lines do not depend on it).
 *   native   Sony's own De-Squeeze Display is shown on this body; while it is on, the coprocessor lays the picture out with its de-squeeze
 *            calculator instead of the ratio function these lines are in. The commit therefore first brings Sony's setting to Off with Sony's
 *            own leaf getter and commit (the stock callbacks of the leaf this block replaces), called as the menu calls them, the commit with
 *            the alias of Sony's Off row. Their first eight code words are checked first (nothing is called when one differs).
 *   rows     rows are 0xb8 bytes in the data segment; their condition and inhibit functions are pointers. The block has a fifth entry, the
 *            condition of the borrowed rows (always 1). Labels are written into the rows in the data segment through /proc/self/mem.
 * The block's header is first; the builder writes the entry offsets and the rows offset; the helper writes base and data.
 *
 * Freestanding and position independent: no relocations, no data section (pool.h holds only numbers and fixed char arrays).
 */
typedef unsigned long u64;
typedef unsigned int u32;
typedef unsigned short u16;

typedef void *(*dlsym_t)(void *handle, const char *name);
typedef u32 *(*mode_t_)(void);
typedef void (*layout_t)(void *in, void *out);
typedef u64 (*alloc_t)(u32 size, u32 *handle);
typedef u64 (*free_t)(u32 handle);
typedef u32 (*xfer_t)(u32 dir, u64 src, u64 dst, u32 size);
typedef int (*mktext_t)(void *table, const char *text, void *record_ptr);
typedef u32 (*sget_t)(void);
typedef void (*scommit_t)(u32 alias);

struct desc { u32 line; unsigned char base, ng, ncand, nw; u16 g, c; };
struct label { u32 row, text, help; char s[12]; };     /* a row (virtual address in appFw), its file's text and help ids, the label */
#include "pool.h"      /* MAGIC, the appFw / libObj offsets, STATES, NLABELS, NDESC, D_*, POOL[], DESC[], ALIAS[], LABELS[], G_*[] */

struct hdr {
    u32 magic, version;
    u64 base;                  /* load base of appFw.so in this process (helper) */
    u64 data;                  /* address of the data page (helper) */
    u32 e_avail, e_get, e_set, e_commit, rows, nrows;
    u32 e_cond, pad[3];
};
/* the data page: staged, gets, commits, last; label (0 not tried, 9 in progress, 1 done, 2 libObj not found or not the expected code, 3 no
 * record made, 4 a row not as expected, 5 a write failed), the first label's id; native: the last Sony-setting step (0 already Off, 1 turned
 * Off, 2 Sony's code not as expected, 3 still on after its commit, 4 not tried: refused), natives: how often it turned Sony's setting Off;
 * the RecordPtrs (two words each), never released */
struct data { u32 staged, gets, commits, last, label, label_id, native, natives; u64 rec[2 * NLABELS]; };

__attribute__((section(".text.0hdr"), used)) static const volatile struct hdr H = { MAGIC, 1, 0, 0, 0, 0, 0, 0, 0, 0, 0, { 0, 0, 0 } };

#define FN(type, addr) ((type)(H.base + (addr)))
#define DATA() ((volatile struct data *)H.data)

#define NONE 99u
#define ANY 98u
#define READ 97u

static inline long sc1(long n, long a)
{
    register long x8 __asm__("x8") = n, x0 __asm__("x0") = a;
    __asm__ volatile("svc #0" : "+r"(x0) : "r"(x8) : "memory", "cc");
    return x0;
}
static inline long sc2(long n, long a, long b)
{
    register long x8 __asm__("x8") = n, x0 __asm__("x0") = a, x1 __asm__("x1") = b;
    __asm__ volatile("svc #0" : "+r"(x0) : "r"(x8), "r"(x1) : "memory", "cc");
    return x0;
}
static inline long sc3(long n, long a, long b, long c)
{
    register long x8 __asm__("x8") = n, x0 __asm__("x0") = a, x1 __asm__("x1") = b, x2 __asm__("x2") = c;
    __asm__ volatile("svc #0" : "+r"(x0) : "r"(x8), "r"(x1), "r"(x2) : "memory", "cc");
    return x0;
}
static inline long sc4(long n, long a, long b, long c, long d)
{
    register long x8 __asm__("x8") = n, x0 __asm__("x0") = a, x1 __asm__("x1") = b, x2 __asm__("x2") = c, x3 __asm__("x3") = d;
    __asm__ volatile("svc #0" : "+r"(x0) : "r"(x8), "r"(x1), "r"(x2), "r"(x3) : "memory", "cc");
    return x0;
}
static inline long sc6(long n, long a, long b, long c, long d, long e, long f)
{
    register long x8 __asm__("x8") = n, x0 __asm__("x0") = a, x1 __asm__("x1") = b, x2 __asm__("x2") = c;
    register long x3 __asm__("x3") = d, x4 __asm__("x4") = e, x5 __asm__("x5") = f;
    __asm__ volatile("svc #0" : "+r"(x0) : "r"(x8), "r"(x1), "r"(x2), "r"(x3), "r"(x4), "r"(x5) : "memory", "cc");
    return x0;
}

struct ctx { xfer_t xfer; u64 phys; volatile u32 *buf; };

__attribute__((noinline)) static u32 rd(const struct ctx *c, u64 line)
{
    for (u32 k = 0; k < 16; k++) c->buf[k] = 0xeeeeeeeeu;
    return c->xfer(0, line, c->phys, 64);
}

/* One coprocessor line: its guards must hold; the candidate it holds now (want: that one only, or ANY) is found; if next is a state, that
 * state's words are written, read back and compared. Returns the candidate found (next == NONE), next, or NONE. */
__attribute__((noinline)) static u32 upd(const struct ctx *c, u32 d, u32 want, u32 next)
{
    const struct desc *D = &DESC[d];
    const u32 *g = POOL + D->g, *cand = POOL + D->c;
    volatile u32 *w = c->buf + D->base;
    u32 nw = D->nw, m = NONE;
    if (rd(c, D->line)) return NONE;
    for (u32 k = 0; k < D->ng; k++)
        if (w[(int)g[2 * k]] != g[2 * k + 1]) return NONE;
    for (u32 k = 0; k < D->ncand && m == NONE; k++) {
        u32 same = want == ANY || want == k;
        for (u32 i = 0; i < nw; i++)
            if (w[i] != cand[k * nw + i]) same = 0;
        if (same) m = k;
    }
    if (m == NONE || next == NONE) return m;
    cand += next * nw;
    for (u32 i = 0; i < nw; i++) w[i] = cand[i];
    if (c->xfer(1, c->phys, D->line, 64) || rd(c, D->line)) return NONE;
    for (u32 i = 0; i < nw; i++)
        if (w[i] != cand[i]) return NONE;
    return next;
}

static u32 sysmode(void)
{
    u32 *m = FN(mode_t_, APPFW_SYSTEM_MODE)();
    return m ? *m : 0;
}

/* The stills lines from state s to state t (s != t, both states), as dsqmenu_v7: first every required line is read and checked (guards, and
 * a known candidate: any on SS, SF, SJ, so a half-written earlier attempt is finished; s on SK): one not as expected and nothing is written.
 * Turning on (t != 0): SF, SK, the ST entries, then the switches SJ and SS; turning off (t == 0): the switches first.
 * Returns 1 when every required word is written, 2 when some were, 0 when none. */
__attribute__((noinline)) static u32 stills(const struct ctx *c, u32 s, u32 t)
{
    u32 n = 0;
    for (u32 d = D_SS; d <= D_SJ; d++)
        if (upd(c, d, d == D_SK ? s : ANY, NONE) == NONE) return 0;
    if (!t) {
        if (upd(c, D_SS, ANY, 0) == NONE) return n;
        n = 2;
        if (upd(c, D_SJ, ANY, 0) == NONE) return n;
    }
    if (upd(c, D_SF, ANY, t) == NONE) return n;
    n = 2;
    if (upd(c, D_SK, s, t) == NONE) return n;
    for (u32 d = D_ST0; d <= D_STLAST; d++)
        upd(c, d, ANY, t);
    if (t && (upd(c, D_SJ, ANY, t) == NONE || upd(c, D_SS, ANY, t) == NONE)) return n;
    return 1;
}

/* READ: the state now of the mode the camera is in (movie: line B; stills: SK), nothing written. Otherwise the state `target` for both:
 * the movie lines A and B from the movie state now, then its frame tables (best effort); the stills lines from the stills state now; then
 * one fresh layout if anything was written. Returns the state now (READ), target when the current mode's lines hold it, or NONE. */
__attribute__((noinline)) static u32 lines(u32 target)
{
    static const char s_alloc[] = "_Z9dmm_allocjPj", s_free[] = "_Z8dmm_freej", s_xfer[] = "sen_dma_transfer";
    static const char s_mem[] __attribute__((aligned(8))) = "/dev/mem";
    struct ctx c;
    dlsym_t dl = FN(dlsym_t, APPFW_DLSYM);
    alloc_t alloc = (alloc_t)dl(0, s_alloc);
    free_t dfree = (free_t)dl(0, s_free);
    c.xfer = (xfer_t)dl(0, s_xfer);
    if (!alloc || !dfree || !c.xfer) return NONE;
    u32 handle = 0;
    u64 phys = c.phys = alloc(4096, &handle);
    if (!phys) return NONE;
    u32 out = NONE, wrote = 0;
    if (!(phys & 0x3f) && phys >= 0x400000000UL && phys + 4096 <= 0x500000000UL) {
        long fd = sc3(56, -100, (long)s_mem, 2 | 0x101000);              /* openat(AT_FDCWD, "/dev/mem", O_RDWR | O_SYNC) */
        if (fd >= 0) {
            u64 lead = phys & 0xfff, maplen = (lead + 4096 + 0xfff) & ~0xfffUL;
            long m = sc6(222, 0, (long)maplen, 3, 1, fd, (long)(phys - lead));    /* mmap(0, len, READ|WRITE, SHARED, fd, page) */
            if ((m & 0xfff) == 0 && (unsigned long)m < 0xfffffffffffff000UL) {
                c.buf = (volatile u32 *)(m + (long)lead);
                u32 movie = sysmode() == 3;
                u32 now_m = upd(&c, D_B, ANY, NONE), now_s = upd(&c, D_SK, ANY, NONE);
                if (target == READ) out = movie ? now_m : now_s;
                else {
                    u32 ok_m = 0, ok_s = 0;
                    if (now_m < STATES) {
                        if (now_m == target) ok_m = 1;                    /* already there: nothing written */
                        else if (upd(&c, D_A, now_m, target) != NONE && upd(&c, D_B, now_m, target) != NONE) {
                            ok_m = 1;
                            wrote = 1;
                            for (u32 t = D_T0; t <= D_TLAST; t++)
                                upd(&c, t, ANY, target);
                        }
                    }
                    if (now_s < STATES) {
                        if (now_s == target) ok_s = 1;
                        else {
                            u32 r = stills(&c, now_s, target);
                            if (r) wrote = 1;
                            ok_s = r == 1;
                        }
                    }
                    if (movie ? ok_m : ok_s) out = target;
                }
                sc2(215, m, (long)maplen);                                /* munmap */
            }
            sc1(57, fd);                                                  /* close */
        }
    }
    dfree(handle);
    __asm__("" : "+r"(wrote));
    if (wrote) {                                                         /* a layout only when the picture lines changed */
        volatile u32 io[16];
        for (u32 k = 0; k < 16; k++) io[k] = 0;
        FN(layout_t, APPFW_VDF_LAYOUT)((void *)io, (void *)(io + 12));
    }
    return out;
}

/* The labels: one runtime text record per entry (libObj's own maker), each id written into its row's text and help. Returns the label code. */
__attribute__((noinline)) static u32 label_make(void)
{
    static const char s_inst[] = "_ZN2ux6resmgr15ResourceManager15sys_getInstanceEv";
    static const char s_pm[] __attribute__((aligned(8))) = "/proc/self/mem";
    volatile struct data *d = DATA();
    u64 a = (u64)FN(dlsym_t, APPFW_DLSYM)(0, s_inst);
    u64 lb = a - LIBOBJ_INST;
    if (!a || (lb & 0xfff)) return 2;
    for (u32 k = 0; k < 7; k++)
        if (((const volatile u32 *)(lb + LIBOBJ_INST))[k] != G_INST[k]) return 2;
    for (u32 k = 0; k < 8; k++)
        if (((const volatile u32 *)(lb + LIBOBJ_MKTEXT))[k] != G_MKTEXT[k]) return 2;
    u64 impl = *(const volatile u64 *)(lb + LIBOBJ_IMPL);
    u64 table = impl ? *(const volatile u64 *)(impl + 0x20) : 0;
    if (!table) return 3;
    for (u32 k = 0; k < NLABELS; k++) {                                  /* every row as expected before anything is made or written */
        u64 row = H.base + LABELS[k].row;
        u32 t = *(const volatile u32 *)(row + 8), h = *(const volatile u32 *)(row + 0x10);
        if (!(t == LABELS[k].text || (t >> 24) == 1) || !(h == LABELS[k].help || (h >> 24) == 1)) return 4;
    }
    long fd = sc3(56, -100, (long)s_pm, 2);                                 /* openat(AT_FDCWD, "/proc/self/mem", O_RDWR) */
    if (fd < 0) return 5;
    u32 code = 1;
    for (u32 k = 0; k < NLABELS && code == 1; k++) {
        int id = ((mktext_t)(lb + LIBOBJ_MKTEXT))((void *)table, LABELS[k].s, (void *)&d->rec[2 * k]);
        if (id == -1 || ((u32)id >> 24) != 1) { code = 3; break; }
        if (!k) d->label_id = (u32)id;
        volatile u32 v = (u32)id;
        u64 row = H.base + LABELS[k].row;
        if (sc4(68, fd, (long)&v, 4, (long)(row + 8)) != 4 || sc4(68, fd, (long)&v, 4, (long)(row + 0x10)) != 4) code = 5;
    }
    sc1(57, fd);
    return code;
}

/* Once, on the first call of any entry but the condition. */
static void label(void)
{
    volatile struct data *d = DATA();
    if (d->label) return;
    d->label = 9;
    d->label = label_make();
}

static u32 shooting(void)
{
    u32 m = sysmode();
    return m == 2 || m == 3;
}

/* Sony's own De-Squeeze Display to Off (see the head of this file): 0 it was Off, 1 turned Off, 2 Sony's getter or commit is not the file's
 * code (nothing called), 3 still on after Sony's commit. */
__attribute__((noinline)) static u32 native_off(void)
{
    for (u32 k = 0; k < 8; k++)
        if (((const volatile u32 *)(H.base + SONY_GET))[k] != G_SGET[k] || ((const volatile u32 *)(H.base + SONY_COMMIT))[k] != G_SCOMMIT[k])
            return 2;
    if (!FN(sget_t, SONY_GET)()) return 0;
    FN(scommit_t, SONY_COMMIT)(OFF_ALIAS);
    return FN(sget_t, SONY_GET)() ? 3 : 1;
}

/* +0xa8 and the nine rows' inhibit functions (+0x98): nonzero greys. Movie and stills; greyed in any other mode. */
u32 dsq_avail(void)
{
    label();
    return !shooting();
}

/* +0x58 of the six borrowed rows: the row is shown (Sony's own rows use a function that returns 1). */
u32 dsq_cond(void)
{
    return 1;
}

/* +0x78: the value staged while browsing, else the state the coprocessor holds now. */
u32 dsq_get(void)
{
    volatile struct data *d = DATA();
    label();
    u32 s = d->staged;
    d->gets++;
    if (s) return s - 1;
    u32 now = lines(READ);
    d->last = now;
    return now < STATES ? now : 0;
}

/* +0x80: the menu stages the browsed value. */
void dsq_set(u32 raw)
{
    label();
    if (raw < STATES) DATA()->staged = raw + 1;
}

/* +0x88: the confirmed row's alias -> the state, written for movie and stills (in either of the two modes), after Sony's own setting is
 * brought to Off. The native apply ignores the result; the stage is always cleared. */
u32 dsq_commit(u32 alias)
{
    volatile struct data *d = DATA();
    label();
    u32 t = NONE;
    for (u32 k = 0; k < STATES; k++)
        if (ALIAS[k] == alias) t = k;
    d->staged = 0;
    d->commits++;
    if (t >= STATES || !shooting()) {
        d->native = 4;
        return 0;
    }
    u32 n = native_off();
    d->native = n;
    if (n == 1) d->natives++;
    u32 r = lines(t);
    d->last = r;
    return r == t;
}
