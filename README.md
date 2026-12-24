# Thai Pixel Retro VWF

**Version 1.0.0** · License: [SIL Open Font License 1.1](OFL.txt) · Reserved Font Name: **Thai Pixel Retro VWF**

An original variable-width (VWF) pixel font for Thai and ASCII, designed for the Super Famicom / SNES 256×224 screen and for readability on a 4:3 NTSC composite CRT. It ships in the compact **TVWF v1** binary format used by the SNES Thai text engine, together with ca65 constants and a JSON metrics file.

## Glyph coverage — 184 active glyphs

| Range | Contents | Count |
|---|---|---|
| `0x20`–`0x7E` | Space + all printable ASCII (`A–Z`, `a–z`, `0–9`, all 32 symbols) | 95 / 95 |
| `0xA1`–`0xFB` | All TIS-620 Thai characters: 44 consonants, 18 vowels/marks, tones and punctuation (`ฯ ฿ ็ ่ ้ ๊ ๋ ์ ํ ๎ ๏ ๚ ๛`), Thai digits `๐–๙` | 87 / 87 |
| `0xFC`, `0xFD` | Footless `ญ` and footless `ฐ`, used automatically before `ุ ู ฺ` | 2 |

Text is stored as raw **TIS-620** bytes; the glyph id equals the byte value for `0x20`–`0xFB`.

![All 87 TIS-620 Thai glyphs + 2 footless variants](previews/thai_pixel_retro_vwf_thai_87_sheet.png)

![ASCII completion proof and mixed Thai + English specimens](previews/thai_pixel_retro_vwf_cuwriter_proof.png)

## Design

- **4-tier Thai stacking.** Each 24-px line cell holds the lifted tone (tier 1, rows 0–2), the above-vowel or unlifted tone (tier 2, rows 3–5), the consonant body (tier 3, rows 7–12, baseline row 12) and below-vowels / descenders (tier 4, rows 13–15). Bases, vowels and tones are stored as separate glyphs and stacked at runtime, so every legal Thai cluster is drawn from one small glyph set.
- **Right-anchor mark placement.** Combining marks have zero advance and are aligned to the right ink column of the preceding base. Tall ascenders (`ป ฝ ฟ`) shift their marks 2 px left; `ฬ` uses a tuned anchor instead. `ฎ ฏ` lower a following below-vowel by 3 px.
- **Variable width.** Every spacing glyph has its own ink width and advance (max ink width 8 px, 1 byte per bitmap row). Space advances 4 px.
- **CRT readability.** Strokes are 2 px thick where possible, and glyphs avoid isolated 1-px features that shimmer on composite video. The previews include a 256×224 → 4:3 pixel-aspect-ratio NTSC composite simulation.
- **Optional 2bpp shadow.** The bitmaps are 1bpp with no baked shadow (header flags bit 1 = 0); the renderer may add a 1-px drop shadow down-right.

![8-line Thai pangram, 3x, parchment and RPG window](previews/thai_pixel_retro_vwf_pangram_preview_3x.png)

![256x224 4:3 PAR NTSC composite CRT simulation](previews/thai_pixel_retro_vwf_crt.png)

## Files

| Path | Description |
|---|---|
| `dist/thai_pixel_retro_vwf.bin` | TVWF v1 font binary, 3,779 bytes |
| `dist/thai_pixel_retro_vwf.inc` | ca65 constants (`CLASS_TBL`, `ID_TBL`, `ANCHOR_TBL`, layout offsets, compositing constants) |
| `dist/thai_pixel_retro_vwf.json` | Per-glyph metrics, classes, anchors, 1bpp rows, compositing rules and pangram widths |
| `dist/SHA256SUMS.txt` | SHA-256 of the three files above |
| `docs/tvwf-v1-format.md` | Byte-level TVWF v1 format specification and placement rules |
| `previews/` | Proof sheets rendered by parsing the `.bin` |
| `src/build_vwf.py` | Portable Python builder (rebuilds `build/` from `src/thai_pixel_retro_full.json`) |

