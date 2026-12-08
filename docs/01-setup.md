# 1. Setup

## What you need

- **The game, decrypted.** A dump of GTA VI PPSA38500 01.002.001 (EP1004) where `eboot.bin` is a *fake-signed*
  SELF (fSELF: plaintext segments, all digest tables zero). An fPKG of the game contains exactly that.
  If you only have the `.pkg`, extract it with `fpkg-cli pkg-extract <game.pkg> --output <dir>` (~540 GB).
- **A jailbroken PS5 that installs fPKGs.** Our test console: firmware 7.40, kstuff-ng (fPKG support),
  PKG Manager / Direct Install. Any setup that installs fake update packages works.
- **Windows PC**, Python 3.10+, ~1 TB free disk if you want to keep a full dump plus build outputs
  (the full game is 541 GB, an update build writes a 207 GB companion package).
- **[PSVIETHOA FPKG Builder](https://github.com/thanhsondev/PSVIETHOA-FPKG-Builder)** (`fpkg-cli.exe`) to build PS5 packages. It bundles Sony's publishing tools
  (`prospero-pub-cmd img_create`), which the chained-update script also uses.
- **ViceViewerVI** (optional but recommended): a GUI archive browser and its `names.txt.gz` hash → name list,
  which turns hashed table names into readable ones (`settings`, `global`, `int_01`…).

## Where the text is

All English text is in three RPF9 archives, each holding one nested language archive of `#ldbmt` string tables:

| Outer archive (in the dump) | Nested archive | Strings | Tables | Content |
| --- | --- | ---: | ---: | --- |
| `data_concat.rpf` | `data/lang/american_final.rpf` | 323,961 | ~1,114 | UI, settings, HUD, shops/items (`idb_*`), objectives, ambient ped lines |
| `pack/story000/story000_concat.rpf` | `data/lang/american_story000.rpf` | 253,811 | ~1,228 | all story and side-mission dialogue |
| `pack/shared_minigame000/shared_minigame000_concat.rpf` | `data/lang/american_minigame000.rpf` | 1,769 | 7 | minigames |

Also relevant:

- `data_concat.rpf` → `data/ui/scaleform/scaleform_fontlib` → `gfxfontlib_efigs`: the 17 fonts used by Latin
  languages (EFIGS = English, French, Italian, German, Spanish).
- `audio/conversations_*.rpf`: conversation lists that tell who speaks each dialogue line (see
  [doc 5](05-dialogue-metadata.md)).
- `data/moviesubs.rpf`: video/TV subtitles (Bink `#mt`), not covered here.

The game already ships French, German, Italian, Spanish, Mexican Spanish, Polish, Russian, Japanese, Korean and
Simplified Chinese tables next to `american_*` (among others). A new language has to take over one of these slots;
we replace **English**, so the player selects *English* in the menu.

## Workspace layout

The scripts find each other and their data by path relative to the repo root:

```
<repo>/
  01_extracted_pkg/data_concat.rpf      (or set GTA6_GAME_DIR, see below)
  02_rpf_unpacked/gamefolder/eboot.bin  plain ELF made by self2elf.py (or set GTA6_EBOOT_ELF)
  03_localization/                      scripts, personas, glossary; raw_export/, pipeline/batches/, translated/ are generated
  04_fonts/original/scaleform_fontlib.rpf/gfxfontlib_efigs   made by extract_fontlib.py
  04_fonts/candidates/                  your TTF/OTF fonts + their licences
  05_repacked_rpf/                      rebuilt archives and eboots
  tools/ViceViewerVI/names.txt.gz       copy from ViceViewerVI (or set GTA6_NAMES)
```

Environment variables (read by `03_localization/scripts/gta6common.py`):

| Variable | Meaning |
| --- | --- |
| `GTA6_GAME_DIR` | the original dump (folder with `eboot.bin`, `data_concat.rpf`, `pack/`) |
| `GTA6_EBOOT_ELF` | `eboot.bin` converted to ELF |
| `GTA6_NAMES` | `names.txt.gz` from ViceViewerVI |

## First commands

```bat
pip install -r requirements.txt
set GTA6_GAME_DIR=D:\dump\PPSA38500_01.002.001

:: eboot (fSELF) -> plain ELF: the RPF9 keys and white-box tables are read from it
python -I tools\scripts\self2elf.py %GTA6_GAME_DIR%\eboot.bin 02_rpf_unpacked\gamefolder\eboot.bin

:: all English strings of the 3 archives + speaker/listener metadata -> 03_localization\raw_export\
python -I 03_localization\scripts\extract_all.py

:: the original font library
python -I 04_fonts\scripts\extract_fontlib.py
```

Always run Python with `-I` (isolated mode); the scripts add their own folders to `sys.path`.
