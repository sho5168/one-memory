"""端末ごとの追記台帳（ledger/）の、読み方と行の形をまとめた共通モジュール（読み取り専用。標準ライブラリだけ）。

同期フォルダに置いた記憶フォルダで、複数のPCが同じ決定ログ・日記へ同時に書くと、同期の競合コピーができる。
そこで、昼間の書き込みは端末ごとの自分のファイルへの追記だけにして、共有のファイルには触らない。夜に1台だけが、決定ログと日記へ合流する（ledger_fold.py）。

- 台帳モード: 記憶フォルダに台帳フォルダ（既定 ledger/。設定の「台帳フォルダ」で変えられる）がある、そのときだけ。無ければ今までどおり。
- 台帳のファイル: ledger/YYYY-MM/<端末名>.md。1行が1件で、追記だけ。既存の行は直さない・消さない。
    - YYYY-MM-DD HH:MM decision [分野] 内容（出どころ） ^abc123
    - YYYY-MM-DD HH:MM log HH:MM〜HH:MM（分類）話題 — … ^def456
  先頭の日付は、その件の日付（決定の日付・日記の日付）。HH:MM は書いた時刻（日本時間）。
  ^ID は、（日付・種類・本文）から作る6桁の16進数（Obsidian のブロック参照と同じ形）。同じ内容は、どの端末で書いても同じ ID になる。
  本文の中の「（置換: ^abc123）」は、その件が前の件を置き換えるという印（前の行は消さず、読むときに除く）。
- 決定ログへ合流した行は「- YYYY-MM-DD [分野] 内容 ^ID」、日記のログ節へ合流した行は「- 本文 ^ID」。
- 「合流前の件」= 台帳にあって、決定ログ（と月別ファイル）・その日の日記のログ節にまだ無い件。ID か、日付と本文の同じ行があれば合流済みとみなす。
"""
import hashlib
import json
import re
from pathlib import Path

import vault_names
import vault_tools
import work_config

KINDS = ('decision', 'log')
LEDGER_LINE = re.compile(r'^-\s+(\d{4}-\d{2}-\d{2})\s+([01]\d|2[0-3]):([0-5]\d)\s+(decision|log)\s+(\S.*?)\s*$')
REPLACES = re.compile(r'（置換:\s*\^([0-9a-f]{6})）')
ID_TEXT = re.compile(r'^\^?([0-9a-f]{6})$')
MONTH_NAME = re.compile(r'^\d{4}-\d{2}$')


def ledger_name(names=None, vault=None):
    names = names or vault_names.load(vault)
    return names['ledger']


def enabled(vault, names=None):
    """台帳モードか（台帳フォルダがあるか）。"""
    try:
        return (Path(vault) / ledger_name(names, vault)).is_dir()
    except OSError:
        return False


def normalize(text):
    return re.sub(r'\s+', ' ', text or '').strip()


def split_id(text):
    """行の本文の末尾の「 ^ID」を分ける。(空白をそろえた本文, ID or None)。"""
    text = normalize(text)
    found = re.search(r'\s\^([0-9a-f]{6})$', text)
    if found:
        return text[:found.start()].rstrip(), found.group(1)
    return text, None


def atom_id(day, kind, text):
    """（日付・種類・本文）から6桁の ID。本文の空白のゆれと、末尾の ^ID は見ない。"""
    body, _ = split_id(text)
    data = '\0'.join((str(day), kind, body)).encode('utf-8')
    return hashlib.sha1(data).hexdigest()[:6]


def key_of(day, text):
    """合流済みかを見るための、日付と本文の鍵（末尾の ^ID と空白のゆれは見ない）。"""
    return (str(day), split_id(text)[0])


def clean_id(value):
    """--replaces で渡された ID（^ は付いていてもよい）を6桁にする。不正なら ValueError。"""
    found = ID_TEXT.match((value or '').strip().lower())
    if not found:
        raise ValueError('--replaces には、置き換える行の ^ID（6桁の16進数）を指定してください')
    return found.group(1)


def replaced_ids(text):
    """本文の「（置換: ^ID）」の ID のリスト。"""
    return REPLACES.findall(text or '')


