/* LOCAL (2026-12-09, FX2_Report/emu/og69/hdmi, not from the kit author): open gate on HDMI with correct framing, on top of E16. */
/* The de-squeeze function 0x1fa0c0 decides whether the picture fits the output raster with a fixed factor per menu code (doubles at */
/* 0x1fa310 = 1.3, 0x1fa318 = 1.5, 0x1fa320 = 1.65; one reader, the adr at 0x1fa1d2). E16 makes the 1.3x shape 3:2 (n/d 2/3), but */
/* the factor stays 1.3, so the test says "fits", takes the letterbox path, and HDMI gets 1920x1280 in a 1080 raster (overflow). */
/* This step sets the code-1 factor to 1.0 (= (2/3)/(2/3)): the test is exact, the pillarbox branch runs, HDMI shows 1624x1080 at */
/* x=148 (1080p) / 3240x2160 at x=300 (2160p). Rear screen and viewfinder rectangles unchanged (emu_hdmi_fit.py). Needs Sony's */
/* De-Squeeze Display ON at 1.3x, and a picture record (the no-record path skips the test). The double is written as two words */
/* in one 64-byte line, low word first; the in-between values are 1.29999995 (apply) and 1.0000000002 (put back). Guards: the */
/* reading code, and E16's applied words, so it refuses unless E16 is in place. H17 puts back 1.3 (run it before E17). Display only. */
#define WORDS_DESIGN "dsqh16_fx2_v1"
struct ram_word { u32 address; u8 stock[4]; u8 changed[4]; };
static const struct ram_word ram_words[] = {
    { 0x1fa310, { 0xcd, 0xcc, 0xcc, 0xcc }, { 0x00, 0x00, 0x00, 0x00 } },
    { 0x1fa314, { 0xcc, 0xcc, 0xf4, 0x3f }, { 0x00, 0x00, 0xf0, 0x3f } },
};
struct ram_guard { u32 address; u32 len; u8 bytes[16]; };
static const struct ram_guard ram_guards[] = {
    { 0x1fa1d0, 10, { 0x40, 0xb2, 0x4f, 0xa1, 0x1f, 0xfa, 0x84, 0xfb, 0x01, 0xeb, 0,0,0,0,0,0 } },
    { 0x1fa1fa, 6, { 0x00, 0xfb, 0x0b, 0xf0, 0x00, 0xeb, 0,0,0,0,0,0,0,0,0,0 } },
    { 0x1fa164, 8, { 0x03, 0x09, 0x4f, 0xf0, 0x02, 0x0a, 0x03, 0xe0, 0,0,0,0,0,0,0,0 } },
    { 0x1fa318, 8, { 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0xf8, 0x3f, 0,0,0,0,0,0,0,0 } },
};
