"""Weak-AI-proof tag protection (TAG_GUARD), Vietnamese Humanizer linter (blader/humanizer v4.0.0),
and per-batch character persona + Vietnamese pronoun resolver for GTA VI localization.
"""
import collections
import csv
import json
import os
import re
import unicodedata

HERE = os.path.dirname(os.path.abspath(__file__))
LOC_DIR = os.path.abspath(os.path.join(HERE, '..'))
WS = os.path.abspath(os.path.join(LOC_DIR, '..'))

# Order matters: capture ~...~ tags and printf specifiers (%s, %d, %1$s, %.2f, etc.)
TOKEN_RE = re.compile(r'~[^~\n]*~|%(?:\d+\$)?[-+#0]*\d*(?:\.\d+)?[sdifuxXc]')
PLACEHOLDER_RE = re.compile(r'\[T(\d+)\]')

# Vietnamese AI-ism / Humanizer patterns (adapted from blader/humanizer v4.0.0)
AI_CHATBOT_RE = re.compile(
    r'(?:^|\s)(?:'
    r'Dưới đây là\s+(?:bản dịch|phần dịch|các dòng|kết quả)|'
    r'Bản dịch(?:\s+tiếng Việt)?\s*:|'
    r'Lưu ý\s*:\s*(?:tôi đã|bản dịch|các thẻ|mã bảo vệ)|'
    r'Hy vọng\s+(?:bản dịch|điều này|nó|sẽ giúp ích|giúp ích)|'
    r'Tôi đã dịch\b|'
    r'Chắc chắn rồi[!,.]?\s*(?:dưới đây là|đây là bản dịch|tôi sẽ dịch)'
    r')',
    re.I,
)
AI_STIFF_PHRASES = [
    (re.compile(r'\btiến hành\s+\w+', re.I), 'tránh "tiến hành ..." (dùng động từ trực tiếp)'),
    (re.compile(r'\bthực hiện việc\s+', re.I), 'tránh "thực hiện việc ..." (dùng động từ trực tiếp)'),
    (re.compile(r'\bđóng vai trò quan trọng\b', re.I), 'tránh văn sáo AI "đóng vai trò quan trọng"'),
    (re.compile(r'\bminh chứng cho\b', re.I), 'tránh văn sáo AI "minh chứng cho"'),
    (re.compile(r'\bmột cách (?:nhanh chóng|dễ dàng|cẩn thận|an toàn|hiệu quả|chính xác)\b', re.I),
     'tránh dịch cứng "-ly" thành "một cách ..."'),
    (re.compile(r'\bBạn có ổn không\?', re.I), 'tránh dịch máy "Bạn có ổn không?" -> "Ổn không?" / "Có sao không?"'),
]
NOT_ONLY_VI_RE = re.compile(r'\bkhông chỉ\b.{1,60}\bmà còn\b', re.I)
NOT_ONLY_EN_RE = re.compile(r'\bnot (?:only|just|merely)\b', re.I)
EN_STOPWORDS = {'the', 'and', 'you', 'that', 'this', 'with', 'have', 'from', 'they', 'what', 'your', 'just', 'about', 'there', 'their'}


def protect_tags(text):
    """Replace every ~tag~ and %printf specifier with compact [T0], [T1]... placeholders."""
    tags = []

    def _sub(m):
        idx = len(tags)
        tags.append(m.group(0))
        return f'[T{idx}]'

    guarded = TOKEN_RE.sub(_sub, text)
    return guarded, tags


