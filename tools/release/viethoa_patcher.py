#!/usr/bin/env python3
"""GTA VI (PS5, PPSA38500 01.002.001) - công cụ cài Việt hoá.

Chỉ cần Python 3.8+ (không cần cài thêm thư viện). Bản vá (.vipatch) KHÔNG chứa file game: nó đọc file gốc
trong bản dump của chính bạn và ghi ra file đã Việt hoá.

Lệnh:
  status  --patch P.vipatch --game DUMP
      Cho biết từng file trong bản dump là bản gốc, đã Việt hoá (version nào) hay không nhận ra.

  apply   --patch P.vipatch --game DUMP --out THU_MUC
      Ghi các file đã Việt hoá vào THU_MUC/game/ (giữ nguyên đường dẫn trong game), DUMP không bị động tới.
      THU_MUC/game/ dùng luôn làm nguồn cho lệnh export (gói Update pkg).

  apply   --patch P.vipatch --game DUMP --in-place [--keep-backup]
      Vá thẳng vào thư mục dump (cho ai chạy game từ thư mục dump). Mỗi file được ghi ra file tạm rồi mới
      thay thế, nên cần trống thêm dung lượng bằng file lớn nhất (~29 GB). --keep-backup giữ file gốc *.orig.

  status  --patch P.vipatch --pkg GOC.pkg --fpkg-cli fpkg-cli.exe
      Như trên nhưng đọc thẳng từ gói game gốc .pkg (kiểm kích thước file + eboot.bin).

  export  --patch P.vipatch (--game DUMP | --pkg GOC.pkg) --out THU_MUC --fpkg-cli fpkg-cli.exe
          [--base-pkg GOC.pkg] [--ref PKG_REMASTERED_TRUOC] [--temp THU_MUC_TAM] [--work DIR] [--keep-src]
      Tạo gói Update pkg mang đúng version Việt hoá (vd 01.025.000) bằng PSVIETHOA FPKG Builder (fpkg-cli).
      --pkg: chỉ cần gói game gốc. Vì gói đầy đủ đi kèm (.remastered.pkg) cần mọi file game, công cụ giải nén
      TOÀN BỘ game (~540 GB) vào --work (mặc định THU_MUC/_goc), build, rồi xoá (--keep-src để giữ làm dump).
      --game: dùng bản dump có sẵn (nhanh, không cần thêm chỗ), cần thêm --base-pkg cho lần đầu.
      Lần đầu: tham chiếu gói game gốc. Giữ lại .remastered.pkg + .gp5 làm mốc: lần cập nhật
      Việt hoá sau, export với --ref <.remastered.pkg của lần trước> để ra gói cài NỐI TIẾP lên bản đang có.
      THU_MUC/viethoa_version.json ghi lại mốc này; lần sau nếu không ghi --ref, công cụ tự dùng mốc đã ghi.

Sau khi cài: KHỞI ĐỘNG LẠI PS5, vào game đặt ngôn ngữ = English.
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import time
import zipfile

FORMAT = 'viethoa-patch/1'
CHUNK = 4 << 20
FP_SAMPLES = 16
FP_LEN = 1 << 16


# ---------------------------------------------------------------- shared helpers (also used by make_vipatch.py)

def quick_fp(path):
    """Fast fingerprint: size + 16 samples of 64 KiB spread over the file."""
    size = os.path.getsize(path)
    h = hashlib.sha256(struct.pack('<Q', size))
    with open(path, 'rb') as f:
        for k in range(FP_SAMPLES):
            off = 0 if size <= FP_LEN else k * (size - FP_LEN) // (FP_SAMPLES - 1)
            f.seek(off)
            h.update(f.read(FP_LEN))
    return h.hexdigest()


def self_segments(data_head, path=None):
    """PS5 SELF: {segment index: (file offset, size)} of the plaintext 'blocked' segments."""
    if data_head[:4] not in (b'\x54\x14\xf5\xee', b'\x4f\x15\x3d\x1d'):
        raise PatchError(f'{path or "eboot.bin"} không phải file SELF của PS5 (cần eboot.bin đã giải mã từ bản dump)')
    nent, = struct.unpack_from('<H', data_head, 0x18)
    segs = {}
    for i in range(nent):
        props, off, fsz, _msz = struct.unpack_from('<QQQQ', data_head, 0x20 + i * 0x20)
        if props & 0x800:
            if props & 0xA:
                raise PatchError('eboot.bin còn mã hoá/nén (cần bản dump đã giải mã - fSELF)')
            segs[(props >> 20) & 0xFFFF] = (off, fsz)
    return segs


def human(n):
    for unit in ('B', 'KiB', 'MiB', 'GiB'):
        if n < 1024 or unit == 'GiB':
            return f'{n:.1f} {unit}' if unit != 'B' else f'{n} B'
        n /= 1024


class PatchError(Exception):
    pass


# ---------------------------------------------------------------- GUI hooks / external tool

CANCEL = None      # threading.Event set by the GUI to stop the current job
TOOL_LINE = None   # callback(text, is_progress) for fpkg-cli output; None = pass through to the console
ANSI = re.compile(r'\x1b\[[0-9;?]*[A-Za-z]')
NO_WINDOW = getattr(subprocess, 'CREATE_NO_WINDOW', 0)


def check_cancel():
    if CANCEL is not None and CANCEL.is_set():
        raise PatchError('đã huỷ')


def _kill_tree(p):
    if os.name == 'nt':
        subprocess.run(['taskkill', '/T', '/F', '/PID', str(p.pid)], capture_output=True, creationflags=NO_WINDOW)
    else:
        p.kill()


def run_tool(cmd):
    """Run fpkg-cli. Console: inherit stdout. GUI: stream lines (progress bars separately) to TOOL_LINE."""
    check_cancel()
    if TOOL_LINE is None:
        return subprocess.run(cmd).returncode
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                         creationflags=NO_WINDOW)
    buf = b''
    try:
        while True:
            b = p.stdout.read1(65536)
            if not b:
                break
            buf += b
            *lines, buf = re.split(rb'\r\n|\r|\n', buf)
            for ln in lines:
                t = ANSI.sub('', ln.decode('utf-8', 'replace')).rstrip()
                if t:
                    TOOL_LINE(t, t.startswith('[') and '%' in t)
            if CANCEL is not None and CANCEL.is_set():
                _kill_tree(p)
                raise PatchError('đã huỷ')
        if buf.strip():
            TOOL_LINE(ANSI.sub('', buf.decode('utf-8', 'replace')).rstrip(), False)
    finally:
        if p.poll() is None and CANCEL is not None and CANCEL.is_set():
            _kill_tree(p)
    return p.wait()


def tool_output(cmd):
    r = subprocess.run(cmd, capture_output=True, stdin=subprocess.DEVNULL, creationflags=NO_WINDOW)
    return r.returncode, ANSI.sub('', r.stdout.decode('utf-8', 'replace') + r.stderr.decode('utf-8', 'replace'))


def pkg_list_sizes(fpkg, pkg, paths):
    """{path: size} of the given files inside a .pkg (fpkg-cli pkg-list)."""
    cmd = [fpkg, 'pkg-list', pkg]
    for p in paths:
        cmd += ['--include', p]
    rc, out = tool_output(cmd)
    if rc != 0:
        raise PatchError(f'fpkg-cli không đọc được gói {pkg}:\n{out.strip()[-800:]}')
    sizes = {}
    for ln in out.splitlines():
        m = re.match(r'^\s*([\d,.]+)\s+\S+\s+(\S.*?)\s*$', ln)
        if m and m.group(2) in paths:
            sizes[m.group(2)] = int(re.sub(r'[,.]', '', m.group(1)))
    return sizes


def pkg_total_size(fpkg, pkg):
    """Total size of all files inside a .pkg (fpkg-cli pkg-list summary line '... (N byte)')."""
    rc, out = tool_output([fpkg, 'pkg-list', pkg])
    if rc != 0:
        raise PatchError(f'fpkg-cli không đọc được gói {pkg}:\n{out.strip()[-800:]}')
    m = re.search(r'files?\s*·.*\(([\d,.]+)\s*byte', out)
    if not m:
        raise PatchError('không đọc được tổng dung lượng trong gói')
    return int(re.sub(r'[,.]', '', m.group(1)))


def pkg_extract(fpkg, pkg, dst, paths=None, temp=None):
    """Extract `paths` (all files when None) + sce_sys from a .pkg into dst."""
    os.makedirs(dst, exist_ok=True)
    cmd = [fpkg, 'pkg-extract', pkg, '--output', dst]
    for p in paths or ():
        cmd += ['--include', p]
    if temp:
        cmd += ['--temp', temp]
    what = f'{len(paths)} file' if paths else 'TOÀN BỘ game'
    print(f'Giải nén {what} từ {pkg} -> {dst}', flush=True)
    if run_tool(cmd) != 0:
        raise PatchError('fpkg-cli giải nén gói thất bại (xem log ở trên)')


def drive_of(path):
    path = os.path.abspath(path)
    d = os.path.splitdrive(path)[0]
    return (d or '/').upper()


def existing_parent(path):
    path = os.path.abspath(path)
    while not os.path.exists(path):
        parent = os.path.dirname(path)
        if parent == path:
            break
        path = parent
    return path


def read_param(folder):
    try:
        return json.load(open(os.path.join(folder, 'sce_sys', 'param.json'), encoding='utf-8'))
    except (OSError, ValueError):
        return {}


# ---------------------------------------------------------------- patch file

class Patch:
    def __init__(self, path):
        self.path = path
        self.zf = zipfile.ZipFile(path)
        self.m = json.loads(self.zf.read('manifest.json').decode('utf-8'))
        if self.m.get('format') != FORMAT:
            raise PatchError(f'{path}: định dạng bản vá không hỗ trợ ({self.m.get("format")})')
        self.version = self.m['version']

    def files(self):
        return self.m['files']


def file_state(fs, game):
    """'orig' / 'patched' / 'missing' / 'unknown' for one manifest file entry."""
    p = os.path.join(game, *fs['path'].split('/'))
    if not os.path.isfile(p):
        return 'missing', p
    if fs['kind'] == 'ops':
        if os.path.getsize(p) == fs['tgt_size'] and quick_fp(p) == fs['tgt_fp']:
            return 'patched', p
        if os.path.getsize(p) == fs['src_size'] and quick_fp(p) == fs['src_fp']:
            return 'orig', p
        return 'unknown', p
    with open(p, 'rb') as f:
        head = f.read(0x10000)
        segs = self_segments(head, p)
        old = new = 0
        for pt in fs['patches']:
            if pt['seg'] not in segs:
                return 'unknown', p
            f.seek(segs[pt['seg']][0] + pt['off'])
            b = f.read(len(pt['old']) // 2).hex()
            old += b == pt['old']
            new += b == pt['new']
    n = len(fs['patches'])
    return ('orig' if old == n else 'patched' if new == n else 'unknown'), p


LABEL = {'orig': 'bản gốc {gv}', 'patched': 'ĐÃ Việt hoá {v}', 'missing': 'KHÔNG CÓ FILE', 'unknown': 'không nhận ra'}


def cmd_status(a):
    """Prints a report; returns True when the source is a usable original."""
    pt = Patch(a.patch)
    print(f'Bản vá: Việt hoá {pt.version} cho {pt.m["content_id"]} {pt.m["game_version"]}')
    if getattr(a, 'pkg', None):
        return status_pkg(pt, a)
    ok = True
    for fs in pt.files():
        st, _p = file_state(fs, a.game)
        ok &= st == 'orig'
        print(f'  {fs["path"]:58} {LABEL[st].format(gv=pt.m["game_version"], v=pt.version)}')
    prm = read_param(a.game)
    if prm:
        print(f'  param.json: {prm.get("contentId")} version {prm.get("contentVersion")}')
    return ok


def status_pkg(pt, a):
    """Check a .pkg cheaply: sizes of the files to patch (pkg-list) + eboot.bin and param.json (extracted, ~190 MB)."""
    import tempfile
    if not a.fpkg_cli:
        raise PatchError('cần fpkg-cli để đọc gói .pkg')
    paths = [fs['path'] for fs in pt.files()]
    sizes = pkg_list_sizes(a.fpkg_cli, a.pkg, paths)
    ok = True
    tmp = tempfile.mkdtemp(prefix='viethoa_', dir=a.temp or None)
    try:
        selfs = [fs['path'] for fs in pt.files() if fs['kind'] == 'self']
        if selfs:
            rc, out = tool_output([a.fpkg_cli, 'pkg-extract', a.pkg, '--output', tmp] +
                                  sum([['--include', p] for p in selfs], []))
            if rc != 0:
                raise PatchError(f'fpkg-cli không giải nén được eboot.bin:\n{out.strip()[-800:]}')
        for fs in pt.files():
            if fs['path'] not in sizes:
                st = 'missing'
            elif fs['kind'] == 'ops':
                st = 'orig' if sizes[fs['path']] == fs['src_size'] else \
                     'patched' if sizes[fs['path']] == fs['tgt_size'] else 'unknown'
            else:
                st = file_state(fs, tmp)[0]
            ok &= st == 'orig'
            note = ' (đúng kích thước)' if fs['kind'] == 'ops' and st == 'orig' else ''
            print(f'  {fs["path"]:58} {LABEL[st].format(gv=pt.m["game_version"], v=pt.version)}{note}')
        prm = read_param(tmp)
        if prm:
            print(f'  param.json: {prm.get("contentId")} version {prm.get("contentVersion")}')
            if prm.get('contentId') != pt.m['content_id']:
                print(f'  -> gói này là {prm.get("contentId")}, bản vá dành cho {pt.m["content_id"]}')
                ok = False
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return ok


# ---------------------------------------------------------------- apply

def apply_ops(fs, src_path, dst_path, zf):
    """Rebuild one file from the user's original + the patch ops; verifies size and sha256 on the fly."""
    h = hashlib.sha256()
    done, last, t0 = 0, 0, time.time()
    total = fs['tgt_size']
    with open(src_path, 'rb') as src, open(dst_path, 'wb') as out, zf.open(fs['data_member']) as lit:
        def emit(b):
            nonlocal done, last
            out.write(b)
            h.update(b)
            done += len(b)
            if done - last >= (1 << 30) or done == total:
                last = done
                check_cancel()
                el = time.time() - t0
                print(f'    {human(done)} / {human(total)}  ({done * 100 // total}%, {el:.0f}s)', flush=True)

        for op in fs['ops']:
            kind = op[0]
            if kind == 'c':
                off, n = op[1], op[2]
                src.seek(off)
                while n:
                    b = src.read(min(n, CHUNK))
                    if not b:
                        raise PatchError(f'{src_path}: file gốc ngắn hơn dự kiến')
                    emit(b)
                    n -= len(b)
            elif kind == 'z':
                n = op[1]
                while n:
                    k = min(n, CHUNK)
                    emit(bytes(k))
                    n -= k
            elif kind == 'd':
                n = op[1]
                while n:
                    b = lit.read(min(n, CHUNK))
                    if not b:
                        raise PatchError('bản vá bị hỏng (thiếu dữ liệu)')
                    emit(b)
                    n -= len(b)
            else:
                raise PatchError(f'thao tác lạ trong bản vá: {kind}')
    if done != total or h.hexdigest() != fs['tgt_sha256']:
        os.remove(dst_path)
        raise PatchError(f'{fs["path"]}: kết quả sai checksum (file gốc không đúng bản {fs.get("game_version", "")}?)')


