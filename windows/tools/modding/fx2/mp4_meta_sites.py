"""The picture size the camera's MP4 writer puts in an open-gate file (libmpr.so 6.02): code sites, shared by build_ogfile.py and build_og57.py
(--meta) and checked by build/emu_mp4_meta.py. 2026-11-24, at the owner's request ("add the correct metadata tags inside the sony stream so we
dont have to remux with ffmpeg ... 5760x3840 and 3:2 instead of 3840x2160 16:9").

What an open-gate file says today, and what an ffmpeg remux changes (C0543 against C0543_fixed): the track header `tkhd` (display size),
the visual sample entry in `stsd` (hvc1 / avc1 width and height) and Sony's `PROF` uuid box (its video entry VPRF) all say 3840x2160; the
stream inside is 5760x3840 (or 3840x2560) with square pixels, so a file whose headers say the stream's size shows 3:2 with no aspect field.
Sony's XML in the file (NonRealTimeMeta: VideoLayout pixel / numOfVerticalLine / aspectRatio, VideoFrame videoCodec) is not changed here:
its size is the field the videoCodec name lookup (0x2504fc) is keyed on, and its aspect strings have no 3:2 (F201).

All three headers come from one place: the track config the writer set-up builds in 0x222b18 (called from 0x11f030 for a recording):
width at config +0x2a, height at +0x28, from immediates per format:
  0x222b90 / 0x222b94   `mov w6, #0x870` / `mov w7, #0xf00`   combs 0, 2 (and 9): XAVC S 4K, AVC
  0x222bdc / 0x222be0   `mov w6, #0x870` / `mov w7, #0xf00`   combs 5, 7: XAVC HS 4K, HEVC
Readers of that width and height (every halfword load of config +0x28/+0x2a in 0x220000-0x230000):
  0x226108  tkhd: width << 16, height << 16                                         any size
  0x2240cc  stsd entry: accepts widths 480, 640, 800, 1280, 1440, 1920, 3840, 4096, 7680, else returns 2 (track not built)
  0x225db8  PROF video entry: 0x2256fc profile id (by codec, width, chroma, frame rate, bit rate; else 3) and 0x225d30 pixel aspect (the
            same widths, else 3); on 3 the PROF entry is left out and 0x226108 does not finish the track (0x223cc0 skipped)
  0x222714  level label for PROF (by height, frame rate, bit rate): any other height gets a default; a label only
So 3840x2560 needs only the two heights; 5760x3840 also needs 5760 accepted by 0x2240cc and 0x225d30 (their 7680 compare -> 5760; 7680 is
no format of this camera) and 0x2256fc to take the UHD profile ids (its three width loads -> the constant 3840).
"""

MOVZ_W = lambda rd, imm: (0x52800000 | (imm << 5) | rd).to_bytes(4, "little")     # movz wRd, #imm (imm < 0x10000)

# (address, expected disassembly (mnemonic, operands), new instruction bytes for 2560 / 5760, why)
SIZE_SITES = {
    "avc_h": (0x222B90, ("mov", "w6, #0x870"), "MP4 track height, XAVC S 4K (AVC, combs 0, 2)"),
    "avc_w": (0x222B94, ("mov", "w7, #0xf00"), "MP4 track width, XAVC S 4K (AVC, combs 0, 2)"),
    "hevc_h": (0x222BDC, ("mov", "w6, #0x870"), "MP4 track height, XAVC HS 4K (HEVC, combs 5, 7)"),
    "hevc_w": (0x222BE0, ("mov", "w7, #0xf00"), "MP4 track width, XAVC HS 4K (HEVC, combs 5, 7)"),
}
WIDTH_SITES = [
    (0x224174, ("mov", "w1, #0x1e00"), "stsd entry set-up 0x2240cc: its 7680 compare -> 5760, so a 5760-wide entry is built (else it returns 2)"),
    (0x225D88, ("mov", "w0, #0x1e00"), "PROF pixel aspect 0x225d30: its 7680 compare -> 5760 (1:1), else it returns 3"),
]
PROFILE_SITES = [
    (0x225728, ("ldrh", "w3, [x1, #0x2a]"), "MOVW3", "PROF profile id 0x2256fc, AVC: width read -> the constant 3840 (the UHD ids)"),
    (0x225B64, ("ldrh", "w0, [x1, #0x2a]"), "MOVW0", "PROF profile id 0x2256fc, HEVC chroma code 2: width read -> the constant 3840"),
    (0x225BA8, ("ldrh", "w0, [x1, #0x2a]"), "MOVW0", "PROF profile id 0x2256fc, HEVC chroma code 1: width read -> the constant 3840"),
]


