"""DefineFont3 (SWF tag 75) reader/writer for Scaleform GFX font libraries.

A glyph is a list of contours; a contour is (start (x, y), [segments]); a segment is
('L', (x, y)) or ('Q', (cx, cy), (x, y)) with absolute coordinates (EM square 20480, y down).
Each glyph also keeps the fill-style bits of its first style-change record.
"""
import struct


class BitReader:
    def __init__(self, d, pos):
        self.d, self.byte, self.bit = d, pos, 0

    def ub(self, n):
        v = 0
        for _ in range(n):
            b = (self.d[self.byte] >> (7 - self.bit)) & 1
            v = (v << 1) | b
            self.bit += 1
            if self.bit == 8:
                self.bit = 0
                self.byte += 1
        return v

    def sb(self, n):
        if n == 0:
            return 0
        v = self.ub(n)
        if v & (1 << (n - 1)):
            v -= 1 << n
        return v

    def align(self):
        if self.bit:
            self.bit = 0
            self.byte += 1


class BitWriter:
    def __init__(self):
        self.out = bytearray()
        self.cur = 0
        self.n = 0

    def ub(self, v, n):
        for i in range(n - 1, -1, -1):
            self.cur = (self.cur << 1) | ((v >> i) & 1)
            self.n += 1
            if self.n == 8:
                self.out.append(self.cur)
                self.cur = self.n = 0

    def sb(self, v, n):
        self.ub(v & ((1 << n) - 1), n)

    def align(self):
        if self.n:
            self.out.append(self.cur << (8 - self.n))
            self.cur = self.n = 0
        return bytes(self.out)


def sbits(*vals):
    """Minimum signed bit count holding every value."""
    n = 1
    for v in vals:
        need = (v.bit_length() + 1) if v >= 0 else ((~v).bit_length() + 1)
        n = max(n, need)
    return n


class Glyph:
    def __init__(self):
        self.contours = []
        self.style = (0, 1, 0)       # (fill0 set?, fill1 set?, line set?) values of the first style record
        self.fill_bits = 1
        self.line_bits = 0
        self.raw = None              # original encoded shape (kept for identical re-encoding)

    def bbox(self):
        xs, ys = [], []
        for (sx, sy), segs in self.contours:
            xs.append(sx); ys.append(sy)
            for s in segs:
                for pt in s[1:]:
                    xs.append(pt[0]); ys.append(pt[1])
        if not xs:
            return (0, 0, 0, 0)
        return (min(xs), min(ys), max(xs), max(ys))


def decode_shape(d, pos):
    r = BitReader(d, pos)
    fb, lb = r.ub(4), r.ub(4)
    g = Glyph()
    g.fill_bits, g.line_bits = fb, lb
    x = y = 0
    cur = None
    first_style = None
    while True:
        if r.ub(1) == 0:
            flags = r.ub(5)
            if flags == 0:
                break
            new_styles, line_s, fill1, fill0, move = (flags >> 4) & 1, (flags >> 3) & 1, (flags >> 2) & 1, (flags >> 1) & 1, flags & 1
            if new_styles:
                raise ValueError('new styles in a font glyph')
            st = {}
            if move:
                mb = r.ub(5)
                x, y = r.sb(mb), r.sb(mb)
                cur = ((x, y), [])
                g.contours.append(cur)
            if fill0:
                st['f0'] = r.ub(fb)
            if fill1:
                st['f1'] = r.ub(fb)
            if line_s:
                st['l'] = r.ub(lb)
            if first_style is None:
                first_style = (fill0, fill1, line_s, st.get('f0', 0), st.get('f1', 0), st.get('l', 0))
        else:
            if cur is None:
                cur = ((x, y), [])
                g.contours.append(cur)
            if r.ub(1):   # straight
                nb = r.ub(4) + 2
                if r.ub(1):
                    dx, dy = r.sb(nb), r.sb(nb)
                elif r.ub(1):
                    dx, dy = 0, r.sb(nb)
                else:
                    dx, dy = r.sb(nb), 0
                x += dx; y += dy
                cur[1].append(('L', (x, y)))
            else:
                nb = r.ub(4) + 2
                cdx, cdy, adx, ady = r.sb(nb), r.sb(nb), r.sb(nb), r.sb(nb)
                cx, cy = x + cdx, y + cdy
                x, y = cx + adx, cy + ady
                cur[1].append(('Q', (cx, cy), (x, y)))
    r.align()
    g.style = first_style or (0, 1, 0, 0, 1, 0)
    return g, r.byte


