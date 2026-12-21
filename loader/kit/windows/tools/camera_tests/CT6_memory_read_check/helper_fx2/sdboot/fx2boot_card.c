/* fx2cardprobe.c -- READ-ONLY probe of the memory card's raw block nodes on the FX2 (FX2 1.01). (2026-12-08, LOCAL draft; FX2_Report/emu/og69/sdsettings/probe)
 *
 * Why: a loader that takes its settings from a file on the card has to read the card itself. Linux never mounts the card and the kernel
 * has no exFAT (sdsettings/FINDINGS_SDSETTINGS.md), but Sony's mmc_drv.ko makes two block nodes: /dev/mmcb (whole card) and /dev/mmcb1
 * (first partition). This probe answers, on the camera: do the nodes open and read; what the card's MBR and exFAT boot sector say; can
 * the root directory be walked (following the FAT); and is there a folder FX2BOOT with a file SETTINGS.TXT, whose first 4 KiB it prints.
 *
 * Loaded into im.elf like the kit's dump (constructor). It writes ONE file, the kit's result file, created new (O_EXCL). On the card it
 * makes only openat(O_RDONLY), pread64 of whole 4096-byte blocks at 4096-aligned offsets, lseek(SEEK_END) for the size, and close.
 * Other calls: newfstatat (node type and number), read of /proc/partitions, clock_gettime (read times), write (the result file only).
 * No imports. At most MAX_BLOCKS blocks (8 MiB) are read from the card in all.
 * Output (text, < 64 KiB): see the "==" sections below; every number is decimal unless named hex. */
#ifndef RESULT_PATH                             /* the loader's power-on build X29 sets its own report file (build_cardprobe.sh X29) */
#define RESULT_PATH "/tmp_wbshd/readcheck_result.txt"
#endif
#ifndef WHO
#define WHO "cardprobe"
#endif
#define TOTAL_CAP (64 * 1024)
#define BLK 4096U
#define MAX_BLOCKS 2048U
#define MAX_DIR_CLUSTERS 64U
#define MAX_DIR_ENTRIES 512U
#define TEXT_MAX 4096U

typedef unsigned char u8;
typedef unsigned short u16;
typedef unsigned int u32;
typedef unsigned long u64;
typedef long i64;

#define NR_openat 56
#define NR_close 57
#define NR_lseek 62
#define NR_read 63
#define NR_write 64
#define NR_pread64 67
#define NR_newfstatat 79
#define NR_clock_gettime 113
#define AT_FDCWD (-100)
#define F_RDONLY 0
#define F_NEW (1 | 0x40 | 0x80)                 /* O_WRONLY | O_CREAT | O_EXCL */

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
static i64 sys_pread(int fd, void *b, u64 n, u64 off) { return sc(NR_pread64, fd, (i64)b, (i64)n, (i64)off, 0, 0); }
static i64 sys_close(int fd) { return sc(NR_close, fd, 0, 0, 0, 0, 0); }
static i64 sys_size(int fd) { return sc(NR_lseek, fd, 0, 2 /* SEEK_END */, 0, 0, 0); }
static u64 now_us(void)
{
    i64 ts[2] = { 0, 0 };
    sc(NR_clock_gettime, 1 /* CLOCK_MONOTONIC */, (i64)ts, 0, 0, 0, 0);
    return (u64)ts[0] * 1000000UL + (u64)ts[1] / 1000UL;
}

