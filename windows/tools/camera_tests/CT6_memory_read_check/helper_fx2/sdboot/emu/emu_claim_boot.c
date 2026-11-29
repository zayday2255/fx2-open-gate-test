/* emu_claim_boot.c - offline harness for the hook's claim decision (emu/emu_claim_boot.py). It compiles fx2hook.c for the build machine
 * with FX2BOOT_TEST_NO_CTOR (no constructor, no clone/execve of the helper) and FX2BOOT_TEST_SC (the kernel calls below are the build
 * machine's libc, not the camera's). Only the claim decision and its file marks are tested: paths come from the compile-time RUN_DIR /
 * STATS_PATH / UPTIME_PATH, and a claim is one O_EXCL creation - real exclusivity, real files. The open() flags are translated: the hook's
 * O_* numbers are the camera kernel's (Linux AArch64) and differ from the build machine's. */
#include <fcntl.h>
#include <unistd.h>
#include <sys/stat.h>

enum { HOST_O_CREAT = O_CREAT, HOST_O_EXCL = O_EXCL, HOST_O_TRUNC = O_TRUNC, HOST_O_APPEND = O_APPEND, HOST_O_DIRECTORY = O_DIRECTORY };

#undef O_RDONLY
#undef O_WRONLY
#undef O_RDWR
#undef O_CREAT
#undef O_EXCL
#undef O_TRUNC
#undef O_APPEND
#undef O_DIRECTORY
#undef AT_FDCWD
#undef AT_REMOVEDIR
#undef EEXIST
#undef SIGCHLD

#define FX2BOOT_TEST_NO_CTOR 1
#define FX2BOOT_TEST_SC 1
#include "../fx2hook.c"

i64 sc(i64 n, i64 a, i64 b, i64 c, i64 d, i64 e, i64 f)
{
    (void)a; (void)e; (void)f;
    if (n == NR_openat) {
        int fl = (int)c, h = 0;
        if ((fl & 3) == O_WRONLY) h = 1;
        else if ((fl & 3) == O_RDWR) h = 2;
        if (fl & O_CREAT) h |= HOST_O_CREAT;
        if (fl & O_EXCL) h |= HOST_O_EXCL;
        if (fl & O_TRUNC) h |= HOST_O_TRUNC;
        if (fl & O_APPEND) h |= HOST_O_APPEND;
        if (fl & O_DIRECTORY) h |= HOST_O_DIRECTORY;
        return open((const char *)b, h, (mode_t)d);
    }
    if (n == NR_close) return close((int)a);
    if (n == NR_read) return read((int)a, (void *)b, (size_t)c);
    if (n == NR_write) return write((int)a, (const void *)b, (size_t)c);
    if (n == NR_faccessat) return access((const char *)b, F_OK) == 0 ? 0 : -1;
    return -1;
}

/* Exported names for ctypes (the hook's own functions are static). */
int test_claim_boot(char *tag) { return claim_boot(tag); }
u64 test_uptime_ms(void) { return uptime_ms(); }
u64 test_power_on_number(void) { return power_on_number(); }
