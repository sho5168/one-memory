"""記憶の「コンパイラ」: 人が読む Markdown（原本）から、AI が引くための作り物を .agent/build/ に作る。

    python -X utf8 scripts/memory_compile.py [--vault PATH]

- 台帳モード（記憶フォルダに ledger/ があるとき）: 台帳（ledger.py）のうち決定ログ・日記へ合流前の件も集める（合流後は決定ログ・日記の行として入る）。
  別の件に置き換えられた件（「（置換: ^ID）」）は、決定ログ・日記・台帳のどれの行でも集めない。台帳のフォルダは、テーマ別フォルダとして読まない。
- 原本は Markdown のまま。作り物はいつでも消して作り直せる（記憶フォルダの .agent/build/ の外には何も書かない）。
- 集める行（atoms）: 決定ログの日付つきの行 / テーマ別フォルダ（archive・日記・外側のプラグインが足したフォルダ・隠しフォルダ・README.md を除く）の箇条書きと表の行 /
  日記の「ログ」節の直近30日の行。設定の禁止語が入る行は集めない。
- index.json: 行の一覧と、日本語向けの転置索引（形態素解析なし。正規化した文字の2文字組と、英数字の語）。memory_recall.py が引く。
  版・生成日時・元ファイルの指紋（パス・更新時刻・大きさ）・行のあるファイルごとの更新時刻と大きさ（files）つき。memory_recall.py は files で、引いた行の元ファイルが変わっていないかを見る。
- digest.md: テーマ別フォルダのファイルごとの「何が入っているか」（見出し＋先頭の箇条書き2行）。約 DIGEST_CAP 文字まで。会話の最初に渡す。
- 決定ログは全部読む（読み取りの上限 READ_LIMIT は掛けない。大きな決定ログでも古い行を落とさない）。
- 月別ファイル（decisions_rollover.py が31日より古い決定を移す「決定ログの名前（拡張子なし）」のフォルダの YYYY-MM.md）の日付つきの行も、決定の行として集める（テーマ別フォルダとしては読まない）。
  置き換えられた件（「（置換: ^ID）」）は、決定ログ・月別ファイル・日記・台帳のどれで置き換えられても集めない。
- 行の上限（MAX_ATOMS）: 決定ログ・日記・台帳の行を先に全部入れる。月別ファイルの決定の行は、新しい月から足し、MAX_ATOMS の半分（と、残りの枠）までに抑える
  （古い月から落ちる。テーマ別の行に枠を残すため）。残りの枠をテーマ別の行に使う（ファイルの更新が新しい順。並びはパス順のまま）。
- cache.json: ファイルごとの（更新時刻・大きさ → 読んだ結果）。変わっていないファイルは開かない（クラウドドライブで速い）。
  読んだとき更新時刻が「今」から2秒以内だったファイルだけ、中身の指紋も控えて確かめる（更新時刻が粗い環境で、同じ大きさの書き換えを見逃さない）。使った分だけ残る作り物で、
  無い・壊れている・版や禁止語が違うときは黙って全部読み直す。digest.md は DIGEST_CAP に届くところまでしかファイルを読まない。
- meta: 行のあるテーマ別ファイルの冒頭の枠（任意の小さな YAML。vault_frontmatter.py）から読んだ種類（type。無ければ最上位のフォルダから推し、inferred を true にする）・status・aliases・related（関係の名前 → パスの一覧）。
  設定の種類・既定の種類に無い種類は unknown_type を true にして残す。別名の語は、そのファイルの全部の行の検索の語に足す（行の文は変えない）。枠の行は行・要約に入れない。禁止語を含む値は入れない。
- graph.json・map.md（vault_graph.py）: テーマ別ファイルの種類・関係と本文のリンクの地図（機械用・人用）。同じ実行で作り、中身が変わらないときは書き直さない。失敗しても索引は有効。
- 中身（生成日時を除く）が変わらないときは書き直さない。どんな失敗でも例外を出さない（常に終了コード0）。標準ライブラリだけ。
"""
import argparse
import hashlib
import json
import os
import re
import sys
import time
import unicodedata
from datetime import timedelta
from pathlib import Path
from stat import S_ISREG

import file_lock
import ledger
import memory_hooks
import recall_index
import vault_frontmatter
import vault_graph
import vault_names
import vault_settings
import vault_text
import vault_tools

VERSION = 4      # 4: 月別の決定ファイルの行を足した（選び方が変わった）。3: meta（テーマ別ファイルの種類・関係。冒頭の枠から）を足した。2: files（行のあるファイルの更新時刻・大きさ）。古い版の索引は memory_recall.py が使わず、作り直す
BUILD_DIR = Path('.agent') / 'build'
INDEX_NAME = 'index.json'
DIGEST_NAME = 'digest.md'
ATOM_CLIP = 160
DIGEST_CAP = 1500
DIGEST_LINE = 150
DIARY_DAYS = 30
MAX_ATOMS = 20000       # 索引の行数の上限（超えたら更新の古いテーマ別ファイルの行から落とす）
CACHE_NAME = 'cache.json'
CACHE_VERSION = 7      # 7: 決定ログを上限なしで読む・月別の決定ファイルを足した（作り直す）。6: 禁止語を含む題名・リンクを入れない（作り直す）。5: f に file・kind（要約カード）を足した。4: テーマ別ファイルの項目に g（題名・本文のリンク）を足した。3: f（冒頭の枠から読んだ種類・関係）
# 更新時刻が粗いファイルシステム・同期ツールでは、同じ大きさの書き換えで更新時刻が変わらないことがある（git の racy 問題と同じ）。
# 読んだ時点で更新時刻が「今」に近かったファイルは、中身の短い指紋（h）も控え、次に使うときは指紋で確かめる（古いファイルは指紋なし＝今まで通り開かない）。
RACY_NS = 2 * 10 ** 9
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


