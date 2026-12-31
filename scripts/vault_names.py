"""記憶フォルダの設定ファイル（settings.md。旧名の 設定.md も読める）から、起点ファイルとフォルダの「実名」を読む共通モジュール。

- 「起点ファイルの実名」の表: 目次・決定ログ・確認メモ・目標・日記フォルダ・アーカイブフォルダ
- 「テーマ別フォルダの構成」の表: 置く先に書かれたフォルダ（例: Personal/・Study/・Work/）。
  任意の3列目「キー」（英語の決まった名前。例: profile・business・research）があれば、道具はラベルの言葉ではなくキーで置き場所を見分ける。
  2列の表（旧い形）も、ずっと読める（キーが無いときは、ラベルの言葉から推す今までの方法にもどる）。
- セルに注記が付いていてもよい（例: 「memory.md（作り方は…）」）。最初の .md か / で終わるパス風の語を実名にする。
- 書いていない・空・「（例」を含む（雛形のまま）ときは未設定として、既定名にもどる。
- 読み取り専用。標準ライブラリだけ。
"""
import os
import re
from pathlib import Path

import memory_hooks

# 設定ファイルの名前。settings.md が先（既定）。旧名の 設定.md も、あれば読む。
SETTINGS_NAMES = ('settings.md', '設定.md')

# 役割 -> (キー, 既定名)。フォルダの既定名は末尾の / なしで持つ。
ROLES = {
    '目次': ('index', 'index.md'),
    '決定ログ': ('decisions', 'decisions.md'),
    '確認メモ': ('review', 'review-notes.md'),
    '目標': ('goal', 'goal.md'),
    '日記フォルダ': ('diary', 'diary'),
    'アーカイブフォルダ': ('archive', 'archive'),
}
FOLDER_KEYS = ('diary', 'archive')
DEFAULT_THEME_FOLDERS = ('profile', 'work', 'research')
NAMES_HEADING = '起点ファイルの実名'
THEMES_HEADING = 'テーマ別フォルダの構成'

_FILE_TOKEN = re.compile(r'[^\s（）()「」『』、，,；;|`*]+\.md')
_DIR_TOKEN = re.compile(r'[^\s（）()「」『』、，,；;|`*]+/')


def roles():
    """役割名 -> (キー, 既定名)。外側のプラグインの差し込み（memory_extension.NAMES）を足したもの。"""
    found = dict(ROLES)
    extra = memory_hooks.get('NAMES') or {}
    if isinstance(extra, dict):
        found.update(extra)
    return found


def folder_keys():
    """フォルダのキー（実名の末尾の / を取るもの）。差し込み（memory_extension.FOLDER_KEYS）を足したもの。"""
    return tuple(FOLDER_KEYS) + tuple(k for k in (memory_hooks.get('FOLDER_KEYS') or ()) if k not in FOLDER_KEYS)


def extra_folder_keys():
    """差し込みで足されたフォルダのキー（記憶のテーマ別フォルダではないもの）。"""
    return tuple(k for k in folder_keys() if k not in FOLDER_KEYS)


def defaults():
    return dict((key, default) for key, default in roles().values())


def settings_file(vault):
    for name in SETTINGS_NAMES:
        path = Path(vault) / name
        if path.is_file() and safe_inside(vault, name) is not None:   # 記憶フォルダの外を指すリンクは読まない
            return path
    return None


def _cells(line):
    line = line.strip()
    if not line.startswith('|'):
        return None
    return [c.strip() for c in line.strip('|').split('|')]


def _tables(text):
    """見出し（## …）ごとの表の行 {見出し: [[セル, …], …]}。区切り行と見出し行は含めない（先頭の行は見出し行として除く）。"""
    sections, heading, rows = {}, None, []
    for line in text.splitlines():
        if line.startswith('## '):
            heading, rows = line[3:].strip(), []
            sections[heading] = rows
            continue
        cells = _cells(line)
        if heading is None or cells is None:
            continue
        if all(re.fullmatch(r':?-{2,}:?', c) for c in cells if c) and any(cells):
            continue
        rows.append(cells)
    return sections


def _section(sections, prefix):
    for heading, rows in sections.items():
        if heading.startswith(prefix):
            return rows
    return None


KEY_TITLES = ('キー', 'key')


def key_column(cells):
    """表の見出し行のセルから、キーの列の番号（無ければ None）。見出しは「キー」か「key」（大文字小文字は問わない）。"""
    for index, cell in enumerate(cells):
        if cell.replace('`', '').strip().lower() in KEY_TITLES:
            return index
    return None


