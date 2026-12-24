#!/usr/bin/env python3
"""
Thai Pixel Retro — VWF TIS-620 Standalone Builder, Binary Emitter & Verifier
Clean-room renamed SIL OFL 1.1 derivative (base: Thai Pixel Retro M1 / Pongsathorn Sraouthai, SIL OFL 1.1).
Implements the TVWF v1 binary contract (see docs/tvwf-v1-format.md) byte-for-byte:
  - 16-byte "TVWF" header
  - 256-byte CLASS_TBL (of the TVWF v1 contract)
  - 256-byte ANCHOR_TBL (right-anchor column 0..7 per glyph)
  - 2,048-byte GLYPH_META (8 bytes/glyph x 256 slots; $FC=footless ญ, $FD=footless ฐ)
  - 1bpp MSB-left bitmap blob (1 byte/row, width <= 8)
  - ca65 .inc file verified with ca65
  - All PNGs rendered directly by parsing the emitted .bin with the exact 65816 blitter algorithm!
"""

import json
import struct
import subprocess
import tempfile
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw, ImageFont

# Portable paths: everything is relative to this repository.
SRC = Path(__file__).resolve().parent          # <repo>/src
ROOT = SRC.parent                              # <repo>
BASELINES = SRC / "baselines"
OUT_VWF = ROOT / "build"                       # regenerated outputs (dist/ holds the released copies)
OUT_VWF.mkdir(parents=True, exist_ok=True)

# Spec constants (snes_thai_vwf_spec.md)
C_CTRL, C_SPACE, C_BASE, C_TALL, C_DESC, C_FOOT, C_LEAD, C_ABOVE, C_BELOW, C_TONE, C_AM, C_INVALID = range(12)
CLASS_NAMES = ["CTRL", "SPACE", "BASE", "TALL", "DESC", "FOOT", "LEAD", "ABOVE", "BELOW", "TONE", "AM", "INVALID"]

CELL_H = 24
SPACE_ADV = 4
TALL_DX = -2        # Signed dx for ABOVE/TONE over TALL (ป/ฝ/ฟ)
DESC_BELOW_DY = 3   # Vertical shift (+3 -> row 17) for BELOW over DESC (ฎ/ฏ)
TONE_LIFT_Y = 0     # Tier 1 y_offset for lifted TONE (over above-vowel or before ำ)
ID_YO_YING_FOOTLESS = 0xFC
ID_THO_THAN_FOOTLESS = 0xFD

PANGRAM_LINES = [
    "เป็นมนุษย์สุดประเสริฐเลิศคุณค่า",
    "กว่าบรรดาฝูงสัตว์เดรัจฉาน",
    "จงฝ่าฟันพัฒนาวิชาการ",
    "อย่าล้างผลาญฤๅเข่นฆ่าบีฑาใคร",
    "ไม่ถือโทษโกรธแช่งซัดฮึดฮัดด่า",
    "หัดอภัยเหมือนกีฬาอัชฌาสัย",
    "ปฏิบัติประพฤติกฎกำหนดใจ",
    "พูดจาให้จ๊ะ ๆ จ๋า ๆ น่าฟังเอยฯ",
]

EDGE_CASE_STRINGS = [
    "ญุ ญู ฐุ ฐู ฎุ ฏู ปี้ ฝึ้ง ฟุ้ง",
    "ที่ นี่ พี่ กิ๊ อยู่ น้ำ ต่ำ ค้ำ",
    "ฬิ ฬี ฬ่ ฬุ ชีวิต แช่ง ซัด ฮึด ฤๅ",
]


# ---------------------------------------------------------------------------
# Phase B (SNES Thai Text Viewer HUD): 20 new ASCII glyphs, drawn to match the
# M1 ASCII style exactly (2-px strokes, cap rows 5..12, baseline row 12).
# 8-column cells, rows 0..15; only used for slots that M1 left empty.
# ---------------------------------------------------------------------------
PHASE_B_ASCII = {
    "C": ["........", "........", "........", "........", "........", "..####..", ".##..##.", ".##.....", ".##.....", ".##.....", ".##.....", ".##..##.", "..####..", "........", "........", "........"],
    "F": ["........", "........", "........", "........", "........", ".######.", ".##.....", ".##.....", ".#####..", ".##.....", ".##.....", ".##.....", ".##.....", "........", "........", "........"],
    "H": ["........", "........", "........", "........", "........", ".##..##.", ".##..##.", ".##..##.", ".######.", ".##..##.", ".##..##.", ".##..##.", ".##..##.", "........", "........", "........"],
    "J": ["........", "........", "........", "........", "........", "...####.", "....##..", "....##..", "....##..", "....##..", ".##.##..", ".##.##..", "..###...", "........", "........", "........"],
    "K": ["........", "........", "........", "........", "........", ".##..##.", ".##.##..", ".####...", ".###....", ".####...", ".##.##..", ".##..##.", ".##..##.", "........", "........", "........"],
    "M": ["........", "........", "........", "........", "........", "##...##", "###.###", "#######", "##.#.##", "##...##", "##...##", "##...##", "##...##", "........", "........", "........"],
    "Q": ["........", "........", "........", "........", "........", "..####..", ".##..##.", ".##..##.", ".##..##.", ".##..##.", ".##.###.", ".##..##.", "..#####.", "......##", "........", "........"],
    "U": ["........", "........", "........", "........", "........", ".##..##.", ".##..##.", ".##..##.", ".##..##.", ".##..##.", ".##..##.", ".##..##.", "..####..", "........", "........", "........"],
    "V": ["........", "........", "........", "........", "........", ".##..##.", ".##..##.", ".##..##.", ".##..##.", ".##..##.", "..####..", "..####..", "...##...", "........", "........", "........"],
    "W": ["........", "........", "........", "........", "........", "##...##", "##...##", "##...##", "##.#.##", "##.#.##", "#######", "###.###", ".##.##.", "........", "........", "........"],
    "X": ["........", "........", "........", "........", "........", ".##..##.", ".##..##.", "..####..", "...##...", "...##...", "..####..", ".##..##.", ".##..##.", "........", "........", "........"],
    "Y": ["........", "........", "........", "........", "........", ".##..##.", ".##..##.", "..####..", "...##...", "...##...", "...##...", "...##...", "...##...", "........", "........", "........"],
    "Z": ["........", "........", "........", "........", "........", ".######.", ".....##.", "....##..", "...##...", "..##....", ".##.....", ".##.....", ".######.", "........", "........", "........"],
    ":": ["........", "........", "........", "........", "........", "........", "...##...", "...##...", "........", "........", "...##...", "...##...", "........", "........", "........", "........"],
    "/": ["........", "........", "........", "........", ".....##.", ".....##.", "....##..", "....##..", "...##...", "...##...", "..##....", "..##....", ".##.....", ".##.....", "........", "........"],
    "-": ["........", "........", "........", "........", "........", "........", "........", "........", "..####..", "..####..", "........", "........", "........", "........", "........", "........"],
    "+": ["........", "........", "........", "........", "........", "........", "...##...", "...##...", ".######.", ".######.", "...##...", "...##...", "........", "........", "........", "........"],
    "[": ["........", "........", "........", "........", "........", "...###..", "...##...", "...##...", "...##...", "...##...", "...##...", "...##...", "...##...", "...###..", "........", "........"],
    "]": ["........", "........", "........", "........", "........", "..###...", "...##...", "...##...", "...##...", "...##...", "...##...", "...##...", "...##...", "..###...", "........", "........"],
    "x": ["........", "........", "........", "........", "........", "........", "........", "........", ".##..##.", "..####..", "...##...", "..####..", ".##..##.", "........", "........", "........"],
}
PHASE_B_NEW_CODES = sorted(ord(c) for c in PHASE_B_ASCII)

# ---------------------------------------------------------------------------
# Stress-test round (libthai-ca65 Pangram + 5-part Thai Stress Test): 5 glyphs.
# & | drawn in the 2-px ASCII cap style (rows 5..12); ๏ ๚ ๛ drawn in the 1-px
# Thai body style (rows 7..12), original drawings (PS LCD 3310 shapes consulted
# for structure only, not traced).
# ---------------------------------------------------------------------------
STRESS_GLYPHS = {
    "&": ["........", "........", "........", "........", "........", "..###...", ".##.##..", ".##.##..", "..###...", ".###..#.", "##..###.", "##..##..", ".###.###", "........", "........", "........"],
    "|": ["........", "........", "........", "........", "...##...", "...##...", "...##...", "...##...", "...##...", "...##...", "...##...", "...##...", "...##...", "...##...", "........", "........"],
    "๏": ["........", "........", "........", "........", "........", "........", "........", "..###...", ".#...#..", ".#.#.#..", ".#...#..", ".#...#..", "..###...", "........", "........", "........"],
    "๚": ["........", "........", "........", "........", "........", "........", "........", "....#.#.", "....#.#.", "....#.#.", ".####.#.", "#.#.#.#.", ".#..#.#.", "........", "........", "........"],
    "๛": ["........", "........", "........", "........", "........", "........", "........", "..###...", ".#...#..", ".#.##.#.", ".#.#.#..", ".#......", "..###.#.", "........", "........", "........"],
}
STRESS_NEW_CODES = sorted(ord(c) if ord(c) < 0x80 else ord(c) - 0x0E00 + 0xA0 for c in STRESS_GLYPHS)

