"""記憶フォルダの形式を、プラグインの新しい版に合わせる移行の道具。

    python -X utf8 scripts/migrate.py [--vault PATH] [--json] [--dry-run] [--yes]

- 何もつけない: 移行の予定を表示し、自動でよい段（確認が要らない段）だけを適用する。
- --dry-run: 予定を表示するだけ（何も書かない）。
- --yes: 利用者の文章を動かす・名前を変える段（確認が要る段）も適用する。
- 記憶フォルダの場所は他の道具と同じく設定から読む（--vault で上書き）。ローカルのフォルダだけ。
- 適用の前に、段が触るファイルを <記憶フォルダ>/.agent/backups/migrations/YYYY-MM-DD/<元の相対パス> に控える（日付はこの PC のローカル時刻。
  すでに控えがあれば上書きせず、後ろに番号を付ける）。ファイルは消さない。
- 適用したら、.agent/format.json を更新し、.agent/migrations.log に1段1行（ローカル時刻・段の ID・プラグインの版）を足す。
- 何度実行しても同じ（適用済みの段は予定に出ない）。ほかの処理が書き込み中のときは何もせず、そう伝える。
- 記憶フォルダの形式がこのプラグインより新しいときは、何もしない（読むだけ。プラグインの更新を勧める）。

段（MIGRATIONS）の足し方は docs/migrations.md。
"""
import argparse
import json
import os
import re
import shutil
import sys
from pathlib import Path

import vault_format
import upkeep_rules
import vault_entry
import vault_names
import vault_tools
import work_config

LOG_NAME = 'migrations.log'
BACKUP_FOLDER = 'migrations'


class Step(object):
    """移行の1段。apply は何度呼んでも同じ結果になる（冪等）ように書く。"""

    def __init__(self, id, from_format, to_format, needs_confirm, description, files, apply, needed=None):
        self.id = id
        self.from_format = from_format       # この段を適用する前の形式の版。None は、印の無い古い記憶フォルダ
        self.to_format = to_format           # 適用したあとの版
        self.needs_confirm = needs_confirm   # 利用者の文章を含むファイルを動かす・名前を変えるときは True（--yes がないと適用しない）
        self.description = description       # 日本語の説明
        self.files = files                   # files(vault) -> この段が触る既存のファイルの Path の一覧（控えを取る対象）
        self.apply = apply                   # apply(vault)
        # 足すだけの段（形式を上げない。from_format == to_format）は needed(vault) -> bool を付ける。
        # いまの形式のまま、必要なときだけ予定に出る（済んでいる・対象が無いときは出ない）。None は形式を上げる段（0001 など）
        self.needed = needed

    @property
    def additive(self):
        return self.needed is not None


def _marker_files(vault):
    path = vault_format.marker_path(vault)
    return [path] if path is not None else []


def _write_marker_step(vault):
    vault_format.write_marker(vault, 1)


_THEME_KEY_TITLE = 'キー'
_EXACT_FOLDER_KEYS = {'profile': 'profile', 'work': 'business', 'research': 'research'}
_PROFILE_LABEL = re.compile(r'本人|好み|進め方|価値観|習慣')
_BUSINESS_LABEL = re.compile(r'案件|業務')
_RESEARCH_LABEL = re.compile(r'調べ|研究|research', re.IGNORECASE)


def _split_eol(line):
    """行を（本文, 行末の \\r か空）に分ける。"""
    return (line[:-1], '\r') if line.endswith('\r') else (line, '')


def _append_cell(body, cell, separator=False):
    """表の1行の末尾へ1列足す。末尾の | が無い書き方なら、無い書き方のまま足す。"""
    body = body.rstrip()
    if body.endswith('|'):
        return body + ('---|' if separator else ' %s |' % cell if cell else ' |')
    return body + ('|---' if separator else ' | %s' % cell if cell else ' | ')


