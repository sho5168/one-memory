"""外部レビュー（ponytail-review）で見つかった不具合の回帰試験（標準ライブラリだけ。仮の HOME・仮の記憶フォルダだけを使う）。"""
import contextlib
import io
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'scripts'))

import helpers  # noqa: E402,F401
import memory_append  # noqa: E402
import memory_compile  # noqa: E402
import memory_hook  # noqa: E402
import memory_recall  # noqa: E402
import recall_index  # noqa: E402
import source_cards  # noqa: E402
import storage_roots  # noqa: E402
import vault_check  # noqa: E402

FIXTURE = ROOT / 'tests' / 'fixtures' / 'vaults' / '0.16.1'
JST = timezone(timedelta(hours=9))
DAY = date(2026, 11, 28)


def at(hour, minute):
    return datetime(2026, 11, 28, hour, minute, tzinfo=JST)


class Tmp(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()


class LedgerRecall(Tmp):
    def test_ledger_atoms_survive_an_append_before_recompile(self):
        with mock.patch.dict(os.environ, {'WORK_AGENT_INDEX_DB': '0'}):
            (self.root / 'ledger').mkdir()
            fillers = ['蛍光灯の交換は来月の総務へ依頼', '駐車場の契約更新は三月まで', '観葉植物の水やりは週末に当番制',
                       '会議室の予約表を共有フォルダへ移す', '新入社員の歓迎会は桜の季節に開催', '複合機のトナー発注は月初にまとめる',
                       '名刺の再発注は在庫が二箱になったら', '非常用の備蓄品は半年ごとに点検', '社内報の原稿は毎月十日が締め切り',
                       '来客用の傘は受付の棚に常備']
            for number, text in enumerate(fillers):
                memory_append.append_decision(self.root, '総務', text, DAY, now=at(8, number), device='pc-a')
            memory_append.append_decision(self.root, '仕事', '提出期限は金曜の十七時に決めた', DAY, now=at(9, 0), device='pc-a')
            self.assertTrue(memory_compile.compile_vault(self.root, DAY)['ok'])
            self.assertTrue(memory_recall.recall(self.root, '提出期限は金曜の十七時はいつ？'))
            memory_append.append_decision(self.root, '仕事', '別の件で打ち合わせを入れた', DAY, now=at(9, 5), device='pc-a')
            found = memory_recall.recall(self.root, '提出期限は金曜の十七時はいつ？')
            self.assertTrue(any('金曜の十七時' in a['text'] for a in found), found)


class SourceCardsRelativeRoot(Tmp):
    def test_relative_project_root_is_resolved(self):
        vault = self.root / 'vault'
        project = vault / 'proj'
        project.mkdir(parents=True)
        (project / 'Source-Cards').mkdir()
        (vault / 'spec.pdf').write_bytes(b'%PDF-1.4 test')
        old = os.getcwd()
        os.chdir(str(vault))
        try:
            card = source_cards.register(Path('proj'), 'spec1', vault / 'spec.pdf', 'v1', '1', '仕様', vault)
            self.assertTrue(Path(card).is_file())
            found = source_cards.search_cards(Path('proj'), ['spec1'], vault)
        finally:
            os.chdir(old)
        self.assertTrue(found)


class VaultCheckSafeInside(Tmp):
    def test_index_and_review_links_outside_vault_are_not_read(self):
        outside = self.root / 'outside.md'
        outside.write_text('# 外\n' + '- 行\n' * 5, encoding='utf-8')
        vault = self.root / 'vault'
        shutil.copytree(str(FIXTURE), str(vault))
        for name in ('index.md', 'review-notes.md'):
            target = vault / name
            if target.exists() or target.is_symlink():
                target.unlink()
            try:
                os.symlink(str(outside), str(target))
            except (OSError, NotImplementedError):
                self.skipTest('symlink not available')
        report = vault_check.build(vault, DAY)
        self.assertIsNone(report['index_lines']['lines'])
        self.assertEqual(report['review_open']['total'], 0)


class SharedLocation(Tmp):
    def test_empty_path_is_not_shared_and_not_evaluated_against_cwd(self):
        fake = {'path': Path.cwd(), 'kind': storage_roots.COMPANY, 'label': 'x', 'shared': True}
        with mock.patch.object(storage_roots, 'find_roots', return_value=[fake]):
            self.assertFalse(storage_roots.is_shared_location(''))
            self.assertFalse(storage_roots.is_shared_location(None))
            self.assertEqual(storage_roots.classify_path('')[0], storage_roots.LOCAL)
            self.assertTrue(storage_roots.is_shared_location(Path.cwd() / 'sub'))

    def test_longest_match_wins(self):
        outer = {'path': self.root / 'a', 'kind': storage_roots.COMPANY, 'label': 'outer', 'shared': True}
        inner = {'path': self.root / 'a' / 'b', 'kind': storage_roots.PERSONAL, 'label': 'inner', 'shared': False}
        with mock.patch.object(storage_roots, 'find_roots', return_value=[outer, inner]):
            target = self.root / 'a' / 'b' / 'c'
            self.assertEqual(storage_roots.classify_path(target), (storage_roots.PERSONAL, 'inner'))
            self.assertFalse(storage_roots.is_shared_location(target))
            self.assertTrue(storage_roots.is_shared_location(self.root / 'a' / 'x'))


class CodexHookScan(Tmp):
    def write(self, rel, text):
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding='utf-8')

    def test_quick_scan_skips_codex_protected_entries(self):
        self.write('MEMORY.md', 'x\n')
        self.write('a.md', 'a')
        self.write('rollout_summaries/r.md', 'r')
        self.write('skills/s/SKILL.md', 's')
        self.write('raw_memories.md', 'raw')
        self.assertEqual(memory_hook.quick_scan(self.root, 'claude')[2], 4)
        self.assertEqual(memory_hook.quick_scan(self.root, 'codex')[2], 1)

    def test_codex_long_index_is_not_hard(self):
        codex = self.root / 'home' / '.codex' / 'memories'
        self.write('home/.codex/memories/MEMORY.md', 'line\n' * 400)
        found = {'name': 'codex', 'memory_dir': codex, 'host': 'codex'}
        state = {'projects': {'codex': {'last_check': 1000.0}}}
        with mock.patch.object(memory_hook, 'locate_for', return_value=found), \
                mock.patch.object(memory_hook, 'hooks_enabled', return_value=True), \
                mock.patch.object(memory_hook, 'read_state', return_value=state), \
                mock.patch.object(memory_hook, 'claim', return_value=True), \
                mock.patch.object(memory_hook, 'pending_path', return_value=self.root / 'none'), \
                mock.patch.object(memory_hook, 'emit') as emit, \
                mock.patch.object(memory_hook.mc, 'analyze') as analyze:
            memory_hook.session_start({'session_id': 'x'}, now=1000.0 + 60, host='codex')
        analyze.assert_not_called()   # 直近に点検済みなら、行数だけでは間引きを外さない
        emit.assert_not_called()


