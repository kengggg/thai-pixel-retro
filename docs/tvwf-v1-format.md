# TVWF v1 Binary Format

Byte-level specification of `thai_pixel_retro_vwf.bin` (Thai Pixel Retro VWF v1.0.0, 3,779 bytes). All multi-byte values are **little-endian**.

## 1. Glyph ids and encoding

- Text is a sequence of **TIS-620** bytes. For `0x20`–`0xFB` the glyph id equals the byte.
- `0xFC` = footless `ญ`, `0xFD` = footless `ฐ` (contextual forms, never present in text).
- `0xFE`, `0xFF` are reserved. `0x00`–`0x1F` are unused (records filled with zeros), except `0x00` NUL and `0x0A` LF which are control codes.
- Every table has 256 slots, so a glyph id indexes directly (record offset = id × 8).

## 2. File layout

| Offset | Size | Content |
|---|---|---|
| `0x0000` | 16 | Header |
| `0x0010` | 256 | `CLASS_TBL` |
| `0x0110` | 256 | `ANCHOR_TBL` |
| `0x0210` | 2,048 | `GLYPH_META` (256 records × 8 bytes) |
| `0x0A10` | 1,203 | Bitmap blob |

Total = 16 + 256 + 256 + 2,048 + 1,203 = **3,779** bytes.

### 2.1 Header (16 bytes)

| Offset | Type | Field | Value in v1.0.0 |
|---|---|---|---|
| 0 | char[4] | Magic | `"TVWF"` (`54 56 57 46`) |
| 4 | u8 | Version | 1 |
| 5 | u8 | `cell_h`, line cell height in px | 24 |
| 6 | u8 | `glyph_slots` (0 means 256) | 0 |
| 7 | u8 | Flags: bit 0 = tall-variant glyphs present, bit 1 = shadow baked in (must be 0), bit 2 = 2 bytes per bitmap row | `0x00` |
| 8 | u16 | Offset of `GLYPH_META` | `0x0210` |
| 10 | u16 | Offset of bitmap blob | `0x0A10` |
| 12 | u16 | Bitmap blob size | `0x04B3` (1,203) |
| 14 | u16 | Reserved | 0 |

### 2.2 CLASS_TBL (256 bytes, indexed by raw byte)

| Id | Name | Bytes | Engine action |
|---|---|---|---|
| 0 | CTRL | `00` NUL, `0A` LF | End of string / new line |
| 1 | SPACE | `20` | Advance `SPACE_ADV` (4 px) |
| 2 | BASE | `A1`–`CE` except the special classes below, `CF` ฯ, `D0` ะ, `D2` า, `DF` ฿, `E5` ๅ, `E6` ๆ, `F0`–`FB`, ASCII `21`–`7E`, `EF` ๏ | Draw, advance |
| 3 | TALL | `BB` ป, `BD` ฝ, `BF` ฟ | Draw, advance; marks shifted by `TALL_DX` |
| 4 | DESC | `AE` ฎ, `AF` ฏ | Draw, advance; below-vowel lowered |
| 5 | FOOT | `AD` ญ, `B0` ฐ | Draw (footless form if followed by `D8`/`D9`/`DA`), advance |
| 6 | LEAD | `E0` เ, `E1` แ, `E2` โ, `E3` ใ, `E4` ไ | Spacing, drawn before its consonant (stored in visual order) |
| 7 | ABOVE | `D1` ั, `D4` ิ, `D5` ี, `D6` ึ, `D7` ื, `E7` ็, `ED` ํ, `EE` ๎ | Combining, tier 2 |
| 8 | BELOW | `D8` ุ, `D9` ู, `DA` ฺ | Combining, tier 4 |
| 9 | TONE | `E8` ่, `E9` ้, `EA` ๊, `EB` ๋, `EC` ์ | Combining, tier 2 or lifted tier 1 |
| 10 | AM | `D3` ำ | Draw `ED` ํ as ABOVE, then `D2` า as BASE |
| 11 | INVALID | everything else (including `FC`/`FD`, which are only reached through the footless swap) | Skip |

### 2.3 ANCHOR_TBL (256 bytes)

Right ink column (0..7) of each glyph inside its own 8-column bitmap. Combining marks are aligned by right edge to the preceding base (section 4). Tuned overrides so marks clear right-side tails and curls: `AA` ช = 3, `AB` ซ = 5, `C8` ศ = 5, `CA` ส = 4, `CC` ฬ = 3.

### 2.4 GLYPH_META (8 bytes per glyph)

| + | Field | Type | Meaning |
|---|---|---|---|
| 0 | `width` | u8 | Ink width in px |
| 1 | `x_advance` | u8 | Pen advance in px (0 for combining marks) |
| 2 | `x_offset` | s8 | Added to the placement x (0 for all glyphs in v1.0.0) |
| 3 | `y_offset` | u8 | Row in the 24-px cell where bitmap row 0 is drawn |
| 4 | `height` | u8 | Bitmap rows (0 = empty glyph) |
| 5 | `tall_alt` | u8 | Glyph id of a tall-base variant of this mark, 0 = none (0 for all glyphs in v1.0.0) |
| 6 | `bitmap_ptr` | u16 | Offset from the start of the bitmap blob; row *r* is at `bitmap_ptr + r` |

