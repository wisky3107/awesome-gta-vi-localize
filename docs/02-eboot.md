# 2. The eboot

`eboot.bin` in a decrypted dump is a PS5 *fake-signed* SELF (magic `54 14 F5 EE` or `4F 15 3D 1D`): a SELF
header, a table of segment entries, then the ELF. For each segment entry `props & 0x800` means "blocked"
(present in the file), `props & 2` encrypted, `props & 8` compressed, `(props >> 20) & 0xFFFF` the program
header index. In an fSELF every segment is plaintext and every digest table is zero, so you can patch bytes
directly and the console still loads it. There is no self-check of the code segment.

`tools/scripts/self2elf.py` turns it into a plain ELF (for disassembly and for reading the RPF9 keys).
Patches are applied to the **fSELF** you ship, not to the ELF.

To map a virtual address to a file offset: find the SELF entry whose segment index matches the `PT_LOAD`
containing the address, then `file_off = entry.offset + (VA - segment.vaddr)`. In 01.002.001, `PT_LOAD 0`
(code, VA 0x400000…) starts at file offset 0x485D0 and `PT_LOAD 1` (read-only data, VA 0x8F6C000) at 0x8FBA690.

## Patch 1 (required): RPF9 table-of-contents signature

Every RPF9 archive carries an RSA-2048 signature over its header, encrypted content node and Dense table.
The PS5 build **does** verify it (unlike what the Xbox research suggested), so any archive you rebuild makes the
game stop with *"Something went wrong"* after a black screen.

- Both mount paths (`0x8E0BDE`, `0x8403D3A`) call `0x8E1100(rpf_ctx, verify_sig)`.
- Inside it, `0x8E1275` decrypts the root node (key id `0x10000005`), then `0x8E1282 test r14b, r14b` /
  `0x8E1285 je 0x8E1367` skips the RSA check (`0x8400DF0` → `0x840B5E0` → `0x2122360`) when `verify_sig == 0`.
  The public key lives in the key table under `(key_id << 32) | 0x05000000`.
- Patch **VA 0x8E1285** (file offset 0x929855): `0F 84 DC 00 00 00` → `E9 DD 00 00 00 90`
  (`jmp 0x8E1367; nop`). This takes Rockstar's own skip-verify path; no side effects seen in our testing.

```bat
python -I tools\scripts\patch_eboot_rpf9sig.py %GTA6_GAME_DIR%\eboot.bin 05_repacked_rpf\eboot_nosig\eboot.bin
```

The script checks the surrounding bytes before writing and refuses a different build.

## Patch 2 (only if your letters are missing): upper-case ranges

UI that shows text in capitals ("MAP", "PAUSE") calls Rockstar's own case mapping, not the C library:
toUpper `0x8B1FBC0` (callers `0x1D320B5`, `0x3996574`) and its twin toLower `0x85EDAD0`. Besides `-0x20` ranges for
Latin-1, Greek and Cyrillic and a switch for odd cases, both test **8 "pair" ranges at once with one AVX2
vector**: upper = even code point, lower = odd (`toUpper: c & ~1`, `toLower: c | 1`).

| Vector | VA (in `PT_LOAD 1`) | Meaning |
| --- | --- | --- |
| add | `0x9C84620` | 8 × u32 = −range_start |
| limit | `0x9C8BF40` | 8 × u32 = range_end − range_start |

Original ranges: `100-12F 132-137 14A-177 182-185 1A0-1A5 1DE-1EF 1F8-21F 222-233`.
**Latin Extended Additional (U+1E00–1EFF) is missing**, so Vietnamese ả ạ ấ ồ ộ ừ… stayed lower-case inside
upper-cased text ("BảN Đồ"). Our fix (4 bytes, `tools/scripts/patch_eboot_vncase.py`):

- lane 6: `1F8-21F` → `1F8-233` (absorbs lane 7; only U+0220/0221 Ƞ/ȡ change, unused)
- lane 7: `222-233` → `1EA0-1EFF`

For your language: check that every letter pair you use is either in these ranges, in the `-0x20` blocks, or
handled by the odd-case switch. If not, free a lane the same way and point it at your block. Pairs must be
even/odd (upper/lower) inside a range; blocks laid out differently need the switch instead.

Lesson learned: zoom screenshots before deciding which letters are "fine" — in condensed fonts a lower-case
letter with a diacritic can look like its capital.

## Reading the RPF9 keys

`tools/scripts/rpf9ps5.py` reads at run time from the ELF: the key table (`0x9ED4620`, 64 records of 24 bytes,
AES keys under `(key_id << 32) | 0x02000000`), the white-box decryption tables (`0x9B33D80`, `0x9B34D80`), the
encryption tables (`0x9B3DD80`, `0x9B3ED80`) and the root IV (`0x9AC0A80`). Nothing is stored in this repo.
A different game version moves these addresses; find them again (ViceViewerVI's `Eboot.cs` shows how).
