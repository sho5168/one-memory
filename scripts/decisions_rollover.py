"""決定ログの月送り: --days（既定31）日より古い行を、月別ファイルへ移す。

    python -X utf8 scripts/decisions_rollover.py            # 予定だけ表示（何も書かない）
    python -X utf8 scripts/decisions_rollover.py --apply    # 実際に移す

- 月別ファイルは、決定ログと同じ場所の「決定ログの名前（拡張子なし）」のフォルダに置く（decisions.md → decisions/YYYY-MM.md、覚えたこと.md → 覚えたこと/YYYY-MM.md）。
- 対象は「- YYYY-MM-DD」で始まる行。その直後に続くインデント付きの行（続き）は、いっしょに移す。見出しと説明（最初の日付の行より前）は残す。
- 月別ファイルは新しい順。無ければ「# <名前> YYYY-MM」の見出しで作り、日付順（新しい順）に差し込む。すでに同じ行があれば重ねない。
- --apply の手順: 月別ファイルを書く → 読み戻して、移す行が全部あることを確かめる → 決定ログを書き換える → 読み戻して、
  「元の行 = 残した行 + 移した行」（行の数まで同じ）を確かめる。確かめに失敗したら決定ログには触れず、ok を false にして理由を出す。
- 1行も消さない。書き込みはロックして1つずつ行う。
- 記憶フォルダがローカルでない・決定ログが無いときは ok を false にして、終了コード 1 で終わる。
"""
import argparse
import re
import sys
from collections import Counter
from datetime import timedelta
from pathlib import Path

import vault_names
import vault_tools

DATED = vault_tools.DATED
CONTINUATION = re.compile(r'^[ \t]+\S')


def split_blocks(lines):
    """行のリストを (先頭の行, 日付の行ごとのまとまり, 日付の行より後のそれ以外の行) に分ける。まとまりは [日付, [行…]]。"""
    head, blocks, rest = [], [], []
    index = 0
    while index < len(lines):
        found = DATED.match(lines[index])
        if not found:
            (head if not blocks else rest).append(lines[index])
            index += 1
            continue
        block = [lines[index]]
        index += 1
        while index < len(lines) and CONTINUATION.match(lines[index]):
            block.append(lines[index])
            index += 1
        blocks.append([found.group(1), block])
    return head, blocks, rest


def plan(text, today, days):
    """決定ログの本文から {月: [まとまり…]} と、残す行（元の順）を出す。"""
    lines = text.split('\n')
    cutoff = today - timedelta(days=days)
    moved, kept = {}, []
    index = 0
    while index < len(lines):
        found = DATED.match(lines[index])
        end = index + 1
        if found:
            while end < len(lines) and CONTINUATION.match(lines[end]):
                end += 1
        old = False
        if found:
            try:
                old = vault_tools.parse_date(found.group(1)) < cutoff
            except ValueError:
                old = False
        if old:
            moved.setdefault(found.group(1)[:7], []).append([found.group(1), lines[index:end]])
        else:
            kept.extend(lines[index:end])
        index = end
    return moved, kept


def merge_month(existing_text, stem, month, new_blocks):
    """月別ファイルの本文（無ければ None）に、新しいまとまりを日付順（新しい順）で差し込んだ本文を返す。"""
    if existing_text is None:
        head, blocks, rest = ['# %s %s' % (stem, month), ''], [], []
        trailing = True
    else:
        trailing = existing_text.endswith('\n')
        body = existing_text[:-1] if trailing else existing_text
        head, blocks, rest = split_blocks(body.split('\n'))
        trailing = True
    present = set(tuple(b[1]) for b in blocks)
    added = 0
    for date_text, block in new_blocks:
        if tuple(block) in present:
            continue
        present.add(tuple(block))
        blocks.append([date_text, block])
        added += 1
    blocks.sort(key=lambda b: b[0], reverse=True)  # 同じ日付は、元の順（既存が先）のまま
    lines = list(head)
    for _, block in blocks:
        lines.extend(block)
    lines.extend(rest)
    return '\n'.join(lines) + ('\n' if trailing else ''), added


def unique_lines(blocks):
    """移すまとまりの行を、merge_month と同じく「同じ内容のまとまりは1件」に畳んで並べる（重複した古い行で読み戻しが恒久失敗しないように）。"""
    seen, lines = set(), []
    for _, block in blocks:
        if tuple(block) in seen:
            continue
        seen.add(tuple(block))
        lines.extend(block)
    return lines


