"""テーマ別ファイルの冒頭（任意の小さな YAML）から、種類（type）と関係（related）などを読む共通モジュール。標準ライブラリだけ（Python 3.9 互換）。読み取り専用。

```
---
type: project
status: active
aliases: [ワンメモリ, one-memory]
related:
  part_of: projects/other.md
  involves: [profile/people/someone.md]
  see_also:
    - research/note.md
---
```

- 読む形は、この部分集合だけ: 文字列（スカラー）・`[a, b]` の1行の一覧・`- 項目` の行の一覧・`related:` の下の1段の入れ子。
- 冒頭が「---」の行で始まり、あとに閉じる「---」の行がある（100行以内）ときだけ、冒頭の枠として扱う。枠の行は、本文（行・要約）には入れない。
- 書式が崩れていても例外は出さない（読めた分だけ。何も読めなければ無いものとして扱う）。
- 種類が無いファイルは、最上位のフォルダから推す（推した印を付ける）。設定ファイルの「記憶の種類（types）」の節で、種類を足せる。
"""
import re
from pathlib import Path

import vault_names

DEFAULT_TYPES = ('person', 'preference', 'project', 'topic', 'decision', 'event', 'source', 'private')
DEFAULT_RELATIONS = ('part_of', 'involves', 'about', 'decided_in', 'replaces', 'see_also')
FOLDER_TYPES = {'profile': 'person', 'work': 'project', 'projects': 'project', 'research': 'topic', 'private': 'private'}
FALLBACK_TYPE = 'topic'
# 要約カード（原本の横の「<原本の名前>.md」）を作る原本の拡張子。txt・json は入れない（md と同じく、そのまま読める）
ORIGINAL_EXTENSIONS = ('pdf', 'doc', 'docx', 'xls', 'xlsx', 'csv', 'ppt', 'pptx', 'key', 'numbers', 'pages',
                       'png', 'jpg', 'jpeg', 'gif', 'webp', 'heic', 'svg',
                       'mp3', 'm4a', 'wav', 'mp4', 'mov',
                       'gdoc', 'gsheet', 'gslides')
TYPES_HEADING = '記憶の種類'
MAX_BLOCK_LINES = 100

KEY = re.compile(r'^([A-Za-z_][\w-]*)\s*:\s*(.*?)\s*$')
SUBKEY = re.compile(r'^\s+([A-Za-z_][\w-]*)\s*:\s*(.*?)\s*$')
ITEM = re.compile(r'^\s*-\s+(.*?)\s*$')
FENCE = re.compile(r'^---\s*$')


def _unquote(value):
    value = (value or '').strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in '"\'':
        return value[1:-1].strip()
    return value


def _inline_list(value):
    """「[a, b]」を ['a', 'b'] に。引用符の中のカンマは区切りにしない。"""
    inner = value.strip()[1:-1]
    items, current, quote = [], [], ''
    for ch in inner:
        if quote:
            current.append(ch)
            if ch == quote:
                quote = ''
        elif ch in '"\'':
            quote = ch
            current.append(ch)
        elif ch == ',':
            items.append(''.join(current))
            current = []
        else:
            current.append(ch)
    items.append(''.join(current))
    return [item for item in (_unquote(i) for i in items) if item]


def _value(raw):
    """スカラーは文字列、「[...]」は一覧、空は None（あとに続く「- 項目」の行を待つ）。"""
    raw = raw.strip()
    if not raw:
        return None
    if raw.startswith('[') and raw.endswith(']'):
        return _inline_list(raw)
    return _unquote(raw)


def split_front_matter(text):
    """(枠の行の一覧 or None, 本文の文字列)。枠が無いときは (None, text)。枠があれば、本文はその次の行から。"""
    try:
        text = (text or '').lstrip('﻿').replace('\r\n', '\n')
        lines = text.split('\n')
        if not lines or not FENCE.match(lines[0]):
            return None, text
        for number in range(1, min(len(lines), MAX_BLOCK_LINES + 1)):
            if FENCE.match(lines[number]):
                return lines[1:number], '\n'.join(lines[number + 1:])
    except Exception:
        pass
    return None, text


def parse_block(block):
    """枠の行から {キー: 文字列 | 一覧 | {キー: 文字列 | 一覧}}。例外は出さない。"""
    data = {}
    try:
        top = sub = None
        for line in block or ():
            if not line.strip() or line.lstrip().startswith('#'):
                continue
            item = ITEM.match(line)
            if item and top is not None:
                value = _unquote(item.group(1))
                if not value:
                    continue
                target = data.get(top)
                if isinstance(target, dict) and sub is not None:
                    if not isinstance(target.get(sub), list):
                        target[sub] = [target[sub]] if isinstance(target.get(sub), str) and target[sub] else []
                    target[sub].append(value)
                elif not isinstance(target, dict):
                    if not isinstance(target, list):
                        data[top] = [target] if isinstance(target, str) and target else []
                    data[top].append(value)
                continue
            if line[:1] not in (' ', '\t'):
                match = KEY.match(line)
                if not match:
                    top = sub = None
                    continue
                top, sub = match.group(1).lower(), None
                value = _value(match.group(2))
                data[top] = {} if (top == 'related' and value is None) else value
                if value is None and top != 'related':
                    data[top] = []
                continue
            match = SUBKEY.match(line)
            if match and top is not None and isinstance(data.get(top), dict):
                sub = match.group(1).lower()
                value = _value(match.group(2))
                data[top][sub] = [] if value is None else value
    except Exception:
        return {}
    return data