class Source(object):
    """原本のファイル1つ（種類は decisions / theme / diary / ledger）。stat は列挙のとき1回だけ取る。"""
    __slots__ = ('rel', 'path', 'kind', 'day', 'mtime_ns', 'size', 'mtime')

    def __init__(self, rel, path, kind, day, stat):
        self.rel, self.path, self.kind, self.day = rel, path, kind, day
        self.mtime_ns, self.size, self.mtime = stat.st_mtime_ns, stat.st_size, int(stat.st_mtime)


def _stat(path):
    try:
        return os.stat(path)
    except OSError:
        return None


def _scan_md(base, rel_base, prune, skip_readme, prune_rels=(), vault=None):
    """base の下の .md を、隠しファイル・隠しフォルダ・prune の名前のフォルダを除いて (rel, path, stat) で返す（順は不定）。
    シンボリックリンクは、行き先が記憶フォルダ（vault。省略時は base）の中のときだけ辿る。外を指すもの・輪になるもの（今いる場所の上の階層へ戻るもの）は辿らない。"""
    found = []
    root_real = Path(vault if vault is not None else base).resolve()
    base_real = Path(base).resolve()
    if base_real != root_real and root_real not in base_real.parents:
        return found   # 起点のフォルダ自体が、記憶フォルダの外を指すリンク
    pending = [(base, rel_base, base_real, frozenset([root_real, base_real]))]
    while pending:
        folder, rel_folder, folder_real, chain = pending.pop()
        try:
            with os.scandir(folder) as handle:
                children = list(handle)
        except OSError:
            continue
        for child in children:
            name = child.name
            if name.startswith('.'):
                continue
            try:
                real = vault_names.child_real(root_real, folder_real, child.path, name)
                if real is None:
                    continue
                if child.is_dir():   # シンボリックリンクのフォルダは、記憶フォルダの中を指すときだけ辿る
                    if real not in chain and name not in prune and (rel_folder + name) not in prune_rels:
                        pending.append((child.path, rel_folder + name + '/', real, chain | {real}))
                    continue
                if not name.endswith('.md') or (skip_readme and name.lower() == 'readme.md') or not child.is_file():
                    continue
                found.append((rel_folder + name, child.path, child.stat()))
            except OSError:
                continue
    return found


def _by_parts(item):
    return item[0].split('/')


def theme_layout(vault, names):
    """テーマ別のフォルダの置き場: (最上位のフォルダ名の一覧, 全階層で外す名前, 外すパス)。"""
    vault = str(vault)
    # テーマ別ではないフォルダ。1段の名前は、トップで外し（archive は、どの階層でも外す）、2段以上の名前（例: Notes/Archive）は、そのパスのところで外す
    # decisions_rollover の月別ファイル（決定ログ名のフォルダ）は、テーマ別としては読まない（決定の行として scan_sources が別に集める）
    month_dir = Path(names['decisions'].replace('\\', '/')).with_suffix('').as_posix()
    outside = [names['archive'], names['diary'], names['ledger'], month_dir]
    outside.extend(names[k] for k in vault_names.extra_folder_keys() if k in names)   # 外側のプラグインが足したフォルダ（記憶ではない）
    outside = [n.replace('\\', '/').strip('/') for n in outside]
    skip = set(n for n in outside if '/' not in n)
    prune_rels = set(n for n in outside if '/' in n)
    prune = set([names['archive']]) if '/' not in names['archive'] else set()
    root_real = Path(vault).resolve()
    try:
        with os.scandir(vault) as handle:
            tops = sorted(e.name for e in handle if not e.name.startswith('.') and e.name not in skip and _is_dir(e, root_real))
    except OSError:
        tops = []
    return tops, prune, prune_rels


def scan_originals(vault, names, extensions):
    """テーマ別のフォルダの下の、md 以外の原本（拡張子が extensions の中）を (rel, path, stat) で返す（順はパス順）。
    隠しファイル・隠しフォルダ、アーカイブ・日記・台帳などテーマ別でないフォルダは、テーマ別ファイルの走査と同じに外す。トップ直下のファイルは見ない。"""
    vault = str(vault)
    tops, prune, prune_rels = theme_layout(vault, names)
    root_real = Path(vault).resolve()
    found = []
    for top in tops:
        top_real = Path(os.path.join(vault, top)).resolve()
        pending = [(os.path.join(vault, top), top + '/', top_real, frozenset([root_real, top_real]))]
        while pending:
            folder, rel_folder, folder_real, chain = pending.pop()
            try:
                with os.scandir(folder) as handle:
                    children = list(handle)
            except OSError:
                continue
            for child in children:
                name = child.name
                if name.startswith('.'):
                    continue
                try:
                    real = vault_names.child_real(root_real, folder_real, child.path, name)
                    if real is None:
                        continue
                    if child.is_dir():
                        if real not in chain and name not in prune and (rel_folder + name) not in prune_rels:
                            pending.append((child.path, rel_folder + name + '/', real, chain | {real}))
                        continue
                    ext = name.rsplit('.', 1)[-1].lower() if '.' in name else ''
                    if ext in extensions and child.is_file():
                        found.append((rel_folder + name, child.path, child.stat()))
                except OSError:
                    continue
    found.sort(key=_by_parts)
    return found


