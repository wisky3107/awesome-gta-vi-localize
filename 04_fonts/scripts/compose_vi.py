"""Add the missing Vietnamese letters to every DefineFont3 of a GFX font library by composing them from
the font's own outlines (base letters + marks cut from existing accented letters / punctuation).

usage: python -I compose_vi.py <in gfx> <out gfx> [--preview <png dir>]
"""
import copy
import os
import sys
import unicodedata

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import swf_font as S  # noqa: E402

sys.stdout.reconfigure(encoding='utf-8')

VI = ('ÀÁÂÃÈÉÊÌÍÒÓÔÕÙÚÝàáâãèéêìíòóôõùúýĂăĐđĨĩŨũƠơƯư'
      'ẠạẢảẤấẦầẨẩẪẫẬậẮắẰằẲẳẴẵẶặẸẹẺẻẼẽẾếỀềỂểỄễỆệỈỉỊịỌọỎỏỐốỒồỔổỖỗỘộỚớỜờỞởỠỡỢợỤụỦủỨứỪừỬửỮữỰựỲỳỴỵỶỷỸỹ')

GRAVE, ACUTE, CIRC, TILDE, BREVE, HOOK, HORN, DOT = 0x300, 0x301, 0x302, 0x303, 0x306, 0x309, 0x31B, 0x323
MODIFIERS = (CIRC, BREVE, HORN)
TONES = (GRAVE, ACUTE, TILDE, HOOK, DOT)
MARK_SRC = {ACUTE: ('á', 'Á', '´'), GRAVE: ('à', 'À', '`'), CIRC: ('â', 'Â', 'ˆ'), TILDE: ('ã', 'Ã', '˜'),
            BREVE: ('ă', 'Ă', '˘')}


# ------------------------------------------------------------------ geometry

def cbbox(contour):
    (sx, sy), segs = contour
    xs, ys = [sx], [sy]
    for s in segs:
        for p in s[1:]:
            xs.append(p[0]); ys.append(p[1])
    return min(xs), min(ys), max(xs), max(ys)


def gbbox(contours):
    bs = [cbbox(c) for c in contours]
    if not bs:
        return (0, 0, 0, 0)
    return min(b[0] for b in bs), min(b[1] for b in bs), max(b[2] for b in bs), max(b[3] for b in bs)


def xform(contours, sx=1.0, sy=1.0, dx=0, dy=0, ox=0, oy=0):
    """Scale about (ox, oy) then translate; integer coordinates."""
    def f(p):
        return (int(round((p[0] - ox) * sx + ox + dx)), int(round((p[1] - oy) * sy + oy + dy)))
    out = []
    for (st, segs) in contours:
        ns = []
        for s in segs:
            ns.append((s[0],) + tuple(f(p) for p in s[1:]))
        out.append((f(st), ns))
    return out


def diff_contours(acc, base, tol=40):
    """Contours of `acc` with no matching contour (bbox within tol) in `base`."""
    bb = [cbbox(c) for c in base]
    out = []
    for c in acc:
        b = cbbox(c)
        if not any(all(abs(b[i] - o[i]) <= tol for i in range(4)) for o in bb):
            out.append(c)
    return out


# ------------------------------------------------------------------ overlap control (glyphs are filled even-odd)

RES = 20.0   # font units per raster pixel


def flatten(contour):
    st, segs = contour
    pts, cur = [st], st
    for sg in segs:
        if sg[0] == 'L':
            pts.append(sg[1]); cur = sg[1]
        else:
            (cx, cy), (ax, ay) = sg[1], sg[2]
            for k in range(1, 9):
                t = k / 8
                pts.append(((1 - t) ** 2 * cur[0] + 2 * (1 - t) * t * cx + t * t * ax,
                            (1 - t) ** 2 * cur[1] + 2 * (1 - t) * t * cy + t * t * ay))
            cur = (ax, ay)
    return pts


def mask(contours, box):
    from PIL import Image, ImageChops, ImageDraw
    x0, y0, x1, y1 = box
    W, H = int((x1 - x0) / RES) + 3, int((y1 - y0) / RES) + 3
    img = Image.new('1', (W, H), 0)
    for c in contours:
        m = Image.new('1', (W, H), 0)
        ImageDraw.Draw(m).polygon([((x - x0) / RES + 1, (y - y0) / RES + 1) for x, y in flatten(c)], fill=1)
        img = ImageChops.logical_xor(img, m)
    return img


