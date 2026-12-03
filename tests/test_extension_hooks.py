"""one-memory 自身の差し込み口（setup.py・doctor.py が外側のプラグインの memory_extension を読む点）の確認（標準ライブラリだけ）。

差し込みの実体（memory_extension.py）は、このリポジトリには無い。memory_hooks._ext に偽のモジュールを入れて試す。
共有の差し込み口（vault_names など）は memory-dreaming の tests/test_extension_hooks.py が見る。
"""
import json
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'scripts'))

import doctor  # noqa: E402
import memory_hooks  # noqa: E402
import plugin_identity  # noqa: E402
import setup  # noqa: E402
import vault_names  # noqa: E402


class Extension(unittest.TestCase):
    def test_no_extension_ships_here_and_defaults_hold(self):
        self.assertFalse((ROOT / 'scripts' / 'memory_extension.py').exists())
        self.assertFalse(memory_hooks.has_extension())
        self.assertEqual(setup.VAULT_FOLDER_NAME, 'AgentMemory')
        self.assertEqual(plugin_identity.name(), 'one-memory')
        self.assertEqual(doctor.PLUGIN_ID, 'one-memory@one-memory')
        self.assertIn('agent-memory-dreaming@agent-memory-dreaming', doctor.ACCEPTED_IDS)
        self.assertEqual(doctor.REPO, 'sho5168/one-memory')

    def test_identity_follows_manifest(self):
        manifest = json.loads((ROOT / '.claude-plugin' / 'plugin.json').read_text(encoding='utf-8'))
        self.assertEqual(plugin_identity.name(), manifest['name'])
        self.assertEqual(setup.AUTOLOAD_DIR_NAME, manifest['name'])

    def test_doctor_appends_extension_items(self):
        item = doctor.item('extra', '追加の点検', True, '詳しく', required=False)
        ext = types.SimpleNamespace(doctor_items=lambda host: [item, 'not-an-item'])
        with mock.patch.object(doctor, '_run_checks', return_value=[doctor.item('a', 'A', True)]), \
                mock.patch.object(memory_hooks, '_ext', ext):
            keys = [i['key'] for i in doctor.run_checks('codex')]
        self.assertEqual(keys, ['a', 'extra'])
        with mock.patch.object(doctor, '_run_checks', return_value=[doctor.item('a', 'A', True)]):
            self.assertEqual([i['key'] for i in doctor.run_checks('codex')], ['a'])

    def test_setup_uses_starter_hooks_and_after_setup(self):
        calls = []

        def starter_text(name, text, names):
            return text + '\n追加の行 %s\n' % name if name in ('settings.md', 'index.md') else text

        ext = types.SimpleNamespace(starter_folders=lambda names: [('extra-folder', 'research')], starter_text=starter_text)
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(memory_hooks, '_ext', ext):
            base = Path(folder)
            vault = base / 'vault'
            config = base / 'cfg' / 'config.json'
            with mock.patch.dict('os.environ', {'WORK_AGENT_CONFIG': str(config), 'WORK_AGENT_VAULT': ''}):
                out = []
                setup.run(str(vault), 'claude-code', assume_yes=True, out=out.append,
                          after_setup=lambda path, say: (calls.append(path), say('追加の設定を書いた')))
            self.assertEqual(calls, [config])
            self.assertIn('追加の設定を書いた', out)
            self.assertTrue((vault / 'extra-folder' / 'README.md').is_file())
            self.assertIn('追加の行 settings.md', (vault / 'settings.md').read_text(encoding='utf-8'))
            self.assertIn('追加の行 index.md', (vault / 'index.md').read_text(encoding='utf-8'))
            self.assertNotIn('追加の行', (vault / 'decisions.md').read_text(encoding='utf-8'))

    def test_setup_without_extension_is_unchanged(self):
        with tempfile.TemporaryDirectory() as folder:
            vault = Path(folder) / 'vault'
            vault.mkdir()
            created, _ = setup.copy_starters(vault)
            self.assertNotIn('extra-folder/', created)
            expected = (ROOT / 'templates' / 'settings.md').read_bytes()
            self.assertEqual((vault / 'settings.md').read_bytes(), expected)

    def test_prepare_setup_and_arguments_are_wired_in_main(self):
        seen = {}

        def add_arguments(parser):
            parser.add_argument('--extra-flag', help='x')

        def prepare(args):
            seen['flag'] = args.extra_flag
            return lambda path, say: say('後処理 %s' % args.extra_flag)

        ext = types.SimpleNamespace(add_arguments=add_arguments, prepare_setup=prepare)
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(memory_hooks, '_ext', ext):
            base = Path(folder)
            with mock.patch.dict('os.environ', {'WORK_AGENT_CONFIG': str(base / 'cfg' / 'config.json'), 'WORK_AGENT_VAULT': ''}):
                code = setup.main(['--vault', str(base / 'v'), '--yes', '--extra-flag', 'on'])
            self.assertEqual(code, 0)
            self.assertEqual(seen['flag'], 'on')


if __name__ == '__main__':
    unittest.main()
