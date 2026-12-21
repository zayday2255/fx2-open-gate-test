/* fx2sample.c -- the v7 sampler as its own upload (option 3).
 *
 * Why this file exists: adding the sampler to fx2read.c makes the library 66,592 bytes, and
 * ct6_level1_run.py refuses anything over LIB_MAX = 65,520 (the Erlla client's one-upload-packet
 * bound). Dropping the per-sample table words and marking the sampler minsize/noinline brought it
 * to 66,592; the remaining cost is .text (+1,792), .rodata (+212) and .eh_frame (+360), and the
 * only way to remove .eh_frame is a flag change that would also change v6's own bytes (64,224 ->
 * 63,512), breaking the pinned toolchain proof. So the sampler ships as its own library: run the
 * normal v6 dump first, then this, in the same camera state.
 *
 * It reuses v6's coprocessor-read code paths exactly (cp_page / cp_bytes / the transfer buffer),
 * so there is still one DMA call site with direction constant 0. It writes only its result file.
 *
 * Reads (four pages, see prep/v7/SAMPLE_SPEC.md):
 *   0x01222000  0x00d85000  0x0190c000  0x019c4000
 * Per sample it prints a 15-byte hex blob: 1222d08(u8), cfc0, cfc4, cfc8, b8(u8), b9(u8).
 * The gate-2 tables at 0xd85f30/0xd85f60 are image data and appear in the first/last page dumps.
 */
#define RESULT_PATH "/tmp_wbshd/readcheck_result.txt"
#define CP_PAGE 4096U
/* v6's own bounds, from helper_fx2/fx2_expected.h:375-376. The first version of this file
 * used 0x108000..0x10000000, which both rejected pages v6 reads (anything below the image
 * base, e.g. the log area at 0xc0000) and accepted pages above v6's limit. */
#define CP_LO 0xc0000UL                    /* coprocessor addresses this file may read */
#define CP_HI 0x9b00000UL
#define RAM_LO 0x400000000UL
#define RAM_HI 0x500000000UL
#define TOTAL_CAP (1024 * 1024)

typedef unsigned char u8;
typedef unsigned int u32;
typedef unsigned long u64;
typedef long i64;

/* ------------------------------------------------------------------ system calls */
#define NR_openat 56
#define NR_close 57
#define NR_read 63
#define NR_write 64
#define NR_munmap 215
#define NR_mmap 222
#define NR_clock_gettime 113
#define NR_nanosleep 101
#define CLOCK_MONOTONIC 1
#ifdef FX2READ_HOST_TEST
i64 sc(i64 n, i64 a, i64 b, i64 c, i64 d, i64 e, i64 f);
#else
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
#endif
#define AT_FDCWD (-100)
#define F_RDONLY 0
/* v6's own flag (fx2read.c:69, used at :366 for the DMA buffer): O_RDONLY | O_SYNC. Without
 * O_SYNC the CPU keeps reading cached lines and every DMA'd page reads back stale, so a whole
 * sampling run can be invalid - which is exactly what happened in session 2. */
#define F_RDONLY_SYNC (0 | 0x101000)
#define F_NEW (1 | 0x40 | 0x80)            /* O_WRONLY | O_CREAT | O_EXCL */
static i64 sys_open(const char *p, int flags, int mode) { return sc(NR_openat, AT_FDCWD, (i64)p, flags, mode, 0, 0); }
static i64 sys_write(int fd, const void *b, u64 n) { return sc(NR_write, fd, (i64)b, (i64)n, 0, 0, 0); }
static i64 sys_close(int fd) { return sc(NR_close, fd, 0, 0, 0, 0, 0); }
static i64 sys_mmap_ro(int fd, u64 len, u64 off)
{
    i64 r = sc(NR_mmap, 0, (i64)len, 1 /* PROT_READ */, 1 /* MAP_SHARED */, fd, (i64)off);
    return (r < 0 && r > -4096) ? -1 : r;
}
static i64 sys_munmap(void *p, u64 len) { return sc(NR_munmap, (i64)p, (i64)len, 0, 0, 0, 0); }