def encode_shape(g):
    if g.raw is not None:
        return g.raw
    w = BitWriter()
    fb, lb = g.fill_bits, g.line_bits
    w.ub(fb, 4); w.ub(lb, 4)
    f0, f1, ls, v0, v1, vl = g.style
    x = y = 0
    for ci, ((sx, sy), segs) in enumerate(g.contours):
        w.ub(0, 1)
        first = ci == 0
        flags = ((ls if first else 0) << 3) | ((f1 if first else 0) << 2) | ((f0 if first else 0) << 1) | 1
        w.ub(flags, 5)
        mb = sbits(sx, sy)
        w.ub(mb, 5); w.sb(sx, mb); w.sb(sy, mb)
        if first:
            if f0: w.ub(v0, fb)
            if f1: w.ub(v1, fb)
            if ls: w.ub(vl, lb)
        x, y = sx, sy
        for s in segs:
            if s[0] == 'L':
                nx, ny = s[1]
                dx, dy = nx - x, ny - y
                w.ub(1, 1); w.ub(1, 1)
                if dx and dy:
                    nb = max(2, sbits(dx, dy))
                    w.ub(nb - 2, 4); w.ub(1, 1); w.sb(dx, nb); w.sb(dy, nb)
                elif dx == 0:
                    nb = max(2, sbits(dy))
                    w.ub(nb - 2, 4); w.ub(0, 1); w.ub(1, 1); w.sb(dy, nb)
                else:
                    nb = max(2, sbits(dx))
                    w.ub(nb - 2, 4); w.ub(0, 1); w.ub(0, 1); w.sb(dx, nb)
                x, y = nx, ny
            else:
                (cx, cy), (ax, ay) = s[1], s[2]
                v = (cx - x, cy - y, ax - cx, ay - cy)
                nb = max(2, sbits(*v))
                w.ub(1, 1); w.ub(0, 1); w.ub(nb - 2, 4)
                for c in v:
                    w.sb(c, nb)
                x, y = ax, ay
    w.ub(0, 1); w.ub(0, 5)
    return w.align()


def read_rect(d, pos):
    r = BitReader(d, pos)
    nb = r.ub(5)
    v = (r.sb(nb), r.sb(nb), r.sb(nb), r.sb(nb))
    r.align()
    return v, r.byte


def write_rect(xmin, xmax, ymin, ymax):
    nb = sbits(xmin, xmax, ymin, ymax) if any((xmin, xmax, ymin, ymax)) else 0
    w = BitWriter()
    w.ub(nb, 5)
    for v in (xmin, xmax, ymin, ymax):
        w.sb(v, nb) if nb else None
    return w.align()


