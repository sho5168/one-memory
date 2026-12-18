"""要約カード（md 以外の原本の横の「<原本名>.md」）の点検・種類の推定・地図の確認（標準ライブラリだけ・一時フォルダだけ）。"""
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
sys.path.insert(0, str(ROOT / 'scripts'))

import memory_compile  # noqa: E402
import vault_check  # noqa: E402
import vault_frontmatter  # noqa: E402

TODAY = date(2026, 11, 28)
CARD = '---\ntype: source\nfile: %s\nkind: pdf\nrelated:\n  about: work/acme.md\n---\n# 見積書の要約\n- 何か: 見積書\n- 要点: 更新の見積もり\n- 使い方: 金額は原本を開いて確かめる\n'


_LEGACY_INDEX = mock.patch.dict(os.environ, {'WORK_AGENT_INDEX_DB': '0'})   # この試験は、従来の index.json・cache.json の作り方（SQLite を使わないとき）を確かめる


def setUpModule():
    _LEGACY_INDEX.start()


def tearDownModule():
    _LEGACY_INDEX.stop()


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode('utf-8'))


def blob(path, size=10):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b'x' * size)


def set_time(path, seconds):
    os.utime(str(path), (seconds, seconds))


class Base(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.vault = Path(self.folder.name) / 'vault'
        self.vault.mkdir()
        write(self.vault / 'settings.md', '# 設定\n')
        write(self.vault / 'index.md', '# 目次\n')

    def check(self):
        return vault_check.build(self.vault, TODAY)


class Inference(Base):
    def test_source_inferred_when_original_exists(self):
        blob(self.vault / 'work' / 'q.pdf')
        write(self.vault / 'work' / 'q.pdf.md', '# 見積\n- 何か: 見積書\n')
        path = self.vault / 'work' / 'q.pdf.md'
        info = vault_frontmatter.read_meta(path.read_text(encoding='utf-8'), 'work/q.pdf.md', None, path)
        self.assertEqual((info['type'], info['inferred']), ('source', True))

    def test_not_source_without_original_or_known_extension(self):
        write(self.vault / 'work' / 'q.pdf.md', '# 見積\n')
        write(self.vault / 'work' / 'n.txt.md', '# メモ\n')
        blob(self.vault / 'work' / 'n.txt')
        for name in ('q.pdf.md', 'n.txt.md'):
            path = self.vault / 'work' / name
            info = vault_frontmatter.read_meta(path.read_text(encoding='utf-8'), 'work/' + name, None, path)
            self.assertEqual(info['type'], 'project', name)

    def test_extension_constant(self):
        for ext in ('pdf', 'xlsx', 'heic', 'mov', 'gdoc', 'gsheet', 'gslides'):
            self.assertIn(ext, vault_frontmatter.ORIGINAL_EXTENSIONS)
        self.assertNotIn('txt', vault_frontmatter.ORIGINAL_EXTENSIONS)
        self.assertNotIn('json', vault_frontmatter.ORIGINAL_EXTENSIONS)

    def test_file_and_kind_read(self):
        info = vault_frontmatter.read_meta(CARD % 'q.pdf', 'work/q.pdf.md')
        self.assertEqual((info['file'], info['kind'], info['type']), ('q.pdf', 'pdf', 'source'))


class Lists(Base):
    def test_missing_and_cards_present(self):
        blob(self.vault / 'work' / 'a.pdf', 5)
        blob(self.vault / 'work' / 'b.GSHEET', 3)
        blob(self.vault / 'work' / 'c.pdf')
        write(self.vault / 'work' / 'c.pdf.md', CARD % 'c.pdf')
        blob(self.vault / 'work' / 'plain.txt')
        report = self.check()
        self.assertEqual([m['path'] for m in report['cards_missing']], ['work/a.pdf', 'work/b.GSHEET'])
        self.assertEqual(report['cards_missing'][0]['size'], 5)
        self.assertEqual(report['summary']['cards_missing'], 2)
        self.assertEqual(report['cards_orphan'], [])

    def test_private_folder_included_and_excluded_areas_skipped(self):
        blob(self.vault / 'private' / 'x.pdf')
        for rel in ('archive/2026-01-01/old.pdf', 'diary/a.pdf', 'ledger/b.pdf', '.agent/c.pdf', 'work/.hidden/d.pdf', 'work/archive/e.pdf', 'top.pdf'):
            blob(self.vault / rel)
        self.assertEqual([m['path'] for m in self.check()['cards_missing']], ['private/x.pdf'])

    def test_too_large_default_and_settings(self):
        blob(self.vault / 'work' / 'big.pdf', 3 * 1024 * 1024)
        report = self.check()
        self.assertEqual(report['cards_too_large'], [])
        self.assertEqual(len(report['cards_missing']), 1)
        write(self.vault / 'settings.md', '# 設定\n\n## 数値の既定の上書き\n\n- 要約カードを作る原本の上限（MB）：2\n')
        report = self.check()
        self.assertEqual([m['path'] for m in report['cards_too_large']], ['work/big.pdf'])
        self.assertEqual(report['cards_missing'], [])
        self.assertEqual(report['summary']['cards_too_large'], 1)

    def test_template_example_line_keeps_default(self):
        text = (ROOT / 'templates' / 'settings.md').read_text(encoding='utf-8')
        write(self.vault / 'settings.md', text)
        blob(self.vault / 'work' / 'mid.pdf', 3 * 1024 * 1024)
        self.assertEqual(len(self.check()['cards_missing']), 1)

    def test_stale(self):
        blob(self.vault / 'work' / 'a.pdf')
        write(self.vault / 'work' / 'a.pdf.md', CARD % 'a.pdf')
        blob(self.vault / 'work' / 'b.pdf')
        write(self.vault / 'work' / 'b.pdf.md', CARD % 'b.pdf')
        set_time(self.vault / 'work' / 'a.pdf', 2000000000)
        set_time(self.vault / 'work' / 'a.pdf.md', 1900000000)
        set_time(self.vault / 'work' / 'b.pdf', 1900000000)
        set_time(self.vault / 'work' / 'b.pdf.md', 2000000000)
        report = self.check()
        self.assertEqual(report['cards_stale'], [{'path': 'work/a.pdf.md', 'original': 'work/a.pdf'}])
        self.assertEqual(report['cards_missing'], [])

    def test_orphan_and_http_file(self):
        write(self.vault / 'work' / 'gone.pdf.md', CARD % 'gone.pdf')
        write(self.vault / 'work' / 'named.xlsx.md', '# 名前だけのカード\n')
        write(self.vault / 'work' / 'doc.gdoc.md', CARD % 'https://docs.example.com/d/abc')
        write(self.vault / 'work' / 'note.md', '# ふつうのメモ\n')
        report = self.check()
        self.assertEqual(sorted(o['path'] for o in report['cards_orphan']), ['work/gone.pdf.md', 'work/named.xlsx.md'])
        self.assertEqual(report['summary']['cards_orphan'], 2)

    def test_banned_and_optout_skipped(self):
        write(self.vault / 'settings.md', '# 設定\n\n## 機密の扱い（confidentiality）\n\n- 禁止語：極秘\n- 記録しない作業フォルダ：家計\n- 記録しない語：転職\n')
        for rel in ('work/極秘-見積.pdf', 'work/家計/a.pdf', 'work/転職-面談.pdf', 'work/ok.pdf'):
            blob(self.vault / rel)
        self.assertEqual([m['path'] for m in self.check()['cards_missing']], ['work/ok.pdf'])

    def test_list_cap_keeps_full_count(self):
        for number in range(vault_check.CARDS_LIMIT + 5):
            blob(self.vault / 'work' / ('f%03d.pdf' % number))
        report = self.check()
        self.assertEqual(len(report['cards_missing']), vault_check.CARDS_LIMIT)
        self.assertEqual(report['summary']['cards_missing'], vault_check.CARDS_LIMIT + 5)


class Graph(Base):
    def test_card_in_graph_and_map(self):
        blob(self.vault / 'work' / 'q.pdf')
        write(self.vault / 'work' / 'q.pdf.md', CARD % 'q.pdf')
        write(self.vault / 'work' / 'acme.md', '# 案件\n\n- 更新の準備を進めている案件です\n')
        result = memory_compile.compile_vault(self.vault, TODAY)
        self.assertTrue(result['ok'], result)
        build = self.vault / '.agent' / 'build'
        graph = json.loads((build / 'graph.json').read_text(encoding='utf-8'))
        card = [e for e in graph['entities'] if e['path'] == 'work/q.pdf.md'][0]
        self.assertEqual((card['type'], card['file'], card['kind']), ('source', 'q.pdf', 'pdf'))
        self.assertIn(('work/q.pdf.md', 'about', 'work/acme.md'), [(e['src'], e['rel'], e['dst']) for e in graph['edges']])
        text = (build / 'map.md').read_text(encoding='utf-8')
        section = text.split('## 資料（source）')[1].split('\n## ')[0]
        self.assertIn('work/q.pdf.md', section)
        self.assertIn('pdf', section)
        index = json.loads((build / 'index.json').read_text(encoding='utf-8'))
        self.assertEqual(index['meta']['work/q.pdf.md']['kind'], 'pdf')
        self.assertFalse(any(path.endswith('q.pdf') for path in index.get('files', {})))


if __name__ == '__main__':
    unittest.main()
