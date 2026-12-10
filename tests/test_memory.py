"""記憶のエンジン（初回設定の記憶フォルダの構成・SessionStart の注入・日記の拾い直し）の点検（標準ライブラリだけ）。

    python -m unittest discover -s tests
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / 'scripts'
sys.path.insert(0, str(SCRIPTS))

import setup as setup_module  # noqa: E402


def run_script(args, stdin='', env_extra=None, remove=()):
    env = dict(os.environ)
    env['PYTHONUTF8'] = '1'
    env['PYTHONIOENCODING'] = 'utf-8'
    for key in remove:
        env.pop(key, None)
    env.update(env_extra or {})
    return subprocess.run([sys.executable, '-X', 'utf8'] + [str(a) for a in args], input=stdin.encode('utf-8'),
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env, cwd=str(ROOT), timeout=120)


class SetupRecommendation(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.home = Path(self.folder.name) / 'home'
        self.home.mkdir()

    def tearDown(self):
        self.folder.cleanup()

    def paths(self):
        return [p for _, p in setup_module.vault_candidates(self.home, [])]

    def test_falls_back_to_documents_then_home(self):
        self.assertEqual(self.paths(), [self.home / 'Agent Memory'])
        (self.home / 'Documents').mkdir()
        self.assertEqual(self.paths(), [self.home / 'Documents' / 'Agent Memory'])

    def test_candidates_are_listed_neutrally_with_plain_labels(self):
        (self.home / 'Documents').mkdir()
        (self.home / 'Dropbox').mkdir()
        (self.home / 'OneDrive').mkdir()
        (self.home / 'OneDrive - 会社').mkdir()
        icloud = self.home / 'Library' / 'Mobile Documents' / 'com~apple~CloudDocs'
        icloud.mkdir(parents=True)
        items = setup_module.vault_candidates(self.home, [])
        labels = [label for label, _ in items]
        for expected in ('会社の OneDrive（会社）', '個人の OneDrive', '個人の iCloud Drive', '個人の Dropbox'):
            self.assertIn(expected, labels)
        self.assertEqual(items[-1], ('このPCの中だけ（ほかのPCとは共有されません）', self.home / 'Documents' / 'Agent Memory'))

    def test_interactive_never_preselects_and_enter_does_not_pick(self):
        (self.home / 'OneDrive - 会社').mkdir()
        lines = []
        answers = iter(['', '', ''])
        with self.assertRaises(setup_module.SetupError):
            setup_module.choose_vault_text(lambda _q: next(answers), lines.append, self.home)
        self.assertFalse(any('おすすめ' in line for line in lines))
        self.assertTrue(any('別の場所を入力する' in line for line in lines))
        self.assertEqual(setup_module.choose_vault_text(lambda _q: '/some/where', lambda _l: None, self.home), '/some/where')
        self.assertEqual(setup_module.choose_vault_text(lambda _q: '2', lambda _l: None, self.home),
                         str(self.home / 'Agent Memory'))
        other = iter(['3', '/typed/path'])
        self.assertEqual(setup_module.choose_vault_text(lambda _q: next(other), lambda _l: None, self.home), '/typed/path')

    def test_yes_without_vault_stops_and_asks_for_the_location(self):
        config = Path(self.folder.name) / 'cfg' / 'config.json'
        env = {'HOME': str(self.home), 'USERPROFILE': str(self.home), 'WORK_AGENT_CONFIG': str(config)}
        result = run_script([SCRIPTS / 'setup.py', '--yes'], env_extra=env, remove=('WORK_AGENT_VAULT',))
        self.assertEqual(result.returncode, 1)
        self.assertIn('--vault PATH', result.stderr.decode('utf-8', 'replace'))
        self.assertFalse(config.exists())
        self.assertFalse((self.home / 'Agent Memory').exists())


class SetupStructure(unittest.TestCase):
    def test_creates_full_structure_without_overwriting(self):
        with tempfile.TemporaryDirectory() as folder:
            vault = Path(folder) / 'v'
            vault.mkdir()
            (vault / 'decisions.md').write_text('自分の内容\n', encoding='utf-8')
            (vault / 'work').mkdir()
            (vault / 'work' / 'README.md').write_text('自分の案内\n', encoding='utf-8')
            created, kept = setup_module.copy_starters(vault)
            for name in ('index.md', 'review-notes.md', 'GOAL.md', 'settings.md'):
                self.assertTrue((vault / name).is_file(), name)
            self.assertEqual((vault / 'decisions.md').read_text(encoding='utf-8'), '自分の内容\n')
            self.assertEqual((vault / 'work' / 'README.md').read_text(encoding='utf-8'), '自分の案内\n')
            self.assertIn('decisions.md', kept)
            self.assertIn('work/README.md', kept)
            for name in [n for n in setup_module.STARTER_FOLDERS if n != 'work']:
                readme = (vault / name / 'README.md').read_text(encoding='utf-8')
                self.assertIn('| パス | 何のファイルか |', readme)
            diaries = list((vault / 'diary').glob('2*.md'))
            self.assertEqual(len(diaries), 1)
            self.assertIn('## ログ', diaries[0].read_text(encoding='utf-8'))
            index = (vault / 'index.md').read_text(encoding='utf-8')
            for name in setup_module.STARTER_FOLDERS:
                self.assertIn(name + '/', index)
            # 2回目は何も作らない
            created_again, _ = setup_module.copy_starters(vault)
            self.assertEqual(created_again, [])

    def test_settings_not_created_when_legacy_japanese_name_exists(self):
        with tempfile.TemporaryDirectory() as folder:
            vault = Path(folder)
            (vault / '設定.md').write_text('x', encoding='utf-8')
            setup_module.copy_starters(vault)
            self.assertFalse((vault / 'settings.md').exists())

    def test_connector_option_writes_config_without_local_vault(self):
        with tempfile.TemporaryDirectory() as folder:
            config = Path(folder) / 'c.json'
            env = {'WORK_AGENT_CONFIG': str(config)}
            result = run_script([SCRIPTS / 'setup.py', '--connector', 'Google Drive の AgentMemory/', '--yes'],
                                env_extra=env, remove=('WORK_AGENT_VAULT',))
            self.assertEqual(result.returncode, 0, result.stderr.decode('utf-8', 'replace'))
            data = json.loads(config.read_text(encoding='utf-8'))
            self.assertEqual(data['vault_access'], 'connector')
            self.assertEqual(data['vault_hint'], 'Google Drive の AgentMemory/')
            self.assertNotIn('vault', data)


SESSION_START = json.dumps({'hook_event_name': 'SessionStart'})


class BootBase(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.base = Path(self.folder.name)
        self.config = self.base / 'config.json'
        self.vault = self.base / 'vault'
        self.vault.mkdir()
        setup_module.copy_starters(self.vault)

    def tearDown(self):
        self.folder.cleanup()

    def boot(self, config=None, stdin=SESSION_START, env_extra=None, args=()):
        if config is not None:
            self.config.write_text(json.dumps(config, ensure_ascii=False), encoding='utf-8')
        env = {'WORK_AGENT_CONFIG': str(self.config), 'HOME': str(self.base), 'USERPROFILE': str(self.base)}
        env.update(env_extra or {})
        return run_script([SCRIPTS / 'memory_boot.py'] + list(args), stdin, env,
                          remove=('WORK_AGENT_VAULT', 'WORK_AGENT_MEMORY_BOOT'))

    def context(self, result):
        self.assertEqual(result.returncode, 0, result.stderr.decode('utf-8', 'replace'))
        data = json.loads(result.stdout.decode('utf-8'))
        inner = data['hookSpecificOutput']
        self.assertEqual(inner['hookEventName'], 'SessionStart')
        return inner['additionalContext']

class MemoryBoot(BootBase):
    def test_local_vault_injects_path_decisions_and_rules(self):
        decisions = self.vault / 'decisions.md'
        extra = ''.join('- 2026-11-%02d [生活] 決定その%d（本人）\n' % (i, i) for i in range(20, 0, -1))
        decisions.write_text(decisions.read_text(encoding='utf-8') + extra, encoding='utf-8')
        (self.vault / 'review-notes.md').write_text(
            '# 確認メモ\n- 2026-11-02 [確認] 一つ目（x） — 未解決\n- 2026-11-01 [矛盾] 解決済み（y） — 解決: 済（2026-11-02）\n'
            '- 2026-10-30 [提案] 二つ目（z） — 未解決\n', encoding='utf-8')
        text = self.context(self.boot({'vault': str(self.vault)}))
        self.assertIn(str(self.vault), text)
        self.assertIn('決定その20', text)
        self.assertIn('決定その11', text)
        self.assertNotIn('決定その10（', text)
        self.assertIn('未解決 2 件', text)
        self.assertIn('一つ目', text)
        self.assertIn('diary/YYYY-MM-DD.md', text)
        self.assertIn('結論', text)  # 出力形式の規則も入る
        self.assertLessEqual(len(text), 6000)

    def test_unconfigured_suggests_setup(self):
        text = self.context(self.boot({}))
        self.assertIn('setup', text)
        self.assertIn('記憶フォルダの場所がまだ決まっていません', text)

    def test_connector_rules(self):
        text = self.context(self.boot({'vault_access': 'connector', 'vault_hint': 'Google Drive の AgentMemory/'}))
        self.assertIn('コネクタ経由', text)
        self.assertIn('Google Drive の AgentMemory/', text)
        self.assertIn('index.md', text)
        self.assertIn('decisions.md', text)
        self.assertIn('「ログ」節', text)

    def test_missing_vault_folder_does_not_fail(self):
        text = self.context(self.boot({'vault': str(self.base / 'nowhere')}))
        self.assertIn('開けません', text)

    def test_garbage_and_other_events_are_silent_and_succeed(self):
        for stdin in ('', 'garbage', '{', '[1]', json.dumps({'hook_event_name': 'Stop'}), json.dumps({})):
            with self.subTest(stdin=stdin):
                result = self.boot({'vault': str(self.vault)}, stdin=stdin)
                self.assertEqual(result.returncode, 0)
                self.assertEqual(result.stdout, b'')

    def test_opt_out_keeps_only_output_format(self):
        text = self.context(self.boot({'vault': str(self.vault)}, env_extra={'WORK_AGENT_MEMORY_BOOT': '0'}))
        self.assertIn('結論', text)
        self.assertNotIn(str(self.vault), text)
        self.assertNotIn('記憶のルール', text)

    def test_output_is_capped(self):
        (self.vault / 'index.md').write_text('# 目次\n' + ('とても長い行です' * 400 + '\n') * 60, encoding='utf-8')
        (self.vault / 'settings.md').write_text('## 口調と呼び方\n' + ''.join('- 項目%d：%s\n' % (i, 'あ' * 300) for i in range(50)),
                                         encoding='utf-8')
        decisions = self.vault / 'decisions.md'
        decisions.write_text(''.join('- 2026-11-01 [生活] %s\n' % ('い' * 2000) for _ in range(50)), encoding='utf-8')
        text = self.context(self.boot({'vault': str(self.vault)}))
        self.assertLessEqual(len(text), 6000)
        self.assertIn('記憶のルール', text)
        self.assertIn('結論', text)

    def test_open_review_notes_are_surfaced(self):
        (self.vault / 'review-notes.md').write_text(
            '# 確認メモ\n- 2026-11-28 [提案] 返信の書き方をそろえる（11-24・11-26のログ） — 未解決\n'
            '- 2026-11-21 [提案] 古い提案 — 解決: 見送り（理由あり）（2026-11-22）\n', encoding='utf-8')
        text = self.context(self.boot({'vault': str(self.vault)}))
        self.assertIn('未解決 1 件', text)
        self.assertIn('[提案] 返信の書き方をそろえる', text)
        self.assertNotIn('古い提案', text)

    def test_settings_tables_become_key_value_pairs(self):
        import memory_boot
        (self.vault / 'settings.md').write_text(
            '## 起点ファイルの実名\n\n| 役割 | 実名 |\n|---|---|\n| 目次 | index.md |\n| 決定ログ | decisions.md |\n',
            encoding='utf-8')
        text = memory_boot.settings_summary(self.vault)
        self.assertIn('目次=index.md / 決定ログ=decisions.md', text)
        self.assertNotIn('|', text)
        self.assertNotIn('役割', text)

    def test_index_summary_lists_only_paths_and_stays_short(self):
        import memory_boot
        (self.vault / 'index.md').write_text(
            '# 目次\n<!-- 消える注記 -->\n## 直下（毎回の起点）\n| パス | 何のファイルか |\n|---|---|\n'
            '| [GOAL.md](GOAL.md) | 目標の一覧 |\n| decisions.md | 決定の1行 |\n## フォルダ\n| パス | 何が入っているか |\n|---|---|\n'
            '| diary/ | 日ごとの記録 |\n## 記憶フォルダの決まり\n- 1テーマ1ファイル\n', encoding='utf-8')
        text = memory_boot.index_summary(self.vault)
        self.assertIn('直下: GOAL.md, decisions.md', text)
        self.assertIn('フォルダ: diary/', text)
        self.assertNotIn('目標の一覧', text)
        self.assertNotIn('消える注記', text)
        (self.vault / 'index.md').write_text('# 目次\n## 直下\n| パス | 説明 |\n|---|---|\n' + ''.join(
            '| file%03d.md | x |\n' % i for i in range(300)), encoding='utf-8')
        self.assertLessEqual(len(memory_boot.index_summary(self.vault)), 640)

    def test_print_mode_shows_context_for_configured_vault(self):
        result = self.boot({'vault': str(self.vault)}, stdin='', args=['--print'])
        self.assertEqual(result.returncode, 0)
        text = result.stdout.decode('utf-8')
        self.assertIn(str(self.vault), text)
        self.assertIn('記憶のルール', text)

    def test_launcher_is_what_the_registered_hook_runs(self):
        self.assertTrue((ROOT / 'scripts' / 'boot_launcher.py').is_file())
        self.assertIn('boot_launcher.py', (ROOT / 'scripts' / 'setup.py').read_text(encoding='utf-8'))


class DiaryBackfill(unittest.TestCase):
    DAY = datetime(2026, 11, 20)

    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.base = Path(self.folder.name)
        self.claude = self.base / 'claude'
        self.projects = self.claude / 'projects' / '-work-notes'
        self.projects.mkdir(parents=True)
        self.vault = self.base / 'vault'
        (self.vault / 'diary').mkdir(parents=True)
        self.config = self.base / 'config.json'

    def tearDown(self):
        self.folder.cleanup()

    def stamp(self, hour, minute):
        return self.DAY.replace(hour=hour, minute=minute).astimezone(timezone.utc).isoformat().replace('+00:00', 'Z')

    def session(self, session_id, hour, minute, text):
        """利用者の依頼1回と、その回答1回だけの最小の会話ログ（Claude Code の形式）。"""
        entries = [
            {'type': 'user', 'timestamp': self.stamp(hour, minute), 'sessionId': session_id, 'uuid': session_id + '-u1',
             'cwd': '/home/x/notes', 'message': {'role': 'user', 'content': text}},
            {'type': 'assistant', 'timestamp': self.stamp(hour, minute + 2), 'sessionId': session_id,
             'uuid': session_id + '-a1', 'message': {'role': 'assistant', 'content': [{'type': 'text', 'text': '回答です'}]}},
        ]
        path = self.projects / (session_id + '.jsonl')
        path.write_text(''.join(json.dumps(e, ensure_ascii=False) + '\n' for e in entries), encoding='utf-8')
        later = (self.DAY + timedelta(days=1, hours=12)).timestamp()
        os.utime(str(path), (later, later))

    def run_backfill(self, *extra, claude=None):
        env = {'WORK_AGENT_CONFIG': str(self.config), 'WORK_AGENT_VAULT': str(self.vault), 'WORK_AGENT_HOST': 'claude-code',
               'CLAUDE_CONFIG_DIR': str(claude or self.claude)}
        result = run_script([SCRIPTS / 'diary_backfill.py', '2026-11-20'] + list(extra), env_extra=env)
        return result, json.loads(result.stdout.decode('utf-8'))

    def test_lists_only_sessions_missing_from_the_diary_log(self):
        self.session('aaaa1111', 10, 0, '朝の相談です。' + 'あ' * 200)
        self.session('bbbb2222', 15, 30, '午後の調べもの')
        self.session('cccc3333', 20, 0, '夜の話')
        (self.vault / 'diary' / '2026-11-20.md').write_text(
            '# 2026-11-20\n\n## 要約\n- 10:00 は要約にあるだけ\n\n## ログ\n- 10:03 朝の相談 — 決めた\n- 20:01 夜の話（拾い直し: xxxx）\n',
            encoding='utf-8')
        result, report = self.run_backfill()
        self.assertEqual(result.returncode, 0, result.stderr.decode('utf-8', 'replace'))
        self.assertTrue(report['ok'])
        ids = [s['session_id'] for s in report['sessions']]
        self.assertEqual(ids, ['bbbb2222'])
        self.assertEqual(report['already_logged'], 2)
        item = report['sessions'][0]
        self.assertEqual(item['start'], '15:30')
        self.assertEqual(item['turns'], 1)
        self.assertEqual(item['first_user_message'], '午後の調べもの')
        self.assertNotIn('回答です', json.dumps(report, ensure_ascii=False))  # 回答の本文は出さない

    def test_settings_exclude_dirs_and_words(self):
        self.session('aaaa1111', 10, 0, '会社の資料の相談')
        self.session('bbbb2222', 11, 0, '家計簿の相談です')
        (self.vault / 'settings.md').write_text('## 機密の扱い（confidentiality）\n\n- 記録しない作業フォルダ：notes\n', encoding='utf-8')
        result, report = self.run_backfill()
        self.assertEqual(report['sessions'], [])
        self.assertEqual(report['excluded_skipped'], 2)
        self.assertNotIn('notes', json.dumps(report['sessions']))
        (self.vault / 'settings.md').write_text('## 機密の扱い（confidentiality）\n\n- 記録しない語：家計簿, 転職\n', encoding='utf-8')
        result, report = self.run_backfill()
        self.assertEqual([s['session_id'] for s in report['sessions']], ['aaaa1111'])
        self.assertEqual(report['excluded_skipped'], 1)
        (self.vault / 'settings.md').write_text('## 機密の扱い（confidentiality）\n\n- 記録しない語：（例）家計簿\n', encoding='utf-8')
        result, report = self.run_backfill()
        self.assertEqual(len(report['sessions']), 2)
        result, report = self.run_backfill('--exclude-word', '資料')
        self.assertEqual([s['session_id'] for s in report['sessions']], ['bbbb2222'])
        result, report = self.run_backfill('--exclude-dir', 'NOTES')
        self.assertEqual(report['sessions'], [])

    def test_first_message_is_truncated_and_missing_diary_lists_everything(self):
        self.session('dddd4444', 9, 0, 'い' * 500)
        result, report = self.run_backfill()
        self.assertEqual(len(report['sessions']), 1)
        self.assertLessEqual(len(report['sessions'][0]['first_user_message']), 80)
        self.assertFalse(report['diary_exists'])

    def test_session_id_in_the_log_counts_as_logged(self):
        self.session('eeee5555', 9, 0, '話')
        (self.vault / 'diary' / '2026-11-20.md').write_text('# x\n\n## ログ\n- 18:00〜18:30（その他）別の時刻 — 要約（拾い直し: eeee5555）\n- 08:50〜09:10（その他）話 — 要約（拾い直し: eeee5555）\n', encoding='utf-8')
        _, report = self.run_backfill()
        self.assertEqual(report['sessions'], [])

    def test_id_in_the_diary_does_not_hide_a_later_band_of_the_same_conversation(self):
        self.conversation('jjjj0000', [(12, 0, 'バグを直して'), (19, 0, 'もう一度バグを見て')])
        (self.vault / 'diary' / '2026-11-20.md').write_text(
            '# x\n\n## ログ\n- 12:00〜12:05（開発）バグ修正 — 直した（拾い直し: jjjj0000）\n', encoding='utf-8')
        _, report = self.run_backfill()
        self.assertEqual([(s['start'], s['end']) for s in report['sessions']], [('19:00', '19:05')])
        self.assertEqual(report['already_logged'], 1)

    def conversation(self, session_id, turns):
        """turns は [(時, 分, 依頼文)]。依頼ごとに2分後の回答が付く。"""
        entries = []
        for index, (hour, minute, text) in enumerate(turns):
            entries.append({'type': 'user', 'timestamp': self.stamp(hour, minute), 'sessionId': session_id,
                            'uuid': '%s-u%d' % (session_id, index), 'cwd': '/home/x/notes', 'message': {'role': 'user', 'content': text}})
            entries.append({'type': 'assistant', 'timestamp': self.stamp(hour, minute + 2), 'sessionId': session_id,
                            'uuid': '%s-a%d' % (session_id, index),
                            'message': {'role': 'assistant', 'content': [{'type': 'text', 'text': '回答です'}]}})
        path = self.projects / (session_id + '.jsonl')
        path.write_text(''.join(json.dumps(e, ensure_ascii=False) + '\n' for e in entries), encoding='utf-8')
        later = (self.DAY + timedelta(days=1, hours=12)).timestamp()
        os.utime(str(path), (later, later))

    def test_turns_of_one_conversation_are_merged_with_real_times_and_category(self):
        self.conversation('ffff6666', [(10, 0, 'バグを直して'), (10, 10, 'もう一度'), (11, 0, '続きです')])
        _, report = self.run_backfill()
        items = report['sessions']
        self.assertEqual([(s['start'], s['end'], s['turns']) for s in items], [('10:00', '10:12', 2), ('11:00', '11:05', 1)])
        self.assertEqual(items[0]['category'], '開発')
        self.assertEqual(items[0]['line_head'], '10:00〜10:12（開発）')
        self.assertEqual(items[1]['category'], '開発')  # 題は会話の最初の依頼で決まる
        self.assertTrue(all(s['session_id'] == 'ffff6666' for s in items))

    def test_user_categories_and_private_flag(self):
        (self.vault / 'settings.md').write_text('# 設定\n\n## ログの分類（log-categories）\n\n- 投資: 銘柄\n', encoding='utf-8')
        self.conversation('gggg7777', [(9, 0, '銘柄の整理をしたい')])
        self.conversation('hhhh8888', [(14, 0, '睡眠の記録を整理して')])
        _, report = self.run_backfill()
        by_id = {s['session_id']: s for s in report['sessions']}
        self.assertEqual(by_id['gggg7777']['line_head'], '09:00〜09:05（投資）')
        # 内蔵の私生活の語（睡眠）では除かない。分類名が「プライベート」になるだけ
        self.assertIn('hhhh8888', by_id)
        self.assertEqual(by_id['hhhh8888']['category'], 'プライベート')
        self.assertEqual(report['private_skipped'], 0)

    def test_user_set_exclude_word_still_skips_the_session(self):
        (self.vault / 'settings.md').write_text('# 設定\n\n## ログの分類（log-categories）\n\n- 除外: 転職活動\n', encoding='utf-8')
        self.conversation('jjjj0001', [(14, 0, '転職活動の準備をしたい')])
        self.conversation('kkkk0002', [(15, 0, '睡眠の記録を整理して')])
        _, report = self.run_backfill()
        by_id = {s['session_id']: s for s in report['sessions']}
        self.assertNotIn('jjjj0001', by_id)
        self.assertIn('kkkk0002', by_id)
        self.assertEqual(report['private_skipped'], 1)
        self.assertNotIn('転職活動', json.dumps(report, ensure_ascii=False))

    def test_new_format_line_marks_the_conversation_as_logged(self):
        self.conversation('iiii9999', [(10, 0, 'バグを直して')])
        (self.vault / 'diary' / '2026-11-20.md').write_text('# x\n\n## ログ\n- 10:00〜10:05（開発）バグ修正 — 直した\n', encoding='utf-8')
        _, report = self.run_backfill()
        self.assertEqual(report['sessions'], [])
        self.assertEqual(report['already_logged'], 1)

    def test_unreadable_host_log_reports_reason(self):
        result, report = self.run_backfill(claude=self.base / 'no-such-dir')
        self.assertEqual(result.returncode, 1)
        self.assertFalse(report['ok'])
        self.assertIn('会話ログ', report['reason'])

    def test_no_files_are_written_to_the_vault_or_logs(self):
        self.session('ffff6666', 9, 0, '秘密の話')
        before = sorted(str(p) for p in self.base.rglob('*'))
        self.run_backfill()
        self.assertEqual(sorted(str(p) for p in self.base.rglob('*')), before)


if __name__ == '__main__':
    unittest.main()