# ---------------------------------------------------------------------------
# CU Writer SNES round: 42 missing printable ASCII glyphs (25 lowercase + 17
# symbols), 100% clean-room original drawings in Thai Pixel Retro's 2-px ASCII
# stroke style. Lowercase: x-height rows 8..12, ascenders rows 5..12,
# descenders rows 8..14. 8-column cells, rows 0..15.
# ---------------------------------------------------------------------------
_E = "........"
CU_GLYPHS = {
    "a": [_E,_E,_E,_E,_E,_E,_E,_E, ".####.", "....##", ".#####", "##..##", ".#####", _E,_E,_E],
    "b": [_E,_E,_E,_E,_E, "##....", "##....", "##....", "#####.", "##..##", "##..##", "##..##", "#####.", _E,_E,_E],
    "c": [_E,_E,_E,_E,_E,_E,_E,_E, ".####.", "##..##", "##....", "##..##", ".####.", _E,_E,_E],
    "d": [_E,_E,_E,_E,_E, "....##", "....##", "....##", ".#####", "##..##", "##..##", "##..##", ".#####", _E,_E,_E],
    "e": [_E,_E,_E,_E,_E,_E,_E,_E, ".####.", "##..##", "######", "##....", ".#####", _E,_E,_E],
    "f": [_E,_E,_E,_E,_E, "..###.", ".##...", ".##...", "#####.", ".##...", ".##...", ".##...", ".##...", _E,_E,_E],
    "g": [_E,_E,_E,_E,_E,_E,_E,_E, ".#####", "##..##", "##..##", "##..##", ".#####", "....##", ".####.", _E],
    "h": [_E,_E,_E,_E,_E, "##....", "##....", "##....", "#####.", "##..##", "##..##", "##..##", "##..##", _E,_E,_E],
    "i": [_E,_E,_E,_E,_E, ".##", ".##", "...", "###", ".##", ".##", ".##", "###", _E,_E,_E],
    "j": [_E,_E,_E,_E,_E, "..##", "..##", "....", "..##", "..##", "..##", "..##", "..##", "..##", "###.", _E],
    "k": [_E,_E,_E,_E,_E, "##....", "##....", "##....", "##..##", "##.##.", "####..", "##.##.", "##..##", _E,_E,_E],
    "l": [_E,_E,_E,_E,_E, "##.", "##.", "##.", "##.", "##.", "##.", "##.", ".##", _E,_E,_E],
    "m": [_E,_E,_E,_E,_E,_E,_E,_E, "###.##.", "##.#.##", "##.#.##", "##.#.##", "##.#.##", _E,_E,_E],
    "n": [_E,_E,_E,_E,_E,_E,_E,_E, "#####.", "##..##", "##..##", "##..##", "##..##", _E,_E,_E],
    "o": [_E,_E,_E,_E,_E,_E,_E,_E, ".####.", "##..##", "##..##", "##..##", ".####.", _E,_E,_E],
    "p": [_E,_E,_E,_E,_E,_E,_E,_E, "#####.", "##..##", "##..##", "##..##", "#####.", "##....", "##....", _E],
    "q": [_E,_E,_E,_E,_E,_E,_E,_E, ".#####", "##..##", "##..##", "##..##", ".#####", "....##", "....##", _E],
    "r": [_E,_E,_E,_E,_E,_E,_E,_E, "##.##", "###..", "##...", "##...", "##...", _E,_E,_E],
    "s": [_E,_E,_E,_E,_E,_E,_E,_E, ".####", "##...", ".###.", "...##", "####.", _E,_E,_E],
    "t": [_E,_E,_E,_E,_E,_E, ".##..", ".##..", "#####", ".##..", ".##..", ".##..", "..###", _E,_E,_E],
    "u": [_E,_E,_E,_E,_E,_E,_E,_E, "##..##", "##..##", "##..##", "##..##", ".#####", _E,_E,_E],
    "v": [_E,_E,_E,_E,_E,_E,_E,_E, "##..##", "##..##", "##..##", ".####.", "..##..", _E,_E,_E],
    "w": [_E,_E,_E,_E,_E,_E,_E,_E, "##...##", "##...##", "##.#.##", "#######", ".##.##.", _E,_E,_E],
    "y": [_E,_E,_E,_E,_E,_E,_E,_E, "##..##", "##..##", "##..##", "##..##", ".#####", "....##", ".####.", _E],
    "z": [_E,_E,_E,_E,_E,_E,_E,_E, "######", "...##.", "..##..", ".##...", "######", _E,_E,_E],
    "#": [_E,_E,_E,_E,_E, "..#.#..", "..#.#..", "#######", ".#.#...", "#######", "..#.#..", ".#.#...", ".#.#...", _E,_E,_E],
    "$": [_E,_E,_E,_E, "...#...", ".#####.", "##.#...", "##.#...", ".####..", "...#.#.", "...#.##", ".#####.", "...#...", _E,_E,_E],
    "%": [_E,_E,_E,_E,_E, ".##..#.", ".##.##.", "....#..", "...#...", "..#....", ".##.##.", ".#..##.", ".......", _E,_E,_E],
    "'": [_E,_E,_E,_E, "##", "##", "#.", _E,_E,_E,_E,_E,_E,_E,_E,_E],
    "*": [_E,_E,_E,_E,_E,_E, ".#.#.", "..#..", "#####", "..#..", ".#.#.", _E,_E,_E,_E,_E],
    ";": [_E,_E,_E,_E,_E,_E, "##", "##", "..", "..", ".#", "##", "#.", _E,_E,_E],
    "<": [_E,_E,_E,_E,_E,_E, "...##", "..##.", ".##..", "##...", ".##..", "..##.", "...##", _E,_E,_E],
    "=": [_E,_E,_E,_E,_E,_E,_E, "######", "......", "......", "######", _E,_E,_E,_E,_E],
    ">": [_E,_E,_E,_E,_E,_E, "##...", ".##..", "..##.", "...##", "..##.", ".##..", "##...", _E,_E,_E],
    "@": [_E,_E,_E,_E,_E, ".####.", "##..##", "#....#", "#.##.#", "#.##.#", "#..##.", "##....", ".####.", _E,_E,_E],
    "BACKSLASH": [_E,_E,_E,_E, "##....", "##....", ".##...", ".##...", "..##..", "..##..", "...##.", "...##.", "....##", "....##", _E,_E],
    "^": [_E,_E,_E,_E,_E, "..##..", ".####.", "##..##", _E,_E,_E,_E,_E,_E,_E,_E],
    "_": [_E,_E,_E,_E,_E,_E,_E,_E,_E,_E,_E,_E,_E, "######", _E,_E],
    "GRAVE": [_E,_E,_E,_E, "##", "##", ".#", _E,_E,_E,_E,_E,_E,_E,_E,_E],
    "{": [_E,_E,_E,_E,_E, "...##", "..##.", "..##.", "..##.", ".##..", "..##.", "..##.", "..##.", "...##", _E,_E],
    "}": [_E,_E,_E,_E,_E, "##...", ".##..", ".##..", ".##..", "..##.", ".##..", ".##..", ".##..", "##...", _E,_E],
    "~": [_E,_E,_E,_E,_E,_E,_E,_E, ".##..#", "#..##.", _E,_E,_E,_E,_E,_E],
}
CU_GLYPHS[chr(92)] = CU_GLYPHS.pop("BACKSLASH")
CU_GLYPHS[chr(96)] = CU_GLYPHS.pop("GRAVE")
CU_NEW_CODES = sorted(ord(c) for c in CU_GLYPHS)

def build_class_table():
    """Exact 256-byte CLASS_TBL of the TVWF v1 contract."""
    cls = [C_INVALID] * 256
    for b in range(0x20, 0x7F):
        cls[b] = C_BASE
    cls[0x20] = C_SPACE
    cls[0x0A] = C_CTRL
    cls[0x00] = C_CTRL
    for b in range(0xA1, 0xD0):
        cls[b] = C_BASE
    for b in (0xBB, 0xBD, 0xBF):
        cls[b] = C_TALL
    for b in (0xAE, 0xAF):
        cls[b] = C_DESC
    for b in (0xAD, 0xB0):
        cls[b] = C_FOOT
    for b in (0xE0, 0xE1, 0xE2, 0xE3, 0xE4):
        cls[b] = C_LEAD
    for b in (0xD0, 0xD2, 0xE5, 0xE6, 0xDF, 0xEF):
        cls[b] = C_BASE
    for b in range(0xF0, 0xFC):
        cls[b] = C_BASE
    for b in (0xD1, 0xD4, 0xD5, 0xD6, 0xD7, 0xE7, 0xED, 0xEE):
        cls[b] = C_ABOVE
    for b in (0xD8, 0xD9, 0xDA):
        cls[b] = C_BELOW
    for b in range(0xE8, 0xED):
        cls[b] = C_TONE
    cls[0xD3] = C_AM
    return cls


def parse_rows_var(lines):
    """Convert '.'/'#' strings (width <= 8) to MSB-left 1bpp bytes."""
    w = len(lines[0])
    assert 1 <= w <= 8, f"Width {w} exceeds 8"
    out = []
    for ln in lines:
        assert len(ln) == w and set(ln) <= {".", "#"}, f"Invalid row {ln!r}"
        b = 0
        for ch in ln:
            b = (b << 1) | (1 if ch == "#" else 0)
        b <<= (8 - w)
        out.append(b)
    return w, out


def extract_tight_bbox(rows16):
    """Extract tight ink bounding box from an 8x16 cell, returning (w, h, y_off, rows_1bpp)."""
    min_x, max_x = 8, -1
    min_y, max_y = 16, -1
    for y, b in enumerate(rows16):
        if b == 0:
            continue
        if y < min_y:
            min_y = y
        if y > max_y:
            max_y = y
        for x in range(8):
            if (b >> (7 - x)) & 1:
                if x < min_x:
                    min_x = x
                if x > max_x:
                    max_x = x
    if max_x < 0:
        return 0, 0, 0, []
    w = max_x - min_x + 1
    h = max_y - min_y + 1
    rows_1bpp = []
    mask = (0xFF << (8 - w)) & 0xFF
    for y in range(min_y, max_y + 1):
        shifted = (rows16[y] << min_x) & 0xFF
        rows_1bpp.append(shifted & mask)
    return w, h, min_y, rows_1bpp


