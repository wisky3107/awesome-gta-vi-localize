"""Extract ALL English #ldbmt strings across all 3 GTA VI PS5 language archives:
  1. data_concat.rpf                           -> data/lang/american_final.rpf
  2. pack/story000/story000_concat.rpf         -> data/lang/american_story000.rpf
  3. pack/shared_minigame000/shared_minigame000_concat.rpf -> data/lang/american_minigame000.rpf

Links Rockstar's PSIN conversation scripts (audio/conversations_*.rpf) onto every dialogue row:
  conv_file, conv_id, turn, speaker, listener, text_label

Classifies every table & row into translation priority tiers P1..P6:
  P1_UI_MENU        : settings, global, idb_* (items/shops/weapons/vehicles/clothing), minigame UI
  P2_MAIN_STORY     : main story objectives & spoken dialogues (int_, com_, bil_, ban_, air_, mny_, rob_, ant_, ho_, coa_, con_, mtl_, fro_, flow_)
  P3_SIDE_MISSIONS  : side quests, strangers, random encounters (csc_, css_, ie_, rc_, cti_, vr_, vrc_, bwr_, aft_, disco*, secre*, puzz*, ac_*)
  P4_SOCIAL_MEDIA   : snapmatic, clb_*, tv*, radio/trackid, ag_* arcade/phone
  P5_PED_AMBIENT    : named & hashed ambient NPC voice banks (0748_*, 0x... ped barks)
  P6_SKIP_NONTEXT   : empty strings, pure numbers/codes/tags, leaderboard initials (auto-skip)

Outputs:
  03_localization/raw_export/corpus_full.jsonl   (one JSON object per row — fast streaming, low RAM)
  03_localization/raw_export/corpus_summary.json (tier/archive/table statistics)
"""
import collections
import gzip
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import convlist  # noqa: E402
import gta6common as C  # noqa: E402
import ldbmt  # noqa: E402

R = C.R
sys.stdout.reconfigure(encoding='utf-8')
BASE_FULL = convlist.BASE_FULL

LANG_ARCHIVES = [
    ('final', 'data_concat.rpf', 'data/lang/american_final.rpf'),
    ('story000', r'pack\story000\story000_concat.rpf', 'data/lang/american_story000.rpf'),
    ('minigame000', r'pack\shared_minigame000\shared_minigame000_concat.rpf', 'data/lang/american_minigame000.rpf'),
]

MAIN_STORY_PREFIXES = (
    'int_', 'com_', 'bil_', 'ban_', 'air_', 'mny_', 'rob_', 'ant_', 'ho_', 'coa_',
    'con_', 'mtl_', 'fro_', 'flow_', 'end_', 'pro_', 'epi_',
)
SIDE_PREFIXES = (
    'csc_', 'css_', 'ie_', 'rc_', 'cti_', 'vr_', 'vrc_', 'bwr_', 'aft_', 'disco',
    'secre', 'puzz', 'ac_', 'acsr', 'acbbc', 'acbbl', 'acfsh', 'acglf', 'acglg',
    'acgym', 'acpar', 'acpo', 'actc', 'sws_', 'swo_', 'ft_', 'ges_', 'sfh_', 'collemm',
    'cmp_', 'acr', 'ci_', 'prf_',
)
SOCIAL_PREFIXES = (
    'snapmatic', 'clb_', 'tv', 'trackid', 'ag_', 'radio', 'web_', 'net_', 'phone',
)

TAG_RE = re.compile(r'~[^~\n]*~')
PRINTF_RE = re.compile(r'%(?:\d+\$)?[-+#0]*\d*(?:\.\d+)?[sdifuxXc]')
PURE_SKIP_RE = re.compile(r'^[\s\d\W_]*$')
ORDINAL_RE = re.compile(r'^\d+(st|nd|rd|th)$', re.I)


def is_nontext(s, table):
    if not s or not s.strip():
        return True
    stripped = PRINTF_RE.sub('', TAG_RE.sub('', s)).strip()
    if not stripped:
        return True
    if PURE_SKIP_RE.match(stripped):
        return True
    # 3-letter arcade leaderboard initials (e.g. "JAC")
    if table.startswith('ag_leaderboard') and len(stripped) <= 4 and stripped.isupper() and stripped.isalpha():
        return True
    if ORDINAL_RE.match(stripped):
        return False  # e.g. "11th" can be translated to "Hạng 11"
    return False


