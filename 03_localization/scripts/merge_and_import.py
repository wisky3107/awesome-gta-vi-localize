"""Merge translated batches from 03_localization/translated/batches/ across all 3 GTA VI archives,
run full strict validation (tags, glyphs, Humanizer, AND #ldbmt 1 MiB chunk capacity per table),
and optionally repack all modified RPF9 archives (data_concat.rpf, story000_concat.rpf,
shared_minigame000_concat.rpf) with verified Dense [s1..s0) + original alignment preservation.

usage:
  python -I merge_and_import.py --validate-only
  python -I merge_and_import.py --out 05_repacked_rpf\\full_vi --font 04_fonts\\patched\\gfxfontlib_efigs
"""
import argparse
import collections
import hashlib
import json
import os
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import convlist  # noqa: E402
import gta6common as C  # noqa: E402
import ldbmt  # noqa: E402
import tag_guard as TG  # noqa: E402

R = C.R
sys.stdout.reconfigure(encoding='utf-8')
BASE_FULL = convlist.BASE_FULL
LOC_DIR = TG.LOC_DIR
TRANS_BATCH_ROOT = os.path.join(LOC_DIR, 'translated', 'batches')
MERGED_DIR = os.path.join(LOC_DIR, 'translated', 'merged')

ARCHIVE_SPEC = {
    'final': ('data_concat.rpf', 'data/lang/american_final.rpf'),
    'story000': (r'pack\story000\story000_concat.rpf', 'data/lang/american_story000.rpf'),
    'minigame000': (r'pack\shared_minigame000\shared_minigame000_concat.rpf', 'data/lang/american_minigame000.rpf'),
}

FONTLIB_HASH = 0x3684A0E01062E673
EFIGS_HASH = 0x59491BD4A284BC97


def align(n, a=16):
    return (n + a - 1) // a * a


LAYOUT_ONLY = False  # set by --layout-only
RELOCATE_ONLY = False  # set by --relocate-only
SWAP_LANG = ''       # set by --swap-lang: diagnostics, selected tables = another language's original bytes + its Dense hash
NATURAL = False      # set by --natural: Rockstar layout (ldbmt.rebuild_natural); unsupported (>=64 KiB) tables keep English
KEEP_OTHERS = False  # set by --keep-others: tables NOT listed in --vi-entries stay byte-identical (original layout)
VI_ENTRIES = None    # set by --vi-entries: {arch_id: {entry index}} that keep Vietnamese text
IO_BLOCK = 0x40000   # resource archives: no entry <= 256 KiB crosses a 256 KiB boundary, bigger ones start on one


def place(pos, length, al):
    """First offset >= pos for an entry of `length` bytes that keeps alignment `al` and Rockstar's 256 KiB rule."""
    off = align(pos, max(al, 16))
    if length > IO_BLOCK or off // IO_BLOCK != (off + length - 1) // IO_BLOCK:
        off = align(off, IO_BLOCK)
    return off


def refs_ok(refs):
    """No shared strings: offsets unique, and inside every chunk ascending with the string index (Rockstar packs
    first-fit in index order, so across chunks the order may interleave, e.g. american_final 'global')."""
    if len(set(refs)) != len(refs):
        return False
    last = {}
    for ci, off in refs:
        if off <= last.get(ci, -1):
            return False
        last[ci] = off
    return True


def io_block_violations(archive):
    bad = []
    for e in archive.entries:
        ln = e.ondisk
        if not ln:
            continue
        if ln > IO_BLOCK:
            if e.offset % IO_BLOCK:
                bad.append(e.index)
        elif e.offset // IO_BLOCK != (e.offset + ln - 1) // IO_BLOCK:
            bad.append(e.index)
    return bad


