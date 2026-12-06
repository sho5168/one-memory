"""機密の扱い（禁止語・保存先の区分・記録しない語）と、.agent/boot.md（Python もフックも使えない入口向けの記憶の要点）の確認。"""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / 'scripts'
sys.path.insert(0, str(SCRIPTS))

import doctor  # noqa: E402
import memory_boot  # noqa: E402
import setup as setup_module  # noqa: E402
import vault_check  # noqa: E402
import vault_settings  # noqa: E402

SETTINGS = """# 設定

## 機密の扱い（confidentiality）

- 保存先の区分：会社のクラウド
- 禁止語：顧客A, プロジェクトZ, Confidential
- 記録しない作業フォルダ：（例）家計
- 記録しない語：転職, 面談
"""
SESSION = json.dumps({'hook_event_name': 'SessionStart'})


def run(script, args, env_extra=None, stdin=''):
    env = dict(os.environ, PYTHONUTF8='1', PYTHONIOENCODING='utf-8')
    for key in ('WORK_AGENT_VAULT', 'WORK_AGENT_MEMORY_BOOT'):
        env.pop(key, None)
    env.update(env_extra or {})
    return subprocess.run([sys.executable, '-X', 'utf8', str(SCRIPTS / script)] + list(args), input=stdin.encode('utf-8'),
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env, timeout=60)


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        self.vault = self.base / 'vault'
        self.vault.mkdir()
        setup_module.copy_starters(self.vault)
        (self.vault / 'settings.md').write_text(SETTINGS, encoding='utf-8')
        self.env = {'HOME': str(self.base), 'USERPROFILE': str(self.base), 'WORK_AGENT_CONFIG': str(self.base / 'config.json')}
        (self.base / 'config.json').write_text(json.dumps({'vault': str(self.vault)}), encoding='utf-8')

    def tearDown(self):
        self.tmp.cleanup()


class Settings(unittest.TestCase):
    def test_parse(self):
        parsed = vault_settings.parse(SETTINGS)
        self.assertEqual(parsed['class'], 'company')
        self.assertEqual(parsed['banned'], ['顧客A', 'プロジェクトZ', 'Confidential'])
        self.assertEqual(parsed['exclude_dirs'], [])
        self.assertEqual(parsed['exclude_words'], ['転職', '面談'])

    def test_template_is_inert(self):
        parsed = vault_settings.parse((ROOT / 'templates' / 'settings.md').read_text(encoding='utf-8'))
        self.assertEqual(parsed, {'class': '', 'banned': [], 'exclude_dirs': [], 'exclude_words': []})

    def test_find_and_mask(self):
        self.assertEqual(vault_settings.find_words('これは confidential な話。顧客Aの件', ['顧客A', 'Confidential']), ['顧客A', 'Confidential'])
        self.assertEqual(vault_settings.find_words('unconfidentially', ['Confidential']), [])
        self.assertEqual(vault_settings.mask('顧客Aと confidential', ['顧客A', 'Confidential']), '■■と ■■')


class WordMatching(unittest.TestCase):
    def test_nfkc_fullwidth_and_halfwidth_forms_match(self):
        self.assertEqual(vault_settings.find_words('Ｃｏｎｆｉｄｅｎｔｉａｌ な話', ['Confidential']), ['Confidential'])
        self.assertEqual(vault_settings.find_words('ＮＤＡ締結', ['NDA']), ['NDA'])
        self.assertEqual(vault_settings.find_words('ｶﾌﾞｼｷｶﾞｲｼｬ', ['カブシキガイシャ']), ['カブシキガイシャ'])
        self.assertEqual(vault_settings.find_words('ＮＤＡｓ', ['NDA']), [])   # 単語の切れ目は正規化後も守る

    def test_mask_respects_word_boundary_and_ignores_empty_words(self):
        self.assertEqual(vault_settings.mask('standard と NDA', ['NDA']), 'standard と ■■')
        self.assertEqual(vault_settings.mask('そのまま', ['', '  ']), 'そのまま')
        self.assertEqual(vault_settings.mask('abc', ['']), 'abc')

    def test_mask_covers_what_find_words_finds(self):
        text = 'Ｃｏｎｆｉｄｅｎｔｉａｌ と 顧客A と confidential'
        masked = vault_settings.mask(text, ['Confidential', '顧客A'])
        self.assertEqual(masked, '■■ と ■■ と ■■')
        self.assertEqual(vault_settings.find_words(masked, ['Confidential', '顧客A']), [])


    def test_mask_covers_decomposed_forms(self):
        import unicodedata
        nfd = unicodedata.normalize('NFD', 'がんの話')
        self.assertNotEqual(nfd, 'がんの話')
        self.assertEqual(vault_settings.find_words(nfd, ['がん']), ['がん'])
        masked = vault_settings.mask(nfd, ['がん'])
        self.assertEqual(vault_settings.find_words(masked, ['がん']), [])
        self.assertIn('の話', masked)
        half = vault_settings.mask('ｶﾌﾞｼｷｶﾞｲｼｬの件', ['カブシキガイシャ'])
        self.assertEqual(vault_settings.find_words(half, ['カブシキガイシャ']), [])
        self.assertEqual(vault_settings.mask('がんの話', ['がん']), '■■の話')

    def test_mask_all_is_a_safety_net(self):
        out = vault_settings.mask_all('a がん b', ['がん'])
        self.assertEqual(vault_settings.find_words(out, ['がん']), [])


