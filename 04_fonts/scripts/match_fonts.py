"""Compare each GTA VI UI font with free Vietnamese-capable candidates.

Writes 04_fonts/match/<game font>.png (game font with composed Vietnamese vs candidates, matched cap height)
and prints the Vietnamese coverage (134 letters) of every candidate.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
WS = os.path.abspath(os.path.join(HERE, '..', '..'))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(WS, 'tools', 'pylib'))
from fontTools.ttLib import TTFont  # noqa: E402
from PIL import Image, ImageDraw, ImageFont  # noqa: E402

import compose_vi as CV  # noqa: E402
import swf_font as S  # noqa: E402

sys.stdout.reconfigure(encoding='utf-8')
CAND = os.path.join(WS, '04_fonts', 'candidates')
OUT = os.path.join(WS, '04_fonts', 'match')
TEXT = 'Nhiệm vụ hoàn thành · Thoát trò chơi · ĐƯỢC THƯỞNG 1.250$'
SIZE = 56

# game font -> [(label, file, wght)]
PLAN = {
    'futura_book': [('Jost 400', 'Jost[wght].ttf', 400), ('League Spartan 400', 'LeagueSpartan[wght].ttf', 400)],
    'robin_pro_regular': [('Be Vietnam Pro Regular', 'BeVietnamPro-Regular.ttf', None), ('Inter 400', 'Inter[opsz,wght].ttf', 400),
                          ('Manrope 500', 'Manrope[wght].ttf', 500), ('Plus Jakarta Sans 400', 'PlusJakartaSans[wght].ttf', 400)],
    'robin_pro_bold': [('Be Vietnam Pro Bold', 'BeVietnamPro-Bold.ttf', None), ('Inter 700', 'Inter[opsz,wght].ttf', 700),
                       ('Manrope 700', 'Manrope[wght].ttf', 700), ('Plus Jakarta Sans 700', 'PlusJakartaSans[wght].ttf', 700)],
    'gta_art_deco_regular': [('Be Vietnam Pro Medium', 'BeVietnamPro-Medium.ttf', None), ('Plus Jakarta Sans 500', 'PlusJakartaSans[wght].ttf', 500),
                             ('Manrope 500', 'Manrope[wght].ttf', 500)],
    'gta_art_deco_bold': [('Be Vietnam Pro Bold', 'BeVietnamPro-Bold.ttf', None), ('Plus Jakarta Sans 700', 'PlusJakartaSans[wght].ttf', 700)],
    'gta_art_deco_condensed_bold': [('Barlow Condensed SemiBold', 'BarlowCondensed-SemiBold.ttf', None), ('Barlow Condensed Bold', 'BarlowCondensed-Bold.ttf', None),
                                    ('Oswald 500', 'Oswald[wght].ttf', 500), ('Big Shoulders Display 700', 'BigShouldersDisplay[wght].ttf', 700)],
    'gta_art_deco_condensed_heavy': [('Barlow Condensed ExtraBold', 'BarlowCondensed-ExtraBold.ttf', None), ('Oswald 700', 'Oswald[wght].ttf', 700),
                                     ('Big Shoulders Display 800', 'BigShouldersDisplay[wght].ttf', 800)],
    'machine_pro': [('Anton', 'Anton-Regular.ttf', None), ('Bebas Neue', 'BebasNeue-Regular.ttf', None), ('Oswald 700', 'Oswald[wght].ttf', 700)],
    'rage_italic': [('Dancing Script 500', 'DancingScript[wght].ttf', 500), ('Pacifico', 'Pacifico-Regular.ttf', None)],
    'gta_subtract': [('Chakra Petch Light', 'ChakraPetch-Light.ttf', None), ('Saira 300', 'Saira[wdth,wght].ttf', 300)],
    'bookman_oldstyle_bold': [('TeX Gyre Bonum Bold', 'texgyrebonum-bold.otf', None)],
    'pricedown': [],
}


def coverage(path):
    cmap = TTFont(path).getBestCmap()
    return sum(1 for c in CV.VI if ord(c) in cmap), [c for c in CV.VI if ord(c) not in cmap]


def load(path, wght, size):
    f = ImageFont.truetype(path, size)
    if wght is not None:
        try:
            axes = f.get_variation_axes()
            vals = []
            for a in axes:
                tag = a.get('name', b'')
                tag = tag.decode() if isinstance(tag, bytes) else tag
                vals.append(wght if tag.lower().startswith('weight') else a['default'])
            f.set_variation_by_axes(vals)
        except Exception as ex:  # noqa: BLE001
            print('  variation failed', path, ex)
    return f


def cap_px(path, wght):
    f = load(path, wght, 1000)
    b = f.getbbox('H')
    return (b[3] - b[1]) / 1000.0


def main():
    os.makedirs(OUT, exist_ok=True)
    d = open(os.path.join(WS, '04_fonts', 'patched', 'gfxfontlib_efigs'), 'rb').read()
    game = {}
    for code, p, hl, ln in S.iter_tags(d):
        if code == 75:
            f = S.Font3(d[p + hl:p + hl + ln])
            game[f.name.rstrip(b'\0').decode()] = f
    print('Vietnamese coverage of candidates (134 letters):')
    seen = set()
    for cands in PLAN.values():
        for label, fn, w in cands:
            if fn in seen:
                continue
            seen.add(fn)
            n, miss = coverage(os.path.join(CAND, fn))
            print(f'  {fn:34} {n:3}/134' + (f'  missing {"".join(miss[:20])}' if miss else ''))
    for gname, cands in PLAN.items():
        gf = game[gname]
        tmp = os.path.join(OUT, '_game.png')
        CV.render(gf, TEXT, tmp, size=SIZE)
        rows = [('GAME: ' + gname + ' (glyph ghép)', Image.open(tmp).convert('L'))]
        gi = gf.glyph_index('H')
        x0, y0, x1, y1 = gf.glyphs[gi].bbox()
        cap = (y1 - y0) / 20480 * SIZE
        for label, fn, w in cands:
            path = os.path.join(CAND, fn)
            size = max(8, int(round(cap / cap_px(path, w))))
            font = load(path, w, size)
            bb = font.getbbox(TEXT)
            img = Image.new('L', (bb[2] + 40, int(size * 1.6) + 20), 255)
            ImageDraw.Draw(img).text((20, 10), TEXT, font=font, fill=0)
            rows.append((label, img))
        W = max(r[1].size[0] for r in rows) + 10
        H = sum(r[1].size[1] + 26 for r in rows)
        sheet = Image.new('L', (W, H), 255)
        dr = ImageDraw.Draw(sheet)
        lab = ImageFont.truetype(os.path.join(CAND, 'BeVietnamPro-Bold.ttf'), 18)
        y = 0
        for label, img in rows:
            dr.text((10, y + 2), label, font=lab, fill=0)
            sheet.paste(img, (0, y + 24))
            y += img.size[1] + 26
        sheet.save(os.path.join(OUT, f'{gname}.png'))
    os.remove(os.path.join(OUT, '_game.png'))
    print('sheets ->', OUT)


if __name__ == '__main__':
    main()