def _guess_keys(rows):
    """[(ラベル, [フォルダ, …]), …] -> [キー or '', …]。決められないものは空。"""
    keys = [''] * len(rows)
    for index, (label, folders) in enumerate(rows):
        if not folders:
            continue
        if folders[0] in _EXACT_FOLDER_KEYS:
            keys[index] = _EXACT_FOLDER_KEYS[folders[0]]
        elif _PROFILE_LABEL.search(label):
            keys[index] = 'profile'
        elif _BUSINESS_LABEL.search(label):
            keys[index] = 'business'
        elif _RESEARCH_LABEL.search(label):
            keys[index] = 'research'
    if 'business' not in keys:
        for index, (label, folders) in enumerate(rows):
            if folders and not keys[index] and '仕事' in label:
                keys[index] = 'business'
                break
    return keys


def add_theme_key_column(text):
    """設定ファイルの本文で、「テーマ別フォルダの構成」の表にキーの列を足した本文を返す。足す必要が無い（表が無い・すでにキーの列がある・
    見出し行と区切り行が見つからない）ときは None。表の行以外の文字（行末の改行も）は変えない。"""
    lines = text.split('\n')
    start = None
    for index, line in enumerate(lines):
        line = line.lstrip('\ufeff')   # 先頭の BOM（読むときも外している）
        if line.startswith('## ') and line[3:].strip().startswith(vault_names.THEMES_HEADING):
            start = index + 1
            break
    if start is None:
        return None
    end = len(lines)
    for index in range(start, len(lines)):
        if lines[index].startswith('## '):
            end = index
            break
    table = [i for i in range(start, end) if _split_eol(lines[i])[0].strip().startswith('|')]
    if len(table) < 2:
        return None
    header, divider = table[0], table[1]
    head_cells = vault_names._cells(_split_eol(lines[header])[0])
    div_cells = vault_names._cells(_split_eol(lines[divider])[0])
    if vault_names.key_column(head_cells) is not None or len(head_cells) < 2:
        return None
    if not all(re.fullmatch(r':?-{2,}:?', c) for c in div_cells if c) or not any(div_cells):
        return None
    data = []   # [(行の番号, ラベル, [フォルダ, …])]
    for index in table[2:]:
        cells = vault_names._cells(_split_eol(lines[index])[0])
        if len(cells) >= 2:
            data.append((index, cells[0], vault_names.all_folders(cells[1])))
    keys = _guess_keys([(label, folders) for _, label, folders in data])
    new = list(lines)
    body, eol = _split_eol(lines[header])
    new[header] = _append_cell(body, _THEME_KEY_TITLE) + eol
    body, eol = _split_eol(lines[divider])
    new[divider] = _append_cell(body, '', separator=True) + eol
    for (index, _, _), key in zip(data, keys):
        body, eol = _split_eol(lines[index])
        new[index] = _append_cell(body, key) + eol
    return '\n'.join(new)


def _read_settings(vault):
    path = vault_names.settings_file(vault)
    if path is None:
        return None, None
    try:
        return path, path.read_bytes().decode('utf-8')
    except (OSError, UnicodeDecodeError):
        return None, None


def _theme_keys_needed(vault):
    path, text = _read_settings(vault)
    return path is not None and add_theme_key_column(text) is not None


def _theme_keys_files(vault):
    path = vault_names.settings_file(vault)
    return [path] if path is not None else []


def _theme_keys_apply(vault):
    path, text = _read_settings(vault)
    if path is None:
        return
    new = add_theme_key_column(text)
    if new is not None:
        vault_tools.write_doc(path, new)   # 改行はそのまま（text に \r\n があれば残る）


def rename_settings_labels(text):
    """設定ファイルの本文で、プラグインが書いた旧い欄の名前（upkeep_rules.SETTINGS_RULES）を、いまの名前に直した本文を返す。
    直す必要が無いときは None。欄の値・ほかの行・行末（\\r\\n も）は変えない。新しい名前の行がすでにあるときは直さない（二重にしない）。"""
    lines = text.split('\n')
    bodies = [_split_eol(line)[0].lstrip('\ufeff') for line in lines]
    changed = False
    for rule in upkeep_rules.SETTINGS_RULES:
        unless = rule.get('unless_present')
        if unless and any(body.startswith(unless) for body in bodies):
            continue
        for index, body in enumerate(bodies):
            if rule['kind'] == 'line-prefix' and body.startswith(rule['old']):
                bodies[index] = rule['new'] + body[len(rule['old']):]
            elif rule['kind'] == 'line' and body == rule['old']:
                bodies[index] = rule['new']
            else:
                continue
            eol = _split_eol(lines[index])[1]
            bom = '\ufeff' if lines[index].startswith('\ufeff') else ''
            lines[index] = bom + bodies[index] + eol
            changed = True
    return '\n'.join(lines) if changed else None


