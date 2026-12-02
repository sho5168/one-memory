"""台帳の合流（夜間に1台だけが行う）: 各端末の台帳（ledger/）にあって、決定ログ・日記にまだ無い行を、決定ログと日記へ足す。

    python -X utf8 scripts/ledger_fold.py            # 予定だけ表示（何も書かない）。JSON
    python -X utf8 scripts/ledger_fold.py --apply    # 実際に足す
    python -X utf8 scripts/ledger_fold.py --apply --catch-up   # 今日より前の件だけ足す（セッション開始時の追いつき。裏で動く）

- 台帳モード（記憶フォルダに台帳フォルダ ledger/ がある）のときだけ働く。無ければ ledger を false にして何もしない。
- 決定: 「- YYYY-MM-DD [分野] 内容（出どころ） ^ID」を、決定ログの先頭（memory_append.py の decision と同じ場所）へ足す。古い日付の件から順に足すので、足した分は新しい順に並ぶ。
- ログ: 「- 本文 ^ID」を、その日の日記（日記フォルダ/YYYY-MM-DD.md）の「ログ」節の末尾へ足す。日記が無ければ雛形から作る。
- 合流済みかは、ID、または日付と本文が同じ行があるか（決定ログと月別ファイル／その日の日記）で決める。何度実行しても、足すのは無い行だけ。
- 既存の行は1行も消さない・書き換えない。台帳のファイルには書かない・消さない。置き換えられた件（「（置換: ^ID）」）も、前の行を消さずに両方足す（読むときに除く）。
- 書いたら読み戻して、元の行が全部残り、足した行があることを確かめる。失敗したら、すでに書いた既存のファイルを元に戻し、ok を false にして理由を出す
  （新しく作った日記は消さない）。書き込みはロックして行う。
- 足したあと、boot.md と索引（.agent/build/）を作り直す（失敗しても結果は変えない）。
- 記憶フォルダがローカルでないときは ok を false にして、終了コード 1 で終わる。
- 追いつき合流（--catch-up）: 今日より前の日付の件だけを足す。Mac など夜に閉じているPCでも、その日の最初のセッション開始（memory_boot.py）が裏で呼ぶ。
  足し終えたら記憶フォルダの .agent/ledger-fold.json に {"last": 今日, "device": 端末名} を書く（--apply だけのときも書く）。同じ日に合流済みの印があれば、始めない。
  切るには、環境変数 WORK_AGENT_LEDGER_CATCHUP=0、または設定の "ledger_catchup": false。
- 複数のPCが同時に合流すると競合コピーの元になるので、夜間の定期実行は1台だけに設定する（ほかのPCは台帳へ書くだけ）。
"""
import argparse
import sys
from collections import Counter

import ledger
import memory_append
import memory_boot
import memory_compile
import vault_names
import vault_tools
import work_config


def plan(root, names, before=None):
    """合流する予定。{'decisions': [件…], 'logs': [件…]}（日付・時刻の順）。before（YYYY-MM-DD）を渡すと、それより前の日付の件だけ。"""
    todo = ledger.unfolded(root, names)
    if before:
        todo = [a for a in todo if a['date'] < str(before)]
    return {'decisions': [a for a in todo if a['kind'] == 'decision'], 'logs': [a for a in todo if a['kind'] == 'log']}


def describe(atom):
    return {'id': atom['id'], 'date': atom['date'], 'line': ledger.view_line(atom), 'from': atom['file']}


def decisions_text(root, names, atoms):
    """決定ログの新しい本文。(パス, 元の本文, 元の改行, BOM, 新しい本文, 足した行の位置と行の一覧, 作るか)。"""
    path = root / names['decisions']
    created = not path.is_file()
    if created:
        body, newline, bom = memory_append.template('decisions.md'), '\n', False
    else:
        body, newline, bom = vault_tools.read_doc(path, strict=True)
    lines = body.split('\n')
    current, added = lines, []
    for atom in atoms:
        new_line = ledger.view_line(atom)
        current, position = memory_append.insert_decision(current, new_line)
        added.append(new_line)
    text = '\n'.join(current)
    if not text.endswith('\n'):
        text += '\n'
    return path, body, newline, bom, text, added, created


