/*
 * s25hevc (2026-11-28): the STATUS / REMAINING-TIME copy of the XAVC S 4K 4:2:2 10-bit VideoParamComb (VPC):
 *   appFw+0x390890c   mov w0,#2  ->  mov w0,#7
 * in infra_wrapper_mpr::detail::convert2MovieMainParams (0x390830c, 0x2c28 bytes), which only mpr_GetMovieRecStatus and
 * mpr_GetMovieRemain call. Alone it does NOT change the recorded codec: on a PAL FX2 it left the files AVC and the REC button needed
 * several presses to stop (status and record disagreed). The record path's VPC is rdhevc.c; use both together (plans s4khevc /
 * og57hevc) so everything says VPC 7. VPC 2 = {AVC, 3840x2160, 4:2:2, 10-bit, Long}; 7 = the same with HEVC.
 *
 * Writes nothing unless EVERY guard holds: SHA-256 of convert2MovieMainParams with the one word read as stock equals the 1.01 value;
 * the word holds the expected value; /proc/self/maps shows the range in appFw.so's code mapping (r-x). The word is changed with
 * its page made rwx (never without exec) and the caches cleaned + invalidated for it. restore (-DHS_MODE=0) puts mov w0,#2 back.
 * A battery pull also restores the stock code.
 */