def overlap(a, b):
    from PIL import ImageChops
    box = gbbox(a + b)
    box = (box[0] - 100, box[1] - 100, box[2] + 100, box[3] + 100)
    return sum(ImageChops.logical_and(mask(a, box), mask(b, box)).getdata())


def area(contour):
    pts = flatten(contour)
    return sum(pts[i][0] * pts[(i + 1) % len(pts)][1] - pts[(i + 1) % len(pts)][0] * pts[i][1] for i in range(len(pts))) / 2


def rect(x0, y0, x1, y1, sign):
    pts = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    c = ((int(x0), int(y0)), [('L', (int(x1), int(y0))), ('L', (int(x1), int(y1))), ('L', (int(x0), int(y1))), ('L', (int(x0), int(y0)))])
    if (area(c) > 0) != (sign > 0):
        c = ((int(x0), int(y0)), [('L', (int(x0), int(y1))), ('L', (int(x1), int(y1))), ('L', (int(x1), int(y0))), ('L', (int(x0), int(y0)))])
    return c


def runs_at(contours, y):
    """x intervals inside the glyph on the horizontal line y."""
    box = gbbox(contours)
    m = mask(contours, box)
    row = int((y - box[1]) / RES) + 1
    W = m.size[0]
    vals = [m.getpixel((i, row)) for i in range(W)]
    out, start = [], None
    for i, v in enumerate(vals + [0]):
        if v and start is None:
            start = i
        if not v and start is not None:
            out.append(((start - 1) * RES + box[0], (i - 1) * RES + box[0]))
            start = None
    return out


# ------------------------------------------------------------------ font wrapper

