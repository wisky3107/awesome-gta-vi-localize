# 9. Share your translation

You cannot share the rebuilt archives: they are mostly Rockstar data. `tools/release/` turns your build into a
**patch that contains only what you changed** and gives players a tool that rebuilds the files from their own
copy of the game.

## The `.vipatch` format

A zip (LZMA) with `manifest.json` and data blobs:

```json
{ "format": "viethoa-patch/1", "version": "01.025.000",
  "content_id": "EP1004-PPSA38500_00-GRANDTHEFTAUTO00", "game_version": "01.002.001",
  "files": [ { "path": "data_concat.rpf", "kind": "ops", "src_size": ..., "src_fp": ..., "tgt_size": ...,
               "tgt_fp": ..., "tgt_sha256": ..., "ops": [["c", src_off, n], ["z", n], ["d", n], ...] },
             { "path": "eboot.bin", "kind": "self", "patches": [ {"seg": 0, "off": ..., "old": "0f84dc000000", "new": "e9dd00000090"} ] } ] }
```

- `ops` rebuild a file: `c` = copy `n` bytes from the player's original at `src_off`, `z` = `n` zero bytes,
  `d` = `n` bytes from the patch data. The output is checked against `tgt_sha256`.
- `src_fp` / `tgt_fp` = size + 16 samples of 64 KiB: a fast way to tell "original", "already patched" or "wrong
  version" without hashing 29 GB.
- `self` patches the eboot by SELF segment and offset, checking the original bytes first.

`make_vipatch.py` builds it by diffing your output against the original dump. It matches moved entries and, inside
changed nested entries (fonts), copies runs of original bytes (32-byte block matcher), so Rockstar's glyphs stay
out of the patch. Our full Vietnamese build: **22 MB** patch for 30 GB of changed files.

```bat
python -I tools\release\make_vipatch.py --base <original dump> --version 01.025.000 --out releases\my_lang\MYLANG_01.025.000.vipatch ^
  --file data_concat.rpf=05_repacked_rpf\my_lang\data_concat.rpf ^
  --file pack/story000/story000_concat.rpf=05_repacked_rpf\my_lang\pack\story000\story000_concat.rpf ^
  --file pack/shared_minigame000/shared_minigame000_concat.rpf=05_repacked_rpf\my_lang\pack\shared_minigame000\shared_minigame000_concat.rpf ^
  --eboot 05_repacked_rpf\eboot_vncase\eboot.bin
```

## The player tool

`viethoa_patcher.py` (Python stdlib only) — `status`, `apply --out DIR`, `apply --in-place [--keep-backup]`,
`export` (apply + build the update `.pkg` with fpkg-cli, remembering the `.remastered.pkg` so the next version
installs on top). `viethoa_gui.py` is a Tkinter window over the same code; `build_exe.py` packs it with
PyInstaller into one `.exe` with the patch embedded. Messages are in Vietnamese — translate the strings for your
players.

Things we learned building it:

- Players often have only the game `.pkg`. fpkg-cli can extract single files (`pkg-extract --include`) and list
  sizes (`pkg-list`) cheaply, so checking a `.pkg` takes seconds. But building the update also writes the full
  companion package, which needs every game file: from a `.pkg` you must extract the whole game (~540 GB)
  temporarily. Tell players up front; a dump folder is far cheaper.
- Never delete a folder you did not create: mark extraction folders with a file and only remove marked ones.
- Check free space per drive before starting a 15–40 minute job.
- Two builds from the same inputs and reference gave update packages of exactly the same size.

## Licences

Ship the licences of the fonts you embedded. State clearly that the patch contains no game files and needs the
player's own copy.
