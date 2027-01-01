"""案件のフォルダを作る・一覧する（記憶の部品。案件の置き場は <業務フォルダ>/projects/<案件名>/）。

    python -X utf8 scripts/project_folder.py new <案件名> [--vault <記憶フォルダ>] [--json]
    python -X utf8 scripts/project_folder.py list [--vault <記憶フォルダ>] [--json]

- 業務フォルダは vault_names.business_folder（設定の表のキー business。既定は work）
- new: <業務フォルダ>/projects/<案件名>/ に、context.md（今の状態）・goal.md（目標）・principles.md（原則）を雛形（templates/project/）から、無いときだけ作る。
  既にあるファイルは上書きしない。projects/README.md も、無いときだけ作る。旧い1ファイルの案件メモ（projects/<案件名>.md）があれば、
  その本文を context.md に写す（元のファイルは残す・動かさない）
- list: 案件の一覧（フォルダの案件と、旧い1ファイルの案件）。--json の名札は "project_folder/1"
- 案件名は日本語でよい。パスの区切り・「..」・先頭のドット・空・Windows で使えない文字や予約名は断る
"""
import argparse
import json
import os
from pathlib import Path
import re
import sys

import checked_storage
import vault_names
import vault_tools
from work_config import FriendlyError, vault_path

CONTRACT = 'project_folder/1'   # --json の名札（docs/contracts.md）
ROOT = Path(__file__).resolve().parent.parent
TEMPLATES = ROOT / 'templates'
PROJECTS = 'projects'
FILES = ('context.md', 'goal.md', 'principles.md')   # 案件のフォルダに置く、既定の3つ（雛形は templates/project/ の同じ名前）
FORBIDDEN = set('<>:"/\\|?*')
RESERVED = {'con', 'prn', 'aux', 'nul'} | {'com%d' % i for i in range(1, 10)} | {'lpt%d' % i for i in range(1, 10)}
MAX_NAME = 80
OLD_HEADING = '## これまでのメモ（projects/%s.md から写した）'


class ProjectFolderError(ValueError):
    """案件の指定や構成が対象外のとき（トレースバックなしで案内だけを出す）。"""


def check_name(name):
    """案件名として使えるか確かめ、前後の空白を取った名前を返す。使えないときは ProjectFolderError。"""
    text = name.strip() if isinstance(name, str) else ''
    if not text:
        raise ProjectFolderError('案件名が空です')
    if len(text) > MAX_NAME:
        raise ProjectFolderError('案件名が長すぎます（%d文字まで）' % MAX_NAME)
    if '/' in text or '\\' in text:
        raise ProjectFolderError('案件名にフォルダの区切り（/ や \\）は使えません: %s' % text)
    if text in ('.', '..') or '..' in text:
        raise ProjectFolderError('案件名に「..」は使えません: %s' % text)
    if text.startswith('.'):
        raise ProjectFolderError('案件名の先頭にドットは使えません: %s' % text)
    bad = sorted({c for c in text if c in FORBIDDEN or ord(c) < 32 or ord(c) == 127})
    if bad:
        raise ProjectFolderError('案件名に使えない文字があります（%s）: %s' % (' '.join(c if ord(c) >= 32 else '制御文字' for c in bad), text))
    if text.endswith('.') or text.endswith(' '):
        raise ProjectFolderError('案件名の末尾にドット・空白は使えません: %s' % text)
    if text.split('.')[0].strip().lower() in RESERVED:
        raise ProjectFolderError('Windows の予約名のため、案件名に使えません: %s' % text)
    if text.lower() == 'readme':
        raise ProjectFolderError('案件名に README は使えません（案内のファイルと重なります）')
    return text


def projects_rel(vault):
    """案件の置き場（記憶フォルダからの相対パス。/ 区切り）。"""
    return '%s/%s' % (vault_names.business_folder(vault), PROJECTS)


def projects_dir(vault):
    return vault_names.inside(vault, *projects_rel(vault).split('/'))


def _template(*parts):
    return (TEMPLATES.joinpath(*parts)).read_bytes().decode('utf-8')


def _write_new(path, text, created, vault):
    """無いときだけ書く（既にある・リンクがあるときは何もしない）。書いたら相対パスを created に足す。"""
    if os.path.lexists(str(path)):
        return False
    checked_storage.ensure_writable(path)   # 新しい形式の記憶フォルダには書かない（読むだけ）
    vault_tools.write_doc(path, text)
    created.append(path.resolve().relative_to(Path(vault).resolve()).as_posix())
    return True


def _read_old_note(path):
    try:
        return path.read_bytes().decode('utf-8-sig').replace('\r\n', '\n').strip('\n')
    except (OSError, UnicodeDecodeError):
        raise ProjectFolderError('旧い案件メモを読めません（文字コードを確かめてください）: %s' % path.name)


