"""利用者ごとの設定（記憶フォルダの場所・入口）を読む共通モジュール。

設定の優先順位: 環境変数 > 設定ファイル（JSON）> 既定値。
- 設定ファイル: 環境変数 WORK_AGENT_CONFIG のパス。無ければ ~/.work-agent/config.json（あれば）。
- 記憶フォルダ: 環境変数 WORK_AGENT_VAULT、または設定ファイルの "vault"。どちらも無いときは既定の場所を決めずに
  VaultNotConfigured で止まる（初回設定: python -X utf8 scripts/setup.py、または setup 手順書）。
- 記憶フォルダがクラウドドライブにあり、コネクタ経由でしか読み書きできないときは、設定に "vault_access": "connector" と
  "vault_hint"（場所の説明。例: "Google Drive の AgentMemory/"）を書く（scripts/setup.py --connector で書ける）。
  このときスクリプトはローカルのフォルダを持たないので vault_path() は VaultNotConfigured になる。
- 雛形は examples/config.example.json。書いた項目だけが既定値を上書きする。
- 実行環境（host）: 環境変数 WORK_AGENT_HOST、または設定の "host"（"claude-code"・"antigravity"・"codex"・"cursor" のどれか。既定は claude-code）。
  会話の記録・導入済みプラグインの場所は scripts/work_host.py がこの値で切り替える。
- 端末の名前（台帳の書き先のファイル名。記憶フォルダに ledger/ があるときだけ使う）: 環境変数 WORK_AGENT_DEVICE、または設定の "device"。
  どちらも無いときは、このPCのホスト名を小文字の英数字とハイフンだけ・24文字までにしたもの（取れなければ "device"）。
- 台帳の追いつき合流（セッション開始時に、前日までの台帳を裏で合流する。既定は入）: 環境変数 WORK_AGENT_LEDGER_CATCHUP=0、または設定の "ledger_catchup": false で切る。
- 記憶フォルダの中の裏方のファイルは、隠しフォルダ .agent/ に集める（ロック・boot.md）。
"""
import json
import os
import re
import socket
import sys
from pathlib import Path

HOSTS = ('claude-code', 'antigravity', 'codex', 'cursor')
DEFAULT_HOST = 'claude-code'


def config_path():
    env = os.environ.get('WORK_AGENT_CONFIG')
    return Path(env).expanduser() if env else Path.home() / '.work-agent' / 'config.json'


def load():
    """設定ファイルを辞書で返す。無い・壊れているときは空（既定値で動く）。"""
    path = config_path()
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding='utf-8-sig'))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


SETUP_HINT = ('記憶フォルダの場所がまだ決まっていません。初回設定を行ってください: '
              'python -X utf8 scripts/setup.py（または setup 手順書）。'
              '環境変数 WORK_AGENT_VAULT か、設定ファイルの "vault" でも指定できます。')


CONNECTOR_HINT = ('記憶フォルダはコネクタ経由で読み書きする設定です（設定の vault_access）。このスクリプトはローカルのフォルダが要ります。'
                  '手順書（memory-index・dreaming など）の側で扱ってください。')


class VaultNotConfigured(RuntimeError):
    """記憶フォルダの場所が環境変数にも設定ファイルにも無いとき。"""

    def __init__(self, message=SETUP_HINT):
        super().__init__(message)


def friendly_errors():
    """コマンドの入口で呼ぶ。記憶フォルダが未設定のときは、トレースバックなしで案内だけを出して止まる。"""
    previous = sys.excepthook

    def hook(kind, value, trace):
        if isinstance(value, VaultNotConfigured):
            sys.stderr.write(str(value) + '\n')
            raise SystemExit(2)
        previous(kind, value, trace)
    sys.excepthook = hook


def vault_path(home=None):
    """記憶フォルダ。環境変数 > 設定ファイルの "vault"。無ければ VaultNotConfigured（既定の場所は持たない）。"""
    env = os.environ.get('WORK_AGENT_VAULT')
    if env and env.strip():
        return Path(env).expanduser()
    configured = load().get('vault')
    if isinstance(configured, str) and configured.strip():
        return Path(configured).expanduser()
    if vault_access() == 'connector':
        raise VaultNotConfigured(CONNECTOR_HINT)
    raise VaultNotConfigured()


def vault_access():
    """記憶フォルダの読み書きの方法。"connector"（コネクタ経由）か "local"（ローカルのフォルダ。既定）。"""
    value = load().get('vault_access')
    return 'connector' if isinstance(value, str) and value.strip().lower() == 'connector' else 'local'


def vault_hint():
    """コネクタ経由の記憶フォルダの場所の説明（無ければ空文字）。"""
    value = load().get('vault_hint')
    return value.strip() if isinstance(value, str) else ''


def host():
    """実行環境（入口）の名前（claude-code / antigravity / codex / cursor）。環境変数 WORK_AGENT_HOST > 設定の host > 既定。"""
    value = os.environ.get('WORK_AGENT_HOST') or load().get('host') or DEFAULT_HOST
    value = str(value).strip().lower().replace('_', '-').replace(' ', '-')
    if value not in HOSTS:
        raise ValueError('host には %s のどれかを指定してください（指定値: %s）' % (' / '.join(HOSTS), value))
    return value


DEVICE_MAX = 24
DEVICE_FALLBACK = 'device'


def sanitize_device(name):
    """端末名を、ファイル名に使える形（小文字の英数字とハイフンだけ・24文字まで）にする。空になるときは空文字。"""
    text = re.sub(r'[^a-z0-9]+', '-', str(name or '').strip().lower()).strip('-')
    return text[:DEVICE_MAX].strip('-')


def device():
    """この端末の名前。環境変数 WORK_AGENT_DEVICE > 設定の device > ホスト名。どれも使えなければ "device"。"""
    candidates = [os.environ.get('WORK_AGENT_DEVICE'), load().get('device')]
    try:
        candidates.append(socket.gethostname().split('.')[0])
    except OSError:
        pass
    for value in candidates:
        if isinstance(value, str) and sanitize_device(value):
            return sanitize_device(value)
    return DEVICE_FALLBACK


def ledger_catchup():
    """台帳の追いつき合流を行うか。環境変数 WORK_AGENT_LEDGER_CATCHUP=0 または設定の ledger_catchup が false なら False（既定は True）。"""
    env = os.environ.get('WORK_AGENT_LEDGER_CATCHUP')
    if env is not None and env.strip():
        return env.strip().lower() not in ('0', 'false', 'off', 'no')
    return load().get('ledger_catchup') is not False
