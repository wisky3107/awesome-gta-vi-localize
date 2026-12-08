"""Build a .vipatch (Vietnamese localization patch) from the original game folder and the localized files.

The patch holds no game data: every output byte is either copied from the user's own original file (same offset,
or a moved/unchanged RPF entry found through the archive TOCs), a zero run, or new data (Vietnamese tables,
patched font, rebuilt TOCs) stored LZMA-compressed. eboot.bin is patched by SELF-segment byte patches (checked
against the original bytes) so it also works on other fSELF dumps of the same game version.

usage:
  python -I make_vipatch.py --base BASE_DIR --version 01.025.000 --out FILE.vipatch
      --file data_concat.rpf=PATCHED --file pack/story000/story000_concat.rpf=PATCHED ...
      --eboot PATCHED_EBOOT
"""
import argparse
import hashlib
import json
import os
import sys
import tempfile
import time
import zipfile

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
WS = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(WS, '03_localization', 'scripts'))
import viethoa_patcher as VP  # noqa: E402

MIN_RUN = 64
BLK = 1 << 20


def sha256_file(p):
    h = hashlib.sha256()
    with open(p, 'rb') as f:
        while True:
            b = f.read(16 << 20)
            if not b:
                return h.hexdigest()
            h.update(b)


def fine_delta(s, t, k=32):
    """Greedy block matcher (small inputs): [(t_off, s_off, n)] runs of t found in s, n >= k."""
    idx = {}
    for i in range(len(s) - k, -1, -1):
        idx[s[i:i + k]] = i
    out, pos = [], 0
    while pos <= len(t) - k:
        i = idx.get(t[pos:pos + k])
        if i is None:
            pos += 1
            continue
        n = k
        while pos + n < len(t) and i + n < len(s):
            step = min(4096, len(t) - pos - n, len(s) - i - n)
            if t[pos + n:pos + n + step] == s[i + n:i + n + step]:
                n += step
                continue
            while t[pos + n] == s[i + n]:
                n += 1
            break
        out.append((pos, i, n))
        pos += n
    return out


def entry_matches(src_path, tgt_path):
    """(tgt_off, src_off, n): RPF entries (and entries of nested archives) of the target whose bytes are
    identical to an entry of the original archive but stored elsewhere."""
    import gta6common as C
    R = C.R
    eb = R.Eboot(C.EBOOT_ELF)
    out = []
    with open(src_path, 'rb') as fs, open(tgt_path, 'rb') as ft:
        def rd(f, o, n):
            f.seek(o)
            return f.read(n)
        try:
            so, to = R.Archive(eb, rd(fs, 0, 0x400000)), R.Archive(eb, rd(ft, 0, 0x400000))
        except Exception as e:  # not an RPF: same-offset diff only
            print('   (no RPF TOC:', e, ')')
            return out
        src = {e.name_hash: e for e in so.entries}
        for e in to.entries:
            s = src.get(e.name_hash)
            if not e.ondisk or s is None or (s.offset == e.offset and s.ondisk == e.ondisk):
                continue
            td, sd = rd(ft, e.offset, e.ondisk), rd(fs, s.offset, s.ondisk)
            if td == sd:
                out.append((e.offset, s.offset, e.ondisk))
                continue
            try:
                sa, ta = R.Archive(eb, sd), R.Archive(eb, td)
            except Exception:
                continue
            ss = {x.name_hash: x for x in sa.entries}
            for x in ta.entries:
                y = ss.get(x.name_hash)
                if not x.ondisk or y is None:
                    continue
                xb, yb = td[x.offset:x.offset + x.ondisk], sd[y.offset:y.offset + y.ondisk]
                if xb == yb:
                    out.append((e.offset + x.offset, s.offset + y.offset, x.ondisk))
                elif x.restype != 111:          # e.g. the patched font library: reuse the original glyph bytes
                    m = fine_delta(yb, xb)
                    print(f'   fine delta nested entry {x.index}: {sum(n for _t, _s, n in m):,} of {len(xb):,} bytes'
                          f' copied from the original', flush=True)
                    out += [(e.offset + x.offset + t, s.offset + y.offset + s_, n) for t, s_, n in m]
    out.sort()
    for a, b in zip(out, out[1:]):
        assert a[0] + a[2] <= b[0], 'overlapping matches'
    return out


