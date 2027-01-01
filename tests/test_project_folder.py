"""案件のフォルダ（<業務フォルダ>/projects/<案件名>/ の context.md・goal.md・principles.md）の試験（標準ライブラリだけ）。

- project_folder.py: new（名前の検証・上書きしない・旧い1ファイルの写し）・list・--json の名札
- 移行の段 0005-project-folders（無いときだけ・何度でも同じ）と、新しい記憶フォルダの雛形
- recall_project.project_rules が、案件の rules.md・context.md を先に読む手順文であること
仮の HOME・設定・記憶フォルダだけを使い、本物の ~/.work-agent・~/.claude には触れない。
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / 'scripts'
SAMPLE = ROOT / 'examples' / 'sample-vault'
sys.path.insert(0, str(SCRIPTS))

import migrate  # noqa: E402
import project_folder  # noqa: E402
import recall_project  # noqa: E402
import setup  # noqa: E402
import upkeep_rules  # noqa: E402

README_TEMPLATE = (ROOT / 'templates' / 'folders' / 'projects' / 'README.md').read_text(encoding='utf-8')


class Base(unittest.TestCase):
    def setUp(self):
        self.base = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, str(self.base), True)
        self.home = self.base / 'home'
        self.home.mkdir()
        self.vault = self.base / 'vault'
        self.vault.mkdir()
        self.config = self.base / 'config.json'
        env = {'HOME': str(self.home), 'USERPROFILE': str(self.home), 'WORK_AGENT_CONFIG': str(self.config), 'WORK_AGENT_VAULT': str(self.vault),
               'CLAUDE_CONFIG_DIR': str(self.home / '.claude'), 'PYTHONUTF8': '1'}
        patcher = mock.patch.dict(os.environ, env)
        patcher.start()
        self.addCleanup(patcher.stop)
        for name in ('WORK_AGENT_MEMORY_BOOT', 'WORK_AGENT_HOST'):
            os.environ.pop(name, None)

    def cli(self, *args, expect=0):
        done = subprocess.run([sys.executable, '-B', '-X', 'utf8', str(SCRIPTS / 'project_folder.py')] + [str(a) for a in args],
                              capture_output=True, text=True, encoding='utf-8', env=dict(os.environ), timeout=120)
        self.assertEqual(done.returncode, expect, done.stderr)
        return done


class NewProject(Base):
    def test_creates_context_rules_and_readme_from_templates(self):
        result = project_folder.new_project(self.vault, '甲社の見積')
        folder = self.vault / 'work' / 'projects' / '甲社の見積'
        self.assertEqual(result['folder'], 'work/projects/甲社の見積')
        self.assertEqual((folder / 'context.md').read_text(encoding='utf-8'), (ROOT / 'templates' / 'project' / 'context.md').read_text(encoding='utf-8'))
        self.assertEqual((folder / 'principles.md').read_text(encoding='utf-8'), (ROOT / 'templates' / 'project' / 'principles.md').read_text(encoding='utf-8'))
        self.assertEqual((self.vault / 'work' / 'projects' / 'README.md').read_text(encoding='utf-8'), README_TEMPLATE)
        self.assertEqual(sorted(result['created']), sorted(['work/projects/README.md', 'work/projects/甲社の見積/context.md', 'work/projects/甲社の見積/goal.md', 'work/projects/甲社の見積/principles.md']))
        self.assertIsNone(result['copied_from'])
        for path in (folder / 'context.md', folder / 'goal.md', folder / 'principles.md'):
            self.assertNotIn(b'\r', path.read_bytes())

    def test_templates_have_unset_examples_only(self):
        for name in ('context.md', 'goal.md', 'principles.md'):
            text = (ROOT / 'templates' / 'project' / name).read_text(encoding='utf-8')
            bullets = [line for line in text.splitlines() if line.startswith('- ')]
            self.assertTrue(bullets)
            self.assertTrue(all(line.startswith('- （例') for line in bullets), name)

    def test_never_overwrites_existing_files(self):
        project_folder.new_project(self.vault, '甲')
        folder = self.vault / 'work' / 'projects' / '甲'
        (folder / 'principles.md').write_text('# 自分で書いた\n', encoding='utf-8')
        (folder / 'context.md').unlink()
        result = project_folder.new_project(self.vault, '甲')
        self.assertEqual((folder / 'principles.md').read_text(encoding='utf-8'), '# 自分で書いた\n')
        self.assertEqual(result['created'], ['work/projects/甲/context.md'])
        self.assertEqual(result['kept'], ['work/projects/甲/goal.md', 'work/projects/甲/principles.md'])
        again = project_folder.new_project(self.vault, '甲')
        self.assertEqual(again['created'], [])
        self.assertEqual(len(again['kept']), 3)

    def test_readme_is_not_overwritten(self):
        (self.vault / 'work' / 'projects').mkdir(parents=True)
        (self.vault / 'work' / 'projects' / 'README.md').write_text('自分の案内\n', encoding='utf-8')
        project_folder.new_project(self.vault, '乙')
        self.assertEqual((self.vault / 'work' / 'projects' / 'README.md').read_text(encoding='utf-8'), '自分の案内\n')

    def test_old_single_file_is_copied_not_moved(self):
        old = self.vault / 'work' / 'projects' / '丙.md'
        old.parent.mkdir(parents=True)
        old.write_bytes('# 丙\n- 2026-01-05 決定: Aにする\n'.replace('\n', '\r\n').encode('utf-8'))
        before = old.read_bytes()
        result = project_folder.new_project(self.vault, '丙')
        self.assertEqual(old.read_bytes(), before)
        self.assertEqual(result['copied_from'], 'work/projects/丙.md')
        context = (self.vault / 'work' / 'projects' / '丙' / 'context.md').read_text(encoding='utf-8')
        self.assertIn('## これまでのメモ（projects/丙.md から写した）', context)
        self.assertIn('- 2026-01-05 決定: Aにする', context)
        self.assertNotIn('\r', context)
        self.assertIn('旧い案件メモ', project_folder.describe_new(result))
        # 2回目は、context.md が既にあるので、二重に写さない
        again = project_folder.new_project(self.vault, '丙')
        self.assertIsNone(again['copied_from'])
        self.assertEqual(context.count('これまでのメモ'), 1)
        self.assertEqual((self.vault / 'work' / 'projects' / '丙' / 'context.md').read_text(encoding='utf-8'), context)

    def test_name_validation(self):
        bad = ['', '   ', '..', '.', 'a/b', 'a\\b', '../x', '.hidden', 'a..b', 'CON', 'con.txt', 'NUL', 'COM1', 'lpt9', 'a:b', 'a*b', 'a?b', 'a"b',
               'a<b', 'a|b', 'x\x00y', 'x\ny', '末尾のドット.', 'README', 'あ' * 81]
        for name in bad:
            with self.subTest(name=name):
                with self.assertRaises(project_folder.ProjectFolderError):
                    project_folder.new_project(self.vault, name)
        self.assertFalse((self.vault / 'work').exists(), '断った名前では、何も作らない')
        for name in ('案件A', '甲社 2026', 'client-1_v2', 'ａｂｃ', 'comx'):
            with self.subTest(name=name):
                self.assertEqual(project_folder.check_name(name), name)

    def test_uses_configured_business_folder(self):
        (self.vault / 'settings.md').write_text('## テーマ別フォルダの構成\n\n| 内容 | フォルダ | キー |\n|---|---|---|\n| 案件・業務 | jobs/ | business |\n', encoding='utf-8')
        result = project_folder.new_project(self.vault, '丁')
        self.assertEqual(result['folder'], 'jobs/projects/丁')
        self.assertTrue((self.vault / 'jobs' / 'projects' / '丁' / 'principles.md').is_file())

    def test_refuses_when_a_file_is_in_the_way(self):
        (self.vault / 'work').mkdir()
        (self.vault / 'work' / 'projects').write_text('x', encoding='utf-8')
        with self.assertRaises(project_folder.ProjectFolderError):
            project_folder.new_project(self.vault, '戊')

    def test_cli_new_and_json_and_friendly_errors(self):
        done = self.cli('new', '己', '--json')
        data = json.loads(done.stdout)
        self.assertEqual(data['contract'], 'project_folder/1')
        self.assertEqual(data['folder'], 'work/projects/己')
        text = self.cli('new', '庚').stdout
        self.assertIn('work/projects/庚/', text)
        failed = self.cli('new', '../x', expect=2)
        self.assertIn('エラー:', failed.stderr)
        self.assertNotIn('Traceback', failed.stderr)
        self.assertEqual(failed.stdout, '')
        self.assertFalse((self.vault / 'x').exists())

    def test_cli_without_a_vault_is_friendly(self):
        env = dict(os.environ)
        env.pop('WORK_AGENT_VAULT')
        done = subprocess.run([sys.executable, '-B', '-X', 'utf8', str(SCRIPTS / 'project_folder.py'), 'list'], capture_output=True, text=True,
                              encoding='utf-8', env=env, timeout=120)
        self.assertEqual(done.returncode, 2)
        self.assertNotIn('Traceback', done.stderr)


class ListProjects(Base):
    def test_lists_folders_and_old_single_files(self):
        project_folder.new_project(self.vault, '甲')
        (self.vault / 'work' / 'projects' / '甲' / 'principles.md').unlink()
        (self.vault / 'work' / 'projects' / '乙').mkdir()
        (self.vault / 'work' / 'projects' / '丙.md').write_text('# 丙\n', encoding='utf-8')
        (self.vault / 'work' / 'projects' / '.hidden').mkdir()
        data = json.loads(self.cli('list', '--json').stdout)
        self.assertEqual(data['contract'], 'project_folder/1')
        self.assertEqual((data['business'], data['folder']), ('work', 'work/projects'))
        by_name = {(p['name'], p['kind']): p for p in data['projects']}
        self.assertEqual(sorted(by_name), [('丙', 'note'), ('乙', 'folder'), ('甲', 'folder')])
        self.assertEqual((by_name[('甲', 'folder')]['context'], by_name[('甲', 'folder')]['principles']), (True, False))
        self.assertEqual((by_name[('乙', 'folder')]['context'], by_name[('乙', 'folder')]['principles']), (False, False))
        self.assertEqual(by_name[('丙', 'note')]['path'], 'work/projects/丙.md')
        self.assertNotIn('README', json.dumps(data, ensure_ascii=False))

    def test_empty_and_missing_folder(self):
        self.assertEqual(json.loads(self.cli('list', '--json').stdout)['projects'], [])
        self.assertIn('案件はまだありません', self.cli('list').stdout)

    def test_list_writes_nothing(self):
        self.cli('list')
        self.assertEqual(list(self.vault.iterdir()), [])


class StartersAndMigration(Base):
    def test_new_vault_gets_projects_readme(self):
        created, _ = setup.copy_starters(self.vault)
        self.assertIn('work/projects/README.md', created)
        self.assertEqual((self.vault / 'work' / 'projects' / 'README.md').read_text(encoding='utf-8'), README_TEMPLATE)
        self.assertTrue((self.vault / 'work' / 'README.md').is_file())
        self.assertIn('projects/', (self.vault / 'work' / 'README.md').read_text(encoding='utf-8'))
        again, _ = setup.copy_starters(self.vault)
        self.assertNotIn('work/projects/README.md', again)

    def make_old_vault(self):
        shutil.rmtree(str(self.vault), ignore_errors=True)
        shutil.copytree(str(SAMPLE), str(self.vault))
        shutil.rmtree(str(self.vault / 'work' / 'projects'), ignore_errors=True)
        self.config.write_text(json.dumps({'vault': str(self.vault)}), encoding='utf-8')

    def test_migration_creates_only_the_readme_and_only_when_missing(self):
        self.make_old_vault()
        before = {p.relative_to(self.vault).as_posix(): p.read_bytes() for p in self.vault.rglob('*') if p.is_file()}
        report = migrate.run(self.vault)
        self.assertTrue(report['ok'], report)
        self.assertIn('0005-project-folders', report['applied'])
        after = {p.relative_to(self.vault).as_posix(): p.read_bytes() for p in self.vault.rglob('*') if p.is_file()}
        added = sorted(set(after) - set(before))
        self.assertIn('work/projects/README.md', added)
        self.assertEqual(after['work/projects/README.md'].decode('utf-8'), README_TEMPLATE)
        self.assertEqual([p for p in added if not p.startswith('.agent/') and not p.startswith('archive/migrations/')], ['work/projects/README.md'])
        for name, data in before.items():
            if not name.startswith('.agent/'):
                self.assertEqual(after.get(name), data, name)
        again = migrate.run(self.vault)
        self.assertNotIn('0005-project-folders', again['applied'])

    def test_existing_readme_and_files_are_left_alone(self):
        self.make_old_vault()
        folder = self.vault / 'work' / 'projects'
        folder.mkdir(parents=True)
        (folder / 'README.md').write_text('自分の案内\n', encoding='utf-8')
        (folder / '旧.md').write_text('旧い案件メモ\n', encoding='utf-8')
        migrate.run(self.vault)
        self.assertEqual((folder / 'README.md').read_text(encoding='utf-8'), '自分の案内\n')
        self.assertEqual((folder / '旧.md').read_text(encoding='utf-8'), '旧い案件メモ\n')
        self.assertEqual(sorted(p.name for p in folder.iterdir()), ['README.md', '旧.md'])

    def test_existing_projects_folder_without_readme_gets_one(self):
        self.make_old_vault()
        folder = self.vault / 'work' / 'projects'
        (folder / '甲').mkdir(parents=True)
        (folder / '甲' / 'rules.md').write_text('自分の決まり\n', encoding='utf-8')
        migrate.run(self.vault)
        self.assertEqual((folder / 'README.md').read_text(encoding='utf-8'), README_TEMPLATE)
        self.assertEqual((folder / '甲' / 'rules.md').read_text(encoding='utf-8'), '自分の決まり\n')

    def test_no_business_folder_means_nothing_is_created(self):
        self.make_old_vault()
        shutil.rmtree(str(self.vault / 'work'))
        report = migrate.run(self.vault)
        self.assertNotIn('0005-project-folders', report['applied'])
        self.assertFalse((self.vault / 'work').exists())

    def test_dry_run_writes_nothing(self):
        self.make_old_vault()
        migrate.run(self.vault)   # 印などを先に作る
        shutil.rmtree(str(self.vault / 'work' / 'projects'), ignore_errors=True)
        report = migrate.run(self.vault, dry_run=True)
        self.assertEqual([s['id'] for s in report['pending']], ['0005-project-folders'])
        self.assertFalse((self.vault / 'work' / 'projects').exists())

    def test_rule_is_registered_for_this_plugin(self):
        self.assertIn('project-folders-readme-created', upkeep_rules.rule_ids())
        ids = [r['id'] for r in upkeep_rules.for_plugin(upkeep_rules.VAULT_FILE_RULES, 'one-memory')]
        self.assertIn('project-folders-readme-created', ids)


class ProjectRules(Base):
    def test_project_rules_mentions_rules_context_and_the_list_tool(self):
        text = recall_project.project_rules()
        self.assertTrue(text.startswith('案件が特定できたら'))
        for word in ('principles.md', 'goal.md', 'rules.md', 'context.md', 'project_folder.py', 'recall_project.py'):
            self.assertIn(word, text)
        self.assertEqual(recall_project.CONTRACT, 'recall_project/1')


if __name__ == '__main__':
    unittest.main()
