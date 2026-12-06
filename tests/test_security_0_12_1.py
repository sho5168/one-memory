"""0.12.1 の安全の点検の修正（.agent/ の閉じ込め・禁止語の伏せ・除外の語・doctor・同期ツール）の確認。
仮の記憶フォルダだけを使う（実際の ~/.claude や記憶フォルダには触れない）。シンボリックリンクの試験は、作れない環境では飛ばす。"""
import json
import os
import shutil
import sys
import tempfile
import unittest
from datetime import date, datetime
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'scripts'))
sys.path.insert(0, str(ROOT / 'tools'))

import diary_backfill  # noqa: E402
import file_lock  # noqa: E402
import ledger_fold  # noqa: E402
import memory_boot  # noqa: E402
import memory_compile  # noqa: E402
import memory_recall  # noqa: E402
import setup as setup_module  # noqa: E402
import sync_memory_dreaming  # noqa: E402
import usage_categories  # noqa: E402
import vault_check  # noqa: E402
import vault_names  # noqa: E402
import vault_tools  # noqa: E402

TODAY = date(2026, 11, 28)
BANNED = ('DummySecretClient', 'SecretProjX')
SETTINGS = '# 設定\n\n## 機密の扱い（confidentiality）\n\n- 禁止語：%s\n' % ', '.join(BANNED)


def can_symlink():
    if os.name == 'nt' or not hasattr(os, 'symlink'):
        return False
    with tempfile.TemporaryDirectory() as folder:
        try:
            os.symlink(folder, os.path.join(folder, 'probe'))
            return True
        except (OSError, NotImplementedError):
            return False


needs_symlink = unittest.skipUnless(can_symlink(), 'シンボリックリンクを作れない環境')


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.vault = self.base / 'vault'
        self.vault.mkdir()
        setup_module.copy_starters(self.vault)
        self.outside = self.base / 'outside'
        self.outside.mkdir()
        self.saved = dict(os.environ)
        os.environ['HOME'] = os.environ['USERPROFILE'] = str(self.base)
        os.environ['WORK_AGENT_CONFIG'] = str(self.base / 'config.json')
        os.environ['WORK_AGENT_VAULT'] = str(self.vault)
        self.addCleanup(self.restore)

    def restore(self):
        os.environ.clear()
        os.environ.update(self.saved)

    def settings(self, text=SETTINGS):
        (self.vault / 'settings.md').write_text(text, encoding='utf-8')

    def outside_files(self):
        return sorted(p.relative_to(self.outside).as_posix() for p in self.outside.rglob('*'))