## TVWF v1 in brief

16-byte header (`"TVWF"`, version 1, cell height 24) · 256-byte `CLASS_TBL` · 256-byte `ANCHOR_TBL` · 256 × 8-byte glyph records · 1bpp MSB-left bitmap blob (1,203 bytes). Full specification: [docs/tvwf-v1-format.md](docs/tvwf-v1-format.md).

## Using it on SNES (ca65)

~~~asm
.segment "RODATA"
ThaiFont: .incbin "thai_pixel_retro_vwf.bin"
.include "thai_pixel_retro_vwf.inc"
~~~

- **[kengggg/libthai-ca65](https://github.com/kengggg/libthai-ca65)** — modular 65816 Thai shaping (WTT 2.0), VWF rendering and word-breaking library. It consumes the TVWF v1 pack; copy `dist/thai_pixel_retro_vwf.bin` over its font file (or point the build at it) to use the 184-glyph release.
- **kengggg/sfc-writer** — SFC Writer, a Thai word processor for the Super Famicom with a 3×3 chorded keyboard, built on libthai-ca65 and this font.

## Rebuilding from source

Requires Python 3 with `numpy` and `Pillow`; `ca65` (cc65) is used if installed to check that the `.inc` assembles.

~~~sh
python3 src/build_vwf.py      # writes build/
sha256sum build/thai_pixel_retro_vwf.bin   # must equal dist/thai_pixel_retro_vwf.bin
~~~

## License

Thai Pixel Retro VWF is licensed under the **SIL Open Font License, Version 1.1** (see [OFL.txt](OFL.txt)). You may use, study, modify and redistribute it, including bundled with software or in a ROM, but it may not be sold by itself, and modified versions must not use the Reserved Font Name "Thai Pixel Retro VWF". It is derived from Thai Pixel Retro, a renamed derivative of SIL OFL 1.1 font software originally by Pongsathorn Sraouthai.

---

## สรุปภาษาไทย

**Thai Pixel Retro VWF v1.0.0** เป็นฟอนต์พิกเซลแบบความกว้างแปรผัน (VWF) สำหรับภาษาไทยและ ASCII ออกแบบมาสำหรับจอ Super Famicom / SNES ขนาด 256×224 และให้อ่านง่ายบนจอ CRT แบบ NTSC composite 4:3

- มีอักษรใช้งาน **184 ตัว**: ASCII ครบ 95/95 ตัว (`0x20–0x7E`), อักษรไทยตาม TIS-620 ครบ 87/87 ตัว และ `ญ`/`ฐ` แบบไม่มีเชิงที่ `0xFC`/`0xFD`
- วางสระและวรรณยุกต์แบบซ้อน 4 ชั้นในช่องบรรทัดสูง 24 พิกเซล โดยจัดตำแหน่งตามขอบขวาของพยัญชนะ และเลื่อนเครื่องหมายไปทางซ้าย 2 พิกเซลเมื่ออยู่บน `ป ฝ ฟ`
- ไฟล์ใน `dist/`: `thai_pixel_retro_vwf.bin` (รูปแบบ TVWF v1 ขนาด 3,779 ไบต์), `thai_pixel_retro_vwf.inc` สำหรับ ca65 และ `thai_pixel_retro_vwf.json`
- ใช้ร่วมกับ [kengggg/libthai-ca65](https://github.com/kengggg/libthai-ca65) และ SFC Writer ได้
- สัญญาอนุญาต: **SIL Open Font License 1.1** ใช้ แก้ไข และแจกจ่ายได้ รวมถึงฝังใน ROM แต่ห้ามขายตัวฟอนต์เพียงอย่างเดียว และห้ามใช้ชื่อ "Thai Pixel Retro VWF" กับเวอร์ชันที่ดัดแปลง
