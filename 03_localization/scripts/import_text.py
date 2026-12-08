"""Import Vietnamese strings into GTA VI (PS5 01.002.001) and write a new data_concat.rpf.

usage: python -I import_text.py <translations.json> <out dir> [--mode inplace|grow] [--relocate]

translations.json: list of rows {table, key (label hash hex) or i (index), t (optional, default 0), vi}
  rows with an empty "vi" are skipped.
--mode inplace  every table must fit in its existing chunks: no RPF TOC is changed (default: grow)
--relocate      write every modified resource at the end of the archive even if it fits (tests TOC rewrite)

The original data_concat.rpf is only read. The output is <out dir>/data_concat.rpf plus a report.
"""
import hashlib
import json
import os
import shutil
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gta6common as C  # noqa: E402
import ldbmt  # noqa: E402

R = C.R
sys.stdout.reconfigure(encoding='utf-8')


def align(n, a=16):
    return (n + a - 1) // a * a


def main(argv):
    src_json, out_dir = argv[0], argv[1]
    mode = argv[argv.index('--mode') + 1] if '--mode' in argv else 'grow'
    relocate = '--relocate' in argv
    font_path = argv[argv.index('--font') + 1] if '--font' in argv else None
    if font_path and mode == 'inplace':
        raise SystemExit('--font needs --mode grow (the font library grows)')
    rows = [r for r in json.load(open(src_json, encoding='utf-8')) if r.get('vi')]
    raw_rows = json.load(open(os.path.join(C.WS, '03_localization', 'raw_export', 'american.json'), encoding='utf-8'))
    table_hash = {r['table']: int(r['entry_hash'], 16) for r in raw_rows}

    eb, outer, ent, data, a = C.open_american()
    by_hash = {e.name_hash: e for e in a.entries}
    todo = {}
    for r in rows:
        h = int(r['entry_hash'], 16) if r.get('entry_hash') else table_hash[r['table']]
        todo.setdefault(h, []).append(r)

    nested = bytearray(data)
    pend = len(data) - a.trailer
    appended = bytearray()
    report = []
    changed_entries = set()
    for h, rs in todo.items():
        e = by_hash[h]
        raw = data[e.offset:e.offset + e.ondisk]
        tables = ldbmt.parse(raw)
        news = [list(t.strings) for t in tables]
        for r in rs:
            t = int(r.get('t', 0))
            if r.get('key'):
                inv = {v: k for k, v in tables[t].keys.items()}
                i = inv[int(r['key'], 16)]
            else:
                i = int(r['i'])
            if r.get('en') is not None and tables[t].strings[i] != r['en']:
                raise SystemExit(f"{r['table']} {r.get('key')}: English text differs from the game: "
                                 f"{tables[t].strings[i]!r} != {r['en']!r}")
            news[t][i] = r['vi']
        new_raw, grew = ldbmt.rebuild(raw, tables, news, allow_grow=(mode != 'inplace'))
        if [t.strings for t in ldbmt.parse(new_raw)] != news:
            raise SystemExit(f'entry {e.index}: rebuilt table does not read back')
        if (grew or relocate) and mode != 'inplace':
            new_raw = new_raw + bytes(align(len(new_raw)) - len(new_raw))
            al = min(e.offset & -e.offset, 0x40000) if e.offset else 16
            off = align(pend + len(appended), max(al, 16))
            appended += bytes(off - (pend + len(appended)))
            appended += new_raw
            a.set_res(e, off, len(new_raw), len(new_raw) - ldbmt.PRE)
            how = 'relocated'
        else:
            assert len(new_raw) == e.ondisk
            nested[e.offset:e.offset + e.ondisk] = new_raw
            how = 'in place'
        changed_entries.add(e.index)
        report.append(f'{rs[0]["table"]} (entry {e.index}): {len(rs)} strings, {how}, '
                      f'{len(raw):,} -> {len(new_raw):,} bytes')

    toc_changed = bool(appended)
    if toc_changed:
        nested = nested[:pend] + appended + nested[pend:]
        toc = a.reencrypt_toc()
        nested[0x40:0x40 + len(toc)] = toc
    nested = bytes(nested)

    # nested archives to append to the outer archive: {outer entry: new bytes}
    replace = {}
    if toc_changed:
        replace[ent.index] = nested
    font_info = None
    if font_path:
        fent, fnested, fidx = patch_font(eb, outer, open(font_path, 'rb').read(), report)
        replace[fent.index] = fnested
        font_info = (fent.index, fidx, open(font_path, 'rb').read())

    os.makedirs(out_dir, exist_ok=True)
    out_path = os.path.join(out_dir, 'data_concat.rpf')
    src_size = os.path.getsize(C.DATA_CONCAT)
    with open(C.DATA_CONCAT, 'rb') as src, open(out_path, 'wb') as dst:
        if not replace:
            shutil.copyfileobj(src, dst, 64 << 20)
            dst.seek(ent.offset)
            dst.write(nested)
        else:
            # outer: append the new nested archives before the outer trailer and point their entries at them
            o_pend = src_size - outer.trailer
            remaining = o_pend
            while remaining:
                buf = src.read(min(64 << 20, remaining))
                dst.write(buf)
                remaining -= len(buf)
            pos = o_pend
            dst.write(bytes(align(pos) - pos)); pos = align(pos)
            for idx, blob in replace.items():
                e = outer.entries[idx]
                al = min(e.offset & -e.offset, 0x40000) if e.offset else 16
                new_pos = align(pos, max(al, 16))
                if new_pos > pos:
                    dst.write(bytes(new_pos - pos))
                    pos = new_pos
                dst.write(blob)
                pad = align(len(blob)) - len(blob)
                dst.write(bytes(pad))
                outer.set_file(e, pos, len(blob) + pad, len(blob))
                pos += len(blob) + pad
            dst.write(src.read())                       # outer trailer
            toc = outer.reencrypt_toc()
            dst.seek(0x40)
            dst.write(toc)
    toc_changed = toc_changed or bool(replace)
    report.insert(0, f'mode={mode} relocate={relocate} toc_changed={toc_changed} '
                     f'output {os.path.getsize(out_path):,} bytes (original {src_size:,})')
    verify(out_path, eb, todo, by_hash, changed_entries, data, report, set(replace) | {ent.index}, font_info)
    with open(os.path.join(out_dir, 'import_report.txt'), 'w', encoding='utf-8') as f:
        f.write('\n'.join(report) + '\n')
    print('\n'.join(report))


