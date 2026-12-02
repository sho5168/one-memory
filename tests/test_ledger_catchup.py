"""台帳の追いつき合流（セッション開始時に、前日までの件を裏で合流する）の確認（標準ライブラリだけ）。"""
import json
import os
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'scripts'))
sys.path.insert(0, str(ROOT / 'tests'))

import ledger  # noqa: E402
import ledger_fold  # noqa: E402
import memory_boot  # noqa: E402
from test_ledger import LedgerCase, at, read  # noqa: E402

TODAY = date(2026, 11, 28)
YESTERDAY = date(2026, 11, 27)


class CatchUp(LedgerCase):
    def setUp(self):
        super().setUp()
        env = mock.patch.dict(os.environ, {'WORK_AGENT_CONFIG': str(self.root / 'none.json')})
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop('WORK_AGENT_LEDGER_CATCHUP', None)

    def should(self):
        return ledger.should_catch_up(self.root, today=TODAY)

    def test_no_ledger_folder(self):
        self.assertFalse(self.should())

    def test_only_todays_atoms(self):
        self.on()
        self.decision('仕事', '今日の件', day=TODAY)
        self.assertFalse(self.should())

    def test_yesterdays_atom(self):
        self.on()
        self.decision('仕事', '昨日の件', day=YESTERDAY)
        self.assertTrue(self.should())

    def test_marker_today_skips(self):
        self.on()
        self.decision('仕事', '昨日の件', day=YESTERDAY)
        ledger.write_marker(self.root, TODAY, 'pc-b')
        self.assertFalse(self.should())
        ledger.write_marker(self.root, YESTERDAY, 'pc-b')
        self.assertTrue(self.should())

    def test_opt_out(self):
        self.on()
        self.decision('仕事', '昨日の件', day=YESTERDAY)
        for value in ('0', 'false'):
            with mock.patch.dict(os.environ, {'WORK_AGENT_LEDGER_CATCHUP': value}):
                self.assertFalse(self.should())
        config = self.root / 'config.json'
        config.write_text(json.dumps({'ledger_catchup': False}), encoding='utf-8')
        with mock.patch.dict(os.environ, {'WORK_AGENT_CONFIG': str(config)}):
            self.assertFalse(self.should())
            with mock.patch.dict(os.environ, {'WORK_AGENT_LEDGER_CATCHUP': '1'}):
                self.assertTrue(self.should())

    def test_unreadable_vault(self):
        self.assertFalse(ledger.should_catch_up(self.root / 'missing', today=TODAY))

    def test_start_spawns_once_and_notes(self):
        self.on()
        self.decision('仕事', '昨日の件', day=YESTERDAY)
        spawn = mock.Mock()
        note = memory_boot.start_catch_up(spawn=spawn, vault=self.root, today=TODAY)
        spawn.assert_called_once_with()
        self.assertIn('1 件', note)

    def test_start_does_nothing_when_not_needed(self):
        self.on()
        spawn = mock.Mock()
        self.assertEqual(memory_boot.start_catch_up(spawn=spawn, vault=self.root, today=TODAY), '')
        spawn.assert_not_called()

    def test_start_swallows_errors(self):
        self.on()
        self.decision('仕事', '昨日の件', day=YESTERDAY)
        spawn = mock.Mock(side_effect=OSError('no'))
        self.assertEqual(memory_boot.start_catch_up(spawn=spawn, vault=self.root, today=TODAY), '')

    def test_fold_catch_up_only_before_today(self):
        self.on()
        self.decision('仕事', '昨日の決定', day=YESTERDAY, now=at(9, 0))
        self.decision('仕事', '今日の決定', day=TODAY, now=at(9, 5))
        self.log('昨日の話題 — 作業', day=YESTERDAY, now=at(10, 31))
        self.log('今日の話題 — 作業', day=TODAY, now=at(10, 32))
        report = ledger_fold.build(self.root, apply=True, catch_up=True, today=TODAY)
        self.assertTrue(report['ok'])
        self.assertEqual(report['folded'], 2)
        decisions = read(self.root / 'decisions.md')
        self.assertIn('昨日の決定', decisions)
        self.assertNotIn('今日の決定', decisions)
        self.assertTrue((self.root / 'diary' / '2026-11-27.md').is_file())
        self.assertFalse((self.root / 'diary' / '2026-11-28.md').exists())
        marker = ledger.read_marker(self.root)
        self.assertEqual(marker['last'], '2026-11-28')
        self.assertTrue(marker['device'])
        self.assertFalse(self.should())

    def test_plain_apply_writes_marker(self):
        self.on()
        self.decision('仕事', '今日の決定', day=TODAY)
        ledger_fold.build(self.root, apply=True, today=TODAY)
        self.assertEqual(ledger.read_marker(self.root)['last'], '2026-11-28')

    def test_dry_run_writes_no_marker(self):
        self.on()
        self.decision('仕事', '昨日の決定', day=YESTERDAY)
        ledger_fold.build(self.root, apply=False, catch_up=True, today=TODAY)
        self.assertEqual(ledger.read_marker(self.root), {})


if __name__ == '__main__':
    unittest.main()
