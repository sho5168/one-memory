"""見本の記憶フォルダ（examples/sample-vault/。架空の人物の5日分）の点検（標準ライブラリだけ）。"""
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
SAMPLE = ROOT / 'examples' / 'sample-vault'
sys.path.insert(0, str(SCRIPTS))

import vault_names  # noqa: E402

LINK = re.compile(r'(?<!!)\[[^\]]*\]\(([^)\s]+)\)')
DATED = re.compile(r'^- (\d{4}-\d{2}-\d{2}) \[[^\]]+\] .+（.+）\s*$')


def run(script, args, config, stdin=''):
    env = dict(os.environ, PYTHONUTF8='1', PYTHONIOENCODING='utf-8', WORK_AGENT_CONFIG=str(config),
               CLAUDE_CONFIG_DIR=str(Path(config).parent))  # 利用者の PC の個人用スキルには触らない
    for key in ('WORK_AGENT_VAULT', 'WORK_AGENT_MEMORY_BOOT'):
        env.pop(key, None)
    return subprocess.run([sys.executable, '-X', 'utf8', str(SCRIPTS / script)] + list(args), input=stdin.encode('utf-8'),
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env, cwd=str(ROOT), timeout=120)


def text(relative):
    return (SAMPLE / relative).read_text(encoding='utf-8')


