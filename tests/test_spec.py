"""SPEC.md（いまの仕様）が、コードとずれていないこと。作り直し: python -X utf8 tests/test_spec.py --write"""
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SPEC = ROOT / 'SPEC.md'
sys.path.insert(0, str(ROOT / 'scripts'))

import plugin_identity  # noqa: E402
import upkeep  # noqa: E402
import upkeep_rules  # noqa: E402


def blocks():
    plugin = plugin_identity.name()
    schedules = ['| 名前 | 日・時刻 | 依頼文 |', '|---|---|---|']
    for item in upkeep_rules.for_plugin(upkeep_rules.SCHEDULES, plugin):
        cloud = '（クラウドだけ）' if item.get('cloud_only') else ''
        schedules.append('| %s | %s%s | %s |' % (item['name'], item['time'], cloud, item['request']))
    files, folders, _diary = upkeep._starter_layout()
    vault = ['- 初回設定が作るファイル: ' + '・'.join('`%s`' % n for n in files),
             '- 初回設定が作るフォルダ: ' + '・'.join('`%s`' % n for n in folders),
             '- 新しく作るときの既定の名前: `%s`' % upkeep_rules.VAULT_FOLDER_NAME]
    return {'schedules': '\n'.join(schedules), 'vault': '\n'.join(vault)}


def render(text):
    for name, body in blocks().items():
        pattern = re.compile(r'(<!-- spec:%s[^\n]*-->\n).*?(<!-- /spec:%s -->)' % (name, name), re.S)
        text, count = pattern.subn(lambda m: m.group(1) + body + '\n' + m.group(2), text)
        if count != 1:
            raise AssertionError('SPEC.md に <!-- spec:%s --> の区切りが1つ必要' % name)
    return text


class SpecIsCurrent(unittest.TestCase):
    def test_generated_blocks_match_the_code(self):
        text = SPEC.read_text(encoding='utf-8')
        self.assertEqual(text, render(text), 'python -X utf8 tests/test_spec.py --write で作り直す')

    def test_feature_table_lists_exactly_the_skills(self):
        section = SPEC.read_text(encoding='utf-8').split('### 機能', 1)[1].split('\n### ', 1)[0]
        listed = set()
        for line in section.splitlines():
            if line.startswith('| '):
                listed.update(re.findall(r'`([^`]+)`', line))
        real = {p.parent.name for p in (ROOT / 'skills').glob('*/SKILL.md')}
        self.assertEqual(sorted(listed), sorted(real))

    def test_current_spec_stays_short_and_is_read_first(self):
        current = SPEC.read_text(encoding='utf-8').split('## いまの仕様', 1)[1].split('\n## ', 1)[0]
        self.assertLessEqual(len(current.splitlines()), 90, '細部は docs/architecture.md へ')
        self.assertIn('@SPEC.md', (ROOT / 'CLAUDE.md').read_text(encoding='utf-8'))
        self.assertIn('`SPEC.md`', (ROOT / 'AGENTS.md').read_text(encoding='utf-8'))


class DefaultLayoutDiagram(unittest.TestCase):
    def test_every_time_items_match_the_starter_layout(self):
        """naming.md の全体図の「毎回」が、初回設定が作るものと同じであること。"""
        text = (ROOT / 'skills/memory-conventions/references/naming.md').read_text(encoding='utf-8')
        tree = text.split('## 全体図', 1)[1].split('```')[1]
        shown = {line.split('── ', 1)[1].split()[0] for line in tree.splitlines() if '（毎回）' in line}
        files, folders, _diary = upkeep._starter_layout()
        self.assertEqual(shown, set(files) | {name.rstrip('/').split('/')[-1] + '/' for name in folders})


class OldDecisionCheck(unittest.TestCase):
    def test_dreaming_asks_about_one_old_decision_at_most(self):
        text = (Path(__file__).resolve().parent.parent / 'skills' / 'dreaming' / 'SKILL.md').read_text(encoding='utf-8')
        for word in ('今回移す行だけを見て', '当面', '1件だけ書く', '未解決が残っている間は書かない', '元の行は直さない・消さない', '決定ログに新しい行でも足す'):
            with self.subTest(word=word):
                self.assertIn(word, text)


if __name__ == '__main__':
    if '--write' in sys.argv:
        SPEC.write_bytes(render(SPEC.read_text(encoding='utf-8')).encode('utf-8'))
        print('書きました: SPEC.md')
    else:
        unittest.main()
