"""記憶フォルダの設定ファイル（settings.md。旧名の 設定.md も読める）の「機密の扱い」の節を読む共通モジュール。標準ライブラリだけ（Python 3.9 互換）。

節の見出しは「## 機密の扱い（confidentiality）」。1行に1項目、「- 項目名：値」の形（全角・半角どちらのコロンでもよい）。値は「,」「、」で区切る。
- 保存先の区分：会社のクラウド ／ このPC（会社が管理するクラウドに置くか、このPCの中だけか。会社のクラウドと書いたのに個人のクラウドにあると、点検が知らせる）
- 禁止語：記憶に書かない語（顧客名・プロジェクトコード・社外秘・Confidential など）。書こうとした行にあると、追記の道具が止める
- 記録しない作業フォルダ：日記の拾い直しが読まない会話の作業フォルダ（名前の一部でよい）
- 記録しない語：その語が出る会話は、日記の拾い直しで要約しない
- 文脈に入れないフォルダ：記憶フォルダの直下からのフォルダ名（例: private、profile/health）。そのフォルダの中のファイルは、索引・要約・地図・先回りの記憶・会話の始めの文脈に入れない（ファイルは記憶フォルダに残る。書く・読む道具の働きは変えない）。既定は空

値が「（例」で始まる行（雛形の例）・空の値は未設定として扱う（雛形のままなら何も起きない）。読み取り専用。
"""
import re
import unicodedata

import vault_names

HEADING = '機密の扱い'
COMPANY, PERSONAL = 'company', 'personal'
_SPLIT = re.compile(r'[,、，;；\n]')


def _split(value):
    return [w.strip() for w in _SPLIT.split(value or '') if w.strip()]


def _folder(value):
    """フォルダ名を比べる形（NFKC・小文字・「/」区切り・前後の「/」なし）。「.」「..」を含むもの・絶対パスは使わない（空にする）。"""
    value = unicodedata.normalize('NFKC', value or '').strip().replace('\\', '/')
    if value.startswith('/'):
        return ''
    value = value.strip('/').lower()
    parts = value.split('/')
    return '' if not value or any(p in ('', '.', '..') for p in parts) or re.match(r'^[a-z]:', value) else value


def is_context_excluded(rel, folders):
    """記憶フォルダからの相対パス rel が、「文脈に入れないフォルダ」のどれかの中（またはそのもの）か。folders は空なら常に偽。"""
    if not folders:
        return False
    path = unicodedata.normalize('NFKC', rel or '').replace('\\', '/').strip('/').lower()
    return any(path == f or path.startswith(f + '/') for f in folders)


def parse(text):
    """設定ファイルの本文から {'class': 'company'|'personal'|'', 'banned': [...], 'exclude_dirs': [...], 'exclude_words': [...], 'context_exclude': [...]}。"""
    result = {'class': '', 'banned': [], 'exclude_dirs': [], 'exclude_words': [], 'context_exclude': []}
    inside = False
    for line in (text or '').splitlines():
        if line.startswith('## '):
            inside = line[3:].strip().startswith(HEADING)
            continue
        if not inside:
            continue
        match = re.match(r'^\s*[-*]\s+([^:：]+)[:：]\s*(.*)$', line)
        if not match or match.group(2).strip().startswith(('（例', '(例')):   # 雛形の例の行だけ。値の途中の「（例外あり）」などは設定として読む
            continue
        key, value = match.group(1).strip(), match.group(2).strip()
        if not value:
            continue
        if key == '保存先の区分':
            company, local = '会社' in value, ('このPC' in value or '個人' in value)
            if company and not local:
                result['class'] = COMPANY
            elif local and not company:
                result['class'] = PERSONAL
        elif key == '禁止語':
            result['banned'] = _split(value)
        elif key == '記録しない作業フォルダ':
            result['exclude_dirs'] = _split(value)
        elif key == '記録しない語':
            result['exclude_words'] = _split(value)
        elif key == '文脈に入れないフォルダ':
            result['context_exclude'] = [f for f in (_folder(v) for v in _split(value)) if f]
    return result


def load(vault):
    """記憶フォルダの設定ファイルから読む。無い・読めないときは未設定の値。"""
    path = vault_names.settings_file(vault) if vault else None
    text = ''
    if path is not None:
        try:
            text = path.read_bytes().decode('utf-8', 'replace').lstrip('﻿')
        except OSError:
            pass
    return parse(text)


def _norm(text):
    """比べるための形: NFKC（全角英数・半角カナなどをそろえる）にして小文字にする。"""
    return unicodedata.normalize('NFKC', text or '').lower()


_ASCII_WORD = re.compile(r'[a-z0-9 .\-_]+')


def _pattern(word):
    """正規化した語 w の検索式。英数字だけの語は単語の切れ目で、それ以外は部分一致。"""
    w = _norm(word)
    if not w.strip():
        return None
    if _ASCII_WORD.fullmatch(w):
        return re.compile(r'(?<![a-z0-9])' + re.escape(w) + r'(?![a-z0-9])')
    return re.compile(re.escape(w))


def _hit(word, text):
    pattern = _pattern(word)
    return pattern is not None and pattern.search(_norm(text)) is not None


def find_words(text, words):
    """text に含まれる語（words のうち）を、words の順で返す。NFKC でそろえて比べる（全角の英数字も同じ語）。英数字だけの語は単語の切れ目で、大文字小文字は区別しない。"""
    return [w for w in words if w and _hit(w, text or '')]


