"""前の版の要約カード（種類 source の md）が、残っていても地図に載ることの確認（標準ライブラリだけ・一時フォルダだけ）。"""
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


class Base(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.vault = Path(self.folder.name) / 'vault'
        self.vault.mkdir()
        write(self.vault / 'settings.md', '# 設定\n')
        write(self.vault / 'index.md', '# 目次\n')

class Graph(Base):
    def test_card_in_graph_and_map(self):
        (self.vault / 'work').mkdir()
        (self.vault / 'work' / 'q.pdf').write_bytes(b'x')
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
