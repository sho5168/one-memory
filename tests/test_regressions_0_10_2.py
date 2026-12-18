"""0.10.2 の不具合修正の回帰テスト（標準ライブラリだけ）。

差し込みの循環 import・--print の副作用・setup で断られたときの after_setup・doctor の Codex 点検・
memory_compile のキャッシュの取りこぼし・入れ子の外側の誤検出。
"""
import importlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / 'scripts'
sys.path.insert(0, str(SCRIPTS))

import doctor  # noqa: E402
import memory_boot  # noqa: E402
import memory_compile  # noqa: E402
import memory_hooks  # noqa: E402
import plugin_identity  # noqa: E402
import setup  # noqa: E402
import work_host  # noqa: E402

TODAY = date(2026, 11, 28)


class CircularExtension(unittest.TestCase):
    """memory_extension が最上位で setup を import しても、差し込みが無効にならない。"""

    def test_top_level_import_of_setup_does_not_disable_extension(self):
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / 'memory_extension.py').write_text(
                'import setup\n'
                'VAULT_FOLDER_NAME = "OuterMemory"\n'
                'def context_sections(vault, names, host, side_effects):\n'
                '    return ["外側の節"]\n', encoding='utf-8')
            code = ('import sys; sys.path[:0] = [%r, %r]\n'
                    'import setup, memory_hooks\n'
                    'print(memory_hooks.has_extension(), memory_hooks.load_error(), memory_hooks.call("context_sections", None, None, None, True))\n'
                    % (str(SCRIPTS), folder))
            # setup が先に import されても、memory_hooks が先に import されても、NameError にならない
            for first in ('import setup', 'import memory_hooks', 'import memory_boot'):
                done = subprocess.run([sys.executable, '-X', 'utf8', '-c', code.replace('import setup, memory_hooks', first + '\nimport setup, memory_hooks')],
                                      stdout=subprocess.PIPE, stderr=subprocess.PIPE, cwd=folder)
                self.assertEqual(done.returncode, 0, done.stderr.decode('utf-8'))
                self.assertEqual(done.stdout.decode('utf-8').strip(), "True None ['外側の節']")

    def test_broken_extension_is_reported_not_silent(self):
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / 'memory_extension.py').write_text('raise RuntimeError("こわれた")\n', encoding='utf-8')
            code = ('import sys; sys.path[:0] = [%r, %r]\n'
                    'import memory_hooks\n'
                    'print(memory_hooks.has_extension(), memory_hooks.get("X", 5), memory_hooks.call("f"), memory_hooks.load_error())\n'
                    % (str(SCRIPTS), folder))
            done = subprocess.run([sys.executable, '-X', 'utf8', '-c', code], stdout=subprocess.PIPE, stderr=subprocess.PIPE, cwd=folder)
            self.assertEqual(done.returncode, 0)
            self.assertIn('False 5 None RuntimeError: こわれた', done.stdout.decode('utf-8'))
            self.assertEqual(done.stderr.decode('utf-8').count('memory_extension を読み込めませんでした'), 1)

    def test_doctor_reports_load_error(self):
        with mock.patch.object(doctor, '_run_checks', return_value=[]), \
                mock.patch.object(memory_hooks, 'load_error', return_value='RuntimeError: x'):
            items = doctor.run_checks('codex')
        self.assertEqual([i['key'] for i in items], ['extension'])
        self.assertFalse(items[0]['ok'])
        self.assertFalse(items[0]['required'])


class PrintHasNoSideEffects(unittest.TestCase):
    def test_connector_mode_passes_side_effects_flag(self):
        seen = []

        def sections(vault, names, host, side_effects):
            seen.append(side_effects)
            return []
        with mock.patch.object(memory_boot, 'setup_state', return_value=('ok', None)), \
                mock.patch.object(memory_boot.work_config, 'vault_hint', return_value='どこか'), \
                mock.patch.object(memory_boot, 'extension_sections', side_effect=sections):
            memory_boot.memory_context(side_effects=False)
            memory_boot.memory_context()
        self.assertEqual(seen, [False, True])


class SetupDeclined(unittest.TestCase):
    def run_setup(self, existing, **kwargs):
        calls = []
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder)
            config = base / 'config.json'
            config.write_text(json.dumps(existing), encoding='utf-8')
            (base / 'vault').mkdir()
            (base / 'vault' / 'index.md').write_text('# 目次\n', encoding='utf-8')   # 既存の記憶フォルダ
            out = []
            with mock.patch.dict('os.environ', {'WORK_AGENT_CONFIG': str(config), 'WORK_AGENT_VAULT': ''}):
                setup.run(kwargs.pop('vault', str(base / 'vault')), 'claude-code', out=out.append, input_fn=lambda prompt: 'n',
                          after_setup=lambda path, say: calls.append(path), **kwargs)
        return calls, out

    def test_after_setup_skipped_when_user_declines(self):
        calls, out = self.run_setup({'vault': '/somewhere/else', 'host': 'claude-code'})
        self.assertTrue(any('既存の設定ファイルを残しました' in line for line in out))
        self.assertEqual(calls, [])

    def test_after_setup_skipped_when_connector_declined(self):
        calls, out = self.run_setup({'vault': '/somewhere/else'}, connector_arg='どこかのドライブ')
        self.assertEqual(calls, [])

    def test_after_setup_runs_when_written_or_identical(self):
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder)
            config = base / 'config.json'
            calls = []
            with mock.patch.dict('os.environ', {'WORK_AGENT_CONFIG': str(config), 'WORK_AGENT_VAULT': ''}):
                for _ in range(2):   # 1回目は作成、2回目は「同じ設定で変更なし」（外側の追加の設定は、それでも続けて整える）
                    setup.run(str(base / 'vault'), 'claude-code', assume_yes=True, out=lambda t: None,
                              after_setup=lambda path, say: calls.append(path))
            self.assertEqual(len(calls), 2)