def format_line(day, clock, kind, text):
    """台帳の1行（末尾に ^ID つき）。(行, ID)。"""
    body = normalize(text)
    ident = atom_id(day, kind, body)
    return '- %s %s %s %s ^%s' % (day, clock, kind, body, ident), ident


def parse_line(line):
    """台帳の1行を {date, time, kind, text, id, replaces} にする。台帳の行でなければ None。"""
    found = LEDGER_LINE.match(line.strip())
    if not found:
        return None
    day, hour, minute, kind, rest = found.groups()
    text, claimed = split_id(rest)
    if not text:
        return None
    return {'date': day, 'time': '%s:%s' % (hour, minute), 'kind': kind, 'text': text,
            'id': claimed or atom_id(day, kind, text), 'replaces': replaced_ids(text)}


def view_line(atom):
    """決定ログ・日記のログ節へ合流するときの行。"""
    if atom['kind'] == 'decision':
        return '- %s %s ^%s' % (atom['date'], atom['text'], atom['id'])
    return '- %s ^%s' % (atom['text'], atom['id'])


def files(vault, names=None):
    """台帳の .md の一覧（README.md・隠しファイルを除く。順は名前順）。"""
    folder = Path(vault) / ledger_name(names, vault)
    try:
        found = sorted(p for p in folder.rglob('*.md') if p.is_file() and p.name.lower() != 'readme.md')
    except OSError:
        return []
    return [p for p in found if not any(part.startswith('.') for part in p.relative_to(folder).parts)]


def read_atoms(vault, names=None, since=None, kind=None):
    """台帳の全ファイルの件（{date, time, kind, text, id, replaces, file, device}）。ID が同じものは先に書かれた1件にして、日付・時刻の順。
    since（'YYYY-MM-DD'）以降の日付だけ、kind はその種類だけに絞れる。読めないファイルは飛ばす（例外は出さない）。"""
    names = names or vault_names.load(vault)
    vault = Path(vault)
    seen, atoms = set(), []
    for path in files(vault, names):
        try:
            text, _, _ = vault_tools.read_doc(path)
        except OSError:
            continue
        rel = path.relative_to(vault).as_posix()
        for line in text.split('\n'):
            atom = parse_line(line)
            if atom is None:
                continue
            atom['file'], atom['device'] = rel, path.stem
            atoms.append(atom)
    atoms.sort(key=lambda a: (a['date'], a['time'], a['id']))
    result = []
    for atom in atoms:
        if atom['id'] in seen:
            continue
        seen.add(atom['id'])
        if (since and atom['date'] < since) or (kind and atom['kind'] != kind):
            continue
        result.append(atom)
    return result


def superseded(atoms):
    """別の件に置き換えられた件の ID の集まり。"""
    ids = set()
    for atom in atoms:
        ids.update(atom['replaces'])
    return ids


def decision_files(vault, names):
    """決定ログと、月送りで作られた月別ファイル（決定ログ名のフォルダの中）。"""
    vault = Path(vault)
    main = vault / names['decisions']
    found = [main] if main.is_file() else []
    monthly = vault / Path(names['decisions']).with_suffix('')
    try:
        found.extend(sorted(p for p in monthly.glob('*.md') if p.is_file()))
    except OSError:
        pass
    return found


def _read_lines(path):
    try:
        return vault_tools.read_doc(path)[0].split('\n')
    except OSError:
        return []


def _keys(lines, dated):
    """行の集まりから (合流済みの ID の集まり, 日付と本文の鍵の集まり)。dated=True は決定ログの形（日付つきの行だけ）。"""
    ids, keys = set(), set()
    for line in lines:
        if dated:
            found = vault_tools.DATED.match(line)
            if not found:
                continue
            day = found.group(1)
            body = line[2:].strip()[len(day):]
        else:
            stripped = line.strip()
            if not re.match(r'^[-*]\s+', stripped):
                continue
            day, body = None, re.sub(r'^[-*]\s+', '', stripped)
        text, ident = split_id(body)
        if ident:
            ids.add(ident)
        keys.add((day, text))
    return ids, keys


