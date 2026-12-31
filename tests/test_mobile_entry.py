"""スマホ・claude.ai の入口: 目次の入口の2節、旧い boot.md の扱い、入口スキル、doctor の検査。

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
import migrate  # noqa: E402
import setup  # noqa: E402
import vault_entry  # noqa: E402
import vault_names  # noqa: E402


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

    def index(self):
        return (self.vault / 'index.md').read_text(encoding='utf-8')

    def test_setup_puts_entry_in_index_and_prints_preference_line(self):
        out = self.run_setup()
        self.assertFalse((self.vault / '.agent' / 'boot.md').exists())
        for heading in vault_entry.HEADINGS:
            self.assertEqual(self.index().count(heading), 1)
        self.assertIn(vault_entry.preference_line('agent-memory'), out)
        self.assertFalse(vault_entry.needed(self.vault))

    def old_vault(self, boot_text):
        """前の版の記憶フォルダ: 目次に入口の2節が無く、.agent/boot.md がある。"""
        self.run_setup()
        (self.vault / 'index.md').write_text('# 目次\n\n説明の行\n\n## 直下\n| パス | 何 |\n|---|---|\n| decisions.md | 決定 |\n', encoding='utf-8')
        boot = self.vault / '.agent' / 'boot.md'
        boot.parent.mkdir(exist_ok=True)
        boot.write_text(boot_text, encoding='utf-8')
        return boot

    def test_migration_adds_sections_and_retires_generated_boot(self):
        boot = self.old_vault('<!-- 自動で作られるファイルです（生成: 2026-01-01 03:00） -->\n古い規則\n')
        applied = migrate.run(self.vault)['applied']
        self.assertIn('0007-entry-in-index', applied)
        index = self.index()
        self.assertLess(index.index('説明の行'), index.index(vault_entry.READ_HEADING))
        self.assertLess(index.index(vault_entry.WRITE_HEADING), index.index('## 直下'))
        self.assertIn('| decisions.md | 決定 |', index)
        text = boot.read_text(encoding='utf-8')
        self.assertNotIn('古い規則', text)
        self.assertIn(vault_entry.preference_line('agent-memory'), text)
        backups = list((self.vault / '.agent' / 'backups').rglob('boot.md'))
        self.assertIn('古い規則', backups[0].read_text(encoding='utf-8'))
        self.assertFalse(vault_entry.needed(self.vault))
        vault_entry.apply(self.vault)
        self.assertEqual(self.index(), index)

    def test_handwritten_boot_is_left_alone(self):
        boot = self.old_vault('手書きの boot\n規則\n')
        migrate.run(self.vault)
        self.assertEqual(boot.read_text(encoding='utf-8'), '手書きの boot\n規則\n')
        self.assertIn(vault_entry.WRITE_HEADING, self.index())

    def test_sections_use_real_names_and_do_not_count_toward_the_index_limit(self):
        names = dict(vault_names.parse(''), decisions='kettei.md')
        self.assertIn('kettei.md', vault_entry.template_sections(names))
        body = '# 目次\n\n## 直下\n行\n'
        added = vault_entry.add_sections(body, names)
        self.assertEqual(vault_entry.without_sections(added), body)

    def test_doctor_reports_missing_entry(self):
        boot = self.old_vault('<!-- 自動で作られるファイルです -->\n')
        os.environ['WORK_AGENT_VAULT'] = str(self.vault)
        self.assertFalse(doctor.check_entry()['ok'])
        migrate.run(self.vault)
        self.assertTrue(doctor.check_entry()['ok'])
        self.assertTrue(boot.is_file())

    def test_entry_skill_description_has_no_angle_brackets(self):
        self.assertTrue(doctor.check_skill_descriptions()['ok'])
        skill = (ROOT / 'skills' / 'memory-conventions' / 'SKILL.md').read_text(encoding='utf-8')
        self.assertIn('name: memory-conventions', skill)
        self.assertIn('index.md', skill)
        self.assertNotIn('boot.md', skill)
        self.assertIn('覚えて', skill.split('description:')[1].split('\n')[0])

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
