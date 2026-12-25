"""同期の競合コピー（OneDrive・Google ドライブ・Dropbox などが、別々のPCで同時に直されたときに作る別名のファイル）を見つけ、
決定ログ・確認メモ・日記は行の和集合で元のファイルへ統合する道具。標準ライブラリだけ（Python 3.9 互換）。

    python -X utf8 scripts/conflict_merge.py             # 予定だけ表示（何も書き換えない）
    python -X utf8 scripts/conflict_merge.py --apply     # 統合して、コピーを消し、確認メモに1行足す

見つける名前の形（例は decisions.md の場合）:
- OneDrive: `decisions-LAPTOP-AB12.md`（元の名前 + `-` + PC の名前。元のファイルが同じフォルダにあるときだけ）
- Google ドライブ・Windows: `decisions (1).md`・`decisions - コピー.md`・`decisions のコピー.md`・`decisions copy.md`
- Dropbox: `decisions (LAPTOP's conflicted copy 2026-11-28).md`
- 日本語の環境: `decisions (競合 2026-11-28).md`・`decisions（競合コピー）.md`

統合するのは、決定ログ・確認メモ・日記（日記フォルダの .md）だけ。ほかのファイルの競合コピーは触らず、unmerged に出す（呼び出し側が確認メモへ書く）。
- 統合は「行の和集合」: 元のファイルの行は順番も内容もそのまま残し、コピーにだけある行を、コピーの中で直前にあった共通の行の次へ差し込む。
  同じ内容の行は1つにする（「- 」で始まる項目は、続きのインデント行も1まとまりで比べる）。空行は足さない（ただし、インデントで始まる行が直前の「- 」の項目の続きに読まれてしまうときだけ、分ける空行を1つ入れる）。
- 設定の禁止語を含むコピーの行は、「■■」に置き換えて入れる（台帳の合流と同じ。このときだけ、コピーは控えに残す）。
- 書いたあとに読み戻し、元の行とコピーの行が全部残っていることを確かめる。確かめられなければ何も動かさない。
- 読み戻して全部あることを確かめたコピーは消す。伏せ字にした行があるコピーだけは、`.agent/backups/sync-conflicts-YYYY-MM-DD/` へ移す（同名があれば連番）。確認メモの先頭へ解決済みの1行を足す。
- 書き込みはロックして行う。出力は JSON。記憶フォルダがローカルでないときは ok を false にして、終了コード 1。
"""
import argparse
import re
import sys
from pathlib import Path

import vault_names
import vault_settings
import vault_tools

# 元の名前が分かる形（元のファイルの有無を問わない）
COPY_SUFFIX = re.compile(r'(?:\s*\(\d+\)|\s*[-_ ]?copy(?:\s*\d+)?|\s*のコピー(?:\s*\(?\d+\)?)?|\s*-\s*コピー)\s*$', re.I)
COPY_PREFIX = re.compile(r'^(?:copy of |コピー\s*[~～]\s*)', re.I)
DROPBOX_SUFFIX = re.compile(r'\s*\([^()]*conflicted copy[^()]*\)\s*$|\s*\([^()]*case conflict[^()]*\)\s*$', re.I)
JAPANESE_SUFFIX = re.compile(r'\s*[(（][^()（）]*競合[^()（）]*[)）]\s*$')
# OneDrive: 元の名前 + "-" + PC の名前（英大文字を含む）
UPPER = re.compile(r'[A-Z]')
PC_SUFFIX = re.compile(r'^(?=.*[A-Z])[A-Za-z0-9][A-Za-z0-9_]*(?:-[A-Za-z0-9_]+)*$')


def strip_conflict(stem):
    """名前（拡張子なし）から、元の名前を返す。競合コピーの形でなければ None。元のファイルの有無は見ない形だけ。"""
    for pattern in (DROPBOX_SUFFIX, JAPANESE_SUFFIX, COPY_SUFFIX):
        base = pattern.sub('', stem)
        if base != stem and base.strip():
            return base.strip()
    base = COPY_PREFIX.sub('', stem)
    if base != stem and base.strip():
        return base.strip()
    return None


