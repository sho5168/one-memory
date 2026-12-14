"""指揮の1枚（rules/AGENTS.md）が、入口ごとに正しい形で渡ること。仮の HOME で動かし、実際の ~ には触れない。"""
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

import conductor  # noqa: E402
import output_format  # noqa: E402

MARK = '[指揮（'


def run_hook(args, stdin, env):
    full = dict(os.environ)
    full.update(env)
    return subprocess.run([sys.executable, '-X', 'utf8', str(SCRIPTS / 'hook.py')] + args, input=stdin.encode('utf-8'),
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=full, cwd=str(ROOT))


class Conductor(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        base = Path(self.folder.name)
        self.env = {'WORK_AGENT_CONFIG': str(base / 'none.json'), 'HOME': str(base), 'USERPROFILE': str(base),
                    'WORK_AGENT_VAULT': ''}

    def tearDown(self):
        self.folder.cleanup()

    def context(self, args, payload):
        done = run_hook(args, json.dumps(payload) if payload is not None else '', self.env)
        self.assertEqual(done.returncode, 0, done.stderr.decode('utf-8', 'replace'))
        return done.stdout.decode('utf-8')

    def test_mdc_is_in_sync_and_always_applied(self):
        self.assertTrue(conductor.is_current(), '`python -X utf8 scripts/conductor.py --write` で作り直す')
        text = (ROOT / 'rules' / 'one-memory.mdc').read_text(encoding='utf-8')
        self.assertTrue(text.startswith('---\ndescription: '))
        head = text.split('---')[1]
        self.assertIn('alwaysApply: true', head)
        self.assertEqual(len(head.strip().splitlines()), 2)
        self.assertIn(conductor.source_text().strip(), text)
        done = subprocess.run([sys.executable, '-X', 'utf8', str(SCRIPTS / 'conductor.py'), '--check'], cwd=str(ROOT))
        self.assertEqual(done.returncode, 0)

    def test_skill_is_in_sync_with_skill_text(self):
        self.assertTrue(conductor.skill_is_current(), '`python -X utf8 scripts/conductor.py --write` で作り直す')
        path = ROOT / 'skills' / 'using-one-memory' / 'SKILL.md'
        text = path.read_text(encoding='utf-8')
        self.assertEqual(text, conductor.skill_text())
        self.assertNotIn('\r', text)
        match = re.match(r'---\n(.*?)\n---\n', text, re.S)
        self.assertIsNotNone(match)
        lines = match.group(1).splitlines()
        self.assertIn('name: using-one-memory', lines)
        self.assertEqual(path.parent.name, 'using-one-memory')
        desc = [line for line in lines if line.startswith('description:')]
        self.assertEqual(len(desc), 1)
        self.assertNotIn('<', desc[0])
        self.assertNotIn('>', desc[0])
        self.assertIn('[指揮（one-memory）]', desc[0])
        after = text[match.end():].lstrip('\n')
        self.assertIn('conductor.py --write', after.splitlines()[0])
        self.assertIn(conductor.source_text().strip(), text)

    def test_every_skill_is_named_in_conductor_and_hook_text(self):
        names = sorted(p.parent.name for p in (ROOT / 'skills').glob('*/SKILL.md'))
        self.assertIn('using-one-memory', names)
        hook = conductor.hook_text()
        for name in names:
            self.assertIn('`%s`' % name, conductor.source_text())
            self.assertIn(name, hook)

    def test_cursor_manifest_loads_rules(self):
        data = json.loads((ROOT / '.cursor-plugin' / 'plugin.json').read_text(encoding='utf-8'))
        self.assertEqual(data.get('rules'), './rules/')

    def test_hook_text_is_compact_and_has_no_duplicated_sections(self):
        text = conductor.hook_text()
        self.assertTrue(text.startswith(MARK))
        self.assertLessEqual(len(text), 3500)
        self.assertNotIn(output_format.INSTRUCTION, text)
        self.assertNotIn('会話の最初に', text)
        for word in ('守ること', '手順書', '記憶フォルダ', 'setup'):
            self.assertIn(word, text)

    def test_claude_code_and_codex_get_conductor_and_output_rule_once(self):
        for host, payload in (('claude-code', {'hook_event_name': 'SessionStart'}), ('codex', {'hookEventName': 'SessionStart'})):
            with self.subTest(host=host):
                out = json.loads(self.context(['session-start', '--host', host], payload))
                text = out['hookSpecificOutput']['additionalContext']
                self.assertIn(MARK, text)
                self.assertEqual(text.count(output_format.INSTRUCTION), 1)

    def test_other_entrances_and_print_do_not_get_it(self):
        for host, fmt in (('antigravity', 'antigravity'), ('cursor', 'cursor')):
            with self.subTest(host=host):
                out = self.context(['session-start', '--host', host, '--format', fmt], {})
                self.assertNotIn(MARK, out)
                self.assertIn('出力形式の規則', out)
        for host in ('claude-code', 'codex', 'antigravity', 'cursor'):
            with self.subTest(print=host):
                self.assertNotIn(MARK, self.context(['session-start', '--host', host, '--print'], None))

    def test_every_skill_is_listed_in_source_and_hook(self):
        names = sorted(p.name for p in (ROOT / 'skills').iterdir() if (p / 'SKILL.md').is_file())
        self.assertGreaterEqual(len(names), 7)
        listed = conductor.sections(conductor.source_text())['手順書（スキル）の使い所']
        hooked = conductor.hook_text()
        for name in names:
            with self.subTest(skill=name):
                self.assertIn('`%s`:' % name, listed)
                self.assertIn('`%s`:' % name, hooked)

    def test_source_has_memory_section_and_output_rule_once(self):
        text = conductor.source_text()
        self.assertIn('## 記憶フォルダ', text)
        self.assertIn('config.json', text)
        self.assertEqual(text.count(output_format.INSTRUCTION), 1)
        self.assertLessEqual(len(text), 7000)

    def test_hook_text_shows_configured_vault_or_not_set(self):
        saved = {k: os.environ.get(k) for k in ('WORK_AGENT_VAULT', 'WORK_AGENT_CONFIG', 'HOME', 'USERPROFILE')}
        try:
            with tempfile.TemporaryDirectory() as tmp:
                base = Path(tmp)
                os.environ['HOME'] = os.environ['USERPROFILE'] = str(base)
                os.environ['WORK_AGENT_CONFIG'] = str(base / 'config.json')
                os.environ.pop('WORK_AGENT_VAULT', None)
                self.assertIn('記憶フォルダ: まだ決まっていません', conductor.hook_text())
                vault = base / 'my-vault'
                (base / 'config.json').write_text(json.dumps({'vault': str(vault)}), encoding='utf-8')
                self.assertIn('記憶フォルダ: %s' % vault, conductor.hook_text())
                (base / 'config.json').write_text('{broken', encoding='utf-8')
                self.assertIn('まだ決まっていません', conductor.hook_text())
                other = base / 'env-vault'
                os.environ['WORK_AGENT_VAULT'] = str(other)
                self.assertIn('記憶フォルダ: %s' % other, conductor.hook_text())
                self.assertEqual(conductor.hook_text().count(output_format.INSTRUCTION), 0)
        finally:
            for k, v in saved.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v


if __name__ == '__main__':
    unittest.main()
