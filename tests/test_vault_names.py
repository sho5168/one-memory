"""既存の記憶フォルダの実名（設定ファイルの「起点ファイルの実名」「テーマ別フォルダの構成」）に従うことの点検（標準ライブラリだけ）。"""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / 'scripts'
sys.path.insert(0, str(SCRIPTS))

import vault_names  # noqa: E402

SETTINGS = """# 設定

## 起点ファイルの実名

| 役割 | 実名 |
|---|---|
| 目次 | memory.md（作り方は memory-index） |
| 決定ログ | 覚えたこと.md |
| 確認メモ | 整理メモ.md |
| 目標 | （例）goal.md |
| 日記フォルダ | 日記/ |
| アーカイブフォルダ | アーカイブ/（終わったもの） |

## テーマ別フォルダの構成

| 内容 | 置く先 |
|---|---|
| 仕事の進め方・好み・関わる人 | Personal/ |
| 仕事 | Work/ |
| 資産 | 投資/ |
"""


def run(script, args, env_extra, stdin=''):
    env = dict(os.environ, PYTHONUTF8='1', PYTHONIOENCODING='utf-8')
    env.pop('WORK_AGENT_VAULT', None)
    env.pop('WORK_AGENT_MEMORY_BOOT', None)
    env.update(env_extra)
    return subprocess.run([sys.executable, '-X', 'utf8', str(SCRIPTS / script)] + list(args), input=stdin.encode('utf-8'),
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env, cwd=str(ROOT), timeout=120)


def snapshot(root):
    return sorted(str(p.relative_to(root)) for p in root.rglob('*'))


class Parser(unittest.TestCase):
    def test_reads_names_with_notes_and_folders(self):
        names = vault_names.parse(SETTINGS)
        self.assertEqual(names['index'], 'memory.md')
        self.assertEqual(names['decisions'], '覚えたこと.md')
        self.assertEqual(names['review'], '整理メモ.md')
        self.assertEqual(names['diary'], '日記')
        self.assertEqual(names['archive'], 'アーカイブ')
        self.assertEqual(names['themes'], ['Personal', 'Work', '投資'])
        self.assertEqual(vault_names.theme_hint(names), 'Personal/')

    def test_example_cells_and_missing_fall_back_to_defaults(self):
        names = vault_names.parse(SETTINGS)
        self.assertEqual(names['goal'], 'goal.md')  # （例 は未設定
        empty = vault_names.parse('')
        self.assertEqual(empty, dict(empty, **vault_names.defaults()))
        self.assertEqual(empty['diary'], 'diary')
        self.assertFalse(empty['has_theme_table'])
        self.assertEqual(vault_names.theme_hint(empty), 'profile/')

    def test_load_without_settings_file(self):
        with tempfile.TemporaryDirectory() as folder:
            names = vault_names.load(Path(folder))
            self.assertIsNone(names['settings_file'])
            self.assertEqual(names['index'], 'index.md')


