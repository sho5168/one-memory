"""台帳の合流の黄金データ（remote-mcp/test/fixtures/fold）の確認。

Python の ledger_fold と、Cloudflare Worker の TypeScript 版（remote-mcp/src/fold.ts）が同じ結果になることを、
同じ before/after で確かめる（TypeScript 側は remote-mcp の vitest）。決定ログ・日記・台帳だけを比べる（.agent は除く）。
"""
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'scripts'))

import ledger_fold  # noqa: E402
import vault_names  # noqa: E402
import vault_tools  # noqa: E402

FIXTURES = ROOT / 'remote-mcp' / 'test' / 'fixtures' / 'fold'


def tree(folder):
    result = {}
    for path in sorted(Path(folder).rglob('*')):
        rel = path.relative_to(folder)
        if path.is_file() and '.agent' not in rel.parts:
            result[rel.as_posix()] = path.read_bytes().decode('utf-8').replace('\r\n', '\n')
    return result


class FoldFixtures(unittest.TestCase):
    def test_fixtures_exist(self):
        names = sorted(p.name for p in FIXTURES.iterdir() if p.is_dir())
        for case in ('new_decision', 'new_log_existing_diary', 'log_missing_diary', 'already_folded', 'superseded'):
            self.assertIn(case, names)

    def test_python_fold_matches_after(self):
        for case in sorted(p for p in FIXTURES.iterdir() if p.is_dir()):
            with self.subTest(case=case.name), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp) / 'vault'
                shutil.copytree(str(case / 'before'), str(root))
                names = vault_names.load(root)
                with vault_tools.locked(root):
                    todo = ledger_fold.plan(root, names)
                    if todo['decisions'] or todo['logs']:
                        ledger_fold.apply_plan(root, names, todo)
                self.assertEqual(tree(root), tree(case / 'after'))


if __name__ == '__main__':
    unittest.main()