def _labels_needed(vault):
    path, text = _read_settings(vault)
    return path is not None and rename_settings_labels(text) is not None


def _labels_apply(vault):
    path, text = _read_settings(vault)
    if path is None:
        return
    new = rename_settings_labels(text)
    if new is not None:
        vault_tools.write_doc(path, new)


def _starter_files_missing(vault):
    """外側のプラグインが足すファイル（例: 空のタスク一覧）のうち、無いもの。無ければ空（one-memory 単体は常に空）。"""
    import starters
    names = vault_names.load(vault)
    try:
        return [n for n, _ in starters.extra_files(names) if not vault_names.inside(vault, n).exists()]
    except ValueError:
        return []   # 記憶フォルダの外を指すパスは、作らない


def _starter_files_needed(vault):
    return bool(_starter_files_missing(vault))


def _starter_files_apply(vault):
    import starters
    names = vault_names.load(vault)
    for name, text in starters.extra_files(names):
        target = vault_names.inside(vault, name)
        if not target.exists():   # 既にあるファイルには触らない
            target.parent.mkdir(parents=True, exist_ok=True)
            vault_tools.write_doc(target, text)


def _projects_readme(vault):
    """案件の置き場の案内（<業務フォルダ>/projects/README.md）の置き場。業務フォルダがフォルダでないときは None。"""
    business = vault_names.inside(vault, *vault_names.business_folder(vault).split('/'))
    if not business.is_dir():
        return None   # 業務フォルダが無い記憶フォルダには、フォルダを新しく作らない
    return business / 'projects' / 'README.md'


def _project_folders_target(vault):
    """作る予定の README.md の Path。もう有る・置けない（projects が同名のファイル）・業務フォルダが無いときは None。"""
    try:
        path = _projects_readme(vault)
    except (OSError, ValueError):
        return None
    if path is None or os.path.lexists(str(path)) or (os.path.lexists(str(path.parent)) and not path.parent.is_dir()):
        return None
    return path


def _project_folders_needed(vault):
    return _project_folders_target(vault) is not None


def _project_folders_apply(vault):
    """案件の置き場の案内（projects/README.md）を、無いときだけ作る。ほかのファイル・フォルダには触らない。"""
    path = _project_folders_target(vault)
    if path is None:
        return
    template = (Path(__file__).resolve().parent.parent / 'templates' / 'folders' / 'projects' / 'README.md').read_bytes().decode('utf-8')
    vault_tools.write_doc(path, template)


# 古い順。新しい段は末尾へ足す（docs/migrations.md）。
MIGRATIONS = [
    Step('0001-format-marker', None, 1, False,
         '記憶フォルダに形式の印（.agent/format.json）を足します（中身のファイルは変えません）',
         _marker_files, _write_marker_step),
    Step('0002-theme-keys', 1, 1, False,
         '設定ファイルの「テーマ別フォルダの構成」の表に、決まった名前の「キー」の列を足します（ほかの文字は変えません）',
         _theme_keys_files, _theme_keys_apply, needed=_theme_keys_needed),
    Step('0003-schedule-labels', 1, 1, False,
         '設定ファイルの旧い欄の名前（夜間の整理：・AI利用の分類の見出し）を、いまの名前（記憶整理：・ログの分類）に直します（欄の値は変えません。規則は scripts/upkeep_rules.py）',
         _theme_keys_files, _labels_apply, needed=_labels_needed),
    Step('0004-starter-files', 1, 1, False,
         '外側のプラグインが足す、記憶フォルダ直下のファイル（例: 空のタスク一覧 tasks.md）を、無いときだけ作ります（既にあるファイルには触りません）',
         lambda vault: [], _starter_files_apply, needed=_starter_files_needed),
    Step('0005-project-folders', 1, 1, False,
         '案件のフォルダの置き場（業務フォルダの projects/）の案内 README.md を、無いときだけ作ります（案件のフォルダ・既にあるファイルには触りません。案件の context.md・rules.md は、案件を作るとき scripts/project_folder.py が作ります）',
         lambda vault: [], _project_folders_apply, needed=_project_folders_needed),
    Step('0007-entry-in-index', 1, 1, False,
         '目次の先頭に「最初に読むもの」と「書くときの決まり」を足し、使わなくなった .agent/boot.md（自動で作ったものだけ）は目次への案内に置き換えます（どちらも先に控えを取ります）',
         vault_entry.files, vault_entry.apply, needed=vault_entry.needed),
]


