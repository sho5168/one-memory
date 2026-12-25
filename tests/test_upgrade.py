"""古い版で作った記憶フォルダ（tests/fixtures/vaults/<版>/）を、今のコードで開いても壊れないことの点検（標準ライブラリだけ）。

- 各版の見本を一時フォルダへ写し、移行・セッション開始の文脈・索引・検索・点検・追記を順に行う。
- 見本に書いてあった行（空でない行）が、どのファイルからも減らないこと。形式の印が 1 になること。2回目の移行は何もしないこと。
- 新しい形式の記憶フォルダには書かない（読むだけ）。ロック中は何もしない。確認が要る段は、許可なしには適用しない（偽の段を差し込んで確かめる）。
- ホーム・設定ファイルは一時フォルダ。実際の ~/.claude や設定には触れない。
"""
import contextlib
import io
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
FIXTURES = ROOT / 'tests' / 'fixtures' / 'vaults'
sys.path.insert(0, str(SCRIPTS))

import memory_append  # noqa: E402
import memory_boot  # noqa: E402
import memory_compile  # noqa: E402
import memory_recall  # noqa: E402
import migrate  # noqa: E402
import upkeep_rules  # noqa: E402
import vault_check  # noqa: E402
import vault_format  # noqa: E402
import vault_tools  # noqa: E402


def fixture_names():
    return sorted(p.name for p in FIXTURES.iterdir() if p.is_dir())


def user_lines(vault):
    """{相対パス: 空でない行の一覧}（利用者の .md。.agent/ と archive/migrations/ は除く。引き上げた旧い台帳 .agent/backups/ledger/ は数える）。"""
    found = {}
    for path in sorted(Path(vault).rglob('*.md')):
        relative = path.relative_to(vault)
        if (relative.parts[0] == '.agent' and relative.parts[:3] != ('.agent', 'backups', 'ledger')) or relative.parts[:2] == ('archive', 'migrations'):
            continue
        found[relative.as_posix()] = [l.strip() for l in path.read_text(encoding='utf-8').splitlines() if l.strip()]
    return found


