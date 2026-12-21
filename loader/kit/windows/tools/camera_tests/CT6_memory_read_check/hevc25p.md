# HEVC at 25p on a PAL FX2 (firmware 1.01)

On a PAL FX2, XAVC HS 4K (HEVC) is 50p only. These steps make the **XAVC S 4K 25p 4:2:2 10-bit** settings record **HEVC** instead of AVC, on the same native 25p sensor drive that S 4K 25p uses every day. They change two instructions of the camera application's code in memory. A battery pull (10 seconds), or the restore plan, undoes them.

## Results (PAL FX2 1.01, 2026-11-28)

All clips were recorded with XAVC S 4K 25p 140M 4:2:2 10-bit. ffmpeg decodes each whole file with no errors, and no clip has a gap in its timestamps. In C056, C058 and C059 every frame is unique (ffmpeg framemd5). C057 was not checked for repeated frames.

| Plan | Clip | Video | Length |
|---|---|---|---|
| `s4khevc` | C056 | HEVC Rext 3840 × 2160, yuv422p10le, 25p, ~140 Mb/s, level 5.0 | 7.7 s |
| `s4khevc` | C057 | the same | 3 min 34 s (3.9 GB) |
| `s4khevc` | C058 | the same | 81 s |
| `og57hevc` | C059 | HEVC Rext **5760 × 3840**, yuv422p10le, 25p, **~301 Mb/s**, level 6.1, I and P only | 13.9 s |

The files have the same container as a real XAVC HS clip:

- major brand XAVC, compatible brands `XAVCmp42nrasiso6`;
- sample entry `hvc1`;
- PCM audio and the metadata track are kept;
- Sony's XML says `HEVC_3840_2160_M42210P@L5HT` and `captureFps="25.00p"`.

For C059, the XML still says 3840 × 2160, as the AVC 5.7K design's XML does.

REC starts and stops normally (one press).

**Apply and restore without a battery pull.** One connection to apply `s4khevc`, then C060 was recorded: HEVC, 6.2 s. Then one connection for `s4khevc_restore`: both words went from `mov w0,#7` back to `mov w0,#2`, read back. Then C061 was recorded: **H.264 High 4:2:2**, as stock. Both runs used the libraries in this branch.

## How to run

1. NTSC/PAL Selector: PAL. File Format **XAVC S 4K, 25p**, Record Setting **140M 4:2:2 10-bit**.
2. Switch to STILL, pull the battery for 10 seconds, put it back and switch on. Connect.
3. Run one plan:

   ```bash
   python fx2_batch.py s4khevc --pal --go --firmware-shown 1.01    # 4K 25p HEVC
   python fx2_batch.py og57hevc --pal --go --firmware-shown 1.01   # 5.7K open gate (og57 on PAL) + HEVC
   ```

4. Unplug, set MOVIE, record.
5. Finish with a battery pull, or with `s4khevc_restore` for `s4khevc`. While applied:
   - do not use XAVC S 4K 24p at 200M or 280M (the encoder has no HEVC 4K 24p at those rates);
   - do not change the file format or frame rate while `og57hevc` is applied.

## How it works

The app's wrapper `infra_wrapper_mpr::detail::mpr_SetMovieRecParam` (appFw.so 0x390f268) builds the `mpr::movieRecParam` for each recording. Its file-format switch picks the VideoParamComb (VPC) from `[in+0x24]`, where 0 means 4:2:0 8-bit and 1 means 4:2:2 10-bit:

| File format | 4:2:0 | 4:2:2 10-bit |
|---|---|---|
| XAVC HS 4K | 5 | 7 |
| XAVC S 4K | 0 | **2**, `mov w0,#2` at **0x390fa3c** |
| XAVC S HD | 1 | 3 |

VPC 2 is AVC, 3840 × 2160, 4:2:2, 10-bit, Long GOP. VPC 7 is the same with HEVC, which is what XAVC HS 4K 4:2:2 records. libmpr decodes the codec, chroma, bit depth and GOP from the VPC. So when this one value is 7, every part of the recorder asks for the HS 4K HEVC 4:2:2 stream.

- **`rdD` / `rdE`** (`helper_fx2/rdhevc.c`) change 0x390fa3c: `mov w0,#2` → `mov w0,#7`, and back.
- **`s25D` / `s25E`** (`helper_fx2/s25hevc.c`) change the same value in `convert2MovieMainParams` (0x390890c). Only `mpr_GetMovieRecStatus` and `mpr_GetMovieRemain` call that function.
  - Alone, this step leaves the file AVC, and the REC button needed several presses to stop.
  - Both plans apply it together with `rdD`, so the record path and the status path agree.

Each helper first checks three things:

- the SHA-256 of the whole function, with its one word read as stock;
- the word itself;
- that `/proc/self/maps` shows the range in appFw.so's code mapping (r-x).

Writing a code page splits the mapping, so the check walks consecutive lines. The helper then writes the word with the page made rwx, cleans and invalidates the caches, puts the page back to r-x, and reads the word back.

**What did not work:** setting only the codec byte of libmpr's `g_videoParamComb` row 2 (0x2cdc88) made only the encoder HEVC. The camera recorded 3 seconds, showed a red screen and restarted.

## Not tried

- NTSC: HS 4K already has 24p and 30p there.
- 100M, 4:2:0 (S 4K 4:2:0 is 8-bit AVC, VPC 0, and stays unchanged), and the S HD settings.
