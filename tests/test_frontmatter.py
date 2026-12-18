"""テーマ別ファイルの冒頭の枠（種類と関係。vault_frontmatter.py）と、索引・点検での扱いの確認（標準ライブラリだけ）。"""
import json
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SAMPLE = ROOT / 'examples' / 'sample-vault'
sys.path.insert(0, str(ROOT / 'scripts'))

import memory_compile  # noqa: E402
import memory_recall  # noqa: E402
import vault_check  # noqa: E402
import vault_frontmatter as fm  # noqa: E402

TODAY = date(2026, 11, 28)
PROJECT = """---
type: project
status: active
aliases: [ワンメモリ, "one-memory"]
related:
  part_of: work/parent.md
  involves:
    - profile/people/tanaka.md
    - ../outside.md
  see_also: [research/paper.md, research/other.md]
---
# 案件

- 見積は先に範囲を決めてから出す方針にした
- 請求書は月末にまとめて送る運用にしている
"""


_LEGACY_INDEX = mock.patch.dict(os.environ, {'WORK_AGENT_INDEX_DB': '0'})   # この試験は、従来の index.json・cache.json の作り方（SQLite を使わないとき）を確かめる


def setUpModule():
    _LEGACY_INDEX.start()


def tearDownModule():
    _LEGACY_INDEX.stop()


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode('utf-8'))


class Parse(unittest.TestCase):
    def test_valid_block(self):
        meta = fm.read_meta(PROJECT, 'work/x.md')
        self.assertEqual(meta['type'], 'project')
        self.assertFalse(meta['inferred'])
        self.assertTrue(meta['present'])
        self.assertEqual(meta['status'], 'active')
        self.assertEqual(meta['aliases'], ['ワンメモリ', 'one-memory'])
        self.assertEqual(meta['related'], {'part_of': ['work/parent.md'], 'involves': ['profile/people/tanaka.md'],
                                           'see_also': ['research/paper.md', 'research/other.md']})   # 「..」の行き先は捨てる

    def test_split_removes_block_from_body(self):
        block, body = fm.split_front_matter(PROJECT)
        self.assertEqual(block[0], 'type: project')
        self.assertTrue(body.startswith('# 案件'))
        self.assertEqual(fm.split_front_matter('# 見出し\n---\nx\n---\n'), (None, '# 見出し\n---\nx\n---\n'))
        self.assertIsNone(fm.split_front_matter('---\ntype: x\n本文に閉じが無い\n')[0])

    def test_inferred_type_from_folder(self):
        for rel, expected in (('profile/a.md', 'person'), ('work/a.md', 'project'), ('projects/a.md', 'project'),
                              ('research/a.md', 'topic'), ('private/a.md', 'private'), ('misc/a.md', 'topic')):
            meta = fm.read_meta('- 行の内容がここにある\n', rel)
            self.assertEqual((meta['type'], meta['inferred'], meta['present']), (expected, True, False), rel)

    def test_malformed_never_raises(self):
        for text in ('', None, '---\n', '---\n---\n', '---\n: : :\n  - \n[[[\n---\nx', '---\nrelated:\n  a:\n    - \n  b: [x\n---\n',
                     '---\n\x00\x01\n---\n', '\ufeff---\ntype: person\n---\n', '---\ntype: [a, b\naliases: ]\n---\n', '\n'.join(['---'] * 500)):
            meta = fm.read_meta(text, 'work/a.md')
            self.assertIn('type', meta)
            fm.parse_block((text or '').split('\n'))
        self.assertEqual(fm.read_meta('\ufeff---\ntype: person\n---\n', 'work/a.md')['type'], 'person')

    def test_types_section(self):
        text = '## 記憶の種類（types）\n\n- recipe: レシピ\n- （例）skip: これは使わない\n- 手順書: 作業手順\n\n## 次\n\n- other: x\n'
        self.assertEqual(fm.parse_types(text), {'recipe': 'レシピ', '手順書': '作業手順'})