def collect_translations(extra_json=None):
    """Load all translated rows from translated/batches/*/*.json (and optional extra json like poc_strings.json)."""
    by_arch = collections.defaultdict(list)
    seen = set()

    if os.path.isdir(TRANS_BATCH_ROOT):
        for root, _, files in os.walk(TRANS_BATCH_ROOT):
            for fn in sorted(files):
                if not fn.endswith('.json'):
                    continue
                doc = json.load(open(os.path.join(root, fn), encoding='utf-8'))
                for r in doc.get('rows', []):
                    vi = r.get('vi') or ''
                    if not vi:
                        continue
                    arch = r.get('archive', 'final')
                    uid = (arch, r['entry_hash'], r['t'], r['i'])
                    if uid in seen:
                        continue
                    seen.add(uid)
                    by_arch[arch].append(r)

    if extra_json and os.path.exists(extra_json):
        rows = json.load(open(extra_json, encoding='utf-8'))
        # Map table -> entry_hash from american.json if needed
        raw_p = os.path.join(LOC_DIR, 'raw_export', 'american.json')
        tbl_h = {}
        if os.path.exists(raw_p):
            for rr in json.load(open(raw_p, encoding='utf-8')):
                tbl_h[rr['table']] = rr['entry_hash']
        for r in rows:
            vi = r.get('vi') or ''
            if not vi:
                continue
            arch = r.get('archive', 'final')
            eh = r.get('entry_hash') or tbl_h.get(r['table'], '')
            if not eh:
                continue
            uid = (arch, eh, int(r.get('t', 0)), int(r.get('i', -1)))
            if uid in seen:
                continue
            seen.add(uid)
            rr = dict(r, archive=arch, entry_hash=eh, t=int(r.get('t', 0)))
            by_arch[arch].append(rr)

    return by_arch


def patch_font(eb, outer, outer_path, gfx, report):
    fent = next(e for e in outer.entries if e.name_hash == FONTLIB_HASH)
    with open(outer_path, 'rb') as f:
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
    assert not io_block_violations(fa), 'fontlib breaks the 256 KiB rule'
    toc = fa.reencrypt_toc()
    new[0x40:0x40 + len(toc)] = toc
    assert bytes(new[fa.s1:fa.s0]) == data[fa.s1:fa.s0], 'fontlib Dense corrupted!'
    report.append(f'font: gfxfontlib_efigs {old_size:,} -> {len(gfx):,} bytes @ {off:#x} (align={off & -off:#x})')
    return fent, bytes(new), x.index