def scan_sources(vault, names, today):
    """原本のファイルを1回の走査で列挙する。{decisions, theme, diary, ledger}（それぞれ Source のリスト。theme・ledger はパス順、diary は名前順）。"""
    vault = str(vault)
    result = {'decisions': [], 'monthly': [], 'theme': [], 'diary': [], 'ledger': []}
    stat = _stat(os.path.join(vault, names['decisions']))
    if stat is not None and S_ISREG(stat.st_mode) and vault_names.safe_inside(vault, names['decisions']) is not None:
        result['decisions'].append(Source(names['decisions'].replace('\\', '/'), os.path.join(vault, names['decisions']), 'decisions', None, stat))
    result['monthly'] = scan_monthly(vault, names)
    tops, prune, prune_rels = theme_layout(vault, names)
    theme = []
    for top in tops:
        theme.extend(_scan_md(os.path.join(vault, top), top + '/', prune, True, prune_rels, vault))
    theme.sort(key=_by_parts)
    result['theme'] = [Source(rel, path, 'theme', None, st) for rel, path, st in theme]
    since, last = (today - timedelta(days=DIARY_DAYS)).isoformat(), today.isoformat()
    diary_dir = os.path.join(vault, names['diary'])
    try:
        diary_names = sorted(os.listdir(diary_dir)) if vault_names.safe_inside(vault, names['diary']) is not None else []
    except OSError:
        diary_names = []
    for name in diary_names:
        match = DIARY_NAME.match(name)
        if match and since <= match.group(1) <= last:
            path = os.path.join(diary_dir, name)
            st = _stat(path)
            if st is not None and S_ISREG(st.st_mode) and vault_names.safe_inside(vault, names['diary'], name) is not None:
                result['diary'].append(Source(names['diary'].replace('\\', '/').rstrip('/') + '/' + name, path, 'diary', match.group(1), st))
    ledger_dir = os.path.join(vault, names['ledger'])
    if os.path.isdir(ledger_dir) and vault_names.safe_inside(vault, names['ledger']) is not None:
        found = _scan_md(ledger_dir, names['ledger'].replace('\\', '/').rstrip('/') + '/', (), True, (), vault)
        found.sort(key=_by_parts)
        result['ledger'] = [Source(rel, path, 'ledger', None, st) for rel, path, st in found]
    return result


def monthly_dir_rel(names):
    """月別ファイルのフォルダ（決定ログの名前から拡張子を除いたもの）の、記憶フォルダからの相対パス（/ 区切り）。"""
    return Path(names['decisions'].replace('\\', '/')).with_suffix('').as_posix()


def scan_monthly(vault, names):
    """decisions_rollover.py の月別ファイル（YYYY-MM.md など、月別フォルダ直下の .md）を、新しい月から Source（種類は decisions）で返す。"""
    rel_dir = monthly_dir_rel(names)
    folder = os.path.join(str(vault), *rel_dir.split('/'))
    found = []
    try:
        if not os.path.isdir(folder) or vault_names.safe_inside(vault, *rel_dir.split('/')) is None:
            return found
        entries = sorted(os.listdir(folder), reverse=True)
    except OSError:
        return found
    for name in entries:
        if name.startswith('.') or not name.endswith('.md') or name.lower() == 'readme.md':
            continue
        path = os.path.join(folder, name)
        st = _stat(path)
        if st is not None and S_ISREG(st.st_mode) and vault_names.safe_inside(vault, *(rel_dir.split('/') + [name])) is not None:
            found.append(Source(rel_dir + '/' + name, path, 'decisions', None, st))
    return found


def _is_dir(entry, root_real):
    """トップのフォルダか。シンボリックリンクは行き先が記憶フォルダの中のときだけ。"""
    try:
        return entry.is_dir() and (not entry.is_symlink() or vault_names.real_inside(root_real, entry.path) is not None)
    except OSError:
        return False


def all_sources(scanned):
    """指紋・走査の順（決定ログ・テーマ別・日記・台帳）。"""
    return scanned['decisions'] + scanned['monthly'] + scanned['theme'] + scanned['diary'] + scanned['ledger']


def read(path, limit=vault_text.READ_LIMIT):
    return vault_text.read_text(path, limit)


def read_limit(kind):
    """読む大きさの上限（バイト）。決定ログ（月別ファイルも）は、古い行を落とさないよう上限なし（None）。"""
    return None if kind == 'decisions' else vault_text.READ_LIMIT


def clean(text):
    if '](' in text:
        text = vault_text.LINK.sub(r'\1', text)
    if '<!--' in text:
        text = vault_text.COMMENT.sub('', text)
    return ' '.join(text.split())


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
        if stripped[0] == '|':
            if vault_text.TABLE_RULE.match(stripped):
                if last_table:  # 区切り行の直前は表の見出し行
                    out.pop()
                last_table = False
                continue
            body = vault_text.table_pair(stripped)
        else:
            if stripped[0] not in '-*+':
                continue
            match = BULLET.match(stripped)
            if not match:
                continue
            body = CHECKBOX.sub('', match.group(1))
        body = clean(body)
        last_table = False
        if len(body) >= MIN_ATOM_CHARS:
            out.append(body)
            last_table = stripped[0] == '|'
    return out


