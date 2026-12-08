"""Analyze GTA VI american.json corpus: table classification, tags, dialogue/speaker markers, chunk budgets."""
import collections
import json
import os
import re
import sys

sys.stdout.reconfigure(encoding='utf-8')
WS = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
RAW = os.path.join(WS, '03_localization', 'raw_export', 'american.json')


def main():
    rows = json.load(open(RAW, encoding='utf-8'))
    by_tbl = collections.defaultdict(list)
    for r in rows:
        by_tbl[r['table']].append(r)

    named = [t for t in by_tbl if not t.startswith('0x')]
    hashed = [t for t in by_tbl if t.startswith('0x')]
    print(f'Tables: {len(by_tbl)} total -> {len(named)} named ({sum(len(by_tbl[t]) for t in named):,} rows), '
          f'{len(hashed)} hashed ({sum(len(by_tbl[t]) for t in hashed):,} rows)')

    pref = collections.Counter(t.split('_')[0] if '_' in t else t.split('.')[0] for t in named)
    print('\nNamed table prefixes (top 35):')
    for k, v in pref.most_common(35):
        cnt = sum(len(by_tbl[t]) for t in named if (t.split('_')[0] if '_' in t else t.split('.')[0]) == k)
        print(f'  {k:25s}: {v:4d} tables, {cnt:7,} rows')

    tilde_tags = collections.Counter()
    html_tags = collections.Counter()
    z_rows = 0
    colon_speakers = collections.Counter()
    speaker_tables = 0
    for t, trs in by_tbl.items():
        has_z = any('~z~' in r['en'] for r in trs)
        if has_z:
            speaker_tables += 1
        for r in trs:
            s = r['en']
            if '~z~' in s:
                z_rows += 1
            for m in re.findall(r'~[^~\n]{1,40}~', s):
                tilde_tags[m] += 1
            for m in re.findall(r'<[^>\n]{1,40}>', s):
                html_tags[m] += 1
            m2 = re.match(r"^([A-Z][A-Za-z0-9 .'-]{1,24}):\s", s)
            if m2:
                colon_speakers[m2.group(1)] += 1

    print(f'\nStrings with ~z~: {z_rows:,} across {speaker_tables} tables')
    print('Top 35 ~tags~:', tilde_tags.most_common(35))
    print('Top 25 <tags>:', html_tags.most_common(25))
    print('Top 30 leading Speaker: patterns:', colon_speakers.most_common(30))

    # Inspect named tables list sample (non-csc/idb)
    other_named = sorted(t for t in named if not t.startswith(('csc_', 'idb_', 'amb_', 'rc_')))
    print(f'\nNamed tables outside csc_/idb_/amb_/rc_ ({len(other_named)}):')
    for t in other_named[:60]:
        print(f'  {t:40s} ({len(by_tbl[t]):6,} rows)  ex: {by_tbl[t][0]["en"][:70]!r}')

    print('\nSamples from top 10 hashed tables:')
    for t in sorted(hashed, key=lambda x: -len(by_tbl[x]))[:10]:
        print(f'  [{t}] ({len(by_tbl[t])} rows):')
        for r in by_tbl[t][:5]:
            print(f'    t={r["t"]} i={r["i"]} key={r["key"]} en={r["en"][:110]!r}')


if __name__ == '__main__':
    main()