def conflict_original(name, siblings=None):
    """ファイル名が同期の競合コピーなら、元のファイル名を返す。違えば None。
    OneDrive の「-PC名」の形は、同じフォルダ（siblings: ファイル名の集まり）に元のファイルがあるときだけ競合とみなす。"""
    # 大半のファイル名は競合コピーの形ではない。正規表現や兄弟ファイルの表を作る前に、形のかけらも無い名前をはじく
    maybe_copy = ')' in name or '）' in name or 'コピー' in name or 'copy' in name.lower()
    maybe_pc = bool(siblings) and '-' in name and UPPER.search(name) is not None
    if not (maybe_copy or maybe_pc):
        return None
    path = Path(name)
    stem, suffix = path.stem, path.suffix
    base = strip_conflict(stem)
    if base is not None:
        return base + suffix
    if siblings:
        lowered = dict((s.lower(), s) for s in siblings)
        parts = stem.split('-')
        for cut in range(len(parts) - 1, 0, -1):
            head, tail = '-'.join(parts[:cut]), '-'.join(parts[cut:])
            if PC_SUFFIX.match(tail) and (head + suffix).lower() in lowered and (head + suffix).lower() != name.lower():
                return lowered[(head + suffix).lower()]
    return None


def blocks_of(text):
    """本文を、比べる単位（ブロック）の行のリストにする。「- 」で始まる行は、続くインデント行までを1つにする。"""
    blocks = []
    for line in text.split('\n'):
        line = line.rstrip()
        if blocks and line[:1] in (' ', '\t') and blocks[-1].startswith(('- ', '* ')):
            blocks[-1] += '\n' + line
        else:
            blocks.append(line)
    return blocks


def masked_block(block, banned):
    """コピーから足すブロックの、禁止語を「■■」に置き換えた形（台帳の合流 ledger_fold と同じ。元の本文の行・コピーのファイルは直さない）。"""
    return vault_settings.mask_all(vault_settings.mask(block, banned), banned) if banned else block


def union_merge(base_text, other_text, banned=None):
    """行の和集合。(統合後の本文, 足したブロックのリスト)。元の本文の行は順番も内容もそのまま残る。
    banned（設定の禁止語）があれば、コピーから足すブロックだけ、禁止語を「■■」に置き換えて入れる。"""
    base_blocks = blocks_of(base_text)
    seen = set(b for b in base_blocks if b.strip())
    other_blocks = blocks_of(other_text)
    inserts = {}   # 元の何番目のブロックの「次」に入れるか -> [ブロック]
    leading = []   # 直前の共通ブロックが無いもの
    added, anchor_index = [], None
    index_of = {}
    for number, block in enumerate(base_blocks):
        if block.strip():
            index_of.setdefault(block, number)
    for block in other_blocks:
        if not block.strip():
            continue
        if block in index_of:
            anchor_index = index_of[block]
            continue
        if block in seen:   # コピーの中での重複
            continue
        seen.add(block)
        block = masked_block(block, banned)
        added.append(block)
        if anchor_index is None:
            leading.append(block)
        else:
            inserts.setdefault(anchor_index, []).append(block)
    result = []

    def push(block):
        # インデントで始まるブロックが、直前の「- 」の項目の続きとして読まれる（blocks_of が1つにする）ときは、前に空行を入れて分ける
        if block[:1] in (' ', '\t') and result and result[-1].startswith(('- ', '* ')):
            result.append('')
        result.append(block)
    # 先頭に来るべきものは、最初の「- 」の項目の手前（見出し・説明の後）へ
    first_item = next((n for n, b in enumerate(base_blocks) if b.startswith(('- ', '* '))), None)
    for number, block in enumerate(base_blocks):
        if leading and number == (first_item if first_item is not None else len(base_blocks)):
            for item in leading:
                push(item)
            leading = []
        push(block)
        for item in inserts.get(number, []):
            push(item)
    if leading:
        while result and result[-1] == '':
            result.pop()
        for item in leading:
            push(item)
        result.append('')
    text = '\n'.join(result)
    if base_text.endswith('\n') and not text.endswith('\n'):
        text += '\n'
    return text, added