class CodexPluginCheck(unittest.TestCase):
    def check(self, listing):
        done = mock.Mock(returncode=0, stdout=listing.encode('utf-8'))
        with mock.patch.object(doctor, 'run_quiet', return_value=done):
            return doctor.check_codex_plugin('/usr/bin/codex')

    def test_any_marketplace_suffix_counts(self):
        result = self.check('one-memory@some-marketplace  enabled\n')
        self.assertTrue(result['ok'], result)

    def test_legacy_name_counts_and_others_do_not(self):
        self.assertTrue(self.check('agent-memory-dreaming@old-market  enabled\n')['ok'])
        self.assertFalse(self.check('another-plugin@one-memory  enabled\n')['ok'])


@mock.patch.dict(os.environ, {'WORK_AGENT_INDEX_DB': '0'})   # 従来の index.json・cache.json（SQLite を使わないとき）の確認
class CompileRacyCache(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.vault = Path(self.folder.name) / 'vault'
        shutil.copytree(str(ROOT / 'examples' / 'sample-vault'), str(self.vault))
        names = memory_compile.vault_names.load(self.vault)
        self.decisions = self.vault / (names.get('decisions_file') or 'decisions.md')

    def atoms_text(self):
        data = json.loads((self.vault / '.agent' / 'build' / 'index.json').read_text(encoding='utf-8'))
        return ' '.join(a['text'] for a in data['atoms'])

    def build(self):
        self.assertTrue(memory_compile.compile_vault(self.vault, TODAY)['ok'])

    def touch_all(self, when):
        for path in self.vault.rglob('*.md'):
            os.utime(str(path), (when, when))

    def test_same_size_same_mtime_edit_is_seen_when_racy(self):
        self.touch_all(time.time())   # 最近書かれた（racy）ファイルにする
        self.build()
        base = self.decisions.read_bytes()
        stat1 = self.decisions.stat()
        # 同じ大きさ・同じ更新時刻のまま、中身だけ差し替える
        text = base.decode('utf-8')
        self.assertIn('2026', text)
        swapped = text.replace('2026', '2027', 1) if '2026' in text else text
        self.assertEqual(len(swapped.encode('utf-8')), len(base))
        self.decisions.write_bytes(swapped.encode('utf-8'))
        os.utime(str(self.decisions), ns=(stat1.st_atime_ns, stat1.st_mtime_ns))
        self.assertEqual(self.decisions.stat().st_size, stat1.st_size)
        self.assertEqual(self.decisions.stat().st_mtime_ns, stat1.st_mtime_ns)
        self.build()
        self.assertIn('2027', self.atoms_text())

    def test_old_files_are_not_reopened(self):
        self.touch_all(time.time() - 3600)
        self.build()
        cache = json.loads((self.vault / '.agent' / 'build' / 'cache.json').read_text(encoding='utf-8'))
        self.assertTrue(cache['files'])
        self.assertFalse(any('h' in entry for entry in cache['files'].values()))
        with mock.patch.object(memory_compile, 'parse_source', side_effect=AssertionError('開き直した')), \
                mock.patch.object(memory_compile, 'content_hash', side_effect=AssertionError('指紋を取った')):
            self.build()

    def test_racy_entry_loses_hash_once_old_enough(self):
        self.touch_all(time.time())
        self.build()   # 更新時刻が今なので、指紋つきで残る
        cache = json.loads((self.vault / '.agent' / 'build' / 'cache.json').read_text(encoding='utf-8'))
        self.assertTrue(any('h' in e for e in cache['files'].values()))
        self.touch_all(time.time() - 3600)
        self.build()   # 更新時刻が変わるので読み直し、指紋なしになる
        cache = json.loads((self.vault / '.agent' / 'build' / 'cache.json').read_text(encoding='utf-8'))
        self.assertFalse(any('h' in e for e in cache['files'].values()))


class PluginDirsOwnNamesOnly(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.home = Path(self.folder.name)
        patcher = mock.patch.object(work_host.Path, 'home', return_value=self.home)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_outer_plugin_does_not_count_inner_folder(self):
        # 外側のプラグイン（personal-work-agent）の中で動くとき、内側の one-memory のフォルダは「外側が入っている」ではない
        inner = self.home / '.gemini' / 'config' / 'plugins' / 'one-memory'
        inner.mkdir(parents=True)
        cursor_inner = self.home / '.cursor' / 'plugins' / 'local' / 'one-memory'
        cursor_inner.mkdir(parents=True)
        with mock.patch.object(plugin_identity, 'name', return_value='personal-work-agent'):
            self.assertEqual(work_host.plugin_dirs('antigravity'), [])
            self.assertEqual(work_host.plugin_dirs('cursor'), [])
            self.assertEqual(work_host.plugin_dirs('antigravity', include_nested=True), [inner])
            own = self.home / '.cursor' / 'plugins' / 'local' / 'personal-work-agent'
            own.mkdir(parents=True)
            self.assertEqual(work_host.plugin_dirs('cursor'), [own])

    def test_legacy_alias_still_counts(self):
        legacy = self.home / '.cursor' / 'plugins' / 'local' / 'agent-memory-dreaming'
        legacy.mkdir(parents=True)
        self.assertEqual(work_host.plugin_dirs('cursor'), [legacy])


if __name__ == '__main__':
    unittest.main()
