"""台帳（端末ごとの追記だけのファイル。ledger.py・ledger_fold.py と、書く・読む側の台帳対応）の確認（標準ライブラリだけ）。"""
import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from datetime import date, datetime
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'scripts'))

import diary_backfill  # noqa: E402
import ledger  # noqa: E402
import ledger_fold  # noqa: E402
import memory_append  # noqa: E402
import memory_boot  # noqa: E402
import memory_compile  # noqa: E402
import memory_recall  # noqa: E402
import setup as setup_script  # noqa: E402
import vault_check  # noqa: E402
import vault_tools  # noqa: E402
import work_config  # noqa: E402

DAY = date(2026, 11, 28)
TODAY = date(2026, 11, 28)
JST = vault_tools.JST


def at(hour, minute, day=DAY):
    return datetime(day.year, day.month, day.day, hour, minute, tzinfo=JST)


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode('utf-8'))


def read(path):
    return Path(path).read_bytes().decode('utf-8')


def snapshot(folder):
    """フォルダの中の全ファイルの {相対パス: 中身}（.agent は除く）。"""
    result = {}
    for path in sorted(Path(folder).rglob('*')):
        rel = path.relative_to(folder)
        if path.is_file() and '.agent' not in rel.parts:
            result[rel.as_posix()] = path.read_bytes()
    return result


