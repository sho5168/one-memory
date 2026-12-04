"""リポジトリ全体の点検（標準ライブラリだけ）。

    python -m unittest discover -s tests          # unittest
    python -m pytest tests                        # pytest でも動く
"""
import ast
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


def tracked_files():
    """git の管理下のファイル。git が使えないときは、フォルダを歩いて集める。"""
    try:
        out = subprocess.run(['git', '-c', 'core.quotepath=off', 'ls-files'], cwd=str(ROOT), check=True,
                             stdout=subprocess.PIPE, stderr=subprocess.DEVNULL).stdout.decode('utf-8')
        files = [ROOT / line for line in out.splitlines() if line]
        if files:
            return files
    except (OSError, subprocess.CalledProcessError):
        pass
    skip = {'.git', '__pycache__', '.pytest_cache'}
    return [p for p in ROOT.rglob('*') if p.is_file() and not skip.intersection(p.relative_to(ROOT).parts)]


def python_files():
    return sorted(set(SCRIPTS.glob('*.py')) | set(ROOT.glob('skills/*/scripts/*.py')))


def run_script(args, stdin='', env_extra=None, remove=()):
    env = dict(os.environ)
    env['PYTHONUTF8'] = '1'
    env['PYTHONIOENCODING'] = 'utf-8'
    for key in remove:
        env.pop(key, None)
    env.update(env_extra or {})
    return subprocess.run([sys.executable, '-X', 'utf8'] + [str(a) for a in args], input=stdin.encode('utf-8'),
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env, cwd=str(ROOT), timeout=120)


class Python39Syntax(unittest.TestCase):
    def test_every_script_parses_as_python39(self):
        files = python_files()
        self.assertTrue(files)
        for path in files:
            with self.subTest(path=path.name):
                source = path.read_text(encoding='utf-8')
                ast.parse(source, filename=str(path), feature_version=(3, 9))


class Hooks(unittest.TestCase):
    def test_output_format_emits_hook_json_on_session_start(self):
        result = run_script([SCRIPTS / 'output_format.py'], json.dumps({'hook_event_name': 'SessionStart'}))
        self.assertEqual(result.returncode, 0)
        data = json.loads(result.stdout.decode('utf-8'))
        inner = data['hookSpecificOutput']
        self.assertEqual(inner['hookEventName'], 'SessionStart')
        self.assertIn('結論', inner['additionalContext'])

    def test_output_format_is_silent_for_other_events_and_garbage(self):
        for stdin in (json.dumps({'hook_event_name': 'Stop'}), json.dumps({}), '', 'not json', '[1, 2]'):
            with self.subTest(stdin=stdin):
                result = run_script([SCRIPTS / 'output_format.py'], stdin)
                self.assertEqual(result.returncode, 0)
                self.assertEqual(result.stdout, b'')

    def test_hooks_do_not_need_a_vault(self):
        with tempfile.TemporaryDirectory() as folder:
            env = {'WORK_AGENT_CONFIG': str(Path(folder) / 'none.json')}
            result = run_script([SCRIPTS / 'output_format.py'], json.dumps({'hook_event_name': 'SessionStart'}), env,
                                remove=('WORK_AGENT_VAULT',))
            self.assertEqual(result.returncode, 0)
            self.assertTrue(result.stdout)


