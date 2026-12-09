"""移行の段 0002-theme-keys（設定の表に「キー」の列を足す）の点検（標準ライブラリだけ）。

- 見本の記憶フォルダ（tests/fixtures/vaults/*）を一時フォルダへ写して行う。実際の記憶フォルダ・~/.claude には触れない。
- 表の行以外の文字（行末の改行も）は変えないこと、元のセルが残ること、2回目は何もしないこと、控えがあることを確かめる。
"""
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / 'scripts'
FIXTURES = ROOT / 'tests' / 'fixtures' / 'vaults'
sys.path.insert(0, str(SCRIPTS))

import migrate  # noqa: E402
import vault_format  # noqa: E402
import vault_names  # noqa: E402

STEP = '0002-theme-keys'


def table_lines(text):
    """「テーマ別フォルダの構成」の表の行の番号の集合。"""
    found, inside = set(), False
    for index, line in enumerate(text.split('\n')):
        if line.startswith('## '):
            inside = line[3:].strip().startswith('テーマ別フォルダの構成')
        elif inside and line.strip().startswith('|'):
            found.add(index)
    return found


def cells(line):
    return [c.strip() for c in line.strip().strip('|').split('|')]


class Base(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.vault = Path(self.folder.name) / 'vault'

    def settings(self, text, name='settings.md', newline=None):
        self.vault.mkdir(parents=True, exist_ok=True)
        data = text.encode('utf-8')
        if newline:
            data = text.replace('\n', newline).encode('utf-8')
        (self.vault / name).write_bytes(data)
        return self.vault / name


class Fixtures(Base):
    def test_every_fixture(self):
        for fixture in sorted(p for p in FIXTURES.iterdir() if p.is_dir()):
            with self.subTest(version=fixture.name):
                shutil.rmtree(str(self.vault), ignore_errors=True)
                shutil.copytree(str(fixture), str(self.vault))
                path = self.vault / 'settings.md'
                before = path.read_bytes().decode('utf-8')
                self.assertEqual(vault_names.parse(before)['theme_keys'], {})
                self.assertIn(STEP, [s.id for s in migrate.plan(self.vault)])

                report = migrate.run(self.vault)
                self.assertTrue(report['ok'], report)
                self.assertIn(STEP, report['applied'])
                self.assertEqual(vault_format.read_format(self.vault), 1)
                self.assertTrue(any(b.endswith('settings.md') for b in report['backups']), report['backups'])
                backup = self.vault / [b for b in report['backups'] if b.endswith('settings.md')][0]
                self.assertEqual(backup.read_bytes().decode('utf-8'), before)

                after = path.read_bytes().decode('utf-8')
                names = vault_names.parse(after)
                self.assertEqual(names['theme_keys'], {'profile': ['profile'], 'business': ['work'], 'research': ['research']})
                self.assertEqual(vault_names.folder_for_key(names, 'business'), 'work')
                renamed = migrate.rename_settings_labels(before) or before   # 段 0003 が旧い欄の名前を直す（行の数・位置は同じ）
                old_lines, new_lines = renamed.split('\n'), after.split('\n')
                self.assertEqual(len(old_lines), len(new_lines))
                rows = table_lines(before)
                self.assertTrue(rows)
                for index, (old, new) in enumerate(zip(old_lines, new_lines)):
                    if index in rows:
                        self.assertEqual(cells(new)[:len(cells(old))], cells(old))
                        self.assertEqual(len(cells(new)), len(cells(old)) + 1)
                    else:
                        self.assertEqual(old, new)
                self.assertEqual(names['theme_rows'], vault_names.parse(before)['theme_rows'])

                again = migrate.run(self.vault)
                self.assertEqual(again['applied'], [])
                self.assertEqual(again['pending'], [])
                self.assertEqual(path.read_bytes().decode('utf-8'), after)


CUSTOM = """# 設定

## テーマ別フォルダの構成

| 内容 | 置く先 |
|:--|:--|
| ご本人の好みと進め方 | Me/ |
| お客さんの案件 | Clients/ |
| 趣味 | Hobby/ |
| 調べもの・研究 | `Study/` |
| 仕事の記録 | Log/ |
| メモ（例）あとで書く |  |

## 次の節

| a | b |
|---|---|
| 1 | 2 |
"""


class Custom(Base):
    def test_custom_labels_and_folders(self):
        path = self.settings(CUSTOM)
        report = migrate.run(self.vault)
        self.assertIn(STEP, report['applied'])
        text = path.read_text(encoding='utf-8')
        names = vault_names.parse(text)
        self.assertEqual(names['theme_keys'], {'profile': ['Me'], 'business': ['Clients'], 'research': ['Study']})
        self.assertIn('| 趣味 | Hobby/ | |', text)       # 決められないものは空
        self.assertIn('| 仕事の記録 | Log/ | |', text)    # business がすでにあるので「仕事」だけでは決めない
        self.assertIn('|:--|:--|---|', text)
        self.assertTrue(text.endswith('| 1 | 2 |\n'))
        self.assertIn('## 次の節\n\n| a | b |\n|---|---|\n| 1 | 2 |\n', text)   # 別の表は変えない

    def test_work_label_alone_becomes_business_when_no_other(self):
        self.settings('## テーマ別フォルダの構成\n\n| 内容 | 置く先 |\n|---|---|\n| 仕事 | Job/ |\n| 趣味 | Fun/ |\n')
        migrate.run(self.vault)
        names = vault_names.load(self.vault)
        self.assertEqual(vault_names.folder_for_key(names, 'business'), 'Job')
        self.assertNotIn('Fun', sum(names['theme_keys'].values(), []))

    def test_legacy_file_name_and_no_trailing_pipe(self):
        path = self.settings('## テーマ別フォルダの構成\n| 内容 | 置く先\n|---|---\n| 調べもの | research/\n', name='設定.md')
        migrate.run(self.vault)
        self.assertEqual(path.read_text(encoding='utf-8'), '## テーマ別フォルダの構成\n| 内容 | 置く先 | キー\n|---|---|---\n| 調べもの | research/ | research\n')

    def test_crlf_stays_crlf(self):
        path = self.settings(CUSTOM, newline='\r\n')
        migrate.run(self.vault)
        data = path.read_bytes()
        self.assertEqual(data.count(b'\n'), data.count(b'\r\n'))
        self.assertEqual(data.count(b'\r\n'), CUSTOM.count('\n'))
        self.assertIn(b'| \xe3\x82\xad\xe3\x83\xbc |\r\n', data)
        self.assertEqual(vault_names.parse(data.decode('utf-8'))['theme_keys']['profile'], ['Me'])
        before = len(data)
        migrate.run(self.vault)
        self.assertEqual(len(path.read_bytes()), before)

    def test_bom_is_kept(self):
        path = self.settings('﻿## テーマ別フォルダの構成\n\n| 内容 | 置く先 |\n|---|---|\n| 本人 | profile/ |\n')
        migrate.run(self.vault)
        self.assertTrue(path.read_bytes().startswith(b'\xef\xbb\xbf'))
        self.assertEqual(vault_names.load(self.vault)['theme_keys'], {'profile': ['profile']})


class NotNeeded(Base):
    def ids(self):
        return [s.id for s in migrate.plan(self.vault)]

    def test_missing_settings(self):
        self.vault.mkdir()
        self.assertNotIn(STEP, self.ids())

    def test_no_table(self):
        self.settings('# 設定\n\n## テーマ別フォルダの構成\n\n表はまだありません。\n')
        self.assertNotIn(STEP, self.ids())
        report = migrate.run(self.vault)
        self.assertNotIn(STEP, report['applied'])

    def test_already_has_key_column(self):
        self.settings('## テーマ別フォルダの構成\n\n| 内容 | 置く先 | key |\n|---|---|---|\n| 好み | P/ | profile |\n')
        self.assertNotIn(STEP, self.ids())

    def test_additive_step_does_not_change_format_and_runs_at_current(self):
        self.settings('## テーマ別フォルダの構成\n\n| 内容 | 置く先 |\n|---|---|\n| 好み | P/ |\n')
        vault_format.write_marker(self.vault, 1)
        self.assertEqual(self.ids(), [STEP])
        report = migrate.run(self.vault)
        self.assertEqual(report['applied'], [STEP])
        self.assertEqual(vault_format.read_format(self.vault), 1)
        self.assertEqual(vault_format.FORMAT, 1)

    def test_newer_format_is_left_alone(self):
        path = self.settings('## テーマ別フォルダの構成\n\n| 内容 | 置く先 |\n|---|---|\n| 好み | P/ |\n')
        before = path.read_bytes()
        (self.vault / '.agent').mkdir()
        (self.vault / '.agent' / 'format.json').write_text('{"format": 9, "written_by": "future"}', encoding='utf-8')
        self.assertEqual(self.ids(), [])
        migrate.run(self.vault)
        self.assertEqual(path.read_bytes(), before)


if __name__ == '__main__':
    unittest.main()
