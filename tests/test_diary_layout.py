"""日記の置き場（年/月のフォルダ）と、直下の前の置き場の両方を読み書きすること。"""
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'scripts'))

import memory_append  # noqa: E402
import memory_compile  # noqa: E402
import vault_names  # noqa: E402


class DiaryLayout(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.vault = Path(folder.name).resolve()
        for rel in ('diary/2026-11-27.md', 'diary/2026/11/2026-11-28.md'):
            path = self.vault / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text('# d\n\n## ログ\n- 10:00 話 — した\n', encoding='utf-8')
        self.names = vault_names.load(self.vault)

    def test_both_places_are_read(self):
        found = memory_compile.scan_sources(self.vault, self.names, date(2026, 11, 28))['diary']
        self.assertEqual([s.rel for s in found], ['diary/2026-11-27.md', 'diary/2026/11/2026-11-28.md'])

    def test_write_goes_to_the_existing_old_file_else_to_year_month(self):
        old = memory_append.append_log(self.vault, '追記', '11:00', date(2026, 11, 27))
        self.assertEqual(Path(old['path']), self.vault / 'diary' / '2026-11-27.md')
        new = memory_append.append_log(self.vault, '追記', '11:00', date(2026, 12, 1))
        self.assertEqual(Path(new['path']), self.vault / 'diary' / '2026' / '12' / '2026-12-01.md')


if __name__ == '__main__':
    unittest.main()