class Append(Base):
    def test_mask_refuses_when_words_remain(self):
        import memory_append
        original = vault_settings.mask
        vault_settings.mask = lambda text, words: text   # 伏せきれなかった場合を作る
        try:
            texts, blocked, _ = memory_append.banned_check(self.vault, ['顧客Aの件'], True)
        finally:
            vault_settings.mask = original
        self.assertIsNotNone(blocked)
        self.assertTrue(blocked['blocked'])

    def test_blocks_banned_word_with_plain_message(self):
        before = (self.vault / 'decisions.md').read_bytes()
        done = run('memory_append.py', ['--vault', str(self.vault), 'decision', '--field', '仕事', '--text', '顧客Aの見積は来週'], self.env)
        report = json.loads(done.stdout.decode('utf-8'))
        self.assertEqual(done.returncode, 1)
        self.assertFalse(report['ok'])
        self.assertTrue(report['blocked'])
        self.assertEqual(report['blocked_words'], ['顧客A'])
        self.assertIn('書かずに止めました', report['reason'])
        self.assertEqual((self.vault / 'decisions.md').read_bytes(), before)

    def test_mask_writes_masked_line(self):
        done = run('memory_append.py', ['--vault', str(self.vault), 'decision', '--field', '仕事', '--text', '顧客Aの見積は来週', '--mask',
                                        '--date', '2026-11-30'], self.env)
        report = json.loads(done.stdout.decode('utf-8'))
        self.assertTrue(report['ok'], report)
        self.assertEqual(report['masked_words'], ['顧客A'])
        text = (self.vault / 'decisions.md').read_text(encoding='utf-8')
        self.assertIn('- 2026-11-30 [仕事] ■■の見積は来週', text)
        self.assertNotIn('顧客A', text)

    def test_log_is_checked_too_and_clean_text_passes(self):
        done = run('memory_append.py', ['--vault', str(self.vault), 'log', '--text', 'Confidential 資料の整理', '--time', '10:00', '--date', '2026-11-30'], self.env)
        self.assertEqual(done.returncode, 1)
        done = run('memory_append.py', ['--vault', str(self.vault), 'log', '--text', '週報の整理', '--time', '10:00', '--date', '2026-11-30'], self.env)
        self.assertEqual(done.returncode, 0, done.stdout)

    def test_category_is_checked_too(self):
        args = ['--vault', str(self.vault), 'log', '--text', '週報の整理', '--start', '10:00', '--end', '10:30', '--date', '2026-11-30']
        done = run('memory_append.py', args + ['--category', '顧客A対応'], self.env)
        self.assertEqual(done.returncode, 1)
        self.assertEqual(json.loads(done.stdout.decode('utf-8'))['blocked_words'], ['顧客A'])
        done = run('memory_append.py', args + ['--category', '顧客A対応', '--mask'], self.env)
        self.assertEqual(done.returncode, 0, done.stdout)
        text = (self.vault / 'diary' / '2026-11-30.md').read_text(encoding='utf-8')
        self.assertIn('（■■対応）', text)
        self.assertNotIn('顧客A', text)

    def test_no_settings_means_no_blocking(self):
        (self.vault / 'settings.md').unlink()
        done = run('memory_append.py', ['--vault', str(self.vault), 'decision', '--field', '仕事', '--text', '顧客Aの見積'], self.env)
        self.assertEqual(done.returncode, 0)