def _strings(value):
    if isinstance(value, str):
        return [value] if value.strip() else []
    if isinstance(value, list):
        return [v.strip() for v in value if isinstance(v, str) and v.strip()]
    return []


def _clean_path(value):
    value = value.strip().replace('\\', '/')
    while value.startswith('./'):
        value = value[2:]
    return value


def infer_type(rel):
    """相対パスの最上位のフォルダから種類を推す。"""
    parts = (rel or '').replace('\\', '/').split('/')
    top = parts[0].lower() if len(parts) > 1 else ''
    return FOLDER_TYPES.get(top, FALLBACK_TYPE)


def card_original(name):
    """要約カードの名前「<原本の名前>.<拡張子>.md」から原本の名前。カードの名前でなければ None。"""
    name = (name or '').replace('\\', '/').rsplit('/', 1)[-1]
    if not name.lower().endswith('.md'):
        return None
    original = name[:-3]
    ext = original.rsplit('.', 1)[-1].lower() if '.' in original else ''
    if ext in ORIGINAL_EXTENSIONS and len(original) > len(ext) + 1:
        return original
    return None


def read_meta(text, rel, banned=None, path=None):
    """ファイルの本文から、索引に入れる情報 {'type', 'inferred', 'status', 'aliases', 'related', 'file', 'kind', 'present'}。例外は出さない。
    present は、冒頭の枠があるか。禁止語を含む値は入れない（banned は語の一覧）。未知の種類かどうかは、設定を読む側が決める。
    file・kind は要約カードの原本の名前と種別（枠の file・kind）。path（ファイルの実際の場所）を渡すと、種類が無い「<名前>.<拡張子>.md」で、隣に原本があれば source と推す。"""
    try:
        import vault_settings
        block, _ = split_front_matter(text)
        data = parse_block(block) if block is not None else {}

        def ok(value):
            return not (banned and vault_settings.find_words(value, banned))
        kind = next((v for v in _strings(data.get('type'))[:1] if ok(v)), '')
        if kind.lower() in DEFAULT_TYPES:
            kind = kind.lower()
        status = next((v for v in _strings(data.get('status'))[:1] if ok(v)), '')
        aliases = [a for a in _strings(data.get('aliases')) if ok(a)]
        related = {}
        raw = data.get('related')
        if isinstance(raw, dict):
            for name, value in raw.items():
                paths = [p for p in (_clean_path(v) for v in _strings(value)) if vault_names.is_safe_name(p) and ok(p)]
                if paths and ok(name):
                    related[name] = paths
        file_value = next((v for v in _strings(data.get('file'))[:1] if ok(v)), '')
        kind_value = next((v for v in _strings(data.get('kind'))[:1] if ok(v)), '')
        guess = ''
        original = card_original(rel)
        if not kind and original and path is not None:
            try:
                if (Path(str(path)).parent / original).is_file():
                    guess = 'source'
            except OSError:
                pass
        return {'type': kind or guess or infer_type(rel), 'inferred': not kind, 'status': status, 'aliases': aliases,
                'related': related, 'file': file_value, 'kind': kind_value, 'present': block is not None}
    except Exception:
        return {'type': infer_type(rel), 'inferred': True, 'status': '', 'aliases': [], 'related': {}, 'file': '', 'kind': '',
                'present': False}


def parse_types(text):
    """設定ファイルの本文から、足された種類 {名前: 説明}。見出し「## 記憶の種類…」の節の「- 名前: 説明」の行。「（例」で始まる行は使わない。"""
    found = {}
    inside = False
    for line in (text or '').splitlines():
        if line.startswith('## '):
            inside = line[3:].strip().startswith(TYPES_HEADING)
            continue
        if not inside:
            continue
        match = re.match(r'^\s*[-*]\s+(.+)$', line)
        if not match or match.group(1).strip().startswith(('（例', '(例')):
            continue
        pair = re.split(r'[:：]', match.group(1), maxsplit=1)
        name = pair[0].strip()
        if name and ' ' not in name:
            found[name] = pair[1].strip() if len(pair) > 1 else ''
    return found


def load_types(vault):
    """記憶フォルダの設定ファイルで足された種類 {名前: 説明}。無い・読めないときは空。"""
    try:
        path = vault_names.settings_file(vault) if vault else None
        if path is None:
            return {}
        return parse_types(path.read_bytes().decode('utf-8', 'replace').lstrip('﻿'))
    except Exception:
        return {}


def known_types(vault):
    return set(DEFAULT_TYPES) | set(load_types(vault))
