"""記憶フォルダの形式（フォーマット）の版を、1か所で決める。標準ライブラリだけ（Python 3.9 互換）。

- 形式 1 ＝ 今の記憶フォルダの形（0.17.0 では「宣言するだけ」で、形は変えない）。
- 印のファイル: <記憶フォルダ>/.agent/format.json  {"format": 1, "written_by": "<プラグイン名> <版>"}
  印が無い記憶フォルダは「古い（legacy）」。形式 1 として扱い、移行の道具（migrate.py）が印を足す。
- 状態 status(): current（今の版と同じ）/ older（古い。移行が要る）/ legacy（印が無い）/ newer（このプラグインより新しい）/ unreadable（印が読めない）。
- 新しい形式の記憶フォルダには書かない（読むだけ）。ensure_writable() が、書く前に止める（vault_tools.locked から呼ばれる）。

形式を変える（ファイルの置き場・名前・書式を変える）ときは FORMAT を上げ、scripts/migrate.py に移行の段を足す（docs/migrations.md）。
"""
import json
from pathlib import Path

import plugin_identity
import vault_names
import work_config

FORMAT = 1
MARKER = 'format.json'

CURRENT, OLDER, LEGACY, NEWER, UNREADABLE = 'current', 'older', 'legacy', 'newer', 'unreadable'


class FormatTooNew(work_config.FriendlyError, ValueError):
    """記憶フォルダの形式が、このプラグインの知る版より新しいとき。ValueError でもあるので、書き込みの道具の既存の失敗の報告にそのまま載る。"""


def plugin_version():
    value = plugin_identity.manifest().get('version')
    return value if isinstance(value, str) and value.strip() else 'unknown'


def plugin_name():
    return plugin_identity.name()


def marker_path(vault):
    """印のファイルの場所。.agent/ がリンクなど、使ってよくないときは None。"""
    return vault_names.agent_path(vault, MARKER)


def _read(vault):
    """(状態, 版)。状態は 'missing' / 'ok' / 'bad'。版は ok のときだけ int。"""
    path = marker_path(vault)
    if path is None:
        return 'bad', None
    try:
        if not path.is_file():
            return 'missing', None
        data = json.loads(path.read_bytes().decode('utf-8-sig'))
    except (OSError, ValueError):
        return 'bad', None
    number = data.get('format') if isinstance(data, dict) else None
    if isinstance(number, bool) or not isinstance(number, int) or number < 1:
        return 'bad', None
    return 'ok', number


def read_format(vault):
    """印の版（整数）。印が無い（古い記憶フォルダ）・読めないときは None。"""
    return _read(vault)[1]


def status(vault):
    state, number = _read(vault)
    if state == 'missing':
        return LEGACY
    if state == 'bad':
        return UNREADABLE
    if number > FORMAT:
        return NEWER
    return CURRENT if number == FORMAT else OLDER


def ensure_writable(vault):
    """記憶フォルダの形式がこのプラグインより新しいときは、FormatTooNew で止める。それ以外（印なし・読めない印を含む）は何もしない。"""
    state, number = _read(vault)
    if state == 'ok' and number > FORMAT:
        raise FormatTooNew('この記憶フォルダは、このプラグインより新しい形式（形式 %d。このプラグインは形式 %d まで）で作られています。'
                           '壊さないように、書かずに読むだけにしています。プラグインを更新してください。' % (number, FORMAT))


def write_marker(vault, number=None):
    """印を書く（版は既定で FORMAT）。書いた Path を返す。書けないときは ValueError・OSError。"""
    import vault_tools   # vault_tools が vault_format を使うので、ここで読み込む
    path = marker_path(vault)
    if path is None:
        raise ValueError('.agent/ が記憶フォルダの外を指している（シンボリックリンク）ため、形式の印を書けません')
    number = FORMAT if number is None else number
    text = json.dumps({'format': number, 'written_by': '%s %s' % (plugin_identity.name(), plugin_version())}, ensure_ascii=False, indent=2) + '\n'
    vault_tools.write_doc(path, text)
    return Path(path)


def describe(state):
    """状態の短い日本語（doctor・案内用）。"""
    return {CURRENT: '最新の形式です', OLDER: '古い形式です（移行できます）', LEGACY: '形式の印がありません（古い記憶フォルダ。移行で印を足します）',
            NEWER: 'このプラグインより新しい形式です（読むだけ。プラグインを更新してください）', UNREADABLE: '形式の印を読めません'}.get(state, state)
