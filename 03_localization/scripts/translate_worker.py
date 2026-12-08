"""Universal Weak-AI-Proof Translation Runner for GTA VI Vietnamese Localization.

Works with ANY OpenAI-compatible API endpoint (Ollama, LM Studio, vLLM, DeepSeek, OpenAI,
Gemini OpenAI-compat, OpenRouter, OmniRoute, etc.) using Python stdlib only (no pip installs).

Key protections for small/weak models:
  - TAG_GUARD ([T0], [T1]...) automatically restored & verified per line.
  - Auto-strips accidental markdown fences or copied "(SPEAKER -> LISTENER) " prefixes.
  - Auto-normalizes Unicode to NFC and strips stray AI em-dashes (unless in English source).
  - Auto-repair loop (--max-retries 3): re-prompts ONLY failed rows with exact error reasons.
  - Per-batch checkpointing & full resume in 03_localization/translated/batches/<tier>/.

Examples:
  # Local Ollama (e.g. qwen2.5:14b / gemma3:12b / llama3.1:8b):
  python -I translate_worker.py --tier P1_UI_MENU --api-base http://127.0.0.1:11434/v1 --model qwen2.5:14b --workers 2

  # Cloud OpenAI-compatible API (DeepSeek / OpenRouter / Gemini / OpenAI):
  python -I translate_worker.py --tier P2_MAIN_STORY --api-base https://api.deepseek.com/v1 --model deepseek-chat --api-key $env:API_KEY --workers 8

  # Export OpenAI/Gemini Batch API JSONL (no live calls):
  python -I translate_worker.py --tier P1_UI_MENU --export-batch-jsonl 03_localization/pipeline/p1_batch_api.jsonl --model gpt-4o-mini
"""
import argparse
import concurrent.futures
import json
import os
import re
import subprocess
import sys
import threading
import time
import unicodedata
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import tag_guard as TG  # noqa: E402

sys.stdout.reconfigure(encoding='utf-8')
LOC_DIR = TG.LOC_DIR
BATCH_ROOT = os.path.join(LOC_DIR, 'pipeline', 'batches')
OUT_ROOT = os.path.join(LOC_DIR, 'translated', 'batches')

COPIED_PREFIX_RE = re.compile(r'^\s*\((?:[^()\n]{1,60}(?:->|UI:)[^()\n]{0,60})\)\s*')


def extract_json_object(raw_text):
    """Robustly extract a JSON object from weak-model output (strips markdown fences / prose)."""
    s = raw_text.strip()
    if s.startswith('```'):
        s = re.sub(r'^```[a-zA-Z0-9_-]*\s*', '', s)
        s = re.sub(r'\s*```$', '', s.strip())
    # Direct parse first
    try:
        obj = json.loads(s)
        if isinstance(obj, dict):
            return obj
    except Exception:
        pass
    # Fallback: find outermost { ... }
    i = s.find('{')
    j = s.rfind('}')
    if i != -1 and j > i:
        try:
            obj = json.loads(s[i:j + 1])
            if isinstance(obj, dict):
                return obj
        except Exception:
            pass
    return None


QUOTA_PAUSE_UNTIL = 0.0
QUOTA_LOCK = threading.Lock()
LAST_QUOTA_INFO = {}


def query_orca_quota(provider_key):
    """Query `orca account list --json` for live rateLimits[provider_key]. Returns dict or None."""
    try:
        cp = subprocess.run('orca account list --json', shell=True, capture_output=True, text=True, timeout=15)
        if cp.returncode != 0:
            return None
        d = json.loads(cp.stdout)
        return d.get('result', {}).get('rateLimits', {}).get(provider_key)
    except Exception:
        return None


def wait_if_quota_paused():
    while True:
        with QUOTA_LOCK:
            rem = QUOTA_PAUSE_UNTIL - time.time()
        if rem <= 0:
            return
        time.sleep(min(15.0, rem))