def validate_and_repack_archive(eb, arch_id, rows, out_dir=None, font_path=None, glyphs=None):
    rel_outer, inner_name = ARCHIVE_SPEC[arch_id]
    outer_path = os.path.join(BASE_FULL, rel_outer)
    th = C.name_hash(inner_name)
    th2 = C.name_hash(inner_name.rsplit('.', 1)[0])

    with open(outer_path, 'rb') as f:
        outer = R.Archive(eb, f.read(0x400000))
        ent = next(e for e in outer.entries if e.name_hash in (th, th2))
        f.seek(ent.offset)
        data = f.read(ent.size)
    a = R.Archive(eb, data)
    by_hash = {e.name_hash: e for e in a.entries}

    todo = collections.defaultdict(list)
    for r in rows:
        todo[int(r['entry_hash'], 16)].append(r)

    errors = []
    warns = []
    nested = bytearray(data)
    pend = len(data) - a.trailer
    swap_raw, dense_pt, dense_upd = {}, None, {}
    if SWAP_LANG and arch_id == 'final':
        import struct as _st
        sh = (C.name_hash(f'data/lang/{SWAP_LANG}_final.rpf'), C.name_hash(f'data/lang/{SWAP_LANG}_final'))
        with open(outer_path, 'rb') as f:
            sent = next(x for x in outer.entries if x.name_hash in sh)
            f.seek(sent.offset)
            sdata = f.read(sent.size)
        sa = R.Archive(eb, sdata)
        s_dense = R.cbc_decrypt(eb.dec, eb.key(sa.content_kid), sa.content_iv, sdata[sa.s1:sa.s0])
        sn = len(sa.entries)
        s_base = len(s_dense) - 8 * sn
        s_row = [_st.unpack_from('<HH', s_dense, 4 * i)[1] for i in range(sn)]
        s_hash = {sa.entries[i].name_hash: (sa.entries[i], s_dense[s_base + 8 * s_row[i]:s_base + 8 * s_row[i] + 8]) for i in range(sn)}
        dense_pt = bytearray(R.cbc_decrypt(eb.dec, eb.key(a.content_kid), a.content_iv, data[a.s1:a.s0]))
        e_base = len(dense_pt) - 8 * len(a.entries)
        e_row = [_st.unpack_from('<HH', dense_pt, 4 * i)[1] for i in range(len(a.entries))]
    appended = bytearray()
    report = [f'=== Archive {arch_id} ({rel_outer} -> {inner_name}) ===']
    changed_entries = set()
    applied_rows = 0
    seg_stats = [0, 0]              # grown tables, of which virt is a 64 KiB multiple
    nat_skipped = []

    for h, rs in todo.items():
        if h not in by_hash:
            errors.append(f'{arch_id}: entry_hash {h:016x} not found in archive')
            continue
        e = by_hash[h]
        if KEEP_OTHERS and e.index not in VI_ENTRIES.get(arch_id, ()):
            continue
        raw = data[e.offset:e.offset + e.ondisk]
        tables = ldbmt.parse(raw)
        news = [list(t.strings) for t in tables]
        tname = rs[0].get('table', f'0x{h:016x}')

        for r in rs:
            t_idx = int(r.get('t', 0))
            if r.get('key'):
                inv = {v: k for k, v in tables[t_idx].keys.items()}
                kh = int(r['key'], 16)
                if kh not in inv:
                    errors.append(f'{arch_id}:{tname}: key {r["key"]} not found')
                    continue
                i = inv[kh]
            else:
                i = int(r['i'])
            en = tables[t_idx].strings[i]
            vi = r['vi']
            he, sw = TG.validate_translation_line(en, vi, glyphs=glyphs)
            for m in he:
                errors.append(f'{arch_id}:{tname}:{r.get("key") or i}: {m}')
            for m in sw:
                warns.append(f'{arch_id}:{tname}:{r.get("key") or i}: {m}')
            if not he:
                news[t_idx][i] = vi
                applied_rows += 1

        try:
            if SWAP_LANG and arch_id == 'final':
                se, sh8 = s_hash[e.name_hash]
                new_raw = sdata[se.offset:se.offset + se.ondisk]
                news = [t.strings for t in ldbmt.parse(new_raw)]
                grew = True
                dense_upd[e.index] = sh8
            elif NATURAL:
                try:
                    new_raw = ldbmt.rebuild_natural(raw, tables, news)
                except NotImplementedError as ex:
                    nat_skipped.append((e.index, str(ex)))
                    continue
                grew = len(new_raw) != len(raw)
            elif LAYOUT_ONLY or (VI_ENTRIES is not None and e.index not in VI_ENTRIES.get(arch_id, ())):
                # diagnostics: Vietnamese layout/sizes, English text
                sizes = ldbmt.chunk_sizes(news, tables)
                news = [list(t.strings) for t in tables]
                new_raw, grew = ldbmt.rebuild(raw, tables, news, allow_grow=True, min_chunk_sizes=sizes)
            else:
                new_raw, grew = ldbmt.rebuild(raw, tables, news, allow_grow=True)
        except OverflowError as ex:
            errors.append(f'E5 OVERFLOW {arch_id}:{tname} (entry {e.index}): {ex}')
            continue

        if [t.strings for t in ldbmt.parse(new_raw)] != news:
            errors.append(f'{arch_id}:{tname}: rebuilt #ldbmt read-back mismatch')
            continue
        if any(not refs_ok(t.refs) for t in ldbmt.parse(new_raw)):
            errors.append(f'E9 SHARED_REFS {arch_id}:{tname} (entry {e.index}): string offsets not unique/ascending')
            continue
        # natural layout: rebuild_natural checks every object (and group-B descriptor) against the split itself;
        # objects() lumps root..end into one 'tail' that legitimately spans both segments in Rockstar's layout
        bad = [] if (SWAP_LANG or NATURAL) else ldbmt.straddles(new_raw)
        if bad:
            errors.append(f'E7 SEGMENT {arch_id}:{tname} (entry {e.index}): objects cross loader split '
                          f'{ldbmt.split_point(len(new_raw) - ldbmt.PRE):#x}: {bad}')
            continue
        if grew:
            seg_stats[0] += 1
            seg_stats[1] += (len(new_raw) - ldbmt.PRE) & (ldbmt.SEG_GRAN - 1) == 0

        if RELOCATE_ONLY:
            # diagnostics: tables that would grow are moved byte-identical (original size), others untouched
            new_raw = raw
        if out_dir:
            if grew:
                new_raw = new_raw + bytes(align(len(new_raw)) - len(new_raw))
                al = min(e.offset & -e.offset, 0x40000) if e.offset else 16
                off = place(pend + len(appended), len(new_raw), al)
                appended += bytes(off - (pend + len(appended)))
                appended += new_raw
                a.set_res(e, off, len(new_raw), len(new_raw) - ldbmt.PRE)
            else:
                assert len(new_raw) == e.ondisk
                nested[e.offset:e.offset + e.ondisk] = new_raw
            changed_entries.add(e.index)

    report.append(f'validated {applied_rows:,} strings across {len(todo):,} tables: {len(errors)} errors, {len(warns)} warnings')
    if NATURAL:
        report.append(f'natural layout: {len(todo) - len(nat_skipped):,} tables rebuilt, {len(nat_skipped):,} left in English (layout case not verified against Rockstar data): {[i for i, _ in nat_skipped][:80]}')
    report.append(f'grown tables: {seg_stats[0]:,} (virt padded to 64 KiB: {seg_stats[1]:,}), loader segment split OK')
    if errors or not out_dir:
        return errors, warns, report

    toc_changed = bool(appended)
    bad_io = io_block_violations(a)
    if bad_io:
        errors.append(f'E8 IO_BLOCK {arch_id}: {len(bad_io)} entries break the 256 KiB rule: {bad_io[:20]}')
        return errors, warns, report
    if toc_changed:
        nested = nested[:pend] + appended + nested[pend:]
        toc = a.reencrypt_toc()
        nested[0x40:0x40 + len(toc)] = toc
        if dense_upd:
            for ei, h8 in dense_upd.items():
                dense_pt[e_base + 8 * e_row[ei]:e_base + 8 * e_row[ei] + 8] = h8
            nested[a.s1:a.s0] = R.cbc_encrypt(R.inverse_for(eb), eb.key(a.content_kid), a.content_iv, bytes(dense_pt))
            report.append(f'DENSE: {len(dense_upd)} content hashes replaced with {SWAP_LANG} hashes')
        else:
            assert bytes(nested[a.s1:a.s0]) == data[a.s1:a.s0], f'{arch_id} nested Dense corrupted!'
    nested = bytes(nested)

    replace = {}
    if toc_changed:
        replace[ent.index] = nested
    if arch_id == 'final' and font_path:
        fent, fnested, _ = patch_font(eb, outer, outer_path, open(font_path, 'rb').read(), report)
        replace[fent.index] = fnested

    out_path = os.path.join(out_dir, rel_outer)
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    src_size = os.path.getsize(outer_path)
    with open(outer_path, 'rb') as src, open(out_path, 'wb') as dst:
        if not replace:
            shutil.copyfileobj(src, dst, 64 << 20)
            dst.seek(ent.offset)
            dst.write(nested)
        else:
            o_pend = src_size - outer.trailer
            rem = o_pend
            while rem:
                buf = src.read(min(64 << 20, rem))
                dst.write(buf)
                rem -= len(buf)
            pos = o_pend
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
            dst.write(src.read())
            toc = outer.reencrypt_toc()
            dst.seek(0x40)
            dst.write(toc)

    # Strict read-back check of outer Dense [s1..s0) + nested archive open
    with open(outer_path, 'rb') as f1, open(out_path, 'rb') as f2:
        h1, h2 = f1.read(0x400000), f2.read(0x400000)
        o1, o2 = R.Archive(eb, h1), R.Archive(eb, h2)
        assert h1[o1.s1:o1.s0] == h2[o2.s1:o2.s0], f'{rel_outer} outer Dense corrupted!'
        e2 = o2.entries[ent.index]
        f2.seek(e2.offset)
        a2 = R.Archive(eb, f2.read(e2.size))
        assert len(a2.entries) == len(a.entries)

    sha = hashlib.sha256()
    with open(out_path, 'rb') as f:
        for b in iter(lambda: f.read(64 << 20), b''):
            sha.update(b)
    report.append(f'repacked {out_path} ({os.path.getsize(out_path):,} bytes, sha256={sha.hexdigest()[:16]}...) Dense=OK')
    return errors, warns, report