def plan(vault):
    """これから適用する段の一覧（古い順）。いまの形式から、つながる段だけを数える（確認が要る段が先にあれば、その先の段もまだ出る）。"""
    state = vault_format.status(vault)
    if state in (vault_format.NEWER, vault_format.UNREADABLE):
        return []
    current = vault_format.read_format(vault)   # 印が無ければ None
    steps = []
    for step in MIGRATIONS:
        if step.additive:
            # 足すだけの段: 形式は上げない。印がある（または 0001 で付く）いまの形式で、必要なときだけ
            if current is not None and current >= step.from_format and step.needed(vault):
                steps.append(step)
        elif step.from_format == current:
            steps.append(step)
            current = step.to_format
    return steps


def _backup_root(vault, day):
    return vault_names.inside(vault, '.agent', 'backups', BACKUP_FOLDER, day)


def _free_name(path):
    """path が空いていればそのまま、あれば「名前.1.拡張子」のように番号を付けた、まだ無い Path。"""
    if not path.exists():
        return path
    number = 1
    while True:
        candidate = path.with_name('%s.%d%s' % (path.stem, number, path.suffix))
        if not candidate.exists():
            return candidate
        number += 1


def backup_files(vault, paths, day):
    """既にあるファイルを .agent/backups/migrations/<日付>/<相対パス> へ写す。写した先の相対パスの一覧。元は動かさない・消さない。"""
    done = []
    vault = Path(vault)
    for source in paths:
        source = Path(source)
        if not source.is_file():
            continue
        try:
            relative = source.resolve().relative_to(vault.resolve())
        except ValueError:
            continue
        target = _free_name(_backup_root(vault, day).joinpath(*relative.parts))
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(str(source), str(target))
        done.append(target.relative_to(vault).as_posix())
    return done


def _log(vault, step, now):
    path = vault_names.agent_path(vault, LOG_NAME)
    if path is None:
        return
    old = ''
    if path.is_file():
        old = path.read_bytes().decode('utf-8', 'replace').replace('\r\n', '\n')
        if old and not old.endswith('\n'):
            old += '\n'
    line = '%s %s %s %s' % (now.strftime('%Y-%m-%d %H:%M'), step.id, vault_format.plugin_name(), vault_format.plugin_version())
    vault_tools.write_doc(path, old + line + '\n')


def _summary(step):
    return {'id': step.id, 'needs_confirm': step.needs_confirm, 'description': step.description}


def report_for(vault, dry_run=False):
    state = vault_format.status(vault)
    return {'ok': True, 'vault': str(vault), 'status': state, 'format': vault_format.read_format(vault), 'plugin_format': vault_format.FORMAT,
            'dry_run': dry_run, 'read_only': state == vault_format.NEWER, 'busy': False, 'pending': [], 'applied': [], 'needs_confirm': [],
            'backups': []}


