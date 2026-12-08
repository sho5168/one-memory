"""案件の記憶（recall_project・source_cards・project_note_format・checked_storage）と、業務フォルダの決め方・手順文の確認（標準ライブラリだけ）。

personal-work-agent の tests/test_project_memory.py のうち、案件の記憶の部分を移した（0.19.0）。
- Python の版による失敗（hashlib.file_digest は 3.11 以上）
- 確認事項の状態の移り変わり（未質問 → 回答待ち → 解決済み）
- 改行コード CRLF のノート
- 業務フォルダ（business_folder）の優先順位・JSON の名札 recall_project/1
"""
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import types
import unittest
from argparse import Namespace
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / 'scripts'
sys.path.insert(0, str(SCRIPTS))

import checked_storage  # noqa: E402
import memory_hooks  # noqa: E402
import project_note_format  # noqa: E402
import recall_project  # noqa: E402
import source_cards  # noqa: E402
import vault_format  # noqa: E402
import vault_names  # noqa: E402


NOTE = (
    '# 帳票の締め処理\n'
    '- 記憶状態: 現行\n'
    '- 適用条件: 月末の締め\n'
    '\n'
    '## 内容\n'
    '締め処理は前日までに承認を取る。\n'
    '- 確認事項[Q1] 未質問 締め処理の承認者が二通りある\n'
    '- 確認事項[Q2] 回答待ち 締め処理の期限\n'
)


def can_symlink(folder):
    target = Path(folder) / 'probe-target'
    target.write_text('x')
    try:
        os.symlink(str(target), str(Path(folder) / 'probe-link'))
        return True
    except (OSError, NotImplementedError):
        return False


