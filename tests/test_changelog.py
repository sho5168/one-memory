"""変更履歴（CHANGELOG.md）の点検: 今の版の見出しがあること、どの版にも「既存ユーザーへの影響」の行があること（標準ライブラリだけ）。"""
import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HEADING = re.compile(r'^## (\d+\.\d+\.\d+)\s*$')
IMPACT = re.compile(r'^- 既存ユーザーへの影響:\s*(.*?)\s*$')
ALLOWED = re.compile(r'^(なし|自動で移行|操作が必要（.+）)')   # 「自動で移行」のあとは補足を続けてよい


def sections():
    found, current = {}, None
    for line in (ROOT / 'CHANGELOG.md').read_text(encoding='utf-8').splitlines():
        match = HEADING.match(line)
        if match:
            current = match.group(1)
            found[current] = []
        elif current is not None:
            found[current].append(line)
    return found


class Changelog(unittest.TestCase):
    def test_current_version_has_a_heading(self):
        version = json.loads((ROOT / '.claude-plugin' / 'plugin.json').read_text(encoding='utf-8'))['version']
        self.assertIn(version, sections())

    def test_newest_version_is_first_and_current(self):
        version = json.loads((ROOT / '.claude-plugin' / 'plugin.json').read_text(encoding='utf-8'))['version']
        self.assertEqual(next(iter(sections())), version)

    def test_every_version_states_the_impact_on_existing_users(self):
        found = sections()
        self.assertTrue(found)
        for version, lines in found.items():
            with self.subTest(version=version):
                impacts = [IMPACT.match(l) for l in lines if IMPACT.match(l)]
                self.assertEqual(len(impacts), 1, '%s に「- 既存ユーザーへの影響:」の行が1つだけ要ります' % version)
                self.assertRegex(impacts[0].group(1), ALLOWED, '%s: なし / 自動で移行 / 操作が必要（…） のどれかで書いてください' % version)

    def test_impact_check_rejects_bad_values(self):
        self.assertIsNone(ALLOWED.match('たぶん大丈夫'))
        self.assertIsNone(ALLOWED.match('操作が必要'))
        self.assertTrue(ALLOWED.match('操作が必要（設定を1行直す）'))


if __name__ == '__main__':
    unittest.main()