class ExistingVault(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.base = Path(self.folder.name)
        self.vault = self.base / 'v'
        self.vault.mkdir()
        (self.vault / 'settings.md').write_text(SETTINGS, encoding='utf-8')
        (self.vault / 'memory.md').write_text('# 目次\n', encoding='utf-8')
        (self.vault / '日記').mkdir()
        (self.vault / 'Personal').mkdir()
        (self.vault / 'Work').mkdir()
        self.config = self.base / 'cfg' / 'config.json'
        self.env = {'WORK_AGENT_CONFIG': str(self.config)}

    def tearDown(self):
        self.folder.cleanup()

    def test_dry_run_writes_nothing(self):
        before = snapshot(self.vault)
        done = run('setup.py', ['--vault', str(self.vault), '--yes', '--dry-run'], self.env)
        out = done.stdout.decode('utf-8')
        self.assertEqual(done.returncode, 0, done.stderr.decode('utf-8', 'replace'))
        self.assertIn('既存の記憶フォルダを見つけました。設定の実名に従い、足りないものだけ作ります', out)
        self.assertIn('覚えたこと.md', out)
        self.assertEqual(snapshot(self.vault), before)
        self.assertFalse(self.config.exists())

    def test_setup_creates_only_missing_real_named_items(self):
        done = run('setup.py', ['--vault', str(self.vault), '--yes'], self.env)
        self.assertEqual(done.returncode, 0, done.stderr.decode('utf-8', 'replace'))
        v = self.vault
        for name in ('覚えたこと.md', '整理メモ.md', 'goal.md'):
            self.assertTrue((v / name).is_file(), name)
        self.assertEqual((v / 'memory.md').read_text(encoding='utf-8'), '# 目次\n')
        for name in ('index.md', 'decisions.md', 'review-notes.md', 'diary', 'profile', 'work', 'research',
                     'archive'):
            self.assertNotIn(name, os.listdir(str(v)), name)  # 大文字小文字を区別しない Windows でも Work/ と work を分ける
        self.assertFalse((v / 'アーカイブ').exists())  # 退避用のフォルダは作らない
        self.assertTrue((v / '投資').is_dir())
        self.assertFalse(list((v / '日記').glob('*.md')))  # 既存の日記フォルダに例を足さない
        again = run('setup.py', ['--vault', str(self.vault), '--yes'], self.env)
        self.assertIn('作るものはありません', again.stdout.decode('utf-8'))

    def test_declining_creates_nothing(self):
        before = snapshot(self.vault)
        done = run('setup.py', ['--vault', str(self.vault)], self.env, stdin='n\nclaude-code\nn\nn\n')
        self.assertEqual(snapshot(self.vault), before, done.stdout.decode('utf-8'))

    def test_new_empty_folder_keeps_default_behavior(self):
        fresh = self.base / 'fresh'
        fresh.mkdir()
        done = run('setup.py', ['--vault', str(fresh), '--yes'], self.env)
        self.assertEqual(done.returncode, 0, done.stderr.decode('utf-8', 'replace'))
        for name in ('index.md', 'decisions.md', 'review-notes.md', 'goal.md', 'settings.md', 'diary', 'profile'):
            self.assertTrue((fresh / name).exists(), name)
        self.assertFalse((fresh / 'archive').exists())

    def real_vault(self):
        run('setup.py', ['--vault', str(self.vault), '--yes'], self.env)
        decisions = self.vault / '覚えたこと.md'
        decisions.write_text(decisions.read_text(encoding='utf-8') + '- 2026-11-20 [生活] 新しい決定です（本人）\n', encoding='utf-8')

    def test_memory_boot_uses_real_names(self):
        self.real_vault()
        done = run('memory_boot.py', ['--print'], dict(self.env, WORK_AGENT_VAULT=str(self.vault)))
        text = done.stdout.decode('utf-8')
        self.assertIn('覚えたこと.md の先頭', text)
        self.assertIn('新しい決定です', text)
        self.assertIn('日記/YYYY/MM/YYYY-MM-DD.md', text)
        self.assertIn('目次（memory.md）', text)
        self.assertIn('Personal/', text)
        self.assertNotIn('decisions.md の先頭', text)
        self.assertNotIn('profile/', text)

    def test_doctor_passes_with_real_names(self):
        self.real_vault()
        done = run('doctor.py', ['--json'], self.env)
        items = dict((i['key'], i) for i in json.loads(done.stdout.decode('utf-8'))['items'])
        self.assertTrue(items['starters']['ok'], items['starters'])
        self.assertIn('覚えたこと.md', items['starters']['detail'])
        (self.vault / 'memory.md').unlink()
        items = dict((i['key'], i) for i in json.loads(run('doctor.py', ['--json'], self.env).stdout.decode('utf-8'))['items'])
        self.assertFalse(items['starters']['ok'])
        self.assertIn('memory.md', items['starters']['detail'])

    def test_diary_backfill_reads_real_diary_folder(self):
        import diary_backfill
        from datetime import date
        diary_backfill.sessions_of_day = lambda *a, **k: ([], [])
        (self.vault / '日記' / '2026-11-20.md').write_text('# x\n\n## ログ\n', encoding='utf-8')
        report = diary_backfill.build(date(2026, 11, 20), vault=self.vault, host='claude-code')
        self.assertTrue(report['diary_exists'])
        self.assertEqual(Path(report['diary']).parts[-2:], ('日記', '2026-11-20.md'))


class PathSafety(unittest.TestCase):
    def test_unsafe_names_fall_back_to_defaults(self):
        for bad in ('../../x.md', 'a/../../x.md', 'C:/evil/x.md', 'a\\b.md', './x.md'):
            self.assertIsNone(vault_names.first_path(bad), bad)
        for bad in ('../out/', '//', '/', 'C:/evil/', 'a/../../b/', 'x\\y/'):
            self.assertIsNone(vault_names.first_path(bad, folder=True), bad)
        self.assertEqual(vault_names.first_path('sub/memory.md'), 'sub/memory.md')
        self.assertEqual(vault_names.first_path('Notes/Inner/', folder=True), 'Notes/Inner')

    def test_leading_slash_is_vault_relative(self):
        # 先頭の / は「記憶フォルダの直下から」の書き方。絶対パスとしては扱わず、/ を外して読む
        self.assertEqual(vault_names.first_path('/日記/', folder=True), '日記')
        self.assertEqual(vault_names.first_path('/sub/memory.md'), 'sub/memory.md')
        self.assertEqual(vault_names.all_folders('/仕事/ /趣味/'), ['仕事', '趣味'])
        self.assertEqual(vault_names.all_folders('//仕事/'), ['仕事'])
        self.assertIsNone(vault_names.first_path('/', folder=True))
        self.assertIsNone(vault_names.first_path('//', folder=True))
        self.assertEqual(vault_names.all_folders('/ //'), [])
        self.assertIsNone(vault_names.first_path('/../x.md'))
        self.assertIsNone(vault_names.first_path('/C:/x/', folder=True))

    def test_parse_ignores_unsafe_rows_and_themes(self):
        text = ('## 起点ファイルの実名\n\n| 役割 | 実名 |\n|---|---|\n| 決定ログ | ../../escape.md |\n| 目次 | C:/etc/passwd.md |\n'
                '| 日記フォルダ | ../diary/ |\n| 確認メモ | ok/メモ.md |\n\n'
                '## テーマ別フォルダの構成\n\n| 内容 | 置く先 |\n|---|---|\n| 仕事 | ../Work/ ・ Safe/ |\n')
        names = vault_names.parse(text)
        self.assertEqual((names['decisions'], names['index'], names['diary']), ('decisions.md', 'index.md', 'diary'))
        self.assertEqual(names['review'], 'ok/メモ.md')
        self.assertEqual(names['themes'], ['Safe'])
        self.assertNotIn('decisions', names['declared'])

    def test_inside_rejects_escape_including_symlink(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder) / 'vault'
            outside = Path(folder) / 'outside'
            root.mkdir()
            outside.mkdir()
            self.assertEqual(vault_names.inside(root, 'a', 'b.md'), root / 'a' / 'b.md')
            with self.assertRaises(ValueError):
                vault_names.inside(root, '../outside/x.md')
            with self.assertRaises(ValueError):
                vault_names.inside(root, '/etc/passwd')
            try:
                os.symlink(str(outside), str(root / 'link'))
            except (OSError, NotImplementedError):
                return
            with self.assertRaises(ValueError):
                vault_names.inside(root, 'link', 'x.md')

    def test_writers_refuse_symlink_escape(self):
        import memory_append
        from datetime import date
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder) / 'vault'
            outside = Path(folder) / 'outside'
            root.mkdir()
            outside.mkdir()
            try:
                os.symlink(str(outside), str(root / 'diary'))
            except (OSError, NotImplementedError):
                self.skipTest('symlink を作れない環境')
            with self.assertRaises(ValueError):
                memory_append.append_log(root, 'x — y', '09:00', date(2026, 11, 28))
            self.assertEqual(list(outside.iterdir()), [])