def restore_tags(vi_guarded, tags):
    """Restore [T0]..[Tn] placeholders back to original tags.
    Returns (restored_text, list_of_errors).
    """
    errs = []
    if not tags:
        leftover = PLACEHOLDER_RE.findall(vi_guarded)
        if leftover:
            errs.append(f'extra placeholders [T{",T".join(leftover)}] when source has no tags')
        return vi_guarded, errs

    found = [int(x) for x in PLACEHOLDER_RE.findall(vi_guarded)]
    expected = list(range(len(tags)))
    if collections.Counter(found) != collections.Counter(expected):
        miss = sorted(set(expected) - set(found))
        extra = sorted(set(found) - set(expected))
        dups = [k for k, v in collections.Counter(found).items() if v > 1]
        errs.append(f'tag placeholder mismatch: missing={miss}, extra={extra}, dup={dups}')
        return vi_guarded, errs

    def _rep(m):
        return tags[int(m.group(1))]

    restored = PLACEHOLDER_RE.sub(_rep, vi_guarded)
    if restored.count('~') % 2:
        errs.append('unbalanced "~" after tag restoration')
    return restored, errs


def load_resources():
    """Load characters.json, pronoun_matrix.json, glossary.csv, and patched font glyphs."""
    chars = json.load(open(os.path.join(LOC_DIR, 'personas', 'characters.json'), encoding='utf-8'))['characters']
    pronouns = json.load(open(os.path.join(LOC_DIR, 'personas', 'pronoun_matrix.json'), encoding='utf-8'))
    glossary = []
    gp = os.path.join(LOC_DIR, 'glossary.csv')
    if os.path.exists(gp):
        with open(gp, encoding='utf-8', newline='') as f:
            for row in csv.DictReader(f):
                if row.get('term_en') and row.get('term_vi'):
                    glossary.append(row)
    glyph_path = os.path.join(WS, '04_fonts', 'glyphs_patched.txt')
    glyphs = set(open(glyph_path, encoding='utf-8').read()) if os.path.exists(glyph_path) else None

    alias_map = {}
    for cid, info in chars.items():
        alias_map[cid.upper()] = cid
        for a in info.get('aliases', []):
            alias_map[a.upper()] = cid
    return dict(chars=chars, alias_map=alias_map, pronouns=pronouns, glossary=glossary, glyphs=glyphs)


def canonical_char(name, alias_map):
    if not name or name in ('NONE', 'UNKNOWN'):
        return None
    u = name.upper()
    if u in alias_map:
        return alias_map[u]
    # Check partial token matches for prefixes like CSS_..., CTS_..., IE_..., COP1
    for tok in u.split('_'):
        if tok in alias_map:
            return alias_map[tok]
    if any(k in u for k in ('COP', 'POLICE', 'SWAT', 'GUARD', 'DISPATCH', 'OFFICER', 'SHERIFF')):
        return 'COP_GENERIC'
    return None


def match_batch_glossary(texts, glossary):
    """Return only glossary entries whose term_en actually appears in this batch's English texts."""
    joined = '\n'.join(texts).lower()
    matched = []
    seen = set()
    for g in glossary:
        en = g['term_en']
        if en.lower() in joined and en not in seen:
            # Avoid noisy short word substring false hits (e.g. 'Kat' inside 'skate')
            if len(en) <= 4 and not re.search(rf'\b{re.escape(en)}\b', '\n'.join(texts), re.I):
                continue
            matched.append(g)
            seen.add(en)
    return matched


def build_batch_persona_context(rows, res):
    """Build compact, targeted character + pairwise pronoun instructions ONLY for speakers in this batch."""
    chars_db = res['chars']
    alias_map = res['alias_map']
    pairs_db = res['pronouns']['pairs']

    present_chars = []
    seen_c = set()
    active_pairs = []
    seen_p = set()

    for r in rows:
        spk_raw = r.get('speaker')
        lst_raw = r.get('listener')
        sc = canonical_char(spk_raw, alias_map)
        lc = canonical_char(lst_raw, alias_map)
        for c in (sc, lc):
            if c and c in chars_db and c not in seen_c:
                seen_c.add(c)
                info = chars_db[c]
                present_chars.append(
                    f"- {c} ({info['display_name']}): {info['role']} | Tính cách & giọng: {info['speech_style']}"
                )
        if sc and lc and sc != lc:
            pk = f'{sc}->{lc}'
            if pk in pairs_db and pk not in seen_p:
                seen_p.add(pk)
                pr = pairs_db[pk]
                active_pairs.append(f"- {sc} nói với {lc}: xưng \"{pr['self']}\", gọi \"{pr['other']}\" ({pr['tone']})")

    return present_chars, active_pairs


