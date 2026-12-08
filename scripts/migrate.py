"""記憶フォルダの形式を、プラグインの新しい版に合わせる移行の道具。

    python -X utf8 scripts/migrate.py [--vault PATH] [--json] [--dry-run] [--yes]

- 何もつけない: 移行の予定を表示し、自動でよい段（確認が要らない段）だけを適用する。
- --dry-run: 予定を表示するだけ（何も書かない）。
- --yes: 利用者の文章を動かす・名前を変える段（確認が要る段）も適用する。
- 記憶フォルダの場所は他の道具と同じく設定から読む（--vault で上書き）。ローカルのフォルダだけ。
- 適用の前に、段が触るファイルを <記憶フォルダ>/archive/migrations/YYYY-MM-DD/<元の相対パス> に控える（日付はこの PC のローカル時刻。
  すでに控えがあれば上書きせず、後ろに番号を付ける）。ファイルは消さない。
- 適用したら、.agent/format.json を更新し、.agent/migrations.log に1段1行（ローカル時刻・段の ID・プラグインの版）を足す。
- 何度実行しても同じ（適用済みの段は予定に出ない）。ほかの処理が書き込み中のときは何もせず、そう伝える。
- 記憶フォルダの形式がこのプラグインより新しいときは、何もしない（読むだけ。プラグインの更新を勧める）。

段（MIGRATIONS）の足し方は docs/migrations.md。
"""
import argparse
import json
import shutil
import sys
from pathlib import Path

import vault_format
import vault_names
import vault_tools
import work_config

LOG_NAME = 'migrations.log'
BACKUP_FOLDER = 'migrations'


class Step(object):
    """移行の1段。apply は何度呼んでも同じ結果になる（冪等）ように書く。"""

    def __init__(self, id, from_format, to_format, needs_confirm, description, files, apply):
        self.id = id
        self.from_format = from_format       # この段を適用する前の形式の版。None は、印の無い古い記憶フォルダ
        self.to_format = to_format           # 適用したあとの版
        self.needs_confirm = needs_confirm   # 利用者の文章を含むファイルを動かす・名前を変えるときは True（--yes がないと適用しない）
        self.description = description       # 日本語の説明
        self.files = files                   # files(vault) -> この段が触る既存のファイルの Path の一覧（控えを取る対象）
        self.apply = apply                   # apply(vault)


def _marker_files(vault):
    path = vault_format.marker_path(vault)
    return [path] if path is not None else []


def _write_marker_step(vault):
    vault_format.write_marker(vault, 1)


# 古い順。新しい段は末尾へ足す（docs/migrations.md）。
MIGRATIONS = [
    Step('0001-format-marker', None, 1, False,
         '記憶フォルダに形式の印（.agent/format.json）を足します（中身のファイルは変えません）',
         _marker_files, _write_marker_step),
]


def plan(vault):
    """これから適用する段の一覧（古い順）。いまの形式から、つながる段だけを数える（確認が要る段が先にあれば、その先の段もまだ出る）。"""
    state = vault_format.status(vault)
    if state in (vault_format.NEWER, vault_format.UNREADABLE):
        return []
    current = vault_format.read_format(vault)   # 印が無ければ None
    steps = []
    for step in MIGRATIONS:
        if step.from_format == current:
            steps.append(step)
            current = step.to_format
    return steps


def _backup_root(vault, day):
    try:
        archive = vault_names.load(vault)['archive']
    except Exception:
        archive = 'archive'
    return vault_names.inside(vault, archive, BACKUP_FOLDER, day)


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
    """既にあるファイルを archive/migrations/<日付>/<相対パス> へ写す。写した先の相対パスの一覧。元は動かさない・消さない。"""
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
        report.update(ok=False, message='移行できませんでした（控えは archive/migrations/ にあります）: %s' % error)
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
