"""旧い台帳（ledger/）の引き上げ。0.91.0 で複数PC向けの台帳モードをなくしたので、残っている行を決定ログ・日記へ移し、フォルダごと .agent/backups/ へ移す。

    python -X utf8 scripts/ledger_fold.py            # 予定だけ表示（何も書かない）。JSON
    python -X utf8 scripts/ledger_fold.py --apply    # 移して、ledger/ を .agent/backups/ledger/ へ移す

- ledger/ が無ければ ledger を false にして何もしない。PC のセッション開始（hook.py）と記憶整理（dreaming）が呼ぶ。
- 決定: 「- YYYY-MM-DD [分野] 内容（出どころ） ^ID」を、決定ログの先頭（memory_append.py の decision と同じ場所）へ足す。
- ログ: 「- 本文 ^ID」を、その日の日記の「ログ」節の末尾へ足す。日記が無ければ雛形から作る。
- 移し済みかは、ID と本文が同じ行、または日付と本文が同じ行があるかで決める。同じ ID で本文が違う件は、どちらも足し、JSON の id_collisions に出す。
- 既存の行は1行も消さない・書き換えない。書いたら読み戻して確かめ、失敗したら書いた既存のファイルを元に戻して ok を false にする（ledger/ は動かさない）。
- ledger/ の中身は消さず、.agent/backups/ledger/（同じ名前があれば ledger-2 …）へ移す。読めないファイルがあるとき（同期がまだ終わっていないなど）は移さない。
  形が違って移せなかった「- 」の行は、確認メモに1行書いて知らせる（行は移した先に残る）。
"""
import argparse
import sys
from collections import Counter
from pathlib import Path

import ledger
import memory_append
import memory_boot
import memory_compile
import vault_names
import vault_settings
import vault_tools


def masked_atom(atom, banned):
    """件のコピー。設定の禁止語は「■■」に置き換える（memory_append --mask と同じ。台帳の元の行は直さない）。
    ID は台帳の行のものを残すので、合流済みかの判定（ID）は変わらない。"""
    if not banned:
        return atom
    copy = dict(atom)
    copy['text'] = vault_settings.mask(atom['text'], banned)
    copy['file'] = vault_settings.mask(atom.get('file', ''), banned)
    return copy


def plan(root, names):
    """合流する予定。{'decisions': [件…], 'logs': [件…]}（日付・時刻の順）。
    禁止語を含む件は、決定ログ・日記・JSON の出力のどれにも、語を「■■」に置き換えた形でだけ出す（機密を広げない）。"""
    banned = vault_settings.load(root)['banned']
    todo = [masked_atom(a, banned) for a in ledger.unfolded(root, names)]
    return {'decisions': [a for a in todo if a['kind'] == 'decision'], 'logs': [a for a in todo if a['kind'] == 'log']}


def describe(atom):
    return {'id': atom['id'], 'date': atom['date'], 'line': ledger.view_line(atom), 'from': atom['file']}


def decisions_text(root, names, atoms):
    """決定ログの新しい本文。(パス, 元の本文, 元の改行, BOM, 新しい本文, 足した行の位置と行の一覧, 作るか)。"""
    path = vault_names.inside(root, names['decisions'])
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
    path = vault_names.inside(root, names['diary'], day + '.md')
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


def check_files(root, names):
    """(読めないファイル, 形が違って移せない「- 」の行の数)。"""
    unreadable, leftover = [], 0
    for path in ledger.files(root, names):
        try:
            text, _, _ = vault_tools.read_doc(path, strict=True)
        except (OSError, ValueError):
            unreadable.append(path.relative_to(root).as_posix())
            continue
        leftover += sum(1 for line in text.split('\n') if line.startswith('- ') and ledger.parse_line(line) is None)
    return unreadable, leftover


def move_aside(root, names):
    """ledger/ を .agent/backups/ の下へ移す（消さない）。移した先の相対パス。記憶フォルダの外を指すリンクは動かさず None。"""
    source = Path(root) / names['ledger']
    if source.is_symlink() or vault_names.safe_inside(root, names['ledger']) is None:
        return None
    number = 1
    while True:
        name = 'ledger' if number == 1 else 'ledger-%d' % number
        target = vault_names.inside(root, '.agent', 'backups', name)
        if not target.exists():
            break
        number += 1
    target.parent.mkdir(parents=True, exist_ok=True)
    source.rename(target)
    return (Path('.agent') / 'backups' / name).as_posix()