def apply_self(fs, src_path, dst_path):
    shutil.copyfile(src_path, dst_path)
    with open(dst_path, 'r+b') as f:
        segs = self_segments(f.read(0x10000), src_path)
        for pt in fs['patches']:
            if pt['seg'] not in segs:
                raise PatchError(f'eboot.bin: không có segment {pt["seg"]}')
            o = segs[pt['seg']][0] + pt['off']
            f.seek(o)
            got = f.read(len(pt['old']) // 2).hex()
            if got != pt['old']:
                f.close()
                os.remove(dst_path)
                raise PatchError(f'eboot.bin: byte gốc không khớp tại {o:#x} (sai version game?)')
            f.seek(o)
            f.write(bytes.fromhex(pt['new']))


def apply_one(fs, src_path, dst_path, zf):
    try:
        if fs['kind'] == 'ops':
            apply_ops(fs, src_path, dst_path, zf)
        else:
            apply_self(fs, src_path, dst_path)
    except BaseException:
        if os.path.isfile(dst_path):
            os.remove(dst_path)     # never leave a half-written file behind
        raise


def free_space(path):
    return shutil.disk_usage(path).free


def write_state(path, pt, extra=None):
    st = {'viethoa_version': pt.version, 'content_id': pt.m['content_id'], 'game_version': pt.m['game_version'],
          'files': [fs['path'] for fs in pt.files()], 'updated': time.strftime('%Y-%m-%d %H:%M:%S')}
    if os.path.isfile(path):
        old = json.load(open(path, encoding='utf-8'))
        st['exports'] = old.get('exports', [])
    if extra:
        st.setdefault('exports', []).append(extra)
    json.dump(st, open(path, 'w', encoding='utf-8'), ensure_ascii=False, indent=2)


def check_states(pt, game, allow_patched):
    states = []
    for fs in pt.files():
        st, p = file_state(fs, game)
        states.append((fs, st, p))
        if st == 'missing':
            raise PatchError(f'thiếu file: {p}')
        if st == 'unknown':
            raise PatchError(f'{p}: không phải bản gốc {pt.m["game_version"]} (hoặc đã bị sửa) - không vá được')
        if st == 'patched' and not allow_patched:
            raise PatchError(f'{p}: đã là bản Việt hoá - hãy dùng bản dump GỐC')
    return states


def cmd_apply(a):
    pt = Patch(a.patch)
    game = os.path.abspath(a.game)
    dest = game if a.in_place else os.path.join(os.path.abspath(a.out), 'game')
    print(f'Việt hoá {pt.version}: bản gốc {game} -> ghi vào {dest}')
    if a.in_place:
        states = check_states(pt, game, allow_patched=True)
        for fs, st, p in states:
            if st == 'patched':
                print(f'  {fs["path"]}: đã Việt hoá, bỏ qua')
                continue
            need = fs.get('tgt_size', os.path.getsize(p)) + (1 << 20)
            if free_space(os.path.dirname(p)) < need:
                raise PatchError(f'không đủ chỗ trống để ghi {fs["path"]} (cần {human(need)})')
            tmp = p + '.viethoa.tmp'
            print(f'  {fs["path"]} ...', flush=True)
            apply_one(fs, p, tmp, pt.zf)
            if a.keep_backup:
                os.replace(p, p + '.orig')
            else:
                os.remove(p)
            os.replace(tmp, p)
        write_state(os.path.join(game, 'viethoa_version.json'), pt)
        print('Xong. Khởi động lại PS5, vào game đặt ngôn ngữ = English.')
        return
    out = os.path.abspath(a.out)
    stage = os.path.join(out, 'game')
    try:
        nested = os.path.commonpath([stage, game]) in (stage, game)
    except ValueError:  # khác ổ đĩa
        nested = False
    if nested:
        raise PatchError('--out phải là thư mục riêng, không nằm trong/chứa thư mục game')
    states = check_states(pt, game, allow_patched=False)
    os.makedirs(stage, exist_ok=True)
    need = sum(fs.get('tgt_size', os.path.getsize(p)) for fs, _st, p in states)
    if free_space(stage) < need:
        raise PatchError(f'không đủ chỗ trống ở {stage} (cần {human(need)})')
    for fs, _st, p in states:
        dst = os.path.join(stage, *fs['path'].split('/'))
        if os.path.isfile(dst) and file_state(fs, stage)[0] == 'patched':
            print(f'  {fs["path"]}: đã có bản Việt hoá {pt.version} ở thư mục ra, bỏ qua')
            continue
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        print(f'  {fs["path"]} ...', flush=True)
        apply_one(fs, p, dst, pt.zf)
    write_state(os.path.join(out, 'viethoa_version.json'), pt)
    print(f'Xong: các file đã Việt hoá ở {stage}')


# ---------------------------------------------------------------- export (Update pkg via fpkg-cli)

def previous_export(out, version):
    """Last export recorded in OUT/viethoa_version.json with another version whose .remastered.pkg still exists."""
    try:
        state = json.load(open(os.path.join(out, 'viethoa_version.json'), encoding='utf-8'))
    except (OSError, ValueError):
        return None
    prev = [e for e in state.get('exports', []) if e.get('remastered') and os.path.isfile(e['remastered'])
            and e.get('version') != version]
    return prev[-1] if prev else None


def pick_ref(a, pt, out):
    """(reference package, what the new Update installs on top of)."""
    if a.ref:
        return a.ref, 'bản ứng với mốc ' + os.path.basename(a.ref)
    prev = previous_export(out, pt.version)
    if prev:
        return prev['remastered'], 'bản Việt hoá ' + prev['version']
    return (a.base_pkg or getattr(a, 'pkg', None)), 'game gốc ' + pt.m.get('game_version', '')


FULL_MARK = '.viethoa_full_extract.json'     # written when the full extraction finished
START_MARK = '.viethoa_extract_started'      # written into an extraction folder we created (safe to delete)
EXTRACT_DIR = 'GTA6_VIETHOA_giai_nen'


def full_extract_ok(src, pkg, pt):
    """True when src holds a complete extraction of this pkg (marker written after pkg-extract succeeded)."""
    try:
        mk = json.load(open(os.path.join(src, FULL_MARK), encoding='utf-8'))
    except (OSError, ValueError):
        return False
    return (mk.get('pkg_size') == os.path.getsize(pkg) and
            all(file_state(fs, src)[0] == 'orig' for fs in pt.files()))


def cmd_export(a):
    pt = Patch(a.patch)
    out = os.path.abspath(a.out)
    os.makedirs(out, exist_ok=True)
    stage = os.path.join(out, 'game')
    pkg_dir = os.path.join(out, 'pkg_' + pt.version)
    from_pkg = bool(getattr(a, 'pkg', None))
    if from_pkg:
        a.pkg = os.path.abspath(a.pkg)
    ref, on_top = pick_ref(a, pt, out)
    if not ref or not os.path.isfile(ref):
        raise PatchError('cần gói game gốc .pkg (--pkg / --base-pkg) hoặc --ref (.remastered.pkg lần export trước)')
    ref = os.path.abspath(ref)
    if os.path.dirname(ref) == pkg_dir:
        raise PatchError(f'mốc {ref} nằm trong thư mục sẽ bị ghi đè {pkg_dir}')
    if not a.fpkg_cli or not os.path.isfile(a.fpkg_cli):
        raise PatchError(f'không thấy fpkg-cli: {a.fpkg_cli}')

    # The companion .remastered.pkg is a FULL game package, so fpkg-cli must read every game file from a folder
    # (--sdk-base-folder). From a .pkg we therefore extract the whole game first (into --work, default OUT/_goc),
    # then build exactly like from a dump, then delete the extraction (unless --keep-src).
    work = getattr(a, 'work', None)
    src = (os.path.join(os.path.abspath(work), EXTRACT_DIR) if work else os.path.join(out, '_goc')) if from_pkg else None
    src_ok = from_pkg and full_extract_ok(src, a.pkg, pt)
    tgt = sum(fs.get('tgt_size', 0) or 0 for fs in pt.files())
    stage_done = os.path.isdir(stage) and all(file_state(fs, stage)[0] == 'patched' for fs in pt.files())
    old = [os.path.join(pkg_dir, f) for f in os.listdir(pkg_dir)] if os.path.isdir(pkg_dir) else []
    reclaim = sum(os.path.getsize(f) for f in old if os.path.isfile(f))
    needs = {}

    def need(path, n):
        d = drive_of(path)
        needs[d] = (needs.get(d, (path, 0))[0], needs.get(d, (path, 0))[1] + n)

    if from_pkg and not src_ok:
        need(src, pkg_total_size(a.fpkg_cli, a.pkg) + (1 << 30))
    need(out, (0 if stage_done else tgt) + os.path.getsize(ref) + (4 << 30) - reclaim)
    for d, (path, n) in needs.items():
        free = free_space(existing_parent(path))
        print(f'Ổ {d} cần trống khoảng {human(max(n, 0))}, đang trống {human(free)}', flush=True)
        if free < n:
            raise PatchError(f'không đủ chỗ trống ở ổ {d} ({path}): cần khoảng {human(n)}, còn {human(free)}.'
                             + ('\nTừ gói .pkg phải giải nén toàn bộ game (~540 GB) - chọn thư mục giải nén ở ổ '
                                'khác, hoặc dùng thư mục dump nếu đã có.' if from_pkg else ''))

    if from_pkg:
        a.game = src
        if src_ok:
            print(f'Dùng lại bản giải nén có sẵn ở {src}', flush=True)
        else:
            if os.path.isdir(src) and os.listdir(src):
                if not os.path.isfile(os.path.join(src, START_MARK)):
                    raise PatchError(f'{src} đã có dữ liệu không do công cụ này tạo - hãy chọn thư mục giải nén khác')
                print(f'Xoá bản giải nén dở dang ở {src}', flush=True)
                shutil.rmtree(src)
            os.makedirs(src, exist_ok=True)
            open(os.path.join(src, START_MARK), 'w').close()
            pkg_extract(a.fpkg_cli, a.pkg, src, None, a.temp)
            json.dump({'pkg': a.pkg, 'pkg_size': os.path.getsize(a.pkg), 'time': time.strftime('%Y-%m-%d %H:%M:%S')},
                      open(os.path.join(src, FULL_MARK), 'w', encoding='utf-8'))
    if not stage_done:
        a.in_place = False
        cmd_apply(a)
    else:
        check_states(pt, a.game, allow_patched=False)
        print(f'Các file đã Việt hoá {pt.version} có sẵn ở {stage}, bỏ qua bước vá', flush=True)
    for f in old:   # previous build of this same version: replaced by this one
        if os.path.isfile(f):
            os.remove(f)
        elif os.path.isdir(f):
            shutil.rmtree(f)
    os.makedirs(pkg_dir, exist_ok=True)
    cmd = [a.fpkg_cli, 'build', '--source', stage, '--output', pkg_dir, '--version', pt.version,
           '--sdk-reference', ref, '--sdk-base-folder', os.path.abspath(a.game),
           '--sdk-patch-output', 'both', '--sdk-keep-intermediate', '--overwrite', '--lang', 'vi']
    if a.temp:
        cmd += ['--temp', a.temp]
    print('Mốc tham chiếu:', ref)
    print('Chạy:', ' '.join(f'"{c}"' if ' ' in c else c for c in cmd), flush=True)
    rc = run_tool(cmd)
    if rc != 0:
        if from_pkg:
            print(f'(Giữ bản giải nén ở {src} để chạy lại không phải giải nén lại; xoá tay nếu không cần.)')
        raise PatchError(f'fpkg-cli lỗi (mã {rc}) - xem log ở trên')
    upd = [f for f in os.listdir(pkg_dir) if f.startswith('UPDATE_') and f.endswith('.pkg')]
    rem = [f for f in os.listdir(pkg_dir) if f.endswith('.remastered.pkg')]
    if not upd:
        raise PatchError(f'fpkg-cli chạy xong nhưng không thấy gói UPDATE_*.pkg trong {pkg_dir}')
    rec = {'version': pt.version, 'ref': ref, 'installs_on': on_top, 'built': time.strftime('%Y-%m-%d %H:%M:%S'),
           'update_pkg': os.path.join(pkg_dir, upd[0]),
           'remastered': os.path.join(pkg_dir, rem[0]) if rem else None}
    write_state(os.path.join(out, 'viethoa_version.json'), pt, rec)
    if from_pkg and not getattr(a, 'keep_src', False) and os.path.isfile(os.path.join(src, START_MARK)):
        print(f'Xoá bản giải nén tạm {src}', flush=True)
        shutil.rmtree(src, ignore_errors=True)
    print(f'\nXong. Gói để cài lên PS5 (cài lên {on_top}):', rec['update_pkg'])
    print('Mốc cho lần cập nhật Việt hoá sau (GIỮ LẠI file này):', rec['remastered'])
    print('Sau khi cài: khởi động lại PS5, vào game đặt ngôn ngữ = English.')
    return rec


def main(argv=None):
    for st in (sys.stdout, sys.stderr):
        try:
            st.reconfigure(encoding='utf-8', errors='replace')
        except Exception:
            pass
    ap = argparse.ArgumentParser(description='Công cụ cài Việt hoá GTA VI (PS5)',
                                 formatter_class=argparse.RawDescriptionHelpFormatter, epilog=__doc__)
    sub = ap.add_subparsers(dest='cmd', required=True)
    s = sub.add_parser('status', help='kiểm tra bản dump hoặc gói .pkg')
    s.add_argument('--patch', required=True)
    g = s.add_mutually_exclusive_group(required=True)
    g.add_argument('--game', help='thư mục game (bản dump, có eboot.bin)')
    g.add_argument('--pkg', help='gói game gốc .pkg (cần --fpkg-cli)')
    s.add_argument('--fpkg-cli')
    s.add_argument('--temp')
    s = sub.add_parser('apply', help='vá Việt hoá')
    s.add_argument('--patch', required=True)
    s.add_argument('--game', required=True)
    g = s.add_mutually_exclusive_group(required=True)
    g.add_argument('--out', help='thư mục ghi file đã Việt hoá (không động tới bản dump)')
    g.add_argument('--in-place', action='store_true', help='vá thẳng vào bản dump')
    s.add_argument('--keep-backup', action='store_true', help='--in-place: giữ file gốc *.orig')
    s = sub.add_parser('export', help='vá + tạo gói Update pkg mang version Việt hoá')
    s.add_argument('--patch', required=True)
    g = s.add_mutually_exclusive_group(required=True)
    g.add_argument('--game', help='bản dump gốc (thư mục)')
    g.add_argument('--pkg', help='gói game gốc .pkg (tự giải nén các file cần vá)')
    s.add_argument('--out', required=True)
    s.add_argument('--fpkg-cli', required=True, help='đường dẫn fpkg-cli.exe (PSVIETHOA FPKG Builder)')
    s.add_argument('--base-pkg', help='gói game gốc .pkg (lần export đầu tiên, khi dùng --game)')
    s.add_argument('--ref', help='.remastered.pkg của lần export trước (cập nhật nối tiếp)')
    s.add_argument('--temp', help='thư mục tạm cho fpkg-cli')
    s.add_argument('--work', help='--pkg: nơi tạo thư mục giải nén toàn bộ game (~540 GB, mặc định OUT/_goc)')
    s.add_argument('--keep-src', action='store_true', help='--pkg: giữ bản giải nén (dùng làm dump cho lần sau)')
    a = ap.parse_args(argv)
    try:
        {'status': cmd_status, 'apply': cmd_apply, 'export': cmd_export}[a.cmd](a)
    except PatchError as e:
        print('LỖI:', e, file=sys.stderr)
        sys.exit(2)


if __name__ == '__main__':
    main()