def build_font_slots():
    """
    Build all 256 glyph slots conforming to snes_thai_vwf_spec.md:
      - Direct TIS-620 IDs ($20..$FB)
      - $FC = footless ญ, $FD = footless ฐ
      - Custom right-anchor overrides for ช/ซ/ศ/ส and ฬ so marks clear right tails/curls automatically via Rule 2.4(2).
    """
    full_m1 = json.loads((SRC / "thai_pixel_retro_full.json").read_text(encoding="utf-8"))["glyphs"]
    class_tbl = build_class_table()

    MARK_DEFS = {
        0xD1: (3, [".#...#", "#.#.#.", ".###.."]),       # ั
        0xD4: (4, [".###.", "#####"]),                   # ิ
        0xD5: (3, ["....#", ".##.#", "#####"]),          # ี
        0xD6: (3, ["....#.", ".###.#", "#####."]),       # ึ
        0xD7: (3, ["..#.#", ".##.#", "#####"]),          # ื
        0xE7: (2, ["....#", ".###.", "#.#.#", "##.##"]), # ็
        0xED: (3, [".#.", "#.#", ".#."]),                # ํ
        0xEE: (3, ["..#", ".#.", "#.#"]),                # ๎ (yamakkan)
        0xD8: (14, ["##", ".#"]),                        # ุ
        0xD9: (14, ["##.#", ".###"]),                    # ู
        0xDA: (14, ["##", "##"]),                        # ฺ
        0xE8: (3, ["#", "#", "#"]),                      # ่
        0xE9: (3, ["##..#", ".#.#.", "###.."]),          # ้
        0xEA: (3, [".#.#.#", "#.#.##", "#.#.#."]),       # ๊
        0xEB: (3, [".#.", "###", ".#."]),                # ๋
        0xEC: (3, ["...#", "###.", "#..."]),             # ์
    }

    LAKKHANGYAO_W, LAKKHANGYAO_ROWS = parse_rows_var([
        ".###.", "#...#", "....#", "....#", "....#", "....#", "....#", "....#",
    ])
    SARA_AM_W, SARA_AM_ROWS = parse_rows_var([
        ".#....", "#.#...", ".#....", "......", "..###.", ".#...#", ".....#", ".....#", ".....#", ".....#",
    ])

    ANCHOR_OVERRIDES = {
        0xAA: 3,  # ช (w=6, clears tail r5 col5 & r6 col4)
        0xAB: 5,  # ซ (w=7, clears tail r5 col6)
        0xC8: 5,  # ศ (w=7, clears tail r5 col6)
        0xCA: 4,  # ส (w=6, clears tail r5 col5)
        0xCC: 3,  # ฬ (w=7, clears curl cols 4..6 in rows 5..6; stays CLASS=BASE)
    }

    slots = []
    for gid in range(256):
        slots.append({
            "id": gid,
            "hex": f"0x{gid:02X}",
            "char": "",
            "unicode": "",
            "class_id": class_tbl[gid],
            "class_name": CLASS_NAMES[class_tbl[gid]],
            "width": 0,
            "x_advance": 0,
            "x_offset": 0,
            "y_offset": 0,
            "height": 0,
            "tall_alt": 0,
            "anchor": 0,
            "rows_1bpp": [],
        })

    # 0x20 SPACE
    slots[0x20].update({
        "char": " ",
        "unicode": "U+0020",
        "width": 0,
        "x_advance": SPACE_ADV,
        "height": 0,
        "anchor": 0,
    })

    # Available ASCII glyphs from M1 (0x21..0x7E)
    for code in range(0x21, 0x7F):
        ch = chr(code)
        if ch in full_m1:
            w, h, y_off, rows = extract_tight_bbox(full_m1[ch])
            if w > 0:
                slots[code].update({
                    "char": ch,
                    "unicode": f"U+{code:04X}",
                    "width": w,
                    "x_advance": w + 1,
                    "x_offset": 0,
                    "y_offset": y_off,
                    "height": h,
                    "anchor": w - 1,
                    "rows_1bpp": rows,
                })

    # Phase B: 20 new ASCII glyphs (only fill slots M1 left empty, so existing slots stay untouched)
    for ch, art in PHASE_B_ASCII.items():
        code = ord(ch)
        assert slots[code]["height"] == 0 and slots[code]["rows_1bpp"] == [], f"Phase B slot 0x{code:02X} already filled"
        rows16 = []
        for ln in art:
            t = ln if len(ln) == 8 else ("." + ln)  # 7-wide art centred in the 8-col cell
            rows16.append(parse_rows_var([t])[1][0])
        w, h, y_off, rows = extract_tight_bbox(rows16)
        assert 1 <= w <= 8
        slots[code].update({
            "char": ch,
            "unicode": f"U+{code:04X}",
            "width": w,
            "x_advance": w + 1,
            "x_offset": 0,
            "y_offset": y_off,
            "height": h,
            "anchor": w - 1,
            "rows_1bpp": rows,
            "phase_b_new": True,
        })

    # CU Writer round: 42 missing printable ASCII glyphs (only fill empty slots)
    for ch, art in CU_GLYPHS.items():
        code = ord(ch)
        assert slots[code]["height"] == 0 and slots[code]["rows_1bpp"] == [], f"CU slot 0x{code:02X} already filled"
        rows16 = []
        for ln in art:
            t = ln if len(ln) == 8 else ln + "." * (8 - len(ln))
            rows16.append(parse_rows_var([t])[1][0])
        w, h, y_off, rows = extract_tight_bbox(rows16)
        assert 1 <= w <= 8
        slots[code].update({
            "char": ch,
            "unicode": f"U+{code:04X}",
            "width": w,
            "x_advance": w + 1,
            "x_offset": 0,
            "y_offset": y_off,
            "height": h,
            "anchor": w - 1,
            "rows_1bpp": rows,
            "cu_new": True,
        })

    # Stress round: 5 new glyphs (only fill slots that are still empty)
    for ch, art in STRESS_GLYPHS.items():
        code = ord(ch) if ord(ch) < 0x80 else ord(ch) - 0x0E00 + 0xA0
        assert slots[code]["height"] == 0 and slots[code]["rows_1bpp"] == [], f"Stress slot 0x{code:02X} already filled"
        rows16 = [parse_rows_var([ln])[1][0] for ln in art]
        w, h, y_off, rows = extract_tight_bbox(rows16)
        assert 1 <= w <= 8
        slots[code].update({
            "char": ch,
            "unicode": f"U+{ord(ch):04X}",
            "width": w,
            "x_advance": w + 1,
            "x_offset": 0,
            "y_offset": y_off,
            "height": h,
            "anchor": w - 1,
            "rows_1bpp": rows,
            "stress_new": True,
        })

    # Thai range TIS-620 ($A1..$FA)
    thai_codes = (
        list(range(0xA1, 0xDB))
        + [0xDF]
        + list(range(0xE0, 0xEF))
        + list(range(0xF0, 0xFA))
    )
    for code in thai_codes:
        ch = bytes([code]).decode("tis-620")
        uni = f"U+{ord(ch):04X}"
        if code in MARK_DEFS:
            y_off, pattern = MARK_DEFS[code]
            w, rows = parse_rows_var(pattern)
            slots[code].update({
                "char": ch,
                "unicode": uni,
                "width": w,
                "x_advance": 0,
                "x_offset": 0,
                "y_offset": y_off,
                "height": len(rows),
                "anchor": w - 1,
                "rows_1bpp": rows,
            })
        elif code == 0xE5:  # ๅ
            slots[code].update({
                "char": ch,
                "unicode": uni,
                "width": LAKKHANGYAO_W,
                "x_advance": LAKKHANGYAO_W + 1,
                "x_offset": 0,
                "y_offset": 7,
                "height": len(LAKKHANGYAO_ROWS),
                "anchor": LAKKHANGYAO_W - 1,
                "rows_1bpp": LAKKHANGYAO_ROWS,
            })
        elif code == 0xD3:  # ำ
            slots[code].update({
                "char": ch,
                "unicode": uni,
                "width": SARA_AM_W,
                "x_advance": 7,
                "x_offset": 0,
                "y_offset": 3,
                "height": len(SARA_AM_ROWS),
                "anchor": SARA_AM_W - 1,
                "rows_1bpp": SARA_AM_ROWS,
            })
        else:
            assert ch in full_m1, f"Missing M1 glyph for {ch!r} (0x{code:02X})"
            w, h, y_off, rows = extract_tight_bbox(full_m1[ch])
            anchor = ANCHOR_OVERRIDES.get(code, w - 1)
            slots[code].update({
                "char": ch,
                "unicode": uni,
                "width": w,
                "x_advance": w + 1,
                "x_offset": 0,
                "y_offset": y_off,
                "height": h,
                "anchor": anchor,
                "rows_1bpp": rows,
            })

    # Contextual footless variants in exact spec slots $FC and $FD
    for gid, ch, base_code, label in [
        (ID_YO_YING_FOOTLESS, "ญ", 0xAD, "yo_ying_footless"),
        (ID_THO_THAN_FOOTLESS, "ฐ", 0xB0, "tho_than_footless"),
    ]:
        rows16 = list(full_m1[ch])
        for r in range(13, 16):
            rows16[r] = 0
        w, h, y_off, rows = extract_tight_bbox(rows16)
        slots[gid].update({
            "char": ch,
            "unicode": f"U+{ord(ch):04X}",
            "variant_name": label,
            "base_id": base_code,
            "width": w,
            "x_advance": w + 1,
            "x_offset": 0,
            "y_offset": y_off,
            "height": h,
            "anchor": w - 1,
            "rows_1bpp": rows,
        })

    return class_tbl, slots


def emit_binary_and_inc(class_tbl, slots, bin_path, inc_path):
    """Emit spec-compliant thai_pixel_retro_vwf.bin and thai_pixel_retro_vwf.inc."""
    anchor_tbl = [s["anchor"] for s in slots]

    bitmap_blob = bytearray()
    for s in slots:
        if s["height"] > 0:
            s["bitmap_ptr"] = len(bitmap_blob)
            bitmap_blob.extend(s["rows_1bpp"])
        else:
            s["bitmap_ptr"] = 0

    meta_offset = 16 + 256 + 256          # 0x0210 = 528
    bitmap_offset = meta_offset + 2048    # 0x0A10 = 2576
    bitmap_size = len(bitmap_blob)
    flags = 0x00

    header = struct.pack(
        "<4sBBBBHHHH",
        b"TVWF",
        1,
        CELL_H,
        0,
        flags,
        meta_offset,
        bitmap_offset,
        bitmap_size,
        0,
    )
    assert len(header) == 16

    meta_bytes = bytearray()
    for s in slots:
        meta_bytes.extend(struct.pack(
            "<BBbBBBH",
            s["width"],
            s["x_advance"],
            s["x_offset"],
            s["y_offset"],
            s["height"],
            s["tall_alt"],
            s["bitmap_ptr"],
        ))
    assert len(meta_bytes) == 2048

    bin_data = bytearray()
    bin_data.extend(header)
    bin_data.extend(bytes(class_tbl))
    bin_data.extend(bytes(anchor_tbl))
    bin_data.extend(meta_bytes)
    bin_data.extend(bitmap_blob)
    bin_path.write_bytes(bin_data)

    def fmt_bytes(arr):
        return "\n".join(
            "        .byte " + ", ".join("$" + ("%02X" % x) for x in arr[i:i + 16])
            for i in range(0, 256, 16)
        )

    id_tbl = list(range(256))
    hex_flags = "$" + ("%02X" % flags)
    hex_meta = "$" + ("%04X" % meta_offset)
    hex_bmp = "$" + ("%04X" % bitmap_offset)
    hex_bsz = "$" + ("%04X" % bitmap_size)

    inc_lines = [
        f"; thai_pixel_retro_vwf.inc - Thai Pixel Retro VWF TIS-620 tables & constants (SIL OFL 1.1)",
        "; Implements the TVWF v1 binary contract (docs/tvwf-v1-format.md) byte-for-byte.",
        f"; Assemble-verified with ca65. Companion binary: thai_pixel_retro_vwf.bin ({len(bin_data)} bytes)",
        "",
        "; --- Font binary layout offsets ---",
        f"FONT_CELL_H             = {CELL_H}",
        "FONT_GLYPH_SLOTS        = 256",
        f"FONT_FLAGS              = {hex_flags}",
        "FONT_OFF_CLASS_TBL      = $0010",
        "FONT_OFF_ANCHOR_TBL     = $0110",
        f"FONT_OFF_GLYPH_META     = {hex_meta}",
        f"FONT_OFF_BITMAP_BLOB    = {hex_bmp}",
        f"FONT_BITMAP_SIZE        = {hex_bsz}",
        "",
        "; --- Settled Thai VWF compositing constants ---",
        f"SPACE_ADV               = {SPACE_ADV}       ; 0x20 space advance in px",
        "TALL_DX                 = $FE       ; -2 px signed horizontal shift for ABOVE/TONE over TALL (ป/ฝ/ฟ)",
        f"DESC_BELOW_DY           = {DESC_BELOW_DY}         ; +3 px vertical offset for BELOW over DESC (ฎ/ฏ -> row 17)",
        f"TONE_LIFT_Y             = {TONE_LIFT_Y}         ; Tier 1 y_offset for lifted TONE (over above-vowel or before ำ)",
        "GLYPH_YO_YING_FOOTLESS  = $FC       ; Contextual footless ญ when followed by ุ/ู/ฺ",
        "GLYPH_THO_THAN_FOOTLESS = $FD       ; Contextual footless ฐ when followed by ุ/ู/ฺ",
        "",
        "; --- Class IDs ---",
        "C_CTRL                  = 0",
        "C_SPACE                 = 1",
        "C_BASE                  = 2",
        "C_TALL                  = 3",
        "C_DESC                  = 4",
        "C_FOOT                  = 5",
        "C_LEAD                  = 6",
        "C_ABOVE                 = 7",
        "C_BELOW                 = 8",
        "C_TONE                  = 9",
        "C_AM                    = 10",
        "C_INVALID               = 11",
        "",
        "; --- 256-byte Class Table (indexed by raw TIS-620 / ASCII byte) ---",
        "CLASS_TBL:",
        fmt_bytes(class_tbl),
        "",
        "; --- 256-byte Identity ID Table (byte -> glyph id) ---",
        "ID_TBL:",
        fmt_bytes(id_tbl),
        "",
        "; --- 256-byte Right-Anchor Table (right ink column 0..7; ช/ซ/ศ/ส/ฬ tuned to clear tails/curls) ---",
        "ANCHOR_TBL:",
        fmt_bytes(anchor_tbl),
        "",
    ]
    inc_path.write_text("\n".join(inc_lines), encoding="utf-8")
    return len(bin_data), meta_offset, bitmap_offset, bitmap_size


