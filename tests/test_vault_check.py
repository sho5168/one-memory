"""vault_check.py（記憶フォルダの構造の点検）の確認（標準ライブラリだけ）。"""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / 'scripts'
sys.path.insert(0, str(SCRIPTS))

import vault_check  # noqa: E402

DECISIONS = """# 決定ログ

説明。

- 2026-11-20 [仕事] 新しい行
- 2026-11-10 分野なしの行
- 2026-09-01 [家] 古い行
  続き
"""
REVIEW = """# 確認メモ

- 2026-11-20 [矛盾] a — 未解決
- 2026-11-19 [確認] b - 未解決
- 2026-11-18 [提案] c — 解決: 済（2026-11-19）
- 2026-11-17 [提案] d — 未解決
"""


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode('utf-8'))


class VaultCheck(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.root = Path(self.folder.name)
        write(self.root / 'index.md', '\n'.join('行%d' % i for i in range(45)) + '\n')
        write(self.root / 'decisions.md', DECISIONS)
        write(self.root / 'review-notes.md', REVIEW)
        write(self.root / 'GOAL.md', '# 目標\n')
        write(self.root / 'settings.md', '# 設定\n')
        write(self.root / 'README.md', '# 直下\n')
        write(self.root / 'stray.md', 'はみ出し\n')
        write(self.root / '.hidden.md', '隠し\n')
        write(self.root / 'profile' / 'README.md', '# profile\n\n| パス | 説明 |\n|---|---|\n| `likes.md` | 好み |\n| [gone.md](gone.md) | 無い |\n| sub/ | 下 |\n')
        write(self.root / 'profile' / 'likes.md', '好み\n')
        write(self.root / 'profile' / 'extra.md', '載っていない\n')
        write(self.root / 'profile' / 'sub' / 'README.md', '# sub\n')
        write(self.root / 'profile' / 'big.md', '行\n' * 301)
        write(self.root / 'profile' / 'likes (1).md', 'コピー\n')
        write(self.root / 'noreadme' / 'a.md', 'a\n')
        write(self.root / 'archive' / 'README.md', '# archive\n')
        write(self.root / 'archive' / 'merged-2026-11-01' / 'old.md', 'x\n')

    def tearDown(self):
        self.folder.cleanup()

    def report(self):
        return vault_check.build(self.root, date(2026, 11, 28))

    def test_root_extra_ignores_known_and_hidden(self):
        self.assertEqual(self.report()['root_extra'], ['stray.md'])

    def test_naming_flags_only_names_against_the_rules(self):
        write(self.root / 'research' / 'market-research.md', 'x\n')
        write(self.root / 'research' / '市場調査.md', 'x\n')
        write(self.root / 'research' / 'plan-v2.md', 'x\n')
        write(self.root / 'research' / '見積書.pdf.md', 'x\n')
        write(self.root / 'work' / 'projects' / '社内ポータル' / 'context.md', 'x\n')
        write(self.root / 'work' / 'meetings' / '2026-11-01-定例.md', 'x\n')
        report = self.report()
        self.assertEqual(report['naming'], ['profile/likes (1).md', 'research/plan-v2.md', 'research/市場調査.md'])
        self.assertEqual(report['summary']['naming'], 3)

    def test_readme_missing_skips_inside_archive(self):
        missing = self.report()['readme_missing']
        self.assertIn('noreadme/', missing)
        self.assertNotIn('archive/merged-2026-11-01/', missing)
        self.assertNotIn('profile/', missing)

    def test_decisions_month_folder_needs_no_readme(self):
        write(self.root / 'decisions' / '2026-09.md', '# decisions 2026-09\n\n- 2026-09-01 [家] 古い行\n')
        self.assertNotIn('decisions/', self.report()['readme_missing'])

    def test_symlink_inside_vault_is_followed_and_outside_and_loops_are_not(self):
        outside = Path(self.folder.name).parent / ('outside-%d' % os.getpid())
        write(outside / 'x.md', '- 顧客A の行\n')
        self.addCleanup(lambda: __import__('shutil').rmtree(str(outside), ignore_errors=True))
        try:
            os.symlink(str(outside), str(self.root / 'linked'))
            os.symlink(str(self.root), str(self.root / 'profile' / 'loop'))
            os.symlink(str(self.root / 'noreadme'), str(self.root / 'alias'))
        except (OSError, NotImplementedError):
            self.skipTest('symlink を作れない環境')
        report = self.report()
        self.assertNotIn('linked/', report['readme_missing'])
        self.assertNotIn('profile/loop/', report['readme_missing'])
        self.assertIn('alias/', report['readme_missing'])
        hits, _ = vault_check.find_banned(self.root, vault_check.vault_names.load(self.root), ['顧客A'], date(2026, 11, 28))
        self.assertFalse(any('linked' in h['path'] for h in hits), hits)

    def test_readme_mismatch(self):
        found = [m for m in self.report()['readme_mismatch'] if m['folder'] == 'profile'][0]
        self.assertEqual(found['listed_missing'], ['gone.md'])
        self.assertIn('extra.md', found['unlisted'])
        self.assertIn('big.md', found['unlisted'])
        self.assertNotIn('likes.md', found['unlisted'])
        self.assertNotIn('sub/', found['unlisted'])

    def test_oversized_and_duplicates(self):
        report = self.report()
        self.assertEqual(report['oversized'], [{'path': 'profile/big.md', 'lines': 301}])
        groups = report['duplicates']
        self.assertEqual(len(groups), 1)
        self.assertEqual(sorted(f['name'] for f in groups[0]['files']), ['likes (1).md', 'likes.md'])

    def test_decisions(self):
        report = self.report()
        self.assertEqual(report['decisions_no_field'], [{'line': 6, 'text': '- 2026-11-10 分野なしの行'}])
        self.assertEqual(report['decisions_rollover_due']['lines'], 1)

    def test_index_and_review(self):
        report = self.report()
        self.assertEqual(report['index_lines'], {'path': 'index.md', 'lines': 45, 'limit': 40, 'over': True})
        self.assertEqual(report['review_open'], {'total': 3, '矛盾': 1, '確認': 1, '提案': 1, 'その他': 0})
        self.assertEqual(report['summary']['review_open'], 3)

    def test_read_only(self):
        before = sorted((str(p), p.stat().st_mtime) for p in self.root.rglob('*'))
        self.report()
        self.assertEqual(before, sorted((str(p), p.stat().st_mtime) for p in self.root.rglob('*')))

    def test_command_line_and_missing_vault(self):
        env = dict(os.environ, PYTHONUTF8='1', PYTHONIOENCODING='utf-8')
        result = subprocess.run([sys.executable, '-X', 'utf8', str(SCRIPTS / 'vault_check.py'), '--vault', str(self.root),
                                 '--today', '2026-11-28'], stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env)
        self.assertEqual(result.returncode, 0, result.stderr.decode('utf-8', 'replace'))
        self.assertTrue(json.loads(result.stdout.decode('utf-8'))['ok'])
        result = subprocess.run([sys.executable, '-X', 'utf8', str(SCRIPTS / 'vault_check.py'), '--vault', str(self.root / 'nothing')],
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env)
        self.assertEqual(result.returncode, 1)
        self.assertFalse(json.loads(result.stdout.decode('utf-8'))['ok'])

    def test_real_names_from_settings(self):
        write(self.root / 'settings.md', '## 起点ファイルの実名\n\n| 役割 | 実名 |\n|---|---|\n| 決定ログ | 覚えたこと.md |\n')
        (self.root / 'decisions.md').rename(self.root / '覚えたこと.md')
        report = self.report()
        self.assertEqual(report['decisions_rollover_due']['lines'], 1)
        self.assertNotIn('覚えたこと.md', report['root_extra'])


if __name__ == '__main__':
    unittest.main()