def verify_subset(needed, text):
    """needed の行が、text の行に（個数まで）含まれるか。"""
    return not (Counter(needed) - Counter(text.split('\n')))


def build(root, today, days=31, apply=False):
    names = vault_names.load(root)
    log_path = vault_names.inside(root, names['decisions'])
    if not log_path.is_file():
        return vault_tools.fail('決定ログ（%s）がありません' % names['decisions'])
    month_rel = vault_names.monthly_dir(names)
    stem = month_rel.name
    month_dir = vault_names.inside(root, month_rel)
    report = {'ok': True, 'apply': bool(apply), 'decisions': names['decisions'], 'days': days,
              'cutoff': (today - timedelta(days=days)).isoformat()}

    def run():
        text, newline, bom = vault_tools.read_doc(log_path, strict=True)
        moved, kept = plan(text, today, days)
        months = {}
        for month in sorted(moved):
            blocks = moved[month]
            months[month] = {'entries': len(blocks), 'lines': sum(len(b[1]) for b in blocks),
                             'file': (month_dir.relative_to(root) / (month + '.md')).as_posix()}
        report['months'] = months
        report['lines_to_move'] = sum(m['lines'] for m in months.values())
        if not apply or not moved:
            report['written'] = False
            return report
        for month in sorted(moved):
            path = vault_names.safe_inside(root, month_dir.relative_to(root), month + '.md')
            if path is None:
                return vault_tools.fail('月別ファイルが記憶フォルダの外を指しています。決定ログは変えていません: %s' % (month + '.md'))
            if path.is_file():
                old_text, month_newline, month_bom = vault_tools.read_doc(path, strict=True)
            else:
                old_text, month_newline, month_bom = None, newline, False
            new_text, added = merge_month(old_text, stem, month, moved[month])
            vault_tools.write_doc(path, new_text, month_newline, month_bom)
            back, _, _ = vault_tools.read_doc(path, strict=True)
            needed = unique_lines(moved[month])
            if back != new_text or not verify_subset(needed, back) or (old_text is not None and not verify_subset(old_text.split('\n'), back)):
                return vault_tools.fail('月別ファイルの確認に失敗しました。決定ログは変えていません: %s' % path)
            months[month]['added'] = added
        current, _, _ = vault_tools.read_doc(log_path, strict=True)
        if current != text:
            return vault_tools.fail('処理の途中で決定ログが変わりました。決定ログは変えていません。もう一度実行してください')
        moved_lines = [line for blocks in moved.values() for _, block in blocks for line in block]
        new_log = '\n'.join(kept)
        if Counter(text.split('\n')) != Counter(kept) + Counter(moved_lines) or len(text.split('\n')) != len(kept) + len(moved_lines):
            return vault_tools.fail('行の数が合いません。決定ログは変えていません')
        vault_tools.write_doc(log_path, new_log, newline, bom)
        back, _, _ = vault_tools.read_doc(log_path, strict=True)
        if back != new_log:
            # 書いた直後の読み戻しが違う: 元の本文へ戻す
            vault_tools.write_doc(log_path, text, newline, bom)
            return vault_tools.fail('決定ログの読み戻しが一致しませんでした。元に戻しました')
        report['written'] = True
        return report

    if not apply:
        return run()
    with vault_tools.locked(root):
        return run()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--vault', help='記憶フォルダ（省略すると設定から）')
    parser.add_argument('--days', type=int, default=31, help='これより古い行を移す（既定 31 日）')
    parser.add_argument('--apply', action='store_true', help='実際に書く（省略すると予定だけ表示）')
    parser.add_argument('--today', help='今日の日付 YYYY-MM-DD（試験用。既定はローカル時刻の今日）')
    args = parser.parse_args(argv)
    root, reason = vault_tools.resolve_vault(args.vault)
    if root is None:
        vault_tools.emit(vault_tools.fail(reason))
        return 1
    try:
        today = vault_tools.parse_date(args.today) if args.today else vault_tools.today_local()
        report = build(root, today, args.days, args.apply)
    except (OSError, ValueError) as error:
        report = vault_tools.fail('決定ログを移せません: %s' % error)
    vault_tools.emit(report)
    return 0 if report['ok'] else 1


if __name__ == '__main__':
    sys.exit(main())
