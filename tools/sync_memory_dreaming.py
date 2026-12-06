#!/usr/bin/env python3
"""memory-dreaming（Claude Code のメモリ整理）のスクリプトと手順書を、このプラグインへそのまま写す（正本は memory-dreaming）。

memory-dreaming は単体でも公開する。one-memory はその写しを同梱し、personal-work-agent へは one-memory 経由で届く。
写したあとのファイルは、ここでは直さない（直すのは memory-dreaming）。

使い方:
  python tools/sync_memory_dreaming.py [--from ../memory-dreaming]          写して tools/MEMORY_DREAMING_UPSTREAM.json を書く
  python tools/sync_memory_dreaming.py [--from ../memory-dreaming] --check  写さずに差を出す（差があれば終了コード1）

写すもの（memory-dreaming の中の）:
  scripts/*.py の全部
  skills/dream/** の全部
写さないもの: hooks（このプラグイン自身の hooks/hooks.json に入れる）・docs・README・tests・マニフェスト。
manifest（tools/MEMORY_DREAMING_UPSTREAM.json）に載るのは写したファイルだけで、版・コミット・ファイルごとの sha256 を持つ。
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
MANIFEST = Path('tools') / 'MEMORY_DREAMING_UPSTREAM.json'
SOURCE_NAME = 'sho5168/memory-dreaming'
SKILL = 'skills/dream'


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def within(base, path):
    """path（リンクならその行き先）が base の中か。解決できないときは False。"""
    try:
        real, root = Path(path).resolve(), Path(base).resolve()
    except (OSError, RuntimeError, ValueError):
        return False
    return real == root or root in real.parents


def safe_rel(rel):
    """manifest などに書かれた相対パスが、/ 区切りで「..」・絶対パス・ドライブ名を含まないか。"""
    parts = str(rel).split('/')
    return bool(rel) and '\\' not in str(rel) and ':' not in str(rel) and all(p not in ('', '.', '..') for p in parts)


def removable(rel):
    """ROOT の中のファイルとして消してよいか。相対パスが安全で、置き場所（親フォルダ）の実体が ROOT の中のときだけ（リンクそのものは消せるが、行き先は消さない）。"""
    return safe_rel(rel) and within(ROOT, (ROOT / rel).parent)


def _tree(base, rel):
    folder = base / rel
    if not folder.is_dir() or not within(base, folder):
        return []
    return [p.relative_to(base).as_posix() for p in sorted(folder.rglob('*'))
            if p.is_file() and '__pycache__' not in p.parts and within(base, p)]   # base の外を指すリンクは飛ばす


def source_files(src):
    """写す対象（src からの相対パス、/ 区切り）。"""
    files = []
    scripts = src / 'scripts'
    if scripts.is_dir():
        files += [p.relative_to(src).as_posix() for p in sorted(scripts.glob('*.py')) if p.is_file() and within(src, p)]
    return files + _tree(src, SKILL)


def source_version(src):
    data = json.loads((src / '.claude-plugin' / 'plugin.json').read_text(encoding='utf-8'))
    return data['version']


def source_commit(src):
    try:
        out = subprocess.run(['git', '-C', str(src), 'rev-parse', 'HEAD'], stdout=subprocess.PIPE,
                             stderr=subprocess.PIPE, universal_newlines=True, check=True)
        return out.stdout.strip() or None
    except (OSError, subprocess.CalledProcessError):
        return None


def previous_files():
    """前に写したファイルの一覧（manifest）。無ければ空。"""
    try:
        return sorted(rel for rel in json.loads((ROOT / MANIFEST).read_text(encoding='utf-8')).get('files', {}) if safe_rel(rel))
    except (OSError, ValueError):
        return []


def stale_files(files):
    """ここにあって、もう正本に無い写したファイル（前の manifest にあるもの、と skills/dream の中の余分なファイル）。"""
    keep = set(files)
    found = [rel for rel in previous_files() if rel not in keep and (ROOT / rel).is_file() and removable(rel)]
    for rel in _tree(ROOT, SKILL):
        if rel not in keep and rel not in found and removable(rel):
            found.append(rel)
    return sorted(found)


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
    if not (src / SKILL / 'SKILL.md').is_file() or not (src / 'scripts' / 'memory_hook.py').is_file():
        print('memory-dreaming のチェックアウトではない: ' + str(src), file=sys.stderr)
        return 2
    files = source_files(src)
    clash = [rel for rel in files if rel.startswith('scripts/') and (ROOT / rel).is_file() and rel not in previous_files()]
    if clash:
        print('このプラグイン自身のファイルと名前がぶつかる: ' + ', '.join(clash), file=sys.stderr)
        return 2
    diffs = differences(src, files)
    if args.check:
        if diffs:
            print('\n'.join(diffs))
            return 1
        print('ok: %d files match' % len(files))
        return 0
    for rel in stale_files(files):
        if removable(rel):   # ROOT の外へ出るパスは消さない
            (ROOT / rel).unlink()
    for rel in files:
        dst = ROOT / rel
        if not removable(rel):
            print('ROOT の外へ出るので写さない: ' + rel, file=sys.stderr)
            return 2
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(str(src / rel), str(dst))
    manifest = {
        'source': SOURCE_NAME,
        'version': source_version(src),
        'commit': source_commit(src),
        'files': {rel: sha256(ROOT / rel) for rel in files},
    }
    with open(str(ROOT / MANIFEST), 'w', encoding='utf-8', newline='\n') as f:
        f.write(json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + '\n')
    print('synced %d files from %s (version %s)' % (len(files), SOURCE_NAME, manifest['version']))
    return 0


if __name__ == '__main__':
    sys.exit(main())
