"""公式一覧の検証に合わせた配置の点検（標準ライブラリだけ）。

- プラグインに Claude Code の command 型フックを置かない。追加プラグイン（plugins/）も作らない
- HTML ファイルと、scripts/ の日本語のファイル名を置かない
"""
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = str(ROOT / 'scripts')


def tracked_or_present(folder):
    return [p for p in folder.rglob('*') if p.is_file() and '__pycache__' not in p.parts]


class Layout(unittest.TestCase):
    def test_claude_hooks_file_and_other_entrance_hooks_exist(self):
        for relative in ('hooks/hooks.json', 'hooks/codex.json', 'hooks/cursor.json', 'hooks.json'):
            self.assertTrue((ROOT / relative).is_file(), relative)

    def test_no_plugins_folder_and_single_marketplace_entry(self):
        self.assertFalse((ROOT / 'plugins').exists())
        market = json.loads((ROOT / '.claude-plugin' / 'marketplace.json').read_text(encoding='utf-8'))
        self.assertEqual([p['name'] for p in market['plugins']], ['one-memory'])
        self.assertEqual(market['plugins'][0]['source'], './')
        main = json.loads((ROOT / '.claude-plugin' / 'plugin.json').read_text(encoding='utf-8'))
        self.assertEqual(market['plugins'][0]['version'], main['version'])

    def test_no_html_files_in_the_plugin(self):
        found = [str(p.relative_to(ROOT)) for p in ROOT.rglob('*') if p.is_file() and p.suffix.lower() in ('.html', '.htm')
                 and '.git' not in p.relative_to(ROOT).parts]
        self.assertEqual(found, [])

    def test_scripts_have_ascii_names_only(self):
        for path in tracked_or_present(ROOT / 'scripts'):
            with self.subTest(path=str(path.relative_to(ROOT))):
                self.assertTrue(str(path.relative_to(ROOT)).isascii())

    def test_memory_engine_scripts_exist_and_other_features_are_absent(self):
        for name in ('memory_boot.py', 'memory_append.py', 'diary_backfill.py', 'vault_check.py', 'decisions_rollover.py',
                     'conflict_merge.py', 'setup.py', 'doctor.py'):
            self.assertTrue((ROOT / 'scripts' / name).is_file(), name)
        for name in ('study_log.py', 'quiz.py', 'quiz_page.py', 'task_board.py', 'task_memory.py',
                     'ai_usage.py', 'growth_report.py', 'agent_workflow.py', 'work_records.py'):
            self.assertFalse((ROOT / 'scripts' / name).exists(), name)

    def test_no_japanese_in_file_or_folder_names(self):
        found = [str(p.relative_to(ROOT)) for p in ROOT.rglob('*')
                 if '.git' not in p.relative_to(ROOT).parts and not str(p.relative_to(ROOT)).isascii()]
        self.assertEqual(found, [])


if __name__ == '__main__':
    unittest.main()
