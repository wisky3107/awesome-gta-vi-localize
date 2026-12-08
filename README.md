# awesome-gta-vi-localize

Everything we learned while translating **Grand Theft Auto VI (PS5)** into Vietnamese, written so you can
translate it into **your** language: file formats, the eboot patches the game needs, the layout rules the
engine silently enforces, the font work, an AI translation pipeline that survives weak models, and how to
package and share the result.

Reference build: **PPSA38500, EU (EP1004), version 01.002.001**. Every address, offset and size in these docs is
for that build. Other versions need the addresses found again (the methods stay the same).

The result of this work: [gta-vi-viethoa](https://github.com/wisky3107/gta-vi-viethoa) — full Vietnamese,
579,541 strings, all 2,300+ text tables, patched fonts, correct upper-case letters, running on a real PS5.

> This repo contains **no game files and no keys**. The tools read keys at run time from *your own* decrypted
> `eboot.bin`. You need your own copy of the game and a jailbroken PS5 that installs fake packages (fPKG).

## Read in this order

| # | Doc | What you get |
| --- | --- | --- |
| 1 | [Setup](docs/01-setup.md) | What you need, where the text lives, folder layout, Python setup |
| 2 | [The eboot](docs/02-eboot.md) | fSELF → ELF, the RPF9 signature check you must disable, the upper-case table |
| 3 | [RPF9 archives](docs/03-rpf9.md) | PS5 RPF9 format, encryption, the TOC/Dense trap, alignment rules |
| 4 | [Text tables (`#ldbmt`)](docs/04-text-tables.md) | String table format and the 4 layout rules that crash the game when broken |
| 5 | [Dialogue metadata](docs/05-dialogue-metadata.md) | Who says each line to whom, in order (PSIN conversation lists) |
| 6 | [Fonts](docs/06-fonts.md) | The 17 Scaleform fonts, adding missing letters, replacing outlines |
| 7 | [Translation pipeline](docs/07-translation-pipeline.md) | Tiers, tag guard, personas, auto-repair, model choice |
| 8 | [Repack and package](docs/08-repack-and-package.md) | Rebuild archives, build update `.pkg`s, chain updates, install |
| 9 | [Share your translation](docs/09-distribute.md) | A patch format with no game data + a one-click Windows tool |
| 10 | [Troubleshooting](docs/10-troubleshooting.md) | Every crash we hit, its cause and its fix |

## The short version

1. Convert `eboot.bin` (fake-signed SELF) to an ELF; the RPF9 keys and white-box tables are read from it.
2. Patch 6 bytes of the eboot so the game stops checking the RSA-2048 signature of every RPF9 table of contents.
3. Extract the English (`american`) string tables from 3 archives (`data_concat.rpf`, `story000_concat.rpf`,
   `shared_minigame000_concat.rpf`).
4. Translate (the pipeline here attaches speaker/listener to 152,759 dialogue lines and guards game tags).
5. Add your letters to the game fonts (`gfxfontlib_efigs`, 17 fonts) and, if needed, to the upper-case table.
6. Write the translations back **following Rockstar's own layout rules** (no shared strings, no structure across a
   loader segment split, 256 KiB block rule, original alignment), re-encrypt the TOCs.
7. Package the changed files as an update `.pkg`, install, **restart the PS5**, set the game language to English.

Your translation replaces **English** (`american_*` tables), so players pick *English* in the game menu.

## Repository layout

The tools keep the folder layout of our workspace because the scripts find each other by relative path.

```
tools/scripts/            RPF9 reader/writer, SELF→ELF, eboot patches, chained-update helpers
03_localization/scripts/  extract, batch, translate, validate, merge, rebuild string tables
03_localization/personas/ example inputs for Vietnamese (character profiles, pronoun matrix, style rules)
03_localization/glossary.csv
04_fonts/scripts/         Scaleform DefineFont3 reader/writer, accent composer, TTF → game font
04_fonts/font_replace*.json  which game font gets which TTF
tools/release/            .vipatch maker, end-user patcher (CLI + Windows GUI), exe builder
docs/                     the guide
```

Python 3.10+; `pip install -r requirements.txt` (numpy, fonttools, pillow; capstone optional).

## Credits

- [ViceViewerVI](https://github.com/rpfexplorer/ViceViewerVI) (MIT) — RPF9 reading, eboot key table and
  white-box decryption; its `names.txt.gz` name list.
- [forge9](https://github.com/nineforge0/forge9) (MIT) — inverting the white-box to re-encrypt TOCs.
- [blader/humanizer](https://github.com/blader/humanizer) — the anti-"AI style" rules our Vietnamese style guide
  is adapted from.
- [PSVIETHOA FPKG Builder](https://github.com/thanhsondev/PSVIETHOA-FPKG-Builder) (PSVIETHOA team, engine by Drakmor) — building PS5 packages.
- Fonts used by the Vietnamese build: Be Vietnam Pro (SIL OFL 1.1).

Grand Theft Auto VI © Rockstar Games / Take-Two Interactive. This is an unofficial fan project, not affiliated
with Rockstar Games. Only use it with a game you own.

## License

[MIT](LICENSE) for the code and the docs.
