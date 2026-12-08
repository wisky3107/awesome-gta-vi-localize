"""Check translated rows before import.

usage: python -I validate_text.py <translations.json> [--glyphs <glyph list .txt>]

Errors (import must not run):
  E1 control tags (~...~) differ from the English row (as a multiset; ~n~ is checked separately)
  E2 unbalanced '~'
  E3 printf-style specifiers (%s %d %1$s ...) differ
  E4 English text in the row differs from the game (stale row)
  E5 string table would overflow its chunk capacity
  E6 forbidden characters: BOM, C0 controls other than \n, U+FFFD
Warnings:
  W1 number of ~n~ line breaks differs
  W2 text not in Unicode NFC
  W3 leading/trailing spaces differ
  W4 characters with no glyph in the UI fonts (when --glyphs is given)
  W5 translation is more than 2x the English length (UI overflow risk)
"""
import collections
import json
import os
import re
import sys
import unicodedata

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gta6common as C  # noqa: E402
import ldbmt  # noqa: E402

sys.stdout.reconfigure(encoding='utf-8')

TAG = re.compile(r'~[^~\n]*~')
PRINTF = re.compile(r'%(?:\d+\$)?[-+#0]*\d*(?:\.\d+)?[sdifuxXc]')


def tags(s):
    return [t for t in TAG.findall(s)]


def main(argv):
    rows = json.load(open(argv[0], encoding='utf-8'))
    glyphs = None
    if '--glyphs' in argv:
        glyphs = set(open(argv[argv.index('--glyphs') + 1], encoding='utf-8').read())
    raw = json.load(open(os.path.join(C.WS, '03_localization', 'raw_export', 'american.json'), encoding='utf-8'))
    game = {(r['table'], r['key']): r for r in raw}
    errors, warns = [], []
    by_table = collections.defaultdict(dict)
    for r in rows:
        vi = r.get('vi') or ''
        if not vi:
            continue
        where = f"{r['table']}:{r.get('key') or r.get('i')}"
        g = game.get((r['table'], r.get('key')))
        en = g['en'] if g else r.get('en', '')
        if g is None:
            errors.append(f'E4 {where}: no such row in the game export')
            continue
        if r.get('en') is not None and r['en'] != en:
            errors.append(f'E4 {where}: English differs from the game ({r["en"]!r} vs {en!r})')
        te = collections.Counter(t for t in tags(en) if t != '~n~')
        tv = collections.Counter(t for t in tags(vi) if t != '~n~')
        if te != tv:
            errors.append(f'E1 {where}: tags {sorted((te - tv).elements())} missing, {sorted((tv - te).elements())} extra')
        if vi.count('~') % 2:
            errors.append(f'E2 {where}: odd number of "~"')
        if sorted(PRINTF.findall(en)) != sorted(PRINTF.findall(vi)):
            errors.append(f'E3 {where}: printf specifiers {PRINTF.findall(en)} vs {PRINTF.findall(vi)}')
        bad = [c for c in vi if c in '﻿�' or (ord(c) < 0x20 and c != '\n')]
        if bad:
            errors.append(f'E6 {where}: forbidden characters {[hex(ord(c)) for c in bad]}')
        if en.count('~n~') != vi.count('~n~'):
            warns.append(f'W1 {where}: ~n~ {en.count("~n~")} -> {vi.count("~n~")}')
        if unicodedata.normalize('NFC', vi) != vi:
            warns.append(f'W2 {where}: not NFC')
        if (en[:1] == ' ') != (vi[:1] == ' ') or (en[-1:] == ' ') != (vi[-1:] == ' '):
            warns.append(f'W3 {where}: leading/trailing space differs')
        if glyphs is not None:
            miss = sorted({c for c in TAG.sub('', vi) if c not in glyphs and not c.isspace()})
            if miss:
                warns.append(f'W4 {where}: no glyph for {"".join(miss)}')
        if len(en) >= 4 and len(vi) > 2 * len(en):
            warns.append(f'W5 {where}: {len(en)} -> {len(vi)} characters')
        by_table[r['table']][r['key']] = vi
    # E5: capacity per table, with every untranslated string kept in English
    per_table = collections.defaultdict(list)
    for g in raw:
        per_table[g['table']].append(g)
    chunks_of = chunk_counts(set(by_table))
    for table, tr in by_table.items():
        texts = [tr.get(g['key'], g['en']) for g in per_table[table]]
        try:
            ldbmt.pack(texts, chunks_of.get(table, 1))
        except OverflowError as ex:
            errors.append(f'E5 {table}: {ex}')
    for line in errors + warns:
        print(line)
    print(f'{len(rows)} rows, {sum(len(v) for v in by_table.values())} translated, '
          f'{len(errors)} errors, {len(warns)} warnings')
    return 1 if errors else 0


def chunk_counts(tables):
    """Number of string chunks of each table, read from the game."""
    raw = json.load(open(os.path.join(C.WS, '03_localization', 'raw_export', 'american.json'), encoding='utf-8'))
    hashes = {r['table']: int(r['entry_hash'], 16) for r in raw if r['table'] in tables}
    eb, outer, ent, data, a = C.open_american()
    out = {}
    for e in a.entries:
        for t, h in hashes.items():
            if e.name_hash == h:
                ts = ldbmt.parse(data[e.offset:e.offset + e.ondisk])
                out[t] = len(ts[0].chunks)
    return out


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