def _clean_key(cell):
    return cell.replace('`', '').strip().lower()


def _is_unset(cell):
    return not cell or '（例' in cell or '(例' in cell


_DRIVE = re.compile(r'^[A-Za-z]:')


def _vault_relative(token):
    """先頭の / は「記憶フォルダの直下から」の書き方（例: /日記/）として外す。/ だけ・// だけは空になる。"""
    return token.lstrip('/')


def is_safe_name(token):
    """記憶フォルダの中だけを指す相対パスか。ドライブ名・バックスラッシュ・「..」の段・空の段・NUL は不可。"""
    if not token or '\\' in token or '\x00' in token or _DRIVE.match(token):
        return False
    parts = token.rstrip('/').split('/')
    return all(part not in ('', '.', '..') for part in parts)


def inside(root, *rel):
    """root の下の rel を指す Path。シンボリックリンクなどで記憶フォルダの外へ出るときは ValueError（読み書きの直前の最後の砦）。"""
    base = Path(root)
    target = base.joinpath(*rel)
    try:
        resolved_base, resolved = base.resolve(), target.resolve()
    except (OSError, RuntimeError, ValueError):
        raise ValueError('記憶フォルダの中のパスとして扱えません: %s' % target)
    if resolved != resolved_base and resolved_base not in resolved.parents:
        raise ValueError('記憶フォルダの外を指すパスです（使いません）: %s' % target)
    return target


def safe_inside(root, *rel):
    """root の下の rel の実体の Path。記憶フォルダの外を指すとき・解決できないときは None（例外は出さない）。
    まだ無いパスは、親の実体が記憶フォルダの中で、最後の名前がリンクでない（切れたリンクも不可）ときだけ通す（リンクをたどった書き込みを防ぐ）。"""
    try:
        base = Path(root).resolve()
        target = Path(root).joinpath(*rel)
        if os.path.lexists(str(target)):
            if target.is_symlink() and not target.exists():
                return None   # 切れたリンク
            real = target.resolve()
        else:
            real = target.parent.resolve() / target.name
    except (OSError, RuntimeError, ValueError):
        return None
    if real == base or base in real.parents:
        return real
    return None


DIARY_FILE = re.compile(r'^(\d{4}-\d{2}-\d{2})\.md$')


def diary_parts(day):
    """その日の日記の、日記フォルダからの相対（('YYYY', 'MM', 'YYYY-MM-DD.md')）。day は date か 'YYYY-MM-DD'。"""
    text = str(day)[:10]
    return (text[:4], text[5:7], text + '.md')


def diary_path(root, names, day):
    """その日の日記の書き先。年/月のフォルダが既定で、前の版の置き場（日記フォルダの直下）にだけあるときは、そこへ書く（1日を2つに分けない）。"""
    new = inside(root, names['diary'], *diary_parts(day))
    old = inside(root, names['diary'], diary_parts(day)[-1])
    return old if old.is_file() and not new.is_file() else new


def diary_day_files(root, names, day):
    """その日の日記のファイル（直下の前の置き場と、年/月のフォルダ。あるものだけ。移し終わるまでは両方を読む）。"""
    found = [safe_inside(root, names['diary'], *parts) for parts in (diary_parts(day)[-1:], diary_parts(day))]
    return [path for path in found if path is not None and path.is_file()]


def diary_files(root, names):
    """日記の全ファイル [(日付 'YYYY-MM-DD', 記憶フォルダからの相対パス, Path)]（日付の順）。直下（前の置き場）と年/月のフォルダの両方。"""
    base = names['diary'].replace('\\', '/').rstrip('/')
    folder = Path(root) / base
    found = []
    for pattern in ('*.md', '[0-9][0-9][0-9][0-9]/[0-9][0-9]/*.md'):
        try:
            paths = list(folder.glob(pattern))
        except OSError:
            continue
        for path in paths:
            match = DIARY_FILE.match(path.name)
            rel = path.relative_to(folder).as_posix()
            if match and safe_inside(root, base, rel) is not None:
                found.append((match.group(1), base + '/' + rel, path))
    return sorted(found, key=lambda item: (item[0], item[1].count('/'), item[1]))


AGENT_DIR = '.agent'


