"""Patch GTA VI PS5 eboot.bin (01.002.001 fSELF, RPF9-sig patched) so the game's own case mapping handles
Vietnamese letters (U+1EA0..U+1EFF, Latin Extended Additional).

Why: UI text is upper-cased by Rockstar's toUpper 0x8b1fbc0 (callers 0x1d320b5, 0x3996574); toLower 0x85edad0 is
its twin. Both test "pair" ranges (upper = even, lower = odd) with one 8-lane AVX2 range vector:
  add  vector VA 0x9c84620 (u32 x8, = -range_start)
  limit vector VA 0x9c8bf40 (u32 x8, = range_end - range_start)
  toUpper: c in a range -> c & ~1        toLower: c in a range -> c | 1
Original ranges: 100-12F 132-137 14A-177 182-185 1A0-1A5 1DE-1EF 1F8-21F 222-233; no Latin Extended
Additional, so ả ạ ấ ồ ộ ừ ể ị ụ... stay lowercase in upper-cased UI text ("BảN Đồ").

Patch (only these two functions reference the vectors):
  lane 6: 1F8-21F -> 1F8-233 (merged with lane 7; only U+0220/U+0221 change: Ƞ/ȡ, unused)
  lane 7: 222-233 -> 1EA0-1EFF (all Vietnamese letters + Ỻ..ỿ, all even/odd pairs)

Usage:
  python -I patch_eboot_vncase.py <in eboot.bin> <out eboot.bin>
"""
import hashlib
import os
import struct
import sys

SEG_VA = 0x8F6C000          # PT_LOAD 1 (r--), SELF entry with segment index 1
ADD_VA = 0x9C84620
LIM_VA = 0x9C8BF40
ADD_ORIG = (0xFFFFFF00, 0xFFFFFECE, 0xFFFFFEB6, 0xFFFFFE7E, 0xFFFFFE60, 0xFFFFFE22, 0xFFFFFE08, 0xFFFFFDDE)
LIM_ORIG = (0x2F, 0x5, 0x2D, 0x3, 0x5, 0x11, 0x27, 0x11)
ADD_NEW = ADD_ORIG[:7] + ((-0x1EA0) & 0xFFFFFFFF,)
LIM_NEW = LIM_ORIG[:6] + (0x233 - 0x1F8, 0x1EFF - 0x1EA0)


def seg_offset(data, seg_index):
    if data[:4] not in (b'\x54\x14\xf5\xee', b'\x4f\x15\x3d\x1d'):
        raise SystemExit('input is not a PS5 SELF')
    nent, = struct.unpack_from('<H', data, 0x18)
    for i in range(nent):
        props, off, fsz, _msz = struct.unpack_from('<QQQQ', data, 0x20 + i * 0x20)
        if props & 0x800 and (props >> 20) & 0xFFFF == seg_index:
            if props & 0xA:
                raise SystemExit('segment is encrypted or compressed')
            return off, fsz
    raise SystemExit(f'segment {seg_index} not found')


def ranges(add, lim):
    return ' '.join(f'{(-a) & 0xFFFFFFFF:X}-{((-a) + l) & 0xFFFFFFFF:X}' for a, l in zip(add, lim))


def main(argv):
    if len(argv) != 2:
        sys.exit(__doc__)
    src, dst = argv
    if os.path.abspath(src) == os.path.abspath(dst):
        raise SystemExit('refusing to overwrite input in place')
    data = bytearray(open(src, 'rb').read())
    off, fsz = seg_offset(data, 1)
    fa, fl = off + ADD_VA - SEG_VA, off + LIM_VA - SEG_VA
    assert ADD_VA - SEG_VA + 32 <= fsz and LIM_VA - SEG_VA + 32 <= fsz
    got = (struct.unpack_from('<8I', data, fa), struct.unpack_from('<8I', data, fl))
    if got != (ADD_ORIG, LIM_ORIG):
        raise SystemExit(f'unexpected vectors: {ranges(*got)}')
    struct.pack_into('<8I', data, fa, *ADD_NEW)
    struct.pack_into('<8I', data, fl, *LIM_NEW)
    os.makedirs(os.path.dirname(os.path.abspath(dst)), exist_ok=True)
    with open(dst, 'wb') as f:
        f.write(data)
    print('ranges before:', ranges(ADD_ORIG, LIM_ORIG))
    print('ranges after :', ranges(ADD_NEW, LIM_NEW))
    print(f'add vector file {fa:#x}, limit vector file {fl:#x}')
    print(f'patched {dst} ({len(data):,} bytes) sha256 {hashlib.sha256(data).hexdigest()}')


if __name__ == '__main__':
    main(sys.argv[1:])
