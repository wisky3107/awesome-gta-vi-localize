"""GTA VI (PS5) text table resources (#ldbmt, RPF9 resource type 111, stored uncompressed).

Layout as observed in the 01.002.001 data (all integers little-endian):
  file[0x00:0x10]  16-byte prefix (zeros), not part of the virtual block
  file[0x10:]      virtual block; pointers are VA = 0x50000000 + (file offset - 0x10)
  0x20             '0DRP' resource header
  root struct (inline records, 16 bytes each):
    +0x00 {u32 0xA8478889, u32 byte_len, u64 ptr}  offset array, byte_len/16 entries
          entry {u64 0, u64 (offset_in_chunk << 20) | (4 + chunk_index)}
    +0x10 {u32 0x99331089, u32 0x10, u64 ptr}      (not touched)
    +0x20 {u32 0x0101, u32 byte_len, u64 ptr}      key table (Swiss-table groups, not touched)
          group = 16 control bytes + 16 slots {u32 label_hash, u32 0, u64 (string_index << 24) | tag}
    +0x30 {u32 0x10, u32 byte_len, u64 ptr} x N    string chunks (<= 1 MiB each) of NUL-terminated UTF-8

Loader segments (eboot 0x2c2177a, Res record): the virtual block of `virt` bytes is mapped as TWO separately
allocated segments, [0, virt & 0x7FFF0000) at VA 0x50000000 and [virt & 0x7FFF0000, virt) right after it.
Rockstar's builder never lets any structure straddle that split point (e.g. american_final #917 leaves a gap
and starts its string chunk exactly at 0x20000). rebuild() therefore keeps every object inside one segment,
either by moving the straddling appended chunk to the split point or by padding virt to a 64 KiB multiple
(then the second segment is empty, like american_final #965 'global' with virt 0x3B0000).
The 0DRP header pointers (+0x08/+0x28/+0x38/+0x40 in VA, file +0x18/+0x38/+0x48/+0x50) and the u16 at file
+0x5E (= ceil(root struct VA / 4 KiB) when non-zero) all describe the root struct/tail, which is never moved.
"""
import struct

VA = 0x50000000
PRE = 0x10
ARR_TYPE = 0xA8478889
CHUNK_MAX = 0x100000
SEG_GRAN = 0x10000          # split point of the two loader segments = virt & 0x7FFF0000


def fo(va):
    return va - VA + PRE


def to_va(file_off):
    return file_off - PRE + VA


class StringTable:
    def __init__(self, arr_rec, arr_off, count, chunks):
        self.arr_rec, self.arr_off, self.count = arr_rec, arr_off, count
        self.chunks = chunks            # [(record offset, file offset, byte length)]
        self.refs = []                  # [(chunk index, offset in chunk)]
        self.strings = []
        self.keys = {}                  # index -> label hash (32-bit)


def _chunks_after(d, rec):
    out = []
    o = rec + 0x30
    n = len(d)
    while o + 16 <= n:
        a, b, ptr = struct.unpack_from('<IIQ', d, o)
        if a != 0x10 or not (VA <= ptr < VA + n) or b == 0:
            break
        f = fo(ptr)
        if f + b > n or d[f + b - 1] != 0:
            break
        out.append((o, f, b))
        o += 16
    return out


def _keys(d, rec, count):
    a, size, ptr = struct.unpack_from('<IIQ', d, rec + 0x20)
    out = {}
    if a != 0x0101 or not (VA <= ptr < VA + len(d)):
        return out
    base = fo(ptr)
    for g in range(0, size, 0x110):
        ctrl = d[base + g:base + g + 16]
        for i, c in enumerate(ctrl):
            if c == 0x80:
                continue
            h, z, v = struct.unpack_from('<IIQ', d, base + g + 16 + 16 * i)
            if (h & 0x7F) == c and z == 0 and (v >> 24) < count:
                out[v >> 24] = h
    return out


def parse(d):
    if d[0x20:0x24] != b'0DRP':
        raise ValueError('not a 0DRP resource')
    n = len(d)
    tables = []
    for o in range(PRE, n - 15, 8):
        a, b, ptr = struct.unpack_from('<IIQ', d, o)
        if a != ARR_TYPE or b % 16 or not (VA <= ptr < VA + n) or fo(ptr) + b > n:
            continue
        af, cnt = fo(ptr), b // 16
        chunks = _chunks_after(d, o)
        if not chunks:
            continue
        refs = []
        ok = True
        for i in range(cnt):
            z, v = struct.unpack_from('<QQ', d, af + 16 * i)
            ci, off = (v & 0xFFFFF) - 4, v >> 20
            if z or not (0 <= ci < len(chunks)):
                ok = False
                break
            cf, cl = chunks[ci][1], chunks[ci][2]
            if off >= cl or (off and d[cf + off - 1] != 0):
                ok = False
                break
            refs.append((ci, off))
        if not ok:
            continue
        t = StringTable(o, af, cnt, chunks)
        t.refs = refs
        for ci, off in refs:
            cf = chunks[ci][1]
            e = d.index(b'\0', cf + off)
            t.strings.append(d[cf + off:e].decode('utf-8'))
        t.keys = _keys(d, o, cnt)
        tables.append(t)
    return tables