class Composer:
    def __init__(self, font, donor=None):
        self.f = font
        self.donor = donor            # another Composer used for marks this font lacks
        self.cache = {}
        self.added = []
        self.script = font.name.startswith(b'rage_italic')   # script face: its quote mark is not a usable horn

    def has(self, ch):
        return self.f.glyph_index(ch) is not None

    def glyph(self, ch):
        i = self.f.glyph_index(ch)
        return None if i is None else self.f.glyphs[i]

    def contours(self, ch):
        g = self.glyph(ch)
        return None if g is None else copy.deepcopy(g.contours)

    def adv(self, ch):
        i = self.f.glyph_index(ch)
        return self.f.advances[i] if i is not None else 0

    # -- marks -----------------------------------------------------------
    def mark(self, kind, upper):
        """Returns (contours, ref_dx, gap) with contours placed as in the reference letter.
        ref_dx: mark centre minus base centre in the reference letter; gap: base top - mark bottom."""
        key = (kind, upper)
        if key in self.cache:
            return self.cache[key]
        res = None
        if kind in MARK_SRC:
            lo, up, spacing = MARK_SRC[kind]
            for acc, base in ((up, 'A'), (lo, 'a')) if upper else ((lo, 'a'), (up, 'A')):
                if self.has(acc) and self.has(base):
                    m = diff_contours(self.contours(acc), self.contours(base))
                    if m:
                        bb, mb = gbbox(self.contours(base)), gbbox(m)
                        res = (m, (mb[0] + mb[2]) / 2 - (bb[0] + bb[2]) / 2, bb[1] - mb[3], base)
                        break
            if res is None and self.has(spacing):
                m = self.contours(spacing)
                ref = self.mark(ACUTE, upper) if kind != ACUTE else None
                gap = ref[2] if ref else 150
                res = (m, 0, gap, None)
        if res is None and kind == BREVE and self.mark(CIRC, upper) and self.donor:
            # no breve in this font: donor breve scaled to this font's circumflex box
            dm = self.donor.mark(BREVE, upper)
            cm = self.mark(CIRC, upper)
            if dm and cm:
                db, cb = gbbox(dm[0]), gbbox(cm[0])
                s = (cb[2] - cb[0]) / max(1, db[2] - db[0])
                m = xform(dm[0], s, s)
                res = (m, cm[1], cm[2], cm[3])
        self.cache[key] = res
        return res

    # -- composition -----------------------------------------------------
    def place_above(self, base_c, mark, upper, shift=0.0, stacked=False):
        m, ref_dx, gap, _ = mark
        bb, mb = gbbox(base_c), gbbox(m)
        w = mb[2] - mb[0]
        cx = (bb[0] + bb[2]) / 2 + ref_dx + shift * w
        g = gap * (0.45 if stacked else 1.0)
        dx = cx - (mb[0] + mb[2]) / 2
        dy = (bb[1] - g) - mb[3]
        return xform(m, dx=dx, dy=dy)

    def tone_mark(self, kind, upper, ref_h):
        if kind in (ACUTE, GRAVE, TILDE):
            return self.mark(kind, upper)
        if kind == HOOK:
            q = self.contours('?') or (self.donor.contours('?') if self.donor else None)
            ac = self.mark(ACUTE, upper)
            if not q or not ac:
                return None
            # drop the dot (lowest contour), scale the hook to the acute's height
            q.sort(key=lambda c: cbbox(c)[3])
            hook = q[:-1] if len(q) > 1 else q
            hb, ab = gbbox(hook), gbbox(ac[0])
            s = (ab[3] - ab[1]) * 1.05 / max(1, hb[3] - hb[1])
            return (xform(hook, s, s), ac[1] * 0.5, ac[2], None)
        return None

    def build(self, ch):
        """Contours and advance for a Vietnamese letter, or None."""
        if self.has(ch):
            return None
        upper = ch.isupper()
        if ch in 'Đđ':
            return self.build_d(ch)
        nfd = unicodedata.normalize('NFD', ch)
        base, marks = nfd[0], [ord(c) for c in nfd[1:]]
        mods = [m for m in marks if m in MODIFIERS]
        tones = [m for m in marks if m in TONES]
        stem = unicodedata.normalize('NFC', base + ''.join(chr(m) for m in mods))
        if mods and not tones:
            # level 1: â ă ơ ư style letters
            c = self.contours(base) if base not in 'i' else self.dotless_i()
            if c is None:
                return None
            if HORN in mods:
                return self.add_horn(base, c)
            mk = self.mark(mods[0], upper)
            if mk is None:
                return None
            return c + self.place_above(c, mk, upper), self.adv(base)
        # base = existing or synthesized stem
        if self.has(stem):
            c, adv = self.contours(stem), self.adv(stem)
        else:
            r = self.build_cached(stem)
            if r is None:
                return None
            c, adv = r
        if base == 'i' and tones and tones[0] != DOT:
            c, adv = self.dotless_i(), self.adv('i')
        t = tones[0]
        if t == DOT:
            dot = self.contours('.')
            if not dot:
                return None
            bb, db = gbbox(c), gbbox(dot)
            gap = int((db[3] - db[1]) * 0.35)
            low = max(0, bb[3]) if base.lower() not in 'y' else 0
            dx = (bb[0] + bb[2]) / 2 - (db[0] + db[2]) / 2
            if base.lower() == 'y':
                dx += (bb[2] - bb[0]) * 0.18
            dy = low + gap - db[1]
            return c + xform(dot, dx=dx, dy=dy), adv
        mk = self.tone_mark(t, upper, 0)
        if mk is None:
            return None
        stacked = bool(mods) and HORN not in mods
        shift = 0.0
        if stacked:
            shift = {ACUTE: 0.55, HOOK: 0.6, GRAVE: -0.55, TILDE: 0.0}[t]
        return c + self.place_above(c, mk, upper, shift=shift, stacked=stacked), adv

    def build_cached(self, ch):
        if ch not in self.cache:
            self.cache[ch] = self.build(ch)
        return self.cache[ch]

    def dotless_i(self):
        if self.has('ı'):
            return self.contours('ı')
        c = self.contours('i')
        if not c or len(c) < 2:
            return c
        c.sort(key=lambda k: cbbox(k)[1])
        return c[1:]

    def add_horn(self, base, c):
        q = self.contours('’') or self.contours("'")
        if self.donor and (not q or self.script):
            q = self.donor.contours('’')
        if not q:
            return None
        bb, qb = gbbox(c), gbbox(q)
        xh = bb[3] - bb[1]
        s = 0.42 * xh / max(1, qb[3] - qb[1]) if base.islower() else 0.30 * xh / max(1, qb[3] - qb[1])
        if self.script:
            s *= 1.4
        h = xform(q, s, s)
        hb = gbbox(h)
        hw, hh = hb[2] - hb[0], hb[3] - hb[1]
        if base.lower() == 'o':
            nx, ny = bb[2] - 0.45 * hw, bb[1] - 0.35 * hh
        else:   # u / U: on top of the right stem
            nx, ny = bb[2] - 0.40 * hw, bb[1] - 0.55 * hh
        h = xform(h, dx=nx - hb[0], dy=ny - hb[1])
        for _ in range(60):
            if overlap(c, h) <= 4:
                break
            h = xform(h, dx=RES * 2)
        adv = max(self.adv(base), int(gbbox(h)[2] + 0.15 * hw))
        return c + h, adv

    def build_d(self, ch):
        if ch == 'Đ':
            if self.has('Ð'):
                return self.contours('Ð'), self.adv('Ð')
            return None
        d = self.contours('d')
        if not d or not self.has('Ð') or not self.has('D'):
            return None
        bar = diff_contours(self.contours('Ð'), self.contours('D'))
        if not bar and self.has('-'):
            bar = self.contours('-')
        if not bar:
            return None
        db, bb = gbbox(d), gbbox(bar)
        # stroke weight of the bar kept; width scaled to ~60% of the d
        s = 0.6 * (db[2] - db[0]) / max(1, bb[2] - bb[0])
        bar = xform(bar, s, 1.0, ox=bb[0], oy=bb[1])
        bb = gbbox(bar)
        cx = db[2] - 0.22 * (db[2] - db[0])
        cy = db[1] + 0.28 * (db[3] - db[1])
        bar = xform(bar, dx=cx - (bb[0] + bb[2]) / 2, dy=cy - (bb[1] + bb[3]) / 2)
        bb = gbbox(bar)
        sign = area(bar[0])
        ymid = (bb[1] + bb[3]) / 2
        stem = [r for r in runs_at(d, ymid) if r[1] > (bb[0] + bb[2]) / 2 - (bb[2] - bb[0])]
        if not stem:
            return d + bar, self.adv('d')
        sx0, sx1 = max(stem, key=lambda r: r[1])
        pieces = []
        if bb[0] < sx0 - RES:
            pieces.append(rect(bb[0], bb[1], sx0 + RES, bb[3], sign))
        if bb[2] > sx1 + RES:
            pieces.append(rect(sx1 - RES, bb[1], bb[2], bb[3], sign))
        # the 1-pixel tuck into the stem is cut back if it still overlaps
        pieces = [pc for pc in pieces]
        for i, pc in enumerate(pieces):
            if overlap(d, [pc]) > 2:
                b2 = cbbox(pc)
                pieces[i] = rect(b2[0] + (RES if i == 1 or len(pieces) == 1 and b2[0] >= sx1 - RES else 0), b2[1],
                                 b2[2] - (RES if i == 0 and b2[2] <= sx0 + RES * 2 else 0), b2[3], sign)
        return d + pieces, self.adv('d')

    def run(self, chars=VI):
        style_src = self.glyph('a') or self.f.glyphs[0]
        for ch in chars:
            r = self.build_cached(ch)
            if not r:
                continue
            c, adv = r
            g = S.Glyph()
            g.contours = c
            g.style = style_src.style
            g.fill_bits, g.line_bits = style_src.fill_bits, style_src.line_bits
            self.f.add_glyph(ord(ch), g, adv)
            self.added.append(ch)
        # kerning: copy the base letter's pairs
        if self.f.layout and self.f.kerning:
            have = {(a, b) for a, b, _ in self.f.kerning}
            base_of = {ord(c): ord(unicodedata.normalize('NFD', c)[0]) if c not in 'Đđ' else ord('D' if c == 'Đ' else 'd')
                       for c in self.added}
            extra = []
            for a, b, v in self.f.kerning:
                for n, o in base_of.items():
                    if a == o and (n, b) not in have:
                        extra.append((n, b, v))
                    if b == o and (a, n) not in have:
                        extra.append((a, n, v))
            for k in extra:
                if (k[0], k[1]) not in have:
                    have.add((k[0], k[1]))
                    self.f.kerning.append(k)
        return self.added


