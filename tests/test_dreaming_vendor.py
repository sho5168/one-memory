"""同梱した dreaming スキル・スクリプトが、memory-dreaming から写したまま変わっていないことを確かめる。

直すときは memory-dreaming で直し、tools/sync_dreaming.py で写す（ここで直接直さない）。
環境変数 MEMORY_DREAMING_DIR に memory-dreaming のチェックアウトを指すと、正本との一致も確かめる。
"""
import hashlib
import json
import os
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MANIFEST = ROOT / 'skills' / 'dreaming' / 'UPSTREAM.json'


class DreamingVendor(unittest.TestCase):
    def test_manifest_and_files(self):
        data = json.loads(MANIFEST.read_text(encoding='utf-8'))
        self.assertEqual(data['source'], 'sho5168/memory-dreaming')
        self.assertTrue(data['version'])
        files = data['files']
        self.assertIn('skills/dreaming/SKILL.md', files)
        self.assertTrue(any(f.startswith('scripts/') for f in files))
        for rel, digest in files.items():
            path = ROOT / rel
            self.assertTrue(path.is_file(), rel + ' が無い')
            actual = hashlib.sha256(path.read_bytes()).hexdigest()
            self.assertEqual(actual, digest, rel + ' が写したものと違う。memory-dreaming で直して tools/sync_dreaming.py で写す')

    def test_no_unlisted_skill_files(self):
        listed = set(json.loads(MANIFEST.read_text(encoding='utf-8'))['files'])
        for path in (ROOT / 'skills' / 'dreaming').rglob('*'):
            if path.is_file() and path.name != 'UPSTREAM.json' and '__pycache__' not in path.parts:
                self.assertIn(path.relative_to(ROOT).as_posix(), listed)

    @unittest.skipUnless(os.environ.get('MEMORY_DREAMING_DIR'), 'MEMORY_DREAMING_DIR 未設定')
    def test_matches_upstream(self):
        result = subprocess.run([sys.executable, str(ROOT / 'tools' / 'sync_dreaming.py'),
                                 '--from', os.environ['MEMORY_DREAMING_DIR'], '--check'],
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


if __name__ == '__main__':
    unittest.main()