# FX3 7.02 (2026-11-25): the same writer, relinked (track config 0x21fec4, stsd entry 0x221464, PROF entry 0x223110, tkhd 0x223460, profile id
# 0x222a94, pixel aspect 0x223088, level label 0x21fad0: matched instruction by instruction against the A7 IV's, the track config 36 of 40 with
# its jump table rebuilt). Its two 4K heights; only 3840x2560 is a file of the FX3 kit.
# FX2 1.01 (2026-11-25, modding/FX2_PORT_ENCODER.md): the A7 IV's writer moved by -0x37b4 (track config 0x21f364, stsd entry 0x220918, PROF entry
# 0x222604, tkhd 0x222954, profile id 0x221f48, pixel aspect 0x22257c, level label 0x21ef60; matched instruction for instruction, the track
# config 155 of 160 with only its jump-table page offsets different). Its two 4K heights, at the A7 IV's places in the function.
OTHER_BUILDS = {"fx3_702": {"avc_h": (0x21FF3C, ("mov", "w6, #0x870"), "MP4 track height, XAVC S 4K (AVC)"),
                            "hevc_h": (0x220074, ("mov", "w6, #0x870"), "MP4 track height, XAVC HS 4K (HEVC)")},
                "fx2_101": {"avc_h": (0x21F3DC, ("mov", "w6, #0x870"), "MP4 track height, XAVC S 4K (AVC, combs 0, 2)"),
                            "hevc_h": (0x21F428, ("mov", "w6, #0x870"), "MP4 track height, XAVC HS 4K (HEVC, combs 5, 7)")},
                # FX30 6.01 (2026-11-26, modding/FX30_PORT_ENCODER.md): the FX3's writer 0x2c higher (track config 0x21fef0, stsd entry 0x221490,
                # PROF entry 0x22313c, tkhd 0x22348c, profile id 0x222ac0, pixel aspect 0x2230b4, level label 0x21fafc: each the FX3's whole body,
                # branch targets and page offsets aside).
                "fx30_601": {"avc_h": (0x21FF68, ("mov", "w6, #0x870"), "MP4 track height, XAVC S 4K (AVC)"),
                             "hevc_h": (0x2200A0, ("mov", "w6, #0x870"), "MP4 track height, XAVC HS 4K (HEVC)")}}


