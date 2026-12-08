"""GTA VI (PS5) Việt hoá - giao diện cửa sổ cho viethoa_patcher.

Mở lên, chọn gói game gốc .pkg (hoặc thư mục dump), chọn thư mục xuất, bấm "Xuất gói Update".
Đóng gói thành 1 file .exe (có nhúng sẵn bản vá) bằng build_exe.py.
"""
import glob
import json
import os
import queue
import re
import subprocess
import sys
import threading
import traceback
import types

import tkinter as tk
from tkinter import filedialog, messagebox, ttk

import viethoa_patcher as vp

APP = 'GTA VI Việt hoá'
FROZEN = getattr(sys, 'frozen', False)
HERE = os.path.dirname(sys.executable if FROZEN else os.path.abspath(__file__))
BUNDLE = getattr(sys, '_MEIPASS', HERE)
CFG = os.path.join(os.environ.get('APPDATA') or os.path.expanduser('~'), 'GTA6_VIETHOA', 'gui.json')
FPKG_CANDIDATES = [
    os.path.join(HERE, 'fpkg-cli', 'fpkg-cli.exe'),
    os.path.join(HERE, 'fpkg-cli.exe'),
    os.path.join(os.environ.get('ProgramFiles', r'C:\Program Files'), 'PSVIETHOA FPKG Builder', 'fpkg-cli',
                 'fpkg-cli.exe'),
    os.path.join(os.environ.get('ProgramFiles(x86)', r'C:\Program Files (x86)'), 'PSVIETHOA FPKG Builder',
                 'fpkg-cli', 'fpkg-cli.exe'),
]
PCT = re.compile(r'(\d{1,3}(?:\.\d+)?)%')


def vkey(v):
    return tuple(int(x) for x in re.findall(r'\d+', v))


def find_patches():
    found = {}
    for d in (HERE, BUNDLE):
        for p in glob.glob(os.path.join(d, '*.vipatch')):
            try:
                found[vp.Patch(p).version] = p
            except Exception:
                pass
    return [found[v] for v in sorted(found, key=vkey, reverse=True)]


def find_fpkg():
    for c in FPKG_CANDIDATES:
        if os.path.isfile(c):
            return c
    import shutil
    return shutil.which('fpkg-cli') or ''


def load_cfg():
    try:
        return json.load(open(CFG, encoding='utf-8'))
    except (OSError, ValueError):
        return {}


def save_cfg(d):
    try:
        os.makedirs(os.path.dirname(CFG), exist_ok=True)
        json.dump(d, open(CFG, 'w', encoding='utf-8'), ensure_ascii=False, indent=2)
    except OSError:
        pass


class QueueWriter:
    def __init__(self, q):
        self.q = q
        self.buf = ''

    def write(self, s):
        self.buf += s
        while '\n' in self.buf:
            line, self.buf = self.buf.split('\n', 1)
            self.q.put(('out', line))
        return len(s)

    def flush(self):
        if self.buf:
            self.q.put(('out', self.buf))
            self.buf = ''