def mergeable_kind(names, rel_folder, original_name):
    """統合してよいファイルなら '決定ログ'・'確認メモ'・'日記'。違えば None。rel_folder は記憶フォルダからの相対（Path）。"""
    rel = (rel_folder / original_name).as_posix()   # 実名は 'Notes/decisions.md' のような多段でもよいので、相対パスで比べる
    if rel == names['decisions']:
        return '決定ログ'
    if rel == names['review']:
        return '確認メモ'
    diary = Path(names['diary']).parts
    if diary and rel_folder.parts[:len(diary)] == diary and original_name.lower().endswith('.md'):
        return '日記'
    return None


def find_conflicts(root, names=None):
    """記憶フォルダの中の競合コピー [{'folder', 'name', 'original', 'original_exists', 'kind'}]。隠しファイルとアーカイブの中は見ない。"""
    names = names or vault_names.load(root)
    found = []
    root_real = Path(root).resolve()
    pending = [(Path('.'), root_real, frozenset([root_real]))]
    while pending:
        current, current_real, chain = pending.pop(0)
        try:
            children = sorted((p for p in (root / current).iterdir() if not p.name.startswith('.')), key=lambda p: p.name)
        except OSError:
            continue
        files = set(p.name for p in children if p.is_file())
        for child in children:
            real = vault_names.child_real(root_real, current_real, child, child.name)   # 記憶フォルダの外を指すリンクは見ない
            if real is None:
                continue
            if child.is_dir():
                if real not in chain and (current / child.name).as_posix() != names['archive']:
                    pending.append((current / child.name, real, chain | {real}))
                continue
            original = conflict_original(child.name, files)
            if (current / child.name).as_posix() == names['decisions'] != names.get('decisions_canonical', names['decisions']):
                continue   # 決定ログとして読んでいる番号つきのファイル（vault_names.load）は、競合コピーに数えない
            if original is None:
                continue
            found.append({'folder': current, 'name': child.name, 'original': original,
                          'original_exists': original in files,
                          'kind': mergeable_kind(names, current, original)})
    return found


def unique_target(folder, name):
    target = folder / name
    number = 2
    while target.exists():
        target = folder / ('%s (%d)%s' % (Path(name).stem, number, Path(name).suffix))
        number += 1
    return target


def add_review_line(root, names, line):
    """確認メモの先頭の項目の手前へ1行足す（無ければ作る）。"""
    path = vault_names.safe_inside(root, names['review'])
    if path is None:
        raise ValueError('確認メモが記憶フォルダの外を指しています（書きません）: %s' % names['review'])
    if path.is_file():
        text, newline, bom = vault_tools.read_doc(path, strict=True)
    else:
        text, newline, bom = '# 確認メモ\n\n', '\n', False
    lines = text.split('\n')
    position = next((n for n, l in enumerate(lines) if l.startswith('- ')), None)
    if position is None:
        while lines and lines[-1] == '':
            lines.pop()
        lines.extend(['', line, ''])
    else:
        lines.insert(position, line)
    vault_tools.write_doc(path, '\n'.join(lines), newline, bom)