# A7C II 2.01 (2026-11-25): the A7 IV's writer moved as one block by -0x390c (track config 0x21f20c, stsd entry 0x2207c0, PROF entry 0x2224ac,
# tkhd 0x2227fc, profile id 0x221df0, pixel aspect 0x222424); every site found by 32 bytes of context, unique, same instruction. Both sizes
# (3840x2560 and 5760x3840), as on the A7 IV. Checked by build/emu_mp4_meta.py --build a7c2_201.
SHIFTED = {"a7c2_201": -0x390C}
# A1 II 4.00 (2026-11-26, modding/A1M2_PORT_ENCODER.md): the A7 IV's writer moved by +0x15c4 (track config 0x2240dc, stsd entry 0x225690, PROF entry
# 0x22737c); all seven size sites found by 68 bytes of context, unique, the same instruction. Checked by build/emu_mp4_meta.py --build a1m2_400.
SHIFTED["a1m2_400"] = 0x15C4
# FX2 1.01 (2026-11-27, the FX2's 5.7K port, GitHub issue 7): the A7 IV's writer moved by -0x37b4 (modding/FX2_PORT_ENCODER.md). All nine size sites
# (both sizes) found by 32 bytes of the A7 IV's context, unique, at A7 IV - 0x37b4, the same instructions. SHIFTED is looked up before OTHER_BUILDS,
# so the FX2's 3840x2560 heights come from here now: the same two sites, bytes and notes as its OTHER_BUILDS entry (ogfile2560_hs_s_fx2_v1/_v2
# rebuild byte for byte). Checked by build/emu_mp4_meta.py --build fx2_101 --both.
SHIFTED["fx2_101"] = -0x37B4
# A1 4.00 (ILCE-1, 2026-11-28, modding/A1_PORT_ENCODER.md): the A7 IV's writer moved by -0x3f3c (track config 0x21ebdc, stsd entry 0x220190, PROF
# entry 0x221e7c, tkhd 0x2221cc, profile id 0x2217c0, pixel aspect 0x221df4, level label 0x21e7d8): each function instruction for instruction
# (the track config 150 of 160 words, the 10 others its five jump-table ADRP/ADD pairs); all nine size sites found by 32 bytes of the A7 IV's
# context, unique, the same instructions (the A7S III's writer is the same block, at A1 + 0x5070). Checked by build/emu_mp4_meta.py --build a1_400.
SHIFTED["a1_400"] = -0x3F3C
# A7S III 5.01 (2026-11-28, the 4224x2816 state): the A7 IV's writer moved by +0x1134 (the A1's block + 0x5070). The two 4K heights are the sites of
# the contributed ogfile2560_hs_s_s3_v2 (0x223cc4, 0x223d10; repo a7siii-open-gate-test, pull request 4); all nine size sites hold the A7 IV's
# instructions there (check(), run by build_og57.py --build a7s3_501 --meta). Checked by build/emu_mp4_meta.py --build a7s3_501.
SHIFTED["a7s3_501"] = 0x1134
# ZV-E1 2.02 (2026-11-28, the ZV-E1's 4224x2816 state): the A7 IV's writer moved by -0x1ae04. The two 4K heights are the sites of the contributed
# ogfile2560_hs_s_zv_v2 (0x207d8c, 0x207dd8; repo zve1-open-gate-test, pull request 2, which ran on a ZV-E1); all nine size sites hold the A7 IV's
# instructions there (check(), run by build_og57.py --build zve1_202 --meta). Checked by build/run_og4224_emu_s3.py --build zve1_202.
SHIFTED["zve1_202"] = -0x1AE04
# A7R V 4.00 (ILCE-7RM5, 2026-11-29, modding/A7R5_PORT_ENCODER.md): the A7 IV's writer moved by -0x15c (track config 0x2229bc, stsd entry 0x223f70,
# PROF entry 0x225c5c, tkhd 0x225fac, profile id 0x2255a0, pixel aspect 0x225bd4, level label 0x2225b8): the whole block 0x220000-0x228000 of the
# A7 IV is there instruction for instruction but two log line numbers of the stsd entry (`mov w2`); all nine size sites found by 32 bytes of the
# A7 IV's context, unique, the same instructions. Checked by build/emu_mp4_meta.py --build a7r5_400.
SHIFTED["a7r5_400"] = -0x15C


# A6700 2.00 (2026-11-26, modding/A6700_PORT_ENCODER.md): the same writer source in another compile (libmpr.so 3,180,832 bytes). Track config
# 0x1ec14c (height in w5, width in w6; the same request and config layout), stsd entry set-up 0x1ed6e0, PROF video entry 0x1efa30, its profile id
# 0x1ef3d4 (three width loads, all `ldrh w0`) and pixel aspect 0x1ef9b4. Both sizes; the sites are those of the contributed A6700 kit
# (work/contrib/a6700_v1.0, build_a6700_designs.a6700_mp4_meta_sites), found again here by disassembly. Checked by emu_mp4_meta.py --build a6700_200.
A6700 = {"size": {"avc_h": (0x1EC1B8, 5, ("mov", "w5, #0x870"), "MP4 track height, XAVC S 4K and XAVC S-I 4K (AVC, combs 0, 2, 9)"),
                  "avc_w": (0x1EC1BC, 6, ("mov", "w6, #0xf00"), "MP4 track width, XAVC S 4K and XAVC S-I 4K (AVC, combs 0, 2, 9)"),
                  "hevc_h": (0x1EC2E8, 5, ("mov", "w5, #0x870"), "MP4 track height, XAVC HS 4K (HEVC, combs 5, 7)"),
                  "hevc_w": (0x1EC2EC, 6, ("mov", "w6, #0xf00"), "MP4 track width, XAVC HS 4K (HEVC, combs 5, 7)")},
         "width": [(0x1ED78C, 1, ("mov", "w1, #0x1e00"), "stsd entry set-up 0x1ed6e0: its 7680 compare -> 5760, so a 5760-wide entry is built (else it returns 2)"),
                   (0x1EFA00, 0, ("mov", "w0, #0x1e00"), "PROF pixel aspect 0x1ef9b4: its 7680 compare -> 5760 (1:1), else it returns 3")],
         "profile": [(0x1EF400, 0, ("ldrh", "w0, [x1, #0x2a]"), "PROF profile id 0x1ef3d4, AVC: width read -> the constant 3840 (the UHD ids)"),
                     (0x1EF828, 0, ("ldrh", "w0, [x1, #0x2a]"), "PROF profile id 0x1ef3d4, HEVC chroma code 2: width read -> the constant 3840"),
                     (0x1EF874, 0, ("ldrh", "w0, [x1, #0x2a]"), "PROF profile id 0x1ef3d4, HEVC chroma code 1: width read -> the constant 3840")]}


