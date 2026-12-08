# 10. Troubleshooting

Every failure we hit on a real PS5, in the order we hit them.

| Symptom | Cause | Fix |
| --- | --- | --- |
| Black screen, then *"Something went wrong"*, with any rebuilt archive | RSA-2048 TOC signature check | eboot patch at VA `0x8E1285` ([doc 2](02-eboot.md)) |
| Same, even with the eboot patch and an identity repack that changes the TOC | TOC read as `[0x40, 0x40+s1)`: re-encryption overwrote 64 bytes of Dense | `toc = data[0x40:s1]`; assert Dense unchanged ([doc 3](03-rpf9.md)) |
| Frozen halfway through the splash image (new fonts) | font library moved without its 256 KiB alignment; `FontBoundsTable` with real bounds overflowing int16 | keep `min(off & -off, 0x40000)` alignment; keep bounds all zero ([doc 6](06-fonts.md)) |
| *"Something went wrong"* after translating many tables | grown objects straddling the Res loader's split at `virt & 0x7FFF0000` | rule 2 in [doc 4](04-text-tables.md) |
| Still crashing, structure checks clean | entries ≤ 256 KiB crossing a 0x40000 boundary, or bigger ones not starting on one | 256 KiB block rule ([doc 3](03-rpf9.md)) |
| `SIGBUS` in a Swiss-map probe at load, even with **English text in your layout** (`--layout-only`) | duplicate strings merged into shared offsets | never deduplicate ([doc 4](04-text-tables.md), rule 1) |
| Big tables (`global`, `settings`, `snapmatic`) crash or were left in English | non-Rockstar layout for tables ≥ 64 KiB | natural layout (rule 3) |
| Some letters stay lower-case in upper-cased UI ("BảN Đồ") | Rockstar's toUpper has no range for that Unicode block | upper-case range patch ([doc 2](02-eboot.md)) |
| A build crashes right after installing, the next identical attempt works | stale console state from the previous build | restart the PS5 after every install |
| Update refuses to install / installs over the wrong base | version not higher than the installed one, or built against the wrong reference | raise the middle version number; build against the installed build's `.remastered.pkg` |

## How we bisected

1. Translate one archive only (`--archives final`), keep the others original → which archive?
2. `--layout-only`: your exact layout, original English strings → structure or content?
3. `--vi-entries <list>`: only a subset of tables → which tables?
4. Compare against Rockstar's tables of other languages: the game ships 10+ languages built by Rockstar's own
   tool. Rebuilding *their* strings with your builder and comparing byte for byte is the best test of a layout
   rule (`ldbmt.rebuild_natural` was verified that way).

Crash screens on our firmware showed `RIP`/backtrace addresses; when they fall inside the eboot, disassemble
around them — the Swiss-map probe at `0x4E7A04` pointed us to the shared-string problem.