def trigger_quota_pause(seconds, reason=''):
    global QUOTA_PAUSE_UNTIL
    until = time.time() + max(5.0, seconds)
    with QUOTA_LOCK:
        if until > QUOTA_PAUSE_UNTIL:
            QUOTA_PAUSE_UNTIL = until
            wake_str = time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(until))
            print(f'[QUOTA-GUARD] Pausing workers for {seconds/60:.1f} min until {wake_str} ({reason})', flush=True)


def call_chat_api(api_base, api_key, model, system_prompt, user_prompt, temperature=0.3,
                  timeout=180, json_mode=True, net_retries=8, quota_provider=''):
    url = api_base.rstrip('/') + '/chat/completions'
    body = {
        'model': model,
        'temperature': temperature,
        'messages': [
            {'role': 'system', 'content': system_prompt},
            {'role': 'user', 'content': user_prompt},
        ],
    }
    if json_mode:
        body['response_format'] = {'type': 'json_object'}
    headers = {'Content-Type': 'application/json'}
    if api_key:
        headers['Authorization'] = f'Bearer {api_key}'
    payload_bytes = json.dumps(body).encode('utf-8')
    last_err = None
    for nr in range(net_retries + 1):
        wait_if_quota_paused()
        req = urllib.request.Request(url, data=payload_bytes, headers=headers, method='POST')
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                data = json.loads(resp.read().decode('utf-8'))
            return data['choices'][0]['message']['content']
        except urllib.error.HTTPError as e:
            err_body = e.read().decode('utf-8', 'replace')
            if json_mode and e.code in (400, 422) and 'response_format' in err_body.lower():
                return call_chat_api(api_base, api_key, model, system_prompt, user_prompt,
                                     temperature=temperature, timeout=timeout, json_mode=False,
                                     net_retries=net_retries, quota_provider=quota_provider)
            last_err = RuntimeError(f'HTTP {e.code}: {err_body[:300]}')
            if e.code == 429 and nr < net_retries:
                # Check if 5h quota exhausted via Orca or retry_after in body
                wait_s = None
                m_ra = re.search(r'"retry_after"\s*:\s*(\d+)', err_body)
                if m_ra:
                    wait_s = int(m_ra.group(1)) + 5
                if quota_provider:
                    qi = query_orca_quota(quota_provider)
                    if qi and qi.get('session') and qi['session'].get('usedPercent', 0) >= 99:
                        ra_ms = qi['session'].get('resetsAt')
                        if ra_ms:
                            wait_s = max(60, (ra_ms / 1000.0) - time.time() + 20)
                if wait_s is None:
                    wait_s = min(90, 6 * (2 ** min(nr, 4)))
                if wait_s >= 30:
                    trigger_quota_pause(wait_s, f'HTTP 429 ({err_body[:80]})')
                else:
                    time.sleep(wait_s)
                continue
            if e.code in (500, 502, 503, 504) and nr < net_retries:
                time.sleep(min(45, 2 * (2 ** min(nr, 4))))
                continue
            raise last_err
        except Exception as e:
            last_err = e
            if nr < net_retries:
                time.sleep(min(30, 3 * (nr + 1)))
                continue
            raise last_err
    raise last_err


def clean_model_line(vi_raw, en):
    """Apply safe deterministic cleanup (strip copied speaker prefix, NFC, strip AI em-dash)."""
    s = str(vi_raw).strip()
    s = COPIED_PREFIX_RE.sub('', s)
    # Strip stray em/en dashes added by AI when English had none (Humanizer §8)
    if '—' not in en and '—' in s:
        s = re.sub(r'\s*—\s*', ', ', s)
    if '–' not in en and '–' in s:
        s = re.sub(r'\s*–\s*', ', ', s)
    # Normalize curly quotes to straight quotes if English didn't use them (Humanizer §21)
    if '“' not in en and '”' not in en:
        s = s.replace('“', '"').replace('”', '"')
    # Preserve leading/trailing spaces if original had them
    if en.startswith(' ') and not s.startswith(' '):
        s = ' ' + s
    if en.endswith(' ') and not s.endswith(' '):
        s = s + ' '
    return unicodedata.normalize('NFC', s)