def new_project(vault, name):
    """案件のフォルダを作る。結果の辞書（folder・created・kept・copied_from）。既にあるファイルは上書きしない。"""
    vault = Path(vault)
    if not vault.is_dir():
        raise ProjectFolderError('記憶フォルダが見つかりません: %s' % vault)
    name = check_name(name)
    base = projects_dir(vault)
    if os.path.lexists(str(base)) and not base.is_dir():
        raise ProjectFolderError('%s がフォルダではありません（同名のファイルがあります）' % projects_rel(vault))
    folder = vault_names.inside(vault, *(projects_rel(vault).split('/') + [name]))
    if os.path.lexists(str(folder)) and not folder.is_dir():
        raise ProjectFolderError('同じ名前のファイルがあり、フォルダを作れません: %s/%s' % (projects_rel(vault), name))
    created, kept, copied = [], [], None
    _write_new(base / 'README.md', _template('folders', 'projects', 'README.md'), created, vault)
    for filename in FILES:
        target = folder / filename
        text = _template('project', filename)
        old = base / (name + '.md')
        if filename == 'context.md' and old.is_file() and not os.path.lexists(str(target)):
            memo = _read_old_note(old)
            if memo:
                text = text.rstrip('\n') + '\n\n' + OLD_HEADING % name + '\n\n' + memo + '\n'
            copied = '%s/%s.md' % (projects_rel(vault), name)
        if not _write_new(target, text, created, vault):
            kept.append('%s/%s/%s' % (projects_rel(vault), name, filename))
    return dict(business=vault_names.business_folder(vault), folder='%s/%s' % (projects_rel(vault), name),
                created=created, kept=kept, copied_from=copied)


def list_projects(vault):
    """案件の一覧。{'business', 'folder', 'projects': [{name, kind, path, context, goal, principles, rules}]}。kind は folder（案件のフォルダ）か note（旧い1ファイル）。"""
    vault = Path(vault)
    rel = projects_rel(vault)
    base = projects_dir(vault)
    found = []
    if base.is_dir():
        for child in sorted(base.iterdir(), key=lambda p: p.name):
            if child.name.startswith('.') or os.path.islink(str(child)):
                continue
            if child.is_dir():
                found.append(dict(name=child.name, kind='folder', path='%s/%s' % (rel, child.name),
                                  context=(child / 'context.md').is_file(), goal=(child / 'goal.md').is_file(),
                                  principles=(child / 'principles.md').is_file(), rules=(child / 'rules.md').is_file()))
            elif child.is_file() and child.suffix == '.md' and child.stem.lower() != 'readme':
                found.append(dict(name=child.stem, kind='note', path='%s/%s' % (rel, child.name), context=False, goal=False, principles=False, rules=False,
                                  has_folder=(base / child.stem).is_dir()))
    return dict(business=vault_names.business_folder(vault), folder=rel, projects=found)


def describe_new(result):
    lines = ['案件のフォルダを用意しました: %s/' % result['folder']]
    lines += ['  作った: %s' % path for path in result['created']]
    lines += ['  既にあるので触らなかった: %s' % path for path in result['kept']]
    if result['copied_from']:
        lines.append('旧い案件メモ（%s）の本文を context.md の末尾へ写しました（元のファイルは残してあります）。' % result['copied_from'])
    return '\n'.join(lines)


def describe_list(result):
    if not result['projects']:
        return '案件はまだありません（%s/）。作るときは new <案件名>。' % result['folder']
    lines = []
    for item in result['projects']:
        if item['kind'] == 'folder':
            lines.append('%s  [フォルダ] %s' % (item['path'], ' '.join('%s.md=%s' % (key, '有' if item[key] else '無') for key in ('context', 'goal', 'principles'))))
        else:
            lines.append('%s  [旧い1ファイル]%s' % (item['path'], '（同名のフォルダもある）' if item['has_folder'] else '（new で案件のフォルダにできる）'))
    return '\n'.join(lines)


def run_cli(command, json_output=False):
    """コマンドの入口。想定内の失敗（案件名・構成・記憶フォルダの形式など）はトレースバックなしで案内だけを出す。"""
    try:
        result, text = command()
    except (ValueError, OSError, FriendlyError) as error:
        sys.stderr.write('エラー: %s\n' % error)
        raise SystemExit(2)
    if json_output:
        print(json.dumps(dict(contract=CONTRACT, **result), ensure_ascii=False))
    else:
        print(text)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument('--vault', type=Path)
    common.add_argument('--json', action='store_true', help='JSON（名札 project_folder/1）で出す')
    sub = parser.add_subparsers(dest='action', required=True)
    sub.add_parser('list', parents=[common], help='案件の一覧')
    made = sub.add_parser('new', parents=[common], help='案件のフォルダを作る')
    made.add_argument('name', help='案件名（日本語でよい）')
    args = parser.parse_args(argv)

    def command():
        vault = (args.vault or vault_path()).resolve()
        if args.action == 'new':
            result = new_project(vault, args.name)
            return result, describe_new(result)
        result = list_projects(vault)
        return result, describe_list(result)
    run_cli(command, args.json)


if __name__ == '__main__':
    main()