class PostingsFallback(unittest.TestCase):
    def test_fallback_requires_a_rare_term_and_a_second_term_newest_first(self):
        conn = sqlite3.connect(':memory:')
        conn.execute('CREATE TABLE atoms(key TEXT, mt INTEGER)')
        recall_index._create_postings(conn)
        conn.execute('CREATE TABLE replaced(key TEXT)')
        rows = {1: ['rare'], 2: ['rare', 'common'], 3: ['rare', 'common'], 4: ['common', 'other']}
        mt = {1: 10, 2: 20, 3: 30, 4: 40}
        for number, terms in rows.items():
            conn.execute('INSERT INTO atoms(rowid, key, mt) VALUES(?, NULL, ?)', (number, mt[number]))
            for term in terms:
                conn.execute('INSERT INTO postings VALUES(?, ?)', (term, number))
        reader = recall_index.Reader.__new__(recall_index.Reader)
        reader.conn, reader.fts, reader.count = conn, False, 100000
        found = reader.candidates({'rare': 1, 'common': 5000, 'other': 6000})
        self.assertEqual(found, [3, 2])   # 2語そろい・まれな語を含む行だけ。新しい順


class DoctorHooks(unittest.TestCase):
    def test_doctor_runs_the_real_hook_entry(self):
        import doctor
        calls = []

        def fake_run(cmd, **kw):
            calls.append(cmd)
            return subprocess.CompletedProcess(cmd, 0, stdout=b'{"hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": "x"}}', stderr=b'')
        with mock.patch.object(doctor.subprocess, 'run', side_effect=fake_run):
            result = doctor.check_hooks()
        self.assertTrue(result['ok'] if isinstance(result, dict) else result)
        self.assertTrue(calls[0][3].endswith('hook.py'), calls[0])
        self.assertEqual(calls[0][4:], ['session-start', '--host', 'claude-code'])


if __name__ == '__main__':
    unittest.main()
