"""決定ログが「decisions (1).md」の名前でしか見えないとき（Google ドライブのパソコン版）でも読み書きできる。"""
import datetime
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))

import conflict_merge  # noqa: E402
import vault_names  # noqa: E402


class NumberedDecisionsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.vault = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, name):
        (self.vault / name).write_text('# x\n\n- 2026-01-02 [a] b\n', encoding='utf-8')

    def test_single_numbered_file_stands_in(self):
        self.write('decisions (1).md')
        names = vault_names.load(self.vault)
        self.assertEqual(names['decisions'], 'decisions (1).md')
        self.assertEqual(vault_names.monthly_dir(names).as_posix(), 'decisions')
        report = conflict_merge.run(self.vault, datetime.date(2026, 1, 3))
        self.assertEqual(report['summary'], {'merged': 0, 'unmerged': 0})

    def test_original_name_wins(self):
        self.write('decisions.md')
        self.write('decisions (1).md')
        self.assertEqual(vault_names.load(self.vault)['decisions'], 'decisions.md')
        report = conflict_merge.run(self.vault, datetime.date(2026, 1, 3))
        self.assertEqual(report['summary']['merged'], 1)

    def test_two_numbered_files_are_not_guessed(self):
        self.write('decisions (1).md')
        self.write('decisions (2).md')
        self.assertEqual(vault_names.load(self.vault)['decisions'], 'decisions.md')


if __name__ == '__main__':
    unittest.main()
