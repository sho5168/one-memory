"""このリポジトリが、personal-work-agent から書き出したままで、直接直されていないことを確かめる（標準ライブラリだけ）。

このリポジトリは、personal-work-agent の export/<名前>/ から tools/export_plugin.py で書き出した生成物です。
EXPORTED_FROM.json が、全ファイルの sha256 を持ちます。ここで直接直すと、このテストが落ちます。
直すのは personal-work-agent（https://github.com/sho5168/personal-work-agent）で、書き出し直します。
"""
import hashlib
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MANIFEST = ROOT / 'EXPORTED_FROM.json'
SKIP_DIRS = {'.git', '__pycache__'}
HINT = 'このリポジトリは personal-work-agent から書き出した生成物です。ここでは直さず、personal-work-agent で直して書き出し直してください（python tools/export_plugin.py <名前> --out <ここ>）'


def actual_files():
    found = {}
    for path in ROOT.rglob('*'):
        parts = path.relative_to(ROOT).parts
        if SKIP_DIRS & set(parts) or not (path.is_file() or path.is_symlink()):
            continue
        rel = '/'.join(parts)
        if rel != MANIFEST.name:
            found[rel] = path
    return found


class ExportedFromPwa(unittest.TestCase):
    def test_manifest_describes_the_source(self):
        data = json.loads(MANIFEST.read_text(encoding='utf-8'))
        self.assertEqual(data['source'], 'sho5168/personal-work-agent')
        self.assertTrue(data['version'])
        self.assertTrue(data['plugin'])
        plugin = json.loads((ROOT / '.claude-plugin' / 'plugin.json').read_text(encoding='utf-8'))
        self.assertEqual(data['version'], plugin['version'], HINT)

    def test_every_file_is_listed_with_the_same_hash(self):
        listed = json.loads(MANIFEST.read_text(encoding='utf-8'))['files']
        found = actual_files()
        for rel, path in sorted(found.items()):
            with self.subTest(path=rel):
                self.assertIn(rel, listed, rel + ' は書き出しの一覧に無い。' + HINT)
                self.assertFalse(path.is_symlink(), rel + ' がリンクになっている。' + HINT)
                digest = hashlib.sha256(path.read_bytes()).hexdigest()
                self.assertEqual(digest, listed[rel], rel + ' が書き出したものと違う。' + HINT)

    def test_every_listed_file_exists(self):
        listed = json.loads(MANIFEST.read_text(encoding='utf-8'))['files']
        for rel in sorted(listed):
            with self.subTest(path=rel):
                self.assertTrue((ROOT / rel).is_file(), rel + ' が無い。' + HINT)


if __name__ == '__main__':
    unittest.main()
