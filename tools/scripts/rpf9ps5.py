"""PS5 RPF9 reader/writer (GTA VI 01.002.001).

Reading follows ViceViewerVI (MIT, rpfexplorer/ViceViewerVI src/Core/Eboot.cs, WhiteBox.cs, Rpf9.cs).
Encryption of TOC nodes inverts the white-box decryption round by GF(2) linear algebra, the approach of
forge9 (MIT, nineforge0/forge9 src/rpf9/crypto.rs). Keys are read at run time from the user's own
decrypted eboot (plain ELF); nothing is stored.
"""
import struct
from functools import lru_cache

# ---------------------------------------------------------------- eboot

KEY_TABLE = 0x9ED4620
DEC_BYTES = 0x9B33D80
DEC_WORDS = 0x9B34D80
ENC_BYTES = 0x9B3DD80
ENC_WORDS = 0x9B3ED80
ROOT_IV_VA = 0x9AC0A80
ROOT_KEY_ID = 0x10000005


class Eboot:
    def __init__(self, path):
        d = open(path, 'rb').read()
        if d[:4] != b'\x7fELF':
            raise ValueError('eboot is not a plain ELF (convert the fSELF with self2elf.py first)')
        self.d = d
        phoff, = struct.unpack_from('<Q', d, 0x20)
        phnum, = struct.unpack_from('<H', d, 0x38)
        self.segs = []
        dyn = None
        for i in range(phnum):
            p = phoff + i * 56
            typ, = struct.unpack_from('<I', d, p)
            off, va, _pa, fs = struct.unpack_from('<QQQQ', d, p + 8)
            if typ == 1 and fs > 0:
                self.segs.append((va, off, fs))
            if typ == 2:
                dyn = (off, fs)
        self.relative = {}
        if dyn:
            rela = relasz = 0
            for o in range(0, dyn[1] - 15, 16):
                tag, val = struct.unpack_from('<qQ', d, dyn[0] + o)
                if tag == 7: rela = val
                elif tag == 8: relasz = val
                elif tag == 0: break
            if rela:
                r = self.read(rela, relasz)
                for i in range(0, len(r) - 23, 24):
                    off, info, add = struct.unpack_from('<QQQ', r, i)
                    if (info & 0xffffffff) == 8 and KEY_TABLE <= off < KEY_TABLE + 24 * 64:
                        self.relative[off] = add
        self.keys = {}
        for i in range(64):
            e = KEY_TABLE + 24 * i
            kid, = struct.unpack('<Q', self.read(e, 8))
            ptr = self.relative.get(e + 8, struct.unpack('<Q', self.read(e + 8, 8))[0])
            ln, = struct.unpack('<Q', self.read(e + 16, 8))
            if ptr == 0 and ln == 0:
                break
            if ln == 0x10F4 and ptr:
                self.keys[kid] = self.read(ptr, ln)
        if not self.keys:
            raise ValueError('empty key table (wrong eboot version?)')
        self.dec = Tables(self.read(DEC_BYTES, 4096), self.read(DEC_WORDS, 16384))
        self.enc = Tables(self.read(ENC_BYTES, 4096), self.read(ENC_WORDS, 16384))
        self.root_iv = self.read(ROOT_IV_VA, 16)

    def read(self, va, n):
        for sva, off, fs in self.segs:
            if sva <= va and va + n <= sva + fs:
                return self.d[off + va - sva: off + va - sva + n]
        raise ValueError(f'VA {va:#x} not mapped')

    def key(self, key_id):
        b = self.keys.get((key_id << 32) | 0x02000000)
        return Key(b) if b else None


class Tables:
    def __init__(self, inb, words):
        self.B = inb
        self.T = struct.unpack('<4096I', words)


class Key:
    def __init__(self, blob):
        self.K = struct.unpack_from('<60I', blob, 4)
        self.F = blob[4 + 240: 4 + 240 + 4096]


def _byte(w, r):
    return (w >> (24 - 8 * r)) & 0xFF


def block(t, k, decrypt, inp):
    sh = 3 if decrypt else 1
    K, T, B = k.K, t.T, t.B
    s = [K[0], K[1], K[2], K[3]]
    for c in range(4):
        for r in range(4):
            s[c] ^= B[(4 * c + r) * 256 + inp[4 * c + r]] << (24 - 8 * r)
    for rnd in range(13):
        rk = 4 + 4 * rnd
        o = [0, 0, 0, 0]
        for c in range(4):
            v = K[rk + c]
            for r in range(4):
                j = (c + sh * r) & 3
                v ^= T[(4 * j + r) * 256 + ((s[j] >> (24 - 8 * r)) & 0xFF)]
            o[c] = v
        s = o
    F = k.F
    out = bytearray(16)
    for c in range(4):
        for r in range(4):
            out[4 * c + r] = F[(4 * c + r) * 256 + _byte(s[(c + sh * r) & 3], r)]
    return bytes(out)


