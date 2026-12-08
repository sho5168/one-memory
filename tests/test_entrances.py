"""入口（Claude Code・Antigravity・Codex・Cursor）ごとの定義ファイルと、入口の違いを吸収する層の点検（標準ライブラリだけ）。

    python -m unittest discover -s tests
"""
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / 'scripts'
sys.path.insert(0, str(SCRIPTS))

import output_format  # noqa: E402
import work_config  # noqa: E402
import work_host  # noqa: E402


def load(relative):
    return json.loads((ROOT / relative).read_text(encoding='utf-8'))


def run(args, stdin='', env_extra=None):
    env = dict(os.environ)
    env['PYTHONUTF8'] = '1'
    for key in ('WORK_AGENT_VAULT', 'WORK_AGENT_MEMORY_BOOT', 'WORK_AGENT_HOST', 'CLAUDE_CONFIG_DIR', 'CODEX_HOME'):
        env.pop(key, None)
    env.update(env_extra or {})
    return subprocess.run([sys.executable, '-X', 'utf8'] + [str(a) for a in args], input=stdin.encode('utf-8'),
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env, cwd=str(ROOT), timeout=120)


class Manifests(unittest.TestCase):
    def test_names_and_versions_match(self):
        plugin = load('.claude-plugin/plugin.json')
        for relative in ('.antigravity-plugin/plugin.json', '.codex-plugin/plugin.json', '.cursor-plugin/plugin.json', 'gemini-extension.json'):
            with self.subTest(relative):
                data = load(relative)
                self.assertEqual(data['name'], plugin['name'])
                self.assertEqual(data['version'], plugin['version'])

    def test_antigravity_manifest_uses_only_known_fields(self):
        data = load('.antigravity-plugin/plugin.json')
        allowed = {'name', 'displayName', 'description', 'version', 'author', 'license', 'repository', 'homepage',
                   'keywords', 'suggestedPrompts', 'skills', 'logo'}
        self.assertFalse(set(data) - allowed)
        self.assertRegex(data['name'], r'^[a-z0-9]+(-[a-z0-9]+)*$')
        self.assertLessEqual(len(data['suggestedPrompts']), 3)
        self.assertEqual(data['description'], load('.claude-plugin/plugin.json')['description'])
        self.assertTrue(data['repository'].startswith('https://'))

    def test_codex_manifest_and_marketplace(self):
        data = load('.codex-plugin/plugin.json')
        self.assertEqual(data['skills'], './skills/')
        self.assertTrue((ROOT / data['hooks']).is_file())
        self.assertEqual(data['interface']['defaultPrompt'], '設定を始める')
        market = load('.agents/plugins/marketplace.json')
        self.assertEqual(market['plugins'][0]['name'], data['name'])
        self.assertTrue((ROOT / market['plugins'][0]['source']['path']).is_dir())

    def test_manifest_icons_point_to_existing_files(self):
        targets = (('.cursor-plugin/plugin.json', ('logo',)),
                   ('.antigravity-plugin/plugin.json', ('logo',)),
                   ('.codex-plugin/plugin.json', ('interface', 'logo')), ('.codex-plugin/plugin.json', ('interface', 'composerIcon')))
        for relative, keys in targets:
            with self.subTest(relative=relative, keys=keys):
                value = load(relative)
                for key in keys:
                    value = value[key]
                self.assertTrue(value.startswith('./'))
                self.assertTrue((ROOT / value).is_file())
        self.assertTrue((ROOT / 'assets/icon.svg').is_file())
        self.assertNotIn('icon', load('.claude-plugin/plugin.json'))

    def test_skill_front_matter(self):
        paths = sorted(ROOT.glob('skills/*/SKILL.md'))
        self.assertTrue(paths)
        for path in paths:
            with self.subTest(skill=path.parent.name):
                match = re.match(r'﻿?---\s*\n(.*?)\n---', path.read_text(encoding='utf-8'), re.S)
                self.assertIsNotNone(match)
                fields = {}
                for line in match.group(1).splitlines():
                    key, sep, value = line.partition(':')
                    if sep:
                        fields[key.strip()] = value.strip().strip('"\'')
                self.assertEqual(fields.get('name'), path.parent.name)
                self.assertTrue(0 < len(fields.get('description', '')) <= 1024)
                self.assertNotIn('<', fields['description'])
                self.assertNotIn('>', fields['description'])