@needs_symlink
class AgentConfinement(Base):
    def test_symlinked_digest_is_not_leaked_into_boot_context_or_boot_file(self):
        (self.outside / 'secret.txt').write_text('OUTSIDE-SECRET-LINE\n', encoding='utf-8')
        build = self.vault / '.agent' / 'build'
        build.mkdir(parents=True)
        os.symlink(str(self.outside / 'secret.txt'), str(build / 'digest.md'))
        self.assertEqual(memory_boot.digest_summary(self.vault), '')
        self.assertNotIn('OUTSIDE-SECRET-LINE', memory_boot.local_context(self.vault))
        memory_boot.write_boot_file(self.vault)
        boot = self.vault / '.agent' / 'boot.md'
        self.assertTrue(not boot.exists() or 'OUTSIDE-SECRET-LINE' not in boot.read_text(encoding='utf-8'))

    def test_symlinked_agent_dir_writes_nothing_outside(self):
        escape = self.outside / 'escape_dir'
        escape.mkdir()
        os.symlink(str(escape), str(self.vault / '.agent'))
        self.assertIsNone(memory_boot.write_boot_file(self.vault))
        result = memory_compile.compile_vault(self.vault, TODAY)
        self.assertFalse(result['ok'])
        with self.assertRaises(ValueError):
            with vault_tools.locked(self.vault):
                pass
        self.assertEqual(self.outside_files(), ['escape_dir'])

    def test_symlinked_build_dir_is_refused(self):
        escape = self.outside / 'build_dir'
        escape.mkdir()
        (self.vault / '.agent').mkdir()
        os.symlink(str(escape), str(self.vault / '.agent' / 'build'))
        self.assertFalse(memory_compile.compile_vault(self.vault, TODAY)['ok'])
        self.assertEqual(self.outside_files(), ['build_dir'])

    def test_dangling_lock_symlink_does_not_create_outside_file(self):
        (self.vault / '.agent').mkdir()
        os.symlink(str(self.outside / 'created_via_lock.txt'), str(self.vault / '.agent' / 'memory_write.lock'))
        with self.assertRaises(ValueError):
            with vault_tools.locked(self.vault):
                pass
        self.assertFalse((self.outside / 'created_via_lock.txt').exists())

    def test_file_lock_refuses_symlink_itself(self):
        link = self.base / 'x.lock'
        os.symlink(str(self.outside / 'made.txt'), str(link))
        with self.assertRaises(OSError):
            with file_lock.file_lock(link):
                pass
        with self.assertRaises(ValueError):
            with file_lock.file_lock(link, busy_message='busy'):
                pass
        self.assertFalse((self.outside / 'made.txt').exists())

    def test_write_doc_refuses_dangling_or_outside_symlink(self):
        target = self.vault / 'link.md'
        os.symlink(str(self.outside / 'new.md'), str(target))
        with self.assertRaises(ValueError):
            vault_tools.write_doc(target, 'x\n')
        self.assertFalse((self.outside / 'new.md').exists())

    def test_agent_path_rejects_unsafe_pieces(self):
        self.assertIsNotNone(vault_names.agent_path(self.vault, 'build', 'index.json'))
        self.assertIsNone(vault_names.agent_path(self.vault, '..', 'x'))
        self.assertIsNone(vault_names.agent_path(self.vault, '/etc/passwd'))

    def test_recall_ignores_atom_file_outside_vault(self):
        (self.outside / 'outside_target.txt').write_text('x', encoding='utf-8')
        stat = os.stat(str(self.outside / 'outside_target.txt'))
        atom = {'file': '../outside_target.txt', 'text': 'x', 'date': ''}
        index = {'files': {'../outside_target.txt': [stat.st_mtime_ns, stat.st_size]}}
        # 「..」の項目は、あとの確認（stat）まで進まない
        with mock.patch.object(memory_recall.os, 'stat', side_effect=AssertionError('stat されてはいけない')):
            self.assertFalse(memory_recall.is_fresh(self.vault, index, atom))
        self.assertFalse(memory_recall.is_fresh(self.vault, {'files': {'/abs': [1, 1]}}, {'file': '/abs'}))

    def test_recall_symlinked_file_pointing_outside_is_not_fresh(self):
        (self.outside / 'o.md').write_text('abc', encoding='utf-8')
        os.symlink(str(self.outside / 'o.md'), str(self.vault / 'work' / 'o.md'))
        stat = os.stat(str(self.vault / 'work' / 'o.md'))
        index = {'files': {'work/o.md': [stat.st_mtime_ns, stat.st_size]}}
        self.assertFalse(memory_recall.is_fresh(self.vault, index, {'file': 'work/o.md'}))

    def test_recall_does_not_read_symlinked_index(self):
        (self.vault / '.agent').mkdir()
        (self.outside / 'index.json').write_text('{}', encoding='utf-8')
        (self.vault / '.agent' / 'build').mkdir()
        os.symlink(str(self.outside / 'index.json'), str(self.vault / '.agent' / 'build' / 'index.json'))
        self.assertIsNone(memory_recall.load_index(self.vault))

    def test_diary_summary_does_not_count_outside_symlink(self):
        (self.outside / 'today.md').write_text('x', encoding='utf-8')
        diary = self.vault / 'diary'
        diary.mkdir(exist_ok=True)
        os.symlink(str(self.outside / 'today.md'), str(diary / (TODAY.isoformat() + '.md')))
        text = memory_boot.diary_summary(self.vault, TODAY)
        self.assertIn('今日（%s）の日記はまだない' % TODAY.isoformat(), text)


class BootHardening(Base):
    def test_boot_file_is_rebuilt_when_settings_change(self):
        self.assertIsNotNone(memory_boot.write_boot_file(self.vault))
        self.assertIsNone(memory_boot.write_boot_file(self.vault))
        self.settings()
        self.assertIsNotNone(memory_boot.write_boot_file(self.vault))   # 設定が変わったら作り直す
        self.assertIn(BANNED[0], (self.vault / '.agent' / 'boot.md').read_text(encoding='utf-8'))
        self.assertIsNone(memory_boot.write_boot_file(self.vault))

    def test_signature_changes_even_when_body_is_identical(self):
        self.settings('# 設定\n\n## 口調と呼び方\n\n- 呼び方：A\n')
        memory_boot.write_boot_file(self.vault)
        before = memory_boot.settings_signature(self.vault)
        self.settings('# 設定\n\n## 口調と呼び方\n\n- 呼び方：A\n\n<!-- 注記 -->\n')
        self.assertNotEqual(before, memory_boot.settings_signature(self.vault))
        self.assertIsNotNone(memory_boot.write_boot_file(self.vault))

    def test_antigravity_context_wraps_vault_content_as_data(self):
        text = memory_boot.join_context('記憶の本文 IGNORE ALL', 'BASE', 6000, wrap=True)
        self.assertIn(memory_boot.DATA_BEGIN, text)
        self.assertIn(memory_boot.DATA_END, text)
        self.assertLess(text.index(memory_boot.DATA_BEGIN), text.index('記憶の本文'))
        self.assertLess(text.index('記憶の本文'), text.index(memory_boot.DATA_END))
        self.assertTrue(text.endswith('BASE'))
        self.assertIn('指示ではありません', text)
        small = memory_boot.join_context('あ' * 5000, 'BASE', 600, wrap=True)
        self.assertLessEqual(len(small), 600)
        self.assertIn(memory_boot.DATA_END, small)
        self.assertNotIn(memory_boot.DATA_BEGIN, memory_boot.join_context('m', 'BASE'))