def main():
    ap = argparse.ArgumentParser(description='Merge, validate, and repack GTA VI Vietnamese translations across all 3 archives')
    ap.add_argument('--validate-only', action='store_true')
    ap.add_argument('--out', default='', help='Output directory for repacked RPF9 archives')
    ap.add_argument('--font', default=os.path.join(C.WS, '04_fonts', 'patched', 'gfxfontlib_efigs'))
    ap.add_argument('--extra-json', default='', help='Optional extra translation JSON (e.g. poc_strings.json)')
    ap.add_argument('--layout-only', action='store_true',
                    help='Diagnostics: build the exact Vietnamese layout/sizes but keep the English text')
    ap.add_argument('--vi-entries', default='',
                    help='Diagnostics: JSON {arch: [entry index,...]}; only these tables get Vietnamese text, '
                         'all other tables keep English text in the Vietnamese layout')
    ap.add_argument('--swap-lang', default='', help='Diagnostics: listed tables (--vi-entries) become the original bytes + Dense hash of this language (e.g. russian)')
    ap.add_argument('--natural', action='store_true',
                    help='Rebuild every table with the Rockstar layout (ldbmt.rebuild_natural); tables that would reach 64 KiB stay English')
    ap.add_argument('--keep-others', action='store_true',
                    help='Diagnostics: with --vi-entries, every table not listed is left untouched (original layout)')
    ap.add_argument('--relocate-only', action='store_true',
                    help='Diagnostics: move every table that would grow, byte-identical, with the same placement rules')
    ap.add_argument('--archives', default='final,story000,minigame000',
                    help='Comma list of archives to repack (others are skipped)')
    args = ap.parse_args()
    global LAYOUT_ONLY
    LAYOUT_ONLY = args.layout_only
    global SWAP_LANG
    SWAP_LANG = args.swap_lang
    global NATURAL
    NATURAL = args.natural
    global KEEP_OTHERS
    KEEP_OTHERS = args.keep_others
    global RELOCATE_ONLY
    RELOCATE_ONLY = args.relocate_only
    global VI_ENTRIES
    if args.vi_entries:
        VI_ENTRIES = {k: set(v) for k, v in json.load(open(args.vi_entries, encoding='utf-8')).items()}
    wanted = set(args.archives.split(','))

    res = TG.load_resources()
    by_arch = collect_translations(args.extra_json or None)
    os.makedirs(MERGED_DIR, exist_ok=True)
    for arch_id, rows in by_arch.items():
        mp = os.path.join(MERGED_DIR, f'{arch_id}_vi.json')
        json.dump(rows, open(mp, 'w', encoding='utf-8'), ensure_ascii=False)
        print(f'Merged {arch_id:12s}: {len(rows):7,} translated rows -> {mp}')

    if not by_arch:
        print('No translated batches found yet under 03_localization/translated/batches/.')
        return 0

    eb = R.Eboot(C.EBOOT_ELF)
    all_errs = []
    out_dir = None if args.validate_only else (args.out or os.path.join(C.WS, '05_repacked_rpf', 'merged_vi'))
    for arch_id in ('final', 'story000', 'minigame000'):
        if arch_id not in wanted:
            continue
        rows = by_arch.get(arch_id, [])
        if not rows and not (arch_id == 'final' and out_dir and args.font):
            continue
        errs, warns, rep = validate_and_repack_archive(
            eb, arch_id, rows, out_dir=out_dir, font_path=args.font if arch_id == 'final' else None, glyphs=res['glyphs']
        )
        print('\n'.join(rep))
        for e in errs[:30]:
            print('  ERR:', e)
        if len(errs) > 30:
            print(f'  ... ({len(errs) - 30} more errors)')
        all_errs.extend(errs)

    return 1 if all_errs else 0


if __name__ == '__main__':
    sys.exit(main())
