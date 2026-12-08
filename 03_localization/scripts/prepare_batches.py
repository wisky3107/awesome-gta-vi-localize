"""Slice corpus_full.jsonl into weak-AI-proof, context-rich translation batches under
03_localization/pipeline/batches/<tier>/.

Key features for weak/small AI models:
  - Conversations are kept intact in exact chronological turn order (from PSIN convlist).
  - Each batch receives ONLY the characters, pairwise Vietnamese pronoun rules, and glossary
    terms that actually appear in that batch (keeps context short and laser-focused).
  - Every ~tag~ and %printf specifier is wrapped with TAG_GUARD ([T0], [T1]...) so weak models
    cannot corrupt complex Rockstar tags like ~INPUTGROUP_MOVE|PromptId=CTX_CONTROL,Gutter~.
  - Auto-skips P6_SKIP_NONTEXT rows.

usage:
  python -I prepare_batches.py [--tiers P1_UI_MENU,P2_MAIN_STORY,...] [--batch-size-ui 35] [--batch-size-dlg 25]
"""
import collections
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import tag_guard as TG  # noqa: E402

sys.stdout.reconfigure(encoding='utf-8')
LOC_DIR = TG.LOC_DIR
RAW_JSONL = os.path.join(LOC_DIR, 'raw_export', 'corpus_full.jsonl')
BATCH_ROOT = os.path.join(LOC_DIR, 'pipeline', 'batches')

ALL_TIERS = ['P1_UI_MENU', 'P2_MAIN_STORY', 'P3_SIDE_MISSIONS', 'P4_SOCIAL_MEDIA', 'P5_PED_AMBIENT']


def build_system_prompt(tier, present_chars, active_pairs, matched_glossary):
    is_ui = tier == 'P1_UI_MENU'
    lines = [
        'Bạn là biên dịch viên game chuyên nghiệp đang Việt hoá GTA VI (PS5).',
        'NHIỆM VỤ: Dịch từng dòng trong JSON đầu vào từ tiếng Anh sang tiếng Việt tự nhiên như người thật nói/chơi game.',
        '',
        'QUY TẮC BẮT BUỘC (VI PHẠM SẼ BỊ TỪ CHỐI):',
        '1. Trả về DUY NHẤT một JSON object hợp lệ dạng {"0": "bản dịch dòng 0", "1": "bản dịch dòng 1", ...}. KHÔNG giải thích, KHÔNG markdown, KHÔNG lời mở đầu/kết thúc.',
        '2. GIỮ NGUYÊN CHÍNH XÁC 100% mọi mã bảo vệ dạng [T0], [T1], [T2]... đúng nguyên ký tự, đúng số lượng, đặt đúng vị trí ngữ nghĩa trong câu tiếng Việt.',
        '3. CHỐNG VĂN AI (Humanizer):',
        '   - KHÔNG dùng dấu gạch ngang dài "—" hay "–" (thay bằng phẩy, chấm, hoặc "...").',
        '   - KHÔNG dùng văn sáo dịch máy: "tiến hành...", "thực hiện việc...", "một cách nhanh chóng/dễ dàng", "không chỉ... mà còn...", "Bạn có ổn không?", lặp máy móc "Chết tiệt!" cho mọi câu chửi.',
        '   - Câu chữ phải gọn, tự nhiên, đúng cảm xúc đời thường của người Việt.',
    ]
    if is_ui:
        lines.append('4. ĐÂY LÀ GIAO DIỆN / MENU / MỤC TIÊU (UI): dịch thật NGẮN GỌN, DỨT KHOÁT, dễ đọc nhanh trên màn hình TV, không dài dòng.')
    else:
        lines.append('4. ĐÂY LÀ HỘI THOẠI / THẾ GIỚI NGẦM LEONIDA - VICE CITY: giữ đúng độ gắt, mỉa mai, đời thường, slang đường phố; BẮT BUỘC xưng hô đúng cặp [Người nói -> Người nghe] ghi ở từng dòng.')

    if present_chars:
        lines.append('')
        lines.append('NHÂN VẬT TRONG ĐOẠN NÀY (dịch đúng tính cách & giọng điệu):')
        lines.extend(present_chars)

    if active_pairs:
        lines.append('')
        lines.append('QUY TẮC XƯNG HÔ BẮT BUỘC:')
        lines.extend(active_pairs)
    elif not is_ui:
        lines.append('')
        lines.append('QUY TẮC XƯNG HÔ MẶC ĐỊNH: Độc thoại (nghe=NONE) dùng "mình/tao" hoặc lược chủ ngữ; bắn nhau/chửi nhau dùng "tao/mày"; nói chuyện bình thường với người lạ dùng "tôi/anh-chị-ông-cô".')

    if matched_glossary:
        lines.append('')
        lines.append('BẢNG THUẬT NGỮ BẮT BUỘC (giữ nguyên tên riêng / dịch thống nhất):')
        for g in matched_glossary[:40]:
            if g['rule'] == 'keep':
                lines.append(f'- "{g["term_en"]}" -> GIỮ NGUYÊN "{g["term_vi"]}"')
            else:
                lines.append(f'- "{g["term_en"]}" -> "{g["term_vi"]}"')

    return '\n'.join(lines)