# ------------------------------------------------------------------ preview

def render(font, text, path, size=64):
    from PIL import Image, ImageChops, ImageDraw
    scale = size / 20480.0
    lines = text.split('\n')
    W = int(max(sum((font.advances[font.glyph_index(c)] if font.glyph_index(c) is not None else 10240)
                    for c in ln) for ln in lines) * scale) + 40
    lh = int(size * 1.6)
    H = lh * len(lines) + 20
    img = Image.new('1', (W, H), 0)
    for li, ln in enumerate(lines):
        x = 20.0
        base_y = 20 + lh * li + size * 1.15
        for ch in ln:
            gi = font.glyph_index(ch)
            if gi is None:
                d = ImageDraw.Draw(img)
                d.rectangle([x, base_y - size * 0.7, x + size * 0.45, base_y], outline=1)
                x += size * 0.55
                continue
            for (st, segs) in font.glyphs[gi].contours:
                pts = [st]
                cur = st
                for s in segs:
                    if s[0] == 'L':
                        pts.append(s[1]); cur = s[1]
                    else:
                        (cx, cy), (ax, ay) = s[1], s[2]
                        for k in range(1, 7):
                            t = k / 6
                            pts.append(((1 - t) ** 2 * cur[0] + 2 * (1 - t) * t * cx + t * t * ax,
                                        (1 - t) ** 2 * cur[1] + 2 * (1 - t) * t * cy + t * t * ay))
                        cur = (ax, ay)
                if len(pts) > 2:
                    m = Image.new('1', (W, H), 0)
                    ImageDraw.Draw(m).polygon([(x + p[0] * scale, base_y + p[1] * scale) for p in pts], fill=1)
                    img = ImageChops.logical_xor(img, m)
            x += font.advances[gi] * scale
    img = ImageChops.invert(img.convert('L'))
    img.save(path)


