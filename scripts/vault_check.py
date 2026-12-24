"""記憶フォルダの構造の点検（読み取り専用）。記憶整理（dreaming）の「構造の点検」と、目次の作り直し（memory-index）の突き合わせの材料。

    python -X utf8 scripts/vault_check.py
    python -X utf8 scripts/vault_check.py --vault <記憶フォルダ> --max-lines 300 --days 31 --index-limit 40

何も書き換えない。結果は JSON で標準出力に出す。直すかどうかの判断と修正は、呼び出し側（AI）が行う。

出力の項目:
- root_extra: 直下にある、起点ファイル（目次・決定ログ・確認メモ・目標・設定ファイル。外側のプラグインが足したものも）と README.md 以外のファイル
- naming: 名前の決まり（英語の小文字・数字・ハイフン。版や状態を入れない）に合わないフォルダと .md（最大 NAMING_LIMIT 件）。固有名詞の置き場（案件・人・資格の中）、日記・会議・台帳・アーカイブ・要約カード、設定ファイルに書いたフォルダは見ない。知らせるだけで、改名はしない
- readme_missing: README.md の無いフォルダ（アーカイブの中の下のフォルダは見ない）
- readme_mismatch: README の表の先頭の列に書かれたパスが実在しない（listed_missing）／実物が README のどこにも書かれていない（unlisted）
- oversized: 行数が --max-lines（既定300）を超える .md
- conflict_copies: 同期の競合コピー（OneDrive の「decisions-PC名.md」・Google ドライブの「decisions (1).md」・Dropbox の「conflicted copy」・「競合」）。
  mergeable が true のもの（決定ログ・確認メモ・日記）は `conflict_merge.py --apply` で統合する。消さない・root_extra として動かさない
- duplicates: 同じフォルダにある、コピーの印（「 (1)」「 copy」「のコピー」など）か大文字小文字だけが違う名前のファイルの組（更新日時つき）
- banned_hits: 設定の「禁止語」を含む行の場所（path・line・words。本文は出さない）。banned_review_lines は、確認メモの先頭へ足す行（すでに未解決で挙がっているものを除く）。
  storage_warning は、設定の「保存先の区分」が会社が管理なのに記憶フォルダが個人のクラウドにあるときの注意
- decisions_no_field: 決定ログの「- YYYY-MM-DD」の行のうち、日付の直後に [分野] が無い行
- decisions_rollover_due: 決定ログのうち --days（既定31）日より古い行の数（月別ファイルへ移す対象）
- ledger: 台帳モード（記憶フォルダに ledger/ がある）か、決定ログ・日記へまだ合流していない件の数（unfolded_decisions・unfolded_logs）。
  合流前の決定は、decisions_no_field・decisions_rollover_due の数にも入る。台帳のフォルダは、README・肥大・コピーの点検の対象にしない（月フォルダは README に書かなくてよい）
- index_lines: 目次の行数と、上限（--index-limit、既定40）を超えているか
- review_open: 確認メモの「— 未解決」の行の数（矛盾・確認・提案・その他）
- frontmatter_missing: テーマ別のファイル（README・目次・決定ログ・確認メモ・目標・日記・台帳・アーカイブを除く）のうち、冒頭の枠（種類と関係）が無いもののパス（最大 FRONTMATTER_LIMIT 件）。
  記憶整理が、本文を変えずに冒頭へ足す対象（ストレージが書き換えられないときは README の表の列で代える）。frontmatter_unknown_type は、種類が既定・設定の種類に無いもの（path・type）
- cards_missing: 要約カード（原本の横の「<原本の名前>.md」）の無い、md 以外の原本 [{path, size}]（テーマ別のフォルダの下。pdf・画像・表計算・Google の .gdoc/.gsheet/.gslides など。vault_frontmatter.ORIGINAL_EXTENSIONS）。
  記憶整理が、原本を読んでカードを書く対象。禁止語・設定の「記録しない作業フォルダ」「記録しない語」に当たる原本は入れない。最大 CARDS_LIMIT 件
- cards_too_large: カードの無い原本のうち、上限（設定の「要約カードを作る原本の上限（MB）」。既定 20）を超えるもの [{path, size}]。cards_missing には入れない。カードは作らず、確認メモに「確認」として挙げる
- cards_stale: 原本の更新日時がカードより新しいカード [{path（カード）, original}]。本文を消さずに更新する対象
- cards_orphan: 原本が無くなったカード（種類が source か「<名前>.<拡張子>.md」）[{path, original}]。消さず、確認メモに「確認」として挙げる。枠の file が http(s) のリンクのものは入れない
- summary: 上の件数

隠しファイル・隠しフォルダ（. で始まる）は見ない。ファイル名は設定ファイルの実名（vault_names）に従う。
記憶フォルダがローカルのフォルダでないときは ok を false にして理由（reason）を出し、終了コード 1 で終わる。
"""
import argparse
import os
import re
import sys
from collections import defaultdict
from datetime import timedelta
from pathlib import Path

