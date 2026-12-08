"""Build the Vietnamese gfxfontlib_efigs.

1. fonts listed (enabled) in 04_fonts/font_replace.json get all their outlines from the given TTF/OTF;
2. every other font gets the missing Vietnamese letters composed from its own outlines (compose_vi).

usage: python -I build_fontlib.py [--config font_replace.json] [--out patched/gfxfontlib_efigs]
"""
import copy
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
WS = os.path.abspath(os.path.join(HERE, '..', '..'))
sys.path.insert(0, HERE)
import compose_vi as CV  # noqa: E402
import swf_font as S  # noqa: E402
import ttf2font3 as T  # noqa: E402

sys.stdout.reconfigure(encoding='utf-8')
FD = os.path.join(WS, '04_fonts')


def main(argv):
    cfg_path = argv[argv.index('--config') + 1] if '--config' in argv else os.path.join(FD, 'font_replace.json')
    out = argv[argv.index('--out') + 1] if '--out' in argv else os.path.join(FD, 'patched', 'gfxfontlib_efigs')
    cfg = json.load(open(cfg_path, encoding='utf-8'))
    prev_dir = argv[argv.index('--preview') + 1] if '--preview' in argv else os.path.join(FD, 'preview')
    src = os.path.join(FD, 'original', 'scaleform_fontlib.rpf', 'gfxfontlib_efigs')
    d = open(src, 'rb').read()
    fonts = {}
    for code, p, hl, ln in S.iter_tags(d):
        if code == 75:
            fonts[p] = S.Font3(d[p + hl:p + hl + ln])
    by_name = {f.name.rstrip(b'\0').decode(): f for f in fonts.values()}
    donors = [f for f in fonts.values() if f.name.startswith(b'robin_pro')]
    donor = CV.Composer(copy.deepcopy(donors[0])) if donors else None   # marks donor = original robin_pro
    replaced = set()
    for name, rule in cfg['replace'].items():
        if not rule.get('enabled', True):
            continue
        f = by_name[name]
        r = T.replace_font(f, os.path.join(FD, rule['file']), extra_chars=CV.VI, axes=rule.get('axes'), fit_width=rule.get('fit_width', True))
        replaced.add(name)
        print(f'{name:40} <- {rule["file"]}: {r["glyphs"]} glyphs ({r["kept"]} kept from the game: {r["kept_chars"][:30]!r}), '
              f'scale {r["scale"]:.3f}, text width x{r["width_ratio"]:.2f} vs game'
              + (f', squeezed to x{r["fitted"]:.3f}' if r['fitted'] else '') + (', all caps' if r['all_caps'] else ''))
    for f in fonts.values():
        name = f.name.rstrip(b'\0').decode()
        comp = CV.Composer(f, donor)
        added = comp.run()
        cov = sum(1 for c in CV.VI if f.glyph_index(c) is not None)
        how = 'replaced' if name in replaced else 'composed'
        print(f'{name:40} {how:8} VI {cov}/134' + (f' (+{len(added)} composed)' if added else ''))
        os.makedirs(prev_dir, exist_ok=True)
        CV.render(f, CV.SAMPLE, os.path.join(prev_dir, f'{f.id:02d}_{name}.png'))
    data = S.rebuild_gfx(d, fonts)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    open(out, 'wb').write(data)
    # self check: reparse
    n = 0
    for code, p, hl, ln in S.iter_tags(data):
        if code == 75:
            f = S.Font3(data[p + hl:p + hl + ln])
            assert f.codes == sorted(f.codes), 'code table not sorted'
            assert all(f.glyph_index(c) is not None for c in CV.VI), f.name
            n += 1
    print(f'{n} fonts OK, {len(d):,} -> {len(data):,} bytes -> {out}')


if __name__ == '__main__':
    main(sys.argv[1:])
