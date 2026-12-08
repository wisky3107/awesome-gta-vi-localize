"""Derive the GP5 project of the NEXT chained update from the GP5 of the previous update build.

Why: fpkg-cli only accepts the original base .pkg as reference. A chained update (installed on top of an
already-installed update) must be built with prospero-pub-cmd `img_create --ref_pkg_path <previous
.remastered.pkg>`, which needs a .gp5 whose paths point at the new data_concat.rpf and the new version.

usage (python -I derive_chain_gp5.py PREV_DIR PREV_NAME NEW_DIR NEW_NAME NEW_VERSION NEW_DATA_CONCAT [--eboot NEW_EBOOT] [--story-concat NEW_STORY_CONCAT] [--minigame-concat NEW_MINIGAME_CONCAT])
  PREV_DIR / PREV_NAME  folder and file stem of the previous build, e.g.
                        D:\\build\\chain\\01.004.000_B  UPDATE_EP1004-PPSA38500_00-GRANDTHEFTAUTO00-A0104-V0104
  NEW_DIR / NEW_NAME    folder (created) and stem for the new build; the stem's A010x-V010x part must match the
                        new version (01.005.000 -> A0105-V0105)
  NEW_VERSION           e.g. 01.005.000   (PS5 wants the middle number to grow: 01.00N.000)
  NEW_DATA_CONCAT       path of the data_concat.rpf to ship
  --eboot NEW_EBOOT               optional replacement eboot.bin
  --story-concat NEW_STORY        optional replacement pack/story000/story000_concat.rpf
  --minigame-concat NEW_MINIGAME  optional replacement pack/shared_minigame000/shared_minigame000_concat.rpf
The previous build must have been made with --sdk-keep-intermediate (so the .gp5 and .gp5-assets exist).
"""
import json
import os
import shutil
import sys


def _replace_gp5_src(g, dst_path, new_src):
    marker = f'dst_path="{dst_path}" src_path="'
    i = g.index(marker) + len(marker)
    j = g.index('"', i)
    return g[:i] + new_src + g[j:]


def main(prev_dir, prev_name, new_dir, new_name, version, data_concat,
         eboot=None, story_concat=None, minigame_concat=None):
    prev_assets = os.path.join(prev_dir, '.gp5-assets', prev_name)
    new_assets = os.path.join(new_dir, '.gp5-assets', new_name)
    os.makedirs(new_dir, exist_ok=True)
    shutil.copytree(prev_assets, new_assets, dirs_exist_ok=True)
    shutil.copy2(os.path.join(prev_dir, prev_name + '.playgo-scenario.json'),
                 os.path.join(new_dir, new_name + '.playgo-scenario.json'))
    pj = os.path.join(new_assets, 'sce_sys', 'param.json')
    d = json.load(open(pj, encoding='utf-8'))
    d['contentVersion'] = version
    json.dump(d, open(pj, 'w', encoding='utf-8'), ensure_ascii=False, indent=2)

    g = open(os.path.join(prev_dir, prev_name + '.gp5'), encoding='utf-8').read()
    g = g.replace(prev_assets, new_assets)
    g = g.replace(os.path.join(prev_dir, prev_name + '.playgo-scenario.json'),
                  os.path.join(new_dir, new_name + '.playgo-scenario.json'))
    g = _replace_gp5_src(g, 'data_concat.rpf', data_concat)
    if eboot:
        g = _replace_gp5_src(g, 'eboot.bin', eboot)
    if story_concat:
        g = _replace_gp5_src(g, 'pack/story000/story000_concat.rpf', story_concat)
    if minigame_concat:
        g = _replace_gp5_src(g, 'pack/shared_minigame000/shared_minigame000_concat.rpf', minigame_concat)
    assert prev_dir not in g, 'GP5 still points into the previous build folder'
    open(os.path.join(new_dir, new_name + '.gp5'), 'w', encoding='utf-8').write(g)
    extras = ''.join([
        f'  eboot={eboot}' if eboot else '',
        f'  story={story_concat}' if story_concat else '',
        f'  minigame={minigame_concat}' if minigame_concat else '',
    ])
    print(f'GP5 ready: {os.path.join(new_dir, new_name + ".gp5")}  version {version}  data_concat {data_concat}{extras}')


if __name__ == '__main__':
    args = sys.argv[1:]
    opts = {}
    for flag, key in [('--eboot', 'eboot'), ('--story-concat', 'story_concat'), ('--minigame-concat', 'minigame_concat')]:
        if flag in args:
            k = args.index(flag)
            opts[key] = args[k + 1]
            args = args[:k] + args[k + 2:]
    if len(args) != 6:
        sys.exit(__doc__)
    main(*args, **opts)