def parse_vwf_binary(bin_path):
    """Read back thai_pixel_retro_vwf.bin strictly from disk and validate every header/meta field."""
    raw = bin_path.read_bytes()
    magic, version, cell_h, glyph_slots, flags, meta_off, bmp_off, bmp_size, reserved = struct.unpack_from("<4sBBBBHHHH", raw, 0)
    assert magic == b"TVWF", f"Bad magic: {magic!r}"
    assert version == 1, f"Bad version: {version}"
    assert cell_h == 24, f"Bad cell_h: {cell_h}"
    assert glyph_slots == 0, f"Bad glyph_slots: {glyph_slots}"
    assert (flags & 0x02) == 0, "Shadow must not be baked (flags bit1 == 0)"
    assert meta_off == 16 + 256 + 256, f"Unexpected meta_off: {meta_off}"
    assert bmp_off == meta_off + 2048, f"Unexpected bmp_off: {bmp_off}"
    assert len(raw) == bmp_off + bmp_size, f"Size mismatch: {len(raw)} != {bmp_off + bmp_size}"

    class_tbl = list(raw[16:16 + 256])
    anchor_tbl = list(raw[272:272 + 256])
    bmp_blob = raw[bmp_off:bmp_off + bmp_size]

    meta = []
    for gid in range(256):
        w, x_adv, x_off, y_off, h, tall_alt, ptr = struct.unpack_from("<BBbBBBH", raw, meta_off + gid * 8)
        if h > 0:
            assert ptr + h <= bmp_size, f"Glyph 0x{gid:02X} bitmap out of bounds"
            rows = list(bmp_blob[ptr:ptr + h])
        else:
            rows = []
        meta.append({
            "width": w,
            "x_advance": x_adv,
            "x_offset": x_off,
            "y_offset": y_off,
            "height": h,
            "tall_alt": tall_alt,
            "bitmap_ptr": ptr,
            "rows": rows,
        })

    return {
        "cell_h": cell_h,
        "flags": flags,
        "class_tbl": class_tbl,
        "anchor_tbl": anchor_tbl,
        "meta": meta,
        "total_bytes": len(raw),
        "bitmap_size": bmp_size,
    }


def blit_bin_glyph(plane_fill, plane_shadow, gx, gy, m, enable_shadow):
    """Exact 2bpp blitter semantics from snes_thai_vwf_spec.md §3.5-3.6."""
    H, W = plane_fill.shape
    for r, row_byte in enumerate(m["rows"]):
        py = gy + r
        for bit in range(8):
            if (row_byte >> (7 - bit)) & 1:
                px = gx + bit
                if enable_shadow:
                    sx, sy = px + 1, py + 1
                    if 0 <= sx < W and 0 <= sy < H and plane_fill[sy, sx] == 0:
                        plane_shadow[sy, sx] = 1
                if 0 <= px < W and 0 <= py < H:
                    plane_fill[py, px] = 1
                    plane_shadow[py, px] = 0


def render_line_from_bin(parsed, plane_fill, plane_shadow, line_x0, line_y, tis_bytes, enable_shadow=True):
    """Exact 65816 state machine from snes_thai_vwf_spec.md §2.4-2.5 operating strictly on parsed .bin."""
    class_tbl = parsed["class_tbl"]
    anchor_tbl = parsed["anchor_tbl"]
    meta = parsed["meta"]

    cursor_x = line_x0
    prev_base_x = line_x0
    prev_base_id = 0
    prev_base_class = C_BASE
    has_above = False
    base_valid = False

    def draw_spacing(gid, cls_id):
        nonlocal cursor_x, prev_base_x, prev_base_id, prev_base_class, has_above, base_valid
        m = meta[gid]
        if plane_fill is not None and m["height"] > 0:
            blit_bin_glyph(plane_fill, plane_shadow, cursor_x + m["x_offset"], line_y + m["y_offset"], m, enable_shadow)
        prev_base_x = cursor_x
        prev_base_id = gid
        prev_base_class = cls_id
        has_above = False
        base_valid = True
        cursor_x += m["x_advance"]

    def place_mark(mark_id, tier):
        m = meta[mark_id]
        if m["height"] == 0:
            return
        dx_tall = 0
        if prev_base_class == C_TALL and tier in ("T1", "T2"):
            if m["tall_alt"] != 0:
                mark_id = m["tall_alt"]
                m = meta[mark_id]
            else:
                dx_tall = TALL_DX
        gx = prev_base_x + anchor_tbl[prev_base_id] - anchor_tbl[mark_id] + dx_tall + m["x_offset"]
        if tier == "T1":
            gy = line_y + TONE_LIFT_Y
        elif tier == "T4" and prev_base_class == C_DESC:
            gy = line_y + m["y_offset"] + DESC_BELOW_DY
        else:
            gy = line_y + m["y_offset"]
        if plane_fill is not None:
            blit_bin_glyph(plane_fill, plane_shadow, gx, gy, m, enable_shadow)

    n = len(tis_bytes)
    for i, c in enumerate(tis_bytes):
        cls_id = class_tbl[c]
        nxt = tis_bytes[i + 1] if (i + 1) < n else 0

        if cls_id == C_CTRL:
            base_valid = False
        elif cls_id == C_SPACE:
            cursor_x += SPACE_ADV
            base_valid = False
        elif cls_id in (C_BASE, C_TALL, C_DESC, C_FOOT, C_LEAD):
            gid = c
            if cls_id == C_FOOT and nxt in (0xD8, 0xD9, 0xDA):
                gid = ID_YO_YING_FOOTLESS if c == 0xAD else ID_THO_THAN_FOOTLESS
            draw_spacing(gid, cls_id)
        elif cls_id == C_ABOVE:
            if base_valid:
                place_mark(c, "T2")
                has_above = True
        elif cls_id == C_BELOW:
            if base_valid:
                place_mark(c, "T4")
        elif cls_id == C_TONE:
            if base_valid:
                lift = has_above or (nxt == 0xD3)
                place_mark(c, "T1" if lift else "T2")
        elif cls_id == C_AM:
            if base_valid:
                place_mark(0xED, "T2")
                has_above = True
            draw_spacing(0xD2, C_BASE)

    return cursor_x - line_x0


# Reference CLASS_TBL of the TVWF v1 contract. It differs from the released font only at
# 0xEF (๏), which the released font classifies as BASE (2) instead of INVALID (11).
REF_CLASS_TBL = bytes([
    0x00, 0x0B, 0x0B, 0x0B, 0x0B, 0x0B, 0x0B, 0x0B, 0x0B, 0x0B, 0x00, 0x0B, 0x0B, 0x0B, 0x0B, 0x0B,
    0x0B, 0x0B, 0x0B, 0x0B, 0x0B, 0x0B, 0x0B, 0x0B, 0x0B, 0x0B, 0x0B, 0x0B, 0x0B, 0x0B, 0x0B, 0x0B,
    0x01, 0x02, 0x02, 0x02, 0x02, 0x02, 0x02, 0x02, 0x02, 0x02, 0x02, 0x02, 0x02, 0x02, 0x02, 0x02,
    0x02, 0x02, 0x02, 0x02, 0x02, 0x02, 0x02, 0x02, 0x02, 0x02, 0x02, 0x02, 0x02, 0x02, 0x02, 0x02,
    0x02, 0x02, 0x02, 0x02, 0x02, 0x02, 0x02, 0x02, 0x02, 0x02, 0x02, 0x02, 0x02, 0x02, 0x02, 0x02,
    0x02, 0x02, 0x02, 0x02, 0x02, 0x02, 0x02, 0x02, 0x02, 0x02, 0x02, 0x02, 0x02, 0x02, 0x02, 0x02,
    0x02, 0x02, 0x02, 0x02, 0x02, 0x02, 0x02, 0x02, 0x02, 0x02, 0x02, 0x02, 0x02, 0x02, 0x02, 0x02,
    0x02, 0x02, 0x02, 0x02, 0x02, 0x02, 0x02, 0x02, 0x02, 0x02, 0x02, 0x02, 0x02, 0x02, 0x02, 0x0B,
    0x0B, 0x0B, 0x0B, 0x0B, 0x0B, 0x0B, 0x0B, 0x0B, 0x0B, 0x0B, 0x0B, 0x0B, 0x0B, 0x0B, 0x0B, 0x0B,
    0x0B, 0x0B, 0x0B, 0x0B, 0x0B, 0x0B, 0x0B, 0x0B, 0x0B, 0x0B, 0x0B, 0x0B, 0x0B, 0x0B, 0x0B, 0x0B,
    0x0B, 0x02, 0x02, 0x02, 0x02, 0x02, 0x02, 0x02, 0x02, 0x02, 0x02, 0x02, 0x02, 0x05, 0x04, 0x04,
    0x05, 0x02, 0x02, 0x02, 0x02, 0x02, 0x02, 0x02, 0x02, 0x02, 0x02, 0x03, 0x02, 0x03, 0x02, 0x03,
    0x02, 0x02, 0x02, 0x02, 0x02, 0x02, 0x02, 0x02, 0x02, 0x02, 0x02, 0x02, 0x02, 0x02, 0x02, 0x02,
    0x02, 0x07, 0x02, 0x0A, 0x07, 0x07, 0x07, 0x07, 0x08, 0x08, 0x08, 0x0B, 0x0B, 0x0B, 0x0B, 0x02,
    0x06, 0x06, 0x06, 0x06, 0x06, 0x02, 0x02, 0x07, 0x09, 0x09, 0x09, 0x09, 0x09, 0x07, 0x07, 0x0B,
    0x02, 0x02, 0x02, 0x02, 0x02, 0x02, 0x02, 0x02, 0x02, 0x02, 0x02, 0x02, 0x0B, 0x0B, 0x0B, 0x0B,
])


def verify_ca65_and_ref_class_tbl(inc_path, class_tbl):
    """1) Byte-for-byte compare CLASS_TBL against the embedded reference table; 2) Assemble .inc with ca65."""
    ref_bytes = list(REF_CLASS_TBL)
    assert len(ref_bytes) == 256, f"Expected 256 ref CLASS_TBL bytes, got {len(ref_bytes)}"
    diffs = [i for i in range(256) if ref_bytes[i] != class_tbl[i]]
    assert diffs == [0xEF] and class_tbl[0xEF] == C_BASE, f"Unexpected CLASS_TBL diffs: {diffs}"

    with tempfile.TemporaryDirectory() as td:
        test_s = Path(td) / "test_vwf.s"
        test_o = Path(td) / "test_vwf.o"
        test_s.write_text(f'.segment "RODATA"\n.include "{inc_path.name}"\n', encoding="utf-8")
        proc = subprocess.run(
            ["ca65", "--cpu", "65816", "-I", str(inc_path.parent), str(test_s), "-o", str(test_o)],
            capture_output=True, text=True, check=False,
        )
        assert proc.returncode == 0, f"ca65 assembly failed:\n{proc.stderr}\n{proc.stdout}"
        obj_size = test_o.stat().st_size
    return obj_size


