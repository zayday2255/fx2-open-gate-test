/* LOCAL (2026-12-04, not from the kit author): 1.6x anamorphic preview on the FX2's screens, on top of S16 (lcd32dsq_fx2_v1). */
/* Same two words as A16 (dsq15_fx2_v1) and E16: the De-Squeeze Display 1.3x entry's ratio, picture height = width x n/d. */
/* S16's d 39 / n 20 -> d 12 / n 5 = 2.40:1, the shape of a 3:2 frame shot through a 1.6x anamorphic lens. Code (decoded): */
/* 0x1fa162 mov.w sb, #d ; 0x1fa166 mov.w sl, #n. Predicted by the Stage 3 emulator (FX2_Report/emu/stage3_dsq, rule confirmed on */
/* this camera 2026-12-04): rear 3:2 panel 720x300 = 2.40:1, viewfinder 800x332 = 2.41:1. Its stock bytes are S16's applied bytes, */
/* so it refuses unless S16 is in place. J17 puts back S16's 1.95:1; a cold boot puts back everything. Guards as in dsq15_fx2_v1. */
/* Display only: nothing in the recording changes. Use one of A16 / E16 / J16 at a time. */
#define WORDS_DESIGN "dsq16_fx2_v1"
struct ram_word { u32 address; u8 stock[4]; u8 changed[4]; };
static const struct ram_word ram_words[] = {
    { 0x1fa164, { 0x27, 0x09, 0x4f, 0xf0 }, { 0x0c, 0x09, 0x4f, 0xf0 } },
    { 0x1fa168, { 0x14, 0x0a, 0x03, 0xe0 }, { 0x05, 0x0a, 0x03, 0xe0 } },
};
struct ram_guard { u32 address; u32 len; u8 bytes[16]; };
static const struct ram_guard ram_guards[] = {
    { 0x1fa158, 12, { 0x4f, 0xf0, 0x1a, 0x09, 0x4f, 0xf0, 0x0f, 0x0a, 0x08, 0xe0, 0x4f, 0xf0, 0,0,0,0 } },
    { 0x1fa16c, 8, { 0x4f, 0xf0, 0x02, 0x09, 0x4f, 0xf0, 0x01, 0x0a, 0,0,0,0,0,0,0,0 } },
};
