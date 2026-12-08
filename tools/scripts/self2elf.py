"""Convert a PS5 fake-signed SELF (plaintext segments) into a plain ELF.
usage: python -I self2elf.py <in eboot.bin> <out elf> [--info]"""
import struct, sys

def main():
    src, dst = sys.argv[1], sys.argv[2]
    info = '--info' in sys.argv
    d = open(src, 'rb').read()
    magic = d[:4]
    assert magic in (b'\x54\x14\xf5\xee', b'\x4f\x15\x3d\x1d'), magic.hex()
    hdr_sz, meta_sz = struct.unpack_from('<HH', d, 0x0c)
    fsize, = struct.unpack_from('<Q', d, 0x10)
    nent, flags = struct.unpack_from('<HH', d, 0x18)
    ents = []
    for i in range(nent):
        props, off, fsz, msz = struct.unpack_from('<QQQQ', d, 0x20 + i * 0x20)
        ents.append(dict(props=props, off=off, fsz=fsz, msz=msz,
                         enc=bool(props & 2), comp=bool(props & 8),
                         blocked=bool(props & 0x800), seg=(props >> 20) & 0xffff))
    elf_off = 0x20 + nent * 0x20
    assert d[elf_off:elf_off + 4] == b'\x7fELF', 'no ELF header after SELF entries'
    e_phoff, = struct.unpack_from('<Q', d, elf_off + 0x20)
    e_phentsize, e_phnum = struct.unpack_from('<HH', d, elf_off + 0x36)
    phdrs = []
    for i in range(e_phnum):
        p = elf_off + e_phoff + i * e_phentsize
        p_type, p_flags, p_off, p_va, p_pa, p_fsz, p_msz, p_al = struct.unpack_from('<IIQQQQQQ', d, p)
        phdrs.append((p_type, p_off, p_va, p_fsz, p_msz))
    if info:
        print(f'hdr_sz=0x{hdr_sz:x} meta_sz=0x{meta_sz:x} fsize={fsize} entries={nent} flags=0x{flags:x}')
        for i, e in enumerate(ents):
            print(i, {k: (hex(v) if isinstance(v, int) and not isinstance(v, bool) else v) for k, v in e.items()})
        for i, p in enumerate(phdrs):
            print('phdr', i, 'type=0x%x off=0x%x va=0x%x fsz=0x%x msz=0x%x' % p)
    out_size = max([p[1] + p[3] for p in phdrs if p[3]] + [e_phoff + e_phnum * e_phentsize])
    out = bytearray(out_size)
    # ELF header + program headers
    hdr_len = e_phoff + e_phnum * e_phentsize
    out[:hdr_len] = d[elf_off:elf_off + hdr_len]
    filled = 0
    for e in ents:
        if not e['blocked']:
            continue  # digest / extent tables
        if e['enc'] or e['comp']:
            sys.exit(f"segment {e['seg']} is encrypted/compressed: not a fake-signed SELF")
        p_type, p_off, p_va, p_fsz, p_msz = phdrs[e['seg']]
        if e['fsz'] != p_fsz:
            print(f"warn: seg {e['seg']} self fsz 0x{e['fsz']:x} != phdr fsz 0x{p_fsz:x}")
        n = min(e['fsz'], p_fsz)
        out[p_off:p_off + n] = d[e['off']:e['off'] + n]
        filled += 1
    open(dst, 'wb').write(out)
    print(f'wrote {dst}: {len(out)} bytes, {filled} segments')

main()
