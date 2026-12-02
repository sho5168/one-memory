"""スキルの zip 化（scripts/package_skill.py）の確認（標準ライブラリだけ）。"""
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'scripts'))

import package_skill  # noqa: E402


class Package(unittest.TestCase):
    def test_zip_has_top_folder_and_skill_md(self):
        with tempfile.TemporaryDirectory() as out:
            self.assertEqual(package_skill.main(['drive-capture', '--out', out]), 0)
            target = Path(out) / 'drive-capture.zip'
            with zipfile.ZipFile(str(target)) as archive:
                names = archive.namelist()
                self.assertIn('drive-capture/SKILL.md', names)
                self.assertTrue(all(n.startswith('drive-capture/') for n in names))
                self.assertIn('name: drive-capture', archive.read('drive-capture/SKILL.md').decode('utf-8'))

    def test_unknown_skill_fails(self):
        with tempfile.TemporaryDirectory() as out:
            self.assertEqual(package_skill.main(['no-such-skill', '--out', out]), 1)


if __name__ == '__main__':
    unittest.main()