/* ---- output: the result file only */
static int out_fd = -1;
static u64 out_total;
static int out_full;
static void put(const char *s, u64 n)
{
    if (out_fd < 0) return;
    if (out_total + n > TOTAL_CAP - 256) { out_full = 1; return; }  /* keep room for the closing lines */
    while (n) {
        i64 w = sc(NR_write, out_fd, (i64)s, (i64)n, 0, 0, 0);
        if (w <= 0) { out_fd = -1; return; }
        s += w; n -= (u64)w; out_total += (u64)w;
    }
}
static void put_last(const char *s)            /* the closing lines may use the reserved room */
{
    u64 n = 0; while (s[n]) n++;
    while (out_fd >= 0 && n) {
        i64 w = sc(NR_write, out_fd, (i64)s, (i64)n, 0, 0, 0);
        if (w <= 0) { out_fd = -1; return; }
        s += w; n -= (u64)w; out_total += (u64)w;
    }
}
static void puts_(const char *s) { u64 n = 0; while (s[n]) n++; put(s, n); }
static void putx(u64 v, int digits)            /* fixed-width lower-case hex, no prefix */
{
    static const char d[] = "0123456789abcdef";
    char t[16];
    for (int i = digits - 1; i >= 0; i--) { t[i] = d[v & 15]; v >>= 4; }
    put(t, (u64)digits);
}
static void putnum(u64 v)
{
    char t[24]; int i = 23; t[i] = 0;
    do { t[--i] = (char)('0' + v % 10); v /= 10; } while (v);
    puts_(t + i);
}
static void putsnum(i64 v) { if (v < 0) { puts_("-"); putnum((u64)(-v)); } else putnum((u64)v); }
#include "fx2boot_keys.h"                       /* 2026-12-08 (LOCAL): the plan cardsel's keys (DESIGN_CARDSEL.md) */
static void puthex_bytes(const u8 *b, u32 n)   /* 32 bytes per line, each line "hex <offset> <bytes>" */
{
    for (u32 i = 0; i < n; i += 32) {
        puts_("hex "); putx(i, 3); puts_(" ");
        for (u32 k = i; k < i + 32 && k < n; k++) putx(b[k], 2);
        puts_("\n");
    }
}
static void putname(const char *s)             /* quoted; anything outside printable ASCII as \xNN */
{
    puts_("\"");
    for (; *s; s++) {
        u8 c = (u8)*s;
        if (c >= 0x20 && c < 0x7f && c != '"' && c != '\\') put((const char *)&c, 1);
        else { puts_("\\x"); putx(c, 2); }
    }
    puts_("\"");
}

static u16 le16(const u8 *p) { return (u16)(p[0] | p[1] << 8); }
static u32 le32(const u8 *p) { return (u32)p[0] | (u32)p[1] << 8 | (u32)p[2] << 16 | (u32)p[3] << 24; }
static u64 le64(const u8 *p) { return (u64)le32(p) | (u64)le32(p + 4) << 32; }

/* ---- the card: whole 4096-byte blocks only, through one cached block */
static int dev_fd = -1;
static u64 dev_size;
static u8 blk[BLK];
static u64 blk_at = ~0UL;
static u32 n_blocks;
static u64 max_us;
static int read_err;
static int rd_block(u64 at)                    /* at is 4096-aligned; 1 = ok */
{
    if (at == blk_at) return 1;
    if (read_err) return 0;
    if (n_blocks >= MAX_BLOCKS) { puts_("!! read limit reached (8 MiB): stopped\n"); read_err = 1; return 0; }
    if (dev_size && at + BLK > dev_size) { puts_("!! read past the end of the node: stopped at "); putnum(at); puts_("\n"); read_err = 1; return 0; }
    u64 t0 = now_us();
    i64 r = sys_pread(dev_fd, blk, BLK, at);
    u64 dt = now_us() - t0;
    n_blocks++;
    if (dt > max_us) max_us = dt;
    if (r != (i64)BLK) {
        puts_("!! pread at "); putnum(at); puts_(" returned "); putsnum(r); puts_("\n");
        blk_at = ~0UL; read_err = 1; return 0;
    }
    blk_at = at;
    return 1;
}
static int get(u64 off, u8 *dst, u32 n)        /* any span, block by block; 1 = ok */
{
    while (n) {
        u64 at = off & ~(u64)(BLK - 1);
        u32 in = (u32)(off - at), k = BLK - in;
        if (k > n) k = n;
        if (!rd_block(at)) return 0;
        for (u32 i = 0; i < k; i++) dst[i] = blk[in + i];
        dst += k; off += k; n -= k;
    }
    return 1;
}
static int open_node(const char *path)
{
    blk_at = ~0UL; read_err = 0; dev_size = 0;
    i64 fd = sys_open(path, F_RDONLY, 0);
    if (fd < 0) { puts_("!! open "); puts_(path); puts_(" failed: "); putsnum(fd); puts_("\n"); return 0; }
    dev_fd = (int)fd;
    i64 sz = sys_size(dev_fd);
    puts_("size "); putsnum(sz); puts_("\n");
    if (sz > 0) dev_size = (u64)sz;
    return 1;
}
static void close_node(void) { if (dev_fd >= 0) sys_close(dev_fd); dev_fd = -1; blk_at = ~0UL; }

