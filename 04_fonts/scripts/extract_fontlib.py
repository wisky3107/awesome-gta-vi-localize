"""Extract the game's original font library gfxfontlib_efigs (17 DefineFont3 fonts) from data_concat.rpf:
data_concat.rpf -> data/ui/scaleform/scaleform_fontlib (nested RPF9) -> gfxfontlib_efigs (stored, unencrypted).

usage: python -I extract_fontlib.py [out path]
       default out: 04_fonts/original/scaleform_fontlib.rpf/gfxfontlib_efigs (the input of build_fontlib.py)
Paths of the eboot ELF and data_concat.rpf come from gta6common (env GTA6_EBOOT_ELF / GTA6_GAME_DIR).
"""
import hashlib
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
WS = os.path.abspath(os.path.join(HERE, '..', '..'))
sys.path.insert(0, os.path.join(WS, '03_localization', 'scripts'))
import gta6common as C  # noqa: E402

R = C.R
FONTLIB_HASH = 0x3684a0e01062e673    # data/ui/scaleform/scaleform_fontlib (data_concat.rpf entry)
EFIGS_HASH = 0x59491bd4a284bc97      # gfxfontlib_efigs (entry of the nested fontlib archive)


def main(argv):
    out = argv[0] if argv else os.path.join(WS, '04_fonts', 'original', 'scaleform_fontlib.rpf', 'gfxfontlib_efigs')
    eb = R.Eboot(C.EBOOT_ELF)
    with open(C.DATA_CONCAT, 'rb') as f:
        outer = R.Archive(eb, f.read(0x100000))
        fent = next(e for e in outer.entries if e.name_hash == FONTLIB_HASH)
        f.seek(fent.offset)
        data = f.read(fent.size)
    fa = R.Archive(eb, data)
    x = next(e for e in fa.entries if e.name_hash == EFIGS_HASH)
    if x.codec != 0 or x.enc is not None:
        raise SystemExit('gfxfontlib_efigs is compressed/encrypted - unexpected for this game version')
    gfx = fa.raw(x)
    if gfx[:3] not in (b'GFX', b'CFX'):
        raise SystemExit(f'unexpected font library header {gfx[:4]!r}')
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    with open(out, 'wb') as f:
        f.write(gfx)
    print(f'{out}: {len(gfx):,} bytes, sha256 {hashlib.sha256(gfx).hexdigest()}')


if __name__ == '__main__':
    main(sys.argv[1:])
