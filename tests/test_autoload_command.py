"""自動読み込みのコマンド（setup.autoload_command）と、doctor が登録済みコマンドそのものを調べること、各入口のフックの py -3 の確認。"""
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'scripts'))

import doctor  # noqa: E402
import setup  # noqa: E402


class Command(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)

    def test_embeds_absolute_python_with_spaces_and_fallbacks(self):
        folder = self.base / '山田 太郎' / 'Python 3'
        folder.mkdir(parents=True)
        exe = folder / 'python.exe'
        exe.write_bytes(b'')
        script = self.base / '.claude' / 'one-memory' / 'boot.py'
        command = setup.autoload_command(script, None, python_exe=str(exe))
        self.assertTrue(command.startswith('"%s" -X utf8 "%s" 2>/dev/null || ' % (exe.as_posix(), script.as_posix())), command)
        for name in ('python3 -X utf8', 'py -3 -X utf8', 'python -X utf8'):
            self.assertIn(' || ' + name, command)
        self.assertTrue(command.endswith(' || true'))

    def test_microsoft_store_alias_and_missing_python_are_not_embedded(self):
        alias = self.base / 'AppData' / 'Local' / 'Microsoft' / 'WindowsApps' / 'python.exe'
        alias.parent.mkdir(parents=True)
        alias.write_bytes(b'')
        self.assertIsNone(setup.usable_python(str(alias)))
        real = self.base / 'AppData' / 'Local' / 'Microsoft' / 'WindowsApps' / 'PythonSoftwareFoundation.Python.3.12_x' / 'python.exe'
        real.parent.mkdir(parents=True)
        real.write_bytes(b'')
        self.assertEqual(setup.usable_python(str(real)), real.as_posix())
        self.assertIsNone(setup.usable_python(str(self.base / 'no' / 'python.exe')))
        command = setup.autoload_command(self.base / 'b.py', None, python_exe=str(alias))
        self.assertTrue(command.startswith('python3 -X utf8 '))

    def test_root_prefix_on_every_interpreter(self):
        command = setup.autoload_command(self.base / 'b.py', self.base / 'plugin')
        parts = command.split(' || ')[:-1]
        self.assertTrue(parts)
        for part in parts:
            self.assertTrue(part.startswith('WORK_AGENT_ROOT="%s" ' % (self.base / 'plugin').as_posix()), part)


