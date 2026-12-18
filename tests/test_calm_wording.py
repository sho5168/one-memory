"""モデルに見える文（rules/AGENTS.md と skills/*/SKILL.md）の、強い言い方を増やさない点検。

理由: 「絶対」「必ず」「決して」や太字 **…** の強調は、いまのモデルでは規則を当てすぎる（例外の場面まで守ろうとする）。
規則は平らな文で書き、理由を添える。理由が付くと、その規則が当てはまらない場面もモデルに伝わる。
どうしても外せない規則は、文ではなくコード（フック・スクリプト）で守り、文には1文だけ残す。

数えるもの:
- 「絶対」「決して」「必ず」「かならず」（「絶対パス」は強調ではないので数えない）
- 太字 **…** の組。ただし、リストの項目名・手順名（`- **名前**：`・`1. **名前**：`）と、見出し代わりの1行だけの太字は数えない

許す数は、いまの文が満たしている値（0）。増やすときは、強調でなく理由で書き直す。
"""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

LABEL = re.compile(r'^(\s*(?:\d+\.|-)\s+)\*\*[^*]+\*\*[：:（(]')
HEADING_LIKE = re.compile(r'^\*\*[^*]+\*\*$')
EMPHATIC = re.compile(r'絶対(?!パス)|決して|必ず|かならず')

ALLOW_EMPHATIC = {}   # ファイルの相対パス -> 許す数（既定 0）
ALLOW_BOLD = {}       # 同上


def targets():
    return [ROOT / 'rules' / 'AGENTS.md'] + sorted((ROOT / 'skills').glob('*/SKILL.md'))


def count_bold(text):
    n = 0
    fence = False
    for line in text.split('\n'):
        if line.startswith('```'):
            fence = not fence
            continue
        if fence or HEADING_LIKE.match(line):
            continue
        line = LABEL.sub(r'\1', line, count=1)
        n += line.count('**') // 2
    return n


class CalmWording(unittest.TestCase):
    def test_no_emphatic_words(self):
        for path in targets():
            rel = path.relative_to(ROOT).as_posix()
            text = path.read_text(encoding='utf-8')
            found = EMPHATIC.findall(text)
            self.assertLessEqual(len(found), ALLOW_EMPHATIC.get(rel, 0),
                                 '%s: 強い言い方 %s。平らな文＋理由に書き直す' % (rel, found))

    def test_no_bold_emphasis(self):
        for path in targets():
            rel = path.relative_to(ROOT).as_posix()
            n = count_bold(path.read_text(encoding='utf-8'))
            self.assertLessEqual(n, ALLOW_BOLD.get(rel, 0),
                                 '%s: 強調の太字が %d 組。太字をやめて理由を書く' % (rel, n))


if __name__ == '__main__':
    unittest.main()
