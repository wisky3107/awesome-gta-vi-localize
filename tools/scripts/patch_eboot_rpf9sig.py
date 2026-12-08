"""Patch GTA VI PS5 (PPSA38500 01.002.001) fake-signed eboot.bin to bypass RPF9 RSA-2048 TOC signature verification.

In eboot.bin (01.002.001), both RPF9 mount paths (0x8e0bde and 0x8403d3a) call 0x8e1100(rpf_ctx, verify_sig).
Inside 0x8e1100:
  0x8e1282: 45 84 f6             test r14b, r14b
  0x8e1285: 0f 84 dc 00 00 00    je   0x8e1367      ; skips RSA-2048 check (0x8400df0) when verify_sig == 0

Patching 0x8e1285 to `e9 dd 00 00 00 90` (`jmp 0x8e1367; nop`) takes the exact built-in skip-verify path
and jumps directly to content node decryption at 0x8e1367 with zero side effects.

Usage:
  python -I patch_eboot_rpf9sig.py <in eboot.bin (fSELF)> <out eboot.bin>
"""
import hashlib
import os
import struct
import sys

PATCH_VA = 0x8E1285
CTX_VA = 0x8E1282
ORIG_CTX = bytes.fromhex('45 84 f6 0f 84 dc 00 00 00')
ORIG_BYTES = bytes.fromhex('0f 84 dc 00 00 00')
PATCH_BYTES = bytes.fromhex('e9 dd 00 00 00 90')


def find_pt_load0_offset(data):
    magic = data[:4]
    if magic not in (b'\x54\x14\xf5\xee', b'\x4f\x15\x3d\x1d'):
        raise ValueError(f'input is not a PS5 SELF (magic={magic.hex()})')
    nent, = struct.unpack_from('<H', data, 0x18)
    ents = []
    for i in range(nent):
        props, off, fsz, msz = struct.unpack_from('<QQQQ', data, 0x20 + i * 0x20)
        ents.append(dict(props=props, off=off, fsz=fsz, msz=msz,
                         enc=bool(props & 2), comp=bool(props & 8),
                         blocked=bool(props & 0x800), seg=(props >> 20) & 0xffff))
    elf_off = 0x20 + nent * 0x20
    if data[elf_off:elf_off + 4] != b'\x7fELF':
        raise ValueError('ELF header not found after SELF entries')
    e_phoff, = struct.unpack_from('<Q', data, elf_off + 0x20)
    e_phentsize, e_phnum = struct.unpack_from('<HH', data, elf_off + 0x36)
    phdrs = []
    for i in range(e_phnum):
        p = elf_off + e_phoff + i * e_phentsize
        p_type, p_flags, p_off, p_va, p_pa, p_fsz, p_msz, p_al = struct.unpack_from('<IIQQQQQQ', data, p)
        phdrs.append((p_type, p_flags, p_off, p_va, p_fsz, p_msz))
    for e in ents:
        if not e['blocked']:
            continue
        p_type, p_flags, p_off, p_va, p_fsz, p_msz = phdrs[e['seg']]
        if p_type == 1 and p_va == 0 and (p_flags & 1):
            if e['enc'] or e['comp']:
                raise ValueError('PT_LOAD 0 is encrypted or compressed (not a plaintext fSELF)')
            return e['off'], e['fsz']
    raise ValueError('executable PT_LOAD 0 (va=0) not found in SELF')


def main(argv):
    if len(argv) != 2:
        sys.exit(__doc__)
    src, dst = argv
    if os.path.abspath(src) == os.path.abspath(dst):
        raise SystemExit('refusing to overwrite input eboot.bin in place')
    data = bytearray(open(src, 'rb').read())
    seg0_off, seg0_sz = find_pt_load0_offset(data)
    ctx_off = seg0_off + CTX_VA
    patch_off = seg0_off + PATCH_VA
    assert PATCH_VA + len(PATCH_BYTES) <= seg0_sz
    got_ctx = bytes(data[ctx_off:ctx_off + len(ORIG_CTX)])
    if got_ctx != ORIG_CTX:
        raise SystemExit(f'unexpected bytes at VA {CTX_VA:#x} (file {ctx_off:#x}): '
                         f'got {got_ctx.hex(" ")}, expected {ORIG_CTX.hex(" ")}')
    data[patch_off:patch_off + len(PATCH_BYTES)] = PATCH_BYTES

    # Verify with Capstone if available
    try:
        from capstone import Cs, CS_ARCH_X86, CS_MODE_64
        md = Cs(CS_ARCH_X86, CS_MODE_64)
        insns = list(md.disasm(bytes(data[ctx_off:ctx_off + len(ORIG_CTX)]), CTX_VA))
        text = '; '.join(f'{i.address:#x}: {i.mnemonic} {i.op_str}' for i in insns)
        assert [i.mnemonic for i in insns] == ['test', 'jmp', 'nop'], text
        assert insns[1].op_str == '0x8e1367', text
        print('capstone verify OK:', text)
    except ImportError:
        pass

    os.makedirs(os.path.dirname(os.path.abspath(dst)), exist_ok=True)
    with open(dst, 'wb') as f:
        f.write(data)
    sha = hashlib.sha256(data).hexdigest()
    print(f'patched {dst} ({len(data):,} bytes)')
    print(f'  VA {PATCH_VA:#x} -> file offset {patch_off:#x}: {ORIG_BYTES.hex(" ")} -> {PATCH_BYTES.hex(" ")}')
    print(f'  sha256: {sha}')


if __name__ == '__main__':
    main(sys.argv[1:])