def line_key(kind, day, body):
    """決定ログ・日記の行の、台帳の件としての ID（置き換えられたかを見るため）。theme の行は None。"""
    if kind == 'decisions':
        match = DATE_HEAD.match(body)
        return ledger.line_id('decision', match.group(1), body[match.end():]) if match else None
    if kind == 'diary' and day:
        return ledger.line_id('log', day, body)
    return None


def digest_parts(text, banned):
    """テーマ別ファイルの (見出し, 先頭の箇条書き2行)。禁止語を含む行は除く。"""
    heading, bullets = '', []
    for line in text.replace('\r\n', '\n').split('\n'):
        stripped = line.strip()
        if not heading and stripped.startswith('#'):
            heading = clean(stripped.lstrip('#'))
            continue
        if len(bullets) < 2:
            match = BULLET.match(stripped)
            if match:
                body = clean(CHECKBOX.sub('', match.group(1)))
                if len(body) >= MIN_ATOM_CHARS and not (banned and vault_settings.find_words(body, banned)):
                    bullets.append(vault_text.clip(body, 50))
    if heading and banned and vault_settings.find_words(heading, banned):
        heading = ''
    return heading, bullets


def parse_source(src, banned):
    """ファイルを1回だけ読んで、キャッシュに入れる形（JSON にできる dict）にする。読めなければ None。
    a: 行の一覧（文字列。置換・台帳の鍵つきの行は [文, 鍵, 置換した ID の一覧]）、d: テーマ別ファイルの要約 [見出し, [箇条書き]]。"""
    text = read(src.path, read_limit(src.kind))
    if text is None:
        return None
    meta = None
    if src.kind == 'theme':   # 冒頭の枠（種類・関係）は、行にも要約にも入れない
        meta = vault_frontmatter.read_meta(text, src.rel, banned, src.path)
        text = vault_frontmatter.split_front_matter(text)[1]
        title, targets, names = vault_graph.extract_links(text)   # 題名・本文のリンク（graph.json の材料）
        # 題名・リンクの行き先・[[名前]] も、禁止語を含むものは入れない（cache.json・graph.json に生の語を残さない）
        links = [clean(title), targets, names]
        if banned:
            title_banned = bool(vault_settings.find_words(links[0], banned) or vault_settings.find_words(title, banned))
            links = ['' if title_banned else links[0],
                     [t for t in targets if not vault_settings.find_words(t, banned)],
                     [n for n in names if not vault_settings.find_words(n, banned)]]
            if title_banned:
                links.append(True)    # 題名が禁止語を含む印。graph.json に、このファイルを入れない（題名は残さない）
    items = []
    for body in lines_of(src.kind, text):
        if banned and vault_settings.find_words(body, banned):
            continue
        clipped = vault_text.clip(body, ATOM_CLIP)
        key = line_key(src.kind, src.day, body)
        repl = ledger.replaced_ids(body) if '置換' in body else []
        items.append([clipped, key, repl] if (key or repl) else clipped)
    entry = {'m': src.mtime_ns, 's': src.size, 'k': src.kind, 'a': items}
    if src.mtime_ns >= time.time_ns() - RACY_NS:
        digest = content_hash(src.path)
        if digest is None:
            return None
        entry['h'] = digest
    if src.kind == 'theme':
        heading, bullets = digest_parts(text, banned)
        entry['d'] = [heading, bullets]
        entry['f'] = meta
        entry['g'] = links
    return entry


def content_hash(path):
    """ファイルの中身の短い指紋（blake2b）。読めなければ None。"""
    try:
        with open(path, 'rb') as stream:
            return hashlib.blake2b(stream.read(), digest_size=16).hexdigest()
    except OSError:
        return None


def banned_signature(banned):
    return vault_settings.banned_signature(banned)


def load_cache(vault, signature):
    """.agent/build/cache.json の {相対パス: 項目}。無い・壊れている・版や禁止語が違うときは空（全部読み直す）。"""
    path = vault_names.agent_path(vault, 'build', CACHE_NAME)   # リンクは読まない
    if path is None:
        return {}
    try:
        with open(str(path), 'rb') as stream:
            data = json.loads(stream.read().decode('utf-8'))
        if data.get('version') != CACHE_VERSION or data.get('banned') != signature or not isinstance(data.get('files'), dict):
            return {}
        return data['files']
    except (OSError, ValueError, AttributeError):
        return {}


class Reader(object):
    """原本の行を、キャッシュ（更新時刻・大きさが同じファイル）か、読み直しで返す。使ったものだけを次回のキャッシュにする。"""

    def __init__(self, cache, banned):
        self.cache, self.banned, self.used = cache, banned, {}

    @staticmethod
    def _same_content(old, src):
        """指紋つきの項目（読んだとき更新時刻が「今」に近かった）は、今の中身の指紋が同じときだけ使い回す。"""
        if 'h' not in old:
            return True
        return content_hash(src.path) == old['h']

    def get(self, src):
        entry = self.used.get(src.rel)
        if entry is not None:
            return entry
        old = self.cache.get(src.rel)
        if (isinstance(old, dict) and old.get('m') == src.mtime_ns and old.get('s') == src.size and old.get('k') == src.kind
                and isinstance(old.get('a'), list) and (src.kind != 'theme' or (isinstance(old.get('d'), list) and isinstance(old.get('f'), dict) and isinstance(old.get('g'), list)))
                and self._same_content(old, src)):
            entry = old
            if 'h' in old and src.mtime_ns < time.time_ns() - RACY_NS:   # 確かめられて、もう「今」ではない。指紋は要らない
                entry = {k: v for k, v in old.items() if k != 'h'}
        else:
            entry = parse_source(src, self.banned)
            if entry is None:
                return None
        self.used[src.rel] = entry
        return entry


