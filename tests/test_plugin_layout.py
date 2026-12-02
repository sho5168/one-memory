"""公式一覧の検証に合わせた配置の点検（標準ライブラリだけ）。

- プラグインに Claude Code の command 型フックを置かない。追加プラグイン（plugins/）も作らない
- 会話の始めの自動読み込みは、setup.py が利用者の Claude 設定（settings.json）に登録する（何度でも同じ・他の設定は残す・外せる）
- HTML ファイルと、scripts/ の日本語のファイル名を置かない
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LAUNCHER = ROOT / 'scripts' / 'boot_launcher.py'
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
        self.assertEqual([p['name'] for p in market['plugins']], ['agent-memory-dreaming'])
        self.assertEqual(market['plugins'][0]['source'], './')
        main = json.loads((ROOT / '.claude-plugin' / 'plugin.json').read_text(encoding='utf-8'))
        self.assertEqual(market['plugins'][0]['version'], main['version'])

    def test_no_html_files_in_the_plugin(self):
        found = [str(p.relative_to(ROOT)) for p in ROOT.rglob('*') if p.is_file() and p.suffix.lower() in ('.html', '.htm')
                 and not {'.git', 'node_modules'}.intersection(p.relative_to(ROOT).parts)]
        self.assertEqual(found, [])

    def test_scripts_have_ascii_names_only(self):
        for path in tracked_or_present(ROOT / 'scripts'):
            with self.subTest(path=str(path.relative_to(ROOT))):
                self.assertTrue(str(path.relative_to(ROOT)).isascii())

    def test_memory_engine_scripts_exist_and_other_features_are_absent(self):
        for name in ('memory_boot.py', 'memory_append.py', 'diary_backfill.py', 'vault_check.py', 'decisions_rollover.py',
                     'conflict_merge.py', 'setup.py', 'doctor.py'):
            self.assertTrue((ROOT / 'scripts' / name).is_file(), name)
        for name in ('study_log.py', 'quiz.py', 'quiz_page.py', 'task_board.py', 'task_board_page.py', 'task_memory.py',
                     'ai_usage.py', 'news_freshness.py', 'growth_report.py', 'agent_workflow.py', 'work_records.py'):
            self.assertFalse((ROOT / 'scripts' / name).exists(), name)

    def test_no_japanese_in_file_or_folder_names(self):
        found = [str(p.relative_to(ROOT)) for p in ROOT.rglob('*')
                 if not {'.git', 'node_modules'}.intersection(p.relative_to(ROOT).parts) and not str(p.relative_to(ROOT)).isascii()]
        self.assertEqual(found, [])


class Launcher(unittest.TestCase):
    def run_boot(self, env_extra, stdin=b'', script=None):
        env = dict(os.environ)
        for key in ('WORK_AGENT_ROOT', 'CLAUDE_CONFIG_DIR'):
            env.pop(key, None)
        env.update(env_extra)
        return subprocess.run([sys.executable, '-X', 'utf8', str(script or LAUNCHER)], input=stdin,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env, timeout=30)

    def test_exits_zero_silently_when_main_plugin_not_found(self):
        with tempfile.TemporaryDirectory() as tmp:
            done = self.run_boot({'CLAUDE_CONFIG_DIR': tmp, 'HOME': tmp, 'USERPROFILE': tmp})
        self.assertEqual(done.returncode, 0)
        self.assertEqual(done.stdout, b'')

    def test_silent_when_plugin_has_its_own_hook(self):
        done = self.run_boot({'WORK_AGENT_ROOT': str(ROOT), 'WORK_AGENT_VAULT': '', 'WORK_AGENT_MEMORY_BOOT': '0'},
                             stdin=json.dumps({'hook_event_name': 'SessionStart'}).encode('utf-8'))
        self.assertEqual(done.returncode, 0)
        self.assertEqual(done.stdout, b'')  # hooks/hooks.json があるので、二重に出さない

    def test_passes_through_main_plugin_output_via_env_root(self):
        done = self.run_boot({'WORK_AGENT_FORCE_LAUNCHER': '1', 'WORK_AGENT_ROOT': str(ROOT), 'WORK_AGENT_VAULT': '', 'WORK_AGENT_MEMORY_BOOT': '0'},
                             stdin=json.dumps({'hook_event_name': 'SessionStart'}).encode('utf-8'))
        self.assertEqual(done.returncode, 0)
        out = json.loads(done.stdout.decode('utf-8'))
        self.assertEqual(out['hookSpecificOutput']['hookEventName'], 'SessionStart')

    def test_finds_newest_cached_version(self):
        with tempfile.TemporaryDirectory() as tmp:
            for version, text in (('0.9.0', 'old'), ('0.10.0', 'new')):
                scripts = Path(tmp) / 'plugins' / 'cache' / 'mk' / 'agent-memory-dreaming' / version / 'scripts'
                scripts.mkdir(parents=True)
                (scripts / 'memory_boot.py').write_text('print(%r)\n' % text, encoding='utf-8')
            done = self.run_boot({'CLAUDE_CONFIG_DIR': tmp})
        self.assertEqual(done.returncode, 0)
        self.assertEqual(done.stdout.decode('utf-8').strip(), 'new')

    def test_finds_marketplace_checkout_only_when_it_is_the_main_plugin(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp) / 'plugins' / 'marketplaces'
            for folder, name, text in (('a', 'other', 'wrong'), ('b', 'agent-memory-dreaming', 'right')):
                (base / folder / 'scripts').mkdir(parents=True)
                (base / folder / '.claude-plugin').mkdir()
                (base / folder / '.claude-plugin' / 'plugin.json').write_text(json.dumps({'name': name}), encoding='utf-8')
                (base / folder / 'scripts' / 'memory_boot.py').write_text('print(%r)\n' % text, encoding='utf-8')
            done = self.run_boot({'CLAUDE_CONFIG_DIR': tmp})
        self.assertEqual(done.stdout.decode('utf-8').strip(), 'right')


class AutoloadRegistration(unittest.TestCase):
    def setUp(self):
        sys.path.insert(0, SCRIPTS)
        import setup  # noqa: E402
        self.setup = setup
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.config = Path(self.tmp.name) / 'claude config'
        self.config.mkdir()
        self.settings = self.config / 'settings.json'
        self.lines = []

    def load(self):
        return json.loads(self.settings.read_text(encoding='utf-8'))

    def session_commands(self):
        groups = self.load().get('hooks', {}).get('SessionStart', [])
        return [h['command'] for g in groups for h in g['hooks']]

    def on(self):
        return self.setup.enable_autoload(self.config, out=self.lines.append)

    def test_registers_and_copies_launcher_outside_the_plugin(self):
        script = self.on()
        self.assertEqual(script, self.config / 'agent-memory-dreaming' / 'boot.py')
        self.assertEqual(script.read_text(encoding='utf-8'), LAUNCHER.read_text(encoding='utf-8'))
        hook = self.load()['hooks']['SessionStart'][0]['hooks'][0]
        self.assertEqual(hook['type'], 'command')
        self.assertLessEqual(hook['timeout'], 5)
        self.assertIn('python3 -X utf8 "%s"' % script.as_posix(), hook['command'])
        self.assertTrue(hook['command'].endswith('|| true'))
        self.assertTrue(self.setup.autoload_status(self.config))

    def test_plugin_outside_cache_gets_root_in_command(self):
        # このリポジトリ（クローン）はキャッシュの外なので、場所つきで登録される
        self.assertFalse(self.setup.plugin_findable_by_launcher(self.config))
        self.on()
        self.assertIn('WORK_AGENT_ROOT="%s"' % ROOT.resolve().as_posix(), self.session_commands()[0])
        self.assertTrue(self.setup.autoload_status(self.config))
        # キャッシュの中なら付けない
        inside = self.config / 'plugins' / 'cache' / 'agent-memory-dreaming' / 'agent-memory-dreaming' / '1.0.0'
        inside.mkdir(parents=True)
        self.assertTrue(self.setup.plugin_findable_by_launcher(self.config, inside))
        self.assertNotIn('WORK_AGENT_ROOT', self.setup.autoload_command(self.config / 'x' / 'boot.py'))

    def test_command_with_root_finds_plugin_via_launcher(self):
        script = self.on()
        env = dict(os.environ, CLAUDE_CONFIG_DIR=str(self.config), HOME=self.tmp.name, USERPROFILE=self.tmp.name,
                   WORK_AGENT_ROOT=str(ROOT))
        import importlib.util
        spec = importlib.util.spec_from_file_location('boot_launcher_copy', str(script))
        mod = importlib.util.module_from_spec(spec)
        old = dict(os.environ)
        os.environ.update(env)
        try:
            spec.loader.exec_module(mod)
            self.assertEqual(mod.find_script(), ROOT / 'scripts' / 'memory_boot.py')
        finally:
            os.environ.clear()
            os.environ.update(old)

    def test_idempotent_and_updates_a_stale_path(self):
        self.on()
        self.on()
        self.assertEqual(len(self.session_commands()), 1)
        data = self.load()
        data['hooks']['SessionStart'][0]['hooks'][0]['command'] = 'python3 "/old/agent-memory-dreaming/boot.py" || true'
        self.settings.write_text(json.dumps(data), encoding='utf-8')
        self.on()
        commands = self.session_commands()
        self.assertEqual(len(commands), 1)
        self.assertNotIn('/old/', commands[0])

    def test_preserves_other_settings_and_makes_one_backup(self):
        original = {'model': 'opus', 'permissions': {'allow': ['Bash(ls:*)']}, '日本語': 'そのまま',
                    'hooks': {'PreToolUse': [{'matcher': 'Bash', 'hooks': [{'type': 'command', 'command': 'echo hi'}]}],
                              'SessionStart': [{'hooks': [{'type': 'command', 'command': 'echo mine'}]}]}}
        self.settings.write_text(json.dumps(original), encoding='utf-8')
        self.on()
        data = self.load()
        self.assertEqual(data['model'], 'opus')
        self.assertEqual(data['permissions'], original['permissions'])
        self.assertEqual(data['日本語'], 'そのまま')
        self.assertEqual(data['hooks']['PreToolUse'], original['hooks']['PreToolUse'])
        self.assertIn('echo mine', self.session_commands())
        self.assertEqual(len(self.session_commands()), 2)
        backup = self.config / 'settings.json.bak'
        self.assertEqual(json.loads(backup.read_text(encoding='utf-8')), original)
        self.on()  # 2回目はバックアップを上書きしない
        self.assertEqual(json.loads(backup.read_text(encoding='utf-8')), original)

    def test_remove_restores_other_settings(self):
        original = {'model': 'opus', 'hooks': {'SessionStart': [{'hooks': [{'type': 'command', 'command': 'echo mine'}]}]}}
        self.settings.write_text(json.dumps(original), encoding='utf-8')
        self.on()
        self.assertTrue(self.setup.disable_autoload(self.config, out=self.lines.append))
        self.assertEqual(self.load(), original)
        self.assertFalse((self.config / 'agent-memory-dreaming').exists())
        self.assertFalse(self.setup.autoload_status(self.config))
        self.assertFalse(self.setup.disable_autoload(self.config, out=self.lines.append))

    def test_remove_drops_empty_hooks_when_nothing_else_there(self):
        self.on()
        self.setup.disable_autoload(self.config, out=self.lines.append)
        self.assertEqual(self.load(), {})

    def test_broken_settings_file_is_left_alone(self):
        self.settings.write_text('{ not json', encoding='utf-8')
        with self.assertRaises(self.setup.SetupError):
            self.on()
        self.assertEqual(self.settings.read_text(encoding='utf-8'), '{ not json')

    def test_cli_flag_uses_claude_config_dir(self):
        env = dict(os.environ, CLAUDE_CONFIG_DIR=str(self.config))
        for flag, expect in (('on', False), ('off', False)):  # on は何もしない（プラグインのフックが読み込む）
            done = subprocess.run([sys.executable, '-X', 'utf8', str(ROOT / 'scripts' / 'setup.py'), '--claude-autoload', flag],
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env, timeout=60)
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertEqual(self.setup.autoload_status(self.config), expect)

    def test_registered_command_runs_and_exits_zero(self):
        script = self.on()
        env = dict(os.environ, CLAUDE_CONFIG_DIR=str(self.config), HOME=self.tmp.name, USERPROFILE=self.tmp.name)
        env.pop('WORK_AGENT_ROOT', None)
        done = subprocess.run([sys.executable, '-X', 'utf8', str(script)], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              env=env, timeout=30)
        self.assertEqual((done.returncode, done.stdout), (0, b''))


if __name__ == '__main__':
    unittest.main()