def merge_one(root, names, item, today, apply):
    rel = item['folder']
    copy_path = root / rel / item['name']
    original_path = vault_names.safe_inside(root, rel, item['original'])
    entry = {'path': (rel / item['name']).as_posix(), 'original': (rel / item['original']).as_posix(), 'kind': item['kind']}
    if item['kind'] is None:
        entry['reason'] = '決定ログ・確認メモ・日記ではないので、統合しません（両方残します）'
        return entry, False
    if not item['original_exists']:
        entry['reason'] = '元のファイルが見つかりません（コピーだけがあります。そのまま残します）'
        return entry, False
    if original_path is None:
        entry['reason'] = '元のファイルが記憶フォルダの外を指しています（統合しません。両方残します）'
        return entry, False
    if apply and vault_names.safe_inside(root, names['review']) is None:
        entry['reason'] = '確認メモが記憶フォルダの外を指しているので、統合しません（両方残します）'
        return entry, False
    try:
        base_text, newline, bom = vault_tools.read_doc(original_path, strict=True)
        other_text, _, _ = vault_tools.read_doc(copy_path, strict=True)
    except (OSError, ValueError) as error:
        entry['reason'] = '読めないので統合しません（両方残します）: %s' % error
        return entry, False
    banned = vault_settings.load(root)['banned']
    merged, added = union_merge(base_text, other_text, banned)
    entry['added_lines'] = len(added)
    if not apply:
        entry['added'] = added
        return entry, False
    with vault_tools.locked(root):
        # 書く直前に読み直す
        base_text, newline, bom = vault_tools.read_doc(original_path, strict=True)
        merged, added = union_merge(base_text, other_text, banned)
        entry['added_lines'] = len(added)
        if merged != base_text:
            vault_tools.write_doc(original_path, merged, newline, bom)
        back, _, _ = vault_tools.read_doc(original_path, strict=True)
        base_blocks = set(blocks_of(base_text))
        # コピーの行は、元に無かったものを、禁止語を伏せた形で確かめる
        need = blocks_of(base_text) + [b if b in base_blocks else masked_block(b, banned) for b in blocks_of(other_text)]
        back_blocks = set(blocks_of(back))
        if any(b.strip() and b not in back_blocks for b in need):
            vault_tools.write_doc(original_path, base_text, newline, bom)   # 元へ戻す
            entry['reason'] = '統合後の確認に失敗したので、何も動かしていません（両方残します）'
            return entry, False
        kept = ''
        if any(masked_block(b, banned) != b and b not in base_blocks for b in blocks_of(other_text)):
            # 禁止語を伏せて入れた行は、元の文がコピーにしか無いので、控えに残す
            folder = vault_names.inside(root, '.agent', 'backups', 'sync-conflicts-%s' % today.isoformat())
            folder.mkdir(parents=True, exist_ok=True)
            target = unique_target(folder, item['name'])
            copy_path.replace(target)
            entry['moved_to'] = target.relative_to(root).as_posix()
            kept = '。伏せた行があるので、コピーは %s に残した' % entry['moved_to']
        else:
            copy_path.unlink()
            entry['removed'] = True
        add_review_line(root, names, '- %s [確認] 同期の競合コピー「%s」を「%s」へ統合した（足した行 %d）%s — 解決: 自動で統合した' % (
            today.isoformat(), item['name'], item['original'], len(added), kept))
    return entry, True


def run(root, today, apply=False):
    names = vault_names.load(root)
    report = {'ok': True, 'vault': str(root), 'apply': apply, 'merged': [], 'unmerged': []}
    for item in find_conflicts(root, names):
        entry, done = merge_one(root, names, item, today, apply)
        if done or (apply is False and 'reason' not in entry):
            report['merged'].append(entry)
        else:
            report['unmerged'].append(entry)
    report['summary'] = {'merged': len(report['merged']), 'unmerged': len(report['unmerged'])}
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--vault', help='記憶フォルダ（省略すると設定から）')
    parser.add_argument('--apply', action='store_true', help='統合して、コピーを消す（既定は予定の表示だけ）')
    parser.add_argument('--today', help='今日の日付 YYYY-MM-DD（試験用）')
    args = parser.parse_args(argv)
    root, reason = vault_tools.resolve_vault(args.vault)
    if root is None:
        vault_tools.emit(vault_tools.fail(reason))
        return 1
    try:
        today = vault_tools.parse_date(args.today) if args.today else vault_tools.today_local()
        report = run(root, today, args.apply)
    except (OSError, ValueError) as error:
        vault_tools.emit(vault_tools.fail('同期の競合を処理できません（何も消していません）: %s' % error))
        return 1
    vault_tools.emit(report)
    return 0


if __name__ == '__main__':
    sys.exit(main())