class Base(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.base = Path(self.folder.name).resolve()
        self.vault = self.base / 'vault'
        self.project = self.vault / 'work' / 'alpha'
        (self.project / 'Lessons').mkdir(parents=True)
        self.env = {
            'WORK_AGENT_VAULT': str(self.vault),
            'WORK_AGENT_CONFIG': str(self.base / 'no-config.json'),
            'CODEX_HOME': str(self.base / 'codex'),
            'PYTHONUTF8': '1',
        }
        patcher = mock.patch.dict(os.environ, self.env)
        patcher.start()
        self.addCleanup(patcher.stop)

    def note(self, name='締め処理.md', text=NOTE, newline='\n'):
        path = self.project / 'Lessons' / name
        path.write_bytes(text.replace('\n', newline).encode('utf-8'))
        return path

    def transition(self, action, note, issue='Q1', answer=None, condition=None):
        args = Namespace(project='work/alpha', note=str(note.relative_to(self.vault)), id=issue,
                         action=action, answer=answer, condition=condition)
        return recall_project.transition(self.vault, args)


class SourceCardTests(Base):
    def test_fingerprint_works_without_file_digest(self):
        # hashlib.file_digest が無い 3.9・3.10 と同じ状況にして、分けて読んでも同じ値になることを確かめる
        data = os.urandom(5000)
        path = self.base / 'blob.bin'
        path.write_bytes(data)
        fake = types.SimpleNamespace(sha256=hashlib.sha256)
        with mock.patch.object(source_cards, 'hashlib', fake), mock.patch.object(source_cards, 'CHUNK', 7):
            self.assertEqual(source_cards.fingerprint(path), hashlib.sha256(data).hexdigest())

    def test_register_stores_vault_relative_path_and_verifies(self):
        source = self.project / 'docs' / 'spec.xlsx'
        source.parent.mkdir()
        source.write_bytes(b'v1')
        card = Path(source_cards.register(self.project, 'spec', source, '第3版', '一覧', '帳票の設計書', self.vault))
        text = card.read_text(encoding='utf-8')
        self.assertIn('- 原本: work/alpha/docs/spec.xlsx\n', text)
        self.assertNotIn(str(self.base), text)
        found = source_cards.search_cards(self.project, {'設計書'}, self.vault)
        self.assertEqual(len(found), 1)
        self.assertTrue(found[0]['verified'])
        source.write_bytes(b'v2')
        self.assertFalse(source_cards.search_cards(self.project, {'設計書'}, self.vault)[0]['verified'])

    def test_register_rejects_source_outside_vault(self):
        outside = self.base / 'outside.pdf'
        outside.write_bytes(b'%PDF')
        with self.assertRaises(ValueError):
            source_cards.register(self.project, 'manual', outside, '1', '3', '手順書', self.vault)

    def test_card_pointing_outside_vault_is_not_verified(self):
        outside = self.base / 'outside.xlsx'
        outside.write_bytes(b'x')
        cards = self.project / 'Source-Cards'
        cards.mkdir()
        sha = hashlib.sha256(b'x').hexdigest()
        for key, value in (('abs', str(outside)), ('up', '../outside.xlsx'), ('up2', 'work/../../outside.xlsx')):
            (cards / (key + '.md')).write_text(f'# {key}\n\n- 用途: 設計書\n- 原本: {value}\n- SHA256: {sha}\n',
                                               encoding='utf-8')
        for item in source_cards.search_cards(self.project, {'設計書'}, self.vault):
            self.assertFalse(item['verified'], item)

    def test_crlf_card_fields(self):
        source = self.project / 'spec.xls'
        source.write_bytes(b'abc')
        cards = self.project / 'Source-Cards'
        cards.mkdir()
        sha = hashlib.sha256(b'abc').hexdigest()
        (cards / 'spec.md').write_bytes(
            f'# spec\r\n\r\n- 用途: 設計書\r\n- 原本: work/alpha/spec.xls\r\n- SHA256: {sha}\r\n'.encode('utf-8'))
        item = source_cards.search_cards(self.project, {'設計書'}, self.vault)[0]
        self.assertEqual(item['原本'], 'work/alpha/spec.xls')
        self.assertTrue(item['verified'])


class IssueTransitionTests(Base):
    def test_ask_then_resolve(self):
        note = self.note()
        self.assertEqual(self.transition('ask', note), {'ask': True, 'state': '回答待ち'})
        self.assertIn('- 確認事項[Q1] 回答待ち 締め処理の承認者が二通りある\n', note.read_text(encoding='utf-8'))
        # 回答待ちを再び質問しない
        self.assertEqual(self.transition('ask', note), {'ask': False})
        with self.assertRaises(ValueError):
            self.transition('resolve', note, answer='課長', condition=None)
        self.assertEqual(self.transition('resolve', note, answer='課長', condition='月末の締め'),
                         {'ask': False, 'state': '解決済み'})
        text = note.read_text(encoding='utf-8')
        self.assertRegex(text, r'- 確認事項\[Q1\] 解決済み 締め処理の承認者が二通りある ／ 回答: 課長 ／ 適用条件: 月末の締め ／ \d{4}-\d{2}-\d{2}\n')
        with self.assertRaises(ValueError):
            self.transition('resolve', note, answer='部長', condition='月末の締め')
        # ロックはプラグイン既定の .agent/ の下。保管庫の Attachments/ は作らない
        self.assertTrue((self.vault / '.agent' / 'locks' / 'project-issues.lock').is_file())
        self.assertFalse((self.vault / 'Attachments').exists())

    def test_resolve_rejects_multiline_answer(self):
        note = self.note()
        with self.assertRaises(ValueError):
            self.transition('resolve', note, answer='課長\n部長', condition='月末')
        self.assertEqual(note.read_text(encoding='utf-8'), NOTE)

    def test_unknown_issue(self):
        with self.assertRaises(ValueError):
            self.transition('ask', self.note(), issue='Q9')

    def test_search_buckets_issues_by_state(self):
        self.note()
        result = recall_project.recall(self.vault, 'work/alpha', '締め処理')
        self.assertEqual(result['lessons'], ['work/alpha/Lessons/締め処理.md'.replace('/', os.sep)])
        self.assertEqual([x['id'] for x in result['questions']], ['Q1'])
        self.assertEqual([x['id'] for x in result['pending']], ['Q2'])
        self.assertEqual(result['decisions'], [])
        self.assertNotIn('notice', result)


class CrlfTests(Base):
    def test_transition_keeps_crlf(self):
        note = self.note(newline='\r\n')
        self.transition('ask', note)
        self.transition('resolve', note, answer='課長', condition='月末')
        raw = note.read_bytes()
        self.assertEqual(raw.count(b'\n'), raw.count(b'\r\n'))
        self.assertNotIn(b'\r \xef\xbc\x8f', raw)   # 回答の追記が CR の後ろに付かない
        self.assertRegex(raw.decode('utf-8'), r'解決済み 締め処理の承認者が二通りある ／ 回答: 課長 ／ 適用条件: 月末 ／ [\d-]+\r\n')

    def test_search_details_have_no_cr(self):
        self.note(newline='\r\n')
        result = recall_project.recall(self.vault, 'work/alpha', '締め処理')
        self.assertTrue(result['lessons'])
        for item in result['questions'] + result['pending']:
            self.assertFalse(item['detail'].endswith('\r'))

    def test_lifecycle_ignores_cr(self):
        self.assertEqual(project_note_format.lifecycle('# x\r\n- 記憶状態: 現行\r\n')['status'], '現行')
        self.assertEqual(project_note_format.lifecycle('# x\r\n- 記憶状態: 廃止\r\n- 後継: なし\r\n')['status'], '廃止')


class LayoutTests(Base):
    def test_standard_layout_file_gets_guidance(self):
        projects = self.vault / 'work' / 'projects'
        projects.mkdir()
        (projects / '案件A.md').write_text('# 案件A\n', encoding='utf-8')
        for name in ('work/projects/案件A.md', 'work/projects/案件A'):
            with self.assertRaises(recall_project.ProjectError) as caught:
                recall_project.project_root(self.vault, name)
            self.assertIn('Lessons/', str(caught.exception))
            self.assertIn('対応していません', str(caught.exception))

    def test_cli_error_is_friendly(self):
        (self.vault / 'work' / 'projects').mkdir()
        (self.vault / 'work' / 'projects' / 'b.md').write_text('# b\n', encoding='utf-8')
        done = subprocess.run([sys.executable, '-X', 'utf8', str(SCRIPTS / 'recall_project.py'), 'search',
                               '--project', 'work/projects/b.md', '--query', 'x'],
                              capture_output=True, text=True, encoding='utf-8', env={**os.environ, **self.env})
        self.assertEqual(done.returncode, 2)
        self.assertIn('エラー:', done.stderr)
        self.assertNotIn('Traceback', done.stderr)

    def test_folder_without_lessons_returns_notice(self):
        (self.vault / 'work' / 'beta').mkdir()
        result = recall_project.recall(self.vault, 'work/beta', 'x')
        self.assertIn('notice', result)

    def test_outside_business_root(self):
        (self.vault / 'diary').mkdir()
        with self.assertRaises(recall_project.ProjectError):
            recall_project.project_root(self.vault, 'diary')

    def test_symlinked_note_outside_project_is_skipped(self):
        if not can_symlink(self.base):
            self.skipTest('シンボリックリンクを作れない環境')
        self.note()
        outside = self.base / 'outside.md'
        outside.write_text(NOTE, encoding='utf-8')
        os.symlink(str(outside), str(self.project / 'Lessons' / 'link.md'))
        result = recall_project.recall(self.vault, 'work/alpha', '締め処理')
        self.assertEqual(len(result['lessons']), 1)
        self.assertTrue(result['lessons'][0].endswith('締め処理.md'))



class BusinessFolderTests(unittest.TestCase):
    """業務フォルダ: 差し込み口 → 表のキー business → ラベルの推定 → work。"""

    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.vault = Path(self.folder.name).resolve() / 'vault'
        self.vault.mkdir()

    def settings(self, rows, keyed=False):
        head = '| ラベル | フォルダ | キー |\n|---|---|---|\n' if keyed else '| ラベル | フォルダ |\n|---|---|\n'
        (self.vault / 'settings.md').write_text('## テーマ別フォルダの構成\n\n' + head + '\n'.join(rows) + '\n', encoding='utf-8')

    def test_default_without_settings(self):
        self.assertEqual(vault_names.business_folder(self.vault), 'work')
        self.assertEqual(vault_names.business_folder(None), 'work')

    def test_key_column_wins(self):
        self.settings(['| 仕事の進め方・好み | profile/ | profile |', '| 取引先の案件 | clients/ | business |'], keyed=True)
        self.assertEqual(vault_names.business_folder(self.vault), 'clients')

    def test_labels_are_guessed_without_key_column(self):
        # 案件・業務の行が先。「仕事の進め方・好み」（本人のこと）の行は後回し
        self.settings(['| 仕事の進め方・好み・関わる人 | profile/ |', '| 案件・業務 | jobs/ |', '| 調べもの | research/ |'])
        self.assertEqual(vault_names.business_folder(self.vault), 'jobs')

    def test_shigoto_label_is_second_choice(self):
        self.settings(['| 仕事のこと | office/ |', '| 調べもの | research/ |'])
        self.assertEqual(vault_names.business_folder(self.vault), 'office')

    def test_personal_row_is_used_only_when_nothing_else_matches(self):
        self.settings(['| 仕事の進め方・好み | profile/ |'])
        self.assertEqual(vault_names.business_folder(self.vault), 'profile')

    def test_extension_hook_comes_first(self):
        self.settings(['| 取引先の案件 | clients/ | business |'], keyed=True)
        ext = types.SimpleNamespace(business_root=lambda vault, names: 'custom/area')
        with mock.patch.object(memory_hooks, '_ext', ext), mock.patch.object(memory_hooks, '_loaded', True):
            self.assertEqual(vault_names.business_folder(self.vault), 'custom/area')
            self.assertEqual(vault_names.business_folder(None), 'custom/area')

    def test_extension_hook_none_or_unsafe_falls_through(self):
        self.settings(['| 取引先の案件 | clients/ | business |'], keyed=True)
        for value in (None, '', '../outside', '/abs', 'C:/x', 3):
            ext = types.SimpleNamespace(business_root=lambda vault, names, v=value: v)
            with mock.patch.object(memory_hooks, '_ext', ext), mock.patch.object(memory_hooks, '_loaded', True):
                self.assertEqual(vault_names.business_folder(self.vault), 'clients', value)

    def test_failing_extension_hook_is_ignored(self):
        def boom(vault, names):
            raise RuntimeError('x')
        with mock.patch.object(memory_hooks, '_ext', types.SimpleNamespace(business_root=boom)), mock.patch.object(memory_hooks, '_loaded', True):
            self.assertEqual(vault_names.business_folder(self.vault), 'work')

    def test_recall_follows_the_business_folder(self):
        self.settings(['| 取引先の案件 | clients/ | business |'], keyed=True)
        lessons = self.vault / 'clients' / 'beta' / 'Lessons'
        lessons.mkdir(parents=True)
        (lessons / '締め処理.md').write_text(NOTE, encoding='utf-8')
        result = recall_project.recall(self.vault, 'clients/beta', '締め処理')
        self.assertEqual(len(result['lessons']), 1)
        with self.assertRaises(recall_project.ProjectError) as caught:
            recall_project.project_root(self.vault, 'work/beta')
        self.assertIn('clients/', str(caught.exception))


class ContractTests(Base):
    def run_cli(self, *args):
        return subprocess.run([sys.executable, '-X', 'utf8', str(SCRIPTS / 'recall_project.py')] + list(args),
                              capture_output=True, text=True, encoding='utf-8', env={**os.environ, **self.env})

    def test_search_json_keeps_the_contract_name_and_keys(self):
        self.note()
        done = self.run_cli('search', '--project', 'work/alpha', '--query', '締め処理')
        self.assertEqual(done.returncode, 0, done.stderr)
        data = json.loads(done.stdout)
        self.assertEqual(data['contract'], 'recall_project/1')
        self.assertEqual(list(data), ['contract', 'lessons', 'relations', 'source_cards', 'questions', 'pending', 'decisions'])
        self.assertEqual(len(data['questions']), 1)

    def test_ask_and_resolve_through_the_cli(self):
        note = self.note()
        rel = str(note.relative_to(self.vault))
        done = self.run_cli('ask', '--project', 'work/alpha', '--note', rel, '--id', 'Q1')
        self.assertEqual(json.loads(done.stdout), {'contract': 'recall_project/1', 'ask': True, 'state': '回答待ち'})
        done = self.run_cli('resolve', '--project', 'work/alpha', '--note', rel, '--id', 'Q1', '--answer', 'A', '--condition', '月末')
        self.assertEqual(json.loads(done.stdout)['state'], '解決済み')


class CheckedStorageTests(Base):
    def test_write_checked_detects_concurrent_update(self):
        path = self.base / 'x.md'
        checked_storage.write_checked(path, b'one', None)
        with self.assertRaises(ValueError):
            checked_storage.write_checked(path, b'two', None)
        checked_storage.write_checked(path, b'two', hashlib.sha256(b'one').hexdigest())
        self.assertEqual(path.read_bytes(), b'two')

    def test_newer_format_vault_is_read_only(self):
        marker = self.vault / '.agent' / vault_format.MARKER
        marker.parent.mkdir(parents=True)
        marker.write_text(json.dumps({'format': vault_format.FORMAT + 1, 'written_by': 'future'}), encoding='utf-8')
        with self.assertRaises(vault_format.FormatTooNew):
            checked_storage.write_checked(self.project / 'Lessons' / 'new.md', b'x', None)
        self.assertFalse((self.project / 'Lessons' / 'new.md').exists())

    def test_notes_without_a_format_marker_are_writable(self):
        target = self.project / 'Lessons' / 'new.md'
        checked_storage.write_checked(target, 'あ'.encode('utf-8'), None)
        self.assertTrue(target.is_file())


class ProjectRulesTests(unittest.TestCase):
    def test_rules_do_not_embed_a_vault_and_use_the_running_interpreter(self):
        text = recall_project.project_rules()
        self.assertNotIn('--vault', text)
        self.assertIn(recall_project.shell_quote(sys.executable), text)
        self.assertIn('recall_project.py', text)
        self.assertTrue(text.startswith('案件が特定できたら '))

    def test_shell_quote(self):
        if os.name == 'nt':
            self.assertEqual(recall_project.shell_quote("C:/a b/$work/O'Brien"), "'C:/a b/$work/O''Brien'")
        else:
            self.assertEqual(recall_project.shell_quote("/a b/it's"), "'/a b/it'\"'\"'s'")

    def test_rules_are_not_in_the_default_boot_context(self):
        # 案件の手順文は、外側のプラグインが hook_components で足すもの。既定の文脈（memory_boot）は変えない
        import memory_boot
        self.assertNotIn('案件が特定できたら', memory_boot.combined(host='claude-code'))

    @unittest.skipUnless(os.name == 'nt', 'PowerShell startup command on Windows')
    def test_startup_command_runs_project_search_in_powershell(self):
        with tempfile.TemporaryDirectory() as folder:
            vault = Path(folder)
            lessons = vault / 'work' / 'demo' / 'Lessons'
            lessons.mkdir(parents=True)
            (lessons / 'closing.md').write_text(NOTE, encoding='utf-8')
            command = recall_project.project_rules().split('案件が特定できたら ', 1)[1].split(' --project ', 1)[0]
            done = subprocess.run(['powershell.exe', '-NoProfile', '-Command',
                                   '[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false); '
                                   + command + ' --project work/demo --query closing; exit $LASTEXITCODE'],
                                  env={**os.environ, 'WORK_AGENT_VAULT': folder, 'PYTHONIOENCODING': 'utf-8'},
                                  capture_output=True, text=True, encoding='utf-8')
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertEqual([Path(n).name for n in json.loads(done.stdout)['lessons']], ['closing.md'])


if __name__ == '__main__':
    unittest.main()
