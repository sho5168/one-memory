"""旧い台帳（ledger/）の引き上げ（0.43.0 で台帳モードをなくした。ledger.py・ledger_fold.py）の確認（標準ライブラリだけ）。"""
import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'scripts'))

import diary_backfill  # noqa: E402
import ledger  # noqa: E402
import ledger_fold  # noqa: E402
import memory_append  # noqa: E402
import memory_boot  # noqa: E402
import memory_compile  # noqa: E402
import memory_recall  # noqa: E402
import setup as setup_module  # noqa: E402
import vault_check  # noqa: E402
import vault_tools  # noqa: E402
import work_config  # noqa: E402

DAY = date(2026, 11, 28)
TODAY = date(2026, 11, 28)
JST = timezone(timedelta(hours=9))  # 試験用の固定時刻


_LEGACY_INDEX = mock.patch.dict(os.environ, {'WORK_AGENT_INDEX_DB': '0'})   # この試験は、従来の index.json・cache.json の作り方（SQLite を使わないとき）を確かめる


def setUpModule():
    _LEGACY_INDEX.start()


def tearDownModule():
    _LEGACY_INDEX.stop()


def at(hour, minute, day=DAY):
    return datetime(day.year, day.month, day.day, hour, minute, tzinfo=JST)


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode('utf-8'))


def read(path):
    return Path(path).read_bytes().decode('utf-8')


def snapshot(folder):
    """フォルダの中の全ファイルの {相対パス: 中身}（.agent は除く）。"""
    result = {}
    for path in sorted(Path(folder).rglob('*')):
        rel = path.relative_to(folder)
        if path.is_file() and '.agent' not in rel.parts:
            result[rel.as_posix()] = path.read_bytes()
    return result


DECISIONS = '# 決定ログ\n\n<!-- ここから下に、新しい行を先頭へ足していく -->\n- 2026-11-20 [仕事] 古い決定\n'
DIARY = '# 2026-11-28\n\n## ログ\n- 08:00〜08:30（予定）先に書いた行\n'


class LedgerCase(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.root = Path(self.folder.name).resolve()
        write(self.root / 'decisions.md', DECISIONS)
        write(self.root / 'diary' / '2026-11-28.md', DIARY)

    def rows(self, device, *lines):
        write(self.root / 'ledger' / '2026-11' / (device + '.md'), '# 台帳\n\n' + ''.join(line + '\n' for line in lines))


class Append(LedgerCase):
    def test_writes_go_to_the_shared_files_even_if_ledger_remains(self):
        (self.root / 'ledger').mkdir()
        result = memory_append.append_decision(self.root, '仕事', '直接書く', DAY)
        self.assertEqual(Path(result['path']), self.root / 'decisions.md')
        memory_append.append_log(self.root, '話題 — やった', '10:00', DAY, '10:30', '開発')
        self.assertIn('（開発）話題 — やった', read(self.root / 'diary' / '2026-11-28.md'))
        self.assertEqual(list((self.root / 'ledger').iterdir()), [])


class Retire(LedgerCase):
    def setUp(self):
        super().setUp()
        self.rows('pc-a', '- 2026-11-28 09:00 decision [仕事] 一つ目', '- 2026-11-28 09:21 log 09:00〜09:20（開発）朝の話題')
        self.rows('pc-b', '- 2026-11-27 20:21 log 20:00〜20:20（開発）前日の話題')

    def test_dry_run_changes_nothing(self):
        before = snapshot(self.root)
        report = ledger_fold.build(self.root, apply=False)
        self.assertEqual((len(report['decisions']), len(report['logs']), report['moved_to']), (1, 2, None))
        self.assertEqual(snapshot(self.root), before)

    def test_apply_moves_every_line_then_archives_the_folder(self):
        ledger_before = {k: v for k, v in snapshot(self.root).items() if k.startswith('ledger/')}
        report = ledger_fold.build(self.root, apply=True)
        self.assertTrue(report['ok'], report)
        self.assertEqual((report['folded'], report['moved_to']), (3, '.agent/backups/ledger'))
        self.assertIn('[仕事] 一つ目 ^', read(self.root / 'decisions.md'))
        self.assertIn('[仕事] 古い決定', read(self.root / 'decisions.md'))
        diary = read(self.root / 'diary' / '2026-11-28.md')
        self.assertIn('先に書いた行', diary)
        self.assertIn('朝の話題', diary)
        self.assertIn('前日の話題', read(self.root / 'diary' / '2026-11-27.md'))
        self.assertFalse((self.root / 'ledger').exists())
        after = snapshot(self.root)
        for name, data in ledger_before.items():
            self.assertEqual((self.root / '.agent' / 'backups' / name).read_bytes(), data)

    def test_second_retirement_keeps_the_first_archive(self):
        ledger_fold.build(self.root, apply=True)
        self.rows('pc-c', '- 2026-11-28 12:00 decision [仕事] 後から同期された件')
        self.assertEqual(ledger_fold.build(self.root, apply=True)['moved_to'], '.agent/backups/ledger-2')
        self.assertTrue((self.root / '.agent' / 'backups' / 'ledger' / '2026-11' / 'pc-a.md').is_file())
        self.assertIn('後から同期された件', read(self.root / 'decisions.md'))

    def test_unreadable_file_keeps_the_folder(self):
        (self.root / 'ledger' / '2026-11' / 'pc-c.md').write_bytes(b'\xff\xfe\x00bad\x80')
        before = snapshot(self.root)
        self.assertIsNone(ledger_fold.retire_quietly(self.root))
        self.assertEqual(snapshot(self.root), before)

    def test_unparsed_line_is_noted_in_review_notes(self):
        self.rows('pc-c', '- 手で書いた、形の違う行')
        ledger_fold.build(self.root, apply=True)
        self.assertIn('移せなかった行が1件', read(self.root / 'review-notes.md'))
        self.assertIn('手で書いた', read(self.root / '.agent' / 'backups' / 'ledger' / '2026-11' / 'pc-c.md'))

    def test_quiet_entry_reports_once(self):
        self.assertIn('.agent/backups/ledger/', ledger_fold.retire_quietly(self.root))
        self.assertIsNone(ledger_fold.retire_quietly(self.root))

    def test_replaced_lines_stay_hidden_in_the_summary(self):
        old = ledger.atom_id('2026-11-28', 'decision', '[仕事] 一つ目')
        self.rows('pc-c', '- 2026-11-28 13:00 decision [仕事] 言い直し（置換: ^%s）' % old)
        ledger_fold.build(self.root, apply=True)
        text = memory_boot.decisions_summary(self.root, today=TODAY)
        self.assertIn('言い直し', text)
        self.assertNotIn('[仕事] 一つ目 ^', text)


if __name__ == '__main__':
    unittest.main()