def build_user_prompt(items, context_before=None):
    lines = []
    if context_before:
        lines.append('NGỮ CẢNH CÁC CÂU TRƯỚC ĐÓ (CHỈ ĐỂ ĐỌC HIỂU MẠCH THOẠI, KHÔNG DỊCH LẠI):')
        for c in context_before:
            lines.append(f'  [{c.get("speaker", "?")} -> {c.get("listener", "?")}] {c["en_guarded"]}')
        lines.append('')
    lines.append('DỊCH CÁC DÒNG SAU VÀ TRẢ VỀ JSON OBJECT {"0": "...", "1": "...", ...}:')
    payload = {}
    for idx, it in enumerate(items):
        meta_bits = []
        if it.get('speaker'):
            meta_bits.append(f'{it["speaker"]} -> {it.get("listener", "NONE")}')
        if it.get('table') in ('settings', 'global'):
            meta_bits.append(f'UI:{it["table"]}')
        prefix = f'({" | ".join(meta_bits)}) ' if meta_bits else ''
        payload[str(idx)] = prefix + it['en_guarded']
    lines.append(json.dumps(payload, ensure_ascii=False, indent=1))
    lines.append('')
    lines.append('CHÚ Ý: KHÔNG chép phần ngoặc "(SPEAKER -> LISTENER) " hay "(UI:...) " vào bản dịch! Chỉ dịch nội dung lời thoại/nhãn đứng sau nó.')
    return '\n'.join(lines)


def make_batch_obj(tier, batch_idx, group_name, rows, res, context_before=None):
    items = []
    en_texts = []
    for r in rows:
        guarded, tags = TG.protect_tags(r['en'])
        item = dict(
            id=r['id'],
            archive=r['archive'],
            table=r['table'],
            entry_hash=r['entry_hash'],
            t=r['t'],
            i=r['i'],
            key=r['key'],
            en=r['en'],
            en_guarded=guarded,
            tags=tags,
        )
        if 'speaker' in r:
            item['speaker'] = r['speaker']
            item['listener'] = r['listener']
            item['conv_id'] = r['conv_id']
            item['turn'] = r['turn']
        items.append(item)
        en_texts.append(r['en'])

    ctx_items = None
    if context_before:
        ctx_items = []
        for c in context_before:
            g, _ = TG.protect_tags(c['en'])
            ctx_items.append(dict(speaker=c.get('speaker', '?'), listener=c.get('listener', '?'), en_guarded=g))

    present_chars, active_pairs = TG.build_batch_persona_context(rows, res)
    matched_glossary = TG.match_batch_glossary(en_texts, res['glossary'])
    sys_prompt = build_system_prompt(tier, present_chars, active_pairs, matched_glossary)
    usr_prompt = build_user_prompt(items, ctx_items)

    return dict(
        batch_id=f'{tier}_{batch_idx:05d}',
        tier=tier,
        group=group_name,
        row_count=len(items),
        glossary=[dict(term_en=g['term_en'], term_vi=g['term_vi'], rule=g['rule']) for g in matched_glossary],
        system_prompt=sys_prompt,
        user_prompt=usr_prompt,
        items=items,
    )