class VaultNotConfigured(unittest.TestCase):
    def setUp(self):
        import work_config
        self.work_config = work_config
        self.folder = tempfile.TemporaryDirectory()
        self.saved = {k: os.environ.get(k) for k in ('WORK_AGENT_CONFIG', 'WORK_AGENT_VAULT')}
        os.environ['WORK_AGENT_CONFIG'] = str(Path(self.folder.name) / 'config.json')
        os.environ.pop('WORK_AGENT_VAULT', None)

    def tearDown(self):
        for key, value in self.saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        self.folder.cleanup()

    def test_error_when_nothing_is_configured(self):
        with self.assertRaises(self.work_config.VaultNotConfigured) as caught:
            self.work_config.vault_path()
        message = str(caught.exception)
        self.assertIn('setup.py', message)
        self.assertIn('初回設定', message)

    def test_blank_values_do_not_count(self):
        Path(os.environ['WORK_AGENT_CONFIG']).write_text(json.dumps({'vault': '  '}), encoding='utf-8')
        os.environ['WORK_AGENT_VAULT'] = ' '
        with self.assertRaises(self.work_config.VaultNotConfigured):
            self.work_config.vault_path()

    def test_env_and_config_are_used(self):
        Path(os.environ['WORK_AGENT_CONFIG']).write_text(json.dumps({'vault': '/from/config'}), encoding='utf-8')
        self.assertEqual(self.work_config.vault_path(), Path('/from/config'))
        os.environ['WORK_AGENT_VAULT'] = '/from/env'
        self.assertEqual(self.work_config.vault_path(), Path('/from/env'))

    def test_engine_scripts_stop_with_guidance_when_no_vault(self):
        env = {'WORK_AGENT_CONFIG': str(Path(self.folder.name) / 'none.json')}
        result = run_script([SCRIPTS / 'vault_check.py'], env_extra=env, remove=('WORK_AGENT_VAULT',))
        self.assertNotIn('Traceback', result.stderr.decode('utf-8'))
        data = json.loads(result.stdout.decode('utf-8'))
        self.assertFalse(data['ok'])
        self.assertIn('setup.py', data['reason'])


class SelfTests(unittest.TestCase):
    def check(self, *args):
        result = run_script(list(args))
        self.assertEqual(result.returncode, 0, (result.stdout + result.stderr).decode('utf-8', 'replace'))
        return result.stdout.decode('utf-8')

    def test_setup_self_test(self):
        self.assertIn('ok', self.check(SCRIPTS / 'setup.py', 'self-test'))

    def test_file_lock_self_test(self):
        self.assertIn('passed', self.check(SCRIPTS / 'file_lock.py'))


FRONT = re.compile(r'\A---\r?\n(.*?)\r?\n---\r?\n', re.S)


def front_matter(path):
    match = FRONT.match(path.read_text(encoding='utf-8'))
    if not match:
        return None
    fields = {}
    for line in match.group(1).splitlines():
        if ':' in line and not line.startswith((' ', '\t')):
            key, value = line.split(':', 1)
            fields[key.strip()] = value.strip()
    return fields


class Skills(unittest.TestCase):
    def test_every_skill_has_name_and_description(self):
        skills = sorted(ROOT.glob('skills/*/SKILL.md'))
        self.assertTrue(skills)
        for path in skills:
            with self.subTest(skill=path.parent.name):
                fields = front_matter(path)
                self.assertIsNotNone(fields, '先頭の --- で囲んだ front matter がありません')
                self.assertEqual(fields.get('name', '').strip('"\''), path.parent.name)
                self.assertTrue(fields.get('description', '').strip('"\''), 'description がありません')

    def test_skills_follow_agent_skills_spec(self):
        """Agent Skills 仕様（agentskills.io）の上限。skills.sh など他のエージェントの取り込みで必要。"""
        for path in sorted(ROOT.glob('skills/*/SKILL.md')):
            with self.subTest(skill=path.parent.name):
                fields = front_matter(path)
                name = fields.get('name', '').strip('"\'')
                description = fields.get('description', '').strip('"\'')
                self.assertRegex(name, r'^[a-z0-9]+(-[a-z0-9]+)*$')
                self.assertLessEqual(len(name), 64)
                self.assertEqual(name, path.parent.name)
                self.assertTrue(description)
                self.assertLessEqual(len(description), 1024)
                raw = fields.get('description', '')
                if not raw.startswith(('"', "'")):
                    # 「: 」や「 #」を引用符なしで書くと、厳密な YAML では読めずスキルが飛ばされる
                    self.assertNotIn(': ', raw)
                    self.assertNotIn(' #', raw)

    def test_gemini_context_lists_every_skill(self):
        text = (ROOT / 'GEMINI.md').read_text(encoding='utf-8')
        for path in sorted(ROOT.glob('skills/*/SKILL.md')):
            with self.subTest(skill=path.parent.name):
                self.assertIn(path.parent.name, text)


LINK = re.compile(r'(?<!!)\[[^\]]*\]\(([^)\s]+)\)')