def pack(strings, n_chunks):
    """Pack strings into at most n_chunks chunks of <= CHUNK_MAX bytes, exactly like Rockstar's tables:
    every index gets its OWN copy, stored in index order (refs strictly ascending), as in all 1,114 original
    american_final tables. Never deduplicate: suspected cause of the 01.008..01.012 boot crash (SIGBUS in a
    runtime hash map near eboot 0x4e7a04), see LEARNINGS.md section 8.
    Returns (list of chunk bytearrays, refs [(chunk, offset)])."""
    chunks = [bytearray()]
    refs = []
    for s in strings:
        b = s.encode('utf-8')
        if len(chunks[-1]) + len(b) + 1 > CHUNK_MAX:
            chunks.append(bytearray())
        refs.append((len(chunks) - 1, len(chunks[-1])))
        chunks[-1] += b + b'\0'
    if len(chunks) > n_chunks:
        total = sum(len(c) for c in chunks)
        raise OverflowError(f'text needs {len(chunks)} chunks ({total:,} bytes) but the table has {n_chunks} '
                            f'({n_chunks * CHUNK_MAX:,} bytes max)')
    return chunks, refs


def objects(d, tables=None):
    """[(name, va_offset, length)] of every structure in the virtual block that the game dereferences."""
    if tables is None:
        tables = parse(d)
    objs = [('header', 0, 0x60)]
    for ti, t in enumerate(tables):
        objs.append((f't{ti}.offsets', t.arr_off - PRE, 16 * t.count))
        objs.append((f't{ti}.root', t.arr_rec - PRE, 0x30 + 16 * len(t.chunks)))
        for ci, (_rec, cf, cl) in enumerate(t.chunks):
            objs.append((f't{ti}.chunk{ci}', cf - PRE, cl))
        a, size, ptr = struct.unpack_from('<IIQ', d, t.arr_rec + 0x20)
        if a == 0x0101 and VA <= ptr < VA + len(d):
            objs.append((f't{ti}.keys', ptr - VA, size))
    # tail = root struct + type descriptors: from the lowest header pointer up to the 8-byte object at +0x40
    p = [struct.unpack_from('<Q', d, PRE + x)[0] for x in (0x08, 0x28, 0x38, 0x40)]
    p = [x - VA for x in p if VA <= x < VA + len(d)]
    if len(p) == 4:
        objs.append(('tail', min(p[:3]), p[3] + 8 - min(p[:3])))
    return objs


def split_point(virt):
    return virt & 0x7FFF0000


def straddles(d, tables=None):
    """Objects crossing the loader's segment split (must be empty for the game to read the table)."""
    virt = len(d) - PRE
    b = split_point(virt)
    return [(n, s, ln) for n, s, ln in objects(d, tables) if s < b < s + ln]


def chunk_sizes(new_strings_per_table, tables):
    """Per table, the byte length of every packed chunk (used to clone a layout with other text)."""
    out = []
    for t, news in zip(tables, new_strings_per_table):
        chunks, _ = pack(news, len(t.chunks))
        out.append([len(c) for c in chunks] + [1] * (len(t.chunks) - len(chunks)))
    return out