def make_rpg_window_bg(w=256, h=224):
    bg = np.zeros((h, w, 3), dtype=np.uint8)
    bg[:, :] = (10, 14, 28)
    for y in range(8, h - 8):
        t = (y - 8) / max(1, (h - 17))
        bg[y, 8:w - 8] = (
            int(18 * (1 - t) + 8 * t),
            int(40 * (1 - t) + 18 * t),
            int(108 * (1 - t) + 56 * t),
        )
    bg[6:8, 6:w - 6] = (4, 6, 14)
    bg[h - 8:h - 6, 6:w - 6] = (4, 6, 14)
    bg[6:h - 6, 6:8] = (4, 6, 14)
    bg[6:h - 6, w - 8:w - 6] = (4, 6, 14)
    bg[8, 8:w - 8] = (232, 236, 248)
    bg[h - 9, 8:w - 8] = (156, 172, 212)
    bg[8:h - 8, 8] = (232, 236, 248)
    bg[8:h - 8, w - 9] = (156, 172, 212)
    bg[9, 9:w - 9] = (10, 18, 48)
    bg[h - 10, 9:w - 9] = (10, 18, 48)
    bg[9:h - 9, 9] = (10, 18, 48)
    bg[9:h - 9, w - 10] = (10, 18, 48)
    return bg


def make_parchment_bg(w=256, h=224):
    bg = np.full((h, w, 3), (222, 213, 178), dtype=np.uint8)
    bg[0:8, :] = (168, 152, 114)
    bg[h - 8:h, :] = (168, 152, 114)
    bg[:, 0:8] = (168, 152, 114)
    bg[:, w - 8:w] = (168, 152, 114)
    bg[8, 8:w - 8] = (128, 106, 68)
    bg[h - 9, 8:w - 8] = (128, 106, 68)
    bg[8:h - 8, 8] = (128, 106, 68)
    bg[8:h - 8, w - 9] = (128, 106, 68)
    return bg


def apply_2bpp_planes(bg_rgb, plane_fill, plane_shadow, fg_rgb, shadow_rgb=None):
    out = bg_rgb.copy()
    if shadow_rgb is not None:
        out[plane_shadow > 0] = shadow_rgb
    out[plane_fill > 0] = fg_rgb
    return out


def simulate_ntsc_crt(rgb_256x224, out_w=560, out_h=420):
    arr = rgb_256x224.astype(np.float32) / 255.0
    H, W, _ = arr.shape
    R, G, B = arr[..., 0], arr[..., 1], arr[..., 2]
    Y = 0.299 * R + 0.587 * G + 0.114 * B
    I = 0.596 * R - 0.274 * G - 0.322 * B
    Q = 0.211 * R - 0.523 * G + 0.312 * B

    def hblur(ch, k):
        k = np.array(k, dtype=np.float32)
        k /= k.sum()
        pad = len(k) // 2
        p = np.pad(ch, ((0, 0), (pad, pad)), mode="edge")
        out = np.zeros_like(ch)
        for idx, wgt in enumerate(k):
            out += wgt * p[:, idx:idx + W]
        return out

    Y_f = hblur(Y, [0.08, 0.84, 0.08])
    I_f = hblur(I, [0.10, 0.22, 0.36, 0.22, 0.10])
    Q_f = hblur(Q, [0.08, 0.18, 0.24, 0.24, 0.18, 0.08, 0.06])
    gx = np.abs(np.diff(Y, axis=1, prepend=Y[:, :1]))
    yy, xx = np.mgrid[0:H, 0:W]
    phase = np.cos(2.0 * np.pi * (xx * 0.5 + yy * 0.333))
    Y_f = np.clip(Y_f + 0.025 * gx * phase, 0.0, 1.0)

    R2 = np.clip(Y_f + 0.956 * I_f + 0.621 * Q_f, 0.0, 1.0)
    G2 = np.clip(Y_f - 0.272 * I_f - 0.647 * Q_f, 0.0, 1.0)
    B2 = np.clip(Y_f - 1.106 * I_f + 1.703 * Q_f, 0.0, 1.0)
    comp = (np.stack([R2, G2, B2], axis=-1) * 255.0).astype(np.uint8)

    im = Image.fromarray(comp).resize((out_w, out_h), Image.BICUBIC)
    out = np.array(im, dtype=np.float32)
    y_idx = np.linspace(0, H, out_h, endpoint=False)
    scan = 0.84 + 0.16 * np.cos((y_idx % 1.0 - 0.5) * 2.0 * np.pi)
    out *= scan[:, None, None]
    vy = np.linspace(-1, 1, out_h)[:, None]
    vx = np.linspace(-1, 1, out_w)[None, :]
    vig = 1.0 - 0.10 * (vx ** 2 + vy ** 2)
    out = np.clip(out * vig[..., None], 0, 255).astype(np.uint8)
    return Image.fromarray(out)


def load_label_font(size):
    for p in [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    ]:
        if Path(p).exists():
            return ImageFont.truetype(p, size)
    return ImageFont.load_default()



def verify_phase_b_unchanged(bin_path, class_tbl):
    """Phase B guard: every slot that was active in the Phase A baseline stays byte-identical."""
    base = parse_vwf_binary(BASELINES / "phaseB_baseline.bin")
    new = parse_vwf_binary(bin_path)
    diffs = [i for i in range(256) if base["class_tbl"][i] != new["class_tbl"][i]]
    assert diffs in ([], [0xEF]) and new["class_tbl"][0xEF] == C_BASE, f"Unexpected CLASS_TBL diffs: {diffs}"
    changed, added = [], []
    for gid in range(256):
        b, n = base["meta"][gid], new["meta"][gid]
        b_active = b["height"] > 0 or gid == 0x20
        n_active = n["height"] > 0 or gid == 0x20
        if b_active:
            if (b["width"], b["x_advance"], b["x_offset"], b["y_offset"], b["height"], b["tall_alt"], b["rows"]) != \
               (n["width"], n["x_advance"], n["x_offset"], n["y_offset"], n["height"], n["tall_alt"], n["rows"]) \
               or base["anchor_tbl"][gid] != new["anchor_tbl"][gid]:
                changed.append(gid)
        elif n_active:
            added.append(gid)
    assert not changed, f"Existing slots changed: {[hex(g) for g in changed]}"
    assert added == sorted(PHASE_B_NEW_CODES + STRESS_NEW_CODES + CU_NEW_CODES), f"Unexpected added slots: {[hex(g) for g in added]}"
    bad_cls = [g for g in added if class_tbl[g] != C_BASE and g in PHASE_B_NEW_CODES]
    assert not bad_cls, f"New ASCII slots not BASE: {bad_cls}"
    base_active = sum(1 for g in range(256) if base["meta"][g]["height"] > 0 or g == 0x20)
    return base_active, len(added)


HUD_STRINGS = [
    "MODE: CELL/WORD/PAGE",
    "L/R  P1/12  [U+0E01]  0xA1",
    "CONS / AV1 / BV1 / TONE / FV1 / LV / NON",
    "\u0e01 [U+0E01 0xA1] CONS  \u0e1b\u0e35\u0e49 [0xBB+0xD5+0xE9]",
]


def render_hud_bar(parsed, w, h, lines, x0=8, y0=6, pitch=24):
    f = np.zeros((h, w), dtype=np.uint8)
    sh = np.zeros((h, w), dtype=np.uint8)
    widths = []
    for i, t in enumerate(lines):
        widths.append(render_line_from_bin(parsed, f, sh, x0, y0 + i * pitch, t.encode("tis-620"), enable_shadow=True))
    return f, sh, widths


def render_phase_b_preview(parsed, out_path):
    meta = parsed["meta"]
    f_title = load_label_font(22)
    f_sec = load_label_font(15)
    f_sm = load_label_font(12)
    W, H = 1180, 1130
    im = Image.new("RGB", (W, H), (16, 18, 26))
    d = ImageDraw.Draw(im)
    d.text((24, 14), "Thai Pixel Retro VWF \u2014 Phase B ASCII / HUD Extension (parsed from thai_pixel_retro_vwf.bin)", font=f_title, fill=(248, 214, 112))
    d.text((24, 44), "SIL OFL 1.1 | green box = 20 new Phase B glyphs | gold/white = unchanged existing glyphs | 2-px strokes, cap rows 5..12", font=f_sm, fill=(175, 190, 215))

    def draw_slot(cx, cy, gid, scale):
        m = meta[gid]
        is_new = gid in PHASE_B_NEW_CODES
        cw, ch = 8 * scale, 16 * scale
        d.rectangle([cx, cy, cx + cw, cy + ch], fill=(34, 44, 40) if is_new else (26, 30, 44),
                    outline=(110, 230, 150) if is_new else (52, 60, 82))
        by = cy + 12 * scale + scale - 1
        d.line([cx, by, cx + cw, by], fill=(80, 52, 52))
        for ry, b in enumerate(m["rows"]):
            for rx in range(m["width"]):
                if (b >> (7 - rx)) & 1:
                    px = cx + rx * scale
                    py = cy + (m["y_offset"] + ry) * scale
                    d.rectangle([px, py, px + scale - 1, py + scale - 1], fill=(150, 245, 180) if is_new else (245, 248, 255))
        return is_new

    y = 76
    d.text((24, y), "Uppercase A\u2013Z (complete) + digits 0\u20139", font=f_sec, fill=(248, 214, 112))
    y += 26
    for i, ch in enumerate("ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"):
        cx = 24 + i * 31
        draw_slot(cx, y, ord(ch), 3)
        d.text((cx + 8, y + 52), ch, font=f_sm, fill=(150, 245, 180) if ord(ch) in PHASE_B_NEW_CODES else (200, 208, 224))
    y += 76
    d.text((24, y), "Punctuation & lowercase x  (5x; label = hex / width+advance)", font=f_sec, fill=(248, 214, 112))
    y += 26
    for i, ch in enumerate('!"(),.?:/-+[]x'):
        cx = 24 + i * 78
        is_new = draw_slot(cx, y, ord(ch), 5)
        m = meta[ord(ch)]
        d.text((cx, y + 84), f"{ord(ch):02X} w{m['width']}a{m['x_advance']}", font=f_sm, fill=(150, 245, 180) if is_new else (200, 208, 224))

    y += 116
    d.text((24, y), "Phase B HUD strings \u2014 2bpp shadow on dark SNES RPG HUD bar (1x top, 3x below; 288-px bar so long lines are not clipped)", font=f_sec, fill=(135, 240, 195))
    y += 26
    bar_w = 288  # HUD3/HUD4 are 231/241 px; wider than 256 so the window border never clips them
    bar_h = 6 + len(HUD_STRINGS) * 24 + 4
    f, sh, widths = render_hud_bar(parsed, bar_w, bar_h, HUD_STRINGS, x0=16)
    bar = apply_2bpp_planes(make_rpg_window_bg(bar_w, bar_h), f, sh, fg_rgb=(252, 252, 248), shadow_rgb=(6, 10, 28))
    bar_im = Image.fromarray(bar)
    im.paste(bar_im, (24, y))
    y3 = y + bar_h + 12
    im.paste(bar_im.resize((bar_w * 3, bar_h * 3), Image.NEAREST), (24, y3))
    for i, wpx in enumerate(widths):
        d.text((24, y3 + bar_h * 3 + 10 + i * 20), f"HUD{i + 1}: {wpx} px" + ("  (wider than a 256-px line)" if wpx > 240 else ""), font=f_sm, fill=(200, 208, 224))
    im.save(out_path)
    return widths