def validate_translation_line(en, vi, tags=None, glossary_subset=None, glyphs=None, tier=''):
    """Validate one translated line. Returns (hard_errors, soft_warnings)."""
    errs, warns = [], []
    if not vi or not vi.strip():
        errs.append('E0: bản dịch rỗng')
        return errs, warns

    # Forbidden characters
    bad = [c for c in vi if c in '\ufeff\ufffd' or (ord(c) < 0x20 and c != '\n')]
    if bad:
        errs.append(f'E6: ký tự cấm {[hex(ord(c)) for c in bad]}')

    # Check raw tag consistency (after restoration)
    en_tags = [m.group(0) for m in TOKEN_RE.finditer(en)]
    vi_tags = [m.group(0) for m in TOKEN_RE.finditer(vi)]
    en_c = collections.Counter(t for t in en_tags if t != '~n~')
    vi_c = collections.Counter(t for t in vi_tags if t != '~n~')
    if en_c != vi_c:
        miss = sorted((en_c - vi_c).elements())
        extra = sorted((vi_c - en_c).elements())
        errs.append(f'E1: sai thẻ kỹ thuật (thiếu={miss}, thừa={extra})')
    if vi.count('~') % 2:
        errs.append('E2: số lượng dấu "~" bị lẻ')

    # Hard Humanizer check: chatbot wrapper / meta residue
    if AI_CHATBOT_RE.search(vi):
        errs.append('H2: dính lời dẫn chatbot AI (ví dụ "Dưới đây là", "Bản dịch:")')

    # Check untouched English leak on longer sentences
    plain_en = TOKEN_RE.sub('', en).strip()
    plain_vi = TOKEN_RE.sub('', vi).strip()
    words_en = re.findall(r"[A-Za-z']+", plain_en.lower())
    if plain_vi == plain_en and len(words_en) >= 5:
        if sum(1 for w in words_en if w in EN_STOPWORDS) >= 2:
            errs.append('H4: chưa dịch (còn nguyên câu tiếng Anh)')

    # Soft warnings
    if ('—' in vi and '—' not in en) or ('–' in vi and '–' not in en):
        warns.append('H1: dùng dấu gạch ngang dài —/– kiểu AI (nên thay bằng dấu phẩy/chấm)')
    if NOT_ONLY_VI_RE.search(vi) and not NOT_ONLY_EN_RE.search(en):
        warns.append('H3: thêm công thức đối lập AI "không chỉ... mà còn"')
    for rx, msg in AI_STIFF_PHRASES:
        if rx.search(vi):
            warns.append(f'H3: {msg}')
    if unicodedata.normalize('NFC', vi) != vi:
        warns.append('W2: chưa chuẩn Unicode NFC')
    if glyphs is not None:
        miss_g = sorted({c for c in TOKEN_RE.sub('', vi) if c not in glyphs and not c.isspace()})
        if miss_g:
            warns.append(f'W4: ký tự thiếu glyph trong font: {"".join(miss_g[:10])}')
    if len(plain_en) >= 6 and len(plain_vi) > 2.4 * len(plain_en):
        warns.append(f'W5: bản dịch quá dài ({len(plain_en)} -> {len(plain_vi)} ký tự)')
    if glossary_subset:
        for g in glossary_subset:
            if g.get('rule') == 'keep' and re.search(rf'\b{re.escape(g["term_en"])}\b', plain_en):
                if g['term_en'].lower() not in plain_vi.lower():
                    warns.append(f'H6: mất tên riêng giữ nguyên "{g["term_en"]}"')

    return errs, warns