SAMPLE = ('Tiếng Việt: Ngôn ngữ, Phụ đề, Điều khiển, Thoát trò chơi\n'
          'ăâđêôơư ĂÂĐÊÔƠƯ áàảãạ ấầẩẫậ ắằẳẵặ\n'
          'ếềểễệ ốồổỗộ ớờởỡợ ứừửữự ỳýỷỹỵ ĩỉị\n'
          'ẤẦẨẪẬ ẮẰẲẴẶ ẾỀỂỄỆ ỐỒỔỖỘ ỚỜỞỠỢ ỨỪỬỮỰ')


def main(argv):
    src, dst = argv[0], argv[1]
    prev = argv[argv.index('--preview') + 1] if '--preview' in argv else None
    d = open(src, 'rb').read()
    fonts = {}
    for code, p, hl, ln in S.iter_tags(d):
        if code == 75:
            fonts[p] = S.Font3(d[p + hl:p + hl + ln])
    # donor for marks missing in a font: the regular/bold UI font of the same library
    donors = [f for f in fonts.values() if f.name.startswith(b'robin_pro')]
    donor = Composer(copy.deepcopy(donors[0])) if donors else None
    total = 0
    for p, f in fonts.items():
        name = f.name.rstrip(b'\0').decode()
        before = sum(1 for c in VI if f.glyph_index(c) is not None)
        comp = Composer(f, donor)
        added = comp.run()
        after = sum(1 for c in VI if f.glyph_index(c) is not None)
        total += len(added)
        missing = ''.join(c for c in VI if f.glyph_index(c) is None)
        print(f'{name:40} {before:3} -> {after:3}/{len(VI)}  +{len(added)}' + (f'  still missing {missing}' if missing else ''))
        if prev:
            os.makedirs(prev, exist_ok=True)
            render(f, SAMPLE, os.path.join(prev, f'{f.id:02d}_{name}.png'))
    out = S.rebuild_gfx(d, fonts)
    open(dst, 'wb').write(out)
    print(f'{total} glyphs added; {len(d):,} -> {len(out):,} bytes -> {dst}')


if __name__ == '__main__':
    main(sys.argv[1:])
