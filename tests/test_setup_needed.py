"""初回設定が未了のとき、会話の最初に「設定を始めるか」を尋ねる文脈が入ること、Claude Code のプラグインのフックの定義（標準ライブラリだけ）。

    python -m unittest discover -s tests
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / 'scripts'
SESSION = json.dumps({'hook_event_name': 'SessionStart'})


class Boot(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        self.config = self.base / 'config.json'

    def tearDown(self):
        self.tmp.cleanup()

    def run_boot(self, config=None, args=(), stdin=SESSION, host='claude-code'):
        if config is not None:
            self.config.write_text(json.dumps(config, ensure_ascii=False), encoding='utf-8')
        env = dict(os.environ, WORK_AGENT_CONFIG=str(self.config), HOME=str(self.base), USERPROFILE=str(self.base), PYTHONUTF8='1')
        for key in ('WORK_AGENT_VAULT', 'WORK_AGENT_MEMORY_BOOT', 'WORK_AGENT_HOST'):
            env.pop(key, None)
        done = subprocess.run([sys.executable, '-X', 'utf8', str(SCRIPTS / 'memory_boot.py'), '--host', host] + list(args),
                              input=stdin.encode('utf-8'), stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env, timeout=30)
        self.assertEqual(done.returncode, 0, done.stderr.decode('utf-8', 'replace'))
        return done.stdout.decode('utf-8')

    def claude_context(self, config=None):
        data = json.loads(self.run_boot(config))
        self.assertEqual(data['hookSpecificOutput']['hookEventName'], 'SessionStart')
        return data['hookSpecificOutput']['additionalContext']

    def test_unconfigured_asks_to_start_setup(self):
        text = self.claude_context()  # 設定ファイルが無い
        for phrase in ('まだ決まっていません', 'agent-memory-dreaming:setup', 'あとで', '尋ねる'):
            self.assertIn(phrase, text)
        self.assertIn('結論', text)  # 出力形式の規則も入る

    def test_other_formats_and_print_carry_the_hint(self):
        for fmt, key in (('cursor', 'additional_context'),):
            out = json.loads(self.run_boot(args=['--format', fmt]))
            self.assertIn('agent-memory-dreaming:setup', out[key])
        out = json.loads(self.run_boot(args=['--format', 'antigravity']))
        self.assertIn('agent-memory-dreaming:setup', out['injectSteps'][0]['systemMessage']['systemMessage'])
        self.assertIn('agent-memory-dreaming:setup', self.run_boot(args=['--print'], stdin=''))
        codex = json.loads(self.run_boot(stdin=json.dumps({'hookEventName': 'SessionStart'}), host='codex'))
        self.assertIn('agent-memory-dreaming:setup', codex['hookSpecificOutput']['additionalContext'])

    def test_vault_folder_without_settings_file_counts_as_not_set_up(self):
        vault = self.base / 'v'
        vault.mkdir()
        self.assertIn('agent-memory-dreaming:setup', self.claude_context({'vault': str(vault)}))

    def test_configured_but_unreachable_does_not_suggest_setup(self):
        text = self.claude_context({'vault': str(self.base / 'offline-drive' / 'memory')})
        self.assertIn('開けません', text)
        self.assertNotIn('agent-memory-dreaming:setup', text)
        self.assertNotIn('尋ねる', text)

    def test_configured_boots_normally(self):
        vault = self.base / 'v'
        vault.mkdir()
        (vault / 'settings.md').write_text('# 設定\n', encoding='utf-8')
        (vault / 'decisions.md').write_text('# 決定ログ\n- 2026-11-01 [生活] テスト決定（本人）\n', encoding='utf-8')
        text = self.claude_context({'vault': str(vault)})
        self.assertIn('[記憶フォルダ]', text)
        self.assertIn('テスト決定', text)
        self.assertNotIn('agent-memory-dreaming:setup', text)

    def test_legacy_settings_name_counts_as_set_up(self):
        vault = self.base / 'v'
        vault.mkdir()
        (vault / '設定.md').write_text('# 設定\n', encoding='utf-8')
        self.assertNotIn('agent-memory-dreaming:setup', self.claude_context({'vault': str(vault)}))

    def test_connector_counts_as_set_up(self):
        text = self.claude_context({'vault_access': 'connector', 'vault_hint': 'Google Drive の AgentMemory/'})
        self.assertNotIn('agent-memory-dreaming:setup', text)


class PluginHook(unittest.TestCase):
    def test_claude_plugin_hook_file(self):
        path = ROOT / 'hooks' / 'hooks.json'
        self.assertTrue(path.is_file())
        data = json.loads(path.read_text(encoding='utf-8'))
        hook = data['hooks']['SessionStart'][0]['hooks'][0]
        self.assertEqual(hook['type'], 'command')
        self.assertIn('${CLAUDE_PLUGIN_ROOT}/scripts/memory_boot.py', hook['command'])
        self.assertIn('--host claude-code', hook['command'])
        self.assertTrue(hook['command'].rstrip().endswith('|| true'))
        for launcher in ('python3 -X utf8', 'py -3 -X utf8', 'python -X utf8'):
            self.assertIn(launcher, hook['command'])

    def test_versions_are_consistent(self):
        versions = set()
        for relative in ('.claude-plugin/plugin.json', '.cursor-plugin/plugin.json', '.codex-plugin/plugin.json',
                         '.antigravity-plugin/plugin.json', 'gemini-extension.json'):
            versions.add(json.loads((ROOT / relative).read_text(encoding='utf-8'))['version'])
        market = json.loads((ROOT / '.claude-plugin' / 'marketplace.json').read_text(encoding='utf-8'))
        versions.add(market['plugins'][0]['version'])
        self.assertEqual(versions, {'0.2.0'})


if __name__ == '__main__':
    unittest.main()
