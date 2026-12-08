"""List the tags of a Scaleform GFX/SWF file (uncompressed)."""
import sys, struct, collections
sys.stdout.reconfigure(encoding='utf-8')

def tags(d):
    nbits = d[8] >> 3
    rect_bytes = (5 + 4 * nbits + 7) // 8
    p = 8 + rect_bytes + 4
    while p < len(d):
        code_len, = struct.unpack_from('<H', d, p)
        code, ln = code_len >> 6, code_len & 0x3F
        hl = 2
        if ln == 0x3F:
            ln, = struct.unpack_from('<I', d, p + 2); hl = 6
        yield code, p, p + hl, ln
        p += hl + ln
        if code == 0:
            break

if __name__ == '__main__':
    d = open(sys.argv[1], 'rb').read()
    c = collections.Counter()
    for code, p, body, ln in tags(d):
        c[code] += 1
        if code in (75, 48, 88, 1005, 1002, 56, 1000, 13, 62, 73):
            extra = ''
            if code in (75, 48):
                fid, flags = struct.unpack_from('<HB', d, body); nl = d[body + 4]
                extra = f'id={fid} flags={flags:#x} name={d[body+5:body+5+nl]!r}'
            if code == 1005:
                fid, = struct.unpack_from('<H', d, body); extra = f'id={fid} head={d[body:body+40].hex()}'
            if code == 56:
                extra = repr(d[body:body + min(ln, 200)])
            print(f'tag {code} @ {p:#x} len {ln} {extra}')
    print(sorted(c.items()))
