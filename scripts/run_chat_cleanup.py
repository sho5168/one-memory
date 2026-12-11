"""古い定期実行の会話の片づけ（Codex）: このプラグインの定期実行で始まった古い会話を一覧し、`--apply` でアーカイブする。

    python -X utf8 scripts/run_chat_cleanup.py --vault <記憶フォルダ>            # 一覧だけ（読み取り専用）
    python -X utf8 scripts/run_chat_cleanup.py --vault <記憶フォルダ> --apply    # アーカイブする

- Codex の公式の `codex app-server`（標準入出力の JSON-RPC）に、`thread/list` で会話を尋ね、`thread/archive` でアーカイブする。画面操作はしない。削除（`codex delete`・`thread/delete`）はしない（アーカイブは戻せる: `codex unarchive <ID>`）。
- 対象: 最初の依頼（preview）が、このプラグインの定期実行の依頼文（scripts/upkeep_rules.py の SCHEDULES の、いまの依頼文と旧い依頼文、REMOVED_SCHEDULES の依頼文）で始まる会話のうち、最後の更新が「残す日数」（既定2日）より古く、動作中でないもの。
  Codex は、実行の会話の中で利用者が返信したかどうかを教えない。返信した会話も対象になりうるので、戻せることを前提にしている。
- 設定ファイルの「古い定期実行の会話のアーカイブ：しない」なら何もしない（skipped）。「残す日数」は設定から読む（`--keep-days` を明示したときだけ上書き）。
- 失敗（codex が無い・app-server が応えない など）は ok=false と reason を出して、終了コード 0 で終わる（記憶整理を止めない）。終了コード 2 は引数の誤りだけ。
- JSON を標準出力に出す: ok・host・applied・keep_days・matched（id・preview・updated_at）・archived・errors・reason（任意）・skipped（任意）。
- 標準ライブラリだけ（Python 3.9 互換）。
"""
import argparse
import json
import queue
import re
import shutil
import subprocess
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

import plugin_identity
import upkeep_rules
import vault_names
import work_config

PWA = upkeep_rules.PWA
ONE = upkeep_rules.ONE
DEFAULT_KEEP_DAYS = 2
PAGE_LIMIT = 100
MAX_PAGES = 20
MAX_ARCHIVE = 50
REQUEST_TIMEOUT = 20.0
TOTAL_TIMEOUT = 120.0
SOURCE_KINDS = ['cli', 'vscode', 'exec', 'appServer']
IDLE_TYPES = ('notLoaded', 'idle')
SETTING_LABEL = '古い定期実行の会話のアーカイブ'
DAYS_LABEL = '残す日数'
PREVIEW_CHARS = 60


class CleanupError(Exception):
    pass


def default_plugin():
    name = plugin_identity.name()
    return ONE if name == ONE or name in plugin_identity.LEGACY.get(ONE, ()) else PWA


def request_texts(plugin):
    """このプラグインの定期実行の依頼文（いまのもの・旧いもの・外したもの）。"""
    texts = []
    for item in upkeep_rules.for_plugin(upkeep_rules.SCHEDULES, plugin):
        texts.append(item.get('request'))
        texts.extend(o.get('value') for o in item.get('old', []) if o.get('kind') == 'request')
    for item in upkeep_rules.for_plugin(upkeep_rules.REMOVED_SCHEDULES, plugin):
        texts.extend(item.get('request_equals', ()))
    return [t.strip() for t in texts if isinstance(t, str) and t.strip()]


def read_vault_settings(vault):
    """(アーカイブするか, 残す日数 または None)。設定ファイルが無い・読めないときは既定。"""
    enabled, days = True, None
    path = vault_names.settings_file(vault) if vault else None
    if path is None:
        return enabled, days
    try:
        text = path.read_text(encoding='utf-8-sig')
    except (OSError, ValueError):
        return enabled, days
    for line in text.splitlines():
        found = re.match(r'^\s*[-*]\s*(%s|%s)\s*[：:]\s*(.*)$' % (re.escape(SETTING_LABEL), re.escape(DAYS_LABEL)), line)
        if not found:
            continue
        value = found.group(2).strip()
        if found.group(1) == SETTING_LABEL:
            if value.startswith('しない') or value.lower().startswith(('no', 'off', 'false')):
                enabled = False
        else:
            digits = re.match(r'(\d+)', value)
            if digits:
                days = int(digits.group(1))
    return enabled, days