import conflict_merge
import ledger
import memory_compile
import memory_hooks
import vault_frontmatter
import vault_names
import vault_settings
import vault_tools

LINK = re.compile(r'\[([^\]]*)\]\([^)]*\)')
PATH_TOKEN = re.compile(r'[^\s|*?"<>:()（）「」『』、，,;；]+(?:/|\.[A-Za-z][A-Za-z0-9]{0,7})')
RULE_ROW = re.compile(r'^[\s:|-]+$')
PLACEHOLDER = re.compile(r'YYYY|MM-DD')
DATED_FILE = re.compile(r'^\d{4}-\d{2}-\d{2}\.md$')
MONTH_DIR = re.compile(r'^\d{4}-\d{2}$')
COPY_SUFFIX = re.compile(r'(?:\s*\(\d+\)|\s*[-_ ]?copy(?:\s*\d+)?|\s*のコピー(?:\s*\(?\d+\)?)?|\s*-\s*コピー)\s*$', re.I)
FRONTMATTER_LIMIT = 100
CARDS_LIMIT = 100
NAMING_LIMIT = 100
GOOD_NAME = re.compile(r'^[a-z0-9]+(-[a-z0-9]+)*$')
VERSION_MARK = re.compile(r'(^|-)(v\d+|final|copy|new|old|latest)($|-)')
PROPER_PARENTS = frozenset(['projects', 'people', 'exams', 'meetings', 'lessons'])   # この下の名前は、利用者の固有名詞や決まった形
FIXED_NAMES = frozenset(['README.md', 'GOAL.md', 'Lessons'])
COPY_PREFIX = re.compile(r'^(?:copy of |コピー\s*[~～]\s*)', re.I)


def visible(name):
    return not name.startswith('.')


_ENTRIES = {}   # フォルダ -> 見えるものの一覧。1回の点検の間、中身は変わらない（読み取り専用）ので、同じフォルダを何度も読まない


def entries(folder):
    key = str(folder)
    found = _ENTRIES.get(key)
    if found is None:
        try:
            found = sorted((p for p in Path(folder).iterdir() if visible(p.name)), key=lambda p: p.name)
        except OSError:
            found = []
        _ENTRIES[key] = found
    return found


def _within(rel, name):
    """rel（記憶フォルダからの相対 Path）が、フォルダ name（'Notes/Archive' のような多段でもよい）そのもの、またはその中か。"""
    parts = Path(name).parts
    return bool(parts) and rel.parts[:len(parts)] == parts


def _under(rel, name):
    """rel が、フォルダ name の中（name そのものは含まない）か。"""
    return _within(rel, name) and len(rel.parts) > len(Path(name).parts)


