"""記憶の「コンパイラ」: 人が読む Markdown（原本）から、AI が引くための作り物を .agent/build/ に作る。

    python -X utf8 scripts/memory_compile.py [--vault PATH]

- 台帳モード（記憶フォルダに ledger/ があるとき）: 台帳（ledger.py）のうち決定ログ・日記へ合流前の件も集める（合流後は決定ログ・日記の行として入る）。
  別の件に置き換えられた件（「（置換: ^ID）」）は、決定ログ・日記・台帳のどれの行でも集めない。台帳のフォルダは、テーマ別フォルダとして読まない。
- 原本は Markdown のまま。作り物はいつでも消して作り直せる（記憶フォルダの .agent/build/ の外には何も書かない）。
- 集める行（atoms）: 決定ログの日付つきの行 / テーマ別フォルダ（archive・日記・隠しフォルダ・README.md を除く）の箇条書きと表の行 /
  日記の「ログ」節の直近30日の行。設定の禁止語が入る行は集めない。
- index.json: 行の一覧と、日本語向けの転置索引（形態素解析なし。正規化した文字の2文字組と、英数字の語）。memory_recall.py が引く。
  版・生成日時・元ファイルの指紋（パス・更新時刻・大きさ）つき。指紋で古さが分かる。
- digest.md: テーマ別フォルダのファイルごとの「何が入っているか」（見出し＋先頭の箇条書き2行）。約 DIGEST_CAP 文字まで。会話の最初に渡す。
- 中身（生成日時を除く）が変わらないときは書き直さない。どんな失敗でも例外を出さない（常に終了コード0）。標準ライブラリだけ。
"""
import argparse
import hashlib
import json
import re
import sys
import unicodedata
from datetime import timedelta
from pathlib import Path

import file_lock
import ledger
import memory_boot
import vault_names
import vault_settings
import vault_tools

VERSION = 1
BUILD_DIR = Path('.agent') / 'build'
INDEX_NAME = 'index.json'
DIGEST_NAME = 'digest.md'
ATOM_CLIP = 160
DIGEST_CAP = 1500
DIGEST_LINE = 150
DIARY_DAYS = 30
MAX_ATOMS = 4000
MIN_ATOM_CHARS = 6

DATE_HEAD = re.compile(r'^(\d{4}-\d{2}-\d{2})\b')
DIARY_NAME = re.compile(r'^(\d{4}-\d{2}-\d{2})\.md$')
BULLET = re.compile(r'^\s*[-*+]\s+(.*\S)\s*$')
CHECKBOX = re.compile(r'^\[[ xX]\]\s*')
HIRAGANA_ONLY = re.compile(r'^[ぁ-ゟ]+$')


def normalize(text):
    return unicodedata.normalize('NFKC', text or '').lower()


def terms_of(text):
    """正規化した文字の2文字組（日本語など。ひらがなだけの2文字は除く）と、2文字以上の英数字の語。空白・記号・Markdown の記号は区切りとして捨てる。"""
    result = []
    run = []

    def flush():
        if not run:
            return
        chunk = ''.join(run)
        del run[:]
        if chunk.isascii():
            if len(chunk) >= 2:
                result.append(chunk)
        else:
            # 英数字と日本語が続いていても、種類の変わり目で分ける
            for piece in re.findall(r'[a-z0-9]+|[^a-z0-9]+', chunk):
                if piece[0].isascii():
                    if len(piece) >= 2:
                        result.append(piece)
                else:
                    for i in range(len(piece) - 1):
                        pair = piece[i:i + 2]
                        if not HIRAGANA_ONLY.match(pair):  # 「ている」「いい」など、助詞・活用だけの2文字は手がかりにならない
                            result.append(pair)
    for ch in normalize(text):
        if ch.isalnum():
            run.append(ch)
        else:
            flush()
    flush()
    return result


def markdown_files(folder):
    try:
        return sorted(p for p in Path(folder).rglob('*.md') if p.is_file())
    except OSError:
        return []


def theme_folders(vault, names):
    skip = {names['archive'], names['diary'], names['ledger']}
    try:
        return sorted(p for p in Path(vault).iterdir()
                      if p.is_dir() and not p.name.startswith('.') and p.name not in skip)
    except OSError:
        return []


def theme_files(vault, names):
    found = []
    for folder in theme_folders(vault, names):
        for path in markdown_files(folder):
            rel_parts = path.relative_to(vault).parts
            if any(part.startswith('.') or part == names['archive'] for part in rel_parts):
                continue
            if path.name.lower() == 'readme.md':
                continue
            found.append(path)
    return found


def diary_files(vault, names, today):
    since = (today - timedelta(days=DIARY_DAYS)).isoformat()
    found = []
    folder = Path(vault) / names['diary']
    try:
        entries = sorted(folder.iterdir())
    except OSError:
        return found
    for path in entries:
        match = DIARY_NAME.match(path.name)
        if match and path.is_file() and since <= match.group(1) <= today.isoformat():
            found.append((path, match.group(1)))
    return found