class HookFiles(unittest.TestCase):
    def script_in(self, command):
        found = re.search(r'(?:\./|\$\{(?:PLUGIN_ROOT|CURSOR_PLUGIN_ROOT)\}/)(scripts/\w+\.py)', command)
        self.assertIsNotNone(found, command)
        self.assertTrue((ROOT / found.group(1)).is_file())

    def test_antigravity_hooks_json(self):
        data = load('hooks.json')
        self.assertEqual(list(data), ['one-memory'])
        entries = data['one-memory']['SessionStart']
        self.assertTrue(entries)
        for entry in entries:
            self.assertEqual(entry['type'], 'command')
            self.assertIsInstance(entry['timeout'], int)
            self.script_in(entry['command'])
            self.assertIn('--format antigravity', entry['command'])
            self.assertTrue(entry['command'].rstrip().endswith('echo {}'))

    def test_codex_hooks_json(self):
        data = load('hooks/codex.json')
        entries = data['hooks']['SessionStart'][0]['hooks']
        for entry in entries:
            self.assertEqual(entry['type'], 'command')
            self.script_in(entry['command'])
            self.assertIn('--host codex', entry['command'])

    def test_cursor_manifest_and_hooks(self):
        data = load('.cursor-plugin/plugin.json')
        self.assertRegex(data['name'], r'^[a-z0-9]+(-[a-z0-9]+)*$')
        self.assertEqual(data['skills'], './skills/')
        self.assertEqual(data['description'], load('.claude-plugin/plugin.json')['description'])
        self.assertTrue((ROOT / data['hooks']).is_file())
        hooks = load('hooks/cursor.json')
        self.assertEqual(hooks['version'], 1)
        for entry in hooks['hooks']['sessionStart']:
            self.script_in(entry['command'])
            self.assertIn('--host cursor --format cursor', entry['command'])

    def test_hooks_are_anchored_on_the_plugin_root(self):
        # 監査：Cursor のフックは開いたプロジェクトのフォルダで動くので、相対パスだと
        # 信用できないリポジトリの scripts/memory_boot.py が動いてしまう。
        # Antigravity の hooks.json はプラグインのフォルダで動く（公式の説明）ので相対のまま。
        cases = (('hooks/cursor.json', ('hooks', 'sessionStart'), '${CURSOR_PLUGIN_ROOT}'),
                 ('hooks/codex.json', None, '${PLUGIN_ROOT}'),
                 ('hooks/hooks.json', None, '${CLAUDE_PLUGIN_ROOT}'))
        for relative, _path, root in cases:
            with self.subTest(relative):
                data = load(relative)
                commands = []

                def walk(node):
                    if isinstance(node, dict):
                        if isinstance(node.get('command'), str):
                            commands.append(node['command'])
                        for value in node.values():
                            walk(value)
                    elif isinstance(node, list):
                        for value in node:
                            walk(value)
                walk(data)
                self.assertTrue(commands)
                for command in commands:
                    self.assertNotIn('./scripts/', command.replace(root + '/scripts/', ''))
                    self.assertEqual(command.count('scripts/'), command.count('"%s/scripts/' % root), command)

    def test_claude_plugin_hook_runs_hook_entry(self):
        hooks = load('hooks/hooks.json')
        command = hooks['hooks']['SessionStart'][0]['hooks'][0]['command']
        self.assertIn('${CLAUDE_PLUGIN_ROOT}/scripts/hook.py" session-start', command)   # 部品（memory_boot）は hook.py が動かす
        self.assertIn('--host claude-code', command)
        self.assertFalse((ROOT / 'plugins').exists())


class AntigravityRules(unittest.TestCase):
    def test_rules_contain_output_instruction_and_stay_small(self):
        text = (ROOT / 'rules' / 'AGENTS.md').read_text(encoding='utf-8')
        self.assertIn(output_format.INSTRUCTION, text)
        self.assertLessEqual(len(text), 3500)
        for phrase in ('[記憶のルール（one-memory）]', 'memory_boot.py --print --host antigravity', '--host antigravity',
                       '~/.gemini/config/plugins/one-memory/scripts/', '守ること'):
            self.assertIn(phrase, text)
        for name in ('setup', 'dreaming', 'memory-conventions', 'memory-core'):
            self.assertIn(name, text)