class SampleBase(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.config = Path(self.folder.name) / 'config.json'  # ホームの設定には触らない
        self.config.write_text(json.dumps({'vault': str(SAMPLE)}), encoding='utf-8')

    def tearDown(self):
        self.folder.cleanup()


class MemoryLoop(SampleBase):
    def test_boot_print_includes_the_newest_decisions_and_the_open_note(self):
        done = run('memory_boot.py', ['--print'], self.config)
        self.assertEqual(done.returncode, 0, done.stderr.decode('utf-8', 'replace'))
        out = done.stdout.decode('utf-8')
        self.assertIn(str(SAMPLE), out)
        self.assertIn('週報は金曜16時に下書きを出してもらい', out)  # 2026-11-26 の最新の行
        self.assertIn('12時台に会議を入れない', out)
        self.assertIn('メールの返信は結論から書く', out)  # 8行すべてが入る
        self.assertIn('未解決 1 件', out)
        self.assertIn('資料は5点', out)
        self.assertIn('設定ファイルの要点', out)
        self.assertIn('呼び名：「山田さん」', out)
        self.assertIn('2026-11-27', out)  # 目次の更新日。今日の日記もある

    def test_hook_mode_returns_the_same_context(self):
        done = run('memory_boot.py', [], self.config, json.dumps({'hook_event_name': 'SessionStart'}))
        data = json.loads(done.stdout.decode('utf-8'))
        self.assertIn('12時台に会議を入れない', data['hookSpecificOutput']['additionalContext'])

    def test_doctor_passes_on_the_sample(self):
        done = run('doctor.py', ['--json'], self.config)
        items = {i['key']: i for i in json.loads(done.stdout.decode('utf-8'))['items']}
        for key in ('config', 'vault', 'starters', 'hooks'):
            self.assertTrue(items[key]['ok'], (key, items[key]))

    def test_vault_check_runs_on_the_sample_without_trouble(self):
        done = run('vault_check.py', [], self.config)
        self.assertEqual(done.returncode, 0, done.stderr.decode('utf-8', 'replace'))
        report = json.loads(done.stdout.decode('utf-8'))
        self.assertTrue(report['ok'])
        self.assertEqual(report['review_open']['total'], 1)
        self.assertEqual(report['readme_missing'], [])
        self.assertEqual(report['readme_mismatch'], [])
        self.assertEqual(report['root_extra'], [])
        self.assertEqual(report['conflict_copies'], [])

    def test_names_are_the_defaults(self):
        names = vault_names.load(SAMPLE)
        self.assertEqual(names['settings_file'].name, 'settings.md')
        self.assertEqual((names['index'], names['decisions'], names['review'], names['goal'], names['diary'], names['archive']),
                         ('index.md', 'decisions.md', 'review-notes.md', 'GOAL.md', 'diary', 'archive'))
        self.assertEqual(names['themes'], ['profile', 'work', 'research'])


class Shape(unittest.TestCase):
    def test_decisions_have_about_eight_dated_lines_with_sources_newest_first(self):
        lines = [l for l in text('decisions.md').splitlines() if l.startswith('- ')]
        self.assertEqual(len(lines), 8)
        dates = []
        for line in lines:
            match = DATED.match(line)
            self.assertIsNotNone(match, line)
            dates.append(match.group(1))
        self.assertEqual(dates, sorted(dates, reverse=True))
        self.assertTrue(any('日記のログ、ドリーミングで拾った' in l for l in lines))
        self.assertTrue(any('初期インタビュー' in l for l in lines))

    def test_review_notes_have_exactly_one_open_item(self):
        lines = [l for l in text('review-notes.md').splitlines() if l.startswith('- ')]
        open_lines = [l for l in lines if '未解決' in l and '解決:' not in l]
        self.assertEqual(len(open_lines), 1)
        self.assertTrue(any('解決:' in l for l in lines))

    def test_diary_has_three_to_five_days_each_with_a_log(self):
        days = sorted((SAMPLE / 'diary').glob('2026-*.md'))
        self.assertTrue(3 <= len(days) <= 5)
        for path in days:
            with self.subTest(path.name):
                body = path.read_text(encoding='utf-8')
                self.assertTrue(body.startswith('# ' + path.stem))
                log = body.split('## ログ', 1)[1]
                self.assertTrue(re.search(r'^- \d\d:\d\d〜\d\d:\d\d（[^）]+）.+ — .+', log, re.M))

    def test_preferences_grew_from_diary_lines(self):
        body = text('profile/preferences.md')
        grown = [l for l in body.splitlines() if '日記のログ、ドリーミングで拾った' in l]
        self.assertGreaterEqual(len(grown), 4)
        for line in grown:
            link = LINK.search(line)
            self.assertIsNotNone(link, line)
            diary = (SAMPLE / 'profile' / link.group(1))
            self.assertTrue(diary.is_file(), link.group(1))
            self.assertEqual(diary.parent.name, 'diary')

    def test_each_folder_readme_table_lists_real_files(self):
        for folder in ('diary', 'profile', 'work', 'research', 'archive'):
            with self.subTest(folder):
                readme = text(folder + '/README.md')
                self.assertIn('| パス | 何のファイルか |', readme)
                for target in LINK.findall(readme):
                    self.assertTrue((SAMPLE / folder / target).is_file(), target)
        for path in (SAMPLE / 'profile').glob('*.md'):
            if path.name != 'README.md':
                self.assertIn(path.name, text('profile/README.md'))
        for path in (SAMPLE / 'work').glob('*.md'):
            if path.name != 'README.md':
                self.assertIn(path.name, text('work/README.md'))
        for path in (SAMPLE / 'research').glob('*.md'):
            if path.name != 'README.md':
                self.assertIn(path.name, text('research/README.md'))

    def test_index_is_short_and_lists_every_folder_and_root_file(self):
        body = text('index.md')
        self.assertLessEqual(len(body.splitlines()), 40)
        for name in ('settings.md', 'GOAL.md', 'decisions.md', 'review-notes.md', 'diary/', 'profile/', 'work/',
                     'research/', 'archive/'):
            self.assertIn(name, body)

    def test_settings_are_filled(self):
        body = text('settings.md')
        self.assertNotIn('（例', body)
        for word in ('山田さん', '起点ファイルの実名', '定期実行'):
            self.assertIn(word, body)

    def test_how_to_read_explains_the_loop(self):
        body = text('README.md')
        for word in ('話した', '日記ログ', '夜の整理', '次の会話の前提', '架空', '出どころ'):
            self.assertIn(word, body)

    def test_fictional_and_clean(self):
        for path in SAMPLE.rglob('*'):
            if path.is_file():
                body = path.read_text(encoding='utf-8')
                with self.subTest(path.name):
                    self.assertNotIn('http', body)
                    self.assertNotIn('@', body)
                    self.assertNotIn('obsidian', body.lower())


class Links(unittest.TestCase):
    def test_relative_links_in_the_sample_exist(self):
        files = sorted(SAMPLE.rglob('*.md'))
        self.assertGreater(len(files), 10)
        for path in files:
            body = re.sub(r'```.*?```', '', path.read_text(encoding='utf-8'), flags=re.S)
            for link in LINK.findall(body):
                if re.match(r'^([a-z][a-z0-9+.-]*:|#|/)', link, re.I):
                    continue
                target = link.split('#', 1)[0]
                with self.subTest(file=str(path.relative_to(ROOT)), link=link):
                    self.assertTrue((path.parent / target).exists())


if __name__ == '__main__':
    unittest.main()
