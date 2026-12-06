"""スマホ・claude.ai の入口: boot.md の自動作成、手書き版を上書きしない、入口スキル、doctor の検査。

    python -X utf8 -m unittest discover -s tests
"""
import io
import os
import re
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'scripts'))

import doctor  # noqa: E402
import memory_boot  # noqa: E402
import setup  # noqa: E402


class MobileEntry(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        self.vault = self.base / 'agent-memory'
        self.saved = dict(os.environ)
        os.environ['WORK_AGENT_CONFIG'] = str(self.base / 'config.json')
        os.environ.pop('WORK_AGENT_VAULT', None)

    def tearDown(self):
        os.environ.clear()
        os.environ.update(self.saved)
        self.tmp.cleanup()

    def run_setup(self):
        lines = []
        setup.run(vault_arg=str(self.vault), host_arg='claude-code', assume_yes=True, out=lines.append)
        return '\n'.join(lines)

    def test_setup_creates_boot_and_prints_preference_line(self):
        out = self.run_setup()
        boot = self.vault / '.agent' / 'boot.md'
        self.assertTrue(boot.is_file())
        self.assertIn(memory_boot.AUTO_MARK, boot.read_text(encoding='utf-8').split('\n', 1)[0])
        self.assertIn('最初に、自分が持ち主の記憶フォルダ agent-memory（共有されたものは使わない）の .agent/boot.md を読み、その規則に従う。', out)
        self.assertEqual(memory_boot.boot_status(self.vault)[0], 'ok')

    def test_handwritten_boot_is_not_overwritten(self):
        self.run_setup()
        boot = self.vault / '.agent' / 'boot.md'
        boot.write_text('手書きの boot\n規則\n', encoding='utf-8')
        self.assertIsNone(memory_boot.write_boot_file(self.vault))
        self.assertEqual(boot.read_text(encoding='utf-8'), '手書きの boot\n規則\n')
        self.assertTrue((self.vault / '.agent' / memory_boot.SUGGESTED_FILE).is_file())
        self.assertEqual(memory_boot.boot_status(self.vault)[0], 'manual')

    def test_auto_boot_is_refreshed(self):
        self.run_setup()
        (self.vault / 'decisions.md').write_text((self.vault / 'decisions.md').read_text(encoding='utf-8') + '\n- 2026-12-06 [テスト] 新しい決定\n', encoding='utf-8')
        self.assertIsNotNone(memory_boot.write_boot_file(self.vault))
        self.assertFalse((self.vault / '.agent' / memory_boot.SUGGESTED_FILE).exists())

    def test_doctor_reports_missing_and_stale_boot(self):
        self.run_setup()
        os.environ['WORK_AGENT_VAULT'] = str(self.vault)
        self.assertTrue(doctor.check_boot()['ok'])
        boot = self.vault / '.agent' / 'boot.md'
        text = boot.read_text(encoding='utf-8')
        boot.write_text(re.sub(r'生成: \d{4}-\d{2}-\d{2}', '生成: 2020-01-01', text, 1), encoding='utf-8')
        self.assertFalse(doctor.check_boot()['ok'])
        boot.unlink()
        self.assertFalse(doctor.check_boot()['ok'])

    def test_entry_skill_description_has_no_angle_brackets(self):
        self.assertTrue(doctor.check_skill_descriptions()['ok'])
        skill = (ROOT / 'skills' / 'memory-bootstrap' / 'SKILL.md').read_text(encoding='utf-8')
        self.assertIn('name: memory-bootstrap', skill)
        self.assertIn('.agent/boot.md', skill)
        self.assertLess(len(skill), 1500)   # 入口は「最初に boot.md を読め」だけ

    def test_doctor_detects_angle_brackets(self):
        bad = ROOT / 'skills' / 'zz-bad'
        bad.mkdir()
        try:
            (bad / 'SKILL.md').write_text('---\nname: zz-bad\ndescription: 例 <topic> を使う\n---\n', encoding='utf-8')
            self.assertFalse(doctor.check_skill_descriptions()['ok'])
        finally:
            (bad / 'SKILL.md').unlink()
            bad.rmdir()


if __name__ == '__main__':
    unittest.main()
