# FX2 1.01 De-Squeeze Display menu: `dsqmenu_fx2_v1` (stage M2, 2026-11-29, F1259)

The A7 IV's `dsqmenu_v7` (modding/DSQMENU_V7.md) ported to the FX2 1.01 (`fx2_101`), whose appFw.so is the A7C II's menu branch.

**Status: built and emulated only. Nothing has run on an FX2.** Kit integration (the step, the launchers, the app) is stage M3 and is not
covered here.

## What it does

- **Nine choices.** Menu → De-Squeeze Display offers 3:2, 2:1, 2.25:1, 2.39:1, 2.55:1, and for a lens turned 90° 1.33V, 1.5V, 1.6V and 1.7V
  (Sony's own item offers Off / 1.3x / 2.0x).
- **One setting for movie and stills.** A choice made in either mode sets both previews. The menu shows the state of the mode the camera
  is in. The item is greyed in playback and in every mode other than movie (3) and stills (2).
- **Custom key.** De-Squeeze Display can go on a stills or a movie custom key. The key opens Sony's selector (screen 0xd4).
- **Labels.** The texts 2.25:1, 2.55:1, 1.33V, 1.5V, 1.6V and 1.7V are runtime text records, made through libObj the first time the
  block runs.
- **Sony's own De-Squeeze is turned Off at every choice** (see the section on it below).
- **It needs the screen step S16 (`lcd32dsq_fx2_v1`) for movie.** Without it, the movie lines are refused and the stills lines still work.
  Do not use it together with A16 (`dsq15_fx2_v1`).
- **What is temporary and what is not.**
  - Temporary, memory only: the menu sites (CT6 levels 36/37/38, inside im.elf through /proc/self/mem) and the coprocessor words, which
    the block writes only when a choice is made. A cold boot removes both.
  - Stored by the camera:
    - Sony's setting 0x7ef stays Off after a cold boot, because Sony's own commit wrote it.
    - A key assignment is kept. After a cold boot that key does nothing until the design is applied again.

## Files and how to run

| What | File | Run |
|---|---|---|
| block source (any build of the branch) | `build/dsqmenu_pp/menu.c`, generated `pool.h` | — |
| builder, block emulation, design | `build/build_dsqmenu_pp.py` | `C:\Python313\python.exe -B -P build\build_dsqmenu_pp.py --build fx2_101` |
| addresses (M0) | `build/find_dsqmenu_c2.py` (`find_fx2`), `evidence/fx2/dsqmenu_fx2_m0.json` | `... build\find_dsqmenu_c2.py` |
| menu machine (M1 + this design) | `build/emu_dsq_menu_c2.py` | `... build\emu_dsq_menu_c2.py design:dsqmenu_fx2_v1` |
| helper header | `camera_tests/CT6_memory_read_check/helper_pp/gen_pb_pp.py` | `... helper_pp\gen_pb_pp.py dsqmenu_fx2_v1` |
| helper libraries | `helper_pp/build_pp.sh` (unchanged `helper/readcheck.c`, `-DPB_H`) | `bash helper_pp/build_pp.sh` |
| library checks | `helper_pp/check_built_pp.py` (runs `helper/check_built.py` unchanged) | `work\venv\Scripts\python.exe -I -B helper_pp\check_built_pp.py helper_fx2\libJit_fx2_U37.so 37 dsqmenu_fx2_v1` |
| im.elf model | `helper_pp/emu_pb_pp.py` (imports `helper/emu_pb.py` unchanged) | `... helper_pp\emu_pb_pp.py dsqmenu_fx2_v1` |

Outputs:
- the design: `modding/designs/dsqmenu_fx2_v1.json`;
- the evidence files in `evidence/fx2/`: `dsqmenu_fx2_v1_block_emu.json`, `dsqmenu_fx2_v1_menu_emu.json`, `dsqmenu_fx2_v1_helper_emu.json`.

To add the A7C II later, add a `BUILDS` entry to `build_dsqmenu_pp.py`. Its values are in `dsqmenu_c2_m0.json` and in the A7C II
entry of `emu_dsq_menu_c2.BUILDS`.

## The design

| Kind | Count | Where |
|---|---:|---|
| first-segment sites | 3 | the custom-key table's Display Option group: slot 5 = data index 0x421, its column-0 key types = Gamma Disp. Assist Typ.'s (stills 8, 9, 0xd; movie 0xe, 0xf, 0x13), the count 5 → 6 (last) |
| data-segment sites (RELRO) | 13 | rows: 3169 text Off → 3:2, 3170 text 1.3x → 2:1, 1556 text + help → 2.39:1, donors 1556..1551 value 28..23 → 3..8 and setting 0x63f → 0x7ef; the leaf (1057 at 0x59e1960): events +0x18/+0x1c → Viewfinder Magnifi.'s 0x21600a6/a7 (that leaf is hidden in column 0), key screen +0x24 0x4bb → 0xd4, count +0x54 3 → 9 (last) |
| label slots | 12 | text and help (+0x08/+0x10) of 3171 and 1555..1551; the block writes runtime ids |
| relocated pointers | 20 | leaf +0x58 rows → the block's nine-row array, +0x78/+0x80/+0x88/+0xa8 → get/set/commit/avail; the donors' conditions +0x58 → the block's `dsq_cond` (1); all nine rows' inhibit functions +0x98 → avail |
| tree values | 8 | option→group 0x7cb77b0: 1556..1551 418 → 1045; event→menu id 0x7cb7870: 0x21600a6/a7 1032 → 1045 |

**The block**
- Size: 6,120 bytes. Code is 4,456 bytes; the nine 0xb8 rows start at 0x1170.
- SHA-256 `8a0efc1f…`; magic 'DSQP'.
- Entries: avail 0x40, cond 0xa0, get 0xa8, set 0x43c, commit 0x488.
- The row copies keep the file's unrelocated function pointers. Sony's menu code reads only +0x00, +0x04 and +0x60 of the leaf's row array
  (checked in the menu machine).
- The labels go into the rows the option index points at, as on the A7 IV, where that is what shows on the camera (F1225).

### The coprocessor lines (cpapp-b.bin 1.01, 13 descriptors, 224 pool words)

| Line | Word(s) | Stock | States |
|---|---|---|---|
| A movie fit, 16:9 on the 3:2 panel | 0x1f9eec | 3 (S16: 0) | 0 fill, 3 letterbox, 2 pillarbox |
| B ratio constants, picture 2 | 0x1fa35c, 0x1fa360 | `it eq; moveq.w lr,#9` / `it eq; moveq r0,#16` | the same conditional form with n/d |
| T0-T2 movie frame entries 8 | 0xf79714, 0xf7978c, 0xf79804 | (0, 38, 640, 404) (S16: the whole panel) | v7's rectangles |
| SS equal-codes shortcut | 0x1f9e9c | `bne` | `b` |
| SF picture 1's fits, panels 0-2 | 0x1f9f00.. | 3, 0, 2 | 3,3,3 or 2,2,2 |
| SK picture 5's constants | 0x1fa370, 0x1fa374 (instructions 0x1fa36e/0x1fa372) | 135/256 | n/d |
| SJ picture 1's tbb byte | 0x1fa33c (byte 0x1fa33f) | 3 | 0x18 (→ SK) |
| ST0+ST0b, ST1, ST2 stills frame entries 5 | 0xf796fc (straddles two lines: two descriptors), 0xf79774, 0xf797ec | (0, 0, 640, 480) | v7's rectangles |

- **The rectangles are v7's.** The FX2's own fit function `0x1f9e98` and ratio function `0x1fa328` were run in Unicorn on every state's
  image (stack: fit, flag, output, as the layout `0x1fa42c` passes them). The results equal dsqmenu_v7's:
  - every state's rear-panel rectangle, movie and stills;
  - the EVF and HDMI stills rectangles;
  - the changed panel/picture pairs (only pictures 1 and 5).
- **3:2 is S16's layout for every pair.** The shortcut alone is harmless.
- **The 100/235 case is untouched.** Line B is never read when the ratio function's flag is set; the rectangles for that case are recorded
  in the design.
- **Guards** are words of the same 64-byte line. None of them is a word that any line writes, or a site of S16 or A16. S16 writes exactly
  line A and the movie entries, to the 3:2 state's words.
- **B and SK share one line, and so do T0 and ST0b.** Each is written without undoing the other (emulated).
- **Write order on stills is v7's.** Turning on writes SF, SK and ST, then SJ, then SS last; turning off writes SS and SJ first.

## Sony's own De-Squeeze Display (the native-Off step)

**Why.** With Sony's setting 0x7ef on, the coprocessor's layout `0x1fa42c` takes Sony's de-squeeze calculator `0x1fa0c0` instead of the
ratio function, so our lines would not show.

**How.** The step runs only when the commit is in movie or on stills and for one of the nine aliases:
1. The block checks the first 8 code words of Sony's leaf getter `0x1ee31dc` and leaf commit `0x1f671cc`. If one differs, nothing is
   called (data word 6 = 2).
2. It calls the getter: lock, the model word `0x8645430 + 0x23158`, unlock.
3. When that word is nonzero, it calls Sony's commit with 3169, the alias of Sony's Off row. Sony's commit runs value_of(3169) = 0 and then
   Sony's apply `0x29e3cf4(ctx, 0)`, as when Off is chosen in Sony's own menu.
4. It calls the getter again.
5. Then it writes our lines.

The data page records the result: word 6 (0 already Off, 1 turned Off, 2 code not as expected, 3 still on, 4 refused) and word 7 (how
many times it turned Sony's setting Off).

**How sure.**
- Shown:
  - The calling convention is the menu's own: the menu machine shows Enter → leaf +0x88 with w0 = alias.
  - Sony's commit takes the alias and passes value_of(alias) to its apply.
  - The block's call runs inside the menu's own commit call, the place where Sony's commit is normally called.
  - In the menu machine, the real block calls Sony's real getter (1) and Sony's real commit(3169). That commit runs value_of → 0 and
    calls the apply with 0.
- Not shown:
  - The apply itself (`0x29e3cf4`) needs run-time objects that the machine does not have: its first call, `0x3a24d7c` with parameter
    0x4210, stops at 0x3a2157c. It is stood in there.
  - That Sony's commit is safe in every context it is called from, and that the coprocessor follows Off at once, are camera questions.
- `0x73518c` has two conditions that are not resolved: the word at `0x11e1b0c + 4`, or object slot 0x480, must be nonzero. So whether
  Sony's de-squeeze also takes over on stills is not known. The block turns it Off in both modes.
- If Sony's De-Squeeze is on when the design is applied, the preview follows Sony's until the first choice in our menu.

## Helper levels U36 / U37 / U38 (FX2 kit step letter U)

| Level | Library | Bytes | SHA-256 |
|---|---|---:|---|
| 36 check | `helper_fx2/libJit_fx2_U36.so` | 31,224 | `8f1f86d415334e80b41521850c29fa6588df2e63cb39b90a613f136b1e6f795a` |
| 37 apply | `helper_fx2/libJit_fx2_U37.so` | 35,400 | `e8737c57dc2afc403cdcaf638615011227081d36b2799ffbd896f46ee24058f6` |
| 38 put back | `helper_fx2/libJit_fx2_U38.so` | 33,792 | `38c82cf261bd55cf7ba2f5da2f0e707f1de758fd5cd768b54c4c0d927ae9affb` |

All three are under the 65,520-byte limit. They are built from the unchanged `helper/readcheck.c` (`-DPB_H="../helper_pp/expected_pb_dsqmenu_fx2_v1.h"`,
rebuild.sh's flags, no libsencore) and rebuild byte for byte. Header: seg0 6 entries (3 sites), data 36 (13 sites, 12 label slots, 11 guards),
20 pointers, 8 tree values, `PB_MAX 64`.

**Result lines** (readcheck.c's own wording):

| Level | Line |
|---|---|
| 36 | `== level 36 verdict: READY: every guard is as in the file and every site holds the stock bytes` |
| 36 | `== level 36 verdict: APPLIED: every site holds the design's bytes` |
| 36 | `== level 36 verdict: PARTLY APPLIED: some sites hold the stock bytes, some the design's` |
| 36 | `== level 36 verdict: NOT READY: see the lines above` |
| 37 | `DONE: every site holds the target bytes (apply)` |
| 37 | `NOTHING TO DO: every site already holds the target bytes (apply)` |
| 38 | `DONE: every site holds the target bytes (put back)` |
| 38 | `NOTHING TO DO: every site already holds the target bytes (put back)` |
| 37 / 38 | `!! refused: a guard or a site is not as it must be; nothing is written` |
| 37 / 38 | `NOT DONE: a step failed; every site this run touched was put back` |
| 37 / 38 | `UNDO INCOMPLETE: main-processor memory may be partly changed; cold boot the camera (battery out) before anything else` |
| all | `!! appFw.so is not in this process's list of mappings; nothing is written` |
| all | `!! /proc/self/mem open failed <n>; nothing is written` |

When pointers are present, every level also writes the line
`block in place at …, data …: staged N gets N commits N last N label N id 0x…` (or `no block in place`).

**This branch's difference from the A7 IV: the label slots are in the data segment.**
- readcheck.c counts a data-segment label slot that still holds the file's id as a stock site.
- So right after a successful apply, until the menu has called the block once (which makes the labels), level 36 says **PARTLY APPLIED**.
  After that it says APPLIED.
- Until then, a second apply rewrites the slots with their own bytes and says DONE, not NOTHING TO DO.
- Put back restores the slots in either state.
- If a slot's write fails during put back, its undo writes the file's id, not the runtime id. When that write fails too, the result is
  UNDO INCOMPLETE. This only happens under a write failure that persists.

## Checks

- **Block** (`build_dsqmenu_pp.py`): 245 emulated cases. They cover:
  - get, set and commit in movie and stills, all 9 × 9 transitions in both modes, mixed movie and stills states;
  - the write order;
  - refusals in playback and for foreign aliases;
  - S16 missing;
  - the guards of every line, an unknown SK, a half-written attempt, failed and lost writes, failed dlsym or alloc;
  - the straddling entry;
  - 7 native-Off cases (every other commit case also checks that Sony's commit is not called while Sony's setting is Off);
  - 13 label cases.
- **Geometry** (asserted in the builder): every rectangle above equals dsqmenu_v7's.
- **Menu machine** (`emu_dsq_menu_c2.py design:dsqmenu_fx2_v1`): 18 checks, all passing:
  - in movie and on stills: nine rows listed and shown, none greyed, Enter → commit(alias), pick → set(0..8), in the stills and movie
    custom-key lists, Fn menu unchanged, events → 1045, key screen 0xd4;
  - in playback: greyed, Enter refused, key disabled;
  - only +0x00, +0x04 and +0x60 of the row array are read;
  - the real native-Off path (Sony's apply stood in);
  - the already-Off path.
- **M1** (`emu_dsq_menu_c2.py all`): A7C II 19/19 and FX2 19/19, both evidence files byte for byte as before.
- **`check_built.py`**: U36 25, U37 27, U38 26 checks, all passing.
- **`emu_pb_pp.py`**: 89 checks, all passing. They cover:
  - stock READY, apply DONE and its write order, PARTLY APPLIED before the labels and APPLIED after, NOTHING TO DO, put back DONE and its
    reverse order, READY again, the block left mapped, re-apply with a new block;
  - partly applied states;
  - refusals: guards, sites, label slots, mappings, file offsets, pointers, the block's bytes, its row array, the trees;
  - write and mapping failures with their undo.

## Put back

U38 puts every menu site back and leaves the block mapped. **The coprocessor words stay as the last choice left them** until a menu choice
of 3:2 or a cold boot.
- **Choose 3:2 before U38.** 3:2 is exactly S16's state: line A 0, line B stock, the movie entries the whole panel, every stills word stock.
- **Choose 3:2 before S17** (S16's put back). S17 checks line A and the movie entries, and its guards include SS (0x1f9e98..) and SF
  (0x1f9f00..). Any other state makes S17 refuse.

## Not known / not run

- Nothing has run on an FX2: not the menu, the custom key, the labels, the native-Off step, any preview, or the levels.
- Whether Sony's de-squeeze calculator also replaces the ratio function on stills (the two unresolved conditions of 0x73518c).
- That the menu shows row texts from the option index's rows on this branch, as on the A7 IV.
- Sony's apply `0x29e3cf4` with value 0 (stood in), and its effect on the coprocessor.
- The flagged (100/235) picture with a de-squeeze state: line B is not used there, but line A's fit still applies.
- The frame widgets' rows on the FX2's rear panel (as for S16).