def verify(path, eb, todo, by_hash_orig, changed, orig_nested, report, outer_changed=(), font_info=None):
    """Reopen the output, check every translated string and that untouched entries are byte-identical."""
    with open(path, 'rb') as f:
        outer2 = R.Archive(eb, f.read(0x100000))
        ent2 = next(e for e in outer2.entries if e.name_hash == C.AMERICAN_HASH)
        f.seek(ent2.offset)
        nd = f.read(ent2.size)
        # untouched outer entries: compare with the original file
        with open(C.DATA_CONCAT, 'rb') as g:
            orig_outer = R.Archive(eb, g.read(0x100000))
            for e1, e2 in zip(orig_outer.entries, outer2.entries):
                if e1.index in outer_changed:
                    continue
                assert (e1.offset, e1.size) == (e2.offset, e2.size), f'outer entry {e1.index} moved'
                for pos in range(0, e1.size, 64 << 20):
                    n = min(64 << 20, e1.size - pos)
                    g.seek(e1.offset + pos); f.seek(e2.offset + pos)
                    if g.read(n) != f.read(n):
                        raise SystemExit(f'outer entry {e1.index} differs')
    a2 = R.Archive(eb, nd)
    a1 = R.Archive(eb, orig_nested)
    for e1, e2 in zip(a1.entries, a2.entries):
        if e1.index in changed:
            continue
        if orig_nested[e1.offset:e1.offset + e1.ondisk] != nd[e2.offset:e2.offset + e2.ondisk]:
            raise SystemExit(f'nested entry {e1.index} differs')
    checked = 0
    for h, rs in todo.items():
        e = next(x for x in a2.entries if x.name_hash == h)
        tables = ldbmt.parse(nd[e.offset:e.offset + e.ondisk])
        for r in rs:
            t = tables[int(r.get('t', 0))]
            i = {v: k for k, v in t.keys.items()}[int(r['key'], 16)] if r.get('key') else int(r['i'])
            assert t.strings[i] == r['vi'], (r, t.strings[i])
            checked += 1
    if font_info:
        fi, idx, gfx = font_info
        with open(path, 'rb') as f:
            fe = outer2.entries[fi]
            f.seek(fe.offset)
            fa = R.Archive(eb, f.read(fe.size))
            x = fa.entries[idx]
            assert fa.raw(x) == gfx, 'font library not read back'
            with open(C.DATA_CONCAT, 'rb') as g:
                oe = R.Archive(eb, g.read(0x100000)).entries[fi]
                g.seek(oe.offset)
                fo_ = R.Archive(eb, g.read(oe.size))
            for e1, e2 in zip(fo_.entries, fa.entries):
                if e1.index != idx:
                    assert fo_.raw(e1) == fa.raw(e2), f'font archive entry {e1.index} differs'
        report.append(f'verify: font library read back ({len(gfx):,} bytes), other font files byte-identical')
    report.append(f'verify: OK - {checked} translated strings read back, all other entries byte-identical, '
                  f'outer TOC entries {len(outer2.entries)}, nested entries {len(a2.entries)}')
    report.append('sha256 ' + sha256_file(path))


FONTLIB_HASH = 0x3684a0e01062e673    # data/ui/scaleform/scaleform_fontlib (data_concat.rpf entry)
EFIGS_HASH = 0x59491bd4a284bc97      # gfxfontlib_efigs


def patch_font(eb, outer, gfx, report):
    """Returns (outer entry, new nested fontlib archive bytes, nested entry index)."""
    fent = next(e for e in outer.entries if e.name_hash == FONTLIB_HASH)
    with open(C.DATA_CONCAT, 'rb') as f:
        f.seek(fent.offset)
        data = f.read(fent.size)
    fa = R.Archive(eb, data)
    x = next(e for e in fa.entries if e.name_hash == EFIGS_HASH)
    assert x.codec == 0 and x.enc is None and x.file_at is not None
    pend = len(data) - fa.trailer
    al = min(x.offset & -x.offset, 0x40000) if x.offset else 16
    off = align(pend, max(al, 16))
    blob = gfx + bytes(align(len(gfx)) - len(gfx))
    new = bytearray(data[:pend]) + bytes(off - pend) + blob + data[pend:]
    old_size = x.size
    fa.set_file(x, off, len(blob), len(gfx))
    toc = fa.reencrypt_toc()
    new[0x40:0x40 + len(toc)] = toc
    report.append(f'font: gfxfontlib_efigs {old_size:,} -> {len(gfx):,} bytes (fontlib entry {fent.index})')
    return fent, bytes(new), x.index


def sha256_file(p):
    h = hashlib.sha256()
    with open(p, 'rb') as f:
        for b in iter(lambda: f.read(64 << 20), b''):
            h.update(b)
    return h.hexdigest()


if __name__ == '__main__':
    main(sys.argv[1:])
