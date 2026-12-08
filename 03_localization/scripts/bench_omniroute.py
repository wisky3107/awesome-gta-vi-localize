"""Live-benchmark candidate models on OmniRoute against real GTA VI batches (P2 dialogue + P1 UI)."""
import concurrent.futures
import json
import os
import re
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import tag_guard as TG  # noqa: E402
import translate_worker as TW  # noqa: E402

sys.stdout.reconfigure(encoding='utf-8')


def load_omniroute_config():
    home = os.path.expanduser('~')
    base = os.environ.get('OMNIROUTE_BASE_URL')
    key = os.environ.get('OMNIROUTE_API_KEY')
    cfg_p = os.path.join(home, '.codex', 'config.toml')
    if (not base or not key) and os.path.exists(cfg_p):
        in_tbl = False
        for line in open(cfg_p, encoding='utf-8', errors='replace'):
            t = line.strip()
            if t.startswith('['):
                in_tbl = (t == '[model_providers.omniroute]')
                continue
            if in_tbl:
                m = re.match(r'^(base_url|experimental_bearer_token)\s*=\s*"([^"]*)"', t)
                if m:
                    if m.group(1) == 'base_url' and not base:
                        base = m.group(2)
                    elif m.group(1) == 'experimental_bearer_token' and not key:
                        key = m.group(2)
    base = (base or 'http://127.0.0.1:20128').rstrip('/')
    if not base.endswith('/v1'):
        base += '/v1'
    return base, key or ''


CANDIDATES = [
    'oc/deepseek-v4-flash-free',
    'oc/mimo-v2.5-free',
    'oc/hy3-free',
    'oc/nemotron-3-ultra-free',
    'cfp/aisingapore/gemma-sea-lion-v4-27b-it',
    'cfp/google/gemma-4-26b-a4b-it',
    'cfp/deepseek-ai/deepseek-v4-flash-0731',
    'cfp/zai-org/glm-4.7-flash',
    'deepseek/deepseek-flash-none',
    'opencode-go/deepseek-v4-flash-none',
    'opencode-go/glm-5.3-flash',
    'zc/glm-4.7-flash',
    'zc/glm-5.3-flash',
    'agy/gemini-3.5-flash-lite',
    'agy/gemini-3.8-flash-low',
    'codex/gpt-5.6-luna-low',
    'codex/gpt-5.6-terra-low',
    'no-think/claude/claude-haiku-4-5-20251001',
]


CANDIDATES_R2 = [
    'deepseek/deepseek-flash-none',
    'deepseek/deepseek-v4-pro-none',
    'agy/gemini-3-flash',
    'agy/gemini-3.1-flash-lite',
    'agy/gemini-3.6-flash-low',
    'agy/gemini-4-hydrogen-low',
    'codex/gpt-5.3-codex-spark',
    'codex/gpt-5.6-sol-low',
    'codex/gpt-5.6-terra-low',
    'no-think/claude/claude-sonnet-4-6',
    'dva/gemini-2.5-flash',
    'cursor/composer-2.5-fast',
]


def main():
    base, key = load_omniroute_config()
    print(f'OmniRoute: {base} (key loaded={bool(key)})')
    cands = CANDIDATES_R2 if '--round2' in sys.argv else CANDIDATES
    batch_p = os.path.join(TG.LOC_DIR, 'pipeline', 'batches', 'P2_MAIN_STORY', 'P2_MAIN_STORY_00006.json')
    ui_p = os.path.join(TG.LOC_DIR, 'pipeline', 'batches', 'P1_UI_MENU', 'P1_UI_MENU_00001.json')
    batch = json.load(open(batch_p, encoding='utf-8'))
    ui_batch = json.load(open(ui_p, encoding='utf-8'))
    n_items = len(batch['items'])
    n_ui = len(ui_batch['items'])
    glyphs = TG.load_resources()['glyphs']

    def bench(model):
        t0 = time.time()
        try:
            out = TW.call_chat_api(
                base, key, model, batch['system_prompt'], batch['user_prompt'],
                temperature=0.3, timeout=40, json_mode=True,
            )
            dt = time.time() - t0
            parsed = TW.extract_json_object(out)
            if not parsed:
                return model, False, dt, f'BAD_JSON ({out[:80]!r})', {}, []
            ok_map, failed, warns = TW.evaluate_batch_map(batch, parsed, glyphs)
            stat = f'P2={len(ok_map)}/{n_items}(f={len(failed)},w={len(warns)}) {dt:.1f}s'
            if '--round2' in sys.argv:
                t1 = time.time()
                out2 = TW.call_chat_api(
                    base, key, model, ui_batch['system_prompt'], ui_batch['user_prompt'],
                    temperature=0.2, timeout=40, json_mode=True,
                )
                dt2 = time.time() - t1
                p2 = TW.extract_json_object(out2) or {}
                ok2, f2, w2 = TW.evaluate_batch_map(ui_batch, p2, glyphs)
                stat += f' | UI={len(ok2)}/{n_ui}(f={len(f2)},w={len(w2)}) {dt2:.1f}s'
            return model, True, dt, stat, ok_map, failed
        except Exception as ex:
            return model, False, time.time() - t0, str(ex)[:140], {}, []

    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(bench, cands))

    print(f'\n=== BENCHMARK ON {batch["batch_id"]} ({n_items} lines Jason<->Lucia) ===\n')
    sample_idxs = [0, 2, 3, 9, 12, 18, 22]
    print('Reference English:')
    for i in sample_idxs:
        it = batch['items'][i]
        print(f'  [{i:2d}] ({it["speaker"]}->{it["listener"]}) {it["en"]}')
    print('')

    for model, ok, dt, stat, ok_map, failed in results:
        mark = 'LIVE' if ok else 'FAIL'
        print(f'[{mark}] {model:44s} | {dt:5.1f}s | {stat}')
        if ok and ok_map:
            for i in sample_idxs:
                if i in ok_map:
                    print(f'       [{i:2d}] {ok_map[i]}')


if __name__ == '__main__':
    main()