def source_files(vault, names, today):
    """(Path, 日付 or None, 種類) の一覧。種類は decisions / theme / diary / ledger。"""
    vault = Path(vault)
    sources = []
    decisions = vault / names['decisions']
    if decisions.is_file():
        sources.append((decisions, None, 'decisions'))
    for path in theme_files(vault, names):
        sources.append((path, None, 'theme'))
    for path, day in diary_files(vault, names, today):
        sources.append((path, day, 'diary'))
    for path in ledger.files(vault, names):
        sources.append((path, None, 'ledger'))   # 指紋のためだけ（行は collect_atoms が、合流前の件として別に集める）
    return sources


def read(path):
    return memory_boot.read_text(path)


def clean(text):
    text = memory_boot.LINK.sub(r'\1', text)
    text = memory_boot.COMMENT.sub('', text)
    return re.sub(r'\s+', ' ', text).strip()


def lines_of(kind, text):
    """原本の本文から、行（atom の文）の候補。"""
    lines = text.replace('\r\n', '\n').split('\n')
    if kind == 'diary':
        lines = vault_tools.log_lines('\n'.join(lines))
    out = []
    last_table = False
    for line in lines:
        stripped = line.strip()
        if not stripped:
            continue
        if kind == 'decisions' and not vault_tools.DATED.match(stripped):
            continue
        if stripped.startswith('|'):
            if memory_boot.TABLE_RULE.match(stripped):
                if last_table:  # 区切り行の直前は表の見出し行
                    out.pop()
                last_table = False
                continue
            body = memory_boot.table_pair(stripped)
        else:
            match = BULLET.match(stripped)
            if not match:
                continue
            body = CHECKBOX.sub('', match.group(1))
        body = clean(body)
        last_table = False
        if len(body) >= MIN_ATOM_CHARS:
            out.append(body)
            last_table = stripped.startswith('|')
    return out


def line_key(kind, day, body):
    """決定ログ・日記の行の、台帳の件としての ID（置き換えられたかを見るため）。theme の行は None。"""
    if kind == 'decisions':
        match = DATE_HEAD.match(body)
        return ledger.line_id('decision', match.group(1), body[match.end():]) if match else None
    if kind == 'diary' and day:
        return ledger.line_id('log', day, body)
    return None


def collect_atoms(vault, names, banned, today):
    vault = Path(vault)
    atoms, keys, seen, replaced = [], [], set(), set()
    for path, day, kind in source_files(vault, names, today):
        if kind == 'ledger':
            continue
        text = read(path)
        if text is None:
            continue
        rel = path.relative_to(vault).as_posix()
        for body in lines_of(kind, text):
            if banned and vault_settings.find_words(body, banned):
                continue
            replaced.update(ledger.replaced_ids(body))
            clipped = memory_boot.clip(body, ATOM_CLIP)
            ident = hashlib.sha1((rel + '\0' + clipped).encode('utf-8')).hexdigest()[:6]
            if ident in seen:
                continue
            seen.add(ident)
            match = DATE_HEAD.match(clipped)
            atoms.append({'id': ident, 'text': clipped, 'file': rel, 'date': match.group(1) if match else day})
            keys.append(line_key(kind, day, body))
    if ledger.enabled(vault, names):
        every = ledger.read_atoms(vault, names)
        replaced.update(ledger.superseded(every))
        since = (today - timedelta(days=DIARY_DAYS)).isoformat()
        for atom in ledger.unfolded(vault, names):
            if atom['kind'] == 'log' and (atom['date'] < since or atom['date'] > today.isoformat()):
                continue
            body = clean('%s %s' % (atom['date'], atom['text']) if atom['kind'] == 'decision' else atom['text'])
            if len(body) < MIN_ATOM_CHARS or (banned and vault_settings.find_words(body, banned)):
                continue
            clipped = memory_boot.clip(body, ATOM_CLIP)
            ident = hashlib.sha1((atom['file'] + '\0' + clipped).encode('utf-8')).hexdigest()[:6]
            if ident in seen:
                continue
            seen.add(ident)
            atoms.append({'id': ident, 'text': clipped, 'file': atom['file'], 'date': atom['date']})
            keys.append(atom['id'])
    atoms = [a for a, key in zip(atoms, keys) if not (key and key in replaced)]
    return atoms[:MAX_ATOMS]


def fingerprint(vault, sources):
    digest = hashlib.sha1()
    for path, _, _ in sources:
        try:
            stat = path.stat()
            item = '%s|%d|%d' % (path.relative_to(vault).as_posix(), int(stat.st_mtime), stat.st_size)
        except OSError:
            continue
        digest.update(item.encode('utf-8') + b'\n')
    return digest.hexdigest()[:16]