def walk_dirs(root, archive_name, ledger_name=None, decisions_dir=None):
    """(全フォルダ, README を見るフォルダ)。どちらも記憶フォルダからの相対パス。README の対象はアーカイブ・台帳の中の下のフォルダ（台帳の月フォルダ）を除く。"""
    everything, for_readme = [], []
    root_real = Path(root).resolve()
    pending = [(Path('.'), root_real, frozenset([root_real]))]
    while pending:
        current, current_real, chain = pending.pop(0)
        for child in entries(root / current):
            # シンボリックリンクのフォルダは、行き先が記憶フォルダの中で、輪にならないときだけ辿る
            real = vault_names.child_real(root_real, current_real, child, child.name)
            if real is None or not child.is_dir() or real in chain:
                continue
            rel = current / child.name
            everything.append(rel)
            inside_archive = any(_under(rel, name) for name in (archive_name, ledger_name) if name)
            if rel == decisions_dir:   # 決定ログの月別フォルダ（decisions_rollover が作る）は README の対象にしない
                inside_archive = True
            if not inside_archive:
                for_readme.append(rel)
            pending.append((rel, real, chain | {real}))
    return sorted(everything), sorted(for_readme)


def readme_tokens(text):
    """README の表の先頭の列から、パス風の語（拡張子つきのファイル名・末尾が / の名前）を順に拾う。"""
    found = []
    for line in text.split('\n'):
        line = line.strip()
        if not line.startswith('|') or RULE_ROW.match(line):
            continue
        cells = line.strip('|').split('|')
        first = LINK.sub(r'\1', cells[0]).replace('`', '').replace('*', '')
        if '://' in first:
            continue
        for token in PATH_TOKEN.findall(first):
            token = token.strip()
            if token and '..' not in token.split('/') and token not in found:
                found.append(token)
    return found


def check_readme(root, rel):
    folder = root / rel
    text, _, _ = vault_tools.read_doc(folder / 'README.md')
    missing, patterns = [], False
    for token in readme_tokens(text):
        if PLACEHOLDER.search(token):   # 「YYYY-MM-DD.md」のような、日付ごとのファイルの形の説明（実物の一覧ではない）
            patterns = True
            continue
        target = folder / token.rstrip('/')
        if not target.exists():
            missing.append(token)
    unlisted = [p.name + ('/' if p.is_dir() else '') for p in entries(folder)
                if p.name != 'README.md' and p.name not in text and not (patterns and (DATED_FILE.match(p.name) or MONTH_DIR.match(p.name)))]
    return missing, unlisted


def find_naming(root, names, folders):
    """名前の決まりに合わないフォルダ・.md のパス。"""
    skipped = [names['archive'], names['ledger'], names['diary']]
    text, _, _ = vault_tools.read_doc(root / vault_names.SETTINGS_NAMES[0]) if (root / vault_names.SETTINGS_NAMES[0]).is_file() else ('', None, None)
    found = []
    for rel in [Path('.')] + folders:
        if any(_within(rel, name) for name in skipped) or any(part.lower() in PROPER_PARENTS for part in rel.parts):
            continue
        for child in entries(root / rel):
            path = (rel / child.name).as_posix()
            is_dir = child.is_dir()
            if child.name in FIXED_NAMES or any(_within(rel / child.name, name) for name in skipped):
                continue
            if is_dir and path + '/' in text:
                continue
            if not is_dir and (rel == Path('.') or child.suffix.lower() != '.md' or Path(child.stem).suffix):
                continue
            stem = child.name if is_dir else child.stem
            if not GOOD_NAME.match(stem) or VERSION_MARK.search(stem):
                found.append(path + ('/' if is_dir else ''))
    return sorted(found)


def copy_key(name, siblings=None):
    """コピー・同期の競合コピーは元の名前に、それ以外は大文字小文字をそろえた名前にする。"""
    original = conflict_merge.conflict_original(name, siblings)
    if original is not None:
        name = original
    path = Path(name)
    stem = COPY_PREFIX.sub('', path.stem)
    stem = COPY_SUFFIX.sub('', stem)
    return (stem + path.suffix).lower()


def mtime_text(path):
    try:
        return vault_tools.datetime.fromtimestamp(path.stat().st_mtime).strftime('%Y-%m-%d %H:%M')
    except OSError:
        return None


def find_duplicates(root, folders):
    groups = []
    root_real = Path(root).resolve()
    for rel in [Path('.')] + folders:
        buckets = defaultdict(list)
        files = [c for c in entries(root / rel) if c.is_file() and vault_names.real_inside(root_real, c) is not None]
        siblings = set(c.name for c in files)
        for child in files:
            buckets[copy_key(child.name, siblings)].append(child)
        for key in sorted(buckets):
            items = buckets[key]
            if len(items) < 2:
                continue
            items.sort(key=lambda p: p.stat().st_mtime, reverse=True)
            groups.append({'folder': rel.as_posix(),
                           'files': [{'name': p.name, 'mtime': mtime_text(p)} for p in items],
                           'newest': items[0].name})
    return groups


