/* fx2boot_keys.h -- read the keys of FX2BOOT/SETTINGS.TXT for the plan cardsel (FX2 1.01). (2026-12-08, LOCAL draft;
 * FX2_Report/emu/og69/sdsettings/DESIGN_CARDSEL.md)
 *
 * Included by fx2boot_card.c (X29) after its put/puts_/putnum, and by test_keys.c on the Mac. Pure: reads only the bytes it is given.
 * The shell gets only these lines, never the file's raw text:
 *   key <gate|log|gamut|probe|trigger> <value>   value lower-cased, 1..16 of [a-z0-9.-]; the shell checks it against its own list
 *   keyerr line <n> <why>                  why: unknown key / bad value / repeated key / no '='
 *   keyerr rtf                             the file is RTF (TextEdit not set to plain text)
 *   keyerr file larger than read           only the first cluster / 4 KiB is read; a settings file that big is not ours
 *   keys end <count>                       the scan finished
 * Strict on purpose: anything the scan does not understand is a keyerr, and the loader then applies nothing (stock). Blank lines and
 * lines starting with # are skipped; spaces and tabs around key, '=' and value are ignored; a CR before the LF is ignored; a UTF-8 BOM
 * at the start is ignored.
 */
#ifndef FX2BOOT_KEYS_H
#define FX2BOOT_KEYS_H

#define KEY_VAL_MAX 16U

static int keys_is_sp(u8 c) { return c == ' ' || c == '\t' || c == '\r'; }
static u8 keys_lower(u8 c) { return (c >= 'A' && c <= 'Z') ? (u8)(c + 32) : c; }
static int keys_eq(const u8 *a, u32 n, const char *b)   /* a[0..n) (already lower-case) equals b */
{
    u32 k = 0;
    for (; k < n; k++) if (!b[k] || a[k] != (u8)b[k]) return 0;
    return b[k] == 0;
}
static void keys_err(u32 line, const char *why)
{
    puts_("keyerr line "); putnum(line); puts_(" "); puts_(why); puts_("\n");
}

static void keys_scan(const u8 *t, u32 n, u64 file_size)
{
    /* probe: 2026-12-08 (LOCAL, og69/keyprobe): the button probe X30; trigger: 2026-12-08 (LOCAL, og69/keytrigger): power or keys (X31) */
    static const char *const names[5] = {"gate", "log", "gamut", "probe", "trigger"};
    int seen[5] = {0, 0, 0, 0, 0};
    u32 count = 0, line = 0, s = 0;
    if (n >= 3 && t[0] == 0xef && t[1] == 0xbb && t[2] == 0xbf) s = 3;
    if (n - s >= 5 && t[s] == '{' && t[s + 1] == '\\' && t[s + 2] == 'r' && t[s + 3] == 't' && t[s + 4] == 'f') {
        puts_("keyerr rtf\n");
        puts_("keys end 0\n");
        return;
    }
    if (file_size > n) puts_("keyerr file larger than read\n");
    while (s < n) {
        u32 e = s;
        while (e < n && t[e] != '\n') e++;
        line++;
        u32 a = s, b = e;                                  /* the line is t[a..b) */
        s = e + 1;
        while (a < b && keys_is_sp(t[a])) a++;
        while (b > a && keys_is_sp(t[b - 1])) b--;
        if (a == b || t[a] == '#') continue;
        u32 eq = a;
        while (eq < b && t[eq] != '=') eq++;
        if (eq == b) { keys_err(line, "no '='"); continue; }
        u32 ka = a, kb = eq, va = eq + 1, vb = b;
        while (kb > ka && keys_is_sp(t[kb - 1])) kb--;
        while (va < vb && keys_is_sp(t[va])) va++;
        u8 k[8], v[KEY_VAL_MAX];
        u32 kn = kb - ka, vn = vb - va;
        int which = -1;
        if (kn >= 1 && kn <= sizeof k) {
            for (u32 i = 0; i < kn; i++) k[i] = keys_lower(t[ka + i]);
            for (int w = 0; w < 5; w++) if (keys_eq(k, kn, names[w])) which = w;
        }
        if (which < 0) { keys_err(line, "unknown key"); continue; }
        int ok = vn >= 1 && vn <= KEY_VAL_MAX;
        for (u32 i = 0; ok && i < vn; i++) {
            u8 c = keys_lower(t[va + i]);
            if (!((c >= 'a' && c <= 'z') || (c >= '0' && c <= '9') || c == '.' || c == '-')) ok = 0;
            else v[i] = c;
        }
        if (!ok) { keys_err(line, "bad value"); continue; }
        if (seen[which]) { keys_err(line, "repeated key"); continue; }
        seen[which] = 1;
        count++;
        puts_("key "); puts_(names[which]); puts_(" "); put((const char *)v, vn); puts_("\n");
    }
    puts_("keys end "); putnum(count); puts_("\n");
}
#endif