def agent_path(root, *rel):
    """記憶フォルダの裏方の置き場（.agent/ の下）の rel を指す Path。使ってよくないときは None（例外は出さない）。
    .agent 自体・途中のフォルダ・最後のファイルのどれかがシンボリックリンク（切れたリンクも）のとき、
    実体が記憶フォルダの外になるとき、rel が安全な相対パスでないときは None。読み書きの前に必ず通す（外へ書き出さない・外を読まない）。"""
    if rel and not is_safe_name('/'.join(rel)):
        return None
    current = Path(root)
    for part in (AGENT_DIR,) + tuple(rel):
        current = current / part
        try:
            if os.path.islink(str(current)):
                return None
        except (OSError, ValueError):
            return None
    if safe_inside(root, AGENT_DIR, *rel) is None:
        return None
    return Path(root).joinpath(AGENT_DIR, *rel)


def real_inside(root_real, path):
    """path（シンボリックリンクでもよい）の行き先が root_real（resolve 済みの記憶フォルダ）の中なら、その実体の Path。外・解決できないときは None。"""
    try:
        real = Path(path).resolve()
    except (OSError, RuntimeError, ValueError):
        return None
    if real == root_real or root_real in real.parents:
        return real
    return None


def child_real(root_real, parent_real, child, name):
    """child（フォルダ・ファイル）の実体の Path。シンボリックリンクは行き先が記憶フォルダの中のときだけ（外・切れたリンクは None）。ふつうのものは 親の実体 / 名前。"""
    if Path(child).is_symlink():
        return real_inside(root_real, child)
    return Path(parent_real) / name


def first_path(cell, folder=False):
    """セルの文章から、最初のパス風の語を返す（無ければ None）。folder=True は末尾の / を取って返す。"""
    if _is_unset(cell):
        return None
    cell = cell.replace('`', '')
    if folder:
        found = _DIR_TOKEN.search(cell)
        if found:
            token = _vault_relative(found.group(0))
            return token.rstrip('/') if is_safe_name(token) else None   # 安全でない書き方は未設定として既定名にもどる
        return None
    found = _FILE_TOKEN.search(cell)
    token = _vault_relative(found.group(0)) if found else ''
    return token if is_safe_name(token) else None


def all_folders(cell):
    if _is_unset(cell):
        return []
    tokens = (_vault_relative(t) for t in _DIR_TOKEN.findall(cell.replace('`', '')))
    return [t.rstrip('/') for t in tokens if is_safe_name(t)]


def parse(text):
    """設定ファイルの本文から {名前のキー: 実名, 'themes': [フォルダ, …], 'theme_rows': [(ラベル, [フォルダ, …]), …], 'theme_keys': {キー: [フォルダ, …]}, 'has_theme_table': bool, 'declared': {キー, …}} を返す。"""
    result = defaults()
    declared = set()
    known, folders = roles(), folder_keys()
    sections = _tables(text or '')
    rows = _section(sections, NAMES_HEADING) or []
    for cells in rows:
        if len(cells) < 2 or cells[0] not in known:
            continue
        key, _ = known[cells[0]]
        value = first_path(cells[1], folder=key in folders)
        if value:
            result[key] = value
            declared.add(key)
    themes, theme_rows, theme_keys, key_index = [], [], {}, None
    for cells in _section(sections, THEMES_HEADING) or []:
        if len(cells) < 2:
            continue
        if key_index is None and not theme_rows and key_column(cells) is not None:
            key_index = key_column(cells)   # 見出し行（キーの列がある表）
            continue
        folders = all_folders(cells[1])
        if folders:
            theme_rows.append((cells[0], folders))
            key = _clean_key(cells[key_index]) if key_index is not None and key_index < len(cells) else ''
            if key and not _is_unset(key):
                theme_keys.setdefault(key, [])
                theme_keys[key].extend(f for f in folders if f not in theme_keys[key])
        for folder in folders:
            if folder not in themes:
                themes.append(folder)
    result['themes'] = themes
    result['theme_rows'] = theme_rows
    result['theme_keys'] = theme_keys   # {キー: [フォルダ, …]}（3列目「キー」のある表だけ。無ければ空）
    result['has_theme_table'] = bool(themes)
    result['declared'] = declared
    return result


def load(vault):
    """記憶フォルダの設定ファイルから実名を読む。設定ファイルが無い・読めないときは既定名。settings に設定ファイルの場所を入れる。"""
    path = settings_file(vault) if vault else None
    text = ''
    if path is not None:
        try:
            text = path.read_bytes().decode('utf-8', 'replace').lstrip('﻿')
        except OSError:
            path = None
    names = parse(text)
    names['settings_file'] = path
    names['decisions_canonical'] = names['decisions']
    if vault:
        names['decisions'] = _numbered_stand_in(vault, names['decisions'])
    return names