def find_command(codex, codex_cmd):
    if codex_cmd:
        return [str(c) for c in codex_cmd]
    found = shutil.which(codex or 'codex')
    if not found:
        raise CleanupError('codex が見つからない（Codex を使っていない環境では片づけない）')
    return [found, 'app-server']


class Client:
    """codex app-server と、改行区切りの JSON-RPC で話す。"""

    def __init__(self, command, request_timeout=REQUEST_TIMEOUT, total_timeout=TOTAL_TIMEOUT):
        self.request_timeout = request_timeout
        self.deadline = time.monotonic() + total_timeout
        self.next_id = 0
        self.lines = queue.Queue()
        try:
            self.proc = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        except (OSError, ValueError) as error:
            raise CleanupError('codex app-server を起動できない: %s' % type(error).__name__)
        threading.Thread(target=self._pump, daemon=True).start()

    def _pump(self):
        try:
            for raw in self.proc.stdout:
                self.lines.put(raw)
        except (OSError, ValueError):
            pass
        self.lines.put(None)

    def _send(self, message):
        try:
            self.proc.stdin.write((json.dumps(message, ensure_ascii=False) + '\n').encode('utf-8'))
            self.proc.stdin.flush()
        except (OSError, ValueError):
            raise CleanupError('app-server に送れない')

    def request(self, method, params):
        request_id = self.next_id
        self.next_id += 1
        self._send({'method': method, 'id': request_id, 'params': params})
        until = min(time.monotonic() + self.request_timeout, self.deadline)
        while True:
            wait = until - time.monotonic()
            if wait <= 0:
                raise CleanupError('%s の応答が時間内に来ない' % method)
            try:
                raw = self.lines.get(timeout=wait)
            except queue.Empty:
                raise CleanupError('%s の応答が時間内に来ない' % method)
            if raw is None:
                raise CleanupError('app-server が終了した')
            try:
                message = json.loads(raw.decode('utf-8', 'replace'))
            except ValueError:
                continue
            if not isinstance(message, dict) or message.get('id') != request_id or 'method' in message:
                continue   # 通知（id なし）・ほかの id は読み飛ばす
            if message.get('error'):
                raise CleanupError('%s の失敗' % method)
            result = message.get('result')
            return result if isinstance(result, dict) else {}

    def handshake(self):
        self.request('initialize', {'clientInfo': {'name': 'memory-run-chat-cleanup', 'title': 'Run chat cleanup', 'version': '1'}})
        self._send({'method': 'initialized', 'params': {}})

    def close(self):
        try:
            self.proc.stdin.close()
        except (OSError, ValueError):
            pass
        try:
            self.proc.terminate()
            self.proc.wait(timeout=5)
        except Exception:
            try:
                self.proc.kill()
            except Exception:
                pass


def list_threads(client):
    threads, cursor = [], None
    for _ in range(MAX_PAGES):
        params = {'limit': PAGE_LIMIT, 'sortKey': 'updated_at', 'sourceKinds': SOURCE_KINDS, 'archived': False}
        if cursor:
            params['cursor'] = cursor
        result = client.request('thread/list', params)
        data = result.get('data')
        threads.extend(t for t in (data if isinstance(data, list) else []) if isinstance(t, dict))
        cursor = result.get('nextCursor')
        if not cursor:
            break
    return threads


def select(threads, texts, keep_days, now):
    cutoff = now - keep_days * 86400
    matched = []
    for t in threads:
        preview = t.get('preview')
        updated = t.get('updatedAt')
        if not isinstance(t.get('id'), str) or not isinstance(preview, str) or isinstance(updated, bool) or not isinstance(updated, (int, float)):
            continue
        if t.get('ephemeral'):
            continue
        status = t.get('status')
        kind = status.get('type') if isinstance(status, dict) else None
        if kind is not None and kind not in IDLE_TYPES:
            continue
        if updated >= cutoff:
            continue
        stripped = preview.strip()
        if any(stripped.startswith(text) for text in texts):
            matched.append(t)
    return matched


