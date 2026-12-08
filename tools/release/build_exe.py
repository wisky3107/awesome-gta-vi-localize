"""Build the portable GUI: one GTA6_VIETHOA_<version>.exe with the .vipatch embedded.

Run with a Python that has PyInstaller (e.g. a venv):
  <venv>\\Scripts\\python.exe -I build_exe.py --kit 06_build_output\\releases\\viethoa_<version> [--work C:\\tmp\\pyi]
The exe is written into the kit folder.
"""
import argparse
import glob
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import viethoa_patcher as vp  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--kit', required=True)
    ap.add_argument('--work', help='PyInstaller work folder (default: temp)')
    a = ap.parse_args()
    kit = os.path.abspath(a.kit)
    patches = glob.glob(os.path.join(kit, '*.vipatch'))
    if len(patches) != 1:
        sys.exit(f'need exactly one .vipatch in {kit}, found {len(patches)}')
    ver = vp.Patch(patches[0]).version
    name = f'GTA6_VIETHOA_{ver}'
    work = a.work or tempfile.mkdtemp(prefix='pyi_viethoa_')
    cmd = [sys.executable, '-m', 'PyInstaller', '--noconfirm', '--clean', '--onefile', '--windowed',
           '--name', name, '--add-data', f'{patches[0]}{os.pathsep}.',
           '--paths', HERE, '--distpath', kit, '--workpath', os.path.join(work, 'build'),
           '--specpath', work, '--exclude-module', 'numpy', os.path.join(HERE, 'viethoa_gui.py')]
    print(' '.join(cmd), flush=True)
    subprocess.run(cmd, check=True)
    if not a.work:
        shutil.rmtree(work, ignore_errors=True)
    exe = os.path.join(kit, name + '.exe')
    print(f'built {exe} ({os.path.getsize(exe):,} bytes)')


if __name__ == '__main__':
    main()