def _numbered_stand_in(vault, name):
    """name のファイルが無く、「名前 (1).md」の形のファイルがちょうど1つあるときは、そちらの相対パスを返す。
    Google ドライブのパソコン版は、クラウドで作り直されたファイルを番号つきの名前で見せることがある。
    2つ以上あるときは選ばない（どれが正しいか分からないので、統合の道具と利用者に任せる）。"""
    target = Path(vault) / name
    try:
        if os.path.lexists(str(target)):
            return name
        pattern = re.compile(r'%s \(\d+\)%s' % (re.escape(target.stem), re.escape(target.suffix)))
        found = [p for p in target.parent.iterdir() if pattern.fullmatch(p.name) and p.is_file()]
    except OSError:
        return name
    if len(found) != 1:
        return name
    stand_in = Path(name).with_name(found[0].name).as_posix()
    return stand_in if safe_inside(vault, stand_in) is not None else name


def monthly_dir(names):
    """月別の決定ログのフォルダ（記憶フォルダからの相対）。番号つきの名前を読んでいるときも、本来の名前から決める。"""
    name = names.get('decisions_canonical') or names['decisions']
    return Path(name.replace('\\', '/')).with_suffix('')


def folder_for_key(names, key):
    """テーマ別フォルダの表で、キー（例: profile・business・research）に当たる最初のフォルダ（末尾の / なし）。無ければ None。"""
    folders = (names.get('theme_keys') or {}).get(_clean_key(key or ''))
    return folders[0] if folders else None


def theme_hint(names):
    """本人の仕事のこと（進め方・好み・関わる人）を置くフォルダの案内。キー profile があればそれ、
    無ければ（2列の表）ラベルの言葉から推す。設定の表が無ければ既定の profile/。"""
    keyed = folder_for_key(names, 'profile')
    if keyed:
        return keyed + '/'
    rows = names.get('theme_rows') or []
    if not rows:
        return 'profile/'
    for label, folders in rows:
        if re.search(r'好み|価値観|習慣|本人|人', label):
            return folders[0] + '/'
    return '／'.join(t + '/' for t in names['themes'])


BUSINESS_KEY = 'business'
DEFAULT_BUSINESS_FOLDER = 'work'
_BUSINESS_LABELS = (r'案件|業務|work', r'仕事')      # 先に探す語・次に探す語
_PERSONAL_LABEL = r'進め方|好み|価値観|習慣|本人|人'     # 本人のこと（進め方・好み・関わる人）の行は後回し


def _safe_relative_folder(value):
    """差し込み口が返した相対フォルダ（/区切り）。空・絶対パス・ドライブ・.. を含むものは None。"""
    if not isinstance(value, str):
        return None
    text = value.strip().replace('\\', '/').rstrip('/')
    parts = text.split('/') if text else []
    if not parts or text.startswith('/') or _DRIVE.match(text) or any(p in ('', '.', '..') for p in parts):
        return None
    return '/'.join(parts)


def business_folder(vault=None, names=None):
    """案件・業務のフォルダ（記憶フォルダからの相対パス、/区切り、末尾の / なし）。優先順位は次のとおり。
    1. 外側のプラグインの差し込み口 business_root(vault, names)（相対フォルダを返す。None なら次へ）
    2. 設定の表のキー business の行（ラベルを変えた利用者でも決まる）
    3. キーの列が無い（旧い2列の）表は、ラベルの言葉から推す（「案件・業務」を先、無ければ「仕事」。進め方・好み・人の行は後回し）
    4. work
    記憶フォルダが決まらない（vault が None）ときは、差し込み口と既定だけ。"""
    if names is None and vault is not None:
        names = load(vault)
    hooked = _safe_relative_folder(memory_hooks.call('business_root', vault, names))
    if hooked:
        return hooked
    if names is None:
        return DEFAULT_BUSINESS_FOLDER
    keyed = folder_for_key(names, BUSINESS_KEY)
    if keyed:
        return keyed
    rows = names.get('theme_rows') or []
    for pattern in _BUSINESS_LABELS:
        hit = [f for label, f in rows if re.search(pattern, label, re.I) and not re.search(_PERSONAL_LABEL, label)]
        hit = hit or [f for label, f in rows if re.search(pattern, label, re.I)]
        if hit:
            return hit[0][0]
    return DEFAULT_BUSINESS_FOLDER
