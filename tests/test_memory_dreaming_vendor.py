"""同梱した memory-dreaming（Claude Code のメモリ整理）が、写したまま変わっていないことを確かめる。

直すときは memory-dreaming で直し、tools/sync_memory_dreaming.py で写す（ここで直接直さない）。
環境変数 MEMORY_DREAMING_DIR に memory-dreaming のチェックアウトを指すと、正本との一致も確かめる。
テストは仮の HOME で動かし、実際の ~/.claude には触れない。
"""
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MANIFEST = ROOT / 'tools' / 'MEMORY_DREAMING_UPSTREAM.json'
HOOK_SCRIPT = ROOT / 'scripts' / 'memory_hook.py'


def manifest():
    return json.loads(MANIFEST.read_text(encoding='utf-8'))


class MemoryDreamingVendor(unittest.TestCase):
    def test_manifest_and_files(self):
        data = manifest()
        self.assertEqual(data['source'], 'sho5168/memory-dreaming')
        self.assertTrue(data['version'])
        files = data['files']
        self.assertIn('skills/dream/SKILL.md', files)
        self.assertIn('scripts/memory_hook.py', files)
        for rel, digest in files.items():
            path = ROOT / rel
            self.assertTrue(path.is_file(), rel + ' が無い')
            actual = hashlib.sha256(path.read_bytes()).hexdigest()
            self.assertEqual(actual, digest, rel + ' が写したものと違う。memory-dreaming で直して tools/sync_memory_dreaming.py で写す')

    def test_only_scripts_and_dream_skill_are_vendored(self):
        for rel in manifest()['files']:
            self.assertTrue(rel.startswith('scripts/') or rel.startswith('skills/dream/'), rel)

    def test_no_unlisted_files_in_dream_skill(self):
        listed = set(manifest()['files'])
        for path in (ROOT / 'skills' / 'dream').rglob('*'):
            if path.is_file() and '__pycache__' not in path.parts:
                self.assertIn(path.relative_to(ROOT).as_posix(), listed)

    def test_own_files_are_not_vendored(self):
        listed = set(manifest()['files'])
        for rel in ('scripts/memory_boot.py', 'scripts/memory_hooks.py', 'scripts/memory_recall.py', 'scripts/vault_check.py',
                    'skills/dreaming/SKILL.md', 'skills/memory-core/SKILL.md'):
            self.assertNotIn(rel, listed)
            self.assertTrue((ROOT / rel).is_file(), rel)

    def test_hooks_are_registered_in_claude_code_hooks(self):
        data = json.loads((ROOT / 'hooks' / 'hooks.json').read_text(encoding='utf-8'))
        start = [h['command'] for g in data['hooks']['SessionStart'] for h in g['hooks']]
        end = [h['command'] for g in data['hooks']['SessionEnd'] for h in g['hooks']]
        # 0.19.0 から、フックの入口は hook.py（1イベント1コマンド）。memory_hook は hook.py が同じプロセスの中で動かす
        self.assertTrue(any('hook.py" session-start' in c for c in start))
        self.assertTrue(any('hook.py" session-end' in c for c in end))
        for command in start + end:
            self.assertTrue(command.rstrip().endswith('|| true'))

    def test_vendored_hook_runs_and_exits_zero_in_a_fake_home(self):
        with tempfile.TemporaryDirectory() as tmp:
            env = dict(os.environ, HOME=tmp, USERPROFILE=tmp)
            env.pop('CLAUDE_CONFIG_DIR', None)
            for command in ('session-start', 'session-end'):
                p = subprocess.run([sys.executable, '-X', 'utf8', str(HOOK_SCRIPT), command],
                                   input=json.dumps({'cwd': '/nowhere', 'session_id': 'smoke'}).encode('utf-8'),
                                   stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env, cwd=tmp)
                self.assertEqual(p.returncode, 0, p.stderr)
                self.assertEqual(p.stdout, b'')
                self.assertEqual(p.stderr, b'')

    @unittest.skipUnless(os.environ.get('MEMORY_DREAMING_DIR'), 'MEMORY_DREAMING_DIR 未設定')
    def test_matches_upstream(self):
        result = subprocess.run([sys.executable, str(ROOT / 'tools' / 'sync_memory_dreaming.py'),
                                 '--from', os.environ['MEMORY_DREAMING_DIR'], '--check'],
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


if __name__ == '__main__':
    unittest.main()