class App:
    def __init__(self, root):
        self.root = root
        self.q = queue.Queue()
        self.worker = None
        self.cfg = load_cfg()
        self.patches = find_patches()
        self.patch = None

        root.title(APP)
        root.minsize(760, 560)
        style = ttk.Style()
        if 'vista' in style.theme_names():
            style.theme_use('vista')
        style.configure('Big.TButton', font=('Segoe UI', 11, 'bold'), padding=(14, 8))
        style.configure('Head.TLabel', font=('Segoe UI', 15, 'bold'))
        style.configure('Dim.TLabel', foreground='#555')
        style.configure('Warn.TLabel', foreground='#b45309')
        style.configure('Ok.TLabel', foreground='#15803d')

        top = ttk.Frame(root, padding=14)
        top.pack(fill='both', expand=True)
        top.columnconfigure(1, weight=1)

        self.head = ttk.Label(top, style='Head.TLabel')
        self.head.grid(row=0, column=0, columnspan=4, sticky='w')
        self.sub = ttk.Label(top, style='Dim.TLabel')
        self.sub.grid(row=1, column=0, columnspan=3, sticky='w', pady=(0, 10))
        ttk.Button(top, text='Đổi bản vá…', command=self.pick_patch).grid(row=1, column=3, sticky='e')

        self.src = tk.StringVar(value=self.cfg.get('src', ''))
        self.out = tk.StringVar(value=self.cfg.get('out', ''))
        self.fpkg = tk.StringVar(value=self.cfg.get('fpkg') if os.path.isfile(self.cfg.get('fpkg', '')) else find_fpkg())
        self.base = tk.StringVar(value=self.cfg.get('base', ''))
        self.work = tk.StringVar(value=self.cfg.get('work', ''))
        self.keep = tk.BooleanVar(value=False)

        r = 2
        ttk.Label(top, text='Game gốc').grid(row=r, column=0, sticky='w', padx=(0, 8))
        ttk.Entry(top, textvariable=self.src).grid(row=r, column=1, sticky='ew')
        ttk.Button(top, text='File .pkg…', command=self.pick_pkg).grid(row=r, column=2, padx=(6, 0))
        ttk.Button(top, text='Thư mục dump…', command=self.pick_dump).grid(row=r, column=3, padx=(6, 0))
        r += 1
        self.src_info = ttk.Label(top, style='Dim.TLabel')
        self.src_info.grid(row=r, column=1, columnspan=3, sticky='w', pady=(2, 8))

        r += 1
        ttk.Label(top, text='Thư mục xuất').grid(row=r, column=0, sticky='w')
        ttk.Entry(top, textvariable=self.out).grid(row=r, column=1, sticky='ew')
        ttk.Button(top, text='Chọn…', command=self.pick_out).grid(row=r, column=2, padx=(6, 0))
        ttk.Button(top, text='Mở', command=self.open_out).grid(row=r, column=3, padx=(6, 0), sticky='w')
        r += 1
        self.out_info = ttk.Label(top, style='Dim.TLabel', wraplength=640, justify='left')
        self.out_info.grid(row=r, column=1, columnspan=3, sticky='w', pady=(2, 8))

        r += 1
        self.base_lbl = ttk.Label(top, text='Gói gốc .pkg')
        self.base_lbl.grid(row=r, column=0, sticky='w')
        self.base_ent = ttk.Entry(top, textvariable=self.base)
        self.base_ent.grid(row=r, column=1, sticky='ew')
        self.base_btn = ttk.Button(top, text='Chọn…', command=self.pick_base)
        self.base_btn.grid(row=r, column=2, padx=(6, 0))
        self.base_row = r

        r += 1
        self.work_lbl = ttk.Label(top, text='Thư mục giải nén')
        self.work_lbl.grid(row=r, column=0, sticky='w', pady=(8, 0))
        self.work_ent = ttk.Entry(top, textvariable=self.work)
        self.work_ent.grid(row=r, column=1, sticky='ew', pady=(8, 0))
        self.work_btn = ttk.Button(top, text='Chọn…', command=self.pick_work)
        self.work_btn.grid(row=r, column=2, padx=(6, 0), pady=(8, 0))
        self.keep_chk = ttk.Checkbutton(top, text='Giữ lại', variable=self.keep)
        self.keep_chk.grid(row=r, column=3, padx=(6, 0), pady=(8, 0), sticky='w')
        r += 1
        self.work_info = ttk.Label(top, style='Dim.TLabel', wraplength=640, justify='left')
        self.work_info.grid(row=r, column=1, columnspan=3, sticky='w', pady=(2, 0))

        r += 1
        ttk.Label(top, text='fpkg-cli.exe').grid(row=r, column=0, sticky='w', pady=(8, 0))
        ttk.Entry(top, textvariable=self.fpkg).grid(row=r, column=1, sticky='ew', pady=(8, 0))
        ttk.Button(top, text='Chọn…', command=self.pick_fpkg).grid(row=r, column=2, padx=(6, 0), pady=(8, 0))
        r += 1
        self.fpkg_info = ttk.Label(top, style='Dim.TLabel')
        self.fpkg_info.grid(row=r, column=1, columnspan=3, sticky='w', pady=(2, 10))

        r += 1
        bar = ttk.Frame(top)
        bar.grid(row=r, column=0, columnspan=4, sticky='ew', pady=(4, 8))
        self.b_export = ttk.Button(bar, text='Xuất gói Update', style='Big.TButton', command=self.do_export)
        self.b_export.pack(side='left')
        self.b_check = ttk.Button(bar, text='Kiểm tra game gốc', command=self.do_check)
        self.b_check.pack(side='left', padx=(10, 0))
        self.b_apply = ttk.Button(bar, text='Chỉ vá file (không tạo pkg)', command=self.do_apply)
        self.b_apply.pack(side='left', padx=(10, 0))
        self.b_cancel = ttk.Button(bar, text='Huỷ', command=self.do_cancel, state='disabled')
        self.b_cancel.pack(side='right')

        r += 1
        self.prog = ttk.Progressbar(top, mode='determinate', maximum=100)
        self.prog.grid(row=r, column=0, columnspan=4, sticky='ew')
        r += 1
        self.status = ttk.Label(top, text='Sẵn sàng.', style='Dim.TLabel')
        self.status.grid(row=r, column=0, columnspan=4, sticky='w', pady=(4, 6))

        r += 1
        top.rowconfigure(r, weight=1)
        lf = ttk.Frame(top)
        lf.grid(row=r, column=0, columnspan=4, sticky='nsew')
        self.log = tk.Text(lf, height=12, wrap='word', font=('Consolas', 9), state='disabled',
                           background='#fafafa', relief='solid', borderwidth=1)
        sb = ttk.Scrollbar(lf, command=self.log.yview)
        self.log.configure(yscrollcommand=sb.set)
        self.log.pack(side='left', fill='both', expand=True)
        sb.pack(side='right', fill='y')
        self.log.tag_configure('err', foreground='#b91c1c')
        self.log.tag_configure('ok', foreground='#15803d', font=('Consolas', 9, 'bold'))

        r += 1
        ttk.Label(top, style='Dim.TLabel', wraplength=720, justify='left',
                  text='Sau khi cài gói Update lên PS5: KHỞI ĐỘNG LẠI PS5, vào game đặt ngôn ngữ = English. '
                       'Giữ lại thư mục xuất (có .remastered.pkg) để lần cập nhật Việt hoá sau tạo gói cài nối tiếp.'
                  ).grid(row=r, column=0, columnspan=4, sticky='w', pady=(8, 0))

        for v in (self.src, self.out, self.fpkg, self.base, self.work):
            v.trace_add('write', lambda *_: self.refresh())
        self.set_patch(self.cfg.get('patch') if os.path.isfile(self.cfg.get('patch', '')) and
                       self.cfg.get('patch') in self.patches else (self.patches[0] if self.patches else None))
        root.protocol('WM_DELETE_WINDOW', self.on_close)
        root.after(100, self.pump)

    # ------------------------------------------------------------ state
    def set_patch(self, path):
        self.patch = None
        if path:
            try:
                self.patch = vp.Patch(path)
            except Exception as e:
                messagebox.showerror(APP, f'Không đọc được bản vá:\n{e}')
        if self.patch:
            m = self.patch.m
            self.head.configure(text=f'GTA VI Việt hoá {self.patch.version}')
            self.sub.configure(text=f'Dành cho {m["content_id"]}, game version {m["game_version"]}  ·  '
                                    f'{os.path.basename(self.patch.path)}')
        else:
            self.head.configure(text='GTA VI Việt hoá')
            self.sub.configure(text='Không có bản vá (.vipatch) - bấm "Đổi bản vá…"')
        self.refresh()

    def mode(self):
        s = self.src.get().strip().strip('"')
        if not s:
            return None
        if os.path.isdir(s):
            return 'dump'
        if os.path.isfile(s) and s.lower().endswith('.pkg'):
            return 'pkg'
        return 'bad'

    def refresh(self):
        m = self.mode()
        src = self.src.get().strip().strip('"')
        if m == 'pkg':
            self.src_info.configure(text=f'Gói .pkg, {vp.human(os.path.getsize(src))} - sẽ được giải nén toàn bộ '
                                         f'(tạm thời), gói này cũng là mốc cho gói Update.', style='Dim.TLabel')
        elif m == 'dump':
            ok = os.path.isfile(os.path.join(src, 'eboot.bin'))
            self.src_info.configure(text='Thư mục dump' + ('' if ok else ' - KHÔNG thấy eboot.bin trong thư mục này!'),
                                    style='Dim.TLabel' if ok else 'Warn.TLabel')
        elif m == 'bad':
            self.src_info.configure(text='Không thấy file .pkg / thư mục này.', style='Warn.TLabel')
        else:
            self.src_info.configure(text='Chọn gói game gốc .pkg (01.002.001) hoặc thư mục dump gốc.',
                                    style='Dim.TLabel')
        st = 'normal' if m == 'dump' else 'disabled'
        for w in (self.base_ent, self.base_btn):
            w.configure(state=st)
        self.base_lbl.configure(style='TLabel' if m == 'dump' else 'Dim.TLabel')
        st = 'normal' if m == 'pkg' else 'disabled'
        for w in (self.work_ent, self.work_btn, self.keep_chk):
            w.configure(state=st)
        self.work_lbl.configure(style='TLabel' if m == 'pkg' else 'Dim.TLabel')
        if m == 'pkg':
            w = self.work.get().strip().strip('"')
            where = os.path.join(w, vp.EXTRACT_DIR) if w else os.path.join(self.out.get().strip() or '<thư mục xuất>', '_goc')
            try:
                wfree = ' Ổ đó còn trống ' + vp.human(vp.free_space(vp.existing_parent(where))) + '.'
            except OSError:
                wfree = ''
            self.work_info.configure(
                text=f'Từ gói .pkg phải giải nén TOÀN BỘ game (~540 GB) vào {where}, xong sẽ tự xoá '
                     f'(tick "Giữ lại" để giữ làm bản dump cho lần cập nhật sau).{wfree} '
                     f'Có sẵn thư mục dump thì chọn dump sẽ nhanh và tốn ít chỗ hơn nhiều.', style='Warn.TLabel')
        else:
            self.work_info.configure(text='')

        out = self.out.get().strip().strip('"')
        if out and self.patch:
            prev = vp.previous_export(os.path.abspath(out), self.patch.version)
            try:
                free = vp.human(vp.free_space(out if os.path.isdir(out) else os.path.splitdrive(
                    os.path.abspath(out))[0] + os.sep))
            except OSError:
                free = '?'
            if prev:
                txt = (f'Có bản đã xuất trước: Việt hoá {prev["version"]} -> gói mới sẽ cài NỐI TIẾP lên bản đó '
                       f'(mốc {os.path.basename(prev["remastered"])}).')
            else:
                txt = (f'Lần đầu: gói Update sẽ cài lên game gốc {self.patch.m["game_version"]}. '
                       f'Ổ này cần trống khoảng 245 GB (gói Update ~1 GB + gói đầy đủ đi kèm ~207 GB + file đã vá ~30 GB).')
            self.out_info.configure(text=f'{txt}  Ổ đĩa còn trống: {free}.')
        else:
            self.out_info.configure(text='Thư mục chứa kết quả. Lần cập nhật sau hãy chọn lại ĐÚNG thư mục này.')

        f = self.fpkg.get().strip().strip('"')
        if f and os.path.isfile(f):
            self.fpkg_info.configure(text='PSVIETHOA FPKG Builder - dùng để giải nén .pkg và đóng gói Update.',
                                     style='Dim.TLabel')
        else:
            self.fpkg_info.configure(text='Chưa có fpkg-cli.exe: cài PSVIETHOA FPKG Builder rồi chọn file '
                                          'fpkg-cli\\fpkg-cli.exe trong thư mục cài.', style='Warn.TLabel')

    # ------------------------------------------------------------ pickers
    def pick_patch(self):
        p = filedialog.askopenfilename(title='Chọn bản vá', filetypes=[('Bản vá Việt hoá', '*.vipatch')])
        if p:
            self.set_patch(p)

    def pick_pkg(self):
        p = filedialog.askopenfilename(title='Chọn gói game gốc GTA VI 01.002.001',
                                       filetypes=[('Gói PS5', '*.pkg'), ('Tất cả', '*.*')])
        if p:
            self.src.set(os.path.normpath(p))
            self.suggest_out(p)

    def pick_dump(self):
        p = filedialog.askdirectory(title='Chọn thư mục dump gốc (có eboot.bin)')
        if p:
            self.src.set(os.path.normpath(p))
            self.suggest_out(p)

    def suggest_out(self, src):
        if not self.out.get().strip():
            self.out.set(os.path.join(os.path.dirname(os.path.normpath(src)), 'GTA6_VIETHOA'))

    def pick_out(self):
        p = filedialog.askdirectory(title='Chọn thư mục xuất')
        if p:
            self.out.set(os.path.normpath(p))

    def pick_base(self):
        p = filedialog.askopenfilename(title='Chọn gói game gốc .pkg', filetypes=[('Gói PS5', '*.pkg')])
        if p:
            self.base.set(os.path.normpath(p))

    def pick_work(self):
        p = filedialog.askdirectory(title='Chọn nơi giải nén tạm (cần ~540 GB trống)')
        if p:
            self.work.set(os.path.normpath(p))

    def pick_fpkg(self):
        p = filedialog.askopenfilename(title='Chọn fpkg-cli.exe', filetypes=[('fpkg-cli', 'fpkg-cli.exe'),
                                                                             ('Chương trình', '*.exe')])
        if p:
            self.fpkg.set(os.path.normpath(p))

    def open_out(self):
        out = self.out.get().strip().strip('"')
        if out and os.path.isdir(out):
            os.startfile(out)

    # ------------------------------------------------------------ jobs
    def args(self, need_out=True, need_fpkg=False):
        if not self.patch:
            raise vp.PatchError('chưa có bản vá (.vipatch)')
        m = self.mode()
        if m in (None, 'bad'):
            raise vp.PatchError('hãy chọn gói game gốc .pkg hoặc thư mục dump gốc')
        src = os.path.abspath(self.src.get().strip().strip('"'))
        fpkg = self.fpkg.get().strip().strip('"')
        if (need_fpkg or m == 'pkg') and not os.path.isfile(fpkg):
            raise vp.PatchError('chưa chọn fpkg-cli.exe (PSVIETHOA FPKG Builder)')
        out = os.path.abspath(self.out.get().strip().strip('"')) if self.out.get().strip() else ''
        if need_out:
            if not out:
                raise vp.PatchError('hãy chọn thư mục xuất')
            if m == 'dump':
                try:
                    nested = os.path.commonpath([out, src]) in (out, src)
                except ValueError:
                    nested = False
                if nested:
                    raise vp.PatchError('thư mục xuất phải nằm NGOÀI thư mục dump')
        base = self.base.get().strip().strip('"')
        a = types.SimpleNamespace(patch=self.patch.path, game=src if m == 'dump' else None,
                                  pkg=src if m == 'pkg' else None, out=out, fpkg_cli=fpkg or None,
                                  base_pkg=(base or None) if m == 'dump' else None, ref=None, temp=None,
                                  work=(self.work.get().strip().strip('"') or None) if m == 'pkg' else None,
                                  keep_src=bool(self.keep.get()), in_place=False, keep_backup=False)
        self.cfg.update(src=self.src.get(), out=self.out.get(), fpkg=fpkg, base=base, patch=self.patch.path,
                        work=self.work.get())
        save_cfg(self.cfg)
        return a

    def do_check(self):
        try:
            a = self.args(need_out=False)
        except vp.PatchError as e:
            return messagebox.showwarning(APP, str(e))
        self.start('Kiểm tra game gốc', lambda: vp.cmd_status(a), on_done=self.check_done)

    def check_done(self, ok):
        if ok:
            messagebox.showinfo(APP, 'Game gốc đúng bản cần vá. Có thể bấm "Xuất gói Update".')
        else:
            messagebox.showwarning(APP, 'Game gốc KHÔNG khớp bản vá này (sai version/khu vực hoặc đã bị sửa). '
                                        'Xem chi tiết trong log.')

    def do_apply(self):
        if self.mode() != 'dump':
            return messagebox.showinfo(APP, '"Chỉ vá file" dùng cho thư mục dump. Với gói .pkg hãy bấm "Xuất gói Update".')
        try:
            a = self.args()
        except vp.PatchError as e:
            return messagebox.showwarning(APP, str(e))
        self.start('Vá file', lambda: vp.cmd_apply(a),
                   on_done=lambda _r: messagebox.showinfo(
                       APP, f'Xong. Các file đã Việt hoá ở:\n{os.path.join(a.out, "game")}\n\n'
                            'Chép đè chúng vào thư mục game (giữ đường dẫn), rồi KHỞI ĐỘNG LẠI PS5 và đặt '
                            'ngôn ngữ game = English.'))

    def do_export(self):
        try:
            a = self.args(need_fpkg=True)
        except vp.PatchError as e:
            return messagebox.showwarning(APP, str(e))
        prev = vp.previous_export(a.out, self.patch.version)
        if a.game and not prev and not a.base_pkg:
            return messagebox.showwarning(APP, 'Lần xuất đầu tiên từ thư mục dump cần chọn thêm "Gói gốc .pkg" '
                                               '(gói game gốc 01.002.001) để làm mốc.')
        on_top = f'bản Việt hoá {prev["version"]} (đã xuất trước ở thư mục này)' if prev else \
            f'game gốc {self.patch.m["game_version"]}'
        extra = ('Nguồn là gói .pkg: sẽ giải nén toàn bộ game (~540 GB) trước, mất thêm thời gian '
                 '(tuỳ tốc độ ổ đĩa).\n\n' if a.pkg else '')
        if not messagebox.askokcancel(APP, f'Tạo gói Update Việt hoá {self.patch.version}, cài lên {on_top}.\n\n'
                                           f'Thư mục xuất: {a.out}\n\n'
                                           f'{extra}Mất khoảng 15-40 phút tuỳ máy. Bắt đầu?'):
            return
        self.start('Xuất gói Update', lambda: vp.cmd_export(a), on_done=self.export_done)

    def export_done(self, rec):
        self.refresh()
        if not rec:
            return
        msg = (f'Đã tạo gói Update Việt hoá {rec["version"]} (cài lên {rec["installs_on"]}):\n\n'
               f'{rec["update_pkg"]}\n\n'
               f'GIỮ LẠI file mốc cho lần cập nhật sau:\n{rec["remastered"]}\n\n'
               'Cài gói Update lên PS5 rồi KHỞI ĐỘNG LẠI PS5, vào game đặt ngôn ngữ = English.\n\n'
               'Mở thư mục chứa gói?')
        if messagebox.askyesno(APP, msg):
            subprocess.Popen(['explorer', '/select,', rec['update_pkg']])

    def do_cancel(self):
        if self.worker and vp.CANCEL is not None:
            if messagebox.askyesno(APP, 'Huỷ việc đang chạy?'):
                vp.CANCEL.set()
                self.status.configure(text='Đang huỷ…')

    def start(self, title, fn, on_done=None):
        if self.worker:
            return
        self.log_clear()
        self.log_add(f'== {title} ==')
        self.prog.configure(value=0)
        self.status.configure(text=title + '…')
        for b in (self.b_export, self.b_check, self.b_apply):
            b.configure(state='disabled')
        self.b_cancel.configure(state='normal')
        vp.CANCEL = threading.Event()
        vp.TOOL_LINE = lambda t, prog: self.q.put(('prog' if prog else 'out', t))

        def run():
            old = sys.stdout, sys.stderr
            sys.stdout = sys.stderr = QueueWriter(self.q)
            try:
                res = fn()
                sys.stdout.flush()
                self.q.put(('done', res, on_done))
            except vp.PatchError as e:
                sys.stdout.flush()
                self.q.put(('fail', str(e)))
            except Exception:
                sys.stdout.flush()
                self.q.put(('fail', 'lỗi không mong đợi:\n' + traceback.format_exc()))
            finally:
                sys.stdout, sys.stderr = old

        self.worker = threading.Thread(target=run, daemon=True)
        self.worker.start()

    def finish(self):
        self.worker = None
        for b in (self.b_export, self.b_check, self.b_apply):
            b.configure(state='normal')
        self.b_cancel.configure(state='disabled')

    def pump(self):
        try:
            while True:
                item = self.q.get_nowait()
                kind = item[0]
                if kind == 'out':
                    self.log_add(item[1])
                    self.set_pct(item[1], status=item[1].strip())
                elif kind == 'prog':
                    t = re.sub(r'^\[[^\]]*\]\s*', '', item[1])
                    self.set_pct(item[1], status=t)
                elif kind == 'done':
                    self.finish()
                    self.prog.configure(value=100)
                    self.status.configure(text='Xong.')
                    self.log_add('Xong.', 'ok')
                    if item[2]:
                        item[2](item[1])
                elif kind == 'fail':
                    self.finish()
                    self.status.configure(text='Lỗi: ' + item[1].splitlines()[0])
                    self.log_add('LỖI: ' + item[1], 'err')
                    if item[1] != 'đã huỷ':
                        messagebox.showerror(APP, item[1])
        except queue.Empty:
            pass
        self.root.after(100, self.pump)

    def set_pct(self, line, status):
        m = PCT.search(line)
        if m:
            self.prog.configure(value=min(100.0, float(m.group(1))))
        if status:
            self.status.configure(text=status[:150])

    def log_add(self, text, tag=None):
        self.log.configure(state='normal')
        self.log.insert('end', text + '\n', tag or ())
        self.log.see('end')
        self.log.configure(state='disabled')

    def log_clear(self):
        self.log.configure(state='normal')
        self.log.delete('1.0', 'end')
        self.log.configure(state='disabled')

    def on_close(self):
        if self.worker:
            if not messagebox.askyesno(APP, 'Đang chạy. Huỷ và thoát?'):
                return
            vp.CANCEL.set()
            self.worker.join(timeout=15)
        self.root.destroy()


def main():
    if os.name == 'nt':
        try:
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            pass
    root = tk.Tk()
    App(root)
    root.mainloop()


if __name__ == '__main__':
    main()
