"""Compact the longest translated Vietnamese lines in a single #ldbmt table (e.g. final:snapmatic)
so the table fits cleanly inside Rockstar's original 1 MiB chunk limit without changing 0DRP structure.

Guarantees:
  - TAG_GUARD ([T0], [T1]...) strictly preserved & restored on every line.
  - Full validate_translation_line() hard-error check (0 hard errors).
  - Only accepts a compacted rewrite if it is strictly shorter in UTF-8 bytes than the current Vietnamese.
  - Updates the original translated/batches/<tier>/<batch>.json files in place so merge_and_import.py
    and all downstream steps stay 100% consistent.
"""
import argparse
import collections
import concurrent.futures
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import bench_omniroute as BO  # noqa: E402
import tag_guard as TG  # noqa: E402
import translate_worker as TW  # noqa: E402

sys.stdout.reconfigure(encoding='utf-8')
TRANS_ROOT = os.path.join(TG.LOC_DIR, 'translated', 'batches')

SYS_PROMPT = (
    'Bạn là biên tập viên Việt hoá game GTA VI (PS5). '
    'NHIỆM VỤ: Viết lại các bài đăng/bình luận mạng xã hội tiếng Việt sau NGẮN GỌN HƠN NHIỀU (chỉ giữ ~55-65% độ dài hiện tại, bỏ hết câu đệm/tính từ thừa/ví dụ phụ) '
    'để vừa giới hạn bộ nhớ game, NHƯNG vẫn giữ ý chính, giữ tiếng Việt CÓ DẤU chuẩn, tự nhiên kiểu caption ngắn.\n'
    'QUY TẮC BẮT BUỘC:\n'
    '1. Trả về DUY NHẤT JSON object hợp lệ dạng {"0": "câu ngắn", "1": "..."}. KHÔNG markdown, KHÔNG giải thích.\n'
    '2. GIỮ NGUYÊN CHÍNH XÁC 100% mọi mã bảo vệ [T0], [T1], [T2]... đúng nguyên ký tự và số lượng.\n'
    '3. Bắt buộc NGẮN HƠN ÍT NHẤT 30-45% so với bản hiện tại (viết siêu gọn, KHÔNG bỏ dấu tiếng Việt, KHÔNG dùng dấu "—").'
)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--archive', default='final')
    ap.add_argument('--table', default='snapmatic')
    ap.add_argument('--top', type=int, default=4200, help='Number of longest rows to compact')
    ap.add_argument('--batch-size', type=int, default=30)
    ap.add_argument('--model', default='cursor/deepseek-v41-flash-1017')
    ap.add_argument('--workers', type=int, default=24)
    args = ap.parse_args()

    base, key = BO.load_omniroute_config()
    glyphs = TG.load_resources()['glyphs']

    # Collect all rows for the target table
    file_docs = {}
    targets = []
    for root, _, files in os.walk(TRANS_ROOT):
        for fn in sorted(files):
            if not fn.endswith('.json'):
                continue
            fp = os.path.join(root, fn)
            doc = json.load(open(fp, encoding='utf-8'))
            has_any = False
            for idx, r in enumerate(doc.get('rows', [])):
                if r.get('archive') == args.archive and r.get('table') == args.table and r.get('vi'):
                    has_any = True
                    targets.append((fp, idx, r['en'], r['vi'], len(r['vi'].encode('utf-8'))))
            if has_any:
                file_docs[fp] = doc

    targets.sort(key=lambda x: x[4], reverse=True)
    picked = targets[:args.top]
    orig_picked_bytes = sum(x[4] for x in picked)
    print(f'Target {args.archive}:{args.table} -> picked top {len(picked):,}/{len(targets):,} rows '
          f'({orig_picked_bytes:,} UTF-8 bytes, min={picked[-1][4]} B)')

    chunks = [picked[i:i + args.batch_size] for i in range(0, len(picked), args.batch_size)]
    print(f'Dispatching {len(chunks)} compaction batches with {args.model} ({args.workers} workers)...', flush=True)

    def run_chunk(ci, chunk):
        payload = {}
        meta = []
        for i, (fp, idx, en, vi, blen) in enumerate(chunk):
            _, tags = TG.protect_tags(en)
            vi_g, vi_tags = TG.protect_tags(vi)
            # Only compact if tags match cleanly
            if vi_tags != tags:
                # Re-map vi using exact same tags list via placeholder replacement
                vi_g = vi
                for ti, tg in enumerate(tags):
                    vi_g = vi_g.replace(tg, f'[T{ti}]', 1)
            payload[str(i)] = vi_g
            meta.append((fp, idx, en, vi, blen, tags))

        usr = (
            'Viết lại thật NGẮN GỌN (cắt bớt 35-45% độ dài, chỉ giữ ý chính, giữ tiếng Việt có dấu và giữ nguyên [T0], [T1]...):\n'
            + json.dumps(payload, ensure_ascii=False, indent=1)
        )
        try:
            raw = TW.call_chat_api(base, key, args.model, SYS_PROMPT, usr, temperature=0.25, timeout=90, json_mode=True)
            parsed = TW.extract_json_object(raw) or {}
        except Exception as ex:
            return ci, [], 0, f'ERR: {ex}'

        updates = []
        saved = 0
        for i, (fp, idx, en, old_vi, old_b, tags) in enumerate(meta):
            val = parsed.get(str(i))
            if not val or not str(val).strip():
                continue
            cleaned = TW.clean_model_line(val, en)
            restored, tag_errs = TG.restore_tags(cleaned, tags)
            if tag_errs:
                continue
            hard_errs, _ = TG.validate_translation_line(en, restored, tags=tags, glyphs=glyphs)
            if hard_errs:
                continue
            new_b = len(restored.encode('utf-8'))
            # Must be strictly shorter and not absurdly truncated (< 25% of original)
            if new_b < old_b and new_b >= max(6, int(old_b * 0.25)):
                updates.append((fp, idx, restored))
                saved += (old_b - new_b)
        return ci, updates, saved, f'ok {len(updates)}/{len(chunk)} (-{saved:,} B)'

    t0 = time.time()
    all_updates = []
    total_saved = 0
    with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as pool:
        futs = [pool.submit(run_chunk, ci, ch) for ci, ch in enumerate(chunks)]
        for done_i, fut in enumerate(concurrent.futures.as_completed(futs), 1):
            ci, ups, sv, msg = fut.result()
            all_updates.extend(ups)
            total_saved += sv
            if done_i % 15 == 0 or done_i == len(chunks):
                print(f'[{done_i:3d}/{len(chunks)}] total updated={len(all_updates):,}, saved={total_saved:,} B ({time.time()-t0:.1f}s)', flush=True)

    modified_files = set()
    for fp, idx, new_vi in all_updates:
        file_docs[fp]['rows'][idx]['vi'] = new_vi
        modified_files.add(fp)

    for fp in modified_files:
        with open(fp, 'w', encoding='utf-8') as f:
            json.dump(file_docs[fp], f, ensure_ascii=False, indent=1)

    print(f'DONE in {time.time()-t0:.1f}s: updated {len(all_updates):,} rows across {len(modified_files)} batch files, saved {total_saved:,} UTF-8 bytes.')


if __name__ == '__main__':
    main()
