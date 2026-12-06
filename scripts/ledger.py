"""端末ごとの追記台帳（ledger/）の、読み方と行の形をまとめた共通モジュール（読み取り専用。標準ライブラリだけ）。

同期フォルダに置いた記憶フォルダで、複数のPCが同じ決定ログ・日記へ同時に書くと、同期の競合コピーができる。
そこで、昼間の書き込みは端末ごとの自分のファイルへの追記だけにして、共有のファイルには触らない。夜に1台だけが、決定ログと日記へ合流する（ledger_fold.py）。

- 台帳モード: 記憶フォルダに台帳フォルダ（既定 ledger/。設定の「台帳フォルダ」で変えられる）がある、そのときだけ。無ければ今までどおり。
- 台帳のファイル: ledger/YYYY-MM/<端末名>.md。1行が1件で、追記だけ。既存の行は直さない・消さない。
    - YYYY-MM-DD HH:MM decision [分野] 内容（出どころ） ^abc123
    - YYYY-MM-DD HH:MM log HH:MM〜HH:MM（分類）話題 — … ^def456
  先頭の日付は、その件の日付（決定の日付・日記の日付）。HH:MM は書いた時刻（ローカル時刻）。
  ^ID は、（日付・種類・本文）から作る6桁の16進数（Obsidian のブロック参照と同じ形）。同じ内容は、どの端末で書いても同じ ID になる。
  本文の中の「（置換: ^abc123）」は、その件が前の件を置き換えるという印（前の行は消さず、読むときに除く）。
- 決定ログへ合流した行は「- YYYY-MM-DD [分野] 内容 ^ID」、日記のログ節へ合流した行は「- 本文 ^ID」。
- 「合流前の件」= 台帳にあって、決定ログ（と月別ファイル）・その日の日記のログ節にまだ無い件。ID か、日付と本文の同じ行があれば合流済みとみなす。
"""
import hashlib
import re
from pathlib import Path

import vault_names
import vault_settings
import vault_tools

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
    # 行が名乗る ^ID は信じない。ID は（日付・種類・本文）から計算し直す（正しく書かれた行は、名乗る ID と同じ）。
    # 名乗る ID が計算と違う行は、claimed に残して、合流のときに知らせる
    computed = atom_id(day, kind, text)
    return {'date': day, 'time': '%s:%s' % (hour, minute), 'kind': kind, 'text': text,
            'id': computed, 'claimed': claimed, 'replaces': replaced_ids(text)}


def view_line(atom):
    """決定ログ・日記のログ節へ合流するときの行。"""
    if atom['kind'] == 'decision':
        return '- %s %s ^%s' % (atom['date'], atom['text'], atom['id'])
    return '- %s ^%s' % (atom['text'], atom['id'])


def files(vault, names=None):
    """台帳の .md の一覧（README.md・隠しファイルを除く。順は名前順）。"""
    folder = Path(vault) / ledger_name(names, vault)
    if vault_names.safe_inside(vault, ledger_name(names, vault)) is None:   # 記憶フォルダの外を指すリンクは読まない
        return []
    try:
        found = sorted(p for p in folder.rglob('*.md') if p.is_file() and p.name.lower() != 'readme.md')
    except OSError:
        return []
    return [p for p in found if not any(part.startswith('.') for part in p.relative_to(folder).parts)
            and vault_names.safe_inside(vault, p.relative_to(vault)) is not None]


def read_atoms(vault, names=None, since=None, kind=None):
    """台帳の全ファイルの件（{date, time, kind, text, id, replaces, file, device}）。ID が同じものは先に書かれた1件にして、日付・時刻の順。
    since（'YYYY-MM-DD'）以降の日付だけ、kind はその種類だけに絞れる。読めないファイルは飛ばす（例外は出さない）。"""
    names = names or vault_names.load(vault)
    vault = Path(vault)
    seen, atoms = set(), []   # seen: (ID, 日付, 種類, 本文)。同じ ID でも本文が違う件（衝突）は、落とさず別の件として残す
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
        signature = (atom['id'], atom['date'], atom['kind'], atom['text'])
        if signature in seen:
            continue
        seen.add(signature)
        if (since and atom['date'] < since) or (kind and atom['kind'] != kind):
            continue
        result.append(atom)
    return result


