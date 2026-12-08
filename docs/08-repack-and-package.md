# 8. Repack and package

## Rebuild the archives

```bat
python -I 04_fonts\scripts\build_fontlib.py --out 04_fonts\patched\gfxfontlib_efigs
python -I 03_localization\scripts\merge_and_import.py --natural --out 05_repacked_rpf\my_lang --font 04_fonts\patched\gfxfontlib_efigs
```

Output: `data_concat.rpf`, `pack\story000\story000_concat.rpf`, `pack\shared_minigame000\shared_minigame000_concat.rpf`
with your tables (and fonts) inside, every other entry byte-identical, Dense tables unchanged, alignment and the
256 KiB block rule respected. `--natural` uses Rockstar's layout for big tables ([doc 4](04-text-tables.md)).

Diagnostics we used to bisect crashes: `--archives final` (one archive only), `--layout-only` (your layout with the
original English text), `--relocate-only`, `--vi-entries <json>` (only some tables).

Plus the patched eboot ([doc 2](02-eboot.md)). These 4 files are everything that changes.

## Build an update package

Ship the changed files as an **update** on top of the installed game, never touch the base install.

First update after the original game (fpkg-cli, staging folder with only the changed files):

```bat
fpkg-cli build --source <staging> --output <out> --version 01.003.000 ^
  --sdk-reference <original game .pkg> --sdk-base-folder <original dump> ^
  --sdk-patch-output both --sdk-keep-intermediate
```

- Writes `UPDATE_<content id>-A0103-V0103.pkg` (~1 GB: the update you install) **and**
  `<content id>-A0103-V0103.remastered.pkg` (~207 GB: the full game as of this update) plus the `.gp5` project.
- **Keep the `.remastered.pkg` of the build that is installed on the console**: the next update must be built
  against it.
- `--sdk-base-folder` lets fpkg-cli read unchanged files from your dump. Without it, it extracts ~510 GB of
  files from the reference package into its temp folder first.
- The version's middle number must grow with every build (`01.003.000`, `01.004.000`…); the package name's
  `A01xx-V01xx` part follows it.

Next updates, chained on the installed one (fpkg-cli takes only the original package as reference, so use Sony's
`img_create` with the previous `.remastered.pkg`):

```bat
python -I tools\scripts\derive_chain_gp5.py <prev dir> <prev UPDATE_ stem> <new dir> <new UPDATE_ stem> 01.004.000 ^
  05_repacked_rpf\my_lang\data_concat.rpf --eboot 05_repacked_rpf\eboot_nosig\eboot.bin ^
  --story-concat ... --minigame-concat ...
powershell -File tools\scripts\chain_build.ps1 -Dir <new dir> -Name <new UPDATE_ stem> -Ref <prev .remastered.pkg>
```

Keep `attributePub` from the source `param.json` as it is. Delete old `.remastered.pkg` files once a newer build
is installed and working — only the installed one's is needed.

## Install and test

1. Copy the `UPDATE_….pkg` to the console (USB or network) and install it (PKG Manager / Direct Install…).
2. **Restart the PS5 before launching.** A long series of "crashes" we chased was most likely stale state from
   the previous build rather than a bad package.
3. In the game, set the language to **English**.

## Smallest useful first test

Before translating anything, build an update with only the patched eboot and an **identity repack** of
`data_concat.rpf` (same text, rebuilt TOC). If that boots, your toolchain is right. Then change one string in the
pause menu. Then the fonts. Then one tier.
