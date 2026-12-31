"""形を保つ部品（upkeep。scripts/upkeep.py・scripts/upkeep_rules.py・移行の段 0003-schedule-labels）の確認（標準ライブラリだけ）。

- 規則（upkeep_rules）と、docs/scheduling.md・docs/compat.md・手順書（setup・work-setup）が食い違わない（変更の PR が規則を足し忘れると落ちる）
- 自動の直し: 控えを取ってから直す・何度でも同じ・利用者が自分で変えたものは直さない・フックは例外を出さず短く終わる
- 仮の HOME・設定・記憶フォルダだけを使い、本物の ~/.work-agent・~/.claude には触れない
"""
import contextlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / 'scripts'
SAMPLE = ROOT / 'examples' / 'sample-vault'
sys.path.insert(0, str(SCRIPTS))

import hook  # noqa: E402
import migrate  # noqa: E402
import plugin_identity  # noqa: E402
import upkeep  # noqa: E402
import upkeep_rules  # noqa: E402
import vault_format  # noqa: E402

PLUGIN = plugin_identity.name()


def read(relative):
    return (ROOT / relative).read_text(encoding='utf-8')


def table_rows(text):
    """本文の表の行を [[セル, …], …] にする（区切り行は除く）。"""
    rows = []
    for line in text.splitlines():
        line = line.strip()
        if line.startswith('|') and not re.fullmatch(r'\|[\s:|-]+\|', line):
            rows.append([c.strip() for c in line.strip('|').split('|')])
    return rows


def section(text, heading):
    """「## 見出し」から次の「## 」までの本文。無ければ空。"""
    if ('## ' + heading) not in text:
        return ''
    return text.split('## ' + heading, 1)[1].split('\n## ', 1)[0]


def mine(items):
    return upkeep_rules.for_plugin(items, PLUGIN)


