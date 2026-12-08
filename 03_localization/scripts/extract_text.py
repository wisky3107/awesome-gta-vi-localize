"""Export every English string of GTA VI (PS5 01.002.001) to raw_export/american.json.

usage: python -I extract_text.py
Output rows: {table, entry_hash, t (table no. inside the resource), i (string index), key (label hash),
              en (English text), vi ("" to fill)}
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gta6common as C  # noqa: E402
import ldbmt

sys.stdout.reconfigure(encoding='utf-8')


def main():
    eb, outer, ent, data, a = C.open_american()
    print(f'american_final.rpf: outer entry #{ent.index} @ {ent.offset:#x}, {ent.size:,} bytes, {a.entry_count} entries')
    names = C.load_names([e.name_hash for e in a.entries if e.name_hash])
    rows, files, problems = [], 0, []
    for e in a.entries:
        if e.restype != C.RES_LDBMT:
            continue
        raw = data[e.offset:e.offset + e.ondisk]
        try:
            tables = ldbmt.parse(raw)
        except Exception as ex:  # noqa: BLE001
            problems.append(f'{e.index}: {ex}')
            continue
        if not tables:
            problems.append(f'{e.index} {names.get(e.name_hash, hex(e.name_hash))}: no string table found')
            continue
        files += 1
        tname = names.get(e.name_hash, f'0x{e.name_hash:016x}')
        for ti, t in enumerate(tables):
            for i, s in enumerate(t.strings):
                rows.append(dict(table=tname, entry_hash=f'{e.name_hash:016x}', t=ti, i=i,
                                 key=f'{t.keys[i]:08x}' if i in t.keys else '', en=s, vi=''))
    out = os.path.join(C.WS, '03_localization', 'raw_export', 'american.json')
    with open(out, 'w', encoding='utf-8') as f:
        json.dump(rows, f, ensure_ascii=False, indent=0)
    keyed = sum(1 for r in rows if r['key'])
    print(f'{files} tables, {len(rows):,} strings ({keyed:,} with label hash), '
          f'{sum(len(r["en"]) for r in rows):,} characters -> {out}')
    for p in problems:
        print('problem:', p)


if __name__ == '__main__':
    main()