def rebuild(d, tables, new_strings_per_table, allow_grow=True, min_chunk_sizes=None):
    """Returns (new_bytes, grew). new_strings_per_table: list (per table) of lists of str (same count).
    Grown chunks are appended; afterwards the layout is fixed so no object straddles the loader split.
    min_chunk_sizes (diagnostics): zero-pad each chunk to at least this length, e.g. to give English text
    the exact layout the Vietnamese text would get."""
    out = bytearray(d)
    grew = False
    appended = []                   # [(record offset, file offset, blob)] in append order
    for ti, (t, news) in enumerate(zip(tables, new_strings_per_table)):
        if len(news) != t.count:
            raise ValueError('string count mismatch')
        chunks, refs = pack(news, len(t.chunks))
        while len(chunks) < len(t.chunks):
            chunks.append(bytearray(b'\0'))
        if min_chunk_sizes:
            for ci, want in enumerate(min_chunk_sizes[ti]):
                if len(chunks[ci]) < want:
                    chunks[ci] += bytes(want - len(chunks[ci]))
        for ci, ((rec, cf, cl), blob) in enumerate(zip(t.chunks, chunks)):
            if len(blob) <= cl:
                # in place; keep the recorded length, pad with zeros
                out[cf:cf + cl] = bytes(blob) + bytes(cl - len(blob))
                continue
            if not allow_grow:
                raise OverflowError(f'chunk {ci} grows {cl} -> {len(blob)} and growth is not allowed')
            out[cf:cf + cl] = bytes(cl)           # old chunk unused from now on
            while len(out) % 16:
                out.append(0)
            nf = len(out)
            out += blob
            struct.pack_into('<IIQ', out, rec, 0x10, len(blob), to_va(nf))
            appended.append((rec, nf, bytes(blob)))
            grew = True
        while len(out) % 16:
            out.append(0)
        for i, (ci, off) in enumerate(refs):
            struct.pack_into('<QQ', out, t.arr_off + 16 * i, 0, (off << 20) | (4 + ci))
    if grew:
        _fix_segments(out, appended)
    return bytes(out), grew


def _fix_segments(out, appended):
    bad = straddles(out)
    if not bad:
        return
    rec, nf, blob = appended[-1]
    b = split_point(len(out) - PRE)
    blen = (len(blob) + 15) & ~15
    last_is_end = nf + blen == len(out)
    only_last = all(s == nf - PRE for _n, s, _l in bad)
    if last_is_end and only_last and blen <= SEG_GRAN and nf - PRE < b:
        # move the last appended chunk to start exactly at the split point (second segment holds only it)
        del out[nf:]
        out += bytes(b + PRE - len(out))
        nf = len(out)
        out += blob + bytes(blen - len(blob))
        struct.pack_into('<IIQ', out, rec, 0x10, len(blob), to_va(nf))
    else:
        # pad virt to a 64 KiB multiple: the second segment becomes empty
        virt = len(out) - PRE
        out += bytes(((virt + SEG_GRAN - 1) & ~(SEG_GRAN - 1)) - virt)
    left = straddles(out)
    if left:
        raise AssertionError(f'segment split still straddled: {left}')


# ---------------------------------------------------------------------------------------------------------------
# Rockstar layout ("natural" rebuild)
#
# rebuild_natural() lays a single-table resource out exactly like Rockstar's own builder does. Verified byte for
# byte against the real tables of the other languages (english table + that language's strings ->
# tools/scratch/nat_all.py). Rules found:
#   * strings: walked in index order, each one goes into the FIRST chunk that still has room (first-fit, capacity
#     exactly 1 MiB = CHUNK_MAX, a chunk may end exactly at 1 MiB); a new chunk is opened when none has room. The
#     chunk count therefore follows the text (russian snapmatic has 2 chunks where english has 1). Root struct =
#     0x30 + 16 * chunks, header u16 +0x5C = 3 + chunks.
#   * objects: root, offsets array, 0x10 object, keys, chunk0.., 0x18 object, sorted by size rounded up to 16
#     descending (ties in that order), 8-byte aligned, a chunk reserving its size rounded up to 16; then the
#     descriptor group B (everything from header ptr +0x28 on) copied verbatim as the last item.
#   * placement (loader segments: [0, S) and [S, virt) with S = virt & 0x7FFF0000): let total = virtual size of
#     the plain sequential layout; S = total rounded down to 64 KiB. If S == 0 the layout is sequential (no gaps).
#     Otherwise first-fit-decreasing into segment 1 = [0x60, S): each item goes at the current end if it fits
#     below S, else it is deferred; deferred items follow one another from S (segment 2). If segment 2 reaches
#     64 KiB, S grows by 64 KiB and the placement is redone. virt = end of segment 2, or S if it is empty.
#   * every pointer is remapped (header +0x08/+0x28/+0x38/+0x40, root records, 0x10/0x18 objects, group B).
#   * u16 at +0x5E = (rootVA >> 12) + 1 only when root/0x18-object/group B share a 4 KiB page and the last
#     8 bytes of the virtual block (virt - 8) lie on another page; 0 otherwise.
# ---------------------------------------------------------------------------------------------------------------
def _pad(n, a):
    return (n + a - 1) // a * a