def view_decision_keys(vault, names):
    lines = []
    for path in decision_files(vault, names):
        lines.extend(_read_lines(path))
    return _keys(lines, True)


def view_log_keys(vault, names, day):
    path = Path(vault) / names['diary'] / (str(day) + '.md')
    if not path.is_file():
        return set(), set()
    return _keys(vault_tools.log_lines('\n'.join(_read_lines(path))), False)


def in_view(atom, decision_keys, log_keys_of):
    """件が決定ログ・日記へ合流済みか。log_keys_of(日付) は、その日の日記の (ID の集まり, 鍵の集まり)。"""
    if atom['kind'] == 'decision':
        ids, keys = decision_keys
        return atom['id'] in ids or key_of(atom['date'], atom['text']) in keys
    ids, keys = log_keys_of(atom['date'])
    return atom['id'] in ids or (None, split_id(atom['text'])[0]) in keys


def unfolded(vault, names=None, kind=None, since=None):
    """台帳にあって、決定ログ・日記にまだ無い件（日付・時刻の順）。置き換えられた件も含む（除くかは呼び出し側）。"""
    names = names or vault_names.load(vault)
    atoms = read_atoms(vault, names, since=since, kind=kind)
    if not atoms:
        return []
    decision_keys = view_decision_keys(vault, names) if any(a['kind'] == 'decision' for a in atoms) else (set(), set())
    cache = {}

    def log_keys_of(day):
        if day not in cache:
            cache[day] = view_log_keys(vault, names, day)
        return cache[day]
    return [a for a in atoms if not in_view(a, decision_keys, log_keys_of)]


def exists(vault, names, kind, day, text):
    """同じ件がすでに台帳か決定ログ・日記にあるか（書く前の重複の確認）。"""
    ident = atom_id(day, kind, text)
    probe = {'date': str(day), 'kind': kind, 'text': split_id(text)[0], 'id': ident}
    if any(a['id'] == ident for a in read_atoms(vault, names)):
        return True
    return in_view(probe, view_decision_keys(vault, names) if kind == 'decision' else (set(), set()),
                   lambda d: view_log_keys(vault, names, d))


def line_id(kind, day, body):
    """決定ログ・日記の行（本文だけ。日記は「- 」より後、決定ログは日付より後）の ID。末尾に ^ID があればそれ。"""
    text, ident = split_id(body)
    return ident or atom_id(day, kind, text)


# --- 追いつき合流（セッション開始時に、前日までの件を裏で合流する） ---
MARKER_NAME = 'ledger-fold.json'


def marker_path(vault):
    return Path(vault) / '.agent' / MARKER_NAME


def read_marker(vault):
    """合流した日の印（{'last': 'YYYY-MM-DD', 'device': 名前}）。無い・壊れているときは空の辞書。"""
    try:
        data = json.loads(marker_path(vault).read_text(encoding='utf-8-sig'))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def write_marker(vault, today, device=None):
    """合流した日の印を書く。書けなくても例外にしない。書けたら True。"""
    try:
        path = marker_path(vault)
        path.parent.mkdir(parents=True, exist_ok=True)
        data = {'last': str(today), 'device': device or work_config.device()}
        path.write_text(json.dumps(data, ensure_ascii=False) + '\n', encoding='utf-8')
        return True
    except OSError:
        return False


def catchup_pending(vault, names=None, today=None):
    """今日より前の日付の、合流前の件（日付・時刻の順）。台帳モードでない・今日すでに合流済みなら空。"""
    today = today or vault_tools.today_jst()
    names = names or vault_names.load(vault)
    if not enabled(vault, names) or read_marker(vault).get('last') == str(today):
        return []
    return [a for a in unfolded(vault, names) if a['date'] < str(today)]


def should_catch_up(vault, names=None, today=None):
    """セッション開始時に、追いつき合流を始めるか。切られている・ローカルで読めない・前日までの合流前の件が無い・今日すでに合流済み、のどれかなら False。"""
    try:
        if not work_config.ledger_catchup() or not Path(vault).is_dir():
            return False
        return bool(catchup_pending(vault, names, today))
    except Exception:
        return False