# FX30 6.01 (2026-11-28, the FX30's 5.7K step): all nine size sites of its writer (the FX3's relinked body 0x2c higher, see OTHER_BUILDS), read by
# disassembly: the two 4K branches of the track config 0x21fef0 hold `mov w6, #0x870` / `mov w7, #0xf00` in the A7 IV's registers; the stsd entry
# set-up 0x221490 and the PROF pixel aspect 0x2230b4 each hold one 7680 compare; the profile id 0x222ac0 has the A7 IV's three width loads (w3, w0,
# w0). The 3840x2560 answer is the two heights of OTHER_BUILDS["fx30_601"], byte for byte. Checked by emu_mp4_meta.py --build fx30_601 --both.
FULL = {"fx30_601": {"size": {"avc_h": (0x21FF68, ("mov", "w6, #0x870"), "MP4 track height, XAVC S 4K (AVC)"),
                              "avc_w": (0x21FF6C, ("mov", "w7, #0xf00"), "MP4 track width, XAVC S 4K (AVC)"),
                              "hevc_h": (0x2200A0, ("mov", "w6, #0x870"), "MP4 track height, XAVC HS 4K (HEVC)"),
                              "hevc_w": (0x2200A4, ("mov", "w7, #0xf00"), "MP4 track width, XAVC HS 4K (HEVC)")},
                     "width": [(0x221538, ("mov", "w1, #0x1e00"), "stsd entry set-up 0x221490: its 7680 compare -> 5760, so a 5760-wide entry is built (else it returns 2)"),
                               (0x22310C, ("mov", "w0, #0x1e00"), "PROF pixel aspect 0x2230b4: its 7680 compare -> 5760 (1:1), else it returns 3")],
                     "profile": [(0x222AEC, ("ldrh", "w3, [x1, #0x2a]"), "MOVW3", "PROF profile id 0x222ac0, AVC: width read -> the constant 3840 (the UHD ids)"),
                                 (0x222F28, ("ldrh", "w0, [x1, #0x2a]"), "MOVW0", "PROF profile id 0x222ac0, HEVC chroma code 2: width read -> the constant 3840"),
                                 (0x222F74, ("ldrh", "w0, [x1, #0x2a]"), "MOVW0", "PROF profile id 0x222ac0, HEVC chroma code 1: width read -> the constant 3840")]}}


# FX3 7.02 (2026-11-28, the FX3's 4224x2816 state): the FX30's nine sites 0x2c lower (the FX30's writer is the FX3's relinked body 0x2c higher).
# The two heights are OTHER_BUILDS["fx3_702"]'s, byte for byte; every site holds the instruction named here (check(), run by build_og57.py --meta).
FULL["fx3_702"] = {"size": {k: (v[0] - 0x2C,) + v[1:] for k, v in FULL["fx30_601"]["size"].items()},
                   "width": [(a - 0x2C, d, why.replace("0x221490", "0x221464").replace("0x2230b4", "0x223088")) for a, d, why in FULL["fx30_601"]["width"]],
                   "profile": [(a - 0x2C, d, kind, why.replace("0x222ac0", "0x222a94")) for a, d, kind, why in FULL["fx30_601"]["profile"]]}
assert (FULL["fx3_702"]["size"]["avc_h"][0], FULL["fx3_702"]["size"]["hevc_h"][0]) == (OTHER_BUILDS["fx3_702"]["avc_h"][0], OTHER_BUILDS["fx3_702"]["hevc_h"][0])


