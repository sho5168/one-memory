"""インストーラ・doctor・スタートコマンドの点検（標準ライブラリだけ）。"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'scripts'))

import doctor  # noqa: E402

KEYS = ['python', 'claude', 'plugin', 'config', 'vault', 'starters', 'boot', 'format', 'skill_xml', 'storage', 'hooks', 'autoload', 'gemini']


def run_doctor(env_extra, *args):
    env = dict(os.environ)
    env['PYTHONUTF8'] = '1'
    env.pop('WORK_AGENT_VAULT', None)
    env.update(env_extra)
    return subprocess.run([sys.executable, '-X', 'utf8', str(ROOT / 'scripts' / 'doctor.py')] + list(args),
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env, cwd=str(ROOT), timeout=120)


def by_key(result):
    return {i['key']: i for i in result['items']}


class InstallScripts(unittest.TestCase):
    def setUp(self):
        self.sh = (ROOT / 'install.sh').read_text(encoding='utf-8')

    def test_install_sh_is_safe_and_parses(self):
        self.assertTrue(self.sh.startswith('#!/usr/bin/env bash'))
        self.assertRegex(self.sh, r'(?m)^set -euo pipefail$')
        self.assertNotRegex(self.sh, r'(?m)^\s*sudo\b')
        bash = shutil.which('bash')
        if not bash:
            self.skipTest('bash が無い')
        done = subprocess.run([bash, '-n', str(ROOT / 'install.sh')], stderr=subprocess.PIPE)
        self.assertEqual(done.returncode, 0, done.stderr.decode('utf-8', 'replace'))

    def test_install_sh_uses_only_real_plugin_commands(self):
        for command in ('plugin marketplace add', 'plugin marketplace update', 'plugin install', 'plugin update', 'plugin list --json'):
            self.assertIn('claude ' + command, self.sh)
        for option in ('--local', '--vault', '--yes', '--connector', '/dev/tty', '--host', 'agy plugin install', 'codex plugin marketplace add',
                       'codex plugin add', '.gemini/config/plugins', '--no-autoload', '.cursor/plugins/local', '.cursor-plugin/plugin.json', 'git -C "$PLUGIN_DIR" pull --ff-only'):
            self.assertIn(option, self.sh)

    def test_install_sh_help_and_missing_claude(self):
        bash = shutil.which('bash')
        if not bash:
            self.skipTest('bash が無い')
        done = subprocess.run([bash, str(ROOT / 'install.sh'), '--help'], stdout=subprocess.PIPE)
        self.assertEqual(done.returncode, 0)
        self.assertIn('--local', done.stdout.decode('utf-8'))
        # claude が PATH に無ければ、案内を出して 0 以外で終わる
        cat = shutil.which('cat')
        with tempfile.TemporaryDirectory() as folder:
            if cat:
                os.symlink(cat, os.path.join(folder, 'cat'))
            env = {'PATH': folder, 'HOME': folder}
            done = subprocess.run([bash, str(ROOT / 'install.sh'), '--yes', '--vault', str(Path(folder) / 'v')], stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env)
        self.assertNotEqual(done.returncode, 0)
        self.assertIn('Claude Code', done.stderr.decode('utf-8'))

    def test_install_sh_cursor_links_local_plugin_without_claude_autoload(self):
        bash = shutil.which('bash')
        if not bash:
            self.skipTest('bash が無い')
        with tempfile.TemporaryDirectory() as folder:
            env = dict(os.environ, HOME=folder, USERPROFILE=folder, WORK_AGENT_CONFIG=str(Path(folder) / 'c.json'))
            for key in ('WORK_AGENT_VAULT', 'WORK_AGENT_HOST', 'CLAUDE_CONFIG_DIR'):
                env.pop(key, None)
            done = subprocess.run([bash, str(ROOT / 'install.sh'), '--local', '--host', 'cursor', '--vault', str(Path(folder) / 'v'),
                                   '--yes', '--no-doctor'], stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env, timeout=120)
            self.assertEqual(done.returncode, 0, done.stderr.decode('utf-8', 'replace'))
            target = Path(folder) / '.cursor' / 'plugins' / 'local' / 'one-memory'
            self.assertTrue((target / '.cursor-plugin' / 'plugin.json').is_file())
            self.assertFalse((Path(folder) / '.claude').exists())

    def test_install_ps1_exists_with_same_options(self):
        text = (ROOT / 'install.ps1').read_text(encoding='utf-8-sig')
        for token in ('param(', '$Local', '$Vault', '$Connector', '$Yes', 'claude plugin marketplace add', 'claude plugin install',
                      'claude plugin update', 'doctor.py', 'setup.py', '設定を始める', '$Entrance', 'agy plugin install',
                      'codex plugin marketplace add', 'codex plugin add', 'pull --ff-only', '-NoAutoload', '.cursor/plugins/local', 'cursor'):
            self.assertIn(token, text)
        self.assertNotIn('RunAs', text)

    def test_installers_print_next_step(self):
        for name in ('install.sh', 'install.ps1'):
            text = (ROOT / name).read_text(encoding='utf-8-sig')
            for phrase in ('設定を始める', '覚えて', '記憶フォルダ'):
                with self.subTest(name=name, phrase=phrase):
                    self.assertIn(phrase, text)


class Doctor(unittest.TestCase):
    def test_unconfigured_reports_missing_and_exits_1(self):
        with tempfile.TemporaryDirectory() as folder:
            done = run_doctor({'WORK_AGENT_CONFIG': str(Path(folder) / 'none.json')}, '--json')
        self.assertEqual(done.returncode, 1)
        result = json.loads(done.stdout.decode('utf-8'))
        self.assertEqual(sorted(result), ['failed', 'items', 'ok'])
        self.assertFalse(result['ok'])
        items = by_key(result)
        self.assertEqual(list(items), KEYS)
        for key in ('config', 'vault', 'starters'):
            self.assertFalse(items[key]['ok'], key)
            self.assertTrue(items[key]['hint'], key)
            self.assertIn(key, result['failed'])
        for item in items.values():
            self.assertEqual(sorted(item), ['detail', 'hint', 'key', 'label', 'ok', 'required'])
        self.assertFalse(items['gemini']['required'])
        self.assertTrue(items['python']['ok'])
        self.assertTrue(items['hooks']['ok'])

    def test_configured_local_vault_passes_vault_checks(self):
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder)
            vault = base / 'v'
            env = {'WORK_AGENT_CONFIG': str(base / 'cfg' / 'config.json')}
            done = subprocess.run([sys.executable, '-X', 'utf8', str(ROOT / 'scripts' / 'setup.py'), '--vault', str(vault), '--yes'],
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE, cwd=str(ROOT), timeout=120,
                                  env=dict(os.environ, PYTHONUTF8='1', **env))
            self.assertEqual(done.returncode, 0, done.stderr.decode('utf-8', 'replace'))
            items = by_key(json.loads(run_doctor(env, '--json').stdout.decode('utf-8')))
            for key in ('config', 'vault', 'starters', 'hooks'):
                self.assertTrue(items[key]['ok'], (key, items[key]))
            (vault / 'index.md').unlink()
            items = by_key(json.loads(run_doctor(env, '--json').stdout.decode('utf-8')))
            self.assertFalse(items['starters']['ok'])
            self.assertIn('index.md', items['starters']['detail'])
            shutil.rmtree(str(vault))
            items = by_key(json.loads(run_doctor(env, '--json').stdout.decode('utf-8')))
            self.assertFalse(items['vault']['ok'])

    def test_connector_mode_is_ok(self):
        with tempfile.TemporaryDirectory() as folder:
            config = Path(folder) / 'config.json'
            config.write_text(json.dumps({'vault_access': 'connector', 'vault_hint': 'テストのドライブ'}), encoding='utf-8')
            items = by_key(json.loads(run_doctor({'WORK_AGENT_CONFIG': str(config)}, '--json').stdout.decode('utf-8')))
        for key in ('config', 'vault', 'starters'):
            self.assertTrue(items[key]['ok'], key)
        self.assertIn('テストのドライブ', items['vault']['detail'])

    def test_text_output_has_marks(self):
        with tempfile.TemporaryDirectory() as folder:
            text = run_doctor({'WORK_AGENT_CONFIG': str(Path(folder) / 'none.json')}).stdout.decode('utf-8')
        self.assertIn('✗ 設定ファイル', text)
        self.assertIn('✓ Python', text)
        self.assertIn('→', text)

    def test_summarize_ignores_optional(self):
        items = [doctor.item('a', 'A', True), doctor.item('b', 'B', False, required=False)]
        self.assertTrue(doctor.summarize(items)['ok'])
        items.append(doctor.item('c', 'C', False, hint='直す'))
        self.assertEqual(doctor.summarize(items)['failed'], ['c'])


class StartCommand(unittest.TestCase):
    def test_start_command_has_description(self):
        text = (ROOT / 'commands' / 'start.md').read_text(encoding='utf-8')
        match = re.match(r'---\n(.*?)\n---\n', text, re.S)
        self.assertIsNotNone(match)
        self.assertRegex(match.group(1), r'(?m)^description: \S')
        self.assertIn('setup', text)

    def test_setup_skill_triggers_on_casual_phrases(self):
        text = (ROOT / 'skills' / 'setup' / 'SKILL.md').read_text(encoding='utf-8')
        head = text.split('---', 2)[1]
        for phrase in ('設定を始める', '使い始めたい', '初期設定', 'セットアップ'):
            self.assertIn(phrase, head)
        self.assertIn('最初の5分', text)


class ReadmeAndDocs(unittest.TestCase):
    def test_readme_quickstart_comes_first(self):
        text = (ROOT / 'README.ja.md').read_text(encoding='utf-8')
        self.assertLess(text.index('## すぐ使い始める'), text.index('## 設定'))
        for phrase in ('/plugin marketplace add', '/plugin install', '設定を始める', 'install.sh', 'install.ps1', 'doctor.py',
                       'claude plugin uninstall', 'docs/cloud.md', 'codex plugin add', 'agy plugin install', 'gemini extensions install'):
            self.assertIn(phrase, text)
        # 端末なしの方法が、端末の方法より先
        self.assertLess(text.index('/plugin marketplace add'), text.index('curl -fsSL'))

    def test_readme_state_section_and_memory_folder_section(self):
        text = (ROOT / 'README.ja.md').read_text(encoding='utf-8')
        state = text[text.index('### 状態'):]
        for phrase in ('自動テスト', '実機'):
            self.assertIn(phrase, state)
        self.assertIn('## 記憶フォルダの中身', text)
        self.assertIn('## 安全のための約束', text)
        self.assertIn('personal-work-agent', text)  # 出自の1行

    def test_english_readme_mirrors_the_install_commands(self):
        ja = (ROOT / 'README.ja.md').read_text(encoding='utf-8')
        en = (ROOT / 'README.md').read_text(encoding='utf-8')
        for command in ('/plugin marketplace add sho5168/one-memory', 'codex plugin add one-memory@one-memory',
                        'agy plugin install https://github.com/sho5168/one-memory', 'gemini extensions install'):
            self.assertIn(command, ja)
            self.assertIn(command, en)
        self.assertIn('[English](README.md) | [日本語](README.ja.md)', ja)
        self.assertIn('[English](README.md) | [日本語](README.ja.md)', en)

    def test_cloud_doc_has_examples(self):
        text = (ROOT / 'docs' / 'cloud.md').read_text(encoding='utf-8')
        for phrase in ('extraKnownMarketplaces', 'enabledPlugins', '--connector', '--yes', 'marketplace add'):
            self.assertIn(phrase, text)


class InstallerIsolatedPython(unittest.TestCase):
    """python -c は作業ディレクトリのモジュールを読まないよう -I を付ける（0.15.1）。"""

    def test_every_python_c_call_has_isolated_flag(self):
        for name in ('install.sh', 'install.ps1'):
            for n, line in enumerate((ROOT / name).read_text(encoding='utf-8').splitlines(), 1):
                if re.search(r'(?<![\w-])-c(?=\s|$)', line) and re.search(r'\$PY\b|\bPy\b|\$candidate|@extra', line):
                    self.assertRegex(line, r'-I\b[^|]*-c(\s|$)', '%s:%d に -I が無い: %s' % (name, n, line))


if __name__ == '__main__':
    unittest.main()
