"""README の多言語版が、日本語版（正本）と同じ骨組みかを点検する（標準ライブラリだけ）。

日本語版 README.md を更新して他の言語を直し忘れたとき、ここで落ちて気づける。
見るのは骨組みだけ（言語切り替えの行・見出しの階層・コードブロックの命令・リンク先・表の行数・数字）。
文章の中身が合っているかは見ない。

    python -m unittest discover -s tests
"""
import re
import unittest
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SOURCE = 'README.md'
TRANSLATIONS = (
    'README.en.md', 'README.zh-CN.md', 'README.zh-TW.md', 'README.ko.md', 'README.es.md',
    'README.pt-BR.md', 'README.fr.md', 'README.de.md', 'README.vi.md', 'README.id.md', 'README.hi.md',
)
ALL = (SOURCE,) + TRANSLATIONS
# 日本語版だけに置くリンク先（いまは無い。翻訳版に載せないものができたらここへ足す）
SOURCE_ONLY_LINKS = ()


def read(name):
    return (ROOT / name).read_text(encoding='utf-8')


def lines_outside_fences(text):
    """コードブロックの外の行。言語切り替えの行と、翻訳版だけにある「正本はREADME.md」の注記は除く。"""
    inside = False
    for line in text.splitlines():
        if line.startswith('[日本語]') or (line.startswith('>') and '(README.md)' in line):
            continue
        if line.lstrip().startswith('```'):
            inside = not inside
            continue
        if not inside:
            yield line


def heading_levels(text):
    return [len(m.group(1)) for m in (re.match(r'(#+) ', l) for l in lines_outside_fences(text)) if m]


def code_blocks(text):
    """コードブロックごとの、コメント行・空行・<…>の置き場を除いた中身。"""
    blocks = []
    for m in re.finditer(r'```[^\n]*\n(.*?)```', text, re.S):
        rows = []
        for line in m.group(1).splitlines():
            if not line.strip() or line.lstrip().startswith('#'):
                continue
            rows.append(re.sub(r'<[^>\n]*>', '<>', line))
        blocks.append(rows)
    return blocks


def link_targets(text):
    """リンク先。「[名前](パス.md)」のような書き方の説明（実在しない例）は数えない。"""
    targets = re.findall(r'\]\(([^)]+)\)', '\n'.join(lines_outside_fences(text)))
    return Counter(t for t in targets if (ROOT / t).exists() or t.startswith('http'))


def table_rows(text):
    return sum(1 for l in lines_outside_fences(text) if l.startswith('|'))


def numbers(text):
    found = re.findall(r'\d+(?:[.,]\d+)+|(?<![\d.,])\d{3,}(?![\d])', ''.join(lines_outside_fences(text)))
    return Counter(n.replace(',', '') for n in found)


class ReadmeLanguages(unittest.TestCase):
    def test_files_exist(self):
        for name in ALL:
            with self.subTest(name=name):
                self.assertTrue((ROOT / name).is_file())

    def test_language_switch_is_same_in_every_file_and_lists_all(self):
        switch = None
        for name in ALL:
            with self.subTest(name=name):
                line = read(name).splitlines()[5]
                for other in ALL:
                    self.assertIn('(%s)' % other, line)
                if switch is None:
                    switch = line
                self.assertEqual(line, switch)


class TranslationsFollowSource(unittest.TestCase):
    def test_structure_matches_japanese_source(self):
        source = read(SOURCE)
        for name in TRANSLATIONS:
            text = read(name)
            with self.subTest(name=name, part='headings'):
                self.assertEqual(heading_levels(text), heading_levels(source))
            with self.subTest(name=name, part='code'):
                self.assertEqual(code_blocks(text), code_blocks(source))
            with self.subTest(name=name, part='tables'):
                self.assertEqual(table_rows(text), table_rows(source))
            with self.subTest(name=name, part='numbers'):
                self.assertEqual(numbers(text), numbers(source))
            with self.subTest(name=name, part='links'):
                expected = link_targets(source)
                for only in SOURCE_ONLY_LINKS:
                    expected.pop(only, None)
                self.assertEqual(link_targets(text), expected)

    def test_diagrams_exist_and_are_embedded_in_every_file(self):
        for image in ('cycle', 'nested', 'memory-folder', 'ledger'):
            path = 'docs/images/%s.svg' % image
            self.assertTrue((ROOT / path).is_file())
            for name in ALL:
                with self.subTest(name=name, image=image):
                    self.assertIn('](%s)' % path, read(name))

    def test_no_private_folder_or_scheduler_words(self):
        for name in TRANSLATIONS:
            text = read(name)
            with self.subTest(name=name):
                self.assertNotIn('private/', text)
                self.assertNotIn('launchd', text)
                self.assertNotIn('claude -p', text)


if __name__ == '__main__':
    unittest.main()