def classify_table(archive_id, table, has_conv_meta):
    tl = table.lower()
    if tl in ('settings', 'global') or tl.startswith(('idb_', 'ui_', 'menu_', 'hud_', 'pause_')):
        return 'P1_UI_MENU'
    if archive_id == 'minigame000':
        return 'P1_UI_MENU' if not has_conv_meta else 'P3_SIDE_MISSIONS'
    if tl.startswith(MAIN_STORY_PREFIXES):
        return 'P2_MAIN_STORY'
    if tl.startswith(SOCIAL_PREFIXES):
        return 'P4_SOCIAL_MEDIA'
    if tl.startswith(SIDE_PREFIXES):
        return 'P3_SIDE_MISSIONS'
    if re.match(r'^\d{4}_', tl) or tl.startswith('0x'):
        return 'P2_MAIN_STORY' if has_conv_meta else 'P5_PED_AMBIENT'
    if archive_id == 'story000':
        return 'P2_MAIN_STORY' if has_conv_meta else 'P3_SIDE_MISSIONS'
    return 'P3_SIDE_MISSIONS' if has_conv_meta else 'P5_PED_AMBIENT'


def load_name_map_once(all_hashes):
    want = set(all_hashes)
    out = {}
    if not os.path.exists(C.NAMES_GZ):
        return out
    with gzip.open(C.NAMES_GZ, 'rt', encoding='utf-8', errors='replace') as f:
        for line in f:
            p = line.split('\t', 1)[0].strip()
            if not p or p.startswith('#'):
                continue
            noext = p.rsplit('.', 1)[0] if '.' in p.rsplit('/', 1)[-1] else None
            for cand in (p, noext):
                if cand:
                    h = C.name_hash(cand)
                    if h in want and h not in out:
                        out[h] = p
    return out


