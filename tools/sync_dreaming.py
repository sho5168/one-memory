#!/usr/bin/env python3
"""memory-dreaming の dreaming スキルとスクリプトを one-memory へ写す（正本は memory-dreaming）。

使い方:
  python tools/sync_dreaming.py [--from ../memory-dreaming]          写して skills/dreaming/UPSTREAM.json を書く
  python tools/sync_dreaming.py [--from ../memory-dreaming] --check  写さずに差を出す（差があれば終了コード1）

写すもの: skills/dreaming/**（UPSTREAM.json 以外）と、memory-dreaming にある scripts/*.py の全部。
Python 3.9 互換、標準ライブラリだけ。
"""
import argparse
import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKILL_DIR = Path('skills') / 'dreaming'
MANIFEST = SKILL_DIR / 'UPSTREAM.json'
SOURCE_NAME = 'sho5168/memory-dreaming'


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def source_files(src):
    """写す対象（src からの相対パス、/ 区切り）。"""
    files = []
    skill = src / SKILL_DIR
    if skill.is_dir():
        files += [p.relative_to(src).as_posix() for p in sorted(skill.rglob('*'))
                  if p.is_file() and '__pycache__' not in p.parts and p.name != 'UPSTREAM.json']
    scripts = src / 'scripts'
    if scripts.is_dir():
        files += [p.relative_to(src).as_posix() for p in sorted(scripts.glob('*.py'))]
    return files


def source_version(src):
    data = json.loads((src / '.claude-plugin' / 'plugin.json').read_text(encoding='utf-8'))
    return data['version']


def source_commit(src):
    try:
        out = subprocess.run(['git', '-C', str(src), 'rev-parse', 'HEAD'], capture_output=True, text=True, check=True)
        return out.stdout.strip() or None
    except (OSError, subprocess.CalledProcessError):
        return None


def stale_files(files):
    """one-memory 側にあって、正本の側に無いスキルのファイル。"""
    mine = ROOT / SKILL_DIR
    keep = set(files)
    found = []
    if mine.is_dir():
        for p in sorted(mine.rglob('*')):
            rel = p.relative_to(ROOT).as_posix()
            if p.is_file() and '__pycache__' not in p.parts and p.name != 'UPSTREAM.json' and rel not in keep:
                found.append(rel)
    return found


def differences(src, files):
    diffs = []
    for rel in files:
        dst = ROOT / rel
        if not dst.is_file():
            diffs.append('missing: ' + rel)
        elif sha256(dst) != sha256(src / rel):
            diffs.append('differs: ' + rel)
    diffs += ['extra: ' + rel for rel in stale_files(files)]
    return diffs


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--from', dest='src', default=str(ROOT.parent / 'memory-dreaming'),
                    help='memory-dreaming のチェックアウト（既定: ../memory-dreaming）')
    ap.add_argument('--check', action='store_true', help='写さずに比べる（差があれば終了コード1）')
    args = ap.parse_args(argv)
    src = Path(args.src).resolve()
    if not (src / SKILL_DIR / 'SKILL.md').is_file():
        print('memory-dreaming のチェックアウトではない: ' + str(src), file=sys.stderr)
        return 2
    files = source_files(src)
    diffs = differences(src, files)
    if args.check:
        if diffs:
            print('\n'.join(diffs))
            return 1
        print('ok: %d files match' % len(files))
        return 0
    for rel in stale_files(files):
        (ROOT / rel).unlink()
    for rel in files:
        dst = ROOT / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(str(src / rel), str(dst))
    manifest = {
        'source': SOURCE_NAME,
        'version': source_version(src),
        'commit': source_commit(src),
        'files': {rel: sha256(ROOT / rel) for rel in files},
    }
    (ROOT / MANIFEST).write_text(json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + '\n', encoding='utf-8')
    print('synced %d files from %s (version %s)' % (len(files), SOURCE_NAME, manifest['version']))
    return 0


if __name__ == '__main__':
    sys.exit(main())