def sites_full(width, height, build):
    """A build whose nine sites are listed in FULL (the A7 IV's instructions and registers at its own addresses)."""
    assert (width, height) in ((3840, 2560), (5760, 3840), (4224, 2816)), "the open-gate files of the %s kit" % build
    t = FULL[build]
    s = t["size"]
    out = [(s[k][0], MOVZ_W(6, height), s[k][1], s[k][2] + f": 2160 -> {height}") for k in ("avc_h", "hevc_h")]
    if width != 3840:
        out += [(s[k][0], MOVZ_W(7, width), s[k][1], s[k][2] + f": 3840 -> {width}") for k in ("avc_w", "hevc_w")]
        out += [(a, MOVZ_W(1 if "w1" in d[1] else 0, width), d, why) for a, d, why in t["width"]]
        out += [(a, MOVZ_W(3 if kind == "MOVW3" else 0, 3840), d, why) for a, d, kind, why in t["profile"]]
    return sorted(out)


def sites_a6700(width, height):
    assert (width, height) in ((3840, 2560), (5760, 3840)), "the open-gate files of the A6700 kit"
    s = A6700["size"]
    out = [(s[k][0], MOVZ_W(s[k][1], height), s[k][2], s[k][3] + f": 2160 -> {height}") for k in ("avc_h", "hevc_h")]
    if width != 3840:
        out += [(s[k][0], MOVZ_W(s[k][1], width), s[k][2], s[k][3] + f": 3840 -> {width}") for k in ("avc_w", "hevc_w")]
        out += [(a, MOVZ_W(rd, width), d, why) for a, rd, d, why in A6700["width"]]
        out += [(a, MOVZ_W(rd, 3840), d, why) for a, rd, d, why in A6700["profile"]]
    return sorted(out)


def sites(width, height, build="a7iv_602"):
    """[(address, new 4 bytes, expected (mnemonic, operands) of the stock instruction, note)] for a file of width x height."""
    if build == "a6700_200":
        return sites_a6700(width, height)
    if build in FULL:
        return sites_full(width, height, build)
    if build in SHIFTED:
        return [(a + SHIFTED[build], new, want, why) for a, new, want, why in sites(width, height)]
    if build != "a7iv_602":
        assert (width, height) == (3840, 2560), "the open-gate file of the %s kit" % build
        s = OTHER_BUILDS[build]
        return sorted((s[k][0], MOVZ_W(6, height), s[k][1], s[k][2] + f": 2160 -> {height}") for k in ("avc_h", "hevc_h"))
    # 4672x3120: the native Super 35 file (build/build_og_s35.py, 2026-11-26); the same sites as 5760x3840 with other immediates (not run in emu_mp4_meta.py)
    # 4224x2816: the A7S III's whole-sensor file (build/build_og_s3_native.py, 2026-11-28); the same nine sites with other immediates
    assert (width, height) in ((3840, 2560), (5760, 3840), (4672, 3120), (4224, 2816)), "the open-gate files of this project"
    out = [(SIZE_SITES[k][0], MOVZ_W(6, height), SIZE_SITES[k][1], SIZE_SITES[k][2] + f": 2160 -> {height}") for k in ("avc_h", "hevc_h")]
    if width != 3840:
        out += [(SIZE_SITES[k][0], MOVZ_W(7, width), SIZE_SITES[k][1], SIZE_SITES[k][2] + f": 3840 -> {width}") for k in ("avc_w", "hevc_w")]
        out += [(a, MOVZ_W(1 if "w1" in d[1] else 0, width), d, why) for a, d, why in WIDTH_SITES]
        out += [(a, MOVZ_W(3 if kind == "MOVW3" else 0, 3840), d, why) for a, d, kind, why in PROFILE_SITES]
    return sorted(out)


def guards(lm, site_list):
    """Guards for the code sites: the 8 bytes before and after each site that are not themselves a site (instructions as in the file)."""
    taken = {a for a, *_ in site_list}
    out = []
    for a, *_ in site_list:
        for g in (a - 8, a + 4):
            span = [x for x in range(g, g + 8, 4) if x not in taken]
            for x in span:
                if not any(o["file_off"] == hex(x) for o in out):
                    out.append({"file_off": hex(x), "bytes": lm[x:x + 4].hex()})
    return out


def check(lm, site_list):
    import capstone
    md = capstone.Cs(capstone.CS_ARCH_ARM64, capstone.CS_MODE_ARM)
    for a, new, want, _ in site_list:
        got = next(md.disasm(lm[a:a + 4], a))
        assert (got.mnemonic, got.op_str) == want, (hex(a), got.mnemonic, got.op_str, want)
        assert len(new) == 4 and next(md.disasm(new, a)).mnemonic == "mov"