def build_index(atoms, fp, generated):
    postings, lens = {}, []
    for number, atom in enumerate(atoms):
        terms = terms_of(atom['text'])
        lens.append(len(terms))
        for term in set(terms):
            postings.setdefault(term, []).append(number)
    return {'version': VERSION, 'generated': generated, 'fingerprint': fp, 'atoms': atoms, 'lens': lens, 'terms': postings}


def digest_text(vault, names, banned):
    vault = Path(vault)
    entries = []
    for path in theme_files(vault, names):
        text = read(path)
        if text is None:
            continue
        heading, bullets = '', []
        for line in text.replace('\r\n', '\n').split('\n'):
            stripped = line.strip()
            if not heading and stripped.startswith('#'):
                heading = clean(stripped.lstrip('#'))
                continue
            match = BULLET.match(stripped)
            if match and len(bullets) < 2:
                body = clean(CHECKBOX.sub('', match.group(1)))
                if len(body) >= MIN_ATOM_CHARS and not (banned and vault_settings.find_words(body, banned)):
                    bullets.append(memory_boot.clip(body, 50))
        if heading and banned and vault_settings.find_words(heading, banned):
            heading = ''
        entry = '- %s: %s' % (path.relative_to(vault).as_posix(), heading or '（見出しなし）')
        if bullets:
            entry += ' — ' + ' / '.join(bullets)
        entries.append(memory_boot.clip(entry, DIGEST_LINE))
    if not entries:
        return ''
    head = 'ファイルの中身の要約（自動。詳しくは該当ファイルを開く）:'
    shown, size = [], len(head)
    for entry in entries:
        if size + len(entry) + 1 > DIGEST_CAP:
            shown.append('- …ほか %d ファイル' % (len(entries) - len(shown)))
            break
        shown.append(entry)
        size += len(entry) + 1
    return head + '\n' + '\n'.join(shown) + '\n'


def write_if_changed(path, text, same=None):
    """内容が変わったときだけ書く。書いたら True。same(old, new) が True なら変わっていないとみなす。"""
    if path.is_file():
        old = path.read_bytes().decode('utf-8', 'replace').lstrip('﻿').replace('\r\n', '\n')
        if old == text or (same is not None and same(old, text)):
            return False
    vault_tools.write_doc(path, text)
    return True


def _same_index(old, new):
    try:
        a, b = json.loads(old), json.loads(new)
        for key in ('generated',):
            a.pop(key, None)
            b.pop(key, None)
        return a == b
    except ValueError:
        return False


def compile_vault(vault, today=None):
    """.agent/build/ の index.json と digest.md を作り直す。{ok, atoms, terms, index_written, digest_written, ...} を返す。例外は出さない。"""
    try:
        vault = Path(vault)
        if not vault.is_dir():
            return {'ok': False, 'reason': '記憶フォルダがありません'}
        today = today or vault_tools.today_jst()
        names = vault_names.load(vault)
        banned = vault_settings.load(vault)['banned']
        sources = source_files(vault, names, today)
        atoms = collect_atoms(vault, names, banned, today)
        generated = vault_tools.now_jst().strftime('%Y-%m-%d %H:%M')
        index = build_index(atoms, fingerprint(vault, sources), generated)
        index_text = json.dumps(index, ensure_ascii=False, separators=(',', ':')) + '\n'
        digest = digest_text(vault, names, banned)
        build = vault / BUILD_DIR
        try:
            with file_lock.file_lock(vault / '.agent' / 'build.lock', busy_message='作成中'):
                index_written = write_if_changed(build / INDEX_NAME, index_text, _same_index)
                digest_path = build / DIGEST_NAME
                if digest:
                    digest_written = write_if_changed(digest_path, digest)
                else:
                    digest_written = False
        except ValueError:
            return {'ok': False, 'reason': 'ほかの処理が作成中です'}
        return {'ok': True, 'atoms': len(atoms), 'terms': len(index['terms']),
                'index_written': index_written, 'digest_written': digest_written}
    except Exception as error:
        return {'ok': False, 'reason': '作れませんでした: %s' % error}


def main(argv=None):
    try:
        parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
        parser.add_argument('--vault', help='記憶フォルダ（省略すると設定から）')
        args, _ = parser.parse_known_args(sys.argv[1:] if argv is None else argv)
        root, reason = vault_tools.resolve_vault(args.vault)
        if root is None:
            print('索引は作りませんでした: %s' % reason)
            return 0
        result = compile_vault(root)
        if result.get('ok'):
            state = '再生成' if result['index_written'] or result['digest_written'] else '変更なし'
            print('索引: %s（%d行・%d語）' % (state, result['atoms'], result['terms']))
        else:
            print('索引は作りませんでした: %s' % result.get('reason', ''))
    except SystemExit:
        pass
    except Exception as error:
        try:
            print('索引は作りませんでした: %s' % error)
        except Exception:
            pass
    return 0


if __name__ == '__main__':
    sys.exit(main())
