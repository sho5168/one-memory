"""メモリフォルダ（と、触るなら利用者の CLAUDE.md）の控えを取る（標準ライブラリだけ）。

控えの置き場: <設定フォルダ>/memory-dreaming/backups/<project>/<日時>/（新しい N 件だけ残す）
    memory/   メモリフォルダの丸ごとの写し
    extra/    一緒に取ったファイル（CLAUDE.md など）
"""
import argparse
import json
import re
import shutil
import sys
import time
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import claude_memory as cm  # noqa: E402

DEFAULT_KEEP = 10
_STAMP = re.compile(r'^\d{8}-\d{6}(?:-\d+)?$')  # backup() が作るフォルダ名だけ
_BAD_PROJECT_CHARS = re.compile(r'[/\\:*?"<>|\x00-\x1f]')


class ProjectNameError(ValueError):
    pass


def validate_project(project):
    """控えのプロジェクト名は、1つのフォルダ名として安全なものだけ。違えば ProjectNameError。"""
    if (not isinstance(project, str) or not project.strip() or project in ('.', '..')
            or _BAD_PROJECT_CHARS.search(project) or project != project.strip() or project.endswith('.')):
        raise ProjectNameError('控えのプロジェクト名が不正: %r' % (project,))
    return project


def backup_root():
    return cm.config_dir() / 'memory-dreaming' / 'backups'


def backup(memory_dir, project, extra_files=(), keep=DEFAULT_KEEP, now=None):
    """控えを取って、そのフォルダを返す。"""
    memory_dir = Path(memory_dir)
    validate_project(project)
    now = time.time() if now is None else now
    base = backup_root() / project
    stamp = datetime.fromtimestamp(now).strftime('%Y%m%d-%H%M%S')
    dest, n = base / stamp, 1
    while dest.exists():
        n += 1
        dest = base / ('%s-%d' % (stamp, n))
    dest.mkdir(parents=True)
    shutil.copytree(str(memory_dir), str(dest / 'memory'), symlinks=True)
    saved = []
    for f in extra_files:
        f = Path(f)
        if f.is_file():
            (dest / 'extra').mkdir(exist_ok=True)
            shutil.copy2(str(f), str(dest / 'extra' / f.name))
            saved.append({'name': f.name, 'from': str(f)})
    with open(str(dest / 'manifest.json'), 'w', encoding='utf-8', newline='\n') as f:
        json.dump({'memory_dir': str(memory_dir), 'project': project, 'extra': saved},
                  f, ensure_ascii=False, indent=2)
    prune(project, keep)
    return dest


def list_backups(project):
    """backup() が作った日時名のフォルダだけ（無関係なフォルダは含めない）。"""
    base = backup_root() / validate_project(project)
    if not base.is_dir():
        return []
    return sorted(p for p in base.iterdir() if p.is_dir() and not p.is_symlink() and _STAMP.match(p.name))


def prune(project, keep=DEFAULT_KEEP):
    olds = list_backups(project)
    removed = olds[:-keep] if keep > 0 else []
    for p in removed:
        shutil.rmtree(str(p), ignore_errors=True)
    return removed


def main(argv=None):
    ap = argparse.ArgumentParser(description='メモリフォルダの控えを取る')
    ap.add_argument('--project')
    ap.add_argument('--memory-dir')
    ap.add_argument('--keep', type=int, default=DEFAULT_KEEP)
    ap.add_argument('--with-claude-md', action='store_true')
    args = ap.parse_args(argv)
    if args.memory_dir:
        memory = Path(args.memory_dir).resolve()
        problem = cm.memory_dir_problem(Path(args.memory_dir))
        if problem:
            print(problem, file=sys.stderr)
            return 2
        project = args.project or (cm.project_for_dir(memory) or {}).get('name') or memory.parent.name
    else:
        p = cm.resolve_project(args.project or '')
        if not p:
            print('プロジェクトが見つからない', file=sys.stderr)
            return 2
        memory, project = p['memory_dir'], p['name']
    try:
        validate_project(project)
    except ProjectNameError as e:
        print(str(e), file=sys.stderr)
        return 2
    extra = [cm.user_claude_md()] if args.with_claude_md else []
    print(backup(memory, project, extra, args.keep))
    return 0


if __name__ == '__main__':
    sys.exit(main())