class OpWriter:
    def __init__(self, lit):
        self.ops, self.lit, self.nlit = [], lit, 0

    def copy(self, off, n):
        if n <= 0:
            return
        o = self.ops
        if o and o[-1][0] == 'c' and o[-1][1] + o[-1][2] == off:
            o[-1][2] += n
        else:
            o.append(['c', off, n])

    def zero(self, n):
        if n <= 0:
            return
        if self.ops and self.ops[-1][0] == 'z':
            self.ops[-1][1] += n
        else:
            self.ops.append(['z', n])

    def data(self, b):
        if not b:
            return
        self.lit.write(b)
        self.nlit += len(b)
        if self.ops and self.ops[-1][0] == 'd':
            self.ops[-1][1] += len(b)
        else:
            self.ops.append(['d', len(b)])


def runs(cls):
    """run-length encode a small-int class array -> [(cls, start, end)]"""
    if len(cls) == 0:
        return []
    cut = np.flatnonzero(np.diff(cls)) + 1
    starts = np.concatenate(([0], cut))
    ends = np.concatenate((cut, [len(cls)]))
    return [(int(cls[s]), int(s), int(e)) for s, e in zip(starts, ends)]


def diff_region(w, fs, ft, ssize, lo, hi):
    """Ops for target [lo, hi) using same-offset copies from the original, zero runs, or literal data."""
    pos = lo
    while pos < hi:
        n = min(BLK, hi - pos)
        ft.seek(pos)
        t = ft.read(n)
        s = b''
        if pos < ssize:
            fs.seek(pos)
            s = fs.read(min(n, ssize - pos))
        if t == s:
            w.copy(pos, n)
            pos += n
            continue
        ta = np.frombuffer(t, np.uint8)
        cls = np.full(n, 2, np.int8)                       # 2 = data
        if s:
            sa = np.frombuffer(s, np.uint8)
            cls[:len(sa)][ta[:len(sa)] == sa] = 1          # 1 = copy (same offset)
        cls[ta == 0] = 0                                   # 0 = zero (wins)
        rr = runs(cls)
        merged = []                                        # short zero/copy runs become data
        for c, a, b in rr:
            if c != 2 and b - a < MIN_RUN:
                c = 2
            if merged and merged[-1][0] == c:
                merged[-1][2] = b
            else:
                merged.append([c, a, b])
        for c, a, b in merged:
            if c == 0:
                w.zero(b - a)
            elif c == 1:
                w.copy(pos + a, b - a)
            else:
                w.data(t[a:b])
        pos += n


def build_ops(src_path, tgt_path, lit):
    ssize, tsize = os.path.getsize(src_path), os.path.getsize(tgt_path)
    matches = entry_matches(src_path, tgt_path)
    w = OpWriter(lit)
    with open(src_path, 'rb') as fs, open(tgt_path, 'rb') as ft:
        pos = 0
        for t_off, s_off, n in matches:
            diff_region(w, fs, ft, ssize, pos, t_off)
            w.copy(s_off, n)
            pos = t_off + n
        diff_region(w, fs, ft, ssize, pos, tsize)
    return w, matches


def self_patches(src_path, tgt_path):
    a, b = open(src_path, 'rb').read(), open(tgt_path, 'rb').read()
    if len(a) != len(b):
        raise SystemExit('eboot sizes differ')
    segs = VP.self_segments(a[:0x10000], src_path)
    x = np.frombuffer(a, np.uint8) != np.frombuffer(b, np.uint8)
    idx = np.flatnonzero(x)
    groups = []
    for i in idx:
        i = int(i)
        if groups and i - groups[-1][1] <= 8:
            groups[-1][1] = i + 1
        else:
            groups.append([i, i + 1])
    out = []
    for lo, hi in groups:
        seg = [k for k, (o, n) in segs.items() if o <= lo and hi <= o + n]
        if len(seg) != 1:
            raise SystemExit(f'eboot diff at {lo:#x} outside a plaintext segment')
        k = seg[0]
        out.append({'seg': k, 'off': lo - segs[k][0], 'old': a[lo:hi].hex(), 'new': b[lo:hi].hex()})
    return out, hashlib.sha256(a).hexdigest(), hashlib.sha256(b).hexdigest()