class LedgerCase(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.root = Path(self.folder.name)

    def on(self):
        (self.root / 'ledger').mkdir(exist_ok=True)

    def decision(self, field, text, device='pc-a', day=DAY, now=None, **extra):
        return memory_append.append_decision(self.root, field, text, day, now=now or at(9, 0), device=device, **extra)

    def log(self, text, start='10:00', end='10:30', category='開発', device='pc-a', day=DAY, now=None, **extra):
        return memory_append.append_log(self.root, text, start, day, end, category, now=now or at(10, 31), device=device, **extra)


class DeviceName(unittest.TestCase):
    def test_sanitize(self):
        self.assertEqual(work_config.sanitize_device('My-PC_01.local'), 'my-pc-01-local')
        self.assertEqual(work_config.sanitize_device('  日本語のPC '), 'pc')
        self.assertEqual(work_config.sanitize_device('日本語'), '')
        self.assertEqual(work_config.sanitize_device('a' * 40), 'a' * 24)
        self.assertEqual(work_config.sanitize_device('x' * 23 + '-' + 'y' * 5), 'x' * 23)

    def test_env_overrides_config_and_hostname(self):
        with tempfile.TemporaryDirectory() as folder:
            config = Path(folder) / 'config.json'
            config.write_text(json.dumps({'device': 'From-Config'}), encoding='utf-8')
            with mock.patch.dict(os.environ, {'WORK_AGENT_CONFIG': str(config)}):
                os.environ.pop('WORK_AGENT_DEVICE', None)
                self.assertEqual(work_config.device(), 'from-config')
                with mock.patch.dict(os.environ, {'WORK_AGENT_DEVICE': 'Desk Top 2'}):
                    self.assertEqual(work_config.device(), 'desk-top-2')

    def test_hostname_default_and_fallback(self):
        with tempfile.TemporaryDirectory() as folder:
            with mock.patch.dict(os.environ, {'WORK_AGENT_CONFIG': str(Path(folder) / 'none.json')}):
                os.environ.pop('WORK_AGENT_DEVICE', None)
                with mock.patch('socket.gethostname', return_value='Laptop-AB12.example.local'):
                    self.assertEqual(work_config.device(), 'laptop-ab12')
                with mock.patch('socket.gethostname', return_value='日本語'):
                    self.assertEqual(work_config.device(), 'device')


class Append(LedgerCase):
    def test_off_without_folder_keeps_old_behavior(self):
        result = self.decision('仕事', '従来の書き方')
        self.assertTrue(result['ok'] and 'ledger' not in result)
        self.assertEqual(Path(result['path']), self.root / 'decisions.md')
        self.assertIn('- 2026-11-28 [仕事] 従来の書き方\n', read(self.root / 'decisions.md'))
        self.assertFalse((self.root / 'ledger').exists())
        self.log('話題 — やった')
        self.assertIn('（開発）話題 — やった', read(self.root / 'diary' / '2026-11-28.md'))
        with self.assertRaises(ValueError):
            self.decision('仕事', '別の件', replaces='abc123')

    def test_decision_goes_to_ledger_with_id(self):
        self.on()
        result = self.decision('仕事', '週次会議は火曜（本人の言葉）')
        self.assertTrue(result['ok'] and result['ledger'] and not result['duplicate'])
        path = self.root / 'ledger' / '2026-11' / 'pc-a.md'
        self.assertEqual(Path(result['path']), path)
        self.assertFalse((self.root / 'decisions.md').exists())
        ident = ledger.atom_id('2026-11-28', 'decision', '[仕事] 週次会議は火曜（本人の言葉）')
        self.assertEqual(result['id'], ident)
        self.assertRegex(ident, r'^[0-9a-f]{6}$')
        self.assertIn('- 2026-11-28 09:00 decision [仕事] 週次会議は火曜（本人の言葉） ^%s\n' % ident, read(path))
        self.assertTrue(read(path).startswith('# 台帳 2026-11（pc-a）'))
        atoms = ledger.read_atoms(self.root)
        self.assertEqual([(a['kind'], a['date'], a['id']) for a in atoms], [('decision', '2026-11-28', ident)])

    def test_log_goes_to_ledger_and_appends_only(self):
        self.on()
        first = self.log('話題一 — やった')
        before = read(first['path'])
        second = self.log('話題二 — やった', start='11:00', end='11:20', now=at(11, 21))
        after = read(second['path'])
        self.assertEqual(first['path'], second['path'])
        self.assertTrue(after.startswith(before.rstrip('\n')))
        self.assertIn('- 2026-11-28 10:31 log 10:00〜10:30（開発）話題一 — やった ^', after)
        self.assertIn('- 2026-11-28 11:21 log 11:00〜11:20（開発）話題二 — やった ^', after)
        self.assertFalse((self.root / 'diary').exists())

    def test_old_form_log_and_replaces_marker(self):
        self.on()
        result = memory_append.append_log(self.root, '古い形の話題', '09:15', DAY, now=at(9, 16), device='pc-a')
        self.assertIn(' log 09:15 古い形の話題 ^', read(result['path']))
        first = self.decision('仕事', '期限は金曜')
        second = self.decision('仕事', '期限は来週月曜に変更', replaces=first['id'], now=at(9, 5))
        self.assertIn('（置換: ^%s）' % first['id'], read(second['path']))
        self.assertEqual(ledger.superseded(ledger.read_atoms(self.root)), {first['id']})
        with self.assertRaises(ValueError):
            self.decision('仕事', 'x', replaces='zzz')

    def test_cli_reports_ledger_file(self):
        self.on()
        out = io.StringIO()
        with mock.patch.dict(os.environ, {'WORK_AGENT_DEVICE': 'Cli Box'}), contextlib.redirect_stdout(out):
            code = memory_append.main(['--vault', str(self.root), 'decision', '--field', '学び', '--text', 'CLI から', '--date', '2026-11-28'])
        report = json.loads(out.getvalue())
        self.assertEqual(code, 0)
        self.assertTrue(report['ledger'])
        self.assertTrue(report['path'].endswith('cli-box.md'))
        self.assertTrue(report['boot_file'] and report['build_index'])

    def test_duplicate_across_view_and_ledger(self):
        self.on()
        write(self.root / 'decisions.md', '# 決定ログ\n\n- 2026-11-28 [仕事] すでに決定ログにある ^%s\n- 2026-11-28 [家] 印の無い行\n'
              % ledger.atom_id('2026-11-28', 'decision', '[仕事] すでに決定ログにある'))
        self.assertTrue(self.decision('仕事', 'すでに決定ログにある')['duplicate'])
        self.assertTrue(self.decision('家', '印の無い行')['duplicate'])
        first = self.decision('仕事', '台帳に書く')
        self.assertFalse(first['duplicate'])
        self.assertTrue(self.decision('仕事', '台帳に書く', device='pc-b')['duplicate'])   # 別の端末でも
        self.assertFalse((self.root / 'ledger' / '2026-11' / 'pc-b.md').exists())
        self.log('話題 — 内容')
        self.assertTrue(self.log('話題 — 内容', device='pc-b')['duplicate'])
        write(self.root / 'diary' / '2026-11-28.md', '# 2026-11-28\n\n## ログ\n- 13:00〜13:10（文章）日記側の行 ^abcdef\n')
        self.assertTrue(self.log('日記側の行', start='13:00', end='13:10', category='文章', device='pc-b')['duplicate'])

    def test_rules_text_mentions_ledger_only_when_on(self):
        names = ledger.vault_names.parse('')
        self.assertNotIn('台帳', memory_boot.rules(names))
        self.assertNotIn('台帳', memory_boot.RULES)
        text = memory_boot.rules(names, None, 'pc-a')
        self.assertIn('ledger/YYYY-MM/pc-a.md', text)
        self.on()
        write(self.root / 'settings.md', '# 設定\n')
        with mock.patch.dict(os.environ, {'WORK_AGENT_DEVICE': 'pc-a'}):
            self.assertIn('台帳モード', memory_boot.local_context(self.root, TODAY))
        (self.root / 'ledger').rmdir()
        self.assertNotIn('台帳', memory_boot.local_context(self.root, TODAY))


class Union(LedgerCase):
    def setUp(self):
        super().setUp()
        self.on()
        write(self.root / 'decisions.md', '# 決定ログ\n\n<!-- ここから下に、新しい行を先頭へ足していく -->\n- 2026-11-20 [仕事] 古い決定\n')
        write(self.root / 'diary' / '2026-11-28.md', '# 2026-11-28\n\n## ログ\n')
        self.a = self.decision('仕事', 'PC-Aで決めた事柄', device='pc-a', now=at(9, 0))
        self.b = self.decision('学び', 'PC-Bで決めた事柄', device='pc-b', now=at(9, 5), day=date(2026, 11, 27))
        self.log('PC-Aの話題 — 作業した', device='pc-a')

    def test_boot_summary_shows_unfolded_lines(self):
        text = memory_boot.decisions_summary(self.root, today=TODAY)
        lines = text.split('\n')[1:]
        self.assertEqual([l.split(' ')[1] for l in lines], ['2026-11-28', '2026-11-27', '2026-11-20'])
        self.assertIn('PC-Aで決めた事柄', lines[0])
        self.assertIn('PC-Bで決めた事柄', lines[1])
        self.assertIn('今日（2026-11-28）の日記はある', memory_boot.diary_summary(self.root, TODAY))
        (self.root / 'diary' / '2026-11-28.md').unlink()
        self.assertIn('台帳にだけある', memory_boot.diary_summary(self.root, TODAY))

    def test_compile_atoms_include_both_devices(self):
        result = memory_compile.compile_vault(self.root, TODAY)
        self.assertTrue(result['ok'], result)
        index = json.loads(read(self.root / '.agent' / 'build' / 'index.json'))
        texts = [a['text'] for a in index['atoms']]
        self.assertTrue(any('PC-Aで決めた事柄' in t for t in texts))
        self.assertTrue(any('PC-Bで決めた事柄' in t for t in texts))
        self.assertTrue(any('PC-Aの話題' in t for t in texts))
        self.assertFalse(any(a['file'].startswith('ledger/') and 'README' in a['file'] for a in index['atoms']))
        # 合流したあとは、台帳の行と二重にならない
        ledger_fold.build(self.root, apply=True)
        index = json.loads(read(self.root / '.agent' / 'build' / 'index.json'))
        self.assertEqual(len([a for a in index['atoms'] if 'PC-Aで決めた事柄' in a['text']]), 1)
        self.assertFalse(any(a['file'].startswith('ledger/') for a in index['atoms']))

    def test_vault_check_counts_unfolded(self):
        report = vault_check.build(self.root, TODAY)
        self.assertEqual(report['ledger'], {'enabled': True, 'unfolded_decisions': 2, 'unfolded_logs': 1})

    def test_diary_backfill_treats_ledger_logs_as_logged(self):
        session = {'session_id': 'abcdef12-0000', 'private': False, 'start_minute': 10 * 60, 'end_minute': 10 * 60 + 25,
                   'start': '10:00', 'end': '10:25'}
        with mock.patch.object(diary_backfill, 'sessions_of_day', return_value=([dict(session)], [])):
            report = diary_backfill.build(DAY, vault=str(self.root), host='claude-code')
            self.assertEqual((report['already_logged'], len(report['sessions'])), (1, 0))
            self.assertTrue(report['diary_checked'])
            (self.root / 'ledger' / '2026-11' / 'pc-a.md').rename(self.root / 'ledger' / '2026-11' / 'pc-z.md')
            self.assertEqual(diary_backfill.build(DAY, vault=str(self.root), host='claude-code')['already_logged'], 1)
            (self.root / 'ledger').rename(self.root / 'ledger-off')
            self.assertEqual(diary_backfill.build(DAY, vault=str(self.root), host='claude-code')['already_logged'], 0)


class Fold(LedgerCase):
    def setUp(self):
        super().setUp()
        self.on()
        self.original = '# 決定ログ\n\n形式：説明\n\n<!-- ここから下に、新しい行を先頭へ足していく -->\n- 2026-11-20 [仕事] 古い決定\n'
        write(self.root / 'decisions.md', self.original)
        self.diary_original = '# 2026-11-28\n\n## 要約\nまとめ\n\n## ログ\n- 08:00〜08:30（予定）先に書いた行\n'
        write(self.root / 'diary' / '2026-11-28.md', self.diary_original)
        self.decision('仕事', '一つ目', device='pc-a', day=date(2026, 11, 26), now=at(9, 0))
        self.decision('学び', '二つ目', device='pc-b', day=date(2026, 11, 28), now=at(9, 5))
        self.decision('仕事', '三つ目', device='pc-a', day=date(2026, 11, 28), now=at(9, 10))
        self.log('朝の話題 — 作業', start='09:00', end='09:20', device='pc-a', now=at(9, 21))
        self.log('昼の話題 — 作業', start='12:00', end='12:20', device='pc-b', now=at(12, 21))
        self.log('前日の話題 — 作業', start='20:00', end='20:20', device='pc-a', day=date(2026, 11, 27), now=at(20, 21))

    def test_dry_run_changes_nothing(self):
        before = snapshot(self.root)
        report = ledger_fold.build(self.root, apply=False)
        self.assertTrue(report['ok'] and report['ledger'] and not report['apply'])
        self.assertEqual((len(report['decisions']), len(report['logs']), report['folded']), (3, 3, 0))
        self.assertEqual(snapshot(self.root), before)

    def test_apply_inserts_newest_first_and_is_idempotent(self):
        ledger_before = dict((k, v) for k, v in snapshot(self.root).items() if k.startswith('ledger/'))
        report = ledger_fold.build(self.root, apply=True)
        self.assertTrue(report['ok'], report)
        self.assertEqual(report['folded'], 6)
        decisions = read(self.root / 'decisions.md').split('\n')
        dated = [l for l in decisions if l.startswith('- 20')]
        ids = dict((t, ledger.atom_id(d, 'decision', t)) for d, t in (('2026-11-26', '[仕事] 一つ目'), ('2026-11-28', '[学び] 二つ目'),
                                                                      ('2026-11-28', '[仕事] 三つ目')))
        self.assertEqual(dated, ['- 2026-11-28 [仕事] 三つ目 ^%s' % ids['[仕事] 三つ目'],
                                 '- 2026-11-28 [学び] 二つ目 ^%s' % ids['[学び] 二つ目'],
                                 '- 2026-11-26 [仕事] 一つ目 ^%s' % ids['[仕事] 一つ目'],
                                 '- 2026-11-20 [仕事] 古い決定'])
        self.assertLess(decisions.index('<!-- ここから下に、新しい行を先頭へ足していく -->'), decisions.index(dated[0]))
        diary = read(self.root / 'diary' / '2026-11-28.md').split('\n')
        logs = [l for l in diary if l.startswith('- ')]
        self.assertEqual([l.split('）')[0] for l in logs], ['- 08:00〜08:30（予定', '- 09:00〜09:20（開発', '- 12:00〜12:20（開発'])
        self.assertTrue(all(' ^' in l for l in logs[1:]))
        created = read(self.root / 'diary' / '2026-11-27.md')
        self.assertTrue(created.startswith('# 2026-11-27\n'))
        self.assertIn('- 20:00〜20:20（開発）前日の話題 — 作業 ^', created)
        # 元の行は1行も消えていない
        for original, path in ((self.original, 'decisions.md'), (self.diary_original, 'diary/2026-11-28.md')):
            now = read(self.root / path).split('\n')
            for line in original.split('\n'):
                self.assertIn(line, now)
        # 台帳は書き換えない
        ledger_after = dict((k, v) for k, v in snapshot(self.root).items() if k.startswith('ledger/'))
        self.assertEqual(ledger_after, ledger_before)
        # 2回目は何もしない
        before = snapshot(self.root)
        again = ledger_fold.build(self.root, apply=True)
        self.assertEqual((again['folded'], again['decisions'], again['logs']), (0, [], []))
        self.assertEqual(snapshot(self.root), before)

    def test_already_folded_by_text_is_not_added_again(self):
        write(self.root / 'decisions.md', self.original + '- 2026-11-28 [学び] 二つ目\n')
        report = ledger_fold.build(self.root, apply=False)
        self.assertEqual(len(report['decisions']), 2)

    def test_rolled_over_monthly_file_counts_as_folded(self):
        ident = ledger.atom_id('2026-11-26', 'decision', '[仕事] 一つ目')
        write(self.root / 'decisions' / '2026-11.md', '# decisions 2026-11\n\n- 2026-11-26 [仕事] 一つ目 ^%s\n' % ident)
        self.assertNotIn(ident, [d['id'] for d in ledger_fold.build(self.root)['decisions']])

    def test_failure_restores_existing_files(self):
        before = snapshot(self.root)
        real = vault_tools.write_doc
        calls = []

        def flaky(path, *args, **kwargs):
            calls.append(path)
            if len(calls) == 3:   # 決定ログ → 日記1つ目は書けて、日記2つ目で失敗
                raise OSError('disk')
            return real(path, *args, **kwargs)
        with mock.patch.object(vault_tools, 'write_doc', side_effect=flaky):
            report = ledger_fold.build(self.root, apply=False)
            self.assertTrue(report['ok'])
            with self.assertRaises(ValueError):
                ledger_fold.build(self.root, apply=True)
        after = snapshot(self.root)
        # 新しく作った日記（2026-11-27）だけが増えてよい。既存のファイルは元のまま
        for path, data in before.items():
            self.assertEqual(after[path], data, path)

    def test_off_without_ledger_folder(self):
        (self.root / 'ledger').rename(self.root / 'x-ledger')
        report = ledger_fold.build(self.root, apply=True)
        self.assertTrue(report['ok'] and not report['ledger'] and report['folded'] == 0)

    def test_replaced_atom_is_skipped_by_compile_recall_and_boot(self):
        old = self.decision('仕事', '提出期限は金曜の十七時', now=at(10, 0))
        new = self.decision('仕事', '提出期限は翌週月曜の十時に変更', replaces=old['id'], now=at(10, 5))
        ledger_fold.build(self.root, apply=True)   # 両方がビューに入る（古い行は消えない）
        view = read(self.root / 'decisions.md')
        self.assertIn('提出期限は金曜の十七時', view)
        self.assertIn('置換: ^%s' % old['id'], view)
        index = json.loads(read(self.root / '.agent' / 'build' / 'index.json'))
        texts = [a['text'] for a in index['atoms']]
        self.assertFalse(any('金曜の十七時' in t for t in texts))
        self.assertTrue(any('翌週月曜の十時' in t for t in texts))
        found = memory_recall.recall(self.root, '提出期限 金曜 十七時 翌週月曜 変更')
        self.assertFalse(any('金曜の十七時' in a['text'] for a in found))
        summary = memory_boot.decisions_summary(self.root, today=TODAY)
        self.assertNotIn('金曜の十七時', summary)
        self.assertIn('翌週月曜の十時', summary)
        self.assertEqual(new['ok'], True)


class CloudFile(LedgerCase):
    """コネクタ経由（ID なしの行）で作られた台帳ファイル。"""
    CLOUD = 'ledger/2026-12/cloud-20261202-141500.md'
    BODY = ('- 2026-12-02 14:15 decision [仕事] 週次の確認は金曜にする（会話）\n'
            '- 2026-12-02 14:15 log 13:00〜14:10（開発）クラウドでの相談 — 要約\n')

    def setUp(self):
        super().setUp()
        write(self.root / 'ledger' / 'README.md', '# 台帳\n')
        write(self.root / self.CLOUD, self.BODY)
        write(self.root / 'decisions.md', '# 決定ログ\n\n<!-- ここから下に、新しい行を先頭へ足していく -->\n')
        self.day = date(2026, 12, 2)

    def test_read_atoms_computes_ids(self):
        atoms = ledger.read_atoms(self.root)
        self.assertEqual([a['kind'] for a in atoms], ['decision', 'log'])
        self.assertEqual(atoms[0]['id'], ledger.atom_id('2026-12-02', 'decision', '[仕事] 週次の確認は金曜にする（会話）'))
        self.assertEqual(atoms[0]['device'], 'cloud-20261202-141500')
        self.assertEqual(atoms[0]['file'], self.CLOUD)
        self.assertEqual(len(atoms[1]['id']), 6)

    def test_unfolded_and_fold(self):
        self.assertEqual(len(ledger.unfolded(self.root)), 2)
        report = ledger_fold.build(self.root, apply=True)
        self.assertTrue(report['ok'], report)
        self.assertEqual(report['folded'], 2)
        self.assertIn('- 2026-12-02 [仕事] 週次の確認は金曜にする（会話） ^', read(self.root / 'decisions.md'))
        diary = read(self.root / 'diary' / '2026-12-02.md')
        self.assertIn('- 13:00〜14:10（開発）クラウドでの相談 — 要約 ^', diary)
        self.assertEqual(ledger.unfolded(self.root), [])

    def test_same_decision_from_pc_and_cloud_is_one(self):
        self.decision('仕事', '週次の確認は金曜にする（会話）', device='pc-a', day=self.day, now=at(9, 0, self.day))
        atoms = [a for a in ledger.read_atoms(self.root) if a['kind'] == 'decision']
        self.assertEqual(len(atoms), 1)
        ledger_fold.build(self.root, apply=True)
        lines = [l for l in read(self.root / 'decisions.md').split('\n') if '週次の確認' in l]
        self.assertEqual(len(lines), 1)

    def test_vault_check_does_not_flag_cloud_file(self):
        write(self.root / 'index.md', '# 目次\n')
        write(self.root / 'review-notes.md', '# 確認メモ\n')
        write(self.root / 'GOAL.md', '# 目標\n')
        write(self.root / 'settings.md', '# 設定\n')
        write(self.root / 'ledger' / 'README.md', (ROOT / 'templates' / 'folders' / 'ledger' / 'README.md').read_text(encoding='utf-8'))
        report = vault_check.build(self.root, self.day)
        for key in ('readme_missing', 'readme_mismatch', 'oversized', 'duplicates', 'conflict_copies', 'root_extra'):
            self.assertEqual(report[key], [], key)


class Layout(LedgerCase):
    def test_vault_check_ignores_ledger_month_folders(self):
        write(self.root / 'index.md', '# 目次\n')
        write(self.root / 'decisions.md', '# 決定ログ\n')
        write(self.root / 'review-notes.md', '# 確認メモ\n')
        write(self.root / 'GOAL.md', '# 目標\n')
        write(self.root / 'settings.md', '# 設定\n')
        write(self.root / 'ledger' / 'README.md', (ROOT / 'templates' / 'folders' / 'ledger' / 'README.md').read_text(encoding='utf-8'))
        for month in ('2026-10', '2026-11'):
            for device in ('pc-a', 'pc-a-2', 'pc-b'):
                write(self.root / 'ledger' / month / (device + '.md'), '# 台帳\n' + ''.join('- 行 %d\n' % i for i in range(350)))
        report = vault_check.build(self.root, TODAY)
        self.assertEqual(report['readme_missing'], [])
        self.assertEqual(report['readme_mismatch'], [])
        self.assertEqual(report['oversized'], [])
        self.assertEqual(report['duplicates'], [])
        self.assertEqual(report['conflict_copies'], [])
        self.assertEqual(report['root_extra'], [])

    def test_setup_creates_ledger_for_new_vault_only(self):
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder)
            with mock.patch.dict(os.environ, {'WORK_AGENT_CONFIG': str(base / 'cfg' / 'config.json')}):
                os.environ.pop('WORK_AGENT_VAULT', None)
                new = base / 'new'
                setup_script.run(str(new), 'claude-code', assume_yes=True, out=lambda _t: None)
                readme = new / 'ledger' / 'README.md'
                self.assertIn('| パス | 何のファイルか |', readme.read_text(encoding='utf-8'))
                old = base / 'old'
                write(old / 'decisions.md', '自分の内容\n')
                setup_script.run(str(old), 'claude-code', assume_yes=True, overwrite_config=True, out=lambda _t: None)
                self.assertFalse((old / 'ledger').exists())
                setup_script.run(str(old), 'claude-code', assume_yes=True, overwrite_config=True, out=lambda _t: None, ledger_arg='on')
                self.assertTrue((old / 'ledger' / 'README.md').is_file())
                self.assertEqual(read(old / 'decisions.md'), '自分の内容\n')
                off = base / 'off'
                setup_script.run(str(off), 'claude-code', assume_yes=True, overwrite_config=True, out=lambda _t: None, ledger_arg='off')
                self.assertFalse((off / 'ledger').exists())

    def test_ledger_folder_name_can_be_overridden_and_is_not_a_theme(self):
        write(self.root / 'settings.md', '# 設定\n\n## 起点ファイルの実名\n\n| 役割 | 実名 |\n|---|---|\n| 台帳フォルダ | journal/ |\n')
        self.assertFalse(ledger.enabled(self.root))
        (self.root / 'journal').mkdir()
        self.assertTrue(ledger.enabled(self.root))
        result = self.decision('仕事', '別名の台帳')
        self.assertTrue(Path(result['path']).relative_to(self.root).parts[0] == 'journal')
        memory_compile.compile_vault(self.root, TODAY)
        index = json.loads(read(self.root / '.agent' / 'build' / 'index.json'))
        self.assertEqual([a['file'] for a in index['atoms']], ['journal/2026-11/pc-a.md'])


if __name__ == '__main__':
    unittest.main()