def run(vault, allow_confirm=False, dry_run=False, now=None):
    """移行を行う。報告の辞書を返す（ok・status・pending・applied・needs_confirm・backups・read_only・busy・message）。
    確認が要る段は、allow_confirm=False のときは適用せず、needs_confirm に出す。"""
    vault = Path(vault)
    report = report_for(vault, dry_run)
    state = report['status']
    if state == vault_format.NEWER:
        report['message'] = '記憶フォルダがこのプラグインより新しい形式なので、読むだけにして何も変えませんでした。プラグインを更新してください。'
        return report
    if state == vault_format.UNREADABLE:
        report.update(ok=False, message='.agent/format.json を読めないので、何も変えませんでした（直すか、別の場所へ動かしてからもう一度実行してください。消しません）。')
        return report
    pending = plan(vault)
    report['pending'] = [_summary(s) for s in pending]
    report['needs_confirm'] = [_summary(s) for s in pending if s.needs_confirm and not allow_confirm]
    if dry_run:
        report['message'] = '移行の予定は %d 段です（何も書いていません）。' % len(pending) if pending else '移行するものはありません。'
        return report
    if not pending:
        report['message'] = '移行するものはありません。'
        return report
    try:
        with vault_tools.locked(vault):
            now = now or vault_tools.now_local()
            day = now.strftime('%Y-%m-%d')
            # ロックを取れてから、予定を作り直す（待っているあいだに別の実行が済ませていることがある）
            pending = plan(vault)
            for step in pending:
                if step.needs_confirm and not allow_confirm:
                    break   # この先の段は、この段のあとでないと適用できない
                report['backups'].extend(backup_files(vault, step.files(vault), day))
                step.apply(vault)
                if not step.additive:
                    vault_format.write_marker(vault, step.to_format)
                _log(vault, step, now)
                report['applied'].append(step.id)
    except vault_format.FormatTooNew as error:
        report['read_only'] = True
        report['message'] = str(error)
        return report
    except ValueError as error:   # ロックが取れない（ほかの処理が書き込み中）など
        if report['applied']:
            report.update(ok=False, message='移行の途中で止まりました: %s' % error)
        else:
            report.update(busy=True, message='何もしませんでした（%s）' % error)
        return report
    except OSError as error:
        report.update(ok=False, message='移行できませんでした（控えは .agent/backups/migrations/ にあります）: %s' % error)
        return report
    remaining = [_summary(s) for s in plan(vault)]
    report['pending'] = remaining
    report['needs_confirm'] = [s for s in remaining if s['needs_confirm']]
    report['status'] = vault_format.status(vault)
    report['format'] = vault_format.read_format(vault)
    report['message'] = '移行を %d 段適用しました。' % len(report['applied']) if report['applied'] else '移行するものはありません。'
    return report


def render(report, out):
    out('記憶フォルダ: %s' % report['vault'])
    out('形式: %s' % vault_format.describe(report['status']))
    out(report.get('message', ''))
    for step in report['applied']:
        out('  適用: %s' % step)
    for path in report['backups']:
        out('  控え: %s' % path)
    shown = report['needs_confirm'] if not report['dry_run'] else report['pending']
    for step in shown:
        out('  %s%s: %s' % ('（確認が要る）' if step['needs_confirm'] else '', step['id'], step['description']))
    if report['needs_confirm']:
        out('確認が要る段があります。控えを取ってから適用するには --yes を付けて実行してください。')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--vault', help='記憶フォルダ（省略すると設定から）')
    parser.add_argument('--json', action='store_true', help='結果を JSON で表示する')
    parser.add_argument('--dry-run', action='store_true', help='予定を表示するだけで、何も書かない')
    parser.add_argument('--yes', action='store_true', help='確認が要る段（文章を動かす・名前を変える段）も適用する')
    args = parser.parse_args(argv)
    work_config.friendly_errors()
    root, reason = vault_tools.resolve_vault(args.vault)
    if root is None:
        if args.json:
            vault_tools.emit(vault_tools.fail(reason))
        else:
            sys.stderr.write(reason + '\n')
        return 1
    report = run(root, allow_confirm=args.yes, dry_run=args.dry_run)
    if args.json:
        vault_tools.emit(report)
    else:
        render(report, print)
    return 0 if report['ok'] else 1


if __name__ == '__main__':
    sys.exit(main())