class BootFile(Base):
    def test_append_writes_boot_file_with_same_content_as_injection(self):
        done = run('memory_append.py', ['--vault', str(self.vault), 'decision', '--field', '仕事', '--text', '週次会議は火曜に変更', '--date', '2026-11-30'], self.env)
        report = json.loads(done.stdout.decode('utf-8'))
        self.assertTrue(report['boot_file'])
        boot = (self.vault / '.agent' / 'boot.md').read_text(encoding='utf-8')
        self.assertTrue(boot.startswith('<!-- 自動で作られるファイルです（生成: '))
        self.assertIn('週次会議は火曜に変更', boot)
        self.assertIn('結論', boot)                      # 出力形式の規則も同じ
        injected = json.loads(run('memory_boot.py', [], self.env, SESSION).stdout.decode('utf-8'))['hookSpecificOutput']['additionalContext']
        # boot.md は、記憶フォルダのデータの部分だけを区切りで囲む（0.15.1）。区切りと注意書きを除けば、注入される文脈と同じ
        for marker in (memory_boot.DATA_NOTICE + '\n', memory_boot.DATA_BEGIN + '\n', '\n' + memory_boot.DATA_END):
            self.assertIn(marker, boot)
            boot = boot.replace(marker, '')
        self.assertEqual(boot.split('\n', 1)[1].strip().replace('\n\n', '\n'), injected.strip().replace('\n\n', '\n'))

    def test_unchanged_content_is_not_rewritten_and_duplicate_does_not_write(self):
        first = memory_boot.write_boot_file(self.vault)
        self.assertIsNotNone(first)
        self.assertIsNone(memory_boot.write_boot_file(self.vault))
        self.assertFalse(Path(self.base / 'nothing').exists())

    def test_cli_write_file_and_never_raises_without_vault(self):
        done = run('memory_boot.py', ['--write-file'], self.env)
        self.assertEqual(done.returncode, 0)
        self.assertTrue((self.vault / '.agent' / 'boot.md').is_file())
        self.assertIsNone(memory_boot.write_boot_file(self.base / 'missing'))

    def test_boot_text_has_generated_timestamp(self):
        from datetime import datetime, timezone, timedelta
        text = memory_boot.boot_file_text(self.vault, now=datetime(2026, 11, 30, 3, 5, tzinfo=timezone(timedelta(hours=9))))
        self.assertIn('生成: 2026-11-30 03:05', text.split('\n', 1)[0])


class Nightly(Base):
    def test_vault_check_flags_existing_lines_without_echoing_them(self):
        (self.vault / 'work' / '案件.md').write_text('# 案件\n- 顧客Aの件\n- 普通の行\n- Confidential と顧客A\n', encoding='utf-8')
        report = vault_check.build(self.vault, date(2026, 11, 30))
        hits = [(h['path'], h['line'], h['words']) for h in report['banned_hits']]
        self.assertIn(('work/案件.md', 2, ['顧客A']), hits)
        self.assertIn(('work/案件.md', 4, ['顧客A', 'Confidential']), hits)
        self.assertNotIn('設定', json.dumps(report['banned_hits'], ensure_ascii=False))     # 設定ファイル自身は見ない
        self.assertNotIn('普通の行', json.dumps(report, ensure_ascii=False))
        self.assertEqual(len(report['banned_review_lines']), 2)
        self.assertIn('禁止語「顧客A」を含む行が work/案件.md に 2 行ある', report['banned_review_lines'][1] + report['banned_review_lines'][0])
        # すでに未解決で挙がっていれば、重ねて出さない
        review = self.vault / 'review-notes.md'
        review.write_text(review.read_text(encoding='utf-8') + '\n' + report['banned_review_lines'][0] + '\n', encoding='utf-8')
        again = vault_check.build(self.vault, date(2026, 11, 30))
        self.assertEqual(len(again['banned_review_lines']), 1)

    def test_review_suppression_needs_word_and_path_on_the_same_line(self):
        (self.vault / 'work' / '案件.md').write_text('# 案件\n- 顧客Aの件\n', encoding='utf-8')
        review = self.vault / 'review-notes.md'
        # 語は別の行・場所はまた別の行に出ているだけ: 抑止しない
        review.write_text(review.read_text(encoding='utf-8') + '\n- 2026-11-29 [確認] 禁止語「顧客A」を含む行が other.md に ある — 未解決\n'
                          '- 2026-11-29 [確認] work/案件.md の見直し — 未解決\n', encoding='utf-8')
        report = vault_check.build(self.vault, date(2026, 11, 30))
        self.assertEqual(len(report['banned_review_lines']), 1)

    def test_no_banned_words_no_hits(self):
        (self.vault / 'settings.md').write_text('# 設定\n', encoding='utf-8')
        (self.vault / 'work' / '案件.md').write_text('顧客A\n', encoding='utf-8')
        self.assertEqual(vault_check.build(self.vault, date(2026, 11, 30))['banned_hits'], [])