def _clusters(text):
    """(元の位置, 文字のまとまり) を順に返す。まとまり = 基底の文字 + 続く結合文字（濁点・半濁点 U+3099/U+309A と半角の ﾞ ﾟ を含む）。"""
    start = 0
    for index in range(1, len(text) + 1):
        if index == len(text) or not (unicodedata.combining(text[index]) or text[index] in '\u3099\u309a\uff9e\uff9f'):
            yield start, text[start:index]
            start = index


def mask(text, words):
    """words の語を「■■」に置き換えた文字列。find_words と同じ基準（NFKC・大文字小文字・単語の切れ目）で見つけ、空の語は無視する。"""
    text = text or ''
    # NFKC は文字数が変わることがあるので、正規化後の位置から元の文字の位置へ戻す表を作る。
    # find_words は全体を NFKC にするので、結合文字（濁点など）は直前の文字とひとまとまりで正規化する
    normalized, origin = [], []
    for index, cluster in _clusters(text):
        piece = unicodedata.normalize('NFKC', cluster).lower()
        normalized.append(piece)
        origin.extend([(index, index + len(cluster))] * len(piece))
    flat = ''.join(normalized)
    spans = []
    for word in words:
        pattern = _pattern(word) if word else None
        if pattern is None:
            continue
        for found in pattern.finditer(flat):
            if found.end() > found.start():
                spans.append((origin[found.start()][0], origin[found.end() - 1][1]))
    if not spans:
        return mask_all(text, words) if find_words(text, words) else text
    spans.sort()
    merged = [list(spans[0])]
    for start, end in spans[1:]:
        if start <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], end)
        else:
            merged.append([start, end])
    out, last = [], 0
    for start, end in merged:
        out.append(text[last:start])
        out.append('■■')
        last = end
    out.append(text[last:])
    result = ''.join(out)
    if find_words(result, words):   # 念のため: まだ見つかるなら、見つかった語の全体を含むまとまりごと伏せる（残さない）
        return mask_all(result, words)
    return result


def banned_signature(banned):
    """禁止語の一覧の指紋（順は見ない）。作り物（索引・要約・地図）が、今の禁止語で作られたものかを見分ける。"""
    import hashlib
    return hashlib.sha1('\0'.join(sorted(banned or [])).encode('utf-8')).hexdigest()[:12]


SIGNATURE_LINE = re.compile(r'^<!-- 禁止語の指紋: ([0-9a-f]+) -->\n?')


def signature_line(banned):
    """要約（digest.md）・地図（map.md）の先頭に置く指紋の行。禁止語が無ければ空（印は要らない）。"""
    return '<!-- 禁止語の指紋: %s -->\n' % banned_signature(banned) if banned else ''


def split_signature(text):
    """(指紋 or None, 指紋の行を除いた本文)。"""
    found = SIGNATURE_LINE.match(text or '')
    return (found.group(1), text[found.end():]) if found else (None, text or '')


def derived_is_current(text, banned):
    """作り物（要約・地図）が、今の禁止語で作られたものか。禁止語が無ければ常に真。あるのに、指紋が無い・違うなら偽（作り直されるまで使わない）。"""
    if not banned:
        return True
    return split_signature(text)[0] == banned_signature(banned)


def mask_all(text, words):
    """安全網。mask で伏せきれなかったとき、語が残らなくなるまで、文字のまとまりごと「■■」にする。最後は全体を伏せる。"""
    result = text
    for _ in range(3):
        if not find_words(result, words):
            return result
        result = ''.join('■■' if find_words(c, words) else c for _, c in _clusters(result))
    return result if not find_words(result, words) else '■■'



def storage_warning(vault, settings=None, home=None):
    """設定の「保存先の区分」が会社が管理なのに、記憶フォルダが個人のクラウド（または会社か分からない Google ドライブ）の中にあるときの注意（平易な文）。問題が無ければ空。"""
    import storage_roots
    settings = settings if settings is not None else load(vault)
    if settings['class'] != COMPANY or not vault:
        return ''
    kind, label = storage_roots.classify_path(vault, home)
    if kind == storage_roots.PERSONAL:
        return ('設定では記憶フォルダは「会社のクラウド」のはずですが、いま「%s」の中にあります。'
                '会社の情報が個人のクラウドへ同期されるおそれがあります。会社の保存先（会社の OneDrive など）に移すか、設定の「保存先の区分」を見直してください。' % label)
    if kind == storage_roots.UNKNOWN:
        return ('設定では記憶フォルダは「会社のクラウド」のはずですが、いま「%s」の中にあります。'
                'ログインしているのが会社のアカウントか確かめてください（個人のアカウントなら、会社の保存先へ移してください）。' % label)
    return ''


CARD_LIMIT_KEY = '要約カードを作る原本の上限（MB）'
CARD_LIMIT_DEFAULT_MB = 20


def card_limit_mb(vault):
    """設定ファイルの「- 要約カードを作る原本の上限（MB）：20」から上限（MB）。どの節にあってもよい。無い・数でない・「（例」の行は既定の 20。"""
    path = vault_names.settings_file(vault) if vault else None
    try:
        text = path.read_bytes().decode('utf-8', 'replace').lstrip('\ufeff') if path is not None else ''
    except OSError:
        text = ''
    for line in text.splitlines():
        match = re.match(r'^\s*[-*]\s+' + re.escape(CARD_LIMIT_KEY) + r'\s*[:：]\s*(.*)$', line)
        if not match:
            continue
        value = unicodedata.normalize('NFKC', match.group(1)).strip()
        number = re.match(r'^(\d+(?:\.\d+)?)', value)
        if number and float(number.group(1)) > 0:
            return float(number.group(1))
    return float(CARD_LIMIT_DEFAULT_MB)
