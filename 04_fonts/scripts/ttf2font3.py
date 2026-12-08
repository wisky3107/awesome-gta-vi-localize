"""Replace the outlines of a DefineFont3 with those of a TrueType/OpenType font (keeps the game font's name,
ascent/descent/leading and any glyph the new font lacks).

Library use: replace_font(font3, ttf_path, extra_chars) -> report dict
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
WS = os.path.abspath(os.path.join(HERE, '..', '..'))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(WS, 'tools', 'pylib'))
from fontTools.cu2qu import curve_to_quadratic  # noqa: E402
from fontTools.pens.basePen import BasePen  # noqa: E402
from fontTools.ttLib import TTFont  # noqa: E402

import swf_font as S  # noqa: E402

EM = 20480


class SwfPen(BasePen):
    """Collects contours in SWF glyph coordinates (scaled, y down, integer)."""

    def __init__(self, glyphset, scale):
        super().__init__(glyphset)
        self.s = scale
        self.contours = []
        self.cur = None
        self.start = None

    def _p(self, pt):
        return (int(round(pt[0] * self.s)), int(round(-pt[1] * self.s)))

    def _moveTo(self, pt):
        self.start = self._p(pt)
        self.cur = (self.start, [])
        self.contours.append(self.cur)
        self.last = self.start

    def _lineTo(self, pt):
        p = self._p(pt)
        if p != self.last:
            self.cur[1].append(('L', p))
            self.last = p

    def _qCurveToOne(self, c, pt):
        cp, p = self._p(c), self._p(pt)
        if p == self.last:
            return
        if cp == self.last or cp == p:
            self.cur[1].append(('L', p))
        else:
            self.cur[1].append(('Q', cp, p))
        self.last = p

    def _curveToOne(self, c1, c2, pt):
        # cubic (CFF) -> quadratic spline within 1 font unit, implied on-curve points made explicit
        quads = curve_to_quadratic([self._getCurrentPoint(), c1, c2, pt], 1.0)
        offs = quads[1:-1]
        for i, off in enumerate(offs):
            end = quads[-1] if i == len(offs) - 1 else ((off[0] + offs[i + 1][0]) / 2, (off[1] + offs[i + 1][1]) / 2)
            self._qCurveToOne(off, end)

    def _closePath(self):
        if self.cur is not None and self.last != self.start:
            self.cur[1].append(('L', self.start))
        self.cur = None

    _endPath = _closePath


def signed_area(contour):
    (sx, sy), segs = contour
    pts = [(sx, sy)] + [s[-1] for s in segs]
    return sum(pts[i][0] * pts[(i + 1) % len(pts)][1] - pts[(i + 1) % len(pts)][0] * pts[i][1] for i in range(len(pts))) / 2


def reverse(contour):
    (sx, sy), segs = contour
    pts = [(sx, sy)]
    for s in segs:
        pts.append(s[-1])
    out = []
    for i in range(len(segs) - 1, -1, -1):
        s = segs[i]
        to = pts[i]
        out.append(('L', to) if s[0] == 'L' else ('Q', s[1], to))
    return (pts[-1], out)


def outer_sign(glyph):
    """Sign of the largest contour (the outer one) of a glyph."""
    if not glyph.contours:
        return 1
    c = max(glyph.contours, key=lambda k: abs(signed_area(k)))
    return 1 if signed_area(c) > 0 else -1


def cap_height_swf(font3):
    i = font3.glyph_index('H')
    b = font3.glyphs[i].bbox()
    return b[3] - b[1]


def replace_font(f3, ttf_path, extra_chars='', axes=None, fit_width=True, width_check='Mission Passed - Settings, Quit Game, Load Game, Brightness 1234'):
    tt = TTFont(ttf_path)
    if axes and 'fvar' in tt:
        from fontTools.varLib import instancer
        tt = instancer.instantiateVariableFont(tt, axes)
    cmap = tt.getBestCmap()
    gs = tt.getGlyphSet()
    upm = tt['head'].unitsPerEm
    hmtx = tt['hmtx']
    # scale so that the new capital height equals the game font's
    pen = SwfPen(gs, 1.0)
    gs[cmap[ord('H')]].draw(pen)
    hb = S.Glyph(); hb.contours = pen.contours
    b = hb.bbox()
    scale = cap_height_swf(f3) / max(1, (b[3] - b[1]))
    want_sign = outer_sign(f3.glyphs[f3.glyph_index('o')])
    # all-caps game font (lowercase drawn as capitals)?
    ga, gA = f3.glyphs[f3.glyph_index('a')].bbox(), f3.glyphs[f3.glyph_index('A')].bbox()
    all_caps = abs((ga[3] - ga[1]) - (gA[3] - gA[1])) < 0.05 * (gA[3] - gA[1])
    style_src = f3.glyphs[f3.glyph_index('a')]
    old_adv = {c: f3.advances[i] for i, c in enumerate(f3.codes)}
    codes = sorted(set(f3.codes) | {ord(c) for c in extra_chars})
    new_glyphs, new_adv, kept = [], [], []
    for code in codes:
        gname = cmap.get(code)
        ch = chr(code)
        if all_caps and ch.islower() and len(ch.upper()) == 1 and ord(ch.upper()) in cmap:
            gname = cmap[ord(ch.upper())]
        if gname is None:
            i = f3.glyph_index(code)
            if i is None:
                continue
            g = f3.glyphs[i]  # glyph of the game kept unchanged
            new_glyphs.append((code, g, f3.advances[i]))
            kept.append(code)
            continue
        pen = SwfPen(gs, scale)
        gs[gname].draw(pen)
        g = S.Glyph()
        g.contours = [c for c in pen.contours if c[1]]
        if g.contours and outer_sign(g) != want_sign:
            g.contours = [reverse(c) for c in g.contours]
        g.style = style_src.style
        g.fill_bits, g.line_bits = style_src.fill_bits, style_src.line_bits
        g.raw = None
        new_glyphs.append((code, g, int(round(hmtx[gname][0] * scale))))
    zero_bounds = all(b == (0, 0, 0, 0) for b in f3.bounds)
    f3.codes = [c for c, _, _ in new_glyphs]
    f3.glyphs = [g for _, g, _ in new_glyphs]
    f3.advances = [a for _, _, a in new_glyphs]
    f3.bounds, f3.bounds_raw = [], []
    for c, g, a in new_glyphs:
        if zero_bounds:
            f3.bounds.append((0, 0, 0, 0))
            f3.bounds_raw.append(b'\x00')
        else:
            x0, y0, x1, y1 = g.bbox()
            f3.bounds.append((x0, x1, y0, y1))
            f3.bounds_raw.append(None)
    f3.kerning = []          # GPOS kerning not carried over (the game fonts replaced here have none)
    w_old = sum(old_adv.get(ord(ch), 0) for ch in width_check)
    w_new = sum(f3.advances[f3.codes.index(ord(ch))] for ch in width_check if ord(ch) in f3.codes)
    ratio = w_new / max(1, w_old)
    fitted = None
    if fit_width and ratio > 1.02:
        k = 1.0 / ratio
        kept_set = set(kept)
        for i, (c, g) in enumerate(zip(f3.codes, f3.glyphs)):
            if c in kept_set:
                continue
            g.contours = [((int(round(st[0] * k)), st[1]), [(sg[0],) + tuple((int(round(p[0] * k)), p[1]) for p in sg[1:]) for sg in segs])
                          for st, segs in g.contours]
            f3.advances[i] = int(round(f3.advances[i] * k))
            if not zero_bounds:
                x0, y0, x1, y1 = g.bbox()
                f3.bounds[i] = (x0, x1, y0, y1)
        fitted = k
    return dict(scale=scale, glyphs=len(f3.codes), kept=len(kept), kept_chars=''.join(chr(c) for c in kept),
                width_ratio=ratio, fitted=fitted, all_caps=all_caps)