def diary_text(root, names, day, atoms):
    path = root / names['diary'] / (day + '.md')
    created = not path.is_file()
    if created:
        body, newline, bom = memory_append.diary_template(vault_tools.parse_date(day)), '\n', False
    else:
        body, newline, bom = vault_tools.read_doc(path, strict=True)
    current, added = body.split('\n'), []
    for atom in atoms:
        new_line = ledger.view_line(atom)
        current, _ = memory_append.insert_log(current, new_line)
        added.append(new_line)
    text = '\n'.join(current)
    if not text.endswith('\n'):
        text += '\n'
    return path, body, newline, bom, text, added, created


def verify(path, original, new_text, added):
    """書いたあとの読み戻し: 本文が書いたとおりで、元の行が全部残り、足した行が全部ある。"""
    back, _, _ = vault_tools.read_doc(path, strict=True)
    back_lines = back.split('\n')
    if back != new_text or Counter(original.split('\n')) - Counter(back_lines) or Counter(added) - Counter(back_lines):
        raise ValueError('書いたあとの読み戻しの確認に失敗しました: %s' % path)


def apply_plan(root, names, todo):
    """予定を書く。(足した行数, 書いたファイル)。失敗したら、書いた既存のファイルを元に戻して ValueError。"""
    jobs = []   # (パス, 元の本文, 改行, BOM, 新しい本文, 足した行, 新規か)
    if todo['decisions']:
        jobs.append(decisions_text(root, names, todo['decisions']))
    days = {}
    for atom in todo['logs']:
        days.setdefault(atom['date'], []).append(atom)
    for day in sorted(days):
        jobs.append(diary_text(root, names, day, days[day]))
    done, count = [], 0
    try:
        for path, body, newline, bom, text, added, created in jobs:
            vault_tools.write_doc(path, text, newline, bom)
            done.append((path, body, newline, bom, created))
            verify(path, body, text, added)
            count += len(added)
    except (OSError, ValueError) as error:
        for path, body, newline, bom, created in reversed(done):
            if created:
                continue
            try:
                vault_tools.write_doc(path, body, newline, bom)
            except OSError:
                pass
        raise ValueError('合流に失敗したので、既存のファイルを元に戻しました: %s' % error)
    return count, [str(item[0]) for item in done]


def build(root, apply=False, catch_up=False, today=None):
    names = vault_names.load(root)
    today = today or vault_tools.today_jst()
    report = {'ok': True, 'apply': bool(apply), 'catch_up': bool(catch_up), 'ledger': ledger.enabled(root, names)}
    if not report['ledger']:
        report.update(decisions=[], logs=[], folded=0, note='台帳フォルダ（%s/）が無いので、台帳モードではありません。何もしていません' % names['ledger'])
        return report
    with vault_tools.locked(root):
        todo = plan(root, names, today if catch_up else None)
        report['decisions'] = [describe(a) for a in todo['decisions']]
        report['logs'] = [describe(a) for a in todo['logs']]
        report['folded'] = 0
        report['superseded'] = sorted(ledger.superseded(ledger.read_atoms(root, names)))
        if apply and (todo['decisions'] or todo['logs']):
            report['folded'], report['written'] = apply_plan(root, names, todo)
        if apply:
            report['marker'] = ledger.write_marker(root, today, work_config.device())
    if apply and report['folded']:
        report['boot_file'] = memory_boot.write_boot_file(root) is not None
        report['build_index'] = bool(memory_compile.compile_vault(root).get('ok'))
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--vault', help='記憶フォルダ（省略すると設定から）')
    parser.add_argument('--apply', action='store_true', help='実際に決定ログ・日記へ足す（無いときは予定だけ表示）')
    parser.add_argument('--catch-up', dest='catch_up', action='store_true', help='今日より前の日付の件だけ足す（セッション開始時の追いつき。--apply と使う）')
    args = parser.parse_args(argv)
    root, reason = vault_tools.resolve_vault(args.vault)
    if root is None:
        vault_tools.emit(vault_tools.fail(reason))
        return 1
    try:
        report = build(root, args.apply, args.catch_up)
    except (OSError, ValueError) as error:
        report = vault_tools.fail('合流できません: %s' % error)
    vault_tools.emit(report)
    return 0 if report['ok'] else 1


if __name__ == '__main__':
    sys.exit(main())