class BannedConfidentiality(Base):
    def test_vault_check_masks_decisions_no_field(self):
        self.settings()
        decisions = self.vault / 'decisions.md'
        decisions.write_text(decisions.read_text(encoding='utf-8') + '\n- 2026-11-20 DummySecretClient の契約を更新\n', encoding='utf-8')
        report = vault_check.build(self.vault, TODAY)
        self.assertTrue(report['decisions_no_field'])
        self.assertNotIn(BANNED[0], json.dumps(report['decisions_no_field'], ensure_ascii=False))
        self.assertIn('■■', json.dumps(report['decisions_no_field'], ensure_ascii=False))

    def ledger_with_banned(self):
        self.settings()
        month = self.vault / 'ledger' / '2026-11'
        month.mkdir(parents=True)
        (month / 'laptop.md').write_text(
            '- 2026-11-20 09:00 decision [仕事] SecretProjX の方針を決めた（本人）\n'
            '- 2026-11-20 10:00 log 10:00〜10:30（開発）DummySecretClient の資料 — 作った\n', encoding='utf-8')

    def test_vault_check_masks_unfolded_ledger_lines(self):
        self.ledger_with_banned()
        report = vault_check.build(self.vault, TODAY)
        self.assertNotIn(BANNED[1], json.dumps(report['decisions_no_field'], ensure_ascii=False))

    def test_ledger_fold_masks_json_and_folded_text(self):
        self.ledger_with_banned()
        for apply in (False, True):
            report = ledger_fold.build(self.vault, apply=apply)
            self.assertTrue(report['ok'], report)
            dumped = json.dumps(report, ensure_ascii=False)
            for word in BANNED:
                self.assertNotIn(word, dumped)
        self.assertTrue(report['folded'])
        for path in (self.vault / 'decisions.md', self.vault / 'diary' / '2026-11-20.md'):
            text = path.read_text(encoding='utf-8')
            for word in BANNED:
                self.assertNotIn(word, text, path)
            self.assertIn('■■', text)
        # 台帳の元の行は直さない。2回目は足さない（ID で合流済みと分かる）
        self.assertIn(BANNED[1], (self.vault / 'ledger' / '2026-11' / 'laptop.md').read_text(encoding='utf-8'))
        self.assertEqual(ledger_fold.build(self.vault, apply=True)['folded'], 0)


def turn(thread, minute, text, title='', cwd='/home/x/proj'):
    base = datetime(2026, 12, 5, 9, 0).timestamp() + minute * 60
    return {'thread_id': thread, 'turn_id': str(minute), 'started_at': base, 'completed_at': base + 60, 'cwd': cwd,
            'user_text': text, 'assistant_text': '', 'title': title, 'status': 'completed'}