/* The kernel writes two 64-bit fields; i64 is 32-bit on a 32-bit build, so be explicit. */
struct v7_timespec { long long sec; long long nsec; };
static i64 sys_clock_gettime(struct v7_timespec *ts) { return sc(NR_clock_gettime, CLOCK_MONOTONIC, (i64)ts, 0, 0, 0, 0); }
static i64 sys_nanosleep(const struct v7_timespec *ts) { return sc(NR_nanosleep, (i64)ts, 0, 0, 0, 0, 0); }

/* ------------------------------------------------------------------ output */
static int out_fd = -1;
static u64 out_total;
static u64 slen(const char *s) { u64 n = 0; while (s[n]) n++; return n; }
static void put(const void *b, u64 n)
{
    if (out_fd < 0 || out_total >= TOTAL_CAP) return;
    if (n > TOTAL_CAP - out_total) n = TOTAL_CAP - out_total;
    const u8 *p = b;
    while (n) {
        i64 w = sys_write(out_fd, p, n);
        if (w <= 0) { out_fd = -1; return; }
        p += w; n -= (u64)w; out_total += (u64)w;
    }
}
static void puts_(const char *s) { put(s, slen(s)); }
static void putnum(i64 v)
{
    char b[24]; int i = 0; int neg = v < 0;
    u64 u = neg ? (u64)(-v) : (u64)v;
    do { b[i++] = (char)('0' + u % 10); u /= 10; } while (u);
    if (neg) b[i++] = '-';
    char o[24]; int k = 0;
    while (i) o[k++] = b[--i];
    put(o, (u64)k);
}
static void puthex(const u8 *b, u64 n)
{
    static const char d[] = "0123456789abcdef";
    char line[128]; u64 k = 0;
    for (u64 i = 0; i < n; i++) {
        line[k++] = d[b[i] >> 4]; line[k++] = d[b[i] & 15];
        if (k == sizeof line) { put(line, k); k = 0; }
    }
    if (k) put(line, k);
}
static void putaddr(u64 v) { u8 b[8]; for (int i = 0; i < 8; i++) b[i] = (u8)(v >> (8 * i)); puthex(b, 8); }

/* ------------------------------------------------------------------ coprocessor reads */
extern u64 cam_dmm_alloc(u32 size, u32 *handle) __asm__("_Z9dmm_allocjPj");
extern u64 cam_dmm_free(u32 handle) __asm__("_Z8dmm_freej");
extern u32 sen_dma_transfer(u32 dir, u64 src, u64 dst, u32 size);   /* dir 0: coprocessor -> main memory */

static const u8 *cp_buf;
static u64 cp_phys;
static int cp_ok;

/* One page of coprocessor memory into the buffer. The only transfer call in this file; the
 * direction is the constant 0. */
static int cp_page(u32 page)
{
    if (!cp_ok) return 0;
    if (page & 0xfff || page < CP_LO || page >= CP_HI) { puts_("!! address outside the allowed range\n"); return 0; }
    u32 r = sen_dma_transfer(0, page, cp_phys, CP_PAGE);
    if (r) { puts_("!! transfer failed "); putnum(r); puts_(" at "); putaddr(page); puts_("; no further coprocessor reads\n"); cp_ok = 0; return 0; }
    return 1;
}

/* ------------------------------------------------------------------ the sampler */
#define V7_MAX_SAMPLES 400
#define V7_PERIOD_NS   5000000LL           /* 5 ms */
#define V7_CAP_NS      2000000000LL        /* 2 s total */
static const u32 v7_pages[] = { 0x01222000U, 0x00d85000U, 0x0190c000U, 0x019c4000U };
#define V7_NPAGES (sizeof v7_pages / sizeof v7_pages[0])

static u64 v7_now_ns(void)
{
    struct v7_timespec ts;
    if (sys_clock_gettime(&ts) < 0) return 0;
    return (u64)ts.sec * 1000000000ULL + (u64)ts.nsec;
}
static int v7_page(u32 page) { return cp_page(page); }   /* read into cp_buf */