class Compile(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.vault = Path(self.folder.name) / 'vault'
        shutil.copytree(str(SAMPLE), str(self.vault))

    def build(self):
        self.assertTrue(memory_compile.compile_vault(self.vault, TODAY)['ok'])
        return json.loads((self.vault / '.agent' / 'build' / 'index.json').read_text(encoding='utf-8'))

    def test_front_matter_lines_are_not_atoms_or_digest(self):
        write(self.vault / 'work' / 'proj.md', PROJECT)
        index = self.build()
        texts = [a['text'] for a in index['atoms'] if a['file'] == 'work/proj.md']
        self.assertEqual(len(texts), 2, texts)
        self.assertFalse(any('tanaka' in t or 'see_also' in t for t in texts))
        digest = (self.vault / '.agent' / 'build' / 'digest.md').read_text(encoding='utf-8')
        self.assertIn('work/proj.md: 案件', digest)
        self.assertNotIn('tanaka', digest)

    def test_meta_in_index_and_inferred(self):
        write(self.vault / 'work' / 'proj.md', PROJECT)
        index = self.build()
        self.assertEqual(index['version'], memory_compile.VERSION)
        info = index['meta']['work/proj.md']
        self.assertEqual((info['type'], info['inferred'], info['status']), ('project', False, 'active'))
        self.assertEqual(info['related']['part_of'], ['work/parent.md'])
        self.assertNotIn('unknown_type', info)
        inferred = index['meta']['profile/preferences.md']
        self.assertEqual((inferred['type'], inferred['inferred']), ('person', True))
        self.assertNotIn('decisions.md', index['meta'])
        self.assertEqual(index['files']['work/proj.md'][0], (self.vault / 'work' / 'proj.md').stat().st_mtime_ns)   # files の形は変えない

    def test_alias_makes_recall_hit_and_text_unchanged(self):
        write(self.vault / 'work' / 'proj.md', PROJECT)
        write(self.vault / 'work' / 'plain.md', '# 別\n\n- 見積は先に範囲を決めてから出す方針にした\n- 請求書は月末にまとめて送る運用にしている\n')
        self.build()
        found = memory_recall.recall(self.vault, 'ワンメモリ について見積はどうだった')
        self.assertTrue(found)
        self.assertEqual(found[0]['file'], 'work/proj.md')
        self.assertNotIn('ワンメモリ', json.dumps([a['text'] for a in self.build()['atoms']], ensure_ascii=False))

    def test_old_version_index_is_rebuilt_and_cache_survives(self):
        index_path = self.vault / '.agent' / 'build' / 'index.json'
        self.build()
        data = json.loads(index_path.read_text(encoding='utf-8'))
        data['version'] = 2
        data.pop('meta')
        index_path.write_text(json.dumps(data), encoding='utf-8')
        self.assertEqual(memory_recall.load_index(self.vault), None)
        self.assertTrue(memory_compile.compile_vault(self.vault, TODAY)['index_written'])
        self.assertIsNotNone(memory_recall.load_index(self.vault))
        self.assertTrue(memory_compile.compile_vault(self.vault, TODAY)['ok'])   # キャッシュありの再実行
        self.assertEqual(json.loads(index_path.read_text(encoding='utf-8'))['meta']['work/learnings.md']['type'], 'project')

    def test_old_cache_is_ignored(self):
        self.build()
        cache_path = self.vault / '.agent' / 'build' / 'cache.json'
        cache = json.loads(cache_path.read_text(encoding='utf-8'))
        cache['version'] = 2
        cache_path.write_text(json.dumps(cache), encoding='utf-8')
        self.assertIn('meta', self.build())

    def test_settings_type_is_accepted_and_unknown_is_flagged(self):
        write(self.vault / 'research' / 'soup.md', '---\ntype: gizmo\n---\n# スープ\n\n- 玉ねぎを先にじっくり炒めるのがコツ\n')
        write(self.vault / 'research' / 'odd.md', '---\ntype: gadget\n---\n# 変\n\n- 知らない種類の行がここにあります\n')
        index = self.build()
        self.assertTrue(index['meta']['research/soup.md'].get('unknown_type'))
        self.assertTrue(index['meta']['research/odd.md'].get('unknown_type'))
        settings = self.vault / 'settings.md'
        settings.write_text(settings.read_text(encoding='utf-8') + '\n## 記憶の種類（types）\n\n- gizmo: 道具\n', encoding='utf-8')
        index = self.build()
        self.assertNotIn('unknown_type', index['meta']['research/soup.md'])
        self.assertTrue(index['meta']['research/odd.md'].get('unknown_type'))

    def test_banned_word_values_are_not_recorded(self):
        write(self.vault / 'work' / 'proj.md', PROJECT.replace('ワンメモリ', '秘密案件'))
        settings = self.vault / 'settings.md'
        settings.write_text(settings.read_text(encoding='utf-8') + '\n## 機密の扱い（confidentiality）\n\n- 禁止語：秘密案件\n', encoding='utf-8')
        index = self.build()
        self.assertEqual(index['meta']['work/proj.md']['aliases'], ['one-memory'])
        self.assertNotIn('秘密案件', json.dumps(index, ensure_ascii=False))

    def test_garbage_front_matter_does_not_stop_compile(self):
        write(self.vault / 'work' / 'junk.md', '---\n}{ : [\n\x00\n  - - -\nrelated: [\n---\n- 壊れた枠のあとの行も普通に集める\n')
        index = self.build()
        self.assertTrue(any(a['file'] == 'work/junk.md' and '壊れた枠のあとの行' in a['text'] for a in index['atoms']))
        self.assertFalse(any(a['file'] == 'work/junk.md' and '[' in a['text'] for a in index['atoms']))


class Check(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.vault = Path(self.folder.name) / 'vault'
        shutil.copytree(str(SAMPLE), str(self.vault))

    def test_missing_and_unknown_type(self):
        write(self.vault / 'work' / 'proj.md', PROJECT)
        write(self.vault / 'work' / 'odd.md', '---\ntype: gadget\n---\n- 行\n')
        before = sorted((str(p), p.stat().st_mtime_ns) for p in self.vault.rglob('*'))
        report = vault_check.build(self.vault, TODAY)
        self.assertEqual(before, sorted((str(p), p.stat().st_mtime_ns) for p in self.vault.rglob('*')))
        missing = report['frontmatter_missing']
        self.assertIn('profile/preferences.md', missing)
        self.assertNotIn('work/proj.md', missing)
        self.assertNotIn('work/odd.md', missing)
        self.assertFalse(any(m.endswith('README.md') or m.startswith(('diary/', 'archive/')) for m in missing), missing)
        self.assertEqual(report['frontmatter_unknown_type'], [{'path': 'work/odd.md', 'type': 'gadget'}])
        self.assertEqual(report['summary']['frontmatter_missing'], len(missing))
        self.assertEqual(report['summary']['frontmatter_unknown_type'], 1)

    def test_list_is_capped(self):
        for number in range(vault_check.FRONTMATTER_LIMIT + 20):
            write(self.vault / 'work' / ('n%03d.md' % number), '- 行の内容がここにあります\n')
        report = vault_check.build(self.vault, TODAY)
        self.assertEqual(len(report['frontmatter_missing']), vault_check.FRONTMATTER_LIMIT)
        self.assertGreater(report['summary']['frontmatter_missing'], vault_check.FRONTMATTER_LIMIT)


if __name__ == '__main__':
    unittest.main()