class MemoryBootEntrances(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.base = Path(self.folder.name)
        self.env = {'WORK_AGENT_CONFIG': str(self.base / 'none.json'), 'HOME': str(self.base), 'USERPROFILE': str(self.base)}

    def tearDown(self):
        self.folder.cleanup()

    def test_antigravity_format_with_empty_and_json_stdin(self):
        for stdin in ('', json.dumps({'conversationId': 'x', 'workspacePaths': []}), 'not json'):
            with self.subTest(stdin=stdin):
                done = run([SCRIPTS / 'memory_boot.py', '--host', 'antigravity', '--format', 'antigravity'], stdin, self.env)
                self.assertEqual(done.returncode, 0, done.stderr.decode('utf-8', 'replace'))
                out = json.loads(done.stdout.decode('utf-8'))
                text = out['injectSteps'][0]['systemMessage']['systemMessage']
                self.assertIn(output_format.INSTRUCTION, text)
                self.assertIn('記憶フォルダの場所がまだ決まっていません', text)

    def test_cursor_format_returns_additional_context(self):
        for stdin in ('', json.dumps({'session_id': 'x', 'is_background_agent': False}), 'not json'):
            with self.subTest(stdin=stdin):
                done = run([SCRIPTS / 'memory_boot.py', '--host', 'cursor', '--format', 'cursor'], stdin, self.env)
                self.assertEqual(done.returncode, 0, done.stderr.decode('utf-8', 'replace'))
                out = json.loads(done.stdout.decode('utf-8'))
                self.assertIn(output_format.INSTRUCTION, out['additional_context'])
                self.assertIn('記憶フォルダの場所がまだ決まっていません', out['additional_context'])

    def test_codex_accepts_camel_case_event_and_caps_text(self):
        vault = self.base / 'vault'
        vault.mkdir()
        (vault / 'decisions.md').write_text('# 決定ログ\n' + ''.join('- 2026-11-%02d [生活] %s\n' % (i % 28 + 1, 'あ' * 120) for i in range(60)),
                                            encoding='utf-8')
        (vault / 'settings.md').write_text('## 口調と呼び方\n' + ''.join('- %s\n' % ('い' * 110) for _ in range(40)), encoding='utf-8')
        env = dict(self.env, WORK_AGENT_VAULT=str(vault))
        done = run([SCRIPTS / 'memory_boot.py', '--host', 'codex'], json.dumps({'hookEventName': 'SessionStart'}), env)
        self.assertEqual(done.returncode, 0, done.stderr.decode('utf-8', 'replace'))
        inner = json.loads(done.stdout.decode('utf-8'))['hookSpecificOutput']
        self.assertEqual(inner['hookEventName'], 'SessionStart')
        self.assertLessEqual(len(inner['additionalContext']), 3100)
        self.assertIn(output_format.INSTRUCTION, inner['additionalContext'])

    def test_codex_ignores_other_events_and_claude_stays_strict(self):
        done = run([SCRIPTS / 'memory_boot.py', '--host', 'codex'], json.dumps({'hookEventName': 'Stop'}), self.env)
        self.assertEqual(done.stdout, b'')
        done = run([SCRIPTS / 'memory_boot.py'], json.dumps({'hookEventName': 'SessionStart'}), self.env)
        self.assertEqual(done.stdout, b'')
        done = run([SCRIPTS / 'memory_boot.py'], json.dumps({'hook_event_name': 'SessionStart'}), self.env)
        self.assertIn('hookSpecificOutput', json.loads(done.stdout.decode('utf-8')))

    def test_print_accepts_host(self):
        for host in work_config.HOSTS:
            done = run([SCRIPTS / 'memory_boot.py', '--print', '--host', host], '', self.env)
            self.assertEqual(done.returncode, 0)
            self.assertIn('記憶', done.stdout.decode('utf-8'))


class WorkHostEntrances(unittest.TestCase):
    def setUp(self):
        self.saved = dict(os.environ)
        self.folder = tempfile.TemporaryDirectory()
        os.environ.pop('CLAUDE_CONFIG_DIR', None)
        os.environ.pop('CODEX_HOME', None)
        self.home = Path(self.folder.name)
        self.patched = work_host.Path.home
        work_host.Path.home = staticmethod(lambda: self.home)

    def tearDown(self):
        work_host.Path.home = self.patched
        os.environ.clear()
        os.environ.update(self.saved)
        self.folder.cleanup()

    def test_plugin_dirs_per_host(self):
        self.assertEqual(work_host.plugin_dirs('antigravity'), [])
        folder = self.home / '.gemini' / 'config' / 'plugins' / 'one-memory'
        folder.mkdir(parents=True)
        self.assertEqual(work_host.plugin_dirs('antigravity'), [folder])
        os.environ['CODEX_HOME'] = str(self.home / 'cx')
        cache = self.home / 'cx' / 'plugins' / 'cache' / 'one-memory' / 'one-memory' / '0.9.0'
        cache.mkdir(parents=True)
        self.assertEqual(work_host.plugin_dirs('codex'), [cache])
        self.assertEqual(work_host.plugin_dirs('claude-code'), [])
        self.assertEqual(work_host.plugin_dirs('cursor'), [])
        local = self.home / '.cursor' / 'plugins' / 'local' / 'one-memory'
        local.mkdir(parents=True)
        self.assertEqual(work_host.plugin_dirs('cursor'), [local])

    def test_transcripts_only_for_claude_code(self):
        for host in ('antigravity', 'codex', 'cursor'):
            with self.subTest(host):
                with self.assertRaises(work_host.HostError) as caught:
                    work_host.activity_turns(0, 1, host=host)
                self.assertIn('会話ログはまだ読めません', str(caught.exception))

    def test_diary_backfill_returns_not_ok_for_other_hosts(self):
        import diary_backfill
        from datetime import date
        report = diary_backfill.build(date(2026, 11, 20), host='codex', vault=self.home)
        self.assertFalse(report['ok'])


class SetupAndDoctor(unittest.TestCase):
    def test_setup_accepts_new_hosts(self):
        for host in ('antigravity', 'codex', 'cursor'):
            with self.subTest(host), tempfile.TemporaryDirectory() as folder:
                base = Path(folder)
                env = {'WORK_AGENT_CONFIG': str(base / 'c.json'), 'HOME': folder, 'USERPROFILE': folder}
                done = run([SCRIPTS / 'setup.py', '--vault', base / 'v', '--host', host, '--yes'], '', env)
                self.assertEqual(done.returncode, 0, done.stderr.decode('utf-8', 'replace'))
                self.assertEqual(json.loads((base / 'c.json').read_text(encoding='utf-8')).get('host'), host)

    def test_setup_rejects_unknown_host(self):
        done = run([SCRIPTS / 'setup.py', '--host', 'nothing', '--yes'])
        self.assertNotEqual(done.returncode, 0)

    def test_doctor_antigravity_checks_plugin_folder(self):
        with tempfile.TemporaryDirectory() as folder:
            env = {'WORK_AGENT_CONFIG': str(Path(folder) / 'none.json'), 'HOME': folder, 'USERPROFILE': folder}
            result = json.loads(run([SCRIPTS / 'doctor.py', '--host', 'antigravity', '--json'], '', env).stdout.decode('utf-8'))
            items = {i['key']: i for i in result['items']}
            self.assertFalse(items['plugin']['ok'])
            self.assertIn('agy plugin install', items['plugin']['hint'])
            self.assertNotIn('claude', items)
            target = Path(folder) / '.gemini' / 'config' / 'plugins' / 'one-memory' / '.antigravity-plugin'
            target.mkdir(parents=True)
            (target / 'plugin.json').write_text(json.dumps({'name': 'one-memory', 'version': '9.9.9'}), encoding='utf-8')
            result = json.loads(run([SCRIPTS / 'doctor.py', '--host', 'antigravity', '--json'], '', env).stdout.decode('utf-8'))
            items = {i['key']: i for i in result['items']}
            self.assertTrue(items['plugin']['ok'])
            self.assertIn('9.9.9', items['plugin']['detail'])

    def test_doctor_codex_reports_hint(self):
        with tempfile.TemporaryDirectory() as folder:
            env = {'WORK_AGENT_CONFIG': str(Path(folder) / 'none.json'), 'HOME': folder, 'USERPROFILE': folder, 'PATH': '/nonexistent'}
            result = json.loads(run([SCRIPTS / 'doctor.py', '--host', 'codex', '--json'], '', env).stdout.decode('utf-8'))
            items = {i['key']: i for i in result['items']}
            self.assertFalse(items['codex']['ok'])
            self.assertFalse(items['plugin']['ok'])
            self.assertIn('codex plugin add', items['plugin']['hint'])

    def test_doctor_cursor_checks_plugin_folder(self):
        with tempfile.TemporaryDirectory() as folder:
            env = {'WORK_AGENT_CONFIG': str(Path(folder) / 'none.json'), 'HOME': folder, 'USERPROFILE': folder}
            result = json.loads(run([SCRIPTS / 'doctor.py', '--host', 'cursor', '--json'], '', env).stdout.decode('utf-8'))
            items = {i['key']: i for i in result['items']}
            self.assertFalse(items['plugin']['ok'])
            self.assertIn('.cursor/plugins/local', items['plugin']['hint'])
            self.assertNotIn('claude', items)
            self.assertNotIn('Claude Code', items['plugin']['hint'])
            target = Path(folder) / '.cursor' / 'plugins' / 'local' / 'one-memory' / '.cursor-plugin'
            target.mkdir(parents=True)
            (target / 'plugin.json').write_text(json.dumps({'name': 'one-memory', 'version': '9.9.9'}), encoding='utf-8')
            result = json.loads(run([SCRIPTS / 'doctor.py', '--host', 'cursor', '--json'], '', env).stdout.decode('utf-8'))
            items = {i['key']: i for i in result['items']}
            self.assertTrue(items['plugin']['ok'])
            self.assertIn('9.9.9', items['plugin']['detail'])



class VersionOrder(unittest.TestCase):
    def test_version_key_is_numeric_not_lexical(self):
        names = ['0.9.0', '0.14.2', '0.10.1', '0.14.10', 'latest']
        ordered = sorted(names, key=lambda n: work_host.version_key(Path('/cache/p/p') / n))
        self.assertEqual(ordered, ['latest', '0.9.0', '0.10.1', '0.14.2', '0.14.10'])

    def test_plugin_dirs_puts_newest_version_last(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            name = work_host.plugin_identity.install_names()[0]
            for version in ('0.9.0', '0.14.2', '0.10.1'):
                (home / 'plugins' / 'cache' / name / name / version).mkdir(parents=True)
            saved = work_host.home
            work_host.home = lambda host=None: home
            try:
                found = work_host.plugin_dirs('claude-code')
            finally:
                work_host.home = saved
        self.assertEqual([p.name for p in found if p.parent.name == name][-1], '0.14.2')

    def test_installers_sort_versions_numerically(self):
        self.assertEqual((ROOT / 'install.sh').read_text(encoding='utf-8').count('sort -V'), 2)
        self.assertNotIn('Sort-Object Name |', (ROOT / 'install.ps1').read_text(encoding='utf-8-sig'))
        import shutil
        import subprocess
        bash = shutil.which('bash')
        if bash:
            done = subprocess.run([bash, '-c', "printf '/c/0.9.0/\\n/c/0.14.2/\\n/c/0.10.1/\\n' | { sort -V 2>/dev/null || sort; } | tail -n 1"],
                                  stdout=subprocess.PIPE)
            self.assertEqual(done.stdout.decode().strip(), '/c/0.14.2/')


class WriteConfigHost(unittest.TestCase):
    def test_host_is_updated_when_same_vault_is_set_up_from_another_entrance(self):
        import json
        import setup as setup_module
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / 'config.json'
            vault = Path(tmp) / 'vault'
            setup_module.write_config(target, vault, 'claude-code', assume_yes=True)
            note = setup_module.write_config(target, vault, 'codex', assume_yes=True)
            self.assertIn('更新', note)
            self.assertEqual(json.loads(target.read_text(encoding='utf-8'))['host'], 'codex')
            self.assertEqual(setup_module.write_config(target, vault, 'codex', assume_yes=True)[:4], '変更なし')
            setup_module.write_connector_config(target, 'ヒント', 'antigravity', assume_yes=True, overwrite=True)
            self.assertEqual(json.loads(target.read_text(encoding='utf-8'))['host'], 'antigravity')


class SetupConfigWriteFailure(unittest.TestCase):
    """入口の安全機能で設定ファイルを書けないとき、落ちずに中身つきで止まる。"""

    def test_unwritable_config_gives_contents(self):
        import setup as setup_module
        with tempfile.TemporaryDirectory() as tmp:
            blocker = Path(tmp) / 'blocker'
            blocker.write_text('x', encoding='utf-8')
            target = blocker / 'config.json'
            with self.assertRaises(setup_module.SetupError) as caught:
                setup_module.write_config(target, Path(tmp) / 'vault', 'antigravity', assume_yes=True)
            message = str(caught.exception)
            self.assertIn('"host": "antigravity"', message)
            self.assertIn('ファイルを作る道具', message)


if __name__ == '__main__':
    unittest.main()