/* A word from whichever of the four pages is currently in cp_buf; 0 if not that page. */
static u32 v7_rd32(u32 addr, u32 cur_page)
{
    if ((addr & ~0xfffU) != cur_page) return 0;
    const u8 *p = cp_buf + (addr - cur_page);
    return (u32)p[0] | (u32)p[1] << 8 | (u32)p[2] << 16 | (u32)p[3] << 24;
}
static u32 v7_rd8(u32 addr, u32 cur_page)
{
    if ((addr & ~0xfffU) != cur_page) return 0;
    return cp_buf[addr - cur_page];
}
static void v7_u32_bytes(u8 *b, u32 v) { b[0] = (u8)v; b[1] = (u8)(v >> 8); b[2] = (u8)(v >> 16); b[3] = (u8)(v >> 24); }

/* Everything the sample line needs, gathered while each page is in cp_buf. */
struct v7_sample { u32 b8_gate, c0, c4, c8, b8, b9; u32 h[V7_NPAGES]; };

/* FNV-1a over a page. Cheap, and it only has to tell pages apart - it is not a checksum for
 * integrity, it is a staleness probe: if two DIFFERENT coprocessor pages hash the same, the view
 * is cached and the run is worthless. */
static u32 v7_hash(const u8 *b)
{
    u32 h = 2166136261U;
    for (u32 i = 0; i < CP_PAGE; i++) { h ^= b[i]; h *= 16777619U; }
    return h;
}

static int v7_read_all(struct v7_sample *s, int dump_pages, const char *tag)
{
    for (u32 p = 0; p < V7_NPAGES; p++) {
        if (!v7_page(v7_pages[p])) return 0;
        u32 pg = v7_pages[p];
        s->h[p] = v7_hash(cp_buf);         /* staleness probe: different pages must hash differently */
        if (dump_pages) {
            puts_("samplepage "); puts_(tag); puts_(" "); putaddr(pg); puts_(" ");
            puthex(cp_buf, CP_PAGE); puts_("\n");
        }
        if (pg == 0x01222000U) s->b8_gate = v7_rd8(0x1222d08U, pg);
        if (pg == 0x0190c000U) {
            s->c0 = v7_rd32(0x190cfc0U, pg);
            s->c4 = v7_rd32(0x190cfc4U, pg);
            s->c8 = v7_rd32(0x190cfc8U, pg);
        }
        if (pg == 0x019c4000U) {
            s->b8 = v7_rd8(0x19c45b8U, pg);
            s->b9 = v7_rd8(0x19c45b9U, pg);
        }
    }
    return 1;
}

/* Print the four page hashes and say whether any two DIFFERENT pages are identical. Two
 * different coprocessor pages sharing a hash means the CPU is reading cached lines and the run
 * is invalid - the failure session 2 showed. */
static int v7_page_hashes(const struct v7_sample *s, u32 idx, const char *when)
{
    puts_("pages "); puts_(when); puts_(" "); putnum(idx); puts_(" ");
    for (u32 p = 0; p < V7_NPAGES; p++) { putaddr(v7_pages[p]); puts_(":"); puthex((const u8 *)&s->h[p], 4); puts_(" "); }
    for (u32 a = 0; a < V7_NPAGES; a++)
        for (u32 b = a + 1; b < V7_NPAGES; b++)
            if (s->h[a] == s->h[b]) {
                puts_("INVALID: pages identical ");
                putaddr(v7_pages[a]); puts_(" and "); putaddr(v7_pages[b]); puts_("\n");
                return 0;
            }
    puts_("ok\n");
    return 1;
}

