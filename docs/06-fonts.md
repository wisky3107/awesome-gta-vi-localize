# 6. Fonts

Latin languages use `gfxfontlib_efigs` inside `data_concat.rpf → data/ui/scaleform/scaleform_fontlib`
(926,563 bytes in 01.002.001): a Scaleform GFX file with **17 `DefineFont3` fonts** (SWF tag 75).

| ID | Font | Used for |
| --- | --- | --- |
| 4, 8 | robin_pro_regular / bold | main UI text and subtitles |
| 3, 17, 15 | gta_art_deco_regular / bold / regular_monospaced | titles, HUD |
| 16, 11, 9, 10, 6 | gta_art_deco_condensed_* (bold, gamer, currency, bold_monospaced, heavy) | narrow titles |
| 1 | futura_book | |
| 5 | machine_pro | capitals only |
| 12 | gta_subtract | technical/square style |
| 14 | bookman_oldstyle_bold | |
| 7 | rage_italic | brush script |
| 13, 2 | pricedown / pricedown_italic | GTA logo style |

Extract it with `python -I 04_fonts\scripts\extract_fontlib.py`.

## Two ways to get your letters in

1. **Compose missing letters from the font's own outlines** (`compose_vi.py`): base letter + marks cut from
   existing accented letters (á, à, â, ã, ă) or punctuation; the hook above, horn and dot below are built
   from the font's own shapes too, and stacked marks are positioned per letter. Keeps the game's look in every font. Written for Vietnamese (134 letters); adapt the mark table for
   other Latin-script languages.
2. **Replace a font's outlines with a TTF/OTF** (`ttf2font3.py`, fontTools): keeps the game font's name,
   ascent/descent/leading and every glyph the new font lacks; optional horizontal squeeze when the new font is
   wider (`fit_width`); variable fonts via `axes`. Fonts that only have capitals (machine_pro) are detected and
   get capitals for lower-case too.

`build_fontlib.py` does both from `04_fonts/font_replace.json` (`enabled: true` = replace with the TTF, otherwise
compose). The Vietnamese build replaces only robin_pro regular/bold with Be Vietnam Pro and composes the rest.
`match_fonts.py` renders comparison sheets to pick candidate fonts at matching cap height.

Use fonts whose licence allows embedding and modification (SIL OFL, GUST) and ship the licence with your patch.

## Two rules the game enforces

- **`FontBoundsTable` must stay all zero.** All 17 original fonts store bounds `(0,0,0,0)` (1 byte per glyph).
  Writing real bounding boxes overflowed int16 (34,633 > 32,767) and the game froze on the splash screen.
- **Keep the fontlib's 256 KiB alignment** in `scaleform_fontlib` (doc 3, block rule). A fontlib at `0x1948030`
  froze the game; the same file at `0x1980000` ran.

## Other font libraries and non-Latin scripts

`scaleform_fontlib` holds six libraries: `gfxfontlib_efigs` (926 KB), `gfxfontlib_jefigs` (5.4 MB),
`gfxfontlib_japanese`, `gfxfontlib_korean`, `gfxfontlib_chinese_simplified`, `gfxfontlib_chinese_traditional`.
Which one is loaded depends on the selected language; with the English slot the game uses `efigs`.

We have not tested non-Latin scripts. Expect to need pre-shaped text (presentation forms, reversed runs) for
scripts that require shaping or right-to-left order (Arabic, Indic, Thai stacking marks), since we saw no sign of
a shaping engine; test a few strings on the console before translating everything.
