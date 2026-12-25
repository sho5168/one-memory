#!/usr/bin/env python3
"""定期実行がクラウドのとき、PC で作業している間に、日記に無い会話があれば拾い直しを頼む（依頼ごとのフックの部品）。標準ライブラリだけ。

クラウドの記憶整理はこのPCの会話ログを読めないため。記憶フォルダの外の記録（backfill-check.json）で、確かめるのは2時間に1回まで。
どの失敗でも何も返さない（会話を止めない）。
"""
import json
import re
import threading
import time

import diary_backfill
import memory_boot
import vault_names
import work_config

CLOUD_LINE = re.compile(r'^\s*[-*]\s*定期実行の場所\s*[:：]\s*クラウド', re.M)
EVERY = 2 * 60 * 60   # 拾い残しを確かめる間隔（秒）。依頼のたびには調べない
WAIT = 1.5            # 調べる時間の上限（秒）。超えたら今回は黙る（先回りの記憶を止めない）


def note(vault, session_id='', now=None):
    """日記に無い会話があれば、拾い直しを頼む文を返す。いまの会話は数えない。無ければ空。"""
    try:
        settings = vault_names.settings_file(vault)
        if not settings or not CLOUD_LINE.search(settings.read_text(encoding='utf-8-sig', errors='replace')):
            return ''
        now = time.time() if now is None else now
        stamp = work_config.config_path().parent / 'backfill-check.json'
        try:
            checked = float(json.loads(stamp.read_text(encoding='utf-8'))['checked'])
        except (OSError, ValueError, KeyError, TypeError):
            checked = 0.0
        if 0 <= now - checked < EVERY:
            return ''
        stamp.parent.mkdir(parents=True, exist_ok=True)
        stamp.write_text(json.dumps({'checked': now}), encoding='utf-8')
        report = diary_backfill.build_since_last_run(vault=str(vault))
        pending = [s for day in report.get('days', []) for s in day.get('sessions', []) if s.get('session_id') != session_id]
        if not pending:
            return ''
        return ('[拾い直し] このPCの会話のうち、日記に無いものが%d件ある（定期実行がクラウドなので、夜の記憶整理は読めない）。'
                'いまの依頼に答えたあと、dreaming の references/backfill.md の拾い直しを行う（diary_backfill.py --since-last-run で出た帯を'
                'いまの会話を除いて日記へ足し、--mark-done）' % len(pending))
    except Exception:
        return ''


def text(payload):
    """依頼ごとの部品の本体。調べが長引いたら、今回は何も返さない。"""
    holder = {}

    def work():
        state, vault = memory_boot.setup_state()
        if state == 'ready' and vault is not None:
            session = payload.get('session_id') if isinstance(payload, dict) else ''
            holder['text'] = note(vault, str(session or ''))
    thread = threading.Thread(target=work, daemon=True)
    thread.start()
    thread.join(WAIT)
    return holder.get('text') or None
