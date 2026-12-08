"""Shared paths and helpers for the GTA VI PS5 Vietnamese localization pipeline."""
import gzip
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
WS = os.path.abspath(os.path.join(HERE, '..', '..'))
sys.path.insert(0, os.path.join(WS, 'tools', 'scripts'))
sys.path.insert(0, HERE)

import rpf9ps5 as R  # noqa: E402

# Paths can be overridden with environment variables (defaults = this workspace's layout):
#   GTA6_GAME_DIR   original game dump (folder with eboot.bin, data_concat.rpf, pack/...)
#   GTA6_EBOOT_ELF  eboot.bin converted to a plain ELF with tools/scripts/self2elf.py
#   GTA6_NAMES      ViceViewerVI's names.txt.gz (hash -> file name list)
_ENV = os.environ.get
GAME_DIR = _ENV('GTA6_GAME_DIR') or os.path.abspath(os.path.join(WS, '..', 'BASE_FULL_01.002.001'))
EBOOT_ELF = _ENV('GTA6_EBOOT_ELF') or os.path.join(WS, '02_rpf_unpacked', 'gamefolder', 'eboot.bin')
DATA_CONCAT = (os.path.join(_ENV('GTA6_GAME_DIR'), 'data_concat.rpf') if _ENV('GTA6_GAME_DIR')
               else os.path.join(WS, '01_extracted_pkg', 'data_concat.rpf'))
NAMES_GZ = _ENV('GTA6_NAMES') or os.path.join(WS, 'tools', 'ViceViewerVI', 'names.txt.gz')
AMERICAN_HASH = 0x8410e9bb60b98d7e   # data/lang/american_final.rpf inside data_concat.rpf
RES_LDBMT = 111

M64 = (1 << 64) - 1


def _rotl(x, r):
    return ((x << r) | (x >> (64 - r))) & M64


def _fmix(k):
    k ^= k >> 33
    k = (k * 0xff51afd7ed558ccd) & M64
    k ^= k >> 33
    k = (k * 0xc4ceb9fe1a85ec53) & M64
    k ^= k >> 33
    return k


def name_hash(path):
    """First 64 bits of MurmurHash3_x64_128 (seed 0) of the lowercased path, length low byte only."""
    d = path.replace('\\', '/').lower().encode('utf-8')
    c1, c2 = 0x87c37b91114253d5, 0x4cf5ad432745937f
    h1 = h2 = 0
    nb = len(d) // 16
    for i in range(nb):
        k1 = int.from_bytes(d[i * 16:i * 16 + 8], 'little')
        k2 = int.from_bytes(d[i * 16 + 8:i * 16 + 16], 'little')
        k1 = (k1 * c1) & M64; k1 = _rotl(k1, 31); k1 = (k1 * c2) & M64; h1 ^= k1
        h1 = _rotl(h1, 27); h1 = (h1 + h2) & M64; h1 = (h1 * 5 + 0x52dce729) & M64
        k2 = (k2 * c2) & M64; k2 = _rotl(k2, 33); k2 = (k2 * c1) & M64; h2 ^= k2
        h2 = _rotl(h2, 31); h2 = (h2 + h1) & M64; h2 = (h2 * 5 + 0x38495ab5) & M64
    t = d[nb * 16:]
    t1 = int.from_bytes(t[:8], 'little')
    t2 = int.from_bytes(t[8:], 'little') if len(t) > 8 else 0
    if len(t) > 8:
        t2 = (t2 * c2) & M64; t2 = _rotl(t2, 33); t2 = (t2 * c1) & M64; h2 ^= t2
    if len(t) > 0:
        t1 = (t1 * c1) & M64; t1 = _rotl(t1, 31); t1 = (t1 * c2) & M64; h1 ^= t1
    ln = len(d) & 0xFF
    h1 ^= ln; h2 ^= ln
    h1 = (h1 + h2) & M64; h2 = (h2 + h1) & M64
    h1 = _fmix(h1); h2 = _fmix(h2)
    return (h1 + h2) & M64


def load_names(hashes):
    """hash -> name for the given 64-bit hashes, from ViceViewerVI's name list (plus extension-less forms)."""
    want = set(hashes)
    out = {}
    if not os.path.exists(NAMES_GZ):
        return out
    with gzip.open(NAMES_GZ, 'rt', encoding='utf-8', errors='replace') as f:
        for line in f:
            p = line.split('\t', 1)[0].strip()
            if not p or p.startswith('#'):
                continue
            for cand in (p, p.rsplit('.', 1)[0] if '.' in p.rsplit('/', 1)[-1] else None):
                if cand:
                    h = name_hash(cand)
                    if h in want and h not in out:
                        out[h] = p
    return out


def open_american(eb=None):
    """Returns (eboot, outer archive (TOC only), outer entry, nested american archive bytes, nested Archive)."""
    eb = eb or R.Eboot(EBOOT_ELF)
    with open(DATA_CONCAT, 'rb') as f:
        head = f.read(0x100000)
        outer = R.Archive(eb, head)
        ent = next(e for e in outer.entries if e.name_hash == AMERICAN_HASH)
        f.seek(ent.offset)
        data = f.read(ent.size)
    return eb, outer, ent, data, R.Archive(eb, data)