class RulesAgreeWithDocs(unittest.TestCase):
    def test_rules_are_well_formed(self):
        ids = [s['id'] for s in upkeep_rules.SCHEDULES]
        self.assertEqual(len(ids), len(set(ids)))
        for item in upkeep_rules.SCHEDULES:
            for key in ('id', 'plugins', 'name', 'time', 'request', 'old'):
                self.assertIn(key, item)
            for old in item['old']:
                self.assertIn(old['kind'], ('name', 'request', 'time'))
                self.assertNotEqual(old['value'], item[old['kind']], '旧い形が今の形と同じ: %s' % item['id'])
        for item in upkeep_rules.REMOVED_SCHEDULES:
            self.assertEqual(item['action'], 'delete')
            self.assertTrue(item['request_equals'] or item['request_contains'], item['id'])
            self.assertRegex(item['removed'], r'^\d+\.\d+\.\d+$')
        for rule in upkeep_rules.SETTINGS_RULES:
            self.assertIn(rule['kind'], ('line-prefix', 'line'))
            self.assertNotEqual(rule['old'], rule['new'])
        self.assertTrue(set(upkeep_rules.NO_RULE).isdisjoint({s['id'] for s in upkeep_rules.SCHEDULES}))

    def test_scheduling_table_equals_the_rules(self):
        """docs/scheduling.md の「起こす内容」の表の依頼文・時刻が、SCHEDULES の今の値と同じ（名前の表の ja の列も）。"""
        text = read('docs/scheduling.md')
        rows = [r for r in table_rows(section(text, '起こす内容')) if len(r) >= 3 and r[0] != 'いつ']
        expected = {s['request']: s for s in mine(upkeep_rules.SCHEDULES)}
        found = {}
        for when, request, _ in rows:
            request = request.strip('`')
            self.assertIn(request, expected, '表の依頼文が規則（SCHEDULES）に無い: %s' % request)
            self.assertIn(expected[request]['time'], when, '表の時刻が規則と違う: %s' % request)
            found[request] = when
        self.assertEqual(sorted(found), sorted(expected), '規則にあって表に無い定期実行がある')
        names = {r[0]: r[1] for r in table_rows(section(text, '定期実行の名前（利用者の言葉で）')) if len(r) > 2 and r[0] != '定期実行'}
        for item in mine(upkeep_rules.SCHEDULES):
            self.assertEqual(names.get(item['name']), item['name'], '名前の表（ja）に無い: %s' % item['name'])

    def test_defaults_md_is_the_generated_model(self):
        """docs/defaults.md（この版の既定の形＝手本）は upkeep.py defaults の出力と同じ。手で直さない。"""
        self.assertEqual(read('docs/defaults.md'), upkeep.defaults_text(),
                         'docs/defaults.md が生成物と違う。`python -X utf8 scripts/upkeep.py defaults --write` で作り直す')

    def test_defaults_text_has_the_model_parts(self):
        text = upkeep.defaults_text()
        self.assertIn(vault_format.plugin_version(), text)
        for item in mine(upkeep_rules.SCHEDULES):
            self.assertIn(item['request'], text)
            self.assertIn(item['time'], text)
            for old in item['old']:
                self.assertIn(old['value'], text)
        for item in mine(upkeep_rules.REMOVED_SCHEDULES):
            self.assertIn(item['id'], text)
        for rule in upkeep_rules.SETTINGS_RULES:
            self.assertIn(rule['new'], text)
        self.assertIn('直さない', text)
        self.assertEqual(text, upkeep.defaults_text(), '同じ入力からは同じ文')

    def test_defaults_differs_per_plugin(self):
        self.assertNotEqual(upkeep.defaults_text('personal-work-agent'), upkeep.defaults_text('one-memory'))

    def test_defaults_command_prints_and_writes_elsewhere(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(upkeep.main(['defaults']), 0)
        self.assertEqual(out.getvalue(), upkeep.defaults_text())
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / 'out.md'
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(upkeep.main(['defaults', '--out', str(target)]), 0)
            self.assertEqual(target.read_bytes().decode('utf-8'), upkeep.defaults_text())
            self.assertNotIn(b'\r', target.read_bytes())

    def test_session_start_points_at_defaults_md(self):
        self.assertIn('docs/defaults.md', upkeep.update_notice('0.1.0', '0.2.0', PLUGIN))

    def test_old_requests_are_not_current_anywhere(self):
        table = section(read('docs/scheduling.md'), '起こす内容')
        for item in upkeep_rules.SCHEDULES:
            for old in item['old']:
                if old['kind'] == 'request':
                    self.assertNotIn('`%s`' % old['value'], table.split('### ', 1)[0], '旧い依頼文が今の表に残っている')

    def test_compat_rows_are_tied_to_rules(self):
        """compat の「外した機能」の全行と、旧い名前・欄・依頼文を扱う行は、`（upkeep: <規則の id>）` で規則に結びつく。"""
        text = read('docs/compat.md')
        keywords = re.compile('旧い既定の時刻|旧い表示名|旧い依頼文|旧い欄|旧い見出し|旧い名前|外した|改名')
        valid = upkeep_rules.rule_ids()
        tagged = set()
        required = []
        for heading in ('外した機能',):
            required += table_rows(section(text, heading))[1:]
        compat_table = table_rows(text.split('\n## ', 1)[0]) if text.startswith('# ') else []
        required += [r for r in compat_table[1:] if keywords.search(' '.join(r))]
        self.assertTrue(required)
        for row in required:
            joined = ' '.join(row)
            found = re.search(r'upkeep:\s*([^）)]+)', joined)
            self.assertTrue(found, 'docs/compat.md の行に（upkeep: <規則の id>）が無い。upkeep_rules.py に規則を足し、行の頭に付ける（docs/upkeep.md）: %s' % row[0][:60])
            for rule_id in re.split(r'[,、\s]+', found.group(1).strip()):
                self.assertIn(rule_id, valid, '規則の id が無い: %s' % rule_id)
                tagged.add(rule_id)
        # 規則のほうも、compat のどこかの行から指されている
        needed = {s['id'] for s in mine(upkeep_rules.SCHEDULES) if s['old']} | {s['id'] for s in mine(upkeep_rules.REMOVED_SCHEDULES)} \
            | {r['id'] for r in upkeep_rules.SETTINGS_RULES}
        for rule_id in needed:
            self.assertIn(rule_id, tagged, 'compat に規則 %s を指す行が無い' % rule_id)

    def test_skills_use_the_current_requests(self):
        """setup・work-setup の手順書に書かれた「…の手順で…」の依頼文は、今の依頼文だけ（旧い形は upkeep.py schedules が出す）。"""
        current = {s['request'] for s in upkeep_rules.SCHEDULES}
        for relative in ('skills/setup/SKILL.md', 'skills/work-setup/SKILL.md'):
            if not (ROOT / relative).is_file():
                continue
            for quoted in re.findall(r'`([^`]*[a-z-]+ の手順で[^`]*)`', read(relative)):
                self.assertIn(quoted, current, '%s に今の依頼文でないものがある: %s' % (relative, quoted))
        self.assertIn(upkeep_rules.SCHEDULES[0]['request'], read('skills/setup/SKILL.md'))
        self.assertIn('upkeep.py', read('skills/setup/SKILL.md').split('**古い登録の見直し**', 1)[1].split('3.', 1)[0])
        if (ROOT / 'skills' / 'work-setup' / 'SKILL.md').is_file():
            text = read('skills/work-setup/SKILL.md')
            monthly = [s for s in upkeep_rules.SCHEDULES if s['id'] == 'monthly-report'][0]
            self.assertIn(monthly['request'], text)


class Base(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.base = Path(self.folder.name).resolve()
        self.home = self.base / 'home'
        self.home.mkdir()
        self.vault = self.base / 'vault'
        shutil.copytree(str(SAMPLE), str(self.vault))
        self.config = self.base / 'config.json'
        self.write_config({'vault': str(self.vault)})
        env = {'HOME': str(self.home), 'USERPROFILE': str(self.home), 'WORK_AGENT_CONFIG': str(self.config), 'WORK_AGENT_VAULT': str(self.vault),
               'WORK_AGENT_DEVICE': 'pc-test', 'CLAUDE_CONFIG_DIR': str(self.home / '.claude'), 'PYTHONUTF8': '1'}
        patcher = mock.patch.dict(os.environ, env)
        patcher.start()
        self.addCleanup(patcher.stop)
        for name in ('WORK_AGENT_MEMORY_BOOT', 'WORK_AGENT_HOST'):
            os.environ.pop(name, None)
        self.assertTrue(migrate.run(self.vault)['ok'])   # 印などを済ませておく（以降の試験は、旧い欄だけを足して確かめる）

    def write_config(self, data):
        self.config.write_text(json.dumps(data), encoding='utf-8')

    @property
    def settings(self):
        return self.vault / 'settings.md'

    def put_scheduling_lines(self, *lines, newline='\n'):
        """設定ファイルから 記憶整理・夜間の整理 の行を除き、末尾へ lines を足す。"""
        kept = [l for l in self.settings.read_text(encoding='utf-8').split('\n') if not l.startswith(('- 記憶整理：', '- 夜間の整理：'))]
        text = '\n'.join(kept).rstrip('\n') + '\n' + '\n'.join(lines) + '\n'
        self.settings.write_bytes(text.replace('\n', newline).encode('utf-8'))

    def state(self):
        return upkeep.state_path()


class SettingsLabels(Base):
    OLD = '- 夜間の整理：（例）毎日 3:00'
    NEW = '- 記憶整理：（例）毎日 3:00'

    def test_rename_keeps_the_value_and_other_lines(self):
        text = '# 設定\n\n## 定期実行（scheduling）\n\n%s\n- 使うアプリ：Claude\n' % self.OLD
        out = migrate.rename_settings_labels(text)
        self.assertEqual(out, text.replace(self.OLD, self.NEW))
        self.assertIsNone(migrate.rename_settings_labels(out))   # 何度でも同じ

    def test_crlf_and_bom_are_kept(self):
        text = '﻿# 設定\r\n\r\n%s\r\n- 使うアプリ：Claude\r\n' % self.OLD
        out = migrate.rename_settings_labels(text)
        self.assertEqual(out, text.replace(self.OLD, self.NEW))

    def test_customised_or_already_new_lines_are_left_alone(self):
        for text in ('- 夜間の整理（月曜）：x\n', '  - 夜間の整理：x\n', '- 夜間の整理 ：x\n', '## AI利用の分類（自分の）\n', '## AI利用の分類\n',
                     '- 記憶整理：月〜金 17:00\n- 夜間の整理：毎日 3:00\n', '## ログの分類（log-categories）\n\n## AI利用の分類（ai-usage）\n'):
            with self.subTest(text=text):
                self.assertIsNone(migrate.rename_settings_labels(text))

    def test_heading_rename_only_for_the_exact_old_line(self):
        out = migrate.rename_settings_labels('## AI利用の分類（ai-usage）\n\n- 家事: レシピ\n')
        self.assertEqual(out, '## ログの分類（log-categories）\n\n- 家事: レシピ\n')

    def test_keep_days_default_changes_only_the_exact_template_line(self):
        old = '- 残す日数：2（既定。これより新しい定期実行の会話は残す）'
        new = '- 残す日数：1（既定。これより新しい定期実行の会話は残す）'
        text = '# 設定\n\n%s\n- 使うアプリ：Claude\n' % old
        self.assertEqual(migrate.rename_settings_labels(text), text.replace(old, new))
        self.assertIsNone(migrate.rename_settings_labels(new))   # 何度でも同じ
        for kept in ('- 残す日数：5（既定。これより新しい定期実行の会話は残す）', '- 残す日数：2\n', '- 残す日数：2（既定）', '- 残す日数：3'):
            with self.subTest(kept=kept):
                self.assertIsNone(migrate.rename_settings_labels('# 設定\n\n%s\n' % kept))
        self.assertEqual(migrate.rename_settings_labels(text.replace('\n', '\r\n')), text.replace(old, new).replace('\n', '\r\n'))

    def test_step_applies_with_backup_and_log_and_is_idempotent(self):
        self.put_scheduling_lines(self.OLD)
        original = self.settings.read_bytes()
        first = upkeep.run(self.vault)
        self.assertIn('0003-schedule-labels', first['vault_steps']['applied'])
        self.assertIn(self.NEW, self.settings.read_text(encoding='utf-8'))
        self.assertNotIn(self.OLD, self.settings.read_text(encoding='utf-8'))
        backups = [p for p in (self.vault / '.agent' / 'backups' / 'migrations').rglob('settings.md')]
        self.assertTrue(any(p.read_bytes() == original for p in backups), '控えが元と同じでない')
        self.assertIn('0003-schedule-labels', (self.vault / '.agent' / 'migrations.log').read_text(encoding='utf-8'))
        second = upkeep.run(self.vault)
        self.assertEqual(second['vault_steps']['applied'], [])
        self.assertEqual(second['vault_steps']['pending'], [])

    def test_dry_run_writes_nothing(self):
        self.put_scheduling_lines(self.OLD)
        before = self.settings.read_bytes()
        report = upkeep.run(self.vault, dry_run=True)
        self.assertIn('0003-schedule-labels', report['vault_steps']['pending'])
        self.assertEqual(self.settings.read_bytes(), before)
        self.assertFalse(any((self.vault / '.agent' / 'backups').rglob('migrations/*/settings.md')) if (self.vault / '.agent' / 'backups' / 'migrations').is_dir() else False)

    def test_customised_settings_file_is_not_touched(self):
        self.put_scheduling_lines('- 夜間の整理（自分用）：毎日 3:00', '- 記憶整理：月〜金 17:00')
        before = self.settings.read_bytes()
        report = upkeep.run(self.vault)
        self.assertEqual(report['vault_steps']['applied'], [])
        self.assertEqual(self.settings.read_bytes(), before)

    def test_newer_format_vault_is_read_only(self):
        self.put_scheduling_lines(self.OLD)
        (self.vault / '.agent' / 'format.json').write_text(json.dumps({'format': vault_format.FORMAT + 1, 'written_by': 'x 99'}), encoding='utf-8')
        before = self.settings.read_bytes()
        report = upkeep.run(self.vault)
        self.assertEqual(report['vault_steps']['applied'], [])
        self.assertEqual(self.settings.read_bytes(), before)


class ConfigKeys(Base):
    def test_removed_keys_are_dropped_after_a_backup_and_only_once(self):
        self.write_config({'vault': str(self.vault), 'host': 'claude-code', 'gone': 1, 'paths': {'reports': 'r'}})
        original = self.config.read_bytes()
        with mock.patch.object(upkeep_rules, 'CONFIG_REMOVED_KEYS', ('gone', 'also-gone')):
            dry = upkeep.fix_config(dry_run=True)
            self.assertEqual(dry['removed'], ['gone'])
            self.assertEqual(self.config.read_bytes(), original)
            done = upkeep.fix_config()
            self.assertEqual(done['removed'], ['gone'])
            self.assertEqual(done['backup'].read_bytes(), original)
            self.assertEqual(done['backup'].parent, self.config.parent)
            data = json.loads(self.config.read_text(encoding='utf-8'))
            self.assertEqual(data, {'vault': str(self.vault), 'host': 'claude-code', 'paths': {'reports': 'r'}})
            again = upkeep.fix_config()
            self.assertEqual((again['removed'], again['backup']), ([], None))
            self.assertEqual(len(list(self.base.glob('config.json.bak-*'))), 1)

    def test_unreadable_config_is_left_alone(self):
        self.config.write_text('{ not json', encoding='utf-8')
        with mock.patch.object(upkeep_rules, 'CONFIG_REMOVED_KEYS', ('gone',)):
            self.assertEqual(upkeep.fix_config()['removed'], [])
        self.assertEqual(self.config.read_text(encoding='utf-8'), '{ not json')

    def test_removed_keys_are_only_the_task_screen_calendar_url(self):
        self.assertEqual(tuple(upkeep_rules.CONFIG_REMOVED_KEYS), ('calendar_url',))


class Proposals(unittest.TestCase):
    def test_old_forms_are_proposed_and_custom_ones_are_not(self):
        registered = [
            {'name': '夜間の整理', 'request': 'dreaming の手順で夜間の整理をして', 'time': '毎日 3:00'},
            {'name': '私の自己改善', 'request': 'self-improvement の手順でAgent自己改善をして', 'time': '毎週土曜 9:00'},
            {'name': '自分用', 'request': '自分で書いた依頼文'},
            {'name': '朝', 'request': 'briefing の手順で今日の予定を作って届けて。宛先は本人のアドレスだけ', 'time': '毎日 7:20'},
        ]
        proposals = upkeep.propose(registered, 'personal-work-agent')
        self.assertEqual([(p['index'], p['action'], p['id']) for p in proposals], [(0, 'update', 'memory-tidy')])
        self.assertEqual(proposals[0]['changes']['request']['to'], 'dreaming の手順で記憶整理をして')
        self.assertEqual(proposals[0]['changes']['name']['to'], '記憶整理')
        self.assertEqual(proposals[0]['changes']['time']['to'], '火〜土 2:00')   # 旧い既定の毎日は直す（消さない）

    def test_old_default_time_name_and_name_alone_is_not_enough(self):
        old = {'name': '自己改善の点検', 'request': 'self-improvement の手順で自己改善の点検をして', 'time': '毎週土曜 8:00'}
        change = upkeep.propose([old], 'personal-work-agent')[0]['changes']
        self.assertEqual(sorted(change), ['name', 'request', 'time'])
        other = {'name': '夜間の整理', 'request': '自分の依頼文'}   # 名前だけ旧い（依頼文が違う）なら、利用者のもの
        self.assertEqual(upkeep.propose([other], 'personal-work-agent'), [])

    def test_memory_tidy_registered_on_this_pc_is_proposed_for_removal(self):
        request = 'dreaming の手順で記憶整理をして'
        registered = [{'name': '記憶整理', 'request': request, 'time': '月〜金 16:45'},
                      {'name': '記憶整理', 'request': request + '。記憶フォルダは ドライブの Agent Memory', 'time': '火〜土 2:00'}]
        proposals = upkeep.propose(registered, 'one-memory')
        self.assertEqual([(p['index'], p['action'], p['id']) for p in proposals], [(0, 'delete', 'memory-tidy')])
        self.assertIn('クラウド', proposals[0]['reason'])

    def test_removed_features_and_duplicates(self):
        registered = [{'name': 'x', 'request': '定期実行ガイドの日次点検に従い、チャットの記録漏れを確認して'},
                      {'name': 'y', 'request': '毎週の定期完了確認をして'},
                      {'name': 'a', 'request': 'mail-check の手順でメールを確認して'}, {'name': 'b', 'request': 'mail-check の手順でメールを確認して'}]
        found = [(p['index'], p['action'], p['id']) for p in upkeep.propose(registered, 'personal-work-agent')]
        self.assertEqual(found, [(0, 'delete', 'daily-check'), (1, 'delete', 'task-completion-check'), (3, 'delete', 'mail')])

    def test_other_plugin_has_only_its_own_rules(self):
        registered = [{'request': 'dreaming の手順で夜間の整理をして'}, {'request': 'ai-usage の手順で今週のAI利用の図を作って'}]
        self.assertEqual([p['id'] for p in upkeep.propose(registered, 'one-memory')], ['memory-tidy'])

    def test_cli_registered_json(self):
        data = json.dumps([{'request': 'dreaming の手順で夜間の整理をして'}])
        out = io.StringIO()
        with mock.patch.object(sys, 'stdin', io.StringIO(data)), contextlib.redirect_stdout(out):
            self.assertEqual(upkeep.main(['schedules', '--registered', '-', '--json']), 0)
        self.assertEqual(json.loads(out.getvalue())['proposals'][0]['id'], 'memory-tidy')


class SchedulesCommand(unittest.TestCase):
    def test_report_filters_by_plugin(self):
        report = upkeep.schedules_report('one-memory')
        self.assertEqual([s['id'] for s in report['schedules']], ['memory-tidy'])
        self.assertEqual([r['id'] for r in report['removed']], ['agent-memory-tidy'])
        full = upkeep.schedules_report('personal-work-agent')
        self.assertEqual([s['id'] for s in full['schedules']], [s['id'] for s in upkeep_rules.SCHEDULES])
        self.assertEqual([r['id'] for r in full['removed']], ['daily-check', 'task-completion-check'])

    def test_language_comes_from_the_name_table(self):
        report = upkeep.schedules_report(lang='en')
        self.assertEqual(report['schedules'][0]['name_in_lang'], 'Memory tidy')
        self.assertEqual(upkeep.schedules_report(lang='xx')['schedules'][0]['name_in_lang'], '記憶整理')

    def test_text_and_json_output(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(upkeep.main(['schedules']), 0)
        self.assertIn(upkeep_rules.SCHEDULES[0]['request'], out.getvalue())
        self.assertIn('一字一句', out.getvalue())
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(upkeep.main(['schedules', '--json']), 0)
        self.assertEqual(json.loads(out.getvalue())['schedules'][0]['id'], 'memory-tidy')


class SessionStart(Base):
    SOURCE = 'startup'

    def text(self, host='claude-code', source='startup'):
        return upkeep.session_start_text(host=host, source=source)

    def test_version_change_is_announced_once_per_version(self):
        first = self.text()
        self.assertIn('更新されました', first)
        self.assertIn('upkeep.py', first)
        self.assertIn('「はい」', first)
        self.assertIn('不明', first)   # 前の版の記録が無い
        self.assertEqual(upkeep.seen_version(), vault_format.plugin_version())
        self.assertIsNone(self.text())
        self.assertIsNone(self.text(source='resume'))
        with mock.patch.object(vault_format, 'plugin_version', return_value='99.0.0'):
            third = self.text()
            self.assertIn('から 99.0.0 に', third)
            self.assertIsNone(self.text())

    def test_only_desktop_hosts_and_real_starts_are_asked(self):
        self.assertIsNone(self.text(host='cursor'))
        self.assertIsNone(self.text(source='compact'))
        self.assertIsNone(self.text(source='clear'))
        self.assertFalse(self.state().exists())   # 促さなかった版は記録しない
        self.assertIn('更新', self.text(host='codex'))

    def test_nothing_happens_before_first_time_setup(self):
        self.settings.unlink()
        self.assertIsNone(self.text())
        self.assertFalse(self.state().exists())

    def test_opt_out(self):
        self.write_config({'vault': str(self.vault), 'upkeep': False})
        self.put_scheduling_lines('- 夜間の整理：x')
        before = self.settings.read_bytes()
        self.assertIsNone(self.text())
        self.assertEqual(self.settings.read_bytes(), before)
        self.assertFalse(self.state().exists())

    def test_quiet_fix_is_one_short_line_and_does_not_ask_again(self):
        upkeep.write_seen()
        self.put_scheduling_lines('- 夜間の整理：（例）毎日 3:00')
        text = self.text()
        self.assertEqual(len(text.splitlines()), 1)
        self.assertIn('自動で合わせました', text)
        self.assertIn('0003-schedule-labels', text)
        self.assertIsNone(self.text())

    def test_mark_seen_prevents_the_notice(self):
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(upkeep.main(['mark-seen']), 0)
        self.assertIsNone(self.text())
        state = json.loads(self.state().read_text(encoding='utf-8'))
        self.assertEqual(state['seen'][PLUGIN], vault_format.plugin_version())
        self.assertEqual(self.state().parent, self.config.parent)

    def test_state_is_kept_per_plugin(self):
        upkeep.write_seen('1.0.0', plugin='other-plugin')
        self.assertEqual(upkeep.seen_version('other-plugin'), '1.0.0')
        self.assertIn('不明', self.text())   # このプラグインの分は無い

    def test_never_raises(self):
        for patched in ('run', 'seen_version', 'write_seen', 'enabled'):
            with self.subTest(patched=patched), mock.patch.object(upkeep, patched, side_effect=RuntimeError('boom')):
                try:
                    self.text()
                except BaseException as error:   # noqa: B036
                    self.fail('例外が出た: %r' % error)
        self.state().write_text('{ broken', encoding='utf-8')
        self.assertIn('更新', self.text())   # 壊れた記録は無いものとして扱う

    def test_unwritable_state_does_not_ask_every_time(self):
        with mock.patch.object(upkeep, 'write_seen', side_effect=OSError('read-only')):
            self.assertIsNone(self.text())

    def test_hook_component_is_registered_after_boot_and_prints_nothing_in_print_mode(self):
        names = hook.registered('session-start', 'claude-code')
        self.assertIn('upkeep', names)
        self.assertEqual(names.index('upkeep'), names.index('memory_boot') + 1)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(hook.main(['session-start', '--host', 'claude-code', '--print']), 0)
        self.assertNotIn('形の維持', out.getvalue())
        self.assertFalse(self.state().exists())

    def test_hook_collects_the_line_and_survives_a_failing_component(self):
        payload = {'hook_event_name': 'SessionStart', 'source': 'startup'}
        texts = hook.collect('session-start', 'claude-code', 'claude', payload)
        self.assertTrue(any('[形の維持]' in t for t in texts))
        os.remove(str(self.state()))
        with mock.patch.object(upkeep, 'session_start_text', side_effect=RuntimeError('boom')):
            self.assertFalse(any('[形の維持]' in t for t in hook.collect('session-start', 'claude-code', 'claude', payload)))

    def test_hook_script_exits_zero_quickly_with_valid_output(self):
        payload = json.dumps({'hook_event_name': 'SessionStart', 'source': 'startup'})
        started = time.time()
        done = subprocess.run([sys.executable, '-X', 'utf8', str(SCRIPTS / 'hook.py'), 'session-start', '--host', 'claude-code'], input=payload,
                              capture_output=True, text=True, encoding='utf-8', env=dict(os.environ))
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertLess(time.time() - started, hook.BUDGETS['session-start'])
        context = json.loads(done.stdout)['hookSpecificOutput']['additionalContext']
        self.assertIn('[形の維持]', context)
        again = subprocess.run([sys.executable, '-X', 'utf8', str(SCRIPTS / 'hook.py'), 'session-start', '--host', 'claude-code'], input=payload,
                               capture_output=True, text=True, encoding='utf-8', env=dict(os.environ))
        self.assertNotIn('[形の維持]', again.stdout)   # 版ごとに1回だけ

    def test_hook_does_not_touch_the_real_home(self):
        self.text()
        for path in (self.home / '.work-agent', self.home / '.claude'):
            self.assertFalse(path.exists(), path)


class Command(Base):
    def test_check_runs_and_reports_json(self):
        self.put_scheduling_lines('- 夜間の整理：（例）毎日 3:00')
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(upkeep.main(['--vault', str(self.vault), '--json']), 0)
        report = json.loads(out.getvalue())
        self.assertIn('0003-schedule-labels', report['vault_steps']['applied'])
        self.assertTrue(report['vault_steps']['backups'])

    def test_text_output_and_dry_run(self):
        self.put_scheduling_lines('- 夜間の整理：（例）毎日 3:00')
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(upkeep.main(['--vault', str(self.vault), '--dry-run']), 0)
        self.assertIn('0003-schedule-labels', out.getvalue())
        self.assertIn('夜間の整理：', self.settings.read_text(encoding='utf-8'))


if __name__ == '__main__':
    unittest.main()
