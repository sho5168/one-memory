"""日記の拾い直しの `--since-last-run` と `--mark-done`（前回の記憶整理の日から今日まで）の確認（標準ライブラリだけ・仮の HOME）。"""
import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'scripts'))

import diary_backfill  # noqa: E402

TODAY = date(2026, 12, 16)


class SinceLastRun(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.base = Path(self.folder.name).resolve()
        self.home = self.base / 'home'
        self.home.mkdir()
        self.vault = self.base / 'vault'
        (self.vault / 'diary').mkdir(parents=True)
        self.config = self.home / '.work-agent' / 'config.json'     # 状態ファイルは、設定ファイルと同じフォルダ（このPCだけ）
        patcher = mock.patch.dict(os.environ, {'HOME': str(self.home), 'USERPROFILE': str(self.home), 'WORK_AGENT_CONFIG': str(self.config),
                                               'WORK_AGENT_VAULT': str(self.vault), 'WORK_AGENT_HOST': 'claude-code',
                                               'CLAUDE_CONFIG_DIR': str(self.home / '.claude')})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.state = self.config.parent / 'dreaming.json'

    def record(self, day):
        self.state.parent.mkdir(parents=True, exist_ok=True)
        self.state.write_text(json.dumps({'last_run': day.isoformat()}), encoding='utf-8')

    def dates(self, **kwargs):
        return [d.isoformat() for d in diary_backfill.dates_since_last_run(TODAY, last_run=diary_backfill.read_last_run(), **kwargs)]

    def test_state_file_is_per_pc_next_to_the_config_and_not_in_the_vault(self):
        self.assertEqual(diary_backfill.state_path(), self.state)
        self.assertFalse(str(self.state).startswith(str(self.vault)))

    def test_no_record_is_today_and_yesterday(self):
        self.assertEqual(self.dates(), ['2026-12-15', '2026-12-16'])

    def test_record_three_days_ago_gives_four_dates_including_that_day(self):
        self.record(TODAY - timedelta(days=3))
        self.assertEqual(self.dates(), ['2026-12-13', '2026-12-14', '2026-12-15', '2026-12-16'])

    def test_record_today_gives_today_only(self):
        self.record(TODAY)
        self.assertEqual(self.dates(), ['2026-12-16'])

    def test_old_record_is_capped_at_max_days(self):
        self.record(TODAY - timedelta(days=20))
        got = self.dates()
        self.assertEqual((len(got), got[0], got[-1]), (7, '2026-12-10', '2026-12-16'))
        self.assertEqual(len(self.dates(max_days=3)), 3)
        self.assertEqual(self.dates(max_days=0), ['2026-12-16'])

    def test_future_or_broken_record_falls_back_to_today_and_yesterday(self):
        self.record(TODAY + timedelta(days=5))
        self.assertEqual(self.dates(), ['2026-12-15', '2026-12-16'])
        for text in ('{ not json', '[]', '{"last_run": 5}', '{"last_run": "ひどい"}', ''):
            with self.subTest(text=text):
                self.state.write_text(text, encoding='utf-8')
                self.assertIsNone(diary_backfill.read_last_run())
                self.assertEqual(self.dates(), ['2026-12-15', '2026-12-16'])
        self.state.write_bytes(b'\xff\xfe\x00bad')
        self.assertEqual(self.dates(), ['2026-12-15', '2026-12-16'])

    def test_mark_done_writes_and_the_next_run_starts_from_it(self):
        self.record(TODAY - timedelta(days=9))
        self.assertEqual(diary_backfill.mark_done(TODAY - timedelta(days=2)), '2026-12-14')
        self.assertEqual(json.loads(self.state.read_text(encoding='utf-8')), {'last_run': '2026-12-14'})
        self.assertEqual(self.state.read_bytes().count(b'\r'), 0)
        self.assertEqual(self.dates(), ['2026-12-14', '2026-12-15', '2026-12-16'])
        self.assertEqual([p.name for p in self.state.parent.iterdir() if p.name.endswith('.tmp')], [])

    def test_mark_done_keeps_other_fields_and_repairs_a_broken_file(self):
        self.state.parent.mkdir(parents=True)
        self.state.write_text(json.dumps({'other': 1}), encoding='utf-8')
        diary_backfill.mark_done(TODAY)
        self.assertEqual(json.loads(self.state.read_text(encoding='utf-8')), {'other': 1, 'last_run': '2026-12-16'})
        self.state.write_text('{ broken', encoding='utf-8')
        diary_backfill.mark_done(TODAY)
        self.assertEqual(diary_backfill.read_last_run(), TODAY)

    def run_main(self, *args, today=TODAY):
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.object(diary_backfill, 'today_local', return_value=today), \
                mock.patch.object(diary_backfill, 'sessions_of_day', return_value=([], [])), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = diary_backfill.main(list(args) + ['--vault', str(self.vault)] if '--mark-done' not in args else list(args))
        return code, out.getvalue(), err.getvalue()

    def test_cli_since_last_run_outputs_one_json_with_per_day_payloads(self):
        self.record(TODAY - timedelta(days=2))
        code, out, _ = self.run_main('--since-last-run')
        self.assertEqual(code, 0)
        report = json.loads(out)
        self.assertEqual(report['contract'], 'diary_backfill/1')
        self.assertEqual(report['dates'], ['2026-12-14', '2026-12-15', '2026-12-16'])
        self.assertEqual(report['last_run'], '2026-12-14')
        self.assertEqual([d['date'] for d in report['days']], report['dates'])
        self.assertTrue(report['ok'])
        single = json.loads(self.run_main('2026-12-15')[1])
        self.assertEqual(report['days'][1], single)      # 1日ぶんの出力と同じ形
        self.assertNotIn('contract', single)             # 1日ぶんの出力は変えない

    def test_cli_without_record_or_with_broken_state_never_crashes(self):
        report = json.loads(self.run_main('--since-last-run')[1])
        self.assertEqual((report['dates'], report['last_run']), (['2026-12-15', '2026-12-16'], None))
        self.state.parent.mkdir(parents=True, exist_ok=True)
        self.state.write_text('{ broken', encoding='utf-8')
        self.assertEqual(json.loads(self.run_main('--since-last-run')[1])['dates'], ['2026-12-15', '2026-12-16'])
        self.assertEqual(json.loads(self.run_main('--since-last-run', '--max-days', '1')[1])['dates'], ['2026-12-16'])

    def test_cli_mark_done_records_today_and_cannot_be_combined(self):
        code, out, _ = self.run_main('--mark-done')
        self.assertEqual((code, json.loads(out)['last_run']), (0, '2026-12-16'))
        self.assertEqual(diary_backfill.read_last_run(), TODAY)
        self.assertEqual(self.run_main('--mark-done', '--since-last-run')[0], 2)
        self.assertEqual(self.run_main('--mark-done', '2026-12-01')[0], 2)

    def test_cli_mark_done_failure_is_reported_not_raised(self):
        self.state.parent.mkdir(parents=True, exist_ok=True)
        self.state.mkdir()          # ファイルの場所がフォルダで、書けない
        code, out, _ = self.run_main('--mark-done')
        self.assertEqual(code, 1)
        self.assertFalse(json.loads(out)['ok'])
        self.assertEqual(json.loads(self.run_main('--since-last-run')[1])['dates'], ['2026-12-15', '2026-12-16'])

    def test_unreadable_chat_log_makes_ok_false(self):
        with mock.patch.object(diary_backfill, 'today_local', return_value=TODAY), \
                mock.patch.object(diary_backfill, 'sessions_of_day', side_effect=diary_backfill.work_host.HostError('なし')):
            report = diary_backfill.build_since_last_run(TODAY, vault=str(self.vault))
        self.assertFalse(report['ok'])
        self.assertEqual(len(report['days']), 2)


if __name__ == '__main__':
    unittest.main()