class Font3:
    def __init__(self, body):
        d = body
        self.id, self.flags, self.lang, nl = struct.unpack_from('<HBBB', d, 0)
        self.name = d[5:5 + nl]
        p = 5 + nl
        n, = struct.unpack_from('<H', d, p); p += 2
        wide = bool(self.flags & 0x08)
        ofmt = 'I' if wide else 'H'
        osz = 4 if wide else 2
        table = p
        offs = struct.unpack_from('<%d%s' % (n + 1, ofmt), d, p)
        self.glyphs = []
        for i in range(n):
            g, end = decode_shape(d, table + offs[i])
            g.raw = d[table + offs[i]:table + (offs[i + 1] if i + 1 < n else offs[n])]
            self.glyphs.append(g)
        p = table + offs[n]
        self.codes = list(struct.unpack_from('<%dH' % n, d, p)); p += 2 * n
        self.layout = bool(self.flags & 0x80)
        if self.layout:
            self.ascent, self.descent, self.leading = struct.unpack_from('<hhh', d, p); p += 6
            self.advances = list(struct.unpack_from('<%dh' % n, d, p)); p += 2 * n
            self.bounds = []
            self.bounds_raw = []
            for _ in range(n):
                rect, q = read_rect(d, p)
                self.bounds.append(rect)
                self.bounds_raw.append(d[p:q])
                p = q
            kc, = struct.unpack_from('<H', d, p); p += 2
            self.kerning = [struct.unpack_from('<HHh', d, p + 6 * i) for i in range(kc)]
            p += 6 * kc
        self.tail = d[p:]

    def glyph_index(self, ch):
        c = ord(ch) if isinstance(ch, str) else ch
        try:
            return self.codes.index(c)
        except ValueError:
            return None

    def add_glyph(self, code, glyph, advance):
        """Insert keeping the code table sorted."""
        import bisect
        i = bisect.bisect_left(self.codes, code)
        assert i == len(self.codes) or self.codes[i] != code
        glyph.raw = None
        self.codes.insert(i, code)
        self.glyphs.insert(i, glyph)
        if self.layout:
            zero_bounds = all(b == (0, 0, 0, 0) for b in self.bounds)
            self.advances.insert(i, advance)
            if zero_bounds:
                self.bounds.insert(i, (0, 0, 0, 0))
                self.bounds_raw.insert(i, b'\x00')
            else:
                x0, y0, x1, y1 = glyph.bbox()
                self.bounds.insert(i, (x0, x1, y0, y1))
                self.bounds_raw.insert(i, None)

    def encode(self):
        n = len(self.glyphs)
        shapes = [encode_shape(g) for g in self.glyphs]
        total = sum(len(s) for s in shapes)
        wide = bool(self.flags & 0x08) or (2 * (n + 1) + total) > 0xFFFF
        flags = self.flags | (0x08 if wide else 0)
        osz = 4 if wide else 2
        offs = []
        o = osz * (n + 1)
        for s in shapes:
            offs.append(o)
            o += len(s)
        offs.append(o)
        out = bytearray(struct.pack('<HBBB', self.id, flags, self.lang, len(self.name)) + self.name)
        out += struct.pack('<H', n)
        out += struct.pack('<%d%s' % (n + 1, 'I' if wide else 'H'), *offs)
        for s in shapes:
            out += s
        out += struct.pack('<%dH' % n, *self.codes)
        if self.layout:
            out += struct.pack('<hhh', self.ascent, self.descent, self.leading)
            out += struct.pack('<%dh' % n, *self.advances)
            for rect, raw in zip(self.bounds, self.bounds_raw):
                out += raw if raw is not None else write_rect(*rect)
            out += struct.pack('<H', len(self.kerning))
            for k in self.kerning:
                out += struct.pack('<HHh', *k)
        out += self.tail
        return bytes(out)


def iter_tags(d):
    nbits = d[8] >> 3
    p = 8 + (5 + 4 * nbits + 7) // 8 + 4
    while p < len(d):
        cl, = struct.unpack_from('<H', d, p)
        code, ln = cl >> 6, cl & 0x3F
        hl = 2
        if ln == 0x3F:
            ln, = struct.unpack_from('<I', d, p + 2)
            hl = 6
        yield code, p, hl, ln
        p += hl + ln
        if code == 0:
            break


def tag_bytes(code, body):
    if len(body) < 0x3F and code not in (75,):
        return struct.pack('<H', (code << 6) | len(body)) + body
    return struct.pack('<HI', (code << 6) | 0x3F, len(body)) + body


def rebuild_gfx(d, fonts_by_offset):
    """fonts_by_offset: tag offset -> Font3 to re-encode. Returns new file bytes (header length fixed)."""
    out = bytearray(d[:8 + (5 + 4 * (d[8] >> 3) + 7) // 8 + 4])
    for code, p, hl, ln in iter_tags(d):
        if p in fonts_by_offset:
            out += tag_bytes(code, fonts_by_offset[p].encode())
        else:
            out += d[p:p + hl + ln]
    struct.pack_into('<I', out, 4, len(out))
    return bytes(out)