def iso_local(seconds):
    return datetime.fromtimestamp(seconds).astimezone().isoformat(timespec='seconds')


def run(plugin, keep_days, apply, vault=None, codex=None, codex_cmd=None, keep_days_explicit=False, now=None,
        request_timeout=REQUEST_TIMEOUT, total_timeout=TOTAL_TIMEOUT):
    report = {'ok': True, 'host': 'codex', 'applied': False, 'keep_days': keep_days, 'matched': [], 'archived': [], 'errors': []}
    enabled, configured_days = read_vault_settings(vault)
    if configured_days is not None and not keep_days_explicit:
        keep_days = configured_days
        report['keep_days'] = keep_days
    if not enabled:
        report.update(skipped=True, reason='設定で止めている（%s：しない）' % SETTING_LABEL)
        return report
    client = None
    try:
        command = find_command(codex, codex_cmd)
        texts = request_texts(plugin)
        client = Client(command, request_timeout, total_timeout)
        client.handshake()
        matched = select(list_threads(client), texts, keep_days, time.time() if now is None else now)
        report['matched'] = [{'id': t['id'], 'preview': t['preview'].strip()[:PREVIEW_CHARS],
                              'updated_at': iso_local(t['updatedAt'])} for t in matched]
        if apply:
            report['applied'] = True
            for t in matched[:MAX_ARCHIVE]:
                try:
                    client.request('thread/archive', {'threadId': t['id']})
                    report['archived'].append(t['id'])
                except CleanupError as error:
                    report['errors'].append('%s: %s' % (t['id'], error))
            if len(matched) > MAX_ARCHIVE:
                report['errors'].append('1回に片づける上限（%d件）を超えた分は次回へ' % MAX_ARCHIVE)
    except CleanupError as error:
        report['ok'] = False
        report['reason'] = str(error)
    except Exception as error:   # 記憶整理を止めない
        report['ok'] = False
        report['reason'] = '予期しない失敗: %s' % type(error).__name__
    finally:
        if client is not None:
            client.close()
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description='古い定期実行の会話を、Codex の公式の app-server でアーカイブする（既定は一覧だけ）')
    parser.add_argument('--apply', action='store_true', help='アーカイブする（削除はしない）')
    parser.add_argument('--plugin', choices=(PWA, ONE), default=None, help='対象のプラグインの定期実行（既定は入れているプラグイン）')
    parser.add_argument('--keep-days', type=int, default=None, help='残す日数（既定: 設定の「残す日数」、無ければ 2）')
    parser.add_argument('--vault', help='記憶フォルダ（省略すると設定から。無くても動く）')
    parser.add_argument('--codex', help='codex の実行ファイル（既定は PATH の codex）')
    parser.add_argument('--codex-cmd', help=argparse.SUPPRESS)   # 試験用: app-server を起こすコマンドの JSON の配列
    args = parser.parse_args(argv)
    if args.keep_days is not None and args.keep_days < 0:
        parser.error('--keep-days は 0 以上')
    codex_cmd = None
    if args.codex_cmd:
        try:
            codex_cmd = json.loads(args.codex_cmd)
            if not isinstance(codex_cmd, list) or not codex_cmd:
                raise ValueError
        except ValueError:
            parser.error('--codex-cmd は JSON の配列')
    vault = args.vault
    if not vault:
        try:
            vault = str(work_config.vault_path())
        except Exception:
            vault = None
    report = run(args.plugin or default_plugin(), DEFAULT_KEEP_DAYS if args.keep_days is None else args.keep_days, args.apply,
                 vault=vault, codex=args.codex, codex_cmd=codex_cmd, keep_days_explicit=args.keep_days is not None)
    sys.stdout.write(json.dumps(report, ensure_ascii=False, indent=2) + '\n')
    return 0


if __name__ == '__main__':
    sys.exit(main())
