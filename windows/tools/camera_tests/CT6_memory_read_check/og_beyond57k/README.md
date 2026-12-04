# Open gate beyond 5.7K (FX2 1.01, PAL)

Five frame sizes larger than 5760 × 3840, up to **6528 × 4288 (28 MP)**. Each one recorded on a PAL FX2 (firmware 1.01) on 2026-11-28. The patch only writes to the camera's memory, as the 5.7K test does. A battery pull (10 seconds) returns the camera to stock.

**PAL only.** The sensor steps are records of mode 0x880 (25p). On NTSC (mode 0x8c0), the plans refuse to run. Not tried on NTSC.

## Results

All files: XAVC S 4K, 25p, H.264 (the 300 Mbps design of the 5.7K test). ffmpeg decodes each whole file with no errors.

| Plan | Size | Pixel aspect (scaler steps) | Output units | Clip | Record setting | Frames | Video bit rate |
|---|---|---|---|---|---|---|---|
| `og5760x4224` | 5760 × 4224 | 1.100 | stock 30.8 MB | C051 | 140M 4:2:2 10-bit | 396 | ~257 Mb/s |
| `og6144x3968` | 6144 × 3968 | 0.969 | stock 30.8 MB | C052 | 140M 4:2:2 10-bit | 576 | ~287 Mb/s |
| `og6144x4096` | 6144 × 4096 (3:2) | 1.000 | 32.5 MB | C053 | 100M 4:2:0 8-bit | 336 | ~294 Mb/s |
| `og6528x4224` | 6528 × 4224 | 0.971 | 34.7 MB | C054 | 100M 4:2:0 8-bit | 252 | ~292 Mb/s |
| `og6528x4288` | 6528 × 4288 | 0.985 | 35.3 MB | C055 | 100M 4:2:0 8-bit | 264 | ~284 Mb/s |

For each file:

- No seam at the left/right split (column W/2). The column difference there is no larger than on the 8-pixel block grid.
- The last rows hold picture, not garbage.

The pixel aspect comes from the first-stage scaler steps (horizontal step / vertical step). It was not measured in the files. The MP4 headers say 1:1.

## How to run

1. NTSC/PAL Selector: PAL. File Format **XAVC S 4K, 25p**. Record Setting **100M 4:2:0 8-bit** from 6144 × 4096 up; 4:2:2 10-bit ran at the two smaller sizes. APS-C/Super 35 off, S&Q off.
2. Switch to STILL, pull the battery for 10 seconds, put it back and switch on.
3. Connect, then run one plan:

   ```bash
   python fx2_batch.py og6528x4288 --pal --dry-run
   python fx2_batch.py og6528x4288 --pal --go --firmware-shown 1.01
   ```

4. Unplug, set MOVIE, record.
5. **End with a battery pull. Do not change the file format or the frame rate while a plan is applied.**
   - With `og6528x4224` applied, switching to XAVC HS 4K (50p only on PAL) crashed the image processor: `REMOTE Exception detected:irq93` in the kernel log, then a warm reboot to stock.
   - Change the settings after the battery pull, on the stock camera.

Each plan is `check L13 <sensor> <output> <encoder> S16` in one connection, the same shape as `og57` on PAL (`check L13 J5 K16 K19 S16`).

Record 4:2:0 above about 25 MP. The encoder's 4:2:2 10-bit reference frames would need about 100.7 MB at 6144 × 4096. Its frame-buffer block holds 100.8 MB. 4:2:2 was not tried at these sizes.

## How it works

Each size changes three things.

### 1. Sensor: first-stage scaler records (steps `?5` / `?6`)

These are the two records at 0xdf9958 (left half) and 0xdfa510 (right half), 3000 bytes each. `width_model.py` holds the planner rules that give the geometry for any W × H. The geometry includes the scale steps, the phases, the column and row pads, the left/right source windows and the seam overlap. `gen_width_records.py` then does these steps:

- It fits each u16 word that differs from stock as `s·P + b·colpad + e·rowpad + c`. `P` is one planner parameter. The fit uses the kit's three PAL designs: `ogsq880` (4336 × 2438), `ogh2560880` (4336 × 2560) and `og57n880` (5760 × 3840).
- It predicts each word for the new size. It stops if two models that fit predict different values.
- The "Dev" words wrap at `cols/2 + 22` (hypothesis H1). 6144 confirmed H1 on the camera.
- At 6528, the computed left source width is 3544. At every tested width it is 3548. The fit cannot tell the two apart, so `--pin-srcw` keeps 3548. The left half then reads 4 spare source columns.

### 2. Output: size word and output units (steps `?16` / `?17`)

The steps start from `og57cp_fx2_v3`, with the output-size word 0x18f60f8 set to W × H.

The output frames come from **three memory-manager units, key 0x5f2**. They are in the coprocessor RAM table, at 0x2482230, 0x2482244 and 0x2482258. Each record is 20 bytes: key, size, 0x10f, 0, flag. Stock size: 30,824,400 bytes. `og57cp` already points row 241 at their list (0x24bbd00). 5760 × 4224 still fits in the stock size.

For larger frames, the steps write the three size fields. Guards check the key and ref words of each record first. The camera uses the new size. The largest that ran is 35,258,368 bytes, three of which use 105.8 MB. The units seem to share a 106,954,752-byte region (key 0x39). This is inferred: no field ties the units to it.

### 3. Encoder (steps `?19` / `?20`)

The steps start from `ogfile57r300m1_fx2_v4`. They change these values:

- the raster W × H, 1.5·W and H/2 (the rows of the first encoder core);
- the MP4 track size;
- the stsd and PROF width compares, which were 5760.

## Limits found

- **Width:** a multiple of 128. Tried up to 6528.
- **Height: a multiple of 64.** Every height that worked is one: 3840, 3968, 4096, 4224, 4288. 4320 failed twice:
  - 6528 × 4320 (output units 35.5 MB): live view ran, then the camera hung at REC. No file was written, and the Mac lost USB.
  - 6144 × 4320 (output units 33.6 MB, 6.3 MB of the region free): live view froze as soon as MOVIE was set. REC did not start.
  - So the failure follows the height, not the memory.
- **Settings:** do not change the file format or the frame rate while applied (see "How to run").

## Reproduce

```bash
cd og_beyond57k
python3 gen_width_records.py 6528 4288 H1 --pin-srcw
python3 make_og_headers.py 6528 4288 og6528x4288n880_H1_records.json 6528g 35258368
```

`make_og_headers.py` writes the three headers to `../helper`. The fifth argument is the output-unit size in bytes. Leave it out to keep the stock size. All 15 headers here regenerate with these two scripts:

- 5760 × 4224, tag `4224`;
- 6144 × 3968, tag `6144`;
- 6144 × 4096, tag `6144t`, units 32,505,856;
- 6528 × 4224, tag `6528m`, units 34,734,080;
- 6528 × 4288, tag `6528g`, units 35,258,368.

For `og5760x4224`, only the first comment line differs. The libraries were built from `helper/readcheck.c`, unchanged from main. The build used zig 0.13 (`zig cc -target aarch64-linux-gnu`) with the kit's flags. All 30 rebuild byte for byte:

- `?5` / `?6`: `-DSITES_H`, `-DDESIGN_LABEL`, `-DIMAGER=0x1750860UL -DCTRL_DRVPARAM=0x6acU -DREC=0x170U`;
- `?16` / `?17`: `-DWORDS_H`;
- `?19` / `?20`: `-DMP_H`, `-DAVCAM_PHYS=0x401000000UL`.

Step letters: V (5760 × 4224), X (6144 × 3968), Z (6144 × 4096), T (6528 × 4224), D (6528 × 4288).

## Other findings (no code here)

**HEVC at 25p on PAL.** XAVC HS 4K is 50p only on PAL.

- Patching `convert2MovieMainParams` in appFw changed only the remaining-time path. The file stayed AVC.
- Setting the codec byte of `g_videoParamComb` row 2 (libmpr 0x2cdc88) to HEVC changed only the encoder side. The camera recorded 3 seconds, showed a red screen and restarted.
- The record path takes its parameters from another source. Not found yet.