def cbc_decrypt(t, k, iv, ct):
    n = len(ct) & ~15
    out = bytearray(n)
    prev = iv
    for i in range(0, n, 16):
        blk = ct[i:i + 16]
        p = block(t, k, True, blk)
        out[i:i + 16] = bytes(a ^ b for a, b in zip(p, prev))
        prev = blk
    return bytes(out)


# ---------------------------------------------------------------- inverse (encryption)

def _gf2_inverse(cols):
    """cols: 32 column vectors (ints, 32 bits). Returns rows of M^-1 as ints, so coord bit i = parity(rows[i] & w)."""
    n = len(cols)
    # Build matrix rows: M[i][j] = bit i of cols[j]; augment with identity.
    rows = []
    for i in range(32):
        m = 0
        for j in range(n):
            if (cols[j] >> i) & 1:
                m |= 1 << j
        rows.append([m, 1 << i])
    # Gauss-Jordan on M (32 x n, n == 32)
    piv_row = 0
    where = [-1] * n
    for col in range(n):
        sel = None
        for i in range(piv_row, 32):
            if (rows[i][0] >> col) & 1:
                sel = i
                break
        if sel is None:
            raise ValueError('T-tables not invertible')
        rows[piv_row], rows[sel] = rows[sel], rows[piv_row]
        for i in range(32):
            if i != piv_row and (rows[i][0] >> col) & 1:
                rows[i][0] ^= rows[piv_row][0]
                rows[i][1] ^= rows[piv_row][1]
        where[col] = piv_row
        piv_row += 1
    # coordinate j = parity(inv_row_j & w), inv_row_j = rows[where[j]][1]
    return [rows[where[j]][1] for j in range(n)]


class Inverse:
    """Inverse of one decryption round for the shared T-tables (direction: decrypt tables)."""

    def __init__(self, t):
        T = t.T
        self.word = []
        self.Binv = []
        for p in range(16):
            inv = [0] * 256
            for x in range(256):
                inv[t.B[p * 256 + x]] = x
            self.Binv.append(inv)
        for c in range(4):
            taps = [((c + 3 * r) & 3, r) for r in range(4)]  # (input word j, byte r)
            tids = [4 * j + r for j, r in taps]
            offset = 0
            cols = []
            comp_maps = []
            for tid in tids:
                base = T[tid * 256]
                offset ^= base
                D = [T[tid * 256 + x] ^ base for x in range(256)]
                # basis of span(D)
                basis = []
                red = []  # (pivot bit, vec)
                for v in D:
                    w = v
                    for pb, bv in red:
                        if (w >> pb) & 1:
                            w ^= bv
                    if w:
                        pb = w.bit_length() - 1
                        red.append((pb, w))
                        basis.append(v)
                if len(basis) != 8:
                    raise ValueError(f'T-table {tid}: span {len(basis)} != 8')
                cols.extend(basis)
                comp_maps.append((basis, D))
            inv_rows = _gf2_inverse(cols)
            # per byte contribution to the 32-bit coordinate vector
            contrib = []
            for pos in range(4):
                tab = [0] * 256
                for b in range(256):
                    w = b << (8 * pos)
                    cv = 0
                    for j in range(32):
                        if bin(inv_rows[j] & w).count('1') & 1:
                            cv |= 1 << j
                    tab[b] = cv
                contrib.append(tab)
            # coordinate byte (8 bits for tap k) -> x
            coord_to_x = []
            for k, (basis, D) in enumerate(comp_maps):
                lut = {}
                for x in range(256):
                    lut[D[x]] = x
                m = [0] * 256
                for cb in range(256):
                    v = 0
                    for i in range(8):
                        if (cb >> i) & 1:
                            v ^= basis[i]
                    m[cb] = lut[v]
                coord_to_x.append(m)
            self.word.append((taps, offset, contrib, coord_to_x))

    def round_inv(self, o_minus_k):
        """Given o[c] ^ K[c] for the 4 words, return the previous state s."""
        s = [0, 0, 0, 0]
        for c in range(4):
            taps, offset, contrib, c2x = self.word[c]
            w = o_minus_k[c] ^ offset
            cv = contrib[0][w & 0xFF] ^ contrib[1][(w >> 8) & 0xFF] ^ contrib[2][(w >> 16) & 0xFF] ^ contrib[3][w >> 24]
            for k, (j, r) in enumerate(taps):
                x = c2x[k][(cv >> (8 * k)) & 0xFF]
                s[j] |= x << (24 - 8 * r)
        return s


@lru_cache(maxsize=None)
def _finv(fbytes):
    inv = []
    for p in range(16):
        m = [0] * 256
        for x in range(256):
            m[fbytes[p * 256 + x]] = x
        inv.append(m)
    return inv