static void sample_part(void)
{
    puts_("== sampler\n");
    u64 start = v7_now_ns();
    u64 total_read_ns = 0;
    u32 n_reads = 0, n = 0;
    int failed = 0, invalid = 0;

    for (n = 0; n < V7_MAX_SAMPLES && cp_ok; n++) {
        u64 t0 = v7_now_ns();
        if (n > 0 && t0 - start >= V7_CAP_NS) break;
        struct v7_sample s = { 0, 0, 0, 0, 0, 0, { 0, 0, 0, 0 } };
        if (!v7_read_all(&s, n == 0, "first")) { failed = 1; break; }
        n_reads += V7_NPAGES;
        if (n == 0) { u64 t1 = v7_now_ns(); total_read_ns = t1 - t0; }
        /* the staleness probe: first pass, every 50th, and the last */
        if (n == 0 || n % 50 == 0) {
            if (!v7_page_hashes(&s, n, "pass")) invalid = 1;
        }

        /* 15 bytes: 1222d08(u8), cfc0, cfc4, cfc8, b8(u8), b9(u8). */
        u8 blob[15];
        blob[0] = (u8)s.b8_gate;
        v7_u32_bytes(blob + 1, s.c0);
        v7_u32_bytes(blob + 5, s.c4);
        v7_u32_bytes(blob + 9, s.c8);
        blob[13] = (u8)s.b8;
        blob[14] = (u8)s.b9;
        puts_("s"); putnum(n); puts_(" "); putnum((i64)(t0 - start)); puts_(" ");
        puthex(blob, 15); puts_("\n");

        if (n + 1 < V7_MAX_SAMPLES) {
            u64 t1 = v7_now_ns();
            u64 spent = t1 - t0;
            if (t1 - start >= V7_CAP_NS) break;
            if (spent < (u64)V7_PERIOD_NS) {
                struct v7_timespec ts;
                u64 wait = (u64)V7_PERIOD_NS - spent;
                ts.sec = (long long)(wait / 1000000000ULL);
                ts.nsec = (long long)(wait % 1000000000ULL);
                sys_nanosleep(&ts);
            }
        }
    }
    if (n > 0 && !failed) {
        /* a final read, printed in full, and hashed once more */
        struct v7_sample sfin = { 0, 0, 0, 0, 0, 0, { 0, 0, 0, 0 } };
        if (v7_read_all(&sfin, 1, "last")) {
            n_reads += V7_NPAGES;
            if (!v7_page_hashes(&sfin, n, "last")) invalid = 1;
        }
    }
    puts_("sampler "); putnum(n); puts_(" samples, "); putnum(n_reads); puts_(" page reads, ");
    putnum((i64)(total_read_ns ? (i64)(total_read_ns / V7_NPAGES) : 0)); puts_(" ns first read, ");
    putnum((i64)(v7_now_ns() - start)); puts_(" ns total");
    if (failed) puts_(", stopped: a read failed");
    if (invalid) puts_(", INVALID: pages identical (cached view; is /dev/mem opened O_SYNC?)");
    puts_("\n");
}

/* ------------------------------------------------------------------ run */
static void run(void)
{
    i64 fd = sys_open(RESULT_PATH, F_NEW, 0600);
    if (fd < 0) return;                    /* the result exists, or there is no RAM disk */
    out_fd = (int)fd;
    out_total = 0;
    /* The kit's own check (fx2_run.py:331) requires a header starting with "fx2read " and
     * containing "ILME-FX2 1.01". */
    puts_("fx2read fx2sample_v7 sample for ILME-FX2 1.01; read-only\n");

    u32 handle = 0;
    cp_phys = cam_dmm_alloc(CP_PAGE, &handle);
    if (!cp_phys) { puts_("!! buffer allocation failed\n"); sys_close((int)fd); return; }
    i64 m = -1;
    u64 maplen = 0;                        /* kept in scope: the unmap length must be the mapped one */
    if ((cp_phys & 0x3f) || cp_phys < RAM_LO || cp_phys + CP_PAGE > RAM_HI) {
        puts_("!! buffer address not usable\n"); cam_dmm_free(handle); sys_close((int)fd); return;
    }
    i64 mfd = sys_open("/dev/mem", F_RDONLY_SYNC, 0);   /* O_SYNC, as v6:366: uncached view of the buffer */
    if (mfd >= 0) {
        u64 lead = cp_phys & 0xfff;
        maplen = (lead + CP_PAGE + 0xfff) & ~0xfffUL;    /* 8 KiB when cp_phys is not page-aligned */
        m = sys_mmap_ro((int)mfd, maplen, cp_phys - lead);
        sys_close((int)mfd);
        if (m != -1) { cp_buf = (const u8 *)m + lead; cp_ok = 1; }
    }
    if (!cp_ok) puts_("!! /dev/mem or mmap failed; nothing sampled\n");
    else sample_part();

    puts_("== done\n");
    if (m != -1) sys_munmap((void *)m, maplen);    /* the length that was mapped, not a recomputed one */
    cam_dmm_free(handle);
    sys_close((int)fd);
    out_fd = -1;
}

#ifndef FX2READ_NO_CTOR
__attribute__((constructor)) static void fx2sample_ctor(void) { run(); }
#endif
