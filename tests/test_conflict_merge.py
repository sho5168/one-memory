"""conflict_merge.py（同期の競合コピーの検出と、行の和集合での統合）の確認（標準ライブラリだけ）。"""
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

import conflict_merge  # noqa: E402
import vault_check  # noqa: E402

BASE = """# 決定ログ

<!-- ここから下に、新しい行を先頭へ足していく -->
- 2026-11-20 [仕事] 会社PCで決めた
- 2026-11-10 [仕事] 共通の行
  続きの行
- 2026-11-01 [仕事] 古い共通
"""
OTHER = """# 決定ログ

<!-- ここから下に、新しい行を先頭へ足していく -->
- 2026-11-25 [仕事] 自宅PCで決めた
- 2026-11-10 [仕事] 共通の行
  続きの行
- 2026-11-05 [仕事] 自宅PCで決めた古め
- 2026-11-01 [仕事] 古い共通
- 2026-10-01 [学び] 自宅PCの末尾
"""


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode('utf-8'))


class Symlinks(unittest.TestCase):
    def test_find_conflicts_follows_only_symlinks_inside_the_vault(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder) / 'vault'
            outside = Path(folder) / 'outside'
            write(root / 'decisions.md', BASE)
            write(root / 'real' / 'notes.md', BASE)
            write(root / 'real' / 'notes (1).md', OTHER)
            write(outside / 'decisions.md', BASE)
            write(outside / 'decisions (1).md', OTHER)
            try:
                os.symlink(str(outside), str(root / 'linked'))
                os.symlink(str(root), str(root / 'loop'))
                os.symlink(str(root / 'real'), str(root / 'alias'))
                os.symlink(str(root / 'real'), str(root / 'real' / 'self'))
            except (OSError, NotImplementedError):
                self.skipTest('symlink を作れない環境')
            folders = sorted(c['folder'].as_posix() for c in conflict_merge.find_conflicts(root))
            self.assertEqual(folders, ['alias', 'real'])


class Names(unittest.TestCase):
    def test_patterns(self):
        files = {'decisions.md', '2026-11-28.md', 'my-notes.md', 'notes.md'}
        cases = {
            'decisions-LAPTOP-AB12.md': 'decisions.md',
            'decisions-DESKTOP-7K2L9QX.md': 'decisions.md',
            '2026-11-28-LAPTOP-AB12.md': '2026-11-28.md',
            'decisions (1).md': 'decisions.md',
            'decisions (2).md': 'decisions.md',
            "decisions (LAPTOP's conflicted copy 2026-11-28).md": 'decisions.md',
            'decisions (競合 2026-11-28).md': 'decisions.md',
            'decisions（競合コピー）.md': 'decisions.md',
            'decisions のコピー.md': 'decisions.md',
        }
        for name, original in cases.items():
            self.assertEqual(conflict_merge.conflict_original(name, files), original, name)
        for name in ('decisions.md', '2026-11-28.md', 'my-notes.md', 'notes-todo.md', 'decisions-2026.md'):
            self.assertIsNone(conflict_merge.conflict_original(name, files), name)

    def test_onedrive_needs_original(self):
        self.assertIsNone(conflict_merge.conflict_original('decisions-LAPTOP-AB12.md', {'other.md'}))


class Union(unittest.TestCase):
    def test_order_and_dedupe(self):
        merged, added = conflict_merge.union_merge(BASE, OTHER)
        lines = merged.split('\n')
        for line in BASE.split('\n'):
            self.assertIn(line, lines)
        self.assertEqual(len(added), 3)
        self.assertEqual(merged.count('共通の行'), 1)
        self.assertEqual(merged.count('続きの行'), 1)
        self.assertLess(lines.index('- 2026-11-25 [仕事] 自宅PCで決めた'), lines.index('- 2026-11-20 [仕事] 会社PCで決めた'))
        self.assertLess(lines.index('- 2026-11-10 [仕事] 共通の行'), lines.index('- 2026-11-05 [仕事] 自宅PCで決めた古め'))
        self.assertLess(lines.index('- 2026-11-05 [仕事] 自宅PCで決めた古め'), lines.index('- 2026-11-01 [仕事] 古い共通'))
        self.assertEqual(lines[lines.index('- 2026-11-01 [仕事] 古い共通') + 1], '- 2026-10-01 [学び] 自宅PCの末尾')

    def test_idempotent(self):
        merged, _ = conflict_merge.union_merge(BASE, OTHER)
        again, added = conflict_merge.union_merge(merged, OTHER)
        self.assertEqual(again, merged)
        self.assertEqual(added, [])