class StorageClass(Base):
    def personal_vault(self):
        home = self.base / 'home'
        vault = home / 'OneDrive' / 'AgentMemory'
        vault.mkdir(parents=True)
        (vault / 'settings.md').write_text(SETTINGS, encoding='utf-8')
        return home, vault

    def test_warning_when_company_but_in_personal_cloud(self):
        home, vault = self.personal_vault()
        warning = vault_settings.storage_warning(vault, home=home)
        self.assertIn('個人の OneDrive', warning)
        self.assertIn('会社のクラウド', warning)

    def test_no_warning_in_company_onedrive_or_local_or_personal_setting(self):
        home = self.base / 'home'
        company = home / 'OneDrive - 会社' / 'AgentMemory'
        company.mkdir(parents=True)
        (company / 'settings.md').write_text(SETTINGS, encoding='utf-8')
        self.assertEqual(vault_settings.storage_warning(company, home=home), '')
        self.assertEqual(vault_settings.storage_warning(self.vault, home=home), '')
        home2, vault2 = self.personal_vault()
        (vault2 / 'settings.md').write_text(SETTINGS.replace('会社のクラウド', '個人'), encoding='utf-8')
        self.assertEqual(vault_settings.storage_warning(vault2, home=home2), '')

    def test_boot_injection_warns_and_lists_banned_words(self):
        home, vault = self.personal_vault()
        setup_module.copy_starters(vault)
        env = dict(self.env, HOME=str(home), USERPROFILE=str(home))
        (self.base / 'config.json').write_text(json.dumps({'vault': str(vault)}), encoding='utf-8')
        text = json.loads(run('memory_boot.py', [], env, SESSION).stdout.decode('utf-8'))['hookSpecificOutput']['additionalContext']
        self.assertIn('[注意]', text)
        self.assertIn('個人の OneDrive', text)
        self.assertIn('顧客A', text)
        self.assertIn('記憶に書かない語', text)

    def test_boot_masks_banned_words_in_existing_files(self):
        (self.vault / 'decisions.md').write_text('# 決定ログ\n\n- 2026-11-29 [仕事] 顧客Aの見積を来週出す\n', encoding='utf-8')
        (self.vault / 'review-notes.md').write_text('# 確認\n\n- 2026-11-29 [確認] Confidential の扱い — 未解決\n', encoding='utf-8')
        text = json.loads(run('memory_boot.py', [], self.env, SESSION).stdout.decode('utf-8'))['hookSpecificOutput']['additionalContext']
        self.assertIn('■■の見積を来週出す', text)
        self.assertIn('■■ の扱い', text)
        self.assertNotIn('顧客Aの見積', text)

    def test_doctor_warns_but_does_not_fail(self):
        home, vault = self.personal_vault()
        saved = dict(os.environ)
        try:
            os.environ.update({'HOME': str(home), 'USERPROFILE': str(home), 'WORK_AGENT_CONFIG': str(self.base / 'c.json')})
            os.environ['WORK_AGENT_VAULT'] = str(vault)
            found = doctor.check_storage()
        finally:
            os.environ.clear()
            os.environ.update(saved)
        self.assertFalse(found['ok'])
        self.assertFalse(found['required'])
        self.assertIn('個人の OneDrive', found['detail'])
        self.assertTrue(found['hint'])


if __name__ == '__main__':
    unittest.main()