def collisions(atoms):
    """同じ ID なのに、日付・種類・本文のどれかが違う件のグループ（24ビットの ID の偶然の衝突、または名乗り）。{ID: [件…]} のうち2件以上のもの。"""
    groups = {}
    for atom in atoms:
        groups.setdefault(atom['id'], []).append(atom)
    return dict((ident, found) for ident, found in groups.items() if len(found) > 1)


def mismatched_claims(atoms):
    """行が名乗った ^ID が、計算した ID と違う件（手で直された・作り物の可能性）。"""
    return [a for a in atoms if a.get('claimed') and a['claimed'] != a['id']]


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
    found = [main] if main.is_file() and vault_names.safe_inside(vault, names['decisions']) is not None else []
    monthly = vault / Path(names['decisions']).with_suffix('')
    try:
        found.extend(sorted(p for p in monthly.glob('*.md') if p.is_file() and vault_names.safe_inside(vault, p.relative_to(vault)) is not None))
    except OSError:
        pass
    return found


def _read_lines(path):
    try:
        return vault_tools.read_doc(path)[0].split('\n')
    except OSError:
        return []


def _keys(lines, dated):
    """行の集まりから (合流済みの (ID, 本文) の集まり, 日付と本文の鍵の集まり)。dated=True は決定ログの形（日付つきの行だけ）。
    ID だけでは合流済みとみなさない（同じ ID の別の行や、作り物の ^ID で、別の件の合流が止まらないように）。"""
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
            ids.add((ident, text))
        keys.add((day, text))
    return ids, keys


def view_decision_keys(vault, names):
    lines = []
    for path in decision_files(vault, names):
        lines.extend(_read_lines(path))
    return _keys(lines, True)


def view_log_keys(vault, names, day):
    path = Path(vault) / names['diary'] / (str(day) + '.md')
    if not path.is_file() or vault_names.safe_inside(vault, names['diary'], str(day) + '.md') is None:
        return set(), set()
    return _keys(vault_tools.log_lines('\n'.join(_read_lines(path))), False)


def in_view(atom, decision_keys, log_keys_of, mask=None):
    """件が決定ログ・日記へ合流済みか（ID と本文が同じ行、または日付と本文が同じ行があるか）。log_keys_of(日付) は、その日の日記の (ID と本文の集まり, 鍵の集まり)。
    mask は、合流のときに禁止語を「■■」に置き換えているので、その形でも比べるための関数（無ければ、そのままだけ）。"""
    if atom['kind'] == 'decision':
        ids, keys = decision_keys
    else:
        ids, keys = log_keys_of(atom['date'])
    texts = [split_id(atom['text'])[0]]
    if mask is not None:
        masked = normalize(mask(texts[0]))
        if masked not in texts:
            texts.append(masked)
    day = atom['date'] if atom['kind'] == 'decision' else None
    return any((atom['id'], text) in ids or (day, text) in keys for text in texts)


def unfolded(vault, names=None, kind=None, since=None):
    """台帳にあって、決定ログ・日記にまだ無い件（日付・時刻の順）。置き換えられた件も含む（除くかは呼び出し側）。"""
    names = names or vault_names.load(vault)
    atoms = read_atoms(vault, names, since=since, kind=kind)
    if not atoms:
        return []
    decision_keys = view_decision_keys(vault, names) if any(a['kind'] == 'decision' for a in atoms) else (set(), set())
    cache = {}
    banned = vault_settings.load(vault)['banned']
    mask = (lambda text: vault_settings.mask(text, banned)) if banned else None

    def log_keys_of(day):
        if day not in cache:
            cache[day] = view_log_keys(vault, names, day)
        return cache[day]
    return [a for a in atoms if not in_view(a, decision_keys, log_keys_of, mask)]


def exists(vault, names, kind, day, text):
    """同じ件がすでに台帳か決定ログ・日記にあるか（書く前の重複の確認）。"""
    ident = atom_id(day, kind, text)
    probe = {'date': str(day), 'kind': kind, 'text': split_id(text)[0], 'id': ident}
    if any(a['id'] == ident and a['kind'] == kind and a['date'] == str(day) and a['text'] == probe['text'] for a in read_atoms(vault, names)):
        return True
    return in_view(probe, view_decision_keys(vault, names) if kind == 'decision' else (set(), set()),
                   lambda d: view_log_keys(vault, names, d))


def line_id(kind, day, body):
    """決定ログ・日記の行（本文だけ。日記は「- 」より後、決定ログは日付より後）の ID。末尾に ^ID があればそれ。"""
    text, ident = split_id(body)
    return ident or atom_id(day, kind, text)
