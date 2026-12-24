"""Codex の会話ログの読み取りと、それを使う日記の拾い直しの確認（標準ライブラリだけ・仮のフォルダ）。"""
import json
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'scripts'))

import diary_backfill  # noqa: E402
import work_host  # noqa: E402

START = datetime(2026, 11, 20, 1, 0, tzinfo=timezone.utc).timestamp()


def row(seconds, kind, **payload):
    stamp = datetime.fromtimestamp(START + seconds, timezone.utc).isoformat().replace('+00:00', 'Z')
    if kind in ('session_meta', 'turn_context'):
        return {'timestamp': stamp, 'type': kind, 'payload': payload}
    return {'timestamp': stamp, 'type': 'event_msg', 'payload': dict(payload, type=kind)}


class Folder(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.base = Path(folder.name).resolve()

    def write(self, relative, rows):
        path = self.base / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(''.join(json.dumps(r, ensure_ascii=False) + '\n' for r in rows), encoding='utf-8')


class CodexLog(Folder):
    def turns(self):
        return work_host.activity_turns(START - 60, START + 3600, self.base, 'codex')[0]

    def test_reads_requests_and_answers_and_skips_subagents(self):
        self.write('sessions/2026/11/20/rollout-a.jsonl', [
            row(0, 'session_meta', id='t-1', cwd='/w/x'),
            row(1, 'user_message', message='# Context from my IDE setup:\n...\n## My request for Codex:\n提案書の下書き'),
            row(30, 'agent_message', message='作りました'),
            row(31, 'task_complete')])
        self.write('archived_sessions/rollout-b.jsonl', [
            row(100, 'session_meta', id='t-2', cwd='/w/y'), row(101, 'user_message', message='見積もりの確認')])
        self.write('sessions/2026/11/20/rollout-c.jsonl', [
            row(5, 'session_meta', id='t-3', source={'subagent': 'review'}), row(6, 'user_message', message='内部の依頼')])
        found = self.turns()
        self.assertEqual([(t['thread_id'], t['title'], t['source']) for t in found],
                         [('t-1', '提案書の下書き', 'codex'), ('t-2', '見積もりの確認', 'codex')])
        self.assertEqual((found[0]['status'], found[0]['cwd'], found[0]['assistant_text']), ('completed', '/w/x', '作りました'))

    def test_unknown_format_is_reported(self):
        self.write('sessions/rollout-z.jsonl', [{'kind': 'something'}])
        with self.assertRaises(work_host.HostError):
            self.turns()

    def test_backfill_lists_codex_sessions(self):
        self.write('sessions/2026/11/20/rollout-a.jsonl', [
            row(0, 'session_meta', id='t-1', cwd='/w/x'), row(1, 'user_message', message='提案書の下書き'), row(30, 'agent_message', message='作りました')])
        day = datetime.fromtimestamp(START, timezone.utc).astimezone().date()
        sessions, _ = diary_backfill.sessions_of_day(day, None, self.base, 'codex')
        self.assertEqual(len(sessions), 1)


if __name__ == '__main__':
    unittest.main()