def find_banned(root, names, words, today, limit=60):
    """禁止語を含む行 [{'path', 'line', 'words'}]（行の本文は出さない）と、確認メモへ足す行（まだ未解決として挙がっていないものだけ）。
    設定ファイル・確認メモ・隠しフォルダは見ない（禁止語そのものが書かれているため）。"""
    if not words:
        return [], []
    skip = set(vault_names.SETTINGS_NAMES) | {names['review']}
    hits, groups = [], {}
    root_real = Path(root).resolve()
    pending = [(Path('.'), root_real, frozenset([root_real]))]
    while pending:   # 確認メモへ足す行は、フォルダを最後まで見て集める（hits だけ上限で切る）
        current, current_real, chain = pending.pop(0)
        for child in entries(root / current):
            rel = current / child.name
            real = vault_names.child_real(root_real, current_real, child, child.name)   # 記憶フォルダの外を指すリンクは見ない
            if real is None:
                continue
            if child.is_dir():
                if real not in chain:
                    pending.append((rel, real, chain | {real}))
                continue
            if not child.is_file() or child.suffix.lower() != '.md' or rel.as_posix() in skip:
                continue
            try:
                text, _, _ = vault_tools.read_doc(child)
            except OSError:
                continue
            for number, line in enumerate(text.split('\n'), 1):
                found = vault_settings.find_words(line, words)
                if found:
                    shown = vault_settings.mask(rel.as_posix(), words)   # ファイル名に禁止語が入っていても、出力へは伏せて出す
                    if len(hits) < limit:
                        hits.append({'path': shown, 'line': number, 'words': found})
                    for word in found:
                        groups.setdefault((shown, word), []).append(number)
    open_lines = []   # 未解決の行。語と場所は同じ1行の中で突き合わせる（別の行に別々に出ても、抑止しない）
    review_path = vault_names.safe_inside(root, names['review'])   # 記憶フォルダの外を指すリンクは読まない
    if review_path is not None and review_path.is_file():
        open_lines = [l for l in vault_tools.read_doc(review_path)[0].split('\n') if vault_tools.OPEN_SUFFIX.search(l)]
    lines = []
    for (path, word), numbers in sorted(groups.items()):
        if any(('禁止語「%s」' % word) in l and ('含む行が %s に ' % path) in l for l in open_lines):   # 行の書式と同じ形で、パスが丸ごと一致するときだけ
            continue
        lines.append('- %s [確認] 禁止語「%s」を含む行が %s に %d 行ある（最初は %d 行目）。会社の情報なら、消すか言い換えるか決める — 未解決'
                     % (today.isoformat(), word, path, len(numbers), numbers[0]))
    return hits, lines