class ObsidianNeutral(unittest.TestCase):
    def test_no_skill_mentions_obsidian_in_description(self):
        for path in sorted((ROOT / 'skills').glob('*/SKILL.md')):
            head = path.read_text(encoding='utf-8').split('\n---', 2)[0]
            self.assertNotIn('obsidian', head.lower(), str(path))

    def test_docs_use_no_obsidian_or_wikilink_prescription(self):
        for folder in ('skills', 'references', 'docs', 'templates'):
            for path in (ROOT / folder).rglob('*.md'):
                text = path.read_text(encoding='utf-8')
                self.assertNotIn('obsidian', text.lower(), str(path))
                self.assertNotIn('[[記憶フォルダ', text.replace('既存の `[[記憶フォルダ相対パス]]` も読める', ''), str(path))


class SetupAndScheduling(unittest.TestCase):
    def read(self, relative):
        return (ROOT / relative).read_text(encoding='utf-8')

    def test_setup_trigger_and_scheduling(self):
        setup = self.read('skills/setup/SKILL.md')
        head = setup.split('\n---', 1)[0]
        self.assertIn('設定を始める', head)
        self.assertIn('## 定期実行の設定', setup)
        for path in ('README.md', 'commands/start.md', 'rules/AGENTS.md'):
            with self.subTest(path=path):
                self.assertIn('設定を始める', self.read(path))

    def test_scheduling_doc_has_no_os_schedulers(self):
        text = self.read('docs/scheduling.md')
        for word in ('launchd', 'crontab', 'claude -p', 'StartCalendarInterval'):
            self.assertNotIn(word, text)


class Links(unittest.TestCase):
    def test_relative_markdown_links_exist(self):
        targets = [p for p in tracked_files() if p.suffix == '.md' and p.is_file() and (
            p == ROOT / 'README.md' or ROOT / 'skills' in p.parents or ROOT / 'references' in p.parents
            or ROOT / 'docs' in p.parents or ROOT / 'examples' / 'sample-vault' in p.parents)]
        self.assertTrue(targets)
        for path in targets:
            text = path.read_text(encoding='utf-8')
            text = re.sub(r'```.*?```', '', text, flags=re.S)
            text = re.sub(r'`[^`\n]*`', '', text)
            for match in LINK.finditer(text):
                link = match.group(1)
                if re.match(r'^([a-z][a-z0-9+.-]*:|#|/)', link, re.I):
                    continue
                target = link.split('#', 1)[0]
                if not target:
                    continue
                with self.subTest(file=str(path.relative_to(ROOT)), link=link):
                    self.assertTrue((path.parent / target).exists(), '%s のリンク先がありません: %s' % (path.relative_to(ROOT), link))


class Manifests(unittest.TestCase):
    def load(self, relative):
        return json.loads((ROOT / relative).read_text(encoding='utf-8'))

    def test_names_and_versions_match(self):
        plugin = self.load('.claude-plugin/plugin.json')
        market = self.load('.claude-plugin/marketplace.json')['plugins'][0]
        gemini = self.load('gemini-extension.json')
        antigravity = self.load('.antigravity-plugin/plugin.json')
        codex = self.load('.codex-plugin/plugin.json')
        agents_market = self.load('.agents/plugins/marketplace.json')['plugins'][0]
        for label, item in (('marketplace', market), ('gemini', gemini), ('antigravity', antigravity), ('codex', codex),
                            ('agents-marketplace', agents_market)):
            with self.subTest(label):
                self.assertEqual(item['name'], plugin['name'])
                if label != 'agents-marketplace':  # Codex 形式のマーケットプレイスは版を持たない
                    self.assertEqual(item['version'], plugin['version'])
        self.assertEqual(market['description'], plugin['description'])
        self.assertTrue((ROOT / gemini['contextFileName']).is_file())

    def test_description_is_user_facing(self):
        plugin = self.load('.claude-plugin/plugin.json')
        text = plugin['description']
        self.assertTrue(text.startswith('会話を記憶に変え'))
        self.assertIn('「設定を始める」', text)
        for jargon in ('ハーネス', 'memory-', 'dreaming', 'skills', 'scripts', 'MCP'):
            self.assertNotIn(jargon, text)

    def test_json_files_parse(self):
        for path in tracked_files():
            if path.suffix == '.json' and path.is_file():
                with self.subTest(path=str(path.relative_to(ROOT))):
                    json.loads(path.read_text(encoding='utf-8-sig'))