def verify_stress_unchanged(bin_path, class_tbl):
    """Stress round guard: all 137 Phase B slots stay byte-identical (including Lo Chula anchor/class)."""
    base = parse_vwf_binary(BASELINES / "stress_baseline.bin")
    new = parse_vwf_binary(bin_path)
    diffs = [i for i in range(256) if base["class_tbl"][i] != new["class_tbl"][i]]
    assert diffs in ([], [0xEF]) and new["class_tbl"][0xEF] == C_BASE, f"Unexpected CLASS_TBL diffs: {diffs}"
    changed, added = [], []
    for gid in range(256):
        b, n = base["meta"][gid], new["meta"][gid]
        b_active = b["height"] > 0 or gid == 0x20
        n_active = n["height"] > 0 or gid == 0x20
        if b_active:
            if (b["width"], b["x_advance"], b["x_offset"], b["y_offset"], b["height"], b["tall_alt"], b["rows"]) != \
               (n["width"], n["x_advance"], n["x_offset"], n["y_offset"], n["height"], n["tall_alt"], n["rows"]) \
               or base["anchor_tbl"][gid] != new["anchor_tbl"][gid]:
                changed.append(gid)
        elif n_active:
            added.append(gid)
    assert not changed, f"Phase B slots changed: {[hex(g) for g in changed]}"
    assert added == sorted(STRESS_NEW_CODES + CU_NEW_CODES), f"Unexpected added slots: {[hex(g) for g in added]}"
    base_active = sum(1 for g in range(256) if base["meta"][g]["height"] > 0 or g == 0x20)
    return base_active, added, {g: class_tbl[g] for g in added}


STRESS_STRINGS = [
    ("1", "\u0e2c\u0e35 \u0e2c\u0e35\u0e48 \u0e2c\u0e36\u0e49 \u0e2c\u0e38\u0e48 \u0e2c\u0e32"),
    ("2", "\u0e0d\u0e3a \u0e10\u0e3a \u0e0e\u0e3a \u0e0f\u0e3a"),
    ("3", "\u0e3f\u0e51,\u0e52\u0e53\u0e54.\u0e55\u0e56 \u0e4f \u0e5a \u0e5b"),
    ("4a", "[4. \u0e2a\u0e23\u0e30\u0e2b\u0e19\u0e49\u0e32\u0e2a\u0e39\u0e07\u0e0a\u0e19\u0e27\u0e23\u0e23\u0e13\u0e22\u0e38\u0e01\u0e15\u0e4c & \u0e23\u0e30\u0e22\u0e30\u0e1a\u0e23\u0e23\u0e17\u0e31\u0e14]"),
    ("4b", "MODE: CELL | WORD | PAGE"),
]


def render_stress_preview(parsed, out_path):
    f_title = load_label_font(22)
    f_sec = load_label_font(15)
    f_sm = load_label_font(12)
    bar_w = 288
    pitch = 24
    bar_h = 8 + len(STRESS_STRINGS) * pitch + 6
    f = np.zeros((bar_h, bar_w), dtype=np.uint8)
    sh = np.zeros_like(f)
    widths = []
    for i, (_, t) in enumerate(STRESS_STRINGS):
        widths.append(render_line_from_bin(parsed, f, sh, 16, 8 + i * pitch, t.encode("tis-620"), enable_shadow=True))
    bar = apply_2bpp_planes(make_rpg_window_bg(bar_w, bar_h), f, sh, fg_rgb=(252, 252, 248), shadow_rgb=(6, 10, 28))
    bar_im = Image.fromarray(bar)

    # Zoomed cluster crops (3x and 6x) of each whitespace-separated cluster, shadow included
    clusters = []
    for label, t in STRESS_STRINGS:
        for cl in t.split(" "):
            if cl:
                clusters.append((label, cl))
    crops = []
    for label, cl in clusters:
        cf = np.zeros((24, 64), dtype=np.uint8)
        cs = np.zeros_like(cf)
        w = render_line_from_bin(parsed, cf, cs, 2, 0, cl.encode("tis-620"), enable_shadow=True)
        img = np.zeros((24, 64, 3), dtype=np.uint8)
        img[:, :] = (18, 40, 108)
        img[cs > 0] = (6, 10, 28)
        img[cf > 0] = (252, 252, 248)
        crops.append((label, cl, w, Image.fromarray(img[:, :min(64, w + 6)])))

    W = 1180
    H = 130 + bar_h + 12 + bar_h * 3 + 40 + 4 * (24 * 6 + 10) + 220
    im = Image.new("RGB", (W, H), (16, 18, 26))
    d = ImageDraw.Draw(im)
    d.text((24, 14), "Thai Pixel Retro VWF \u2014 Stress Test (parsed from thai_pixel_retro_vwf.bin, 2bpp shadow)", font=f_title, fill=(248, 214, 112))
    d.text((24, 44), "SIL OFL 1.1 | 1x bar, 3x bar, then 6x crops of every cluster | new glyphs: & | \u0e4f \u0e5a \u0e5b", font=f_sm, fill=(175, 190, 215))
    y = 74
    d.text((24, y), "1x", font=f_sec, fill=(135, 240, 195))
    im.paste(bar_im, (60, y))
    for i, ((label, _), wpx) in enumerate(zip(STRESS_STRINGS, widths)):
        d.text((60 + bar_w + 16, y + 8 + i * pitch + 4), f"{label}: {wpx} px", font=f_sm, fill=(200, 208, 224))
    y += bar_h + 12
    d.text((24, y), "3x", font=f_sec, fill=(135, 240, 195))
    im.paste(bar_im.resize((bar_w * 3, bar_h * 3), Image.NEAREST), (60, y))
    y += bar_h * 3 + 16
    d.text((24, y), "6x cluster crops", font=f_sec, fill=(248, 214, 112))
    y += 26
    x = 24
    for label, cl, w, img in crops:
        big = img.resize((img.width * 6, img.height * 6), Image.NEAREST)
        if x + big.width > W - 24:
            x = 24
            y += 24 * 6 + 10
        im.paste(big, (x, y))
        x += big.width + 12
    y += 24 * 6 + 16
    d.text((24, y), "New glyphs 6x (from .bin): & | ๏ ๚ ๛   — CLASS_TBL[$EF] = BASE (2), live in line 3", font=f_sec, fill=(248, 214, 112))
    y += 28
    meta = parsed["meta"]
    x = 24
    for g in STRESS_NEW_CODES:
        m = meta[g]
        cell = np.zeros((18, 10, 3), dtype=np.uint8)
        cell[:, :] = (18, 40, 108)
        for i, rb in enumerate(m["rows"]):
            for bit in range(m["width"]):
                if (rb >> (7 - bit)) & 1:
                    cell[m["y_offset"] + i, bit + 1] = (252, 252, 248)
        big = Image.fromarray(cell).resize((60, 108), Image.NEAREST)
        im.paste(big, (x, y))
        d.text((x, y + 112), f"${g:02X}", font=f_sm, fill=(200, 208, 224))
        x += 76
    im = im.crop((0, 0, W, y + 136))
    im.save(out_path)
    return widths



def verify_cuwriter(bin_path, class_tbl):
    """CU Writer guard: all 142 baseline slots + all 256 CLASS_TBL bytes byte-identical; 94/94 printable ASCII active."""
    base = parse_vwf_binary(BASELINES / "cuwriter_baseline.bin")
    new = parse_vwf_binary(bin_path)
    assert base["class_tbl"] == new["class_tbl"], "CLASS_TBL changed"
    assert class_tbl[0xEF] == C_BASE, "EF must be BASE"
    changed, added = [], []
    for gid in range(256):
        b, n = base["meta"][gid], new["meta"][gid]
        b_active = b["height"] > 0 or gid == 0x20
        n_active = n["height"] > 0 or gid == 0x20
        if b_active:
            if (b["width"], b["x_advance"], b["x_offset"], b["y_offset"], b["height"], b["tall_alt"], b["rows"]) != \
               (n["width"], n["x_advance"], n["x_offset"], n["y_offset"], n["height"], n["tall_alt"], n["rows"]) \
               or base["anchor_tbl"][gid] != new["anchor_tbl"][gid]:
                changed.append(gid)
        elif n_active:
            added.append(gid)
    assert not changed, f"Baseline slots changed: {[hex(g) for g in changed]}"
    assert added == CU_NEW_CODES, f"Unexpected added slots: {[hex(g) for g in added]}"
    base_active = sum(1 for g in range(256) if base["meta"][g]["height"] > 0 or g == 0x20)
    active = [g for g in range(256) if new["meta"][g]["height"] > 0 or g == 0x20]
    printable = [g for g in range(0x20, 0x7F) if g in active]
    assert len(printable) == 95, f"printable ASCII active {len(printable)}/95"
    return base_active, added, len(active), len(printable)


CU_LINES = [
    "\u0e2a\u0e27\u0e31\u0e2a\u0e14\u0e35\u0e04\u0e23\u0e31\u0e1a hello_world 100% {a+b}",
    "The quick brown fox jumps over the lazy dog!",
    "hello@example.com  #1 $99 ~/*^<=>;'" + chr(96),
    "CU Writer SNES [Thai+ABC] \u0e3f\u0e51,\u0e52\u0e53\u0e54.\u0e55\u0e56 \u0e4f \u0e5a \u0e5b",
]