/* ---- 1. the nodes */
static int node_info(const char *path)         /* 1 = a block node is there */
{
    u8 st[128];
    for (u32 i = 0; i < sizeof st; i++) st[i] = 0;
    i64 r = sc(NR_newfstatat, AT_FDCWD, (i64)path, (i64)st, 0, 0, 0);
    puts_("node "); puts_(path);
    if (r < 0) { puts_(" missing "); putsnum(r); puts_("\n"); return 0; }
    u32 mode = le32(st + 16);
    u64 rdev = le64(st + 32);
    u64 maj = ((rdev >> 8) & 0xfff) | ((rdev >> 32) & ~0xfffUL), min = (rdev & 0xff) | ((rdev >> 12) & ~0xffUL);
    puts_(" mode "); putx(mode, 6); puts_(" rdev "); putnum(maj); puts_(":"); putnum(min);
    puts_((mode & 0170000) == 0060000 ? " block\n" : " NOT-A-BLOCK-NODE\n");
    return (mode & 0170000) == 0060000;
}
static void proc_partitions(void)
{
    static u8 b[2048];
    i64 fd = sys_open("/proc/partitions", F_RDONLY, 0);
    if (fd < 0) { puts_("!! /proc/partitions not readable\n"); return; }
    i64 r = sys_read((int)fd, b, sizeof b - 1);
    sys_close((int)fd);
    if (r <= 0) return;
    u64 s = 0;
    for (i64 i = 0; i < r; i++) if (b[i] == '\n') { puts_("part "); put((const char *)b + s, (u64)i - s); puts_("\n"); s = (u64)i + 1; }
}

/* ---- 2. the whole card: sector 0 as MBR */
static void whole_card(void)
{
    puts_("== whole /dev/mmcb\n");
    if (!open_node("/dev/mmcb")) return;
    static u8 s[512];
    if (get(0, s, 512)) {
        puthex_bytes(s, 512);
        puts_("mbrsig "); putx(le16(s + 510), 4); puts_("\n");
        for (int i = 0; i < 4; i++) {
            const u8 *e = s + 446 + 16 * i;
            puts_("mbrpart "); putnum((u64)i + 1); puts_(" boot "); putx(e[0], 2); puts_(" type "); putx(e[4], 2);
            puts_(" lba "); putnum(le32(e + 8)); puts_(" sectors "); putnum(le32(e + 12)); puts_("\n");
        }
    }
    close_node();
}