def block_encrypt(inv, k, out):
    """Inverse of block(t, k, decrypt=True)."""
    Finv = _finv(bytes(k.F))
    K = k.K
    s = [0, 0, 0, 0]
    for c in range(4):
        for r in range(4):
            x = Finv[4 * c + r][out[4 * c + r]]
            s[(c + 3 * r) & 3] |= x << (24 - 8 * r)
    for rnd in range(12, -1, -1):
        rk = 4 + 4 * rnd
        s = inv.round_inv([s[c] ^ K[rk + c] for c in range(4)])
    res = bytearray(16)
    for c in range(4):
        w = s[c] ^ K[c]
        for r in range(4):
            res[4 * c + r] = inv.Binv[4 * c + r][(w >> (24 - 8 * r)) & 0xFF]
    return bytes(res)


def cbc_encrypt(inv, k, iv, pt):
    assert len(pt) % 16 == 0
    out = bytearray(len(pt))
    prev = iv
    for i in range(0, len(pt), 16):
        x = bytes(a ^ b for a, b in zip(pt[i:i + 16], prev))
        c = block_encrypt(inv, k, x)
        out[i:i + 16] = c
        prev = c
    return bytes(out)


# ---------------------------------------------------------------- archive

COMP = dict(Enc=0x286030A358A789FB, File=0x33F70DFAF2C50989, Res=0xBA180AFB232D1B4B,
            Name=0x73BCB72DCE74F11F, Joaat=0xB7076B6245D35FB5, Sig=0xA096526AC706B66B,
            Dense=0xB6F5BDB2C66DA2E9, U1=0x4EAA16DD829995BC, U2=0xF87F70B45142A585)
COMP_NAME = {v: k for k, v in COMP.items()}


class Entry:
    __slots__ = ('index', 'name_hash', 'offset', 'ondisk', 'size', 'virt', 'restype', 'codec', 'enc', 'signed',
                 'file_at', 'res_at', 'comps')

    def __init__(self, i):
        self.index = i
        self.name_hash = None
        self.offset = self.ondisk = self.size = self.virt = 0
        self.restype = -1
        self.codec = 0
        self.enc = None
        self.signed = False
        self.file_at = self.res_at = None
        self.comps = {}