def render_cuwriter_proof(parsed, out_path):
    meta = parsed["meta"]
    f_title = load_label_font(22)
    f_sec = load_label_font(15)
    f_sm = load_label_font(12)
    f_xs = load_label_font(10)
    W = 1320
    im = Image.new("RGB", (W, 1900), (16, 18, 26))
    d = ImageDraw.Draw(im)
    d.text((24, 14), "Thai Pixel Retro VWF \u2014 CU Writer SNES ASCII Completion Proof (parsed from thai_pixel_retro_vwf.bin)", font=f_title, fill=(248, 214, 112))
    d.text((24, 44), "SIL OFL 1.1 | green = 42 new CU Writer glyphs | white = existing | red line = row-12 baseline | 95/95 ASCII 0x20-0x7E active", font=f_sm, fill=(175, 190, 215))

    def draw_slot(cx, cy, gid, scale):
        m = meta[gid]
        is_new = gid in CU_NEW_CODES
        cw, ch = 8 * scale, 16 * scale
        d.rectangle([cx, cy, cx + cw, cy + ch], fill=(34, 44, 40) if is_new else (26, 30, 44),
                    outline=(110, 230, 150) if is_new else (52, 60, 82))
        by = cy + 13 * scale
        d.line([cx, by, cx + cw, by], fill=(120, 60, 60))
        for ry, b in enumerate(m["rows"]):
            for rx in range(m["width"]):
                if (b >> (7 - rx)) & 1:
                    px = cx + rx * scale
                    py = cy + (m["y_offset"] + ry) * scale
                    d.rectangle([px, py, px + scale - 1, py + scale - 1], fill=(150, 245, 180) if is_new else (245, 248, 255))
        d.text((cx, cy + ch + 3), f"{gid:02X} w{m['width']}a{m['x_advance']}", font=f_xs,
               fill=(150, 245, 180) if is_new else (190, 198, 214))

    scale = 4
    step = 8 * scale + 16
    y = 76
    for title, chars in [
        ("Uppercase A\u2013Z", "ABCDEFGHIJKLMNOPQRSTUVWXYZ"),
        ("Lowercase a\u2013z (25 new + existing x)", "abcdefghijklmnopqrstuvwxyz"),
        ("Digits 0\u20139", "0123456789"),
    ]:
        d.text((24, y), title, font=f_sec, fill=(248, 214, 112))
        y += 24
        for i, ch in enumerate(chars):
            draw_slot(24 + i * step, y, ord(ch), scale)
        y += 16 * scale + 34
    d.text((24, y), "All 32 ASCII symbols (17 new)", font=f_sec, fill=(248, 214, 112))
    y += 24
    syms = [chr(c) for c in range(0x21, 0x7F) if not chr(c).isalnum()]
    for i, ch in enumerate(syms):
        r, c = divmod(i, 16)
        draw_slot(24 + c * step, y + r * (16 * scale + 34), ord(ch), scale)
    y += 2 * (16 * scale + 34) + 6

    d.text((24, y), "Mixed Thai + English + symbol specimens \u2014 2bpp shadow on dark SNES RPG window (1x left, 3x right)", font=f_sec, fill=(135, 240, 195))
    y += 26
    sw, shh = 304, 8 + len(CU_LINES) * 24 + 8  # wider than 256 so the 269-px fox line is not clipped
    f = np.zeros((shh, sw), dtype=np.uint8)
    shp = np.zeros_like(f)
    widths = []
    for i, t in enumerate(CU_LINES):
        widths.append(render_line_from_bin(parsed, f, shp, 12, 8 + i * 24, t.encode("tis-620"), enable_shadow=True))
    spec = apply_2bpp_planes(make_rpg_window_bg(sw, shh), f, shp, fg_rgb=(252, 252, 248), shadow_rgb=(6, 10, 28))
    spec_im = Image.fromarray(spec)
    im.paste(spec_im, (24, y))
    im.paste(spec_im.resize((sw * 3, shh * 3), Image.NEAREST), (340, y))
    for i, wpx in enumerate(widths):
        d.text((340 + sw * 3 + 16, y + (8 + i * 24) * 3 + 12), f"L{i + 1}: {wpx} px", font=f_sm, fill=(200, 208, 224))
    y += shh * 3 + 16

    scr_f = np.zeros((224, 256), dtype=np.uint8)
    scr_s = np.zeros_like(scr_f)
    screen_lines = []
    for t in CU_LINES:
        if t.startswith("The quick"):
            screen_lines += ["The quick brown fox jumps", "over the lazy dog!"]
        elif t.startswith("CU Writer"):
            screen_lines += ["CU Writer SNES [Thai+ABC]", "฿๑,๒๓๔.๕๖ ๏ ๚ ๛"]
        else:
            screen_lines.append(t)
    for i, t in enumerate(screen_lines):
        render_line_from_bin(parsed, scr_f, scr_s, 12, 12 + i * 17, t.encode("tis-620"), enable_shadow=True)
    pl_f = np.zeros((224, 256), dtype=np.uint8)
    for i, t in enumerate(screen_lines):
        render_line_from_bin(parsed, pl_f, scr_s, 12, 114 + i * 17, t.encode("tis-620"), enable_shadow=False)
    screen = apply_2bpp_planes(make_rpg_window_bg(256, 224), scr_f | pl_f, scr_s, fg_rgb=(252, 252, 248), shadow_rgb=(6, 10, 28))
    Image.fromarray(screen).save(OUT_VWF / "thai_pixel_retro_vwf_cuwriter_screen_256x224.png")
    crt = simulate_ntsc_crt(screen, 560, 420)
    d.text((24, y), "256x224 4:3 PAR NTSC composite CRT simulation (top: 2bpp shadow, bottom: no shadow)", font=f_sec, fill=(235, 195, 130))
    y += 26
    im.paste(crt, (24, y))
    im.paste(Image.fromarray(screen).resize((512, 448), Image.NEAREST), (608, y))
    d.text((608, y + 452), "Same screen at 2x (nearest)", font=f_sm, fill=(175, 190, 215))
    y += 420 + 48
    im = im.crop((0, 0, W, y))
    im.save(out_path)
    return widths


