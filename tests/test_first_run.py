"""初回設定の仕上げ（索引づくり・版の記録）と、変わったファイルの行の先回りの引き出し（標準ライブラリだけ）。

仮の HOME・設定・記憶フォルダだけを使い、本物の ~/.work-agent・~/.claude には触れない。
"""
import os
import shutil
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / 'scripts'
SAMPLE = ROOT / 'examples' / 'sample-vault'
sys.path.insert(0, str(SCRIPTS))

import memory_compile  # noqa: E402
import recall_index  # noqa: E402
import memory_recall  # noqa: E402
import setup  # noqa: E402
import upkeep  # noqa: E402
import vault_format  # noqa: E402

PROMPT = '昼に会議入れていい？'
NOON = '12時台に会議を入れない'


class Base(unittest.TestCase):
    def setUp(self):
        self.base = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, str(self.base), True)
        self.home = self.base / 'home'
        self.home.mkdir()
        self.vault = self.base / 'vault'
        self.config = self.base / 'config.json'
        env = {'HOME': str(self.home), 'USERPROFILE': str(self.home), 'WORK_AGENT_CONFIG': str(self.config),
               'WORK_AGENT_DEVICE': 'pc-test', 'CLAUDE_CONFIG_DIR': str(self.home / '.claude'), 'PYTHONUTF8': '1'}
        patcher = mock.patch.dict(os.environ, env)
        patcher.start()
        self.addCleanup(patcher.stop)
        for name in ('WORK_AGENT_MEMORY_BOOT', 'WORK_AGENT_HOST', 'WORK_AGENT_VAULT'):
            os.environ.pop(name, None)


class ChangedFiles(Base):
    def setUp(self):
        super().setUp()
        shutil.copytree(str(SAMPLE), str(self.vault))
        # 同じ決定が見本のテーマ別ファイルにもある。似た行は1行にまとまるので、決定ログの行だけを確かめるため、テーマ別のほうは外す
        prefs = self.vault / 'profile' / 'preferences.md'
        prefs.write_text('\n'.join(line for line in prefs.read_text(encoding='utf-8').split('\n') if NOON not in line), encoding='utf-8')
        self.assertTrue(memory_compile.compile_vault(self.vault, date(2026, 11, 28))['ok'])

    def recalled(self):
        return [a for a in memory_recall.recall(self.vault, PROMPT) if NOON in a['text'] and a['file'] == 'decisions.md']

    def test_old_line_is_still_recalled_after_the_file_gets_a_new_line(self):
        self.assertTrue(self.recalled())   # 索引のまま
        path = self.vault / 'decisions.md'
        with open(str(path), 'a', encoding='utf-8', newline='\n') as handle:
            handle.write('\n- 2026-11-29 [仕事] 新しく足した行は、まだ索引に無い\n')
        self.assertTrue(self.recalled())

    def test_removed_line_is_not_recalled(self):
        path = self.vault / 'decisions.md'
        lines = path.read_text(encoding='utf-8').split('\n')
        kept = [line for line in lines if NOON not in line]
        self.assertNotEqual(lines, kept)
        path.write_text('\n'.join(kept), encoding='utf-8')
        self.assertEqual(self.recalled(), [])

    def test_removed_file_is_not_recalled(self):
        (self.vault / 'decisions.md').unlink()
        self.assertEqual(self.recalled(), [])


class FirstSetup(Base):
    def run_setup(self):
        lines = []
        setup.run(str(self.vault), 'claude-code', assume_yes=True, out=lines.append)
        return lines

    def test_setup_builds_the_index(self):
        self.run_setup()
        self.assertTrue(recall_index.db_path(self.vault).is_file())   # 端末ごとの SQLite（記憶フォルダの外）
        self.assertFalse((self.vault / '.agent' / 'build' / memory_compile.INDEX_NAME).exists())

    def test_setup_survives_a_failing_index(self):
        with mock.patch.object(memory_compile, 'compile_vault', side_effect=RuntimeError('x')):
            self.run_setup()
        self.assertTrue(self.config.is_file())

    def test_setup_records_the_current_version_as_seen(self):
        self.assertIsNone(upkeep.seen_version())
        self.run_setup()
        self.assertEqual(upkeep.seen_version(), vault_format.plugin_version())
        self.assertIsNone(upkeep.session_start_text(host='claude-code', source='startup'))   # 初回の会話で「不明 から更新」を出さない

    def test_rerunning_setup_keeps_the_pending_review_for_existing_users(self):
        self.config.write_text('{"vault": "%s", "host": "claude-code"}' % str(self.vault).replace('\\', '/'), encoding='utf-8')
        self.run_setup()
        self.assertIsNone(upkeep.seen_version())   # 設定が前からある人（旧い版の利用者）の見直しは飛ばさない


if __name__ == '__main__':
    unittest.main()
