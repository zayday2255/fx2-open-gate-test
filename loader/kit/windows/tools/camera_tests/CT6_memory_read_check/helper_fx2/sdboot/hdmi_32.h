/* FX2 1.01 clean movie monitor layout. Only used with the C1 gate active.
 * Prepare the ratio and table before enabling equal-aspect lookup.
 * On restore disable lookup first. No video timing or encoder changes. */
#define WORDS_DESIGN "fx2_hdmi_32_v1"
struct ram_word { u32 address; u8 stock[4]; u8 changed[4]; };
#define MOVIE_RATIO {0x1fa340, {7,20,52,24}, {3,20,52,24}}
#define HDMI_FIT    {0x1f9ef0, {0,0,0,0}, {2,0,0,0}}
#define LOOKUP      {0x1f9e9c, {1,209,0,32}, {1,224,0,32}}
static const struct ram_word ram_words[] = {
#if LEVEL == 16
    MOVIE_RATIO, HDMI_FIT, LOOKUP
#else
    LOOKUP, HDMI_FIT, MOVIE_RATIO
#endif
};
struct ram_guard { u32 address; u32 len; u8 bytes[16]; };
static const struct ram_guard ram_guards[] = {
    {0x1f9e98,4,{2,70,138,66}},
    {0x1f9ea0,12,{112,71,0,32,5,41,24,216,223,232,1,240}},
    {0x1f9ec4,8,{8,160,80,248,34,0,112,71}},
    {0x1fa328,12,{128,181,111,70,215,248,16,192,5,43,56,216}},
    {0x1fa338,8,{4,32,223,232,3,240,28,3}},
    {0x1fa344,8,{79,240,2,14,3,32,20,224}},
    {0x1fa376,10,{187,104,3,43,27,208,2,43,18,209}},
#if LEVEL == 16
    /* Require the existing open-gate display configuration. */
    {0x1fa164,8,{3,9,79,240,2,10,3,224}},
#endif
};