def note_leftover(root, names, moved_to, count):
    path = vault_names.inside(root, names['review'])
    if path.is_file():
        body, newline, bom = vault_tools.read_doc(path, strict=True)
    else:
        body, newline, bom = memory_append.template('review-notes.md'), '\n', False
    line = '- %s [確認] 旧い台帳に、形が違って決定ログ・日記へ移せなかった行が%d件あります（%s/） — 未解決' % (
        vault_tools.today_local().isoformat(), count, moved_to or names['ledger'])
    vault_tools.write_doc(path, body.rstrip('\n') + '\n' + line + '\n', newline, bom)


def retire_quietly(root):
    """セッション開始で呼ぶ。ledger/ があれば引き上げて、知らせる1行を返す。無い・失敗は None（会話は止めない）。"""
    try:
        if not ledger.enabled(root, vault_names.load(root)):
            return None
        report = build(Path(root), apply=True)
        if not report.get('moved_to'):
            return None
        return '[形の維持] 旧い %s/ の記録を決定ログ・日記へ移し（%d行）、フォルダは %s/ へ移しました。' % (
            vault_names.load(root)['ledger'].rstrip('/'), report['folded'], report['moved_to'])
    except Exception:
        return None


def build(root, apply=False):
    names = vault_names.load(root)
    report = {'ok': True, 'apply': bool(apply), 'ledger': ledger.enabled(root, names), 'moved_to': None}
    if not report['ledger']:
        report.update(decisions=[], logs=[], folded=0, note='台帳フォルダ（%s/）は無いので、何もしていません' % names['ledger'])
        return report
    with vault_tools.locked(root):
        todo = plan(root, names)
        report['decisions'] = [describe(a) for a in todo['decisions']]
        report['logs'] = [describe(a) for a in todo['logs']]
        report['folded'] = 0
        every = ledger.read_atoms(root, names)
        report['superseded'] = sorted(ledger.superseded(every))
        # 同じ ID で本文が違う件（24ビットの ID の衝突）は、どちらも合流し、ここに知らせる。名乗った ^ID が計算と違う行も知らせる
        banned = vault_settings.load(root)['banned']
        report['id_collisions'] = [{'id': ident, 'lines': [ledger.view_line(masked_atom(a, banned)) for a in found]}
                                   for ident, found in sorted(ledger.collisions(every).items())]
        report['id_mismatched'] = [{'file': a['file'], 'claimed': a['claimed'], 'computed': a['id']} for a in ledger.mismatched_claims(every)]
        if apply:
            unreadable, leftover = check_files(root, names)
            if unreadable:
                raise ValueError('読めない台帳のファイルがあるので、何もしていません: %s' % '・'.join(unreadable))
            if todo['decisions'] or todo['logs']:
                report['folded'], report['written'] = apply_plan(root, names, todo)
            report['moved_to'] = move_aside(root, names)
            if leftover:
                note_leftover(root, names, report['moved_to'], leftover)
    if apply and (report['folded'] or report['moved_to']):
        report['boot_file'] = memory_boot.write_boot_file(root) is not None
        report['build_index'] = bool(memory_compile.compile_vault(root).get('ok'))
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--vault', help='記憶フォルダ（省略すると設定から）')
    parser.add_argument('--apply', action='store_true', help='実際に移す（無いときは予定だけ表示）')
    args = parser.parse_args(argv)
    root, reason = vault_tools.resolve_vault(args.vault)
    if root is None:
        vault_tools.emit(vault_tools.fail(reason))
        return 1
    try:
        report = build(root, args.apply)
    except (OSError, ValueError) as error:
        report = vault_tools.fail('合流できません: %s' % error)
    vault_tools.emit(report)
    return 0 if report['ok'] else 1


if __name__ == '__main__':
    sys.exit(main())