/* ---- 3. the partition: exFAT */
static u32 bps_shift, spc_shift, fat_off, fat_len, heap_off, clusters, root_clus;
static u64 clus_bytes;
static int is_exfat;
static void boot_sector(void)
{
    static u8 s[512];
    if (!get(0, s, 512)) return;
    puthex_bytes(s, 512);
    puts_("bootsig "); putx(le16(s + 510), 4); puts_("\n");
    int ex = 1;
    for (int i = 0; i < 8; i++) if (s[3 + i] != (u8)"EXFAT   "[i]) ex = 0;
    int f32 = 1;
    for (int i = 0; i < 8; i++) if (s[82 + i] != (u8)"FAT32   "[i]) f32 = 0;
    int f16 = s[54] == 'F' && s[55] == 'A' && s[56] == 'T' && s[57] == '1';    /* "FAT12   " / "FAT16   " */
    if (!ex) {
        puts_(f32 ? "fs fat32 (not walked by this probe)\n" : f16 ? "fs fat12/16 (not walked by this probe)\n" : "fs unknown (no EXFAT or FAT name)\n");
        return;
    }
    bps_shift = s[108]; spc_shift = s[109];
    fat_off = le32(s + 80); fat_len = le32(s + 84); heap_off = le32(s + 88); clusters = le32(s + 92); root_clus = le32(s + 96);
    puts_("fs exfat partoff "); putnum(le64(s + 64)); puts_(" vollen "); putnum(le64(s + 72));
    puts_(" fatoff "); putnum(fat_off); puts_(" fatlen "); putnum(fat_len); puts_(" heapoff "); putnum(heap_off);
    puts_(" clusters "); putnum(clusters); puts_(" root "); putnum(root_clus); puts_(" serial "); putx(le32(s + 100), 8);
    puts_(" rev "); putx(le16(s + 104), 4); puts_(" flags "); putx(le16(s + 106), 4);
    puts_(" bps_shift "); putnum(bps_shift); puts_(" spc_shift "); putnum(spc_shift); puts_(" nfats "); putnum(s[110]);
    puts_(" inuse "); putnum(s[112]); puts_("\n");
    if (bps_shift < 9 || bps_shift > 12 || spc_shift > 25 - bps_shift || clusters < 1 || root_clus < 2 || root_clus > clusters + 1
        || le16(s + 510) != 0xAA55) { puts_("!! exfat fields out of range: not walked\n"); return; }
    clus_bytes = 1UL << (bps_shift + spc_shift);
    puts_("cluster_bytes "); putnum(clus_bytes); puts_("\n");
    is_exfat = 1;
}
static u64 clus_off(u32 c) { return ((u64)heap_off << bps_shift) + (u64)(c - 2) * clus_bytes; }
static u32 fat_next(u32 c)                     /* 0 = stop (end, bad, or out of range) */
{
    u8 e[4];
    if (!get(((u64)fat_off << bps_shift) + (u64)c * 4, e, 4)) return 0;
    u32 n = le32(e);
    if (n == 0xFFFFFFFFU) return 0;
    if (n < 2 || n > clusters + 1) { puts_("!! FAT entry of cluster "); putnum(c); puts_(" = "); putx(n, 8); puts_(": stopped\n"); return 0; }
    return n;
}