def main(argv):
    tiers = ALL_TIERS
    if '--tiers' in argv:
        tiers = [t.strip() for t in argv[argv.index('--tiers') + 1].split(',') if t.strip()]
    bs_ui = int(argv[argv.index('--batch-size-ui') + 1]) if '--batch-size-ui' in argv else 35
    bs_dlg = int(argv[argv.index('--batch-size-dlg') + 1]) if '--batch-size-dlg' in argv else 24

    want_tiers = set(tiers)
    res = TG.load_resources()

    # Load rows grouped by tier -> (conv_id or table)
    print(f'Reading {RAW_JSONL} for tiers: {", ".join(tiers)} ...')
    tier_convs = collections.defaultdict(lambda: collections.defaultdict(list))
    tier_tables = collections.defaultdict(lambda: collections.defaultdict(list))
    total_loaded = 0

    with open(RAW_JSONL, encoding='utf-8') as f:
        for line in f:
            r = json.loads(line)
            tr = r['tier']
            if tr not in want_tiers:
                continue
            total_loaded += 1
            if r.get('conv_id'):
                tier_convs[tr][(r['table'], r['conv_id'])].append(r)
            else:
                tier_tables[tr][(r['archive'], r['table'])].append(r)

    print(f'Loaded {total_loaded:,} translatable rows. Building batches...')
    overall = {}
    for tr in tiers:
        tdir = os.path.join(BATCH_ROOT, tr)
        os.makedirs(tdir, exist_ok=True)
        b_idx = 0
        manifest_batches = []
        tr_rows = 0

        # 1. Conversation-backed rows first (grouped by table, packing small convs up to bs_dlg, never cutting mid-conv unless > bs_dlg)
        by_table_convs = collections.defaultdict(list)
        for (tbl, cid), rs in sorted(tier_convs[tr].items()):
            rs.sort(key=lambda x: (x.get('turn', 0), x['i']))
            by_table_convs[tbl].append((cid, rs))

        for tbl, clist in sorted(by_table_convs.items()):
            buf = []
            for cid, rs in clist:
                if len(rs) > bs_dlg:
                    # Flush current buffer first
                    if buf:
                        bobj = make_batch_obj(tr, b_idx, f'conv:{tbl}', buf, res)
                        bp = os.path.join(tdir, f'{bobj["batch_id"]}.json')
                        json.dump(bobj, open(bp, 'w', encoding='utf-8'), ensure_ascii=False)
                        manifest_batches.append(dict(batch_id=bobj['batch_id'], group=bobj['group'], rows=bobj['row_count']))
                        tr_rows += bobj['row_count']
                        b_idx += 1
                        buf = []
                    # Split long conversation cleanly with 2-turn read-only overlap context
                    for s in range(0, len(rs), bs_dlg):
                        chunk = rs[s:s + bs_dlg]
                        ctx = rs[max(0, s - 2):s] if s > 0 else None
                        bobj = make_batch_obj(tr, b_idx, f'conv:{tbl}:{cid}', chunk, res, context_before=ctx)
                        bp = os.path.join(tdir, f'{bobj["batch_id"]}.json')
                        json.dump(bobj, open(bp, 'w', encoding='utf-8'), ensure_ascii=False)
                        manifest_batches.append(dict(batch_id=bobj['batch_id'], group=bobj['group'], rows=bobj['row_count']))
                        tr_rows += bobj['row_count']
                        b_idx += 1
                else:
                    if buf and len(buf) + len(rs) > bs_dlg:
                        bobj = make_batch_obj(tr, b_idx, f'conv:{tbl}', buf, res)
                        bp = os.path.join(tdir, f'{bobj["batch_id"]}.json')
                        json.dump(bobj, open(bp, 'w', encoding='utf-8'), ensure_ascii=False)
                        manifest_batches.append(dict(batch_id=bobj['batch_id'], group=bobj['group'], rows=bobj['row_count']))
                        tr_rows += bobj['row_count']
                        b_idx += 1
                        buf = []
                    buf.extend(rs)
            if buf:
                bobj = make_batch_obj(tr, b_idx, f'conv:{tbl}', buf, res)
                bp = os.path.join(tdir, f'{bobj["batch_id"]}.json')
                json.dump(bobj, open(bp, 'w', encoding='utf-8'), ensure_ascii=False)
                manifest_batches.append(dict(batch_id=bobj['batch_id'], group=bobj['group'], rows=bobj['row_count']))
                tr_rows += bobj['row_count']
                b_idx += 1

        # 2. Non-conversation rows (UI, objectives, items, ped banks)
        step = bs_ui if tr in ('P1_UI_MENU', 'P4_SOCIAL_MEDIA') else bs_dlg
        # Prioritize 'settings' first in P1_UI_MENU!
        tbl_keys = sorted(
            tier_tables[tr].keys(),
            key=lambda k: (0 if k[1] == 'settings' else 1 if k[1] == 'global' else 2, k[0], k[1]),
        )
        for arch, tbl in tbl_keys:
            rs = tier_tables[tr][(arch, tbl)]
            for s in range(0, len(rs), step):
                chunk = rs[s:s + step]
                bobj = make_batch_obj(tr, b_idx, f'{arch}:{tbl}', chunk, res)
                bp = os.path.join(tdir, f'{bobj["batch_id"]}.json')
                json.dump(bobj, open(bp, 'w', encoding='utf-8'), ensure_ascii=False)
                manifest_batches.append(dict(batch_id=bobj['batch_id'], group=bobj['group'], rows=bobj['row_count']))
                tr_rows += bobj['row_count']
                b_idx += 1

        manifest = dict(tier=tr, batches=len(manifest_batches), total_rows=tr_rows, items=manifest_batches)
        json.dump(manifest, open(os.path.join(tdir, 'manifest.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
        overall[tr] = dict(batches=len(manifest_batches), rows=tr_rows)
        print(f'  {tr:20s}: {len(manifest_batches):5,} batches, {tr_rows:7,} rows -> {tdir}')

    json.dump(overall, open(os.path.join(BATCH_ROOT, 'index.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=2)
    print(f'All done! Index written -> {os.path.join(BATCH_ROOT, "index.json")}')


if __name__ == '__main__':
    main(sys.argv[1:])