def _atom(rel, clipped, day):
    ident = hashlib.sha1((rel + '\0' + clipped).encode('utf-8')).hexdigest()[:6]
    match = DATE_HEAD.match(clipped)
    return {'id': ident, 'text': clipped, 'file': rel, 'date': match.group(1) if match else day}


def _entry_atoms(src, entry, replaced, limit=None):
    """ファイルの項目から [(atom, 台帳の鍵)]。limit 行まで。同じ id の行は、ファイルの中で先の1行だけ。"""
    found, seen = [], set()
    for item in entry['a']:
        if limit is not None and len(found) >= limit:
            break
        if isinstance(item, list):
            clipped, key, repl = item
            replaced.update(repl)
        else:
            clipped, key = item, None
        atom = _atom(src.rel, clipped, src.day)
        if atom['id'] in seen:
            continue
        seen.add(atom['id'])
        found.append((atom, key))
    return found


def collect_atoms(vault, names, banned, today, scanned, reader):
    """索引に入れる行。決定ログ・日記・台帳の行は全部、月別ファイルの決定の行は新しい月から MAX_ATOMS の半分まで、テーマ別の行は更新の新しいファイルから、上限（MAX_ATOMS）まで。
    並びは 決定ログ・月別（新しい月から）・テーマ別（パス順）・日記・台帳。同じ id の行は先の1行だけ、置き換えられた件は除く。"""
    replaced = set()
    first, last = [], []          # 決定ログ / 日記と台帳
    months = []                   # 月別ファイルの決定の行（新しい月から。(Source, 項目)）
    for src in scanned['decisions']:
        entry = reader.get(src)
        if entry is not None:
            first.extend(_entry_atoms(src, entry, replaced))
    for src in scanned['monthly']:   # 置き換えの印は、予算の外の古い月のものも全部集める
        entry = reader.get(src)
        if entry is not None:
            months.append((src, entry))
            for item in entry['a']:
                if isinstance(item, list):
                    replaced.update(item[2])
    for src in scanned['diary']:
        entry = reader.get(src)
        if entry is not None:
            last.extend(_entry_atoms(src, entry, replaced))
    if ledger.enabled(vault, names):
        every = ledger.read_atoms(vault, names)
        replaced.update(ledger.superseded(every))
        since = (today - timedelta(days=DIARY_DAYS)).isoformat()
        for atom in ledger.unfolded(vault, names):
            if vault_settings.is_context_excluded(atom['file'], vault_settings.load(vault)['context_exclude']):
                continue
            if atom['kind'] == 'log' and (atom['date'] < since or atom['date'] > today.isoformat()):
                continue
            body = clean('%s %s' % (atom['date'], atom['text']) if atom['kind'] == 'decision' else atom['text'])
            if len(body) < MIN_ATOM_CHARS or (banned and vault_settings.find_words(body, banned)):
                continue
            last.append((_atom(atom['file'], vault_text.clip(body, ATOM_CLIP), atom['date']), atom['id']))
    # 月別ファイルの決定の行: 新しい月から、MAX_ATOMS の半分（と残りの枠）まで。置き換えられた行は数えない
    month_atoms = []
    month_room = max(0, min(MAX_ATOMS // 2, MAX_ATOMS - len(first) - len(last)))
    for src, entry in months:
        if month_room <= 0:
            break
        for atom, key in _entry_atoms(src, entry, set()):
            if key and key in replaced:
                continue
            if month_room <= 0:
                break
            month_atoms.append((atom, key))
            month_room -= 1
    # 残りの枠を、テーマ別の行に使う（更新の新しいファイルから）
    room = MAX_ATOMS - len(first) - len(month_atoms) - len(last)
    chosen = {}
    for src in sorted(scanned['theme'], key=lambda s: (-s.mtime_ns, s.rel)):
        if room <= 0:
            break
        entry = reader.get(src)
        if entry is None:
            continue
        got = _entry_atoms(src, entry, replaced, room)
        if got:
            chosen[src.rel] = got
            room -= len(got)
    theme = []
    for src in scanned['theme']:
        theme.extend(chosen.get(src.rel, ()))
    atoms, seen = [], set()
    for atom, key in first + month_atoms + theme + last:
        if atom['id'] in seen or (banned and vault_settings.find_words(atom['file'], banned)):   # パスに禁止語がある行は、索引（index.json）へ入れない
            continue
        seen.add(atom['id'])
        if not (key and key in replaced):
            atoms.append(atom)
    return atoms[:MAX_ATOMS]


def fingerprint(sources):
    digest = hashlib.sha1()
    for src in sources:
        item = '%s|%d|%d' % (src.rel, src.mtime, src.size)
        digest.update(item.encode('utf-8') + b'\n')
    return digest.hexdigest()[:16]


def build_index(atoms, fp, generated, files=None, meta=None):
    """meta: {相対パス: 種類・関係}。別名（aliases）の語は、そのファイルの全部の行の検索の語に足す（行の文・長さは変えない）。"""
    postings, lens = {}, []
    meta = meta or {}
    alias_terms = {}
    for rel, info in meta.items():
        found = set(terms_of(' '.join(info.get('aliases') or ())))
        if found:
            alias_terms[rel] = found
    for number, atom in enumerate(atoms):
        terms = terms_of(atom['text'])
        lens.append(len(terms))
        for term in set(terms) | alias_terms.get(atom['file'], set()):
            postings.setdefault(term, []).append(number)
    return {'version': VERSION, 'generated': generated, 'fingerprint': fp, 'files': files or {},
            'meta': meta, 'atoms': atoms, 'lens': lens, 'terms': postings}


def collect_meta(vault, scanned, reader, used):
    """行のあるテーマ別ファイルの {相対パス: {type, inferred, status, aliases, related[, unknown_type]}}。"""
    known = vault_frontmatter.known_types(vault)
    result = {}
    for src in scanned['theme']:
        if src.rel not in used:
            continue
        entry = reader.get(src)
        info = entry.get('f') if entry else None
        if not isinstance(info, dict):
            continue
        item = dict((k, info.get(k)) for k in ('type', 'inferred', 'status', 'aliases', 'related', 'file', 'kind'))
        if not info.get('inferred') and info.get('type') not in known:
            item['unknown_type'] = True
        result[src.rel] = item
    return result


def collect_graph(scanned, reader, fp, generated, banned):
    """テーマ別ファイル全部の題名・種類・関係・本文のリンクから graph.json の中身。読めたファイルだけ。"""
    records = []
    for src in scanned['theme']:
        entry = reader.get(src)
        if entry is not None and isinstance(entry.get('f'), dict) and isinstance(entry.get('g'), list):
            records.append((src.rel, {'f': entry['f'], 'g': entry['g']}))
    return vault_graph.build_graph(records, banned, fp, generated)


def write_graph_files(vault, graph, banned=None):
    """graph.json と map.md を、変わったときだけ書く（どちらも無くて一覧にするファイルも無いときは作らない）。(graph を書いたか, map を書いたか)。失敗しても例外は出さない。"""
    try:
        graph_path = vault_names.agent_path(vault, 'build', vault_graph.GRAPH_NAME)
        map_path = vault_names.agent_path(vault, 'build', vault_graph.MAP_NAME)
        if graph_path is None or map_path is None:
            return False, False
        wrote_graph = wrote_map = False
        if graph['entities'] or graph_path.is_file():
            wrote_graph = write_if_changed(graph_path, vault_graph.graph_text(graph), vault_graph.same_graph)
        if graph['entities'] or map_path.is_file():
            wrote_map = write_if_changed(map_path, vault_graph.map_text(graph, banned))
        return wrote_graph, wrote_map
    except Exception:
        return False, False


def digest_text(scanned, reader, banned):
    """テーマ別ファイルの要約。上限（DIGEST_CAP）に届くところまで読めば足りるので、残りのファイルは読まない（数だけ数える）。"""
    theme = scanned['theme']
    head = 'ファイルの中身の要約（自動。詳しくは該当ファイルを開く）:'
    shown, size, total = [], len(head), None
    for number, src in enumerate(theme):
        entry = reader.get(src)
        if entry is None:
            continue
        heading, bullets = entry['d']
        line = '- %s: %s' % (src.rel, heading or '（見出しなし）')
        if bullets:
            line += ' — ' + ' / '.join(bullets)
        line = vault_text.masked_clip(line, DIGEST_LINE, banned)   # ファイル名も含め、禁止語は切る前に伏せる
        if size + len(line) + 1 > DIGEST_CAP:
            total = len(shown) + (len(theme) - number)   # 読めないファイルは、読まなかった分では数えない
            shown.append('- …ほか %d ファイル' % (total - len(shown)))
            break
        shown.append(line)
        size += len(line) + 1
    if not shown:
        return ''
    return vault_settings.signature_line(banned) + head + '\n' + '\n'.join(shown) + '\n'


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


def save_cache(vault, signature, files):
    path = vault_names.agent_path(vault, 'build', CACHE_NAME)
    if path is None:
        raise ValueError('キャッシュの置き場が記憶フォルダの外を指しています')
    data = json.dumps({'version': CACHE_VERSION, 'banned': signature, 'files': files}, ensure_ascii=False, separators=(',', ':'))
    vault_tools.write_doc(path, data + '\n')


class _Terms(object):
    """recall_index に渡す、行の検索の語の作り方（terms_of＋別名の語）。入れるときと消すときで同じ語の一覧になる（並びは語の昇順）。"""

    def __call__(self, text, alias=()):
        found = set(terms_of(text))
        found.update(alias)
        return sorted(found)

    def both(self, text, alias=()):
        """(検索の語の一覧, 語の数)。語の数は別名を含めない（BM25 の行の長さ。旧 index.json の lens と同じ）。"""
        base = terms_of(text)
        found = set(base)
        found.update(alias)
        return sorted(found), len(base)

    @staticmethod
    def alias(aliases):
        return set(terms_of(' '.join(a for a in aliases if isinstance(a, str))))


TERMS = _Terms()


def _file_rows(src, entry, banned):
    """読んだ結果から、索引に入れる行 [(文, 日付, 台帳の鍵)] と、置き換えた件の ID の集合。同じ文の行は、ファイルの中で先の1行だけ。"""
    rows, seen, replaced = [], set(), set()
    skip = bool(banned and vault_settings.find_words(src.rel, banned))   # パスに禁止語があるファイルの行は入れない（置換の印は残す）
    for item in entry['a']:
        if isinstance(item, list):
            clipped, key, repl = item
            replaced.update(repl)
        else:
            clipped, key = item, None
        if skip or clipped in seen:
            continue
        seen.add(clipped)
        match = DATE_HEAD.match(clipped)
        rows.append((clipped, match.group(1) if match else src.day, key))
    return rows, replaced


def _ledger_rows(vault, names, banned, today):
    """台帳の、決定ログ・日記へ合流前の行 [(ファイル, 文, 日付, 件の ID)] と、置き換えられた件の ID の集合。"""
    rows, replaced = [], set()
    if not ledger.enabled(vault, names):
        return rows, replaced
    every = ledger.read_atoms(vault, names)
    replaced.update(ledger.superseded(every))
    since = (today - timedelta(days=DIARY_DAYS)).isoformat()
    folders = vault_settings.load(vault)['context_exclude']
    for atom in ledger.unfolded(vault, names):
        if vault_settings.is_context_excluded(atom['file'], folders):
            continue
        if atom['kind'] == 'log' and (atom['date'] < since or atom['date'] > today.isoformat()):
            continue
        body = clean('%s %s' % (atom['date'], atom['text']) if atom['kind'] == 'decision' else atom['text'])
        if len(body) < MIN_ATOM_CHARS or (banned and vault_settings.find_words(body, banned)):
            continue
        if banned and vault_settings.find_words(atom['file'], banned):
            continue
        clipped = vault_text.clip(body, ATOM_CLIP)
        match = DATE_HEAD.match(clipped)
        rows.append((atom['file'], clipped, match.group(1) if match else atom['date'], atom['id']))
    return rows, replaced


class _DbReader(object):
    """digest_text 用。今回読み直した項目、無ければ索引の files の項目を返す。"""

    def __init__(self, db, fresh):
        self.db, self.fresh = db, fresh

    def get(self, src):
        entry = self.fresh.get(src.rel)
        return entry if entry is not None else self.db.entry(src.rel)


def _remove_old_artifacts(vault):
    """SQLite の索引が出来たので、要らなくなった旧い作り物（index.json・cache.json）を消す（いつでも作り直せる）。"""
    for name in (INDEX_NAME, CACHE_NAME):
        try:
            path = vault_names.agent_path(vault, 'build', name)
            if path is not None and (path.is_file() or path.is_symlink()):
                os.remove(str(path))
        except OSError:
            pass


def _compile_db(vault, names, banned, signature, today, scanned, started_ns, digest_path, generated):
    """端末ごとの SQLite 索引（recall_index.py）を差分で作り、要約・地図・graph.json を書く。(結果, 変わったか) を返す。例外は呼び出し側が受ける。"""
    sources = all_sources(scanned)
    theme_fp = fingerprint(scanned['theme'])
    db = recall_index.Builder.open(vault, signature)
    try:
        db.begin()
        known = db.known_files()
        fresh, wanted, theme_changed = {}, set(), db.fresh
        now = time.time_ns()
        for src in sources:
            wanted.add(src.rel)
            row = known.get(src.rel)
            if src.kind == 'ledger':   # 台帳の行は毎回読み直す（下）。ここでは、引いた行の元ファイルが変わっていないか見るための更新時刻・大きさだけ控える
                if row is None or row[:3] != (src.mtime_ns, src.size, 'ledger'):
                    db.put_stat(src.rel, src.mtime_ns, src.size, 'ledger')
                continue
            same = row is not None and row[0] == src.mtime_ns and row[1] == src.size and row[2] == src.kind
            if same and row[3] is not None:   # 読んだとき更新時刻が「今」に近かった。中身の指紋で確かめる
                same = content_hash(src.path) == row[3]
                if same and src.mtime_ns < now - RACY_NS:
                    db.clear_hash(src.rel)
            if same:
                continue
            entry = parse_source(src, banned)
            if entry is None:   # 読めないファイルは、索引に入れない
                wanted.discard(src.rel)
                continue
            digest = entry.pop('h', None)
            rows, replaced = _file_rows(src, entry, banned)
            stored = dict((k, entry[k]) for k in ('d', 'f', 'g') if k in entry)
            db.put_file(src.rel, src.mtime_ns, src.size, src.kind, digest, stored, rows, replaced, TERMS)
            fresh[src.rel] = stored
            theme_changed = theme_changed or src.kind == 'theme'
        for rel, row in known.items():
            if rel not in wanted:
                db.remove_file(rel, TERMS)
                theme_changed = theme_changed or row[2] == 'theme'
        ledger_rows, ledger_replaced = _ledger_rows(vault, names, banned, today)
        db.replace_ledger(ledger_rows, ledger_replaced, TERMS, dict((src.rel, src.mtime_ns) for src in scanned['ledger']))
        count, total = db.stats()
        derived = (theme_changed or db.get_meta('derived_ok') != '1' or db.get_meta('graph_fp') != theme_fp
                   or not digest_path.is_file() and db.get_meta('had_digest') == '1')
        db.set_meta(fingerprint=theme_fp, generated=generated, atom_count=count, len_sum=total, built_ns=started_ns, complete='1')
        if derived:
            db.set_meta(derived_ok='0')
        changed = db.changed
        db.commit()
    except BaseException:
        db.rollback()
        db.close()
        raise
    try:
        digest_written = graph_written = map_written = False
        if derived:
            digest = digest_text(scanned, _DbReader(db, fresh), banned)
            if digest:
                digest_written = write_if_changed(digest_path, digest)
            else:   # 要約するファイルが無くなったら、古い要約を空にする（会話の最初に渡さない）
                digest_written = write_if_changed(digest_path, '') if digest_path.is_file() else False
            records = [(rel, {'f': entry['f'], 'g': entry['g']}) for rel, entry in db.theme_entries()
                       if isinstance(entry.get('f'), dict) and isinstance(entry.get('g'), list)]
            graph = vault_graph.build_graph(records, banned, theme_fp, generated)
            graph_written, map_written = write_graph_files(vault, graph, banned)
            db.set_meta(derived_ok='1', graph_fp=theme_fp, had_digest='1' if digest else '0')
        _remove_old_artifacts(vault)
    finally:
        db.close()
    return {'ok': True, 'atoms': count, 'terms': 0, 'db': True, 'index_written': changed, 'digest_written': digest_written,
            'graph_written': graph_written, 'map_written': map_written}


def _compile_legacy(vault, names, banned, signature, today, scanned, index_path, digest_path, generated):
    """従来の index.json・cache.json の作り方（SQLite が使えないときの代わり）。"""
    cache = load_cache(vault, signature)
    reader = Reader(cache, banned)
    atoms = collect_atoms(vault, names, banned, today, scanned, reader)
    digest = digest_text(scanned, reader, banned)
    sources = all_sources(scanned)
    used = set(atom['file'] for atom in atoms)
    files = dict((src.rel, [src.mtime_ns, src.size]) for src in sources if src.rel in used)   # memory_recall.py が、引いた行の元ファイルが変わっていないか見る
    index = build_index(atoms, fingerprint(sources), generated, files, collect_meta(vault, scanned, reader, used))
    graph = collect_graph(scanned, reader, index['fingerprint'], generated, banned)   # キャッシュに足す分もあるので、書く前に作る
    index_text = json.dumps(index, ensure_ascii=False, separators=(',', ':')) + '\n'
    index_written = write_if_changed(index_path, index_text, _same_index)
    if digest:
        digest_written = write_if_changed(digest_path, digest)
    else:   # 要約するファイルが無くなったら、古い要約を空にする（会話の最初に渡さない）
        digest_written = write_if_changed(digest_path, '') if digest_path.is_file() else False
    graph_written, map_written = write_graph_files(vault, graph, banned)
    if reader.used != cache:
        try:
            save_cache(vault, signature, reader.used)
        except (OSError, ValueError):
            pass   # キャッシュは作り直せる作り物。書けなくても索引は有効
    return {'ok': True, 'atoms': len(atoms), 'terms': len(index['terms']),
            'index_written': index_written, 'digest_written': digest_written,
            'graph_written': graph_written, 'map_written': map_written}


def compile_vault(vault, today=None):
    """要約・地図（.agent/build/ の digest.md・map.md・graph.json）と、引くための索引を作り直す。{ok, atoms, terms, index_written, digest_written, ...} を返す。例外は出さない。
    引くための索引は、端末ごとの SQLite（recall_index.py。記憶フォルダの外）に、変わったファイルだけの差分で作る。出来たら、旧い index.json・cache.json は消す。
    SQLite が使えない・作れないときは、従来どおり .agent/build/index.json・cache.json を作る（変わっていないファイルは開かない）。"""
    try:
        started_ns = time.time_ns()
        vault = Path(vault)
        if not vault.is_dir():
            return {'ok': False, 'reason': '記憶フォルダがありません'}
        # .agent/・build/・各ファイルがシンボリックリンクなど記憶フォルダの外へ出るときは、何も読まず・書かない
        build = vault_names.agent_path(vault, 'build')
        lock_path = vault_names.agent_path(vault, 'build.lock')
        index_path = vault_names.agent_path(vault, 'build', INDEX_NAME)
        digest_path = vault_names.agent_path(vault, 'build', DIGEST_NAME)
        if None in (build, lock_path, index_path, digest_path):
            return {'ok': False, 'reason': '.agent/ の中が記憶フォルダの外を指している（シンボリックリンク）ため、作りませんでした'}
        today = today or vault_tools.today_local()
        names = vault_names.load(vault)
        banned = vault_settings.load(vault)['banned']
        signature = banned_signature(banned)
        scanned = scan_sources(vault, names, today)
        folders = vault_settings.load(vault)['context_exclude']
        if folders:   # 「文脈に入れないフォルダ」の中の原本は、索引・要約・地図に入れない（ファイルは残る）
            scanned = dict((key, [s for s in found if not vault_settings.is_context_excluded(s.rel, folders)]) for key, found in scanned.items())
        generated = vault_tools.now_local().strftime('%Y-%m-%d %H:%M')
        try:
            with file_lock.file_lock(lock_path, busy_message='作成中'):
                result = None
                if recall_index.enabled():
                    try:
                        result = _compile_db(vault, names, banned, signature, today, scanned, started_ns, digest_path, generated)
                    except Exception:
                        recall_index.drop(vault)   # 作りかけ・壊れた索引は残さない（memory_recall が古い索引を引かないように）。従来の作り方に切り替える
                        result = None
                if result is None:
                    recall_index.drop(vault)
                    result = _compile_legacy(vault, names, banned, signature, today, scanned, index_path, digest_path, generated)
        except ValueError:
            return {'ok': False, 'reason': 'ほかの処理が作成中です'}
        return result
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
            if result.get('db'):
                print('索引: %s（%d行）' % (state, result['atoms']))
            else:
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