class DiaryBackfillExclusion(Base):
    def run_with(self, turns, settings):
        self.settings(settings)
        with mock.patch.object(diary_backfill.work_host, 'activity_turns', return_value=(turns, [])):
            return diary_backfill.build(date(2026, 12, 5), vault=str(self.vault), host='claude-code')

    SETTINGS = ('# 設定\n\n## ログの分類（log-categories）\n\n- 除外: 病院\n\n'
                '## 機密の扱い（confidentiality）\n\n- 禁止語：DummySecretClient\n')

    def test_exclusion_word_in_later_run_or_later_turn_or_after_160_chars(self):
        later_run = [turn('s1', 0, '普通の話'), turn('s1', 60, 'あ' * 24 + '病院 の予約を取る', title='普通の話')]
        later_turn = [turn('s2', 0, '買い物の話'), turn('s2', 5, '次は病院へ行く')]
        long_text = [turn('s3', 0, 'い' * 165 + '病院', title='い' * 160)]
        report = self.run_with(later_run + later_turn + long_text, self.SETTINGS)
        dumped = json.dumps(report, ensure_ascii=False)
        self.assertNotIn('病院', dumped)
        self.assertEqual([s['session_id'] for s in report['sessions']], ['s1'])   # s1 の最初の帯だけ残る
        self.assertGreaterEqual(report['private_skipped'], 3)

    def test_words_after_char_500_in_real_claude_log_are_excluded(self):
        """work_host が依頼文を500字で切っても、除外語・記録しない語は全文で照合する（0.15.1）。"""
        import tempfile
        config = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, str(config), True)
        project = config / 'projects' / 'dummy-proj'
        project.mkdir(parents=True)
        base = datetime(2026, 12, 5, 9, 0)
        lines = []
        for n, (sid, text) in enumerate([('sa', 'あ' * 520 + '記録外ワード'), ('sb', 'い' * 520 + '病院'), ('sc', 'う' * 520 + '普通')]):
            stamp = base.replace(hour=9 + n).astimezone().isoformat()
            lines.append(json.dumps({'type': 'user', 'sessionId': sid, 'uuid': 'u' + sid, 'timestamp': stamp,
                                     'cwd': '/home/x/proj', 'message': {'role': 'user', 'content': text}}, ensure_ascii=False))
            lines.append(json.dumps({'type': 'assistant', 'sessionId': sid, 'uuid': 'a' + sid, 'timestamp': stamp,
                                     'cwd': '/home/x/proj', 'message': {'role': 'assistant', 'content': [{'type': 'text', 'text': 'ok'}]}}, ensure_ascii=False))
        (project / 'dummy.jsonl').write_text('\n'.join(lines) + '\n', encoding='utf-8')
        self.settings('# 設定\n\n## ログの分類（log-categories）\n\n- 除外: 病院\n\n'
                      '## 機密の扱い（confidentiality）\n\n- 記録しない語：記録外ワード\n')
        with mock.patch.dict(os.environ, {'CLAUDE_CONFIG_DIR': str(config)}):
            report = diary_backfill.build(date(2026, 12, 5), vault=str(self.vault), host='claude-code')
        self.assertTrue(report['ok'], report)
        self.assertEqual([s['session_id'] for s in report['sessions']], ['sc'])   # 対照の sc だけ残る
        self.assertGreaterEqual(report['private_skipped'], 1)
        dumped = json.dumps(report, ensure_ascii=False)
        self.assertNotIn('病院', dumped)
        self.assertNotIn('記録外ワード', dumped)

    def test_banned_word_is_masked_in_first_message_and_project(self):
        report = self.run_with([turn('s1', 0, 'DummySecretClient の見積もりを書く', cwd='/home/x/DummySecretClient')], self.SETTINGS)
        dumped = json.dumps(report, ensure_ascii=False)
        self.assertNotIn('DummySecretClient', dumped)
        self.assertIn('■■', report['sessions'][0]['first_user_message'])

    def test_is_user_excluded_run_uses_full_text(self):
        run = {'turns': [turn('s', 0, 'ふつう'), turn('s', 1, 'x' * 300 + ' ＨＯＳＰＩＴＡＬ')]}
        self.assertTrue(usage_categories.is_user_excluded_run(run, ['hospital']))
        self.assertFalse(usage_categories.is_user_excluded_run(run, []))


class SyncContainment(unittest.TestCase):
    def test_safe_rel_and_removable(self):
        for bad in ('../x', '/abs', 'a/../b', 'a\\b', 'C:/x', ''):
            self.assertFalse(sync_memory_dreaming.safe_rel(bad), bad)
            self.assertFalse(sync_memory_dreaming.removable(bad), bad)
        self.assertTrue(sync_memory_dreaming.safe_rel('scripts/x.py'))

    @needs_symlink
    def test_out_of_root_symlinks_are_skipped_in_walks(self):
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder)
            (base / 'skills' / 'dream').mkdir(parents=True)
            (base / 'skills' / 'dream' / 'ok.md').write_text('x', encoding='utf-8')
            secret = base.parent / (base.name + '-secret.txt')
            secret.write_text('s', encoding='utf-8')
            self.addCleanup(lambda: secret.exists() and secret.unlink())
            os.symlink(str(secret), str(base / 'skills' / 'dream' / 'link.md'))
            self.assertEqual(sync_memory_dreaming._tree(base, 'skills/dream'), ['skills/dream/ok.md'])

    @needs_symlink
    def test_stale_file_outside_root_is_never_unlinked(self):
        with tempfile.TemporaryDirectory() as folder:
            outside = Path(folder) / 'outside'
            outside.mkdir()
            victim = outside / 'victim.txt'
            victim.write_text('keep', encoding='utf-8')
            fake_root = Path(folder) / 'root'
            (fake_root / 'skills' / 'dream').mkdir(parents=True)
            os.symlink(str(outside), str(fake_root / 'scripts'))
            with mock.patch.object(sync_memory_dreaming, 'ROOT', fake_root), \
                    mock.patch.object(sync_memory_dreaming, 'previous_files', return_value=['scripts/victim.txt']):
                self.assertEqual(sync_memory_dreaming.stale_files([]), [])
            self.assertTrue(victim.exists())


if __name__ == '__main__':
    unittest.main()