/* a directory as a stream of 32-byte entries over its clusters */
struct dir { u32 clus, left_clus, nofat, n_clus; u64 pos; };
static int dir_next(struct dir *d, u8 *e)      /* 1 = an entry */
{
    if (d->pos == clus_bytes) {
        if (d->n_clus >= MAX_DIR_CLUSTERS) { puts_("!! directory longer than 64 clusters: stopped\n"); return 0; }
        u32 n;
        if (d->nofat) { if (d->left_clus <= 1) return 0; n = d->clus + 1; d->left_clus--; }
        else n = fat_next(d->clus);
        if (!n) return 0;
        d->clus = n; d->pos = 0; d->n_clus++;
    }
    if (!get(clus_off(d->clus) + d->pos, e, 32)) return 0;
    d->pos += 32;
    return 1;
}
struct item { u32 attr, clus, nofat, name_len; u64 size; char name[64]; };
/* walk one directory; print every entry; return 1 and fill *hit if an item called want (any case) is there */
static int eq_nocase(const char *a, const char *b)
{
    for (; *a && *b; a++, b++) {
        char x = *a, y = *b;
        if (x >= 'a' && x <= 'z') x = (char)(x - 32);
        if (y >= 'a' && y <= 'z') y = (char)(y - 32);
        if (x != y) return 0;
    }
    return *a == *b;
}
static int walk_dir(const char *label, u32 first, int nofat, u64 len, const char *want, struct item *hit)
{
    struct dir d;
    d.clus = first; d.pos = 0; d.nofat = nofat; d.n_clus = 1;
    d.left_clus = nofat ? (u32)((len + clus_bytes - 1) / clus_bytes) : 0;
    u32 n_ent = 0, n_items = 0; int found = 0;
    u8 e[32];
    struct item it;
    it.attr = 0; it.clus = 0; it.nofat = 0; it.name_len = 0; it.size = 0; it.name[0] = 0;
    int want_sec = 0;                         /* secondary entries still to come for the current file */
    puts_("== dir "); puts_(label); puts_(" clus "); putnum(first); puts_(" nofatchain "); putnum((u64)nofat); puts_("\n");
    while (dir_next(&d, e)) {
        n_ent++;
        u8 t = e[0];
        if (t == 0x00) { puts_("end-of-directory entry\n"); break; }
        if (n_ent > MAX_DIR_ENTRIES * 4) { puts_("!! too many entries: stopped\n"); break; }
        if (!(t & 0x80)) continue;             /* unused / deleted */
        if (t == 0x85) {
            it.attr = le16(e + 4); it.clus = 0; it.nofat = 0; it.name_len = 0; it.size = 0; it.name[0] = 0;
            want_sec = e[1];
            continue;
        }
        if (t < 0xC0) {                        /* another primary entry ends any file set in progress */
            want_sec = 0;
            if (t == 0x83) {
                char lab[12]; u32 n = e[1] > 11 ? 11 : e[1];
                for (u32 k = 0; k < n; k++) { u16 ch = le16(e + 2 + 2 * k); lab[k] = (ch >= 0x20 && ch < 0x7f) ? (char)ch : '?'; }
                lab[n] = 0;
                puts_("label "); putname(lab); puts_("\n");
            } else if (t == 0x81 || t == 0x82) {
                puts_(t == 0x81 ? "meta bitmap" : "meta upcase"); puts_(" clus "); putnum(le32(e + 20)); puts_(" size "); putnum(le64(e + 24)); puts_("\n");
            } else { puts_("meta type "); putx(t, 2); puts_("\n"); }
            continue;
        }
        if (!want_sec) continue;               /* a secondary entry outside a file set */
        if (t == 0xC0) {
            it.nofat = (e[1] >> 1) & 1; it.name_len = e[3]; it.clus = le32(e + 20); it.size = le64(e + 24);
        } else if (t == 0xC1) {
            u32 have = 0; while (it.name[have]) have++;
            for (int k = 0; k < 15 && have < it.name_len && have < sizeof it.name - 1; k++) {
                u16 ch = le16(e + 2 + 2 * k);
                it.name[have++] = (ch >= 0x20 && ch < 0x7f) ? (char)ch : '?';
            }
            it.name[have] = 0;
        }                                      /* other secondary types (vendor extensions) only count */
        want_sec--;
        if (want_sec == 0 && it.name_len) {     /* a whole file set */
            n_items++;
            if (n_items <= MAX_DIR_ENTRIES) {
                puts_((it.attr & 0x10) ? "item dir  " : "item file "); puts_("attr "); putx(it.attr, 4);
                puts_(" clus "); putnum(it.clus); puts_(" size "); putnum(it.size); puts_(" nofatchain "); putnum(it.nofat);
                puts_(" name "); putname(it.name);
                if (it.name_len > sizeof it.name - 1) { puts_(" (name "); putnum(it.name_len); puts_(" chars, cut)"); }
                puts_("\n");
            }
            if (want && !found && eq_nocase(it.name, want)) {
                found = 1;
                hit->attr = it.attr; hit->clus = it.clus; hit->nofat = it.nofat; hit->name_len = it.name_len; hit->size = it.size;
                for (u32 k = 0; k < sizeof it.name; k++) hit->name[k] = it.name[k];
            }
            it.name_len = 0;
        }
    }
    puts_("dirend "); puts_(label); puts_(" items "); putnum(n_items); puts_(" entries "); putnum(n_ent); puts_(" clusters "); putnum(d.n_clus); puts_("\n");
    return found;
}
static void print_text(const struct item *f)
{
    static u8 t[TEXT_MAX];
    u32 n = f->size < TEXT_MAX ? (u32)f->size : TEXT_MAX;
    if (f->size == 0) { puts_("text bytes 0 of 0\n"); keys_scan(t, 0, 0); return; }   /* 2026-12-08: an empty file (exFAT may give it no cluster) */
    if (f->clus < 2 || f->clus > clusters + 1) { puts_("!! file's first cluster out of range\n"); return; }
    u32 in_first = n < clus_bytes ? n : (u32)clus_bytes;   /* only the first cluster: a settings file is small */
    if (!get(clus_off(f->clus), t, in_first)) return;
    puts_("text bytes "); putnum(in_first); puts_(" of "); putnum(f->size); puts_("\n");
    u32 s = 0;
    for (u32 i = 0; i <= in_first; i++) {
        if (i < in_first && t[i] != '\n') continue;
        puts_("txt ");
        for (u32 k = s; k < i; k++) {
            u8 c = t[k];
            if (c >= 0x20 && c < 0x7f && c != '\\') put((const char *)&c, 1);
            else { puts_("\\x"); putx(c, 2); }
        }
        puts_("\n");
        s = i + 1;
    }
    keys_scan(t, in_first, f->size);                   /* 2026-12-08 (LOCAL): key / keyerr / keys end lines for the plan cardsel */
}
static void partition(void)
{
    puts_("== partition /dev/mmcb1\n");
    if (!open_node("/dev/mmcb1")) return;
    boot_sector();
    if (is_exfat) {
        struct item d, f;
        if (walk_dir("root", root_clus, 0, 0, "FX2BOOT", &d)) {
            if (!(d.attr & 0x10)) puts_("!! FX2BOOT is a file, not a folder\n");
            else if (d.clus < 2 || d.clus > clusters + 1) puts_("!! FX2BOOT's first cluster out of range\n");
            else if (walk_dir("FX2BOOT", d.clus, (int)d.nofat, d.size, "SETTINGS.TXT", &f)) {
                if (f.attr & 0x10) puts_("!! SETTINGS.TXT is a folder\n");
                else { puts_("found FX2BOOT/SETTINGS.TXT\n"); print_text(&f); }
            } else puts_("no FX2BOOT/SETTINGS.TXT\n");
        } else puts_("no FX2BOOT folder\n");
    }
    close_node();
}

static void run(void)
{
    i64 fd = sys_open(RESULT_PATH, F_NEW, 0600);
    if (fd < 0) return;
    out_fd = (int)fd; out_total = 0; out_full = 0;
    puts_("fx2read fx2cardprobe_v1 " WHO " for ILME-FX2 1.01; read-only\n== nodes\n");
    int whole = node_info("/dev/mmcb");
    int part = node_info("/dev/mmcb1");
    proc_partitions();
    u64 t0 = now_us();
    if (whole) whole_card();
    if (part) partition();
    if (!whole && !part) puts_("no card nodes: is a card in?\n");
    puts_("== reads blocks "); putnum(n_blocks); puts_(" max_us "); putnum(max_us); puts_(" total_us "); putnum(now_us() - t0); puts_("\n");
    if (out_full) put_last("!! result file full: cut short\n");
    put_last("== done\n");
    sys_close((int)fd);
    out_fd = -1;
}

__attribute__((constructor)) static void fx2cardprobe_ctor(void) { run(); }