class NoPersonalIdentifiers(unittest.TestCase):
    EMAIL = re.compile(r'[A-Za-z0-9._%+-]+@(?:gmail|yahoo|outlook|hotmail|icloud|live|protonmail)\.[A-Za-z.]+', re.I)
    ANY_EMAIL = re.compile(r'\b[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+\.[A-Za-z]{2,}\b')
    ALLOWED_DOMAINS = ('example.com', 'example.org', 'example.jp', 'anthropic.com')

    def test_no_emails_in_tracked_files(self):
        for path in tracked_files():
            if not path.is_file() or path.suffix.lower() in ('.png', '.jpg', '.ico', '.pdf'):
                continue
            try:
                text = path.read_text(encoding='utf-8')
            except (UnicodeDecodeError, OSError):
                continue
            with self.subTest(path=str(path.relative_to(ROOT))):
                self.assertIsNone(self.EMAIL.search(text))
                for found in self.ANY_EMAIL.findall(text):
                    self.assertTrue(found.lower().endswith(self.ALLOWED_DOMAINS), '個人のメールアドレスらしきもの: ' + found)


class LineEndings(unittest.TestCase):
    def test_text_files_use_lf(self):
        for path in tracked_files():
            if path.suffix in ('.py', '.md', '.json', '.html', '.yml', '.yaml') and path.is_file():
                with self.subTest(path=str(path.relative_to(ROOT))):
                    self.assertNotIn(b'\r\n', path.read_bytes())


class EveryTopicMemory(unittest.TestCase):
    def read(self, relative):
        return (ROOT / relative).read_text(encoding='utf-8')

    def test_no_private_folder_template_or_row(self):
        # 機微な内容の専用フォルダは、必要になったときに作る（雛形・サンプルには置かない）
        self.assertFalse((ROOT / 'templates' / 'folders' / 'private').exists())
        self.assertFalse((ROOT / 'examples' / 'sample-vault' / 'private').exists())

    def test_memory_conventions_and_boot_remember_every_topic(self):
        text = self.read('skills/memory-conventions/SKILL.md')
        self.assertIn('## 機微な内容は専用のフォルダへ', text)
        self.assertIn('専用のフォルダ（`private/` など）', text)
        self.assertIn('「これは覚えないで」「忘れて」', text)
        self.assertIn('記録しない作業フォルダ', text)
        self.assertNotIn('このエージェントは仕事と学びのことだけを覚えます', text)
        self.assertNotIn('記憶するのは仕事と学びだけ', text)
        sys.path.insert(0, str(ROOT / 'scripts'))
        try:
            import memory_boot
        finally:
            sys.path.pop(0)
        self.assertNotIn('仕事と学びのことだけを覚えます', memory_boot.RULES)
        self.assertNotIn('書かない。「覚えて」でも', memory_boot.RULES)
        self.assertIn('私生活のことも書く', memory_boot.RULES)
        self.assertIn('private/', memory_boot.RULES)
        self.assertIn('「これは覚えないで」「忘れて」', memory_boot.RULES)
        self.assertIn('どの話題も記憶する', self.read('SPEC.md'))
        self.assertNotIn('仕事と学び以外の私的なことは記憶しない', self.read('SPEC.md'))

    def test_dreaming_moves_every_topic_but_keeps_user_opt_outs(self):
        text = self.read('skills/dreaming/SKILL.md')
        self.assertIn('話題は選ばない', text)
        self.assertIn('利用者が止めたことは移さない', text)
        self.assertNotIn('私的なこと（体調・健康・家族・恋愛・趣味・私生活）は移さない', text)

    def test_setup_does_not_create_private_folder(self):
        with tempfile.TemporaryDirectory() as tmp:
            vault = Path(tmp) / 'vault'
            env = {'HOME': tmp, 'USERPROFILE': tmp, 'WORK_AGENT_CONFIG': str(Path(tmp) / 'config.json')}
            done = run_script(['scripts/setup.py', '--vault', str(vault), '--yes'], env_extra=env)
            self.assertEqual(done.returncode, 0, done.stderr.decode('utf-8', 'replace'))
            self.assertTrue((vault / 'profile').is_dir())
            self.assertFalse((vault / 'private').exists())


if __name__ == '__main__':
    unittest.main()
