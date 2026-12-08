"""記憶フォルダの点検・追記の道具（vault_check・decisions_rollover・memory_append）が共有する小さな部品。

- 記憶フォルダの場所は work_config から読む（--vault で上書きできる）。ローカルのフォルダでなければ理由を返す。
- 「今日」と時刻は、利用者のローカル時刻（OS のタイムゾーン）。
- 読み書きは UTF-8。改行（LF / CRLF）と先頭の BOM は、書き戻すときに元のまま残す。
- 書き込みは同じフォルダの一時ファイルへ書いてから置き換える。書いたあとは、呼び出し側が読み戻して確かめる。
- 既存の文を消す処理は持たない。標準ライブラリだけ（Python 3.9 互換）。
"""
import json
import os
import re
import sys
import tempfile
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import vault_format
import vault_names
import work_config
from file_lock import file_lock

DATED = re.compile(r'^- (\d{4}-\d{2}-\d{2})')
DATED_WITH_FIELD = re.compile(r'^- \d{4}-\d{2}-\d{2}\s*\[[^\]\n]+\]')
LOG_HEADING = re.compile(r'^##\s*ログ\s*$')
LOG_LINE = re.compile(r'^\s*[-*]\s+(\d{1,2}):(\d{2})\b')
OPEN_SUFFIX = re.compile(r'(?:—|-)\s*未解決\s*$')
KINDS = ('矛盾', '確認', '提案')


def now_local():
    """利用者のローカル時刻（タイムゾーン付き）。"""
    return datetime.now().astimezone()


def today_local():
    return now_local().date()


# 旧名。外側のプラグイン（personal-work-agent など）が呼んでいても壊れないよう残す。中身はローカル時刻。
now_jst = now_local
today_jst = today_local


def parse_date(text):
    return date.fromisoformat(text)


def resolve_vault(arg=None):
    """(記憶フォルダの Path, None)。使えないときは (None, 理由)。"""
    try:
        root = Path(arg).expanduser() if arg else work_config.vault_path()
    except work_config.VaultNotConfigured as error:
        return None, str(error)
    except (OSError, ValueError) as error:
        return None, '記憶フォルダを決められません: %s' % error
    try:
        if not root.is_dir():
            return None, '記憶フォルダがローカルのフォルダではありません: %s' % root
    except OSError as error:
        return None, '記憶フォルダを読めません: %s' % error
    return root, None


def read_doc(path, strict=False):
    """(本文, 改行, BOM の有無)。本文の改行は \\n にそろえる。strict=True は UTF-8 で読めないとき ValueError。"""
    raw = Path(path).read_bytes()
    bom = raw.startswith(b'\xef\xbb\xbf')
    if bom:
        raw = raw[3:]
    try:
        text = raw.decode('utf-8')
    except UnicodeDecodeError:
        if strict:
            raise ValueError('UTF-8 で読めないファイルです（書き換えません）: %s' % path)
        text = raw.decode('utf-8', 'replace')
    newline = '\r\n' if '\r\n' in text else '\n'
    return text.replace('\r\n', '\n'), newline, bom


def write_doc(path, text, newline='\n', bom=False):
    """一時ファイル経由で書き、置き換えたあとにバイト列を読み戻して確かめる。"""
    path = Path(path)
    if os.path.islink(str(path)):   # 切れたリンク・フォルダの外を指すリンクには書かない
        try:
            real, folder = path.resolve(), path.parent.resolve()
            inside = path.exists() and (real == folder or folder in real.parents)
        except (OSError, RuntimeError, ValueError):
            inside = False
        if not inside:
            raise ValueError('書き先がフォルダの外・存在しない場所を指すシンボリックリンクです（書きません）: %s' % path)
    path.parent.mkdir(parents=True, exist_ok=True)
    data = (b'\xef\xbb\xbf' if bom else b'') + text.replace('\n', newline).encode('utf-8')
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=str(path.parent), delete=False) as handle:
            temporary = Path(handle.name)
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(str(temporary), str(path))
        temporary = None
    finally:
        if temporary is not None and temporary.exists():
            temporary.unlink()
    if path.read_bytes() != data:
        raise ValueError('書いたあとの読み戻しが一致しません: %s' % path)


def locked(vault):
    """記憶フォルダへ書く処理を1つずつにするロック。取れなければ ValueError。
    記憶フォルダの形式がこのプラグインより新しいときは、書かずに止める（vault_format.FormatTooNew。ValueError でもある）。"""
    vault_format.ensure_writable(vault)
    lock = vault_names.agent_path(vault, 'memory_write.lock')
    if lock is None:   # .agent/ がリンクなど、記憶フォルダの外へ出るときは、ロックを作らない（書き込みも止める）
        raise ValueError('.agent/ が記憶フォルダの外を指している（シンボリックリンク）ため、書き込みを止めました')
    return file_lock(lock,
                     busy_message='ほかの処理が記憶フォルダへ書き込み中です。少し待ってからもう一度実行してください')


def log_section_range(lines):
    """日記の行のリストから、「ログ」節の (見出しの行番号, 節の終わりの次の行番号)。節が無ければ None。"""
    start = None
    for number, line in enumerate(lines):
        if start is None:
            if LOG_HEADING.match(line.strip()):
                start = number
        elif line.startswith('## '):
            return start, number
    if start is None:
        return None
    return start, len(lines)


def log_lines(text):
    """日記の本文から、「ログ」節の行のリスト（見出しは含めない）。"""
    lines = text.split('\n')
    found = log_section_range(lines)
    if found is None:
        return []
    return lines[found[0] + 1:found[1]]


def emit(report):
    sys.stdout.write(json.dumps(report, ensure_ascii=False, indent=2) + '\n')


def fail(reason, **extra):
    report = {'ok': False, 'reason': reason}
    report.update(extra)
    return report