def pack_first_fit(strings, cap=CHUNK_MAX):
    """Rockstar string packing: index order, first chunk with room. Returns (chunks, refs [(chunk, offset)])."""
    chunks, room, refs = [], [], []
    for s in strings:
        b = s.encode('utf-8') + b'\0'
        if len(b) > cap:
            raise OverflowError(f'string of {len(b):,} bytes exceeds a chunk')
        for ci in range(len(chunks)):
            if room[ci] >= len(b):
                break
        else:
            chunks.append(bytearray())
            room.append(cap)
            ci = len(chunks) - 1
        refs.append((ci, len(chunks[ci])))
        chunks[ci] += b
        room[ci] -= len(b)
    if not chunks:
        chunks.append(bytearray(b'\0'))
    return chunks, refs


def natural_layout(items, bparts, seg=SEG_GRAN):
    """Phase 1 = items [(name, size, rank)] sorted by size rounded up to 16 descending (ties by rank); phase 2 =
    the group-B descriptor objects bparts [(name, size)] (original order). Returns (place {name: virtual offset},
    virt, split, deferred1): split = two loader segments, deferred1 = a phase-1 object went to segment 2."""
    order = sorted(items, key=lambda o: (-_pad(o[1], 16), o[2]))

    def sequential():
        place, pos = {}, 0x60
        for nm, sz in [(o[0], o[1]) for o in order] + list(bparts):
            pos = _pad(pos, 8)
            place[nm] = pos
            pos += sz
        return place, pos

    place, total = sequential()
    s = total & ~(seg - 1)
    if s == 0:                                   # < 64 KiB: one segment, back to back, 8-byte aligned
        return place, total, False, False
    # first-fit-decreasing into segment 1 [0x60, s) with 16-byte alignment, the rest back to back from s
    place, p1, p2 = {}, 0x60, s

    def put(nm, sz):
        nonlocal p1, p2
        p = _pad(p1, 16)
        if p + sz <= s:
            place[nm] = p
            p1 = p + sz
            return False
        p2 = _pad(p2, 16)
        place[nm] = p2
        p2 += sz
        return True

    deferred1 = False
    for nm, sz, _r in order:
        deferred1 |= put(nm, sz)
    deferred = deferred1
    for k in sorted(range(len(bparts)), key=lambda k: (-_pad(bparts[k][1], 16), k)):
        deferred |= put(*bparts[k])
    if not deferred:
        raise NotImplementedError('natural layout: segment 1 exactly full (never seen in Rockstar data)')
    virt = _pad(p2, 16)
    if virt - s < seg:
        if not deferred1:
            # only group-B descriptors spill into segment 2: 2 Rockstar samples disagree on u16 +0x5E
            # (story000 spanish #541 vs korean #642), so do not guess
            raise NotImplementedError('natural layout: only group B spills into segment 2 (u5e unknown)')
        return place, virt, True, deferred1
    # segment 2 would reach 64 KiB: a single segment one 64 KiB step bigger, back to back, virt padded
    place, _total = sequential()
    return place, s + seg, False, False


def _bparts(d, b_old, end_old):
    """Split group B [b_old, end_old + 8) into its descriptor objects (boundaries = pointer targets)."""
    lo, hi = b_old, end_old + 8
    cuts = {lo, end_old}
    for o in list(range(PRE, PRE + 0x50, 8)) + list(range(lo, hi - 7, 8)):
        q, = struct.unpack_from('<Q', d, o)
        f = q - VA + PRE
        if VA <= q and lo <= f < hi:
            if f % 8:
                raise NotImplementedError('natural layout: unaligned pointer into group B')
            cuts.add(f)
    cuts = sorted(cuts)
    return [(f'B{k}', c, (cuts[k + 1] if k + 1 < len(cuts) else hi) - c) for k, c in enumerate(cuts)]


