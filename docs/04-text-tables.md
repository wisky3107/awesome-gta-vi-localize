# 4. Text tables (`#ldbmt`)

`03_localization/scripts/ldbmt.py` parses and rebuilds them. This is where most of our crashes came from: the
game accepts almost any *content*, but its resource loader silently depends on how Rockstar's builder *lays out*
each table. Copy the layout rules below exactly.

## Format (resource type 111, uncompressed)

```
file[0x00:0x10]  16-byte prefix (zeros), not part of the virtual block
file[0x10:]      virtual block; pointer VA = 0x50000000 + (file offset - 0x10)
0x20             '0DRP' resource header
root struct, 16-byte records:
  {u32 0xA8478889, u32 byte_len, u64 ptr}  offset array, one 16-byte entry per string:
        {u64 0, u64 (offset_in_chunk << 20) | (4 + chunk_index)}
  {u32 0x99331089, u32 0x10,     u64 ptr}  (leave alone)
  {u32 0x0101,     u32 byte_len, u64 ptr}  key table: Swiss-table groups, 16 control bytes + 16 slots
        slot {u32 label_hash, u32 0, u64 (string_index << 24) | tag}   (leave alone)
  {u32 0x10,       u32 byte_len, u64 ptr} x N   string chunks, each <= 1 MiB of NUL-terminated UTF-8
```

The key table maps the 32-bit `joaat` of a text label to a string index, so you only ever change the strings
and the offset array. Pointers inside the resource use the same 64-bit encoding as PSO data:
`section = q & 0xFFFFF` (1-based), `byte_offset = q >> 20`.

## Rule 1: never share strings

Rockstar never deduplicates: identical strings are stored twice (7,460 duplicates in `american_final`), and
offsets increase with the string index inside each chunk. A builder that merges duplicates crashes the game
(`SIGBUS` in a Swiss-map probe at load). `pack()` stores strings in index order; `merge_and_import.py` fails with
`E9 SHARED_REFS` when offsets are not unique and increasing per chunk.

## Rule 2: nothing may straddle the loader's segment split

The Res loader (eboot `0x2C2177A`) maps a virtual block of `virt` bytes as **two separately allocated segments**:
`[0, B)` and `[B, virt)` with `B = virt & 0x7FFF0000`. Rockstar's builder never places an object across `B`
(it leaves gaps instead; e.g. table #917 starts a chunk exactly at 0x20000). Grown tables that cross `B` crash.
Fix: move the straddling chunk to start at `B` if it fits in 64 KiB, else pad `virt` up to a multiple of
64 KiB (second segment empty, like Rockstar's `global` table with `virt 0x3B0000`). Checked by `E7 SEGMENT`.

## Rule 3: rebuild big tables the way Rockstar does ("natural layout")

For tables whose layout is ≥ 64 KiB, `ldbmt.rebuild_natural()` reproduces Rockstar's builder **byte for byte**
(verified against the real tables of 10 other languages + English identity in all 3 archives):

- Strings: in index order, each into the **first chunk that still has room** (capacity exactly 0x100000; a chunk
  may be exactly full). The number of chunks follows from the content; root = 0x30 + 16 × chunks; header u16 at
  `+0x5C` = 3 + chunks. Offsets are *not* increasing across chunks (as in the originals).
- Phase 1 objects: root, offsets, o10, keys, chunks…, o18, sorted by size rounded to 16, descending.
  Phase 2: "group B" split into its child descriptors (boundaries = pointer targets; usually 0x80, 0x40, 0x30,
  0x20, 0x10 and the 8-byte "end" at header +0x40), sorted the same way.
- `total` = sequential layout size (8-aligned), `S = total & ~0xFFFF`.
  - `S == 0`: sequential, 8-aligned (small tables).
  - else first-fit-decreasing, 16-aligned, into segment 1 `[0x60, S)`; what does not fit goes to segment 2 from
    `S`; `virt = pad16(end of segment 2)`. If segment 2 would reach 64 KiB, use sequential 8-aligned layout with
    `virt = S + 0x10000` instead.
- `o18 + 8` (u64) = number of loader segments (2 if split, else 1) — true for all 25,817 real tables.
- header u16 `+0x5E`: not split → `page(B0) + 1` if `page(B0) != page(virt - 8)`, else 0; split with phase-1
  objects in segment 2 → 0. One case ("only group-B descriptors overflow") is ambiguous in the originals; the
  code refuses it (`NotImplementedError`) and keeps that table in English. The Vietnamese build never hit it.

Small tables (< 64 KiB) are rebuilt sequentially; the earlier "append grown chunks" approach also works for them
once rules 1, 2 and 4 hold.

## Rule 4: the 256 KiB block rule of the archive

See [doc 3](03-rpf9.md#trap-3-the-256-kib-block-rule-resource-archives): tables that grow past 256 KiB must start on
a 0x40000 boundary, smaller ones must not cross one.

## Capacity

A chunk holds at most 1 MiB, but a table may have several chunks, so length is rarely a problem. A language that is
longer than English (more bytes per letter in UTF-8, longer words) mostly matters for UI space; `compact_table.py` asks a model to shorten the longest rows of a table if you need to.

## Labels and categories

Table names come from ViceViewerVI's name list via `name_hash()` (64-bit, in `gta6common.py`). Useful prefixes:
`settings`, `global` (UI/HUD), `idb_*` (items, shops, weapons, vehicles, clothing), `snapmatic`, mission codes
(`int_`, `com_`, `bil_`, `ban_`, `rob_`…), side content (`csc_`, `css_`, `ie_`, `rc_`…), ambient ped banks
(`0748_*` and hashed names). `extract_all.py` sorts all rows into priority tiers P1–P6 from these names
([doc 7](07-translation-pipeline.md)).

Text contains game tokens that must survive translation: `~INPUT_xxx~`, `~s~`, `~HUD_COLOUR_x~`, `%s`, `%d`,
`%1$s`… — see the tag guard in doc 7.