### 2.5 Bitmap blob

1bpp, **1 byte per row**, **MSB = leftmost pixel** (bit 7 = column 0). Maximum ink width is 8 px, so one byte per row is sufficient. A glyph occupies `height` consecutive bytes.

## 3. Line cell geometry (24 px)

| Rows | Tier | Content |
|---|---|---|
| 0–2 | T1 | Tone lifted above an above-vowel (or before `ำ`) |
| 3–5 | T2 | Above-vowel, or tone without an above-vowel |
| 5–6 | — | Ascenders of `ป ฝ ฟ` (and the `ฬ` flourish) |
| 7–12 | T3 | Consonant body, baseline at row 12 |
| 13–15 | T4 | Descenders of `ญ ฐ ฎ ฏ` and below-vowels `ุ ู ฺ` (rows 14–15) |
| 16–23 | gap | Line spacing (a 1-px drop shadow reaches row 16 at most) |

Each glyph's own `y_offset` places it in its tier; the engine only changes tiers for tones.

## 4. Placement rules

State kept per line: `cursor_x`, `prev_base_x`, `prev_base_id`, `prev_base_class`, `has_above`, `base_valid`.

1. **Spacing glyph** (BASE, TALL, DESC, FOOT, LEAD): draw at (`cursor_x + x_offset`, `line_y + y_offset`); save `prev_base_*`; `has_above = 0`; `base_valid = 1`; `cursor_x += x_advance`.
2. **Combining mark** (ABOVE, BELOW, TONE): zero advance; skipped if `base_valid = 0`.
   `gx = prev_base_x + ANCHOR_TBL[prev_base_id] − ANCHOR_TBL[mark_id] + dx_tall + mark.x_offset`
   `gy = line_y + mark.y_offset`
3. **Tone tier:** a TONE goes to tier 1 (`gy = line_y + TONE_LIFT_Y`, with `TONE_LIFT_Y = 0`) when `has_above = 1` or the next byte is `D3` (ำ); otherwise tier 2. A tone does not set `has_above`. An ABOVE mark sets `has_above = 1`.
4. **ำ (`D3`):** if `base_valid`, place `ED` (ํ) as an ABOVE mark (tier 2) and set `has_above = 1`; then draw `D2` (า) as a BASE.
5. **Footless forms:** if the byte is FOOT (`AD` ญ / `B0` ฐ) and the next byte is `D8` ุ, `D9` ู or `DA` ฺ, draw `FC` / `FD` instead.
6. **SPACE:** `cursor_x += 4`; `base_valid = 0`. **CTRL:** `base_valid = 0` (LF also starts a new line).

## 5. Tall ascenders: ป ฝ ฟ ฬ

- **`BB` ป, `BD` ฝ, `BF` ฟ** are class **TALL**. When the preceding base is TALL and the mark is in tier 1 or tier 2, `dx_tall = TALL_DX = −2` (`$FE` signed). This moves above-vowels and tones 2 px left so they clear the ascender stem by 1 px, with no vertical change and no extra glyph slots. `tall_alt` is 0 for every mark, so the shift is always used. Below-vowels (tier 4) are not shifted.
- **`CC` ฬ** is class **BASE**, not TALL. Its top-right flourish reaches rows 5–6 at columns 4–6. Instead of a shift, `ANCHOR_TBL[0xCC] = 3`, so the standard right-anchor formula places above-vowels and tones clear of the flourish by 1 px.

## 6. Descenders ฎ ฏ with below-vowels

`AE` ฎ and `AF` ฏ are class **DESC**. A BELOW mark whose preceding base is DESC is drawn at `gy = line_y + y_offset + DESC_BELOW_DY`, with `DESC_BELOW_DY = 3`, i.e. starting at row 17, leaving a 1-px gap under the descender tail.

## 7. Constants in `thai_pixel_retro_vwf.inc`

| Constant | Value | Meaning |
|---|---|---|
| `FONT_CELL_H` | 24 | Line cell height |
| `FONT_GLYPH_SLOTS` | 256 | Slots per table |
| `FONT_OFF_CLASS_TBL` / `FONT_OFF_ANCHOR_TBL` | `$0010` / `$0110` | Table offsets |
| `FONT_OFF_GLYPH_META` / `FONT_OFF_BITMAP_BLOB` | `$0210` / `$0A10` | Section offsets |
| `FONT_BITMAP_SIZE` | `$04B3` | Bitmap blob size |
| `SPACE_ADV` | 4 | Space advance in px |
| `TALL_DX` | `$FE` (−2) | Mark shift over TALL bases |
| `DESC_BELOW_DY` | 3 | Below-vowel lowering under DESC bases |
| `TONE_LIFT_Y` | 0 | Tier 1 row for lifted tones |
| `GLYPH_YO_YING_FOOTLESS` / `GLYPH_THO_THAN_FOOTLESS` | `$FC` / `$FD` | Footless forms |

The `.inc` also defines class ids `C_CTRL`..`C_INVALID` and the tables `CLASS_TBL`, `ID_TBL` (identity byte → glyph id) and `ANCHOR_TBL`.

## 8. ca65 usage

~~~asm
.segment "RODATA"
ThaiFont: .incbin "thai_pixel_retro_vwf.bin"
.include "thai_pixel_retro_vwf.inc"
~~~