def main():
    eb = R.Eboot(C.EBOOT_ELF)

    # 1. Load all conversations first -> index by key_hash (32-bit joaat of text_label)
    print('[1/4] Parsing PSIN conversation scripts (speaker/listener/turn order)...')
    convs = convlist.load_all_conversations(eb)
    all_spk_hashes = set()
    for _, cv in convs:
        for sh, _ in cv['participants'].values():
            all_spk_hashes.add(sh)
    spk_names = convlist.build_speaker_dictionary(all_spk_hashes)

    # Map key_hash -> list of metadata hits (use conv_file stem to disambiguate when same key appears in 2 tables)
    key_meta = collections.defaultdict(list)
    for conv_idx, (cname, cv) in enumerate(convs):
        stem = cname.split('.')[0].replace('_convlist', '').lower()
        for trn in cv['turns']:
            sh = trn['speaker_hash']
            lh = trn['listener_hash']
            spk = spk_names.get(sh, f'NPC_{sh:08X}') if sh is not None else 'UNKNOWN'
            lst = spk_names.get(lh, f'NPC_{lh:08X}') if lh is not None else 'NONE'
            for aud_lbl, txt_lbl, kh in trn['labels']:
                key_meta[kh].append((stem, cname, f'{conv_idx:05d}_{cv["conv_hash"]:08x}',
                                     trn['turn'], spk, lst, txt_lbl))
    print(f'  Indexed {len(convs):,} conversations, {len(key_meta):,} unique dialogue label hashes, '
          f'{len(spk_names)}/{len(all_spk_hashes)} resolved speaker names.')

    # 2. Open all 3 language archives and gather all entry hashes to resolve names in ONE gzip pass
    print('[2/4] Reading RPF9 language archives...')
    loaded = []
    all_entry_hashes = set()
    for arch_id, rel_outer, inner_name in LANG_ARCHIVES:
        outer_path = os.path.join(BASE_FULL, rel_outer)
        th = C.name_hash(inner_name)
        th2 = C.name_hash(inner_name.rsplit('.', 1)[0])
        with open(outer_path, 'rb') as f:
            outer = R.Archive(eb, f.read(0x400000))
            ent = next(e for e in outer.entries if e.name_hash in (th, th2))
            f.seek(ent.offset)
            raw = f.read(ent.size)
        a = R.Archive(eb, raw)
        for e in a.entries:
            if e.name_hash:
                all_entry_hashes.add(e.name_hash)
        loaded.append((arch_id, rel_outer, inner_name, ent.index, raw, a))
        print(f'  {arch_id:12s}: {inner_name} ({len(raw):,} bytes, {len(a.entries)} entries)')

    print('[3/4] Resolving table names from ViceViewerVI names.txt.gz...')
    names = load_name_map_once(all_entry_hashes)

    # 3. Extract all rows, attach conversation metadata, classify tiers
    print('[4/4] Extracting all strings and writing corpus_full.jsonl...')
    out_dir = os.path.join(C.WS, '03_localization', 'raw_export')
    os.makedirs(out_dir, exist_ok=True)
    out_jsonl = os.path.join(out_dir, 'corpus_full.jsonl')
    out_summary = os.path.join(out_dir, 'corpus_summary.json')

    tier_counts = collections.Counter()
    arch_counts = collections.Counter()
    tbl_stats = {}
    matched_conv_rows = 0
    total_rows = 0
    row_id = 0

    with open(out_jsonl, 'w', encoding='utf-8') as outf:
        for arch_id, rel_outer, inner_name, outer_idx, raw, a in loaded:
            for e in a.entries:
                if e.restype != C.RES_LDBMT:
                    continue
                try:
                    tables = ldbmt.parse(raw[e.offset:e.offset + e.ondisk])
                except Exception:
                    continue
                if not tables:
                    continue
                tname = names.get(e.name_hash, f'0x{e.name_hash:016x}')
                tstem = tname.split('.')[0].lower()
                # Check if any key in this table links to a conversation
                table_has_conv = any(
                    (k in key_meta)
                    for t in tables for k in t.keys.values()
                )
                base_tier = classify_table(arch_id, tname, table_has_conv)
                t_rows = 0
                t_conv = 0
                t_skip = 0
                t_speakers = collections.Counter()

                for ti, t in enumerate(tables):
                    for i, s in enumerate(t.strings):
                        kh = t.keys.get(i)
                        meta = None
                        if kh is not None and kh in key_meta:
                            cands = key_meta[kh]
                            # Prefer convlist whose stem matches table stem (e.g., aft_ganbr -> aft_ganbrau)
                            best = next((c for c in cands if c[0] and (tstem.startswith(c[0]) or c[0] in tstem)), cands[0])
                            meta = best
                            matched_conv_rows += 1
                            t_conv += 1
                            t_speakers[meta[4]] += 1

                        skip = is_nontext(s, tname)
                        tier = 'P6_SKIP_NONTEXT' if skip else base_tier
                        rec = dict(
                            id=row_id,
                            archive=arch_id,
                            table=tname,
                            entry_hash=f'{e.name_hash:016x}',
                            t=ti,
                            i=i,
                            key=f'{kh:08x}' if kh is not None else '',
                            tier=tier,
                            en=s,
                        )
                        if meta:
                            rec['conv_file'] = meta[1]
                            rec['conv_id'] = meta[2]
                            rec['turn'] = meta[3]
                            rec['speaker'] = meta[4]
                            rec['listener'] = meta[5]
                            rec['label'] = meta[6]
                        outf.write(json.dumps(rec, ensure_ascii=False) + '\n')
                        row_id += 1
                        total_rows += 1
                        t_rows += 1
                        if skip:
                            t_skip += 1
                        tier_counts[tier] += 1
                        arch_counts[arch_id] += 1

                tbl_stats[f'{arch_id}:{tname}'] = dict(
                    archive=arch_id,
                    table=tname,
                    entry_hash=f'{e.name_hash:016x}',
                    tier=base_tier,
                    rows=t_rows,
                    skip_rows=t_skip,
                    conv_rows=t_conv,
                    chunks=len(tables[0].chunks),
                    top_speakers=t_speakers.most_common(5),
                )

    summary = dict(
        total_rows=total_rows,
        matched_conv_rows=matched_conv_rows,
        total_tables=len(tbl_stats),
        by_archive=dict(arch_counts),
        by_tier=dict(tier_counts),
        tables=tbl_stats,
    )
    with open(out_summary, 'w', encoding='utf-8') as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)

    print(f'\nDONE! {total_rows:,} total strings across {len(tbl_stats):,} tables -> {out_jsonl}')
    print(f'Matched exact speaker/listener/turn metadata on {matched_conv_rows:,} dialogue rows!')
    print('By archive:', dict(arch_counts))
    print('By priority tier:')
    for k in sorted(tier_counts):
        print(f'  {k:20s}: {tier_counts[k]:7,} rows')


if __name__ == '__main__':
    main()
