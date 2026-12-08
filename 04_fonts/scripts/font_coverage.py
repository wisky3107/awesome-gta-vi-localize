"""Vietnamese glyph coverage of every DefineFont3 in a GFX font library."""
import sys, os, struct
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from gfx_tags import tags
sys.stdout.reconfigure(encoding='utf-8')

VI = ('ÀÁÂÃÈÉÊÌÍÒÓÔÕÙÚÝàáâãèéêìíòóôõùúýĂăĐđĨĩŨũƠơƯư'
      'ẠạẢảẤấẦầẨẩẪẫẬậẮắẰằẲẳẴẵẶặẸẹẺẻẼẽẾếỀềỂểỄễỆệỈỉỊịỌọỎỏỐốỒồỔổỖỗỘộỚớỜờỞởỠỡỢợỤụỦủỨứỪừỬửỮữỰựỲỳỴỵỶỷỸỹ')

def font3(d, body):
    fid, flags, lang, nl = struct.unpack_from('<HBBB', d, body)
    name = d[body + 5:body + 5 + nl].rstrip(b'\0').decode('latin-1')
    p = body + 5 + nl
    n, = struct.unpack_from('<H', d, p); p += 2
    wide = bool(flags & 0x08)
    osz = 4 if wide else 2
    offs = struct.unpack_from('<%d%s' % (n + 1, 'I' if wide else 'H'), d, p)
    code_table = p + offs[n]
    codes = struct.unpack_from('<%dH' % n, d, code_table)
    return fid, name, flags, codes

if __name__ == '__main__':
    d = open(sys.argv[1], 'rb').read()
    for code, p, body, ln in tags(d):
        if code != 75:
            continue
        fid, name, flags, codes = font3(d, body)
        cs = set(codes)
        have = [c for c in VI if ord(c) in cs]
        missing = [c for c in VI if ord(c) not in cs]
        print(f'{fid:2} {name:40} glyphs {len(codes):5}  max U+{max(codes):04X}  VI {len(have):3}/{len(VI)}  missing e.g. {"".join(missing[:12])}')
