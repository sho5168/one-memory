"""decisions_rollover.py（決定ログの月送り）の確認（標準ライブラリだけ）。"""
import sys
import tempfile
import unittest
from collections import Counter
from datetime import date
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'scripts'))

import decisions_rollover  # noqa: E402
import vault_tools  # noqa: E402

TODAY = date(2026, 11, 28)
LOG = """# 決定ログ

説明の行。

- 2026-11-20 [仕事] 新しい
- 2026-10-05 [家] 十月b
  続きb
- 2026-10-01 [家] 十月a
- 2026-09-30 [仕事] 九月
"""


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode('utf-8'))


class Rollover(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.root = Path(self.folder.name)
        write(self.root / 'decisions.md', LOG)

    def tearDown(self):
        self.folder.cleanup()

    def read(self, rel):
        return (self.root / rel).read_bytes().decode('utf-8')

    def test_dry_run_changes_nothing(self):
        report = decisions_rollover.build(self.root, TODAY)
        self.assertTrue(report['ok'])
        self.assertEqual(report['months']['2026-10']['lines'], 3)
        self.assertEqual(report['months']['2026-09']['entries'], 1)
        self.assertEqual(self.read('decisions.md'), LOG)
        self.assertFalse((self.root / 'decisions').exists())

    def test_apply_moves_lines_and_keeps_all(self):
        report = decisions_rollover.build(self.root, TODAY, apply=True)
        self.assertTrue(report['ok'], report)
        kept = self.read('decisions.md')
        self.assertIn('- 2026-11-20 [仕事] 新しい', kept)
        self.assertNotIn('十月', kept)
        october = self.read('decisions/2026-10.md')
        self.assertTrue(october.startswith('# decisions 2026-10\n'))
        self.assertLess(october.index('十月b'), october.index('十月a'))
        self.assertIn('  続きb', october)
        total = Counter(kept.split('\n')) + Counter(october.split('\n')) + Counter(self.read('decisions/2026-09.md').split('\n'))
        for line in LOG.split('\n'):
            self.assertGreaterEqual(total[line], 1, line)
        # 2回目は何も動かない
        again = decisions_rollover.build(self.root, TODAY, apply=True)
        self.assertEqual(again['lines_to_move'], 0)

    def test_merges_into_existing_month_without_duplicates(self):
        write(self.root / 'decisions' / '2026-10.md', '# decisions 2026-10\n\n- 2026-10-20 [家] 既存\n- 2026-10-01 [家] 十月a\n')
        decisions_rollover.build(self.root, TODAY, apply=True)
        october = self.read('decisions/2026-10.md')
        self.assertEqual(october.count('十月a'), 1)
        lines = [l for l in october.split('\n') if l.startswith('- ')]
        self.assertEqual([l[2:12] for l in lines], ['2026-10-20', '2026-10-05', '2026-10-01'])

    def test_japanese_name_and_crlf(self):
        (self.root / 'decisions.md').unlink()
        write(self.root / 'settings.md', '## 起点ファイルの実名\n\n| 役割 | 実名 |\n|---|---|\n| 決定ログ | 覚えたこと.md |\n')
        write(self.root / '覚えたこと.md', LOG.replace('\n', '\r\n'))
        report = decisions_rollover.build(self.root, TODAY, apply=True)
        self.assertTrue(report['ok'], report)
        self.assertTrue((self.root / '覚えたこと' / '2026-10.md').is_file())
        self.assertIn(b'\r\n', (self.root / '覚えたこと.md').read_bytes())

    def test_verification_failure_leaves_log_untouched(self):
        with mock.patch.object(decisions_rollover, 'verify_subset', return_value=False):
            report = decisions_rollover.build(self.root, TODAY, apply=True)
        self.assertFalse(report['ok'])
        self.assertEqual(self.read('decisions.md'), LOG)

    def test_duplicate_old_lines_do_not_fail_verification(self):
        # 同じ内容の古い行が2つあっても、月別ファイルへは1件に畳まれる。読み戻し確認が恒久失敗しない
        write(self.root / 'decisions.md', LOG + '- 2026-10-01 [家] 十月a\n')
        report = decisions_rollover.build(self.root, TODAY, apply=True)
        self.assertTrue(report['ok'], report)
        self.assertEqual(self.read('decisions/2026-10.md').count('十月a'), 1)
        self.assertNotIn('十月', self.read('decisions.md'))

    def test_unique_lines_collapses_equal_blocks(self):
        blocks = [['2026-10-01', ['- a', '  b']], ['2026-10-01', ['- a', '  b']], ['2026-10-01', ['- a']]]
        self.assertEqual(decisions_rollover.unique_lines(blocks), ['- a', '  b', '- a'])

    def test_missing_log(self):
        (self.root / 'decisions.md').unlink()
        self.assertFalse(decisions_rollover.build(self.root, TODAY)['ok'])

    def test_lock_busy(self):
        with vault_tools.locked(self.root):
            with self.assertRaises(ValueError):
                with vault_tools.locked(self.root):
                    pass


if __name__ == '__main__':
    unittest.main()