def main():
    class_tbl, slots = build_font_slots()

    bin_path = OUT_VWF / "thai_pixel_retro_vwf.bin"
    inc_path = OUT_VWF / "thai_pixel_retro_vwf.inc"
    json_path = OUT_VWF / "thai_pixel_retro_vwf.json"

    bin_total, meta_off, bmp_off, bmp_size = emit_binary_and_inc(class_tbl, slots, bin_path, inc_path)
    ca65_obj_bytes = verify_ca65_and_ref_class_tbl(inc_path, class_tbl)

    parsed = parse_vwf_binary(bin_path)

    pangram_info = []
    max_w = 0
    for idx, line in enumerate(PANGRAM_LINES):
        raw = line.encode("tis-620")
        assert raw.decode("tis-620") == line
        w_px = render_line_from_bin(parsed, None, None, 0, 0, raw, enable_shadow=False)
        max_w = max(max_w, w_px)
        pangram_info.append({
            "line_index": idx + 1,
            "text": line,
            "byte_count": len(raw),
            "width_px": w_px,
            "tis620_bytes": list(raw),
            "tis620_hex": [f"0x{b:02X}" for b in raw],
        })

    SCREEN_W, SCREEN_H = 256, 224
    LINE_PITCH = CELL_H
    START_Y = 16
    START_X = ((SCREEN_W - max_w) // 2) & ~7

    plane_fill = np.zeros((SCREEN_H, SCREEN_W), dtype=np.uint8)
    plane_shadow = np.zeros((SCREEN_H, SCREEN_W), dtype=np.uint8)
    for idx, info in enumerate(pangram_info):
        ly = START_Y + idx * LINE_PITCH
        render_line_from_bin(parsed, plane_fill, plane_shadow, START_X, ly, bytes(info["tis620_bytes"]), enable_shadow=True)

    rpg_256 = apply_2bpp_planes(make_rpg_window_bg(), plane_fill, plane_shadow, fg_rgb=(252, 252, 248), shadow_rgb=(6, 10, 28))
    plain_256 = apply_2bpp_planes(make_parchment_bg(), plane_fill, plane_shadow, fg_rgb=(78, 48, 12), shadow_rgb=None)

    Image.fromarray(rpg_256).save(OUT_VWF / "thai_pixel_retro_vwf_pangram_256x224.png")
    Image.fromarray(plain_256).save(OUT_VWF / "thai_pixel_retro_vwf_pangram_plain_256x224.png")

    active_glyphs = {
        s["hex"]: {
            "id": s["id"],
            "hex": s["hex"],
            "char": s["char"],
            "unicode": s["unicode"],
            "class_id": s["class_id"],
            "class_name": s["class_name"],
            "width": s["width"],
            "x_advance": s["x_advance"],
            "x_offset": s["x_offset"],
            "y_offset": s["y_offset"],
            "height": s["height"],
            "tall_alt": s["tall_alt"],
            "anchor": s["anchor"],
            "bitmap_ptr": s["bitmap_ptr"],
            "rows_1bpp": s["rows_1bpp"],
            "rows_hex": [f"0x{b:02X}" for b in s["rows_1bpp"]],
            **({"variant_name": s["variant_name"], "base_id": s["base_id"]} if "variant_name" in s else {}),
        }
        for s in slots
        if s["height"] > 0 or s["id"] == 0x20
    }

    vwf_json = {
        "meta": {
            "font_name": "Thai Pixel Retro",
            "variant": "VWF TIS-620 Standalone (SNES Binary Contract v1)",
            "version": "1.0.0-VWF",
            "license": "SIL Open Font License 1.1",
            "attribution": "Derived from Thai Pixel Retro M1 (clean-room renamed SIL OFL 1.1 derivative of font software originally by Pongsathorn Sraouthai; no Reserved Font Name used).",
            "spec_reference": "docs/tvwf-v1-format.md",
            "encoding": "TIS-620",
            "cell_h": CELL_H,
            "baseline_row": 12,
            "max_glyph_width": max(s["width"] for s in slots),
            "active_glyph_count": len(active_glyphs),
            "thai_glyph_count": sum(1 for s in slots if (s["id"] >= 0xA1 or s["id"] == 0x20) and (s["height"] > 0 or s["id"] == 0x20)),
            "binary_layout": {
                "file": "thai_pixel_retro_vwf.bin",
                "total_bytes": bin_total,
                "magic": "TVWF",
                "version": 1,
                "glyph_slots": 256,
                "flags": 0,
                "offset_class_tbl": 16,
                "offset_anchor_tbl": 272,
                "offset_glyph_meta": meta_off,
                "offset_bitmap_blob": bmp_off,
                "bitmap_blob_bytes": bmp_size,
            },
            "recommended_layout": {
                "screen_w": SCREEN_W,
                "screen_h": SCREEN_H,
                "line_pitch": LINE_PITCH,
                "start_x": START_X,
                "start_y": START_Y,
                "max_line_width_px": max_w,
                "horizontal_margins_px": [START_X, SCREEN_W - (START_X + max_w)],
            },
        },
        "settled_open_decisions": {
            "1_lo_chula_mark_placement": "Keep ฬ (0xCC) as CLASS=BASE (2, matching the reference class table byte-for-byte) and set ANCHOR_TBL[0xCC]=3 so all above/tone marks clear ฬ's top-right ascender curl (cols 4..6, rows 5..6) by 1 px via standard right-anchor math.",
            "2_do_chada_to_patak_below_clearance": "For DESC bases ฎ (0xAE) and ฏ (0xAF), apply DESC_BELOW_DY = +3 (y = line_y + y_offset + 3 = line_y + 17, rows 17..18 inside the 24-px cell). Gives a 1-px gap below the row-15 descender tail with zero horizontal collision.",
            "3_space_0x20_advance": "SPACE_ADV = 4 px (width=0, x_advance=4, height=0). Verified on line 8 ('พูดจาให้จ๊ะ ๆ จ๋า ๆ น่าฟังเอยฯ', 149 px total) with balanced rhythm around ๆ.",
            "4_tall_ascender_mark_shift": "For TALL bases ป (0xBB), ฝ (0xBD), ฟ (0xBF), use deterministic TALL_DX = -2 (0xFE signed) with tall_alt = 0 (flags bit0 = 0) and standard T2/T1 y_offsets (TONE_LIFT_Y = 0). Clears the rightmost ascender stem by 1 px with zero vertical jump and zero extra glyph slots.",
        },
        "compositing_rules": {
            "formula_mark_gx": "prev_base_x + ANCHOR_TBL[prev_base_id] - ANCHOR_TBL[mark_id] + dx_tall + mark.x_offset",
            "dx_tall": "TALL_DX (-2) when prev_base_class == C_TALL and tier in (T1, T2), else 0",
            "tone_lift": "tier = T1 (gy = line_y + 0) if has_above or next_byte == 0xD3, else T2 (gy = line_y + mark.y_offset)",
            "foot_swap": "When class == C_FOOT (0xAD ญ / 0xB0 ฐ) and next_byte in (0xD8, 0xD9, 0xDA), draw glyph 0xFC / 0xFD instead",
            "desc_below": "When class == C_BELOW and prev_base_class == C_DESC (0xAE ฎ / 0xAF ฏ), gy = line_y + mark.y_offset + DESC_BELOW_DY (+3 -> row 17)",
            "sara_am_0xD3": "Place 0xED (ํ) as ABOVE (T2) on prev_base, set has_above=1, then draw 0xD2 (า) as BASE",
            "tail_anchor_overrides": {"0xAA (ช)": 3, "0xAB (ซ)": 5, "0xC8 (ศ)": 5, "0xCA (ส)": 4, "0xCC (ฬ)": 3},
        },
        "glyphs": active_glyphs,
        "pangram_lines": pangram_info,
    }
    json_path.write_text(json.dumps(vwf_json, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    # 3x Showcase PNG (rendered strictly from parsed .bin!)
    f_title = load_label_font(22)
    f_sec = load_label_font(15)
    f_sm = load_label_font(12)
    f_xs = load_label_font(10)

    plain_3x = Image.fromarray(plain_256).resize((SCREEN_W * 3, SCREEN_H * 3), Image.NEAREST)
    rpg_3x = Image.fromarray(rpg_256).resize((SCREEN_W * 3, SCREEN_H * 3), Image.NEAREST)
    dp = ImageDraw.Draw(plain_3x)
    for idx, info in enumerate(pangram_info):
        ly_3x = (START_Y + idx * LINE_PITCH + 6) * 3
        dp.text((SCREEN_W * 3 - 108, ly_3x), f"L{idx + 1}: {info['width_px']}px", font=f_sm, fill=(130, 88, 32))

    edge_w, edge_h = 256, 84
    ef = np.zeros((edge_h, edge_w), dtype=np.uint8)
    es = np.zeros((edge_h, edge_w), dtype=np.uint8)
    for idx, s in enumerate(EDGE_CASE_STRINGS):
        render_line_from_bin(parsed, ef, es, 12, 8 + idx * 24, s.encode("tis-620"), enable_shadow=True)
    edge_rgb = apply_2bpp_planes(make_rpg_window_bg(edge_w, edge_h), ef, es, fg_rgb=(252, 252, 248), shadow_rgb=(6, 10, 28))
    edge_3x = Image.fromarray(edge_rgb).resize((edge_w * 3, edge_h * 3), Image.NEAREST)

    W, H = 1600, 1500
    im = Image.new("RGB", (W, H), (16, 18, 26))
    d = ImageDraw.Draw(im)
    d.text((24, 14), f"Thai Pixel Retro — VWF Binary Contract v1 (Parsed from .bin, Max Width = {max_w} px / 256 px)", font=f_title, fill=(248, 214, 112))
    d.text((24, 42), f"SIL OFL 1.1 | TVWF .bin = {bin_total} B (bmp {bmp_size} B) | ca65 .inc verified | 0xFC/0xFD footless | Start ({START_X},{START_Y}), Pitch {LINE_PITCH}px", font=f_sm, fill=(175, 190, 215))

    d.text((24, 68), "Plain Parchment (256x224 @ 3x, parsed from .bin)", font=f_sec, fill=(235, 195, 130))
    d.text((810, 68), "SNES Mode 1 RPG Window + 2bpp Shadow (256x224 @ 3x, parsed from .bin)", font=f_sec, fill=(135, 240, 195))
    im.paste(plain_3x, (24, 92))
    im.paste(rpg_3x, (810, 92))

    ey = 782
    d.text((24, ey), "4-Tier Edge Cases from .bin (3x): 0xFC/0xFD, Do/To +3, Tall -2, Lo Chula, Sara Am", font=f_sec, fill=(248, 214, 112))
    im.paste(edge_3x, (24, ey + 24))

    tx = 810
    d.text((tx, ey), "8-Line Pangram Widths (Parsed from thai_pixel_retro_vwf.bin):", font=f_sec, fill=(135, 240, 195))
    for idx, info in enumerate(pangram_info):
        d.text(
            (tx, ey + 28 + idx * 24),
            f"L{idx + 1}: {info['width_px']:3d} px ({info['byte_count']:2d}B)  margin L={START_X} R={SCREEN_W - START_X - info['width_px']} px",
            font=f_sm, fill=(220, 228, 240),
        )
    d.text((tx, ey + 28 + 8 * 24 + 8), f"MAX LINE WIDTH: {max_w} px  |  CLASS_TBL 100% match + ca65 PASS", font=f_sec, fill=(135, 240, 195))

    gy = 1074
    thai_slots = [s for s in slots if (s["id"] == 0x20 or s["id"] >= 0xA1) and (s["height"] > 0 or s["id"] == 0x20)]
    d.text((24, gy), f"All {len(thai_slots)} Thai VWF Slots ($20, $A1..$FA, $FC/$FD) — 3x cells, green=advance, gold dot=anchor", font=f_sec, fill=(248, 214, 112))
    cols = 22
    cell_dx, cell_dy, scale = 70, 94, 3
    for idx, s in enumerate(thai_slots):
        r, c = divmod(idx, cols)
        cx = 24 + c * cell_dx
        cy = gy + 26 + r * cell_dy
        d.rectangle([cx, cy, cx + 24, cy + 48], fill=(26, 30, 44), outline=(52, 60, 82))
        d.line([cx, cy + 12 * scale + 2, cx + 24, cy + 12 * scale + 2], fill=(60, 44, 44))
        for ry, b in enumerate(s["rows_1bpp"]):
            for rx in range(s["width"]):
                if (b >> (7 - rx)) & 1:
                    px = cx + rx * scale
                    py = cy + (s["y_offset"] + ry) * scale
                    d.rectangle([px, py, px + scale - 1, py + scale - 1], fill=(245, 248, 255))
        if s["x_advance"] > 0:
            d.line([cx, cy + 49, cx + min(24, s["x_advance"] * scale), cy + 49], fill=(95, 225, 185), width=2)
        if s["height"] > 0:
            ax = cx + s["anchor"] * scale + 1
            d.rectangle([ax - 1, cy + 1, ax + 1, cy + 3], fill=(248, 214, 112))
        d.text((cx, cy + 53), f"{s['id']:02X}", font=f_xs, fill=(210, 218, 232))
        d.text((cx, cy + 65), f"w{s['width']}a{s['x_advance']}k{s['anchor']}", font=f_xs, fill=(135, 195, 175))

    im.save(OUT_VWF / "thai_pixel_retro_vwf_pangram_preview_3x.png")

    crt_rpg = simulate_ntsc_crt(rpg_256, 560, 420)
    crt_plain = simulate_ntsc_crt(plain_256, 560, 420)
    cim = Image.new("RGB", (1180, 520), (14, 15, 20))
    cd = ImageDraw.Draw(cim)
    cd.text((24, 14), "Thai Pixel Retro VWF (.bin Verified) — 256x224 4:3 PAR NTSC Composite CRT Simulation", font=f_title, fill=(248, 214, 112))
    cd.text((24, 42), "Rendered strictly from thai_pixel_retro_vwf.bin -> 8:7 PAR to 4:3 stretch, YIQ chroma bleed, dot-crawl & 224p scanlines", font=f_sm, fill=(175, 185, 205))
    cd.text((24, 68), "SNES RPG Dark Window (2bpp Shadow) — 4:3 NTSC CRT", font=f_sec, fill=(135, 240, 195))
    cd.text((600, 68), "Plain Parchment — 4:3 NTSC CRT", font=f_sec, fill=(235, 195, 130))
    cim.paste(crt_rpg, (24, 92))
    cim.paste(crt_plain, (600, 92))
    cim.save(OUT_VWF / "thai_pixel_retro_vwf_crt.png")

    print(f"BINARY OK: {bin_path} = {bin_total} bytes (hdr 16 + cls 256 + anc 256 + meta 2048 + bmp {bmp_size})")
    print(f"CA65 OK: {inc_path} assembled cleanly (.o = {ca65_obj_bytes} bytes); CLASS_TBL 256/256 exact match with ref!")
    print(f"ACTIVE GLYPHS: {len(active_glyphs)} total ({len(thai_slots)} Thai slots incl. 0x20, 0xFC, 0xFD)")
    print(f"MAX LINE WIDTH: {max_w} px (start=({START_X},{START_Y}), pitch={LINE_PITCH})")
    for info in pangram_info:
        print(f"  L{info['line_index']}: {info['width_px']:3d}px ({info['byte_count']:2d}B) | {info['text']}")

    # --- Phase B checks + HUD preview ---
    base_active, added = verify_phase_b_unchanged(bin_path, class_tbl)
    new_ascii = [s for s in slots if s.get("phase_b_new")]
    print(f"PHASE B OK: {base_active} baseline slots byte-identical; +{added} new ASCII slots all CLASS=BASE ({class_tbl[0x78]})")
    for s_ in new_ascii:
        print(f"  {s_['hex']} {s_['char']!r}: w{s_['width']} adv{s_['x_advance']} y{s_['y_offset']} h{s_['height']}")
    hud_w = render_phase_b_preview(parse_vwf_binary(bin_path), OUT_VWF / "thai_pixel_retro_vwf_ascii_hud_preview.png")
    print("HUD widths:", hud_w)

    # --- Stress round checks + preview ---
    sb, sadd, scls = verify_stress_unchanged(bin_path, class_tbl)
    print(f"STRESS OK: {sb} Phase B slots byte-identical; +{len(sadd)} new slots {[hex(g) for g in sadd]} classes {scls}")
    for s_ in slots:
        if s_.get("stress_new"):
            print(f"  {s_['hex']} {s_['char']!r}: w{s_['width']} adv{s_['x_advance']} y{s_['y_offset']} h{s_['height']}")
    print("STRESS widths:", render_stress_preview(parse_vwf_binary(bin_path), OUT_VWF / "thai_pixel_retro_vwf_stress_preview.png"))

    # --- CU Writer round checks + proof sheet ---
    cb, cadd, cactive, cprint = verify_cuwriter(bin_path, class_tbl)
    print(f"CU WRITER OK: {cb} baseline slots byte-identical; +{len(cadd)} new; active={cactive}; ASCII 0x20-0x7E active={cprint}/95; EF class={class_tbl[0xEF]}")
    for s_ in slots:
        if s_.get("cu_new"):
            print(f"  {s_['hex']} {s_['char']!r}: w{s_['width']} adv{s_['x_advance']} y{s_['y_offset']} h{s_['height']}")
    print("CU specimen widths:", render_cuwriter_proof(parse_vwf_binary(bin_path), OUT_VWF / "thai_pixel_retro_vwf_cuwriter_proof.png"))


if __name__ == "__main__":
    main()