def rebuild_natural(d, tables, news):
    if len(tables) != 1:
        raise NotImplementedError('natural layout: only single-table resources')
    t = tables[0]
    n = len(d)
    if len(news) != 1 or len(news[0]) != t.count:
        raise ValueError('string count mismatch')
    news = news[0]
    hp = lambda x: struct.unpack_from('<Q', d, PRE + x)[0] - VA + PRE
    o18_old, b_old, root_old, end_old = hp(0x08), hp(0x28), hp(0x38), hp(0x40)
    nch_old = len(t.chunks)
    rootsz_old = 0x30 + 16 * nch_old
    if root_old != t.arr_rec:
        raise NotImplementedError('natural layout: unexpected root position')
    if struct.unpack_from('<IH', d, 0x58) != (4, 3 + nch_old):
        raise NotImplementedError('natural layout: unexpected header +0x58')
    if not (b_old <= end_old and end_old + 8 <= n):
        raise NotImplementedError('natural layout: unexpected group B extent')
    _a, ksz, kptr = struct.unpack_from('<IIQ', d, t.arr_rec + 0x20)
    keys_old = kptr - VA + PRE
    o10_old = struct.unpack_from('<Q', d, t.arr_rec + 0x10 + 8)[0] - VA + PRE
    chunks, refs = pack_first_fit(news)
    nch = len(chunks)
    rootsz = 0x30 + 16 * nch
    # (name, old start, old size, new size, new content or None, tie-break rank)
    objs = [('root', root_old, rootsz_old, rootsz, None, 0),
            ('arr', t.arr_off, 16 * t.count, 16 * t.count, None, 1),
            ('o10', o10_old, 0x10, 0x10, d[o10_old:o10_old + 0x10], 2),
            ('keys', keys_old, ksz, ksz, d[keys_old:keys_old + ksz], 3)]
    for i in range(nch):
        sz = _pad(len(chunks[i]), 16)
        cf, cl = (t.chunks[i][1], t.chunks[i][2]) if i < nch_old else (0, 0)
        objs.append((f'chunk{i}', cf, cl, sz, bytes(chunks[i]).ljust(sz, b'\0'), 4 + i))
    objs.append(('o18', o18_old, 0x18, 0x18, d[o18_old:o18_old + 0x18], 1000))
    bparts = _bparts(d, b_old, end_old)
    olds = sorted([(old, osz) for _nm, old, osz, _n, _c, _r in objs if osz] + [(o, s) for _nm, o, s in bparts])
    for (a0, s0), (a1, _s1) in zip(olds, olds[1:]):
        if a0 + s0 > a1:
            raise NotImplementedError('natural layout: overlapping objects in the english table')
    place, virt, split, deferred1 = natural_layout([(o[0], o[3], o[5]) for o in objs],
                                                   [(nm, sz) for nm, _o, sz in bparts])
    place = {k: v + PRE for k, v in place.items()}
    out = bytearray(virt + PRE)
    out[:0x70] = d[:0x70]
    struct.pack_into('<H', out, 0x5C, 3 + nch)
    mp = [(old, osz, place[nm]) for nm, old, osz, _n, _c, _r in objs if osz] + \
         [(o, s, place[nm]) for nm, o, s in bparts]

    def remap(q):
        if not (VA <= q < VA + n - PRE + 0x10):
            return None
        f = q - VA + PRE
        for old, osz, new in mp:
            if old <= f < old + osz:
                return new + (f - old) + VA - PRE
        return None

    for nm, _old, _osz, nsz, c, _r in objs:
        if c is not None:
            out[place[nm]:place[nm] + nsz] = c
    for nm, o, s in bparts:
        out[place[nm]:place[nm] + s] = d[o:o + s]
    ro = place['root']
    out[ro:ro + 0x30] = d[root_old:root_old + 0x30]
    for i in range(nch):
        struct.pack_into('<IIQ', out, ro + 0x30 + 16 * i, 0x10, len(chunks[i]), place[f'chunk{i}'] - PRE + VA)
    for i, (ci, off) in enumerate(refs):
        struct.pack_into('<QQ', out, place['arr'] + 16 * i, 0, (off << 20) | (4 + ci))

    def fixptrs(lo, hi):
        for o in range(lo, hi - 7, 8):
            q, = struct.unpack_from('<Q', out, o)
            if VA <= q < VA + n + 0x40:
                r = remap(q)
                if r is not None:
                    struct.pack_into('<Q', out, o, r)

    fixptrs(ro, ro + 0x30)
    fixptrs(place['o18'], place['o18'] + 0x18)
    fixptrs(place['o10'], place['o10'] + 0x10)
    for nm, _o, s in bparts:
        fixptrs(place[nm], place[nm] + s)
    for hx in (0x08, 0x28, 0x30, 0x38, 0x40):
        q, = struct.unpack_from('<Q', out, PRE + hx)
        r = remap(q)
        if r is not None:
            struct.pack_into('<Q', out, PRE + hx, r)
    pb = (place['B0'] - PRE) >> 12
    u5e = pb + 1 if pb != (virt - 8) >> 12 else 0
    struct.pack_into('<H', out, 0x5E, 0 if split and deferred1 else u5e)
    struct.pack_into('<Q', out, place['o18'] + 8, 2 if split else 1)     # number of loader segments
    cut = split_point(virt)
    sizes = {nm: nsz for nm, _old, _osz, nsz, _c, _r in objs}
    sizes.update({nm: s for nm, _o, s in bparts})
    for nm, sz in sizes.items():
        v = place[nm] - PRE
        if v < cut < v + sz or v + sz > virt:
            raise AssertionError(f'natural layout: {nm} straddles the loader segment split')
    return bytes(out)