class Apply(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.root = Path(self.folder.name)
        write(self.root / 'decisions.md', BASE)
        write(self.root / 'decisions-LAPTOP-AB12.md', OTHER)
        write(self.root / 'review-notes.md', '# 確認メモ\n\n- 2026-11-01 [確認] 古い — 未解決\n')
        write(self.root / 'diary' / '2026-11-28.md', '# 2026-11-28\n\n## ログ\n- 09:00〜09:30（開発） 会社PC\n')
        write(self.root / 'diary' / '2026-11-28 (1).md', '# 2026-11-28\n\n## ログ\n- 10:00〜10:30（文章） 自宅PC\n')
        write(self.root / 'profile' / 'likes.md', '好み\n')
        write(self.root / 'profile' / 'likes (1).md', '別の好み\n')
        write(self.root / 'archive' / 'README.md', '# archive\n')

    def tearDown(self):
        self.folder.cleanup()

    def test_dry_run_changes_nothing(self):
        before = sorted((str(p), p.read_bytes()) for p in self.root.rglob('*') if p.is_file())
        report = conflict_merge.run(self.root, date(2026, 11, 29))
        self.assertEqual(before, sorted((str(p), p.read_bytes()) for p in self.root.rglob('*') if p.is_file()))
        self.assertEqual(report['summary'], {'merged': 2, 'unmerged': 1})

    def test_apply_merges_archives_and_notes(self):
        report = conflict_merge.run(self.root, date(2026, 11, 29), apply=True)
        self.assertEqual(report['summary'], {'merged': 2, 'unmerged': 1})
        text = (self.root / 'decisions.md').read_text(encoding='utf-8')
        self.assertIn('自宅PCで決めた', text)
        self.assertIn('会社PCで決めた', text)
        diary = (self.root / 'diary' / '2026-11-28.md').read_text(encoding='utf-8')
        self.assertIn('会社PC', diary)
        self.assertIn('自宅PC', diary)
        self.assertFalse((self.root / 'decisions-LAPTOP-AB12.md').exists())
        moved = self.root / 'archive' / 'sync-conflicts-2026-11-29'
        self.assertEqual(sorted(p.name for p in moved.iterdir()), ['2026-11-28 (1).md', 'decisions-LAPTOP-AB12.md'])
        self.assertEqual((moved / 'decisions-LAPTOP-AB12.md').read_text(encoding='utf-8'), OTHER)
        review = (self.root / 'review-notes.md').read_text(encoding='utf-8').split('\n')
        self.assertEqual(len([l for l in review if '同期の競合コピー' in l]), 2)
        self.assertTrue(review[2].startswith('- 2026-11-29 [確認] 同期の競合コピー'))
        self.assertIn('- 2026-11-01 [確認] 古い — 未解決', review)
        # 統合できない種類は、両方残す
        self.assertTrue((self.root / 'profile' / 'likes (1).md').exists())
        self.assertEqual(report['unmerged'][0]['path'], 'profile/likes (1).md')
        # 2回目は何も起きない
        again = conflict_merge.run(self.root, date(2026, 11, 29), apply=True)
        self.assertEqual(again['summary'], {'merged': 0, 'unmerged': 1})

    def test_vault_check_recognizes_conflicts(self):
        report = vault_check.build(self.root, date(2026, 11, 29))
        self.assertNotIn('decisions-LAPTOP-AB12.md', report['root_extra'])
        paths = dict((c['path'], c['mergeable']) for c in report['conflict_copies'])
        self.assertEqual(paths, {'decisions-LAPTOP-AB12.md': True, 'diary/2026-11-28 (1).md': True, 'profile/likes (1).md': False})
        self.assertTrue(any(g['folder'] == '.' for g in report['duplicates']))

    def test_command_line(self):
        env = dict(os.environ, PYTHONUTF8='1', PYTHONIOENCODING='utf-8')
        result = subprocess.run([sys.executable, '-X', 'utf8', str(SCRIPTS / 'conflict_merge.py'), '--vault', str(self.root), '--apply',
                                 '--today', '2026-11-29'], stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env)
        self.assertEqual(result.returncode, 0, result.stderr.decode('utf-8', 'replace'))
        self.assertEqual(json.loads(result.stdout.decode('utf-8'))['summary']['merged'], 2)


if __name__ == '__main__':
    unittest.main()
