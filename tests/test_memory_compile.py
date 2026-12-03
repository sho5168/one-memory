"""memory_compile.py（AI 用の索引と要約を .agent/build/ に作る）の確認（標準ライブラリだけ）。"""
import json
import shutil
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SAMPLE = ROOT / 'examples' / 'sample-vault'
sys.path.insert(0, str(ROOT / 'scripts'))

import memory_compile  # noqa: E402

TODAY = date(2026, 11, 28)


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode('utf-8'))


class Compile(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.vault = Path(self.folder.name) / 'vault'
        shutil.copytree(str(SAMPLE), str(self.vault))

    def index(self):
        return json.loads((self.vault / '.agent' / 'build' / 'index.json').read_text(encoding='utf-8'))

    def build(self):
        result = memory_compile.compile_vault(self.vault, TODAY)
        self.assertTrue(result['ok'], result)
        return result

    def test_collects_decisions_theme_and_diary_lines(self):
        self.build()
        index = self.index()
        by_file = {}
        for atom in index['atoms']:
            by_file.setdefault(atom['file'], []).append(atom)
        self.assertEqual(len(by_file['decisions.md']), 8)
        self.assertEqual(by_file['decisions.md'][0]['date'], '2026-11-26')
        self.assertTrue(any('12時台に会議を入れない' in a['text'] for a in by_file['profile/preferences.md']))
        self.assertTrue(any(f.startswith('diary/2026-11-27') for f in by_file))
        diary = by_file['diary/2026-11-27.md'][0]
        self.assertEqual(diary['date'], '2026-11-27')
        self.assertEqual(len(diary['id']), 6)
        self.assertLessEqual(len(diary['text']), 160)
        self.assertEqual(index['version'], memory_compile.VERSION)
        self.assertEqual(len(index['lens']), len(index['atoms']))

    def test_decisions_month_folder_is_not_indexed(self):
        write(self.vault / 'decisions' / '2026-10.md', '# decisions 2026-10\n\n- 2026-10-01 [家] 置換済みの古い決定が月別ファイルにある（置換: ^abc123）\n')
        self.build()
        files = set(a['file'] for a in self.index()['atoms'])
        self.assertFalse(any(f.startswith('decisions/') for f in files), files)
        self.assertNotIn('置換済みの古い決定', (self.vault / '.agent' / 'build' / 'digest.md').read_text(encoding='utf-8'))

    def test_symlink_inside_vault_is_followed_and_outside_is_skipped(self):
        import os
        outside = Path(self.folder.name) / 'outside'
        write(outside / 'secret.md', '- 記憶フォルダの外にある秘密の行です\n')
        write(outside / 'secret2.md', '- 外のファイルへのリンクの行です\n')
        write(self.vault / 'work' / 'real-note.md', '- 記憶フォルダの中にある実体の行です\n')
        try:
            os.symlink(str(outside), str(self.vault / 'work' / 'link'))
            os.symlink(str(outside), str(self.vault / 'toplink'))
            os.symlink(str(outside / 'secret2.md'), str(self.vault / 'work' / 'filelink.md'))
            os.symlink(str(self.vault / 'work'), str(self.vault / 'alias'))
        except (OSError, NotImplementedError):
            self.skipTest('symlink を作れない環境')
        self.build()
        files = set(a['file'] for a in self.index()['atoms'])
        self.assertFalse(any('secret' in f or 'link' in f for f in files), files)
        self.assertIn('alias/real-note.md', files)
        self.assertIn('work/real-note.md', files)

    def test_symlink_cycles_do_not_hang(self):
        import os
        try:
            os.symlink(str(self.vault), str(self.vault / 'work' / 'loop'))
            os.symlink(str(self.vault / 'work'), str(self.vault / 'work' / 'self'))
            os.symlink(str(self.vault / 'work'), str(self.vault / 'a'))
            os.symlink(str(self.vault / 'a'), str(self.vault / 'work' / 'b'))
        except (OSError, NotImplementedError):
            self.skipTest('symlink を作れない環境')
        self.build()
        files = set(a['file'] for a in self.index()['atoms'])
        self.assertFalse(any('loop' in f or '/self/' in f for f in files), files)

    def test_table_header_rows_readmes_archive_and_dot_folders_are_skipped(self):
        write(self.vault / 'work' / 'table.md', '# 表\n\n| 項目 | 説明 |\n|---|---|\n| 見積の流れ | 先に範囲を決める |\n')
        write(self.vault / 'archive' / 'old.md', '- アーカイブの古い行はここにあるだけ\n')
        write(self.vault / '.agent' / 'x.md', '- 隠しフォルダの行は集めない\n')
        self.build()
        texts = [a['text'] for a in self.index()['atoms']]
        files = {a['file'] for a in self.index()['atoms']}
        self.assertIn('見積の流れ=先に範囲を決める', texts)
        self.assertNotIn('項目=説明', texts)
        self.assertFalse(any(f.startswith(('archive/', '.agent/')) for f in files))
        self.assertFalse(any(f.endswith('README.md') for f in files))

    def test_old_diary_lines_are_left_out(self):
        write(self.vault / 'diary' / '2026-09-01.md', '# 2026-09-01\n\n## ログ\n\n- 09:00〜09:10（開発）古い日記の行は索引に入れない\n')
        self.build()
        self.assertFalse(any(a['file'] == 'diary/2026-09-01.md' for a in self.index()['atoms']))

    def test_banned_word_lines_are_excluded(self):
        settings = self.vault / 'settings.md'
        text = settings.read_text(encoding='utf-8')
        self.assertNotIn('禁止語：', text)
        settings.write_text(text + '\n## 機密の扱い（confidentiality）\n\n- 禁止語：決裁, 山田\n', encoding='utf-8')
        self.build()
        texts = ' '.join(a['text'] for a in self.index()['atoms'])
        self.assertNotIn('決裁', texts)
        self.assertNotIn('山田', texts)
        digest = (self.vault / '.agent' / 'build' / 'digest.md').read_text(encoding='utf-8')
        self.assertNotIn('山田', digest)

    def test_unchanged_rebuild_does_not_rewrite(self):
        first = self.build()
        self.assertTrue(first['index_written'] and first['digest_written'])
        build = self.vault / '.agent' / 'build'
        before = {p.name: (p.read_bytes(), p.stat().st_mtime_ns) for p in build.iterdir()}
        second = self.build()
        self.assertFalse(second['index_written'] or second['digest_written'])
        after = {p.name: (p.read_bytes(), p.stat().st_mtime_ns) for p in build.iterdir()}
        self.assertEqual(before, after)
        write(self.vault / 'work' / 'learnings.md', (self.vault / 'work' / 'learnings.md').read_text(encoding='utf-8') + '- 新しい学びの行を足した\n')
        third = self.build()
        self.assertTrue(third['index_written'])

    def test_only_build_folder_is_written(self):
        before = {p.relative_to(self.vault).as_posix(): p.read_bytes() for p in self.vault.rglob('*') if p.is_file()}
        self.build()
        after = {p.relative_to(self.vault).as_posix(): p.read_bytes() for p in self.vault.rglob('*') if p.is_file()}
        for name, data in before.items():
            self.assertEqual(after[name], data, name)
        extra = set(after) - set(before)
        self.assertTrue(all(n.startswith('.agent/') for n in extra), extra)
        self.assertIn('.agent/build/index.json', extra)

    def test_digest_lists_files_and_is_capped(self):
        self.build()
        digest = (self.vault / '.agent' / 'build' / 'digest.md').read_text(encoding='utf-8')
        self.assertIn('profile/preferences.md', digest)
        self.assertIn('work/learnings.md', digest)
        self.assertLessEqual(len(digest), memory_compile.DIGEST_CAP + 100)
        for number in range(60):
            write(self.vault / 'work' / ('topic%02d.md' % number), '# テーマ%02d\n\n- 最初の行の内容がここに入る%02d\n- 二つ目の行\n' % (number, number))
        self.build()
        digest = (self.vault / '.agent' / 'build' / 'digest.md').read_text(encoding='utf-8')
        self.assertLessEqual(len(digest), memory_compile.DIGEST_CAP + 100)
        self.assertIn('ほか', digest)

    def test_terms(self):
        terms = memory_compile.terms_of('12時台に会議を入れない Python3 の API')
        self.assertIn('会議', terms)
        self.assertIn('python3', terms)
        self.assertIn('api', terms)
        self.assertNotIn('ない', terms)  # ひらがなだけの2文字は除く

    def test_never_raises_and_cli_exits_zero(self):
        self.assertFalse(memory_compile.compile_vault(self.vault / 'missing')['ok'])
        self.assertEqual(memory_compile.main(['--vault', str(self.vault / 'missing')]), 0)
        self.assertEqual(memory_compile.main(['--vault', str(self.vault)]), 0)


if __name__ == '__main__':
    unittest.main()