def evaluate_batch_map(batch, raw_map, glyphs):
    """Validate and restore tags for each item. Returns (results_by_idx, failed_list, warns_by_idx)."""
    results = {}
    failed = []
    warns_map = {}
    glossary = batch.get('glossary', [])
    tier = batch.get('tier', '')

    for idx, it in enumerate(batch['items']):
        key_s = str(idx)
        val = raw_map.get(key_s, raw_map.get(idx))
        if val is None or not str(val).strip():
            failed.append((idx, ['E0: thiếu bản dịch cho dòng này']))
            continue
        cleaned = clean_model_line(val, it['en'])
        restored, tag_errs = TG.restore_tags(cleaned, it['tags'])
        if tag_errs:
            failed.append((idx, [f'E1: {e}' for e in tag_errs]))
            continue
        hard_errs, soft_warns = TG.validate_translation_line(
            it['en'], restored, tags=it['tags'], glossary_subset=glossary, glyphs=glyphs, tier=tier
        )
        if hard_errs:
            failed.append((idx, hard_errs))
            continue
        results[idx] = restored
        if soft_warns:
            warns_map[idx] = soft_warns
    return results, failed, warns_map


def build_repair_prompt(batch, failed_list, prev_raw_map):
    lines = [
        'MỘT SỐ DÒNG DỊCH TRƯỚC ĐÓ BỊ LỖI KỸ THUẬT. Hãy CHỈ sửa đúng các dòng dưới đây và trả về JSON object {"<id>": "bản dịch đã sửa", ...}:',
        '',
    ]
    for idx, errs in failed_list:
        it = batch['items'][idx]
        prev = prev_raw_map.get(str(idx), '')
        spk = f' ({it["speaker"]} -> {it.get("listener", "NONE")})' if it.get('speaker') else ''
        lines.append(f'ID "{idx}"{spk}:')
        lines.append(f'  Gốc (giữ nguyên mọi [T0],[T1]...): {it["en_guarded"]}')
        if prev:
            lines.append(f'  Bản lỗi trước: {prev}')
        lines.append(f'  LỖI PHẢI SỬA: {"; ".join(errs)}')
    lines.append('')
    lines.append('Chỉ trả về JSON object hợp lệ với đúng các key ID ở trên. Không giải thích thêm.')
    return '\n'.join(lines)


def process_one_batch(batch_path, out_path, args, glyphs):
    batch = json.load(open(batch_path, encoding='utf-8'))
    sys_prompt = batch['system_prompt']
    usr_prompt = batch['user_prompt']

    merged_raw = {}
    final_results = {}
    final_warns = {}
    failed = [(i, ['not run']) for i in range(len(batch['items']))]

    for attempt in range(args.max_retries + 1):
        prompt = usr_prompt if attempt == 0 else build_repair_prompt(batch, failed, merged_raw)
        temp = args.temperature if attempt == 0 else max(0.05, args.temperature * 0.5)
        try:
            content = call_chat_api(
                args.api_base, args.api_key, args.model, sys_prompt, prompt,
                temperature=temp, timeout=args.timeout, json_mode=(not args.no_json_mode),
                quota_provider=args.quota_guard,
            )
        except Exception as ex:
            if attempt < args.max_retries:
                time.sleep(min(10, 2 ** attempt))
                continue
            return batch['batch_id'], False, f'API error: {ex}'

        parsed = extract_json_object(content)
        if not parsed:
            if attempt < args.max_retries:
                time.sleep(1)
                continue
            return batch['batch_id'], False, 'Model did not return valid JSON object'

        for k, v in parsed.items():
            merged_raw[str(k)] = v

        final_results, failed, final_warns = evaluate_batch_map(batch, merged_raw, glyphs)
        if not failed:
            break

    # Save output (even partial failures are recorded clearly with failed_rows so nothing is silently corrupt)
    out_rows = []
    for idx, it in enumerate(batch['items']):
        out_rows.append(dict(
            id=it['id'],
            archive=it['archive'],
            table=it['table'],
            entry_hash=it['entry_hash'],
            t=it['t'],
            i=it['i'],
            key=it['key'],
            en=it['en'],
            vi=final_results.get(idx, ''),
            warnings=final_warns.get(idx, []),
        ))

    out_doc = dict(
        batch_id=batch['batch_id'],
        tier=batch['tier'],
        group=batch['group'],
        model=args.model,
        complete=(len(failed) == 0),
        translated_count=len(final_results),
        failed_count=len(failed),
        failed_details=[dict(idx=idx, id=batch['items'][idx]['id'], errors=errs) for idx, errs in failed],
        rows=out_rows,
    )
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, 'w', encoding='utf-8') as f:
        json.dump(out_doc, f, ensure_ascii=False, indent=1)
    status = 'OK' if not failed else f'PARTIAL ({len(failed)} failed)'
    return batch['batch_id'], (len(failed) == 0), f'{status}, {len(final_results)}/{len(batch["items"])} rows, {len(final_warns)} warns'