#define FX2READ_NO_CTOR
#pragma clang diagnostic push
#pragma clang diagnostic ignored "-Wunused-function"   /* fx2read.c's own run() is unused when we supply our own constructor */
#include "fx2read.c"
#pragma clang diagnostic pop
#ifndef HS_MODE
#error "build with -DHS_MODE=1 (apply) or -DHS_MODE=0 (restore)"
#endif
#define NR_mprotect 226
#define OFF_VPC    0x390890cUL            /* convert2MovieMainParams: the S 4K 4:2:2-10bit VideoParamComb store value */
#define VPC_STOCK  0x52800040U            /* mov w0, #2  (VideoParamComb 2 = AVC 4:2:2 10-bit) */
#define VPC_NEW    0x528000e0U            /* mov w0, #7  (VideoParamComb 7 = HEVC 4:2:2 10-bit) */
#define CONV_OFF   0x390830cUL            /* infra_wrapper_mpr::detail::convert2MovieMainParams */
#define CONV_LEN   0x2c28UL
/* SHA-256 of convert2MovieMainParams [CONV_OFF, CONV_LEN) with the word at OFF_VPC read as VPC_STOCK (stock 1.01; from the 1.01 appFw.so). */
static const u8 conv_sha[32] = {234,98,113,240,167,89,123,75,201,247,255,19,196,242,71,213,83,100,63,249,138,102,224,184,218,166,208,217,102,232,196,105};
static u8 gbuf[CONV_LEN];
static int s_mapped(u64 va, u64 len, int want_code)
{
    /* Every byte of [va, va+len) must lie in matching maps lines. Writing a code page makes it a private copy and splits
     * appFw.so's mapping there, so after an apply the range spans several lines: walk them instead of wanting one. */
    u64 cur = va, stop = va + len;
    while (cur < stop) {
        const char *p = maps, *end = maps + maps_len;
        int hit = 0;
        while (p < end) {
            const char *line = p, *q = p;
            while (p < end && *p != '\n') p++;
            u64 n = (u64)(p - line);
            if (p < end) p++;
            u64 lo = hexval(&q); if (*q != '-') continue; q++;
            u64 hi = hexval(&q); if (*q != ' ') continue; q++;
            if (cur < lo || cur >= hi) continue;
            int own = ends_with(line, n, "/appFw.so"), anon = 1;
            for (u64 k = 0; k < n; k++) if (line[k] == '/' || line[k] == '[') anon = 0;
            int good = want_code ? (own && q[0] == 'r' && (q[1] == '-' || q[1] == 'w') && q[2] == 'x')
                                 : ((own || anon) && q[0] == 'r' && q[1] == 'w');
            if (!good) return 0;
            cur = hi; hit = 1;
            break;
        }
        if (!hit) return 0;
    }
    return 1;
}
static u32 rd32(u64 a) { return *(const volatile u32 *)a; }
static void wr32(u64 a, u32 v) { *(volatile u32 *)a = v; }
static void sync_insn(u64 a)
{
#ifndef HS_HOST_TEST
    __asm__ volatile("dc cvau, %0\n\tdsb ish\n\tic ivau, %0\n\tdsb ish\n\tisb" :: "r"(a) : "memory");
#else
    (void)a;
#endif
}
static int set_code(u64 a, u32 v)
{
    u64 pg = a & ~0xfffUL;
    if (sc(NR_mprotect, (i64)pg, 4096, 7, 0, 0, 0) != 0) return 0;              /* PROT_READ|PROT_WRITE|PROT_EXEC: private copy, exec kept */
    wr32(a, v);
    sync_insn(a);
    i64 r = sc(NR_mprotect, (i64)pg, 4096, 5, 0, 0, 0);                          /* back to PROT_READ|PROT_EXEC */
    return r == 0 && rd32(a) == v;
}
/* SHA of convert2MovieMainParams with the one changed word forced to stock, so the guard holds in both apply and restore modes. */
static int guard_ok(u64 base)
{
    const u8 *src = (const u8 *)(base + CONV_OFF);
    for (u64 i = 0; i < CONV_LEN; i++) gbuf[i] = src[i];
    u32 s = VPC_STOCK; for (int k = 0; k < 4; k++) gbuf[OFF_VPC - CONV_OFF + k] = (u8)(s >> (8 * k));
    struct sha sh; u8 dg[32];
    sha_init(&sh); sha_add(&sh, gbuf, CONV_LEN); sha_end(&sh, dg);
    return same(dg, conv_sha, 32);
}
static void show(u64 base, const char *when)
{
    puts_(when); puts_(": VPC store insn "); puthex((const u8 *)(base + OFF_VPC), 4); puts_("\n");
}
static void s_run(void)
{
    i64 fd = sys_open(RESULT_PATH, F_NEW, 0600);
    if (fd < 0) return;
    out_fd = (int)fd;
    puts_("fx2read fx2read_v5 s25hevc "); puts_(HS_MODE ? "apply" : "restore"); puts_(" for ILME-FX2 1.01; WRITES the camera application's RAM only (one code word)\n");
    maps_len = read_all("/proc/self/maps", maps, sizeof maps);
    puts_("== file /proc/self/maps\n"); put(maps, maps_len); puts_("\n== end "); putnum((i64)maps_len); puts_(" bytes\n");
    u64 base = mapped_at("/appFw.so", 0, 0, 0);
    int ok = base != 0;
    puts_("== s25hevc, appFw.so at "); putaddr(base); puts_("\n");
    if (ok && !s_mapped(base + CONV_OFF, CONV_LEN, 1)) { puts_("!! convert2MovieMainParams not in appFw.so code mapping\n"); ok = 0; }
    if (ok) { int g = guard_ok(base); puts_("guard convert2MovieMainParams "); puts_(g ? "SAME\n" : "DIFFERS\n"); if (!g) ok = 0; }
    if (ok && !s_mapped(base + OFF_VPC, 4, 1)) { puts_("!! VPC store insn not where expected\n"); ok = 0; }
    if (ok) {
        show(base, "before");
        u32 cur = rd32(base + OFF_VPC);
        if (HS_MODE) {
            if (cur != VPC_STOCK) { puts_("!! not stock (mov w0,#2); nothing written\n"); ok = 0; }
            else if (!set_code(base + OFF_VPC, VPC_NEW)) { puts_("!! VPC insn write failed (a battery pull restores the code)\n"); ok = 0; }
        } else {
            if (cur != VPC_NEW) { puts_("!! not applied (mov w0,#7); nothing written\n"); ok = 0; }
            else if (!set_code(base + OFF_VPC, VPC_STOCK)) { puts_("!! VPC insn restore failed (a battery pull restores the code)\n"); ok = 0; }
        }
        show(base, "after");
    }
    puts_(ok ? "VERDICT READY (written and read back)\n" : "VERDICT NOT READY (see above)\n");
    puts_("== done\n");
    sys_close((int)fd);
    out_fd = -1;
}
__attribute__((constructor)) static void s_ctor(void) { s_run(); }