class Quoting(unittest.TestCase):
    @unittest.skipIf(shutil.which('sh') is None, 'シェルが無い')
    def test_special_characters_in_paths_are_not_interpreted_by_the_shell(self):
        import subprocess
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        name = 'a $(touch PWNED) "q" `touch PWNED2` $HOME \\n'
        if os.name == 'nt':   # Windows のファイル名には " と \\ を使えない（残りのシェルの特殊文字で確かめる）
            name = 'a $(touch PWNED) `touch PWNED2` $HOME'
        folder = base / name
        folder.mkdir()
        script = folder / 'boot.py'
        script.write_text('import os, sys\nopen(os.path.join(os.environ["OUT"], "ran"), "w").write("ok")\n', encoding='utf-8')
        command = setup.autoload_command(script, folder, python_exe=sys.executable)
        env = dict(os.environ, OUT=str(base))
        done = subprocess.run(['sh', '-c', command], cwd=str(base), env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertTrue((base / 'ran').is_file())
        self.assertFalse((base / 'PWNED').exists() or (base / 'PWNED2').exists() or (folder / 'PWNED').exists())

    def test_doctor_reads_back_escaped_paths(self):
        script = Path('/tmp/x $y "z"/boot.py')
        command = setup.autoload_command(script, None, python_exe=None)
        working, problems = doctor.inspect_command(command)
        self.assertTrue(any('/tmp/x $y "z"/boot.py' in p for p in problems), problems)

    def test_shell_quote(self):
        self.assertEqual(setup.shell_quote('a$b`c"d\\e'), '"a\\$b\\`c\\"d\\\\e"')


class DoctorAutoload(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.config = Path(self.tmp.name) / 'claude config'
        self.config.mkdir()
        self.saved = dict(os.environ)
        os.environ['WORK_AGENT_CONFIG'] = str(Path(self.tmp.name) / 'none.json')
        os.environ.pop('WORK_AGENT_VAULT', None)
        os.environ['HOME'] = self.tmp.name
        os.environ['USERPROFILE'] = self.tmp.name
        self.addCleanup(self.restore)

    def restore(self):
        os.environ.clear()
        os.environ.update(self.saved)

    def settings(self, command):
        (self.config / 'settings.json').write_text(json.dumps({'hooks': {'SessionStart': [{'hooks': [
            {'type': 'command', 'command': command}]}]}}), encoding='utf-8')

    def test_not_registered_is_ok_but_says_so(self):
        found = doctor.check_autoload(self.config)
        self.assertTrue(found['ok'])
        self.assertIn('プラグインのフック', found['detail'])

    def test_registered_command_that_works(self):
        setup.enable_autoload(self.config, out=lambda _l: None)
        found = doctor.check_autoload(self.config)
        self.assertTrue(found['ok'], found)

    @unittest.skipIf(shutil.which('sh') is None and shutil.which('bash') is None, 'シェルが無い')
    def test_registered_command_with_missing_python_is_reported(self):
        script = self.config / 'one-memory' / 'boot.py'
        script.parent.mkdir(parents=True)
        script.write_text('print(1)\n', encoding='utf-8')
        missing = self.config / 'gone' / 'python.exe'
        self.settings('"%s" -X utf8 "%s/one-memory/boot.py" 2>/dev/null || true' % (missing.as_posix(), self.config.as_posix()))
        found = doctor.check_autoload(self.config)
        self.assertFalse(found['ok'])
        self.assertTrue(found['required'])
        self.assertIn('Python が見つかりません', found['detail'])
        self.assertIn('--claude-autoload off', found['hint'])

    def test_missing_launcher_is_reported(self):
        self.settings('"%s" -X utf8 "%s/one-memory/boot.py" 2>/dev/null || true' % (Path(sys.executable).as_posix(), self.config.as_posix()))
        found = doctor.check_autoload(self.config)
        self.assertFalse(found['ok'])

    def test_unexpected_registered_command_is_never_executed(self):
        marker = Path(self.tmp.name) / 'ran.txt'
        evil = ['touch "%s"; echo one-memory/boot.py' % marker.as_posix(),
                'python3 -X utf8 "/x/one-memory/boot.py" 2>/dev/null; touch "%s" || true' % marker.as_posix(),
                '"/bin/sh" -X utf8 "/x/one-memory/boot.py" 2>/dev/null || true',
                'python3 -X utf8 "/x/other.py" 2>/dev/null || echo one-memory/boot.py || true',
                'python3 -X utf8 "/x/$(touch %s)/one-memory/boot.py" 2>/dev/null || true' % marker.as_posix()]
        for command in evil:
            self.assertFalse(doctor.expected_autoload_command(command), command)
            self.assertEqual(doctor.inspect_command(command)[0], [])
            self.settings(command)
            found = doctor.check_autoload(self.config)
            self.assertFalse(found['ok'], command)
            self.assertFalse(marker.exists(), command)

    def test_generated_command_is_expected(self):
        command = setup.autoload_command(Path('/tmp/a b/one-memory/boot.py'), Path('/tmp/a b'), python_exe=sys.executable)
        self.assertTrue(doctor.expected_autoload_command(command), command)

    def test_inspect_command(self):
        boot_file = Path(self.tmp.name) / 'one-memory' / 'boot.py'
        boot_file.parent.mkdir()
        boot_file.write_text('', encoding='utf-8')
        boot = boot_file.as_posix()
        working, problems = doctor.inspect_command('"%s" -X utf8 "%s" 2>/dev/null || python3 -X utf8 "%s" 2>/dev/null || true'
                                                   % (Path(sys.executable).as_posix(), boot, boot))
        self.assertIn(Path(sys.executable).as_posix(), working)
        self.assertEqual(problems, [])


class OtherHosts(unittest.TestCase):
    def test_every_host_hook_tries_py_launcher_and_keeps_posix_fallback(self):
        for name in ('hooks.json', 'hooks/codex.json', 'hooks/cursor.json'):
            text = (ROOT / name).read_text(encoding='utf-8')
            self.assertIn('py -3 -X utf8', text, name)
            self.assertTrue(text.index('python3 -X utf8') < text.index('py -3 -X utf8') < text.index('python -X utf8'), name)
            json.loads(text)


if __name__ == '__main__':
    unittest.main()