def export_batch_api_jsonl(batch_files, out_jsonl, model, temperature):
    os.makedirs(os.path.dirname(os.path.abspath(out_jsonl)), exist_ok=True)
    n = 0
    with open(out_jsonl, 'w', encoding='utf-8') as f:
        for bp in batch_files:
            b = json.load(open(bp, encoding='utf-8'))
            req = {
                'custom_id': b['batch_id'],
                'method': 'POST',
                'url': '/v1/chat/completions',
                'body': {
                    'model': model,
                    'temperature': temperature,
                    'response_format': {'type': 'json_object'},
                    'messages': [
                        {'role': 'system', 'content': b['system_prompt']},
                        {'role': 'user', 'content': b['user_prompt']},
                    ],
                },
            }
            f.write(json.dumps(req, ensure_ascii=False) + '\n')
            n += 1
    print(f'Exported {n:,} Batch API requests -> {out_jsonl}')


def main():
    ap = argparse.ArgumentParser(description='Weak-AI-proof translation worker for GTA VI Vietnamese localization')
    ap.add_argument('--tier', default='P1_UI_MENU', help='Tier name (P1_UI_MENU..P5_PED_AMBIENT) or ALL')
    ap.add_argument('--api-base', default=os.environ.get('OPENAI_BASE_URL', 'http://127.0.0.1:11434/v1'))
    ap.add_argument('--api-key', default=os.environ.get('OPENAI_API_KEY', ''))
    ap.add_argument('--omniroute', action='store_true', help='Auto-load OmniRoute base_url and token from ~/.codex/config.toml')
    ap.add_argument('--model', default='deepseek/deepseek-flash-none')
    ap.add_argument('--temperature', type=float, default=0.3)
    ap.add_argument('--workers', type=int, default=4)
    ap.add_argument('--max-retries', type=int, default=3)
    ap.add_argument('--timeout', type=int, default=180)
    ap.add_argument('--limit', type=int, default=0, help='Max batches to process this run (0 = all pending)')
    ap.add_argument('--retry-partial', action='store_true', help='Re-run batches that previously had partial failures')
    ap.add_argument('--no-json-mode', action='store_true', help='Do not send response_format=json_object')
    ap.add_argument('--quota-guard', default='', help='Orca rateLimits provider key to poll (e.g. opencodeGo, antigravity)')
    ap.add_argument('--progress-file', default='progress.json', help='Progress JSON filename inside 03_localization/pipeline/ (or absolute path)')
    ap.add_argument('--export-batch-jsonl', default='', help='Export OpenAI/Gemini Batch API JSONL instead of calling API')
    args = ap.parse_args()
    if args.omniroute:
        import bench_omniroute as BO
        args.api_base, args.api_key = BO.load_omniroute_config()

    if args.tier == 'ALL':
        tiers = ['P1_UI_MENU', 'P2_MAIN_STORY', 'P3_SIDE_MISSIONS', 'P4_SOCIAL_MEDIA', 'P5_PED_AMBIENT']
    else:
        tiers = [t.strip() for t in args.tier.split(',') if t.strip()]
    res = TG.load_resources()
    glyphs = res['glyphs']

    todo = []
    skipped_done = 0
    for tr in tiers:
        tdir = os.path.join(BATCH_ROOT, tr)
        manifest_p = os.path.join(tdir, 'manifest.json')
        if not os.path.exists(manifest_p):
            print(f'WARN: missing {manifest_p} (run prepare_batches.py first)')
            continue
        manifest = json.load(open(manifest_p, encoding='utf-8'))
        for item in manifest['items']:
            bid = item['batch_id']
            bp = os.path.join(tdir, f'{bid}.json')
            op = os.path.join(OUT_ROOT, tr, f'{bid}.json')
            if os.path.exists(op):
                prev = json.load(open(op, encoding='utf-8'))
                if prev.get('complete') or not args.retry_partial:
                    skipped_done += 1
                    continue
            todo.append((bp, op))

    if args.limit > 0:
        todo = todo[:args.limit]

    print(f'Tiers: {tiers} | Already done: {skipped_done:,} | Queued: {len(todo):,}')
    if not todo:
        return

    if args.export_batch_jsonl:
        export_batch_api_jsonl([bp for bp, _ in todo], args.export_batch_jsonl, args.model, args.temperature)
        return

    t0 = time.time()
    ok_cnt = 0
    fail_cnt = 0
    prog_path = args.progress_file if os.path.isabs(args.progress_file) else os.path.join(LOC_DIR, 'pipeline', args.progress_file)
    total_all = skipped_done + len(todo)
    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
        futs = [pool.submit(process_one_batch, bp, op, args, glyphs) for bp, op in todo]
        for done_i, fut in enumerate(concurrent.futures.as_completed(futs), 1):
            bid, ok, msg = fut.result()
            if ok:
                ok_cnt += 1
            else:
                fail_cnt += 1
            elapsed = time.time() - t0
            rate = done_i / max(0.1, elapsed)
            rem_s = (len(todo) - done_i) / max(1e-6, rate)
            print(f'[{done_i:5d}/{len(todo)}] {bid}: {msg}  ({rate:.2f} batch/s, ETA {rem_s/3600:.1f}h)', flush=True)
            if done_i % 10 == 0 or done_i == len(todo):
                if args.quota_guard and (done_i == 10 or done_i % 80 == 0):
                    qi = query_orca_quota(args.quota_guard)
                    if qi:
                        LAST_QUOTA_INFO.clear()
                        LAST_QUOTA_INFO.update(dict(
                            session_pct=(qi.get('session') or {}).get('usedPercent'),
                            session_reset=(qi.get('session') or {}).get('resetsAt'),
                            weekly_pct=(qi.get('weekly') or {}).get('usedPercent'),
                            monthly_pct=(qi.get('monthly') or {}).get('usedPercent'),
                        ))
                        if (LAST_QUOTA_INFO.get('session_pct') or 0) >= 99 and LAST_QUOTA_INFO.get('session_reset'):
                            ws = max(60, LAST_QUOTA_INFO['session_reset'] / 1000.0 - time.time() + 20)
                            trigger_quota_pause(ws, f'{args.quota_guard} 5h session hit {LAST_QUOTA_INFO["session_pct"]}%')
                try:
                    json.dump(dict(
                        updated_at=time.strftime('%Y-%m-%d %H:%M:%S'),
                        model=args.model,
                        workers=args.workers,
                        tiers=tiers,
                        completed_total=skipped_done + ok_cnt,
                        total_batches=total_all,
                        session_done=done_i,
                        session_ok=ok_cnt,
                        session_partial_or_fail=fail_cnt,
                        batches_per_sec=round(rate, 3),
                        eta_hours=round(rem_s / 3600, 2),
                        last_batch=bid,
                        quota=LAST_QUOTA_INFO or None,
                    ), open(prog_path, 'w', encoding='utf-8'), ensure_ascii=False, indent=2)
                except Exception:
                    pass

    print(f'\nFinished in {time.time() - t0:.1f}s: {ok_cnt:,} OK, {fail_cnt:,} partial/failed.', flush=True)


if __name__ == '__main__':
    main()
