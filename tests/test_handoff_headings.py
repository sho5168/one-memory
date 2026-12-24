import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
HEADINGS = ('目的', '制約と好み', '進み具合', '決めたこと', '次の一歩', '欠かせない文脈')


class HandoffHeadingsTest(unittest.TestCase):
    def test_both_copies_have_headings(self):
        for relative in ('skills/memory-conventions/SKILL.md', 'skills/dreaming/references/memory-conventions.md'):
            text = (ROOT / relative).read_text(encoding='utf-8')
            self.assertIn('作業の引き継ぎ要約', text, relative)
            for heading in HEADINGS:
                self.assertIn('- ' + heading + '：', text, relative + ' ' + heading)


    def test_both_copies_point_to_naming_rules(self):
        for relative in ('skills/memory-conventions/SKILL.md', 'skills/dreaming/references/memory-conventions.md'):
            path = ROOT / relative
            text = path.read_text(encoding='utf-8')
            link = text.split('[置き場所・名前・作り方の決まり](')[1].split(')')[0]
            self.assertTrue((path.parent / link).is_file(), relative)
            self.assertNotIn('どれにも合わないときだけ新しいサブフォルダ', text, relative)


if __name__ == '__main__':
    unittest.main()