class Archive:
    """An RPF9 held in memory (bytes)."""

    def __init__(self, eb, data):
        self.eb = eb
        self.data = data
        h = data[:0x40]
        if h[:4] != b'9FPR':
            raise ValueError('not RPF9')
        self.s0, self.s1, self.trailer = struct.unpack_from('<III', h, 4)
        self.entry_count, = struct.unpack_from('<I', h, 0x24)
        if (h[0x2E] >> 1) != 3:
            raise ValueError('root descriptor mode')
        # Header fields s0/s1 are offsets from file start (0x00): [0x40..s1) is the primary TOC
        # (root + content node), and [s1..s0) is the separately-encrypted Dense/secondary TOC.
        toc = data[0x40:self.s1]
        self.toc_ct = toc
        rk = eb.key(ROOT_KEY_ID)
        root_hint = struct.unpack_from('<I', h, 0x1C)[0] + 0x10
        root_len = min(len(toc), max(0x400, root_hint + 0x20)) & ~15
        root = cbc_decrypt(eb.dec, rk, eb.root_iv, toc[:root_len])
        if struct.unpack_from('<I', root, 0)[0] != 1:
            raise ValueError('root node does not decrypt')
        recs = []
        for o in range(8, 0x80, 8):
            t, n, off = struct.unpack_from('<HHI', root, o)
            if t == 0 or n > 0xFF or off >= len(root):
                break
            recs.append((t, n, off))
        bas = ((8 + 8 * len(recs) + 15) & ~15) - min(r[2] for r in recs)
        r5 = next(r for r in recs if r[0] == 5)
        r9 = next(r for r in recs if r[0] == 9)
        d = bas + r5[2]
        self.content_kid, self.content_algo = struct.unpack_from('<IH', root, d)
        self.content_iv = root[d + 6:d + 22]
        assert self.content_algo == 0x10
        ck = eb.key(self.content_kid)
        node = None
        for cand in dict.fromkeys([root_hint, bas + r9[2] + 0x18, 0x160]):
            if cand <= 0 or cand >= len(toc) or cand & 15:
                continue
            head = cbc_decrypt(eb.dec, ck, self.content_iv, toc[cand:cand + (min(0x400, len(toc) - cand) & ~15)])
            if _find_type_table(head) < 0:
                continue
            node = cbc_decrypt(eb.dec, ck, self.content_iv, toc[cand:])
            self.content_start = cand
            break
        if node is None:
            raise ValueError('content node does not decrypt')
        self.root_plain = root[:self.content_start]
        self.node = bytearray(node)
        self._parse(self.node)

    def _parse(self, node):
        o = _find_type_table(node)
        types = []
        seen_dense = False
        while o + 24 <= len(node):
            hsh, cnt, off, stride, dense = struct.unpack_from('<QIIHH', node, o)
            if seen_dense and (dense != 1 or struct.unpack_from('<I', node, o + 20)[0] != 0 or cnt == 0 or cnt > self.entry_count):
                break
            types.append((hsh, cnt, off, stride, dense))
            o += 24
            if dense:
                seen_dense = True
        self.types = types
        sparse = [t for t in types if t[4] == 0]
        maxc = max(t[1] for t in sparse)
        w = 1 if maxc < 0xFF else 2 if maxc < 0xFFFF else 4
        rows_end = o + self.entry_count * len(sparse) * w
        bas = (rows_end + 7) & ~7
        none = {1: 0xFF, 2: 0xFFFF, 4: 0xFFFFFFFF}[w]
        fmt = {1: 'B', 2: '<H', 4: '<I'}[w]
        self.entries = []
        for e in range(self.entry_count):
            en = Entry(e)
            for si, t in enumerate(sparse):
                p = o + (e * len(sparse) + si) * w
                idx, = struct.unpack_from(fmt, node, p)
                if idx == none:
                    continue
                c = bas + t[2] + idx * t[3]
                name = COMP_NAME.get(t[0], hex(t[0]))
                en.comps[name] = c
                if t[0] == COMP['File']:
                    a, b, z = struct.unpack_from('<QQQ', node, c)
                    en.offset = (a & 0xFF_FFFF_FFFF) << 4
                    en.ondisk = (b & 0xFF_FFFF_FFFF) << 4
                    en.size = z & 0xFF_FFFF_FFFF
                    en.codec = (a >> 48) & 0xFF
                    en.file_at = c
                elif t[0] == COMP['Res']:
                    virt, phys, od4, off4 = struct.unpack_from('<IIII', node, c)
                    en.offset = off4 << 4
                    en.ondisk = od4 << 4
                    en.size = (virt & 0x7FFFFFF0) + (phys & 0xFFFFFFF0)
                    en.virt = virt & 0x7FFFFFF0
                    en.restype = node[c + 16]
                    en.codec = node[c + 17]
                    en.res_at = c
                elif t[0] == COMP['Enc']:
                    en.enc = node[c:c + 0x40]
                elif t[0] == COMP['Name']:
                    en.name_hash, = struct.unpack_from('<Q', node, c)
                elif t[0] == COMP['Sig']:
                    en.signed = True
            self.entries.append(en)

    def raw(self, e):
        ln = e.size if (e.codec == 0 and e.enc is None) else e.ondisk
        return self.data[e.offset:e.offset + ln]

    def set_res(self, e, offset, ondisk, virt):
        """Point a resource record at new data (offset/ondisk 16-aligned; virt = virtual block size)."""
        c = e.res_at
        raw_virt, phys, _od4, _off4 = struct.unpack_from('<IIII', self.node, c)
        assert offset % 16 == 0 and ondisk % 16 == 0
        virt = (virt + 15) & ~15
        struct.pack_into('<IIII', self.node, c, (raw_virt & ~0x7FFFFFF0) | virt, phys, ondisk >> 4, offset >> 4)
        e.offset, e.ondisk, e.virt = offset, ondisk, virt
        e.size = virt + (phys & 0xFFFFFFF0)

    def set_file(self, e, offset, ondisk, size):
        c = e.file_at
        a, b, z = struct.unpack_from('<QQQ', self.node, c)
        m40 = 0xFF_FFFF_FFFF
        assert offset % 16 == 0 and ondisk % 16 == 0
        a = (a & ~m40) | (offset >> 4)
        b = (b & ~m40) | (ondisk >> 4)
        z = (z & ~m40) | size
        struct.pack_into('<QQQ', self.node, c, a, b, z)
        e.offset, e.ondisk, e.size = offset, ondisk, size

    def reencrypt_toc(self):
        """Encrypt the (possibly edited) content node back; returns the new TOC ciphertext."""
        inv = inverse_for(self.eb)
        ck = self.eb.key(self.content_kid)
        node = bytes(self.node)
        body = node[:len(node) & ~15]
        enc = cbc_encrypt(inv, ck, self.content_iv, body)
        toc = bytearray(self.toc_ct)
        toc[self.content_start:self.content_start + len(enc)] = enc
        return bytes(toc)


_INV = {}


def inverse_for(eb):
    if id(eb) not in _INV:
        _INV[id(eb)] = Inverse(eb.dec)
    return _INV[id(eb)]


def _find_type_table(node):
    known = set(COMP.values())
    for o in range(16, min(len(node), 0x10000) - 23, 8):
        if struct.unpack_from('<Q', node, o)[0] in known:
            return o
    return -1