def _card_lists(root, names, today, settings):
    """要約カードの点検 (missing, too_large, stale, orphan, 件数)。読み取りだけ。"""
    extensions = frozenset(vault_frontmatter.ORIGINAL_EXTENSIONS)
    limit = int(vault_settings.card_limit_mb(root) * 1024 * 1024)
    banned, words, dirs = settings['banned'], settings['exclude_words'], settings['exclude_dirs']

    def skipped(rel):
        if banned and vault_settings.find_words(rel, banned):
            return True
        if words and vault_settings.find_words(rel, words):
            return True
        return any(d and d in part for d in dirs for part in rel.split('/')[:-1])
    missing, large, stale, orphan = [], [], [], []
    for rel, path, stat in memory_compile.scan_originals(root, names, extensions):
        if skipped(rel):
            continue
        card = path + '.md'
        try:
            card_stat = os.stat(card)
        except OSError:
            card_stat = None
        if card_stat is None:
            (large if stat.st_size > limit else missing).append({'path': rel, 'size': stat.st_size})
        elif stat.st_mtime_ns > card_stat.st_mtime_ns:
            stale.append({'path': rel + '.md', 'original': rel})
    for src in memory_compile.scan_sources(root, names, today)['theme']:
        text = memory_compile.read(src.path)
        if text is None:
            continue
        info = vault_frontmatter.read_meta(text, src.rel)
        by_name = vault_frontmatter.card_original(src.rel)
        if info['type'] != 'source' and not by_name:
            continue
        value = info.get('file') or ''
        if value.lower().startswith(('http://', 'https://')):
            continue
        original = value.replace('\\', '/') if value and vault_names.is_safe_name(value.replace('\\', '/')) else by_name
        if not original:
            continue
        folder = Path(src.path).parent
        if not (folder / original).exists():
            orphan.append({'path': src.rel, 'original': (Path(src.rel).parent / original).as_posix()})
    counts = {'cards_missing': len(missing), 'cards_too_large': len(large), 'cards_stale': len(stale), 'cards_orphan': len(orphan)}
    return missing[:CARDS_LIMIT], large[:CARDS_LIMIT], stale[:CARDS_LIMIT], orphan[:CARDS_LIMIT], counts


def count_lines(text):
    return len(text.split('\n')) - (1 if text.endswith('\n') else 0) if text else 0


