"""記憶フォルダの設定ファイル（settings.md。旧名の 設定.md も読める）の「機密の扱い」の節を読む共通モジュール。標準ライブラリだけ（Python 3.9 互換）。

節の見出しは「## 機密の扱い（confidentiality）」。1行に1項目、「- 項目名：値」の形（全角・半角どちらのコロンでもよい）。値は「,」「、」で区切る。
- 保存先の区分：会社のクラウド ／ このPC（会社が管理するクラウドに置くか、このPCの中だけか。会社のクラウドと書いたのに個人のクラウドにあると、点検が知らせる）
- 禁止語：記憶に書かない語（顧客名・プロジェクトコード・社外秘・Confidential など）。書こうとした行にあると、追記の道具が止める
- 記録しない作業フォルダ：日記の拾い直しが読まない会話の作業フォルダ（名前の一部でよい）
- 記録しない語：その語が出る会話は、日記の拾い直しで要約しない

「（例」を含む行・空の値は未設定として扱う（雛形のままなら何も起きない）。読み取り専用。
"""
import re

import vault_names

HEADING = '機密の扱い'
COMPANY, PERSONAL = 'company', 'personal'
_SPLIT = re.compile(r'[,、，;；\n]')


def _split(value):
    return [w.strip() for w in _SPLIT.split(value or '') if w.strip()]


def parse(text):
    """設定ファイルの本文から {'class': 'company'|'personal'|'', 'banned': [...], 'exclude_dirs': [...], 'exclude_words': [...]}。"""
    result = {'class': '', 'banned': [], 'exclude_dirs': [], 'exclude_words': []}
    inside = False
    for line in (text or '').splitlines():
        if line.startswith('## '):
            inside = line[3:].strip().startswith(HEADING)
            continue
        if not inside:
            continue
        match = re.match(r'^\s*[-*]\s+([^:：]+)[:：]\s*(.*)$', line)
        if not match or '（例' in match.group(2) or '(例' in match.group(2):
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


LEDGER_HEADING = '台帳'
CLOUD, LOCAL = 'cloud', 'pc'


def parse_fold_place(text):
    """設定の本文の「## 台帳（ledger）」の「- 合流する場所：クラウド／このPC」を読む。'cloud'（クラウドで合流。PC は飛ばす）か 'pc'（未設定も同じ）。"""
    inside = False
    for line in (text or '').splitlines():
        if line.startswith('## '):
            inside = line[3:].strip().startswith(LEDGER_HEADING)
            continue
        if not inside:
            continue
        match = re.match(r'^\s*[-*]\s+([^:：]+)[:：]\s*(.*)$', line)
        if not match or match.group(1).strip() != '合流する場所':
            continue
        value = match.group(2).strip()
        if '（例' in value or '(例' in value:
            continue
        if 'クラウド' in value and 'このPC' not in value:
            return CLOUD
    return LOCAL


def fold_place(vault):
    """記憶フォルダの設定ファイルから合流する場所を読む。無い・読めないときは 'pc'。"""
    path = vault_names.settings_file(vault) if vault else None
    if path is None:
        return LOCAL
    try:
        return parse_fold_place(path.read_bytes().decode('utf-8', 'replace').lstrip('\ufeff'))
    except OSError:
        return LOCAL


def _hit(word, text):
    low, w = text.lower(), word.lower()
    if re.fullmatch(r'[a-z0-9 .\-_]+', w):
        return re.search(r'(?<![a-z0-9])' + re.escape(w) + r'(?![a-z0-9])', low) is not None
    return w in low


def find_words(text, words):
    """text に含まれる語（words のうち）を、words の順で返す。英数字だけの語は単語の切れ目で、大文字小文字は区別しない。"""
    return [w for w in words if w and _hit(w, text or '')]


def mask(text, words):
    """words の語を「■■」に置き換えた文字列（大文字小文字は区別しない）。"""
    for word in sorted(words, key=len, reverse=True):
        text = re.sub(re.escape(word), '■■', text, flags=re.I)
    return text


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