def themes_text(table):
    return '# 設定\n\n## テーマ別フォルダの構成\n\n' + table + '\n'


class ThemeKeys(unittest.TestCase):
    def test_two_columns_have_no_keys_and_keep_rows(self):
        names = vault_names.parse(themes_text('| 内容 | 置く先 |\n|---|---|\n| 仕事の進め方・好み・関わる人 | profile/ |\n| 仕事・案件 | work/ |'))
        self.assertEqual(names['theme_keys'], {})
        self.assertEqual(names['theme_rows'], [('仕事の進め方・好み・関わる人', ['profile']), ('仕事・案件', ['work'])])
        self.assertIsNone(vault_names.folder_for_key(names, 'profile'))
        self.assertEqual(vault_names.theme_hint(names), 'profile/')

    def test_three_columns(self):
        names = vault_names.parse(themes_text('| 内容 | 置く先 | キー |\n|---|---|---|\n| 仕事の進め方・好み | Me/ | profile |\n| 仕事・案件 | Biz/ | business |\n| 調べもの | R/ | research |'))
        self.assertEqual(names['theme_keys'], {'profile': ['Me'], 'business': ['Biz'], 'research': ['R']})
        self.assertEqual(names['theme_rows'][0], ('仕事の進め方・好み', ['Me']))
        self.assertEqual(vault_names.folder_for_key(names, 'business'), 'Biz')
        self.assertEqual(vault_names.folder_for_key(names, 'Business'), 'Biz')
        self.assertIsNone(vault_names.folder_for_key(names, 'nothing'))
        self.assertEqual(names['themes'], ['Me', 'Biz', 'R'])

    def test_english_header_and_empty_and_mixed_keys(self):
        names = vault_names.parse(themes_text('| label | folder | key |\n|---|---|---|\n| 仕事の進め方 | Work/ | `profile` |\n| 趣味 | Hobby/ |  |\n| 旅 | Trip/ |\n| 学び | Study/ | research |'))
        self.assertEqual(names['theme_keys'], {'profile': ['Work'], 'research': ['Study']})
        self.assertEqual([r[1] for r in names['theme_rows']], [['Work'], ['Hobby'], ['Trip'], ['Study']])
        self.assertEqual(vault_names.theme_hint(names), 'Work/')   # ラベル「仕事」より、キー profile が先

    def test_key_not_in_third_position(self):
        names = vault_names.parse(themes_text('| 内容 | キー | 置く先 |\n|---|---|---|\n| 仕事 | business | Biz/ |'))
        self.assertEqual(names['theme_keys'], {})   # 置く先は2列目（先頭の2列の形を前提にする）
        self.assertEqual(names['theme_rows'], [])

    def test_no_table_gives_empty_keys(self):
        names = vault_names.parse('')
        self.assertEqual(names['theme_keys'], {})
        self.assertIsNone(vault_names.folder_for_key(names, 'profile'))

    def test_template_has_key_column(self):
        for relative in ('templates/settings.md', 'examples/sample-vault/settings.md'):
            names = vault_names.parse((ROOT / relative).read_text(encoding='utf-8'))
            self.assertEqual(names['theme_keys'], {'profile': ['profile'], 'business': ['work'], 'research': ['research']}, relative)
            self.assertEqual(vault_names.folder_for_key(names, 'business'), 'work')
            self.assertEqual(len(names['theme_rows']), 3)


if __name__ == '__main__':
    unittest.main()
