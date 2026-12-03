"""0.10.3 の不具合修正の回帰テスト（標準ライブラリだけ。仮の記憶フォルダ・仮の HOME で動かす）。

recall の禁止語・鮮度 / リンクでの記憶フォルダの外への逸脱 / 古い要約 / 設定ファイルの切り替え / インストーラ。
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / 'scripts'
SAMPLE = ROOT / 'examples' / 'sample-vault'
sys.path.insert(0, str(SCRIPTS))

import conflict_merge  # noqa: E402
import decisions_rollover  # noqa: E402
import ledger  # noqa: E402
import memory_boot  # noqa: E402
import memory_compile  # noqa: E402
import memory_recall  # noqa: E402
import setup  # noqa: E402
import vault_check  # noqa: E402
import vault_names  # noqa: E402

TODAY = date(2026, 11, 28)
RELATED = '昼に会議入れていい？'


def write(path, text):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode('utf-8'))


def read(path):
    return Path(path).read_bytes().decode('utf-8')


def link(target, path):
    """シンボリックリンクを作る（作れない環境ではテストを飛ばす）。"""
    try:
        os.symlink(str(target), str(path))
    except (OSError, NotImplementedError, AttributeError):
        raise unittest.SkipTest('シンボリックリンクを作れない環境')


class Base(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.tmp = Path(self.folder.name)
        self.vault = self.tmp / 'vault'
        self.outside = self.tmp / 'outside'
        self.outside.mkdir()


class RecallSafety(Base):
    def setUp(self):
        super().setUp()
        shutil.copytree(str(SAMPLE), str(self.vault))
        self.assertTrue(memory_compile.compile_vault(self.vault, TODAY)['ok'])

    def test_banned_word_added_later_is_not_recalled(self):
        found = memory_recall.recall(self.vault, RELATED)
        self.assertTrue(any('12時台' in a['text'] for a in found))
        settings = self.vault / 'settings.md'
        write(settings, read(settings) + '\n## 機密の扱い\n\n- 禁止語：12時台\n')
        found = memory_recall.recall(self.vault, RELATED)
        self.assertFalse(any('12時台' in a['text'] for a in found), found)
        self.assertNotIn('12時台', memory_recall.context_text(found, ['12時台']))

    def test_context_text_masks_banned_words(self):
        atoms = [{'text': 'Phoenix の件は火曜', 'file': 'work/a.md'}]
        text = memory_recall.context_text(atoms, ['Phoenix'])
        self.assertNotIn('Phoenix', text)
        self.assertIn('■■', text)

    def files_recalled(self):
        return set(a['file'] for a in memory_recall.recall(self.vault, RELATED))

    def test_changed_or_removed_source_is_not_recalled(self):
        rel = 'profile/preferences.md'
        self.assertIn(rel, self.files_recalled())
        source = self.vault / rel
        text = read(source)
        write(source, text.replace('12時台に会議を入れない', '12時台に会議を入れてよい'))
        self.assertNotIn(rel, self.files_recalled())
        write(source, text)
        os.utime(str(source), (1, 1))   # 更新時刻だけ違う
        self.assertNotIn(rel, self.files_recalled())
        memory_compile.compile_vault(self.vault, TODAY)
        self.assertIn(rel, self.files_recalled())
        source.unlink()
        self.assertNotIn(rel, self.files_recalled())

    def test_old_index_version_is_ignored(self):
        path = self.vault / memory_compile.BUILD_DIR / memory_compile.INDEX_NAME
        data = json.loads(read(path))
        self.assertIn('files', data)
        data['version'] = memory_compile.VERSION - 1
        data.pop('files')
        write(path, json.dumps(data))
        self.assertIsNone(memory_recall.load_index(self.vault))
        self.assertEqual(memory_recall.recall(self.vault, RELATED), [])


class StaleDigest(Base):
    def test_digest_is_emptied_when_no_theme_files(self):
        shutil.copytree(str(SAMPLE), str(self.vault))
        memory_compile.compile_vault(self.vault, TODAY)
        digest = self.vault / memory_compile.BUILD_DIR / memory_compile.DIGEST_NAME
        self.assertTrue(read(digest).strip())
        for name in ('profile', 'research', 'work'):
            shutil.move(str(self.vault / name), str(self.vault / 'archive' / name))
        self.assertTrue(memory_compile.compile_vault(self.vault, TODAY)['ok'])
        self.assertEqual(read(digest).strip(), '')
        self.assertEqual(memory_boot.digest_summary(self.vault), '')


class SymlinkBoundary(Base):
    def setUp(self):
        super().setUp()
        self.vault.mkdir()

    def test_safe_inside(self):
        write(self.vault / 'a.md', 'x')
        write(self.outside / 'o.md', 'x')
        link(self.outside / 'o.md', self.vault / 'out.md')
        link(self.outside / 'none.md', self.vault / 'broken.md')
        link(self.vault / 'a.md', self.vault / 'in.md')
        self.assertEqual(vault_names.safe_inside(self.vault, 'a.md'), (self.vault / 'a.md').resolve())
        self.assertEqual(vault_names.safe_inside(self.vault, 'in.md'), (self.vault / 'a.md').resolve())
        self.assertEqual(vault_names.safe_inside(self.vault, 'new.md'), self.vault.resolve() / 'new.md')
        self.assertIsNone(vault_names.safe_inside(self.vault, 'out.md'))
        self.assertIsNone(vault_names.safe_inside(self.vault, 'broken.md'))
        self.assertIsNone(vault_names.safe_inside(self.vault, '..', 'outside', 'o.md'))

    def test_compile_does_not_read_linked_folders_or_files(self):
        write(self.outside / 'ledger' / 'pc.md', '- 2026-11-28 09:00 [決定] 外の台帳の件です^x1\n')
        write(self.outside / 'diary' / '2026-11-28.md', '## ログ\n- 09:00 外の日記の行です\n')
        write(self.outside / 'decisions.md', '- 2026-11-28 [仕事] 外の決定ログの行です\n')
        link(self.outside / 'ledger', self.vault / 'ledger')
        link(self.outside / 'diary', self.vault / 'diary')
        link(self.outside / 'decisions.md', self.vault / 'decisions.md')
        names = vault_names.load(self.vault)
        scanned = memory_compile.scan_sources(self.vault, names, TODAY)
        for kind in ('decisions', 'diary', 'ledger', 'theme'):
            self.assertEqual(scanned[kind], [], kind)

    def test_scan_md_refuses_base_outside_vault(self):
        write(self.outside / 'x.md', '- 外のメモです、です\n')
        link(self.outside, self.vault / 'base')
        self.assertEqual(memory_compile._scan_md(str(self.vault / 'base'), 'base/', (), True, (), str(self.vault)), [])

    def test_ledger_ignores_linked_files(self):
        (self.vault / 'ledger').mkdir()
        write(self.outside / 'pc.md', '- 2026-11-28 09:00 [決定] 外の件です\n')
        link(self.outside / 'pc.md', self.vault / 'ledger' / 'pc.md')
        write(self.vault / 'ledger' / 'ok.md', '- 2026-11-28 09:00 [決定] 中の件です\n')
        names = vault_names.load(self.vault)
        self.assertEqual([p.name for p in ledger.files(self.vault, names)], ['ok.md'])
        shutil.rmtree(str(self.vault / 'ledger'))
        link(self.outside, self.vault / 'ledger')
        self.assertEqual(ledger.files(self.vault, names), [])

    def test_ledger_decision_and_diary_links(self):
        write(self.outside / 'decisions.md', '- 2026-11-28 [仕事] 外の件です\n')
        write(self.outside / '2026-11-28.md', '## ログ\n- 09:00 外の行です\n')
        link(self.outside / 'decisions.md', self.vault / 'decisions.md')
        link(self.outside, self.vault / 'diary')
        names = vault_names.load(self.vault)
        self.assertEqual(ledger.decision_files(self.vault, names), [])
        self.assertEqual(ledger.view_log_keys(self.vault, names, '2026-11-28'), (set(), set()))

    def test_conflict_merge_refuses_linked_original(self):
        write(self.outside / 'decisions.md', '- 2026-11-01 [仕事] 外の件です\n')
        write(self.vault / 'decisions (1).md', '- 2026-11-02 [仕事] 足す件です\n')
        link(self.outside / 'decisions.md', self.vault / 'decisions.md')
        before = read(self.outside / 'decisions.md')
        report = conflict_merge.run(self.vault, TODAY, apply=True)
        self.assertEqual(report['summary']['merged'], 0, report)
        self.assertEqual(read(self.outside / 'decisions.md'), before)
        self.assertTrue((self.vault / 'decisions (1).md').exists())

    def test_conflict_merge_refuses_linked_review_file(self):
        write(self.vault / 'decisions.md', '- 2026-11-01 [仕事] 元の件です\n')
        write(self.vault / 'decisions (1).md', '- 2026-11-02 [仕事] 足す件です\n')
        write(self.outside / 'review.md', '# 外\n')
        link(self.outside / 'review.md', self.vault / 'review-notes.md')
        report = conflict_merge.run(self.vault, TODAY, apply=True)
        self.assertEqual(report['summary']['merged'], 0, report)
        self.assertEqual(read(self.outside / 'review.md'), '# 外\n')
        self.assertEqual(read(self.vault / 'decisions.md'), '- 2026-11-01 [仕事] 元の件です\n')
        with self.assertRaises(ValueError):
            conflict_merge.add_review_line(self.vault, vault_names.load(self.vault), '- x')

    def test_rollover_refuses_linked_month_file(self):
        write(self.vault / 'decisions.md', '# 決定ログ\n\n- 2026-09-30 [仕事] 九月\n- 2026-11-20 [仕事] 新しい\n')
        (self.vault / 'decisions').mkdir()
        write(self.outside / 'month.md', 'x\n')
        link(self.outside / 'month.md', self.vault / 'decisions' / '2026-09.md')
        report = decisions_rollover.build(self.vault, TODAY, apply=True)
        self.assertFalse(report['ok'], report)
        self.assertEqual(read(self.outside / 'month.md'), 'x\n')
        self.assertIn('九月', read(self.vault / 'decisions.md'))

    def test_boot_and_check_do_not_read_linked_files(self):
        write(self.outside / 'settings.md', '## 機密の扱い\n\n- 禁止語：外\n')
        link(self.outside / 'settings.md', self.vault / 'settings.md')
        self.assertEqual(memory_boot.settings_summary(self.vault), '')
        self.assertIsNone(vault_names.settings_file(self.vault))
        (self.vault / 'settings.md').unlink()
        write(self.outside / 'decisions.md', '- 2026-11-28 外の項目\n')
        link(self.outside / 'decisions.md', self.vault / 'decisions.md')
        report = vault_check.build(self.vault, TODAY)
        self.assertEqual(report['decisions_no_field'], [])
        self.assertFalse(report['decisions_exists'])

    def test_setup_does_not_write_through_broken_links(self):
        target = self.outside / 'planted.md'
        today = date.today().isoformat()
        (self.vault / 'diary').mkdir()
        link(target, self.vault / 'diary' / (today + '.md'))
        names = vault_names.load(self.vault)
        created, kept = setup.copy_starters(self.vault, names)
        self.assertFalse(target.exists())
        self.assertIn('diary/%s.md' % today, kept)


class ConfigSwitch(Base):
    def setUp(self):
        super().setUp()
        self.config = self.tmp / 'config.json'

    def data(self):
        return json.loads(read(self.config))

    def test_connector_replaces_local_vault_only_with_overwrite(self):
        setup.write_config(self.config, self.vault, 'claude-code', assume_yes=True)
        note = setup.write_connector_config(self.config, 'ヒント', 'claude-code', assume_yes=True)
        self.assertTrue(setup.declined(note), note)
        self.assertIn('vault', self.data())
        self.assertNotIn('vault_access', self.data())
        setup.write_connector_config(self.config, 'ヒント', 'claude-code', assume_yes=True, overwrite=True)
        self.assertNotIn('vault', self.data())
        self.assertEqual(self.data()['vault_access'], 'connector')

    def test_connector_with_different_hint_needs_overwrite(self):
        setup.write_connector_config(self.config, 'A', 'claude-code', assume_yes=True)
        self.assertTrue(setup.declined(setup.write_connector_config(self.config, 'B', 'claude-code', assume_yes=True)))
        self.assertEqual(self.data()['vault_hint'], 'A')
        setup.write_connector_config(self.config, 'B', 'claude-code', overwrite=True)
        self.assertEqual(self.data()['vault_hint'], 'B')

    def test_same_hint_other_host_updates_host(self):
        setup.write_connector_config(self.config, 'A', 'claude-code', assume_yes=True)
        self.assertEqual(setup.write_connector_config(self.config, 'A', 'claude-code', assume_yes=True)[:4], '変更なし')
        note = setup.write_connector_config(self.config, 'A', 'codex', assume_yes=True)
        self.assertIn('更新', note)
        self.assertEqual(self.data()['host'], 'codex')

    def test_back_to_local_from_connector(self):
        setup.write_config(self.config, self.vault, 'claude-code', assume_yes=True)
        setup.write_connector_config(self.config, 'A', 'claude-code', overwrite=True)
        note = setup.write_config(self.config, self.vault, 'claude-code', assume_yes=True)
        self.assertTrue(setup.declined(note), note)
        setup.write_config(self.config, self.vault, 'claude-code', overwrite=True)
        data = self.data()
        self.assertEqual(data['vault'], str(self.vault))
        self.assertEqual(data['vault_access'], 'local')
        self.assertNotIn('vault_hint', data)

    def test_local_after_connector_without_vault_key(self):
        setup.write_connector_config(self.config, 'A', 'claude-code', assume_yes=True)
        self.assertTrue(setup.declined(setup.write_config(self.config, self.vault, 'claude-code', assume_yes=True)))
        setup.write_config(self.config, self.vault, 'claude-code', overwrite=True)
        data = self.data()
        self.assertEqual((data['vault'], data['vault_access']), (str(self.vault), 'local'))
        self.assertNotIn('vault_hint', data)


class Installers(unittest.TestCase):
    def test_ps1_native_calls_go_through_invoke_native(self):
        text = (ROOT / 'install.ps1').read_text(encoding='utf-8-sig')
        self.assertIn('function Invoke-Native', text)
        for line in text.splitlines():
            if re.search(r'2>\$null|\*>\s*\$null', line) and not line.lstrip().startswith('#'):
                self.assertIn('Invoke-Native', line, line)
        for needle in ('plugin list --json', 'plugin marketplace update $Plugin *>', 'Py -c $code'):
            self.assertRegex(text, r'Invoke-Native \{[^\n]*' + re.escape(needle))

    def test_install_sh_drops_only_broken_links(self):
        bash = shutil.which('bash')
        if not bash:
            self.skipTest('bash が無い')
        text = (ROOT / 'install.sh').read_text(encoding='utf-8')
        found = re.search(r'(?m)^drop_broken_link\(\).*$', text)
        self.assertIsNotNone(found)
        self.assertGreaterEqual(text.count('drop_broken_link "$PLUGIN_DIR"'), 3)
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder)
            real = base / 'real'
            real.mkdir()
            (real / 'keep.txt').write_text('x', encoding='utf-8')
            link(base / 'gone', base / 'broken')
            link(real, base / 'ok')
            script = 'say() { printf "%s\\n" "$*"; }\n' + found.group(0) + '\ndrop_broken_link "$1"; drop_broken_link "$2"; drop_broken_link "$3"\n'
            done = subprocess.run([bash, '-c', script, 'x', str(base / 'broken'), str(base / 'ok'), str(real)],
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            self.assertEqual(done.returncode, 0, done.stderr.decode('utf-8', 'replace'))
            self.assertFalse(os.path.lexists(str(base / 'broken')))
            self.assertTrue((base / 'ok').is_symlink())
            self.assertTrue((real / 'keep.txt').exists())


if __name__ == '__main__':
    unittest.main()