def main():
    if len(sys.argv) == 4 and sys.argv[1] == '--assemble-kit':     # refresh tool/README in an existing kit
        return assemble_kit(os.path.abspath(sys.argv[2]), sys.argv[3])
    ap = argparse.ArgumentParser()
    ap.add_argument('--base', required=True)
    ap.add_argument('--version', required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--file', action='append', default=[], help='relpath=patched file')
    ap.add_argument('--eboot')
    ap.add_argument('--content-id', default='EP1004-PPSA38500_00-GRANDTHEFTAUTO00')
    ap.add_argument('--game-version', default='01.002.001')
    a = ap.parse_args()
    files = []
    tmpdir = tempfile.mkdtemp(prefix='vipatch_', dir=os.path.dirname(os.path.abspath(a.out)))
    t0 = time.time()
    lits = []
    for spec in a.file:
        rel, tgt = spec.split('=', 1)
        src = os.path.join(a.base, *rel.split('/'))
        print(f'== {rel}', flush=True)
        litp = os.path.join(tmpdir, rel.replace('/', '_') + '.bin')
        with open(litp, 'wb') as lit:
            w, matches = build_ops(src, tgt, lit)
        member = 'data/' + rel.replace('/', '_') + '.bin'
        lits.append((litp, member))
        cop = sum(op[2] for op in w.ops if op[0] == 'c')
        zer = sum(op[1] for op in w.ops if op[0] == 'z')
        print(f'   ops {len(w.ops)}  entry matches {len(matches)}  copy {VP.human(cop)}  zero {VP.human(zer)}'
              f'  new data {VP.human(w.nlit)}', flush=True)
        files.append({'path': rel, 'kind': 'ops', 'game_version': a.game_version,
                      'src_size': os.path.getsize(src), 'src_fp': VP.quick_fp(src), 'src_sha256': sha256_file(src),
                      'tgt_size': os.path.getsize(tgt), 'tgt_fp': VP.quick_fp(tgt), 'tgt_sha256': sha256_file(tgt),
                      'data_member': member, 'ops': w.ops})
    if a.eboot:
        print('== eboot.bin', flush=True)
        pts, ssha, tsha = self_patches(os.path.join(a.base, 'eboot.bin'), a.eboot)
        for p in pts:
            print(f'   seg {p["seg"]} +{p["off"]:#x}: {p["old"]} -> {p["new"]}')
        files.append({'path': 'eboot.bin', 'kind': 'self', 'patches': pts, 'ref_src_sha256': ssha,
                      'ref_tgt_sha256': tsha})
    manifest = {'format': VP.FORMAT, 'title': 'GTA VI Viet hoa', 'version': a.version,
                'content_id': a.content_id, 'game_version': a.game_version,
                'created': time.strftime('%Y-%m-%d %H:%M:%S'), 'files': files}
    with zipfile.ZipFile(a.out, 'w', zipfile.ZIP_LZMA) as z:
        z.writestr('manifest.json', json.dumps(manifest, ensure_ascii=False, indent=1))
        for litp, member in lits:
            z.write(litp, member)
    for litp, _m in lits:
        os.remove(litp)
    os.rmdir(tmpdir)
    print(f'wrote {a.out} ({VP.human(os.path.getsize(a.out))}) in {time.time() - t0:.0f}s')
    print('sha256', sha256_file(a.out))
    assemble_kit(os.path.dirname(os.path.abspath(a.out)), a.version)


def assemble_kit(kit, version):
    """Copy the user-side tool, README (version filled in) and the font licence next to the .vipatch."""
    import shutil
    av = version.split('.')[0][-1] + version.split('.')[1]          # 01.025.000 -> 0125
    for f in ('viethoa_patcher.py', 'VIETHOA.bat'):   # CLI; the GUI exe is built by build_exe.py
        shutil.copy2(os.path.join(HERE, f), os.path.join(kit, f))
    readme = open(os.path.join(HERE, 'README_VI.md'), encoding='utf-8').read()
    readme = readme.replace('{VERSION}', version).replace('{AV}', av)
    open(os.path.join(kit, 'README_VI.md'), 'w', encoding='utf-8', newline='\r\n').write(readme)
    shutil.copy2(os.path.join(WS, '04_fonts', 'candidates', 'licenses', 'OFL_bevietnampro.txt'),
                 os.path.join(kit, 'LICENSE_FONT_BeVietnamPro_OFL.txt'))
    print('kit ready:', kit, sorted(os.listdir(kit)))


if __name__ == '__main__':
    main()