class Base(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.base = Path(self.folder.name)
        self.home = self.base / 'home'
        self.home.mkdir()
        self.vault = self.base / 'vault'
        self.config = self.base / 'config.json'
        env = {'HOME': str(self.home), 'USERPROFILE': str(self.home), 'WORK_AGENT_CONFIG': str(self.config), 'WORK_AGENT_VAULT': str(self.vault),
               'WORK_AGENT_DEVICE': 'pc-test', 'CLAUDE_CONFIG_DIR': str(self.home / '.claude')}
        patcher = mock.patch.dict(os.environ, env)
        patcher.start()
        self.addCleanup(patcher.stop)
        os.environ.pop('WORK_AGENT_MEMORY_BOOT', None)
        self.config.write_text(json.dumps({'vault': str(self.vault)}), encoding='utf-8')

    def tearDown(self):
        self.folder.cleanup()

    def copy_fixture(self, name):
        shutil.copytree(str(FIXTURES / name), str(self.vault))

    def append(self, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = memory_append.main(['--vault', str(self.vault)] + list(args))
        return code, json.loads(out.getvalue())


class UpgradeFromOldVersions(Base):
    def test_fixtures_exist_for_three_or_more_versions(self):
        self.assertGreaterEqual(len(fixture_names()), 3)

    def test_every_fixture_upgrades_without_losing_data(self):
        for name in fixture_names():
            with self.subTest(version=name):
                shutil.rmtree(str(self.vault), ignore_errors=True)
                self.copy_fixture(name)
                before = user_lines(self.vault)
                self.assertTrue(before)
                self.assertEqual(vault_format.status(self.vault), vault_format.LEGACY)

                existing = [Path(p) for step in migrate.plan(self.vault) for p in step.files(self.vault) if Path(p).is_file()]
                first = migrate.run(self.vault)
                self.assertTrue(first['ok'], first)
                self.assertEqual(first['applied'], ['0001-format-marker', '0002-theme-keys', '0003-schedule-labels', '0005-project-folders', '0007-entry-in-index'])
                self.assertEqual(vault_format.read_format(self.vault), 1)
                data = json.loads((self.vault / '.agent' / 'format.json').read_text(encoding='utf-8'))
                self.assertEqual(data['format'], 1)
                self.assertIn('one-memory', data['written_by'])
                self.assertIn('0001-format-marker', (self.vault / '.agent' / 'migrations.log').read_text(encoding='utf-8'))
                second = migrate.run(self.vault)
                self.assertEqual(second['applied'], [])
                self.assertEqual(second['pending'], [])
                # 控え: 触ったファイルが既にあれば .agent/backups/migrations/ にある（今回の段は新しいファイルを作るだけなので無くてよい）
                for path in existing:
                    self.assertTrue(list((self.vault / '.agent' / 'backups' / 'migrations').rglob(path.name)))
                self.assertEqual(len(first['backups']), len(existing))

                text = memory_boot.combined(host='claude-code')
                self.assertIn(str(self.vault), text)
                self.assertNotIn('読むだけ', text)
                result = memory_compile.compile_vault(self.vault)
                self.assertTrue(result.get('ok'), result)
                hits = memory_recall.recall(self.vault, '週次の確認会')
                self.assertTrue(hits)
                report = vault_check.build(self.vault, vault_tools.today_local())
                self.assertTrue(report.get('ok', True))
                code, added = self.append('decision', '--field', '仕事', '--text', '移行後に足した決定（試験）')
                self.assertEqual(code, 0, added)
                code, added = self.append('log', '--text', '移行後の確認 — 試験', '--start', '10:00', '--end', '10:10', '--category', 'その他')
                self.assertEqual(code, 0, added)
                self.assertEqual(vault_format.read_format(self.vault), 1)

                after = user_lines(self.vault)
                for relative, lines in before.items():
                    self.assertIn(relative, after, relative)
                    remaining = list(after[relative])
                    for line in lines:
                        if line not in remaining and line.startswith('|'):
                            # 設定の表は「キー」の列が足される。元の行が、足された行の前半として残っていればよい
                            head = line.rstrip('|').rstrip()
                            line = next((r for r in remaining if r.startswith(head)), line)
                        for rule in upkeep_rules.SETTINGS_RULES:   # 旧い欄の名前は、規則（upkeep_rules）のとおり新しい名前に直る。値は残る
                            if rule['kind'] == 'line-prefix' and line.startswith(rule['old']) and line not in remaining:
                                line = rule['new'] + line[len(rule['old']):]
                        self.assertIn(line, remaining, '%s の行が消えた: %s' % (relative, line))
                        remaining.remove(line)

    def test_boot_migrates_automatically_and_stays_quiet(self):
        self.copy_fixture(fixture_names()[0])
        text = memory_boot.combined(host='claude-code')
        self.assertEqual(vault_format.status(self.vault), vault_format.CURRENT)
        self.assertNotIn('migrate.py', text)

    def test_print_does_not_write(self):
        self.copy_fixture(fixture_names()[0])
        memory_boot.memory_context(host='claude-code', side_effects=False)
        self.assertFalse((self.vault / '.agent' / 'format.json').exists())

    def test_dry_run_writes_nothing(self):
        self.copy_fixture(fixture_names()[0])
        report = migrate.run(self.vault, dry_run=True)
        self.assertEqual([s['id'] for s in report['pending']], ['0001-format-marker', '0002-theme-keys', '0003-schedule-labels', '0005-project-folders', '0007-entry-in-index'])
        self.assertEqual(report['applied'], [])
        self.assertFalse((self.vault / '.agent').exists())

    def test_cli_json(self):
        self.copy_fixture(fixture_names()[0])
        env = dict(os.environ, PYTHONUTF8='1', PYTHONIOENCODING='utf-8')
        done = subprocess.run([sys.executable, '-X', 'utf8', str(SCRIPTS / 'migrate.py'), '--vault', str(self.vault), '--json'],
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env, timeout=120)
        self.assertEqual(done.returncode, 0, done.stderr.decode('utf-8', 'replace'))
        self.assertEqual(json.loads(done.stdout.decode('utf-8'))['applied'], ['0001-format-marker', '0002-theme-keys', '0003-schedule-labels', '0005-project-folders', '0007-entry-in-index'])


class NewerFormat(Base):
    def make_newer(self):
        self.copy_fixture(fixture_names()[-1])
        (self.vault / '.agent').mkdir(exist_ok=True)
        (self.vault / '.agent' / 'format.json').write_text(json.dumps({'format': vault_format.FORMAT + 5, 'written_by': 'future 9.0.0'}), encoding='utf-8')

    def test_status_and_ensure_writable(self):
        self.make_newer()
        self.assertEqual(vault_format.status(self.vault), vault_format.NEWER)
        with self.assertRaises(vault_format.FormatTooNew) as caught:
            vault_format.ensure_writable(self.vault)
        self.assertIn('更新', str(caught.exception))

    def test_append_refuses_and_leaves_files_alone(self):
        self.make_newer()
        before = user_lines(self.vault)
        code, report = self.append('decision', '--field', '仕事', '--text', '書かれてはいけない')
        self.assertEqual(code, 1)
        self.assertFalse(report['ok'])
        self.assertIn('更新', report['reason'])
        self.assertEqual(user_lines(self.vault), before)

    def test_vault_tools_lock_refuses(self):
        self.make_newer()
        with self.assertRaises(ValueError):
            with vault_tools.locked(self.vault):
                self.fail('ロックの中へ入れてはいけない')

    def test_boot_says_read_only_and_migrate_does_nothing(self):
        self.make_newer()
        text = memory_boot.combined(host='claude-code')
        self.assertIn('読むだけ', text)
        self.assertIn('更新', text)
        report = migrate.run(self.vault)
        self.assertTrue(report['read_only'])
        self.assertEqual(report['applied'], [])
        self.assertEqual(vault_format.read_format(self.vault), vault_format.FORMAT + 5)

    def test_unreadable_marker_is_left_alone(self):
        self.copy_fixture(fixture_names()[0])
        (self.vault / '.agent').mkdir()
        marker = self.vault / '.agent' / 'format.json'
        marker.write_text('{壊れた', encoding='utf-8')
        self.assertEqual(vault_format.status(self.vault), vault_format.UNREADABLE)
        report = migrate.run(self.vault)
        self.assertFalse(report['ok'])
        self.assertEqual(marker.read_text(encoding='utf-8'), '{壊れた')
        vault_format.ensure_writable(self.vault)   # 読めない印では書き込みを止めない


class Locking(Base):
    def test_lock_held_means_nothing_happens(self):
        self.copy_fixture(fixture_names()[0])
        with vault_tools.locked(self.vault):
            report = migrate.run(self.vault)
        self.assertTrue(report['busy'])
        self.assertEqual(report['applied'], [])
        self.assertFalse((self.vault / '.agent' / 'format.json').exists())
        self.assertEqual(migrate.run(self.vault)['applied'], ['0001-format-marker', '0002-theme-keys', '0003-schedule-labels', '0005-project-folders', '0007-entry-in-index'])


class ConfirmSteps(Base):
    def fake_steps(self):
        calls = []

        def files(vault):
            return [Path(vault) / 'decisions.md']

        def apply(vault):
            calls.append(1)
        fake = migrate.Step('0002-fake-move', 1, 2, True, '試験用の段（文章のファイルを動かす想定）', files, apply)
        return [migrate.MIGRATIONS[0], fake], calls

    def test_confirm_step_is_not_applied_without_permission(self):
        self.copy_fixture('0.14.0')
        steps, calls = self.fake_steps()
        with mock.patch.object(migrate, 'MIGRATIONS', steps), mock.patch.object(vault_format, 'FORMAT', 2):
            first = migrate.run(self.vault)
            self.assertEqual(first['applied'], ['0001-format-marker'])
            self.assertEqual([s['id'] for s in first['needs_confirm']], ['0002-fake-move'])
            self.assertEqual(calls, [])
            self.assertEqual(vault_format.read_format(self.vault), 1)
            self.assertFalse((self.vault / '.agent' / 'backups' / 'migrations').exists())
            # セッション開始の文脈は、利用者に尋ねる一文を出す
            text = memory_boot.local_context(self.vault, side_effects=True)
            self.assertIn('migrate.py --yes', text)
            self.assertIn('控えを取ってから', text)
            self.assertEqual(calls, [])
            before = (self.vault / 'decisions.md').read_text(encoding='utf-8')
            second = migrate.run(self.vault, allow_confirm=True)
            self.assertEqual(second['applied'], ['0002-fake-move'])
            self.assertEqual(calls, [1])
            self.assertEqual(vault_format.read_format(self.vault), 2)
            self.assertEqual(len(second['backups']), 1)
            backup = self.vault / second['backups'][0]
            self.assertTrue(second['backups'][0].startswith('.agent/backups/migrations/'))
            self.assertEqual(backup.read_text(encoding='utf-8'), before)
            self.assertEqual(migrate.run(self.vault, allow_confirm=True)['applied'], [])
            log = (self.vault / '.agent' / 'migrations.log').read_text(encoding='utf-8').splitlines()
            self.assertEqual([l.split()[2] for l in log], ['0001-format-marker', '0002-fake-move'])

    def test_backup_never_overwrites(self):
        self.copy_fixture('0.14.0')
        target = self.vault / 'decisions.md'
        first = migrate.backup_files(self.vault, [target], '2026-01-01')
        target.write_text('別の中身\n', encoding='utf-8')
        second = migrate.backup_files(self.vault, [target], '2026-01-01')
        self.assertNotEqual(first, second)
        self.assertEqual(len(set(first + second)), 2)
        self.assertEqual((self.vault / first[0]).read_text(encoding='utf-8') != '別の中身\n', True)
        self.assertEqual(migrate.backup_files(self.vault, [self.vault / 'missing.md'], '2026-01-01'), [])


class NewVault(unittest.TestCase):
    def test_setup_writes_the_marker_for_a_new_vault_only(self):
        import setup
        with tempfile.TemporaryDirectory() as folder:
            home = Path(folder)
            env = {'HOME': str(home), 'USERPROFILE': str(home), 'WORK_AGENT_CONFIG': str(home / 'config.json'), 'CLAUDE_CONFIG_DIR': str(home / '.claude')}
            with mock.patch.dict(os.environ, env):
                os.environ.pop('WORK_AGENT_VAULT', None)
                fresh = home / 'new'
                setup.run(str(fresh), 'claude-code', assume_yes=True, out=lambda *_: None)
                self.assertEqual(vault_format.status(fresh), vault_format.CURRENT)
                old = home / 'old'
                shutil.copytree(str(FIXTURES / fixture_names()[0]), str(old))
                setup.run(str(old), 'claude-code', assume_yes=True, overwrite_config=True, out=lambda *_: None)
                self.assertEqual(vault_format.status(old), vault_format.LEGACY)


if __name__ == '__main__':
    unittest.main()