def build(root, today, max_lines=300, days=31, index_limit=40):
    _ENTRIES.clear()
    names = vault_names.load(root)
    root_files = set([names['index'], names['decisions'], names['review'], names['goal'], 'README.md'])
    root_files.update(vault_names.SETTINGS_NAMES)
    root_files.update(names[k] for k in (memory_hooks.get('ROOT_FILE_KEYS') or ()) if k in names)   # 外側のプラグインが足した起点ファイル
    report = {'ok': True, 'vault': str(root), 'today': today.isoformat(), 'notes': []}

    conflicts = [c for c in conflict_merge.find_conflicts(root, names)]
    report['conflict_copies'] = [{'path': (c['folder'] / c['name']).as_posix(), 'original': (c['folder'] / c['original']).as_posix(),
                                  'mergeable': c['kind'] is not None and c['original_exists'], 'kind': c['kind']} for c in conflicts]
    conflict_names = set(c['name'] for c in conflicts if c['folder'] == Path('.'))
    report['root_extra'] = [p.name for p in entries(root) if p.is_file() and p.name not in root_files and p.name not in conflict_names]

    all_dirs, readme_dirs = walk_dirs(root, names['archive'], names['ledger'], Path(names['decisions'].replace('\\', '/')).with_suffix(''))
    naming = find_naming(root, names, [rel for rel in all_dirs if rel != Path(names['decisions'].replace('\\', '/')).with_suffix('')])
    report['readme_missing'] = [rel.as_posix() + '/' for rel in readme_dirs if not (root / rel / 'README.md').is_file()]
    mismatch = []
    for rel in [Path('.')] + readme_dirs:
        if (root / rel / 'README.md').is_file():
            missing, unlisted = check_readme(root, rel)
            if missing or unlisted:
                mismatch.append({'folder': rel.as_posix(), 'listed_missing': missing, 'unlisted': unlisted})
    report['readme_mismatch'] = mismatch

    # 台帳（端末ごとの追記だけのファイル）は、分けない・コピーの組として見ない（競合コピーは conflict_copies に出る）
    ledger_dir = names['ledger']
    plain_dirs = [rel for rel in all_dirs if not _within(rel, ledger_dir)]
    oversized = []
    root_real = Path(root).resolve()
    for rel in [Path('.')] + plain_dirs:
        for child in entries(root / rel):
            if child.is_file() and child.suffix.lower() == '.md' and vault_names.real_inside(root_real, child) is not None:
                try:
                    text, _, _ = vault_tools.read_doc(child)
                except OSError:
                    continue
                lines = count_lines(text)
                if lines > max_lines:
                    oversized.append({'path': (rel / child.name).as_posix(), 'lines': lines})
    oversized.sort(key=lambda item: (-item['lines'], item['path']))
    report['oversized'] = oversized
    report['duplicates'] = find_duplicates(root, plain_dirs)
    banned_names = vault_settings.load(root)['banned']
    if banned_names:
        # ファイル名・フォルダ名にある禁止語は、出力では「■■」にする（内部の処理は元の名前のまま。ここは出力用の写し）
        m = lambda text: vault_settings.mask(text, banned_names)
        report['conflict_copies'] = [dict(c, path=m(c['path']), original=m(c['original'])) for c in report['conflict_copies']]
        report['root_extra'] = [m(n) for n in report['root_extra']]
        naming = [m(n) for n in naming]
        oversized = [dict(o, path=m(o['path'])) for o in oversized]
        report['oversized'] = oversized
        report['duplicates'] = [dict(g, folder=m(g['folder']), newest=m(g['newest']),
                                     files=[dict(f, name=m(f['name'])) for f in g['files']]) for g in report['duplicates']]

    report['naming'] = naming[:NAMING_LIMIT]

    no_field, due, decisions_exists = [], 0, False
    path = vault_names.safe_inside(root, names['decisions'])   # 記憶フォルダの外を指すリンクは読まない
    if path is not None and path.is_file():
        decisions_exists = True
        cutoff = today - timedelta(days=days)
        text, _, _ = vault_tools.read_doc(path)
        for number, line in enumerate(text.split('\n'), 1):
            found = vault_tools.DATED.match(line)
            if not found:
                continue
            if not vault_tools.DATED_WITH_FIELD.match(line):
                no_field.append({'line': number, 'text': line})
            try:
                if vault_tools.parse_date(found.group(1)) < cutoff:
                    due += 1
            except ValueError:
                report['notes'].append('決定ログ %d 行目の日付が正しくありません: %s' % (number, found.group(1)))
    else:
        report['notes'].append('決定ログ（%s）がありません' % names['decisions'])
    ledger_info = {'enabled': ledger.enabled(root, names), 'unfolded_decisions': 0, 'unfolded_logs': 0}
    if ledger_info['enabled']:
        # 台帳にあって決定ログ・日記へまだ合流していない件も、決定ログの行として数える
        cutoff = today - timedelta(days=days)
        for atom in ledger.unfolded(root, names):
            if atom['kind'] == 'log':
                ledger_info['unfolded_logs'] += 1
                continue
            ledger_info['unfolded_decisions'] += 1
            if not atom['text'].startswith('['):
                no_field.append({'line': None, 'text': ledger.view_line(atom)})
            try:
                if vault_tools.parse_date(atom['date']) < cutoff:
                    due += 1
            except ValueError:
                report['notes'].append('台帳の件の日付が正しくありません: %s' % atom['date'])
    report['ledger'] = ledger_info
    confidential = vault_settings.load(root)
    hits, review_lines = find_banned(root, names, confidential['banned'], today)
    report['banned_hits'] = hits
    report['banned_review_lines'] = review_lines   # 確認メモの先頭へ足す行（すでに未解決で挙がっているものは含まない）
    warning = vault_settings.storage_warning(root, confidential)
    report['storage_warning'] = warning
    if warning:
        report['notes'].append(warning)
    # 出力に禁止語の語をそのまま出さない（本文は「■■」に置き換える）
    banned_words = confidential['banned']
    if banned_words:
        no_field = [dict(item, text=vault_settings.mask(item['text'], banned_words)) for item in no_field]
    report['decisions_no_field'] = no_field
    report['decisions_rollover_due'] = {'days': days, 'lines': due}

    index_path = vault_names.safe_inside(root, names['index'])
    if index_path is not None and index_path.is_file():
        lines = count_lines(vault_tools.read_doc(index_path)[0])
        report['index_lines'] = {'path': names['index'], 'lines': lines, 'limit': index_limit, 'over': lines > index_limit}
    else:
        report['index_lines'] = {'path': names['index'], 'lines': None, 'limit': index_limit, 'over': False}
        report['notes'].append('目次（%s）がありません' % names['index'])

    missing_fm, unknown_fm = [], []
    try:
        known = vault_frontmatter.known_types(root)
        for src in memory_compile.scan_sources(root, names, today)['theme']:
            text = memory_compile.read(src.path)
            if text is None:
                continue
            info = vault_frontmatter.read_meta(text, src.rel)
            if not info['present']:
                missing_fm.append(src.rel)
            elif not info['inferred'] and info['type'] not in known:
                unknown_fm.append({'path': src.rel, 'type': info['type']})
    except Exception as error:   # 点検の追加項目。読めなくても、ほかの点検は続ける
        report['notes'].append('冒頭の枠（種類と関係）を点検できませんでした: %s' % error)
    # 他のパスの項目と同じく、禁止語を含むパス・種類は伏せる（出力に禁止語をそのまま出さない）。
    # 伏せるのは禁止語を含むパスだけなので、含まないパスは今までどおり、記憶整理（dreaming の冒頭の書き足し）がファイルを探すのに使える
    if banned_words:
        missing_fm = [vault_settings.mask(path, banned_words) for path in missing_fm]
        unknown_fm = [dict(item, path=vault_settings.mask(item['path'], banned_words),
                           type=vault_settings.mask(item['type'], banned_words)) for item in unknown_fm]
    report['frontmatter_missing'] = missing_fm[:FRONTMATTER_LIMIT]
    report['frontmatter_unknown_type'] = unknown_fm[:FRONTMATTER_LIMIT]

    cards = ([], [], [], [], {'cards_missing': 0, 'cards_too_large': 0, 'cards_stale': 0, 'cards_orphan': 0})
    try:
        cards = _card_lists(root, names, today, confidential)
    except Exception as error:   # 点検の追加項目。読めなくても、ほかの点検は続ける
        report['notes'].append('要約カードを点検できませんでした: %s' % error)
    report['cards_missing'], report['cards_too_large'], report['cards_stale'], report['cards_orphan'] = cards[:4]

    review = {'total': 0, '矛盾': 0, '確認': 0, '提案': 0, 'その他': 0}
    review_path = vault_names.safe_inside(root, names['review'])
    if review_path is not None and review_path.is_file():
        for line in vault_tools.read_doc(review_path)[0].split('\n'):
            if not line.startswith('- ') or not vault_tools.OPEN_SUFFIX.search(line):
                continue
            review['total'] += 1
            kind = next((k for k in vault_tools.KINDS if '[%s]' % k in line), 'その他')
            review[kind] += 1
    report['review_open'] = review

    report['summary'] = {
        'root_extra': len(report['root_extra']),
        'conflict_copies': len(report['conflict_copies']),
        'naming': len(naming),
        'readme_missing': len(report['readme_missing']),
        'readme_mismatch': len(mismatch),
        'oversized': len(oversized),
        'duplicates': len(report['duplicates']),
        'banned_hits': len(hits),
        'decisions_no_field': len(no_field),
        'decisions_rollover_due': due,
        'index_over': bool(report['index_lines']['over']),
        'review_open': review['total'],
        'frontmatter_missing': len(missing_fm),
        'frontmatter_unknown_type': len(unknown_fm),
    }
    report['summary'].update(cards[4])
    report['decisions_exists'] = decisions_exists
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--vault', help='記憶フォルダ（省略すると設定から）')
    parser.add_argument('--max-lines', type=int, default=300, help='肥大とみなす行数（既定 300）')
    parser.add_argument('--days', type=int, default=31, help='決定ログの月送りの日数（既定 31）')
    parser.add_argument('--index-limit', type=int, default=40, help='目次の行数の上限（既定 40）')
    parser.add_argument('--today', help='今日の日付 YYYY-MM-DD（試験用。既定はローカル時刻の今日）')
    args = parser.parse_args(argv)
    root, reason = vault_tools.resolve_vault(args.vault)
    if root is None:
        vault_tools.emit(vault_tools.fail(reason))
        return 1
    try:
        today = vault_tools.parse_date(args.today) if args.today else vault_tools.today_local()
        report = build(root, today, args.max_lines, args.days, args.index_limit)
    except (OSError, ValueError) as error:
        vault_tools.emit(vault_tools.fail('記憶フォルダを点検できません: %s' % error))
        return 1
    vault_tools.emit(report)
    return 0


if __name__ == '__main__':
    sys.exit(main())
