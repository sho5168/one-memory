"""0.10.3 の不具合修正の回帰テスト（標準ライブラリだけ。仮の記憶フォルダ・仮の HOME で動かす）。

recall の禁止語・鮮度 / リンクでの記憶フォルダの外への逸脱 / 古い要約 / 設定ファイルの切り替え / インストーラ /
競合コピーの統合 / 多段の実名 / 細かい点。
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
from unittest import mock
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / 'scripts'
SAMPLE = ROOT / 'examples' / 'sample-vault'
sys.path.insert(0, str(SCRIPTS))

import conflict_merge  # noqa: E402
import decisions_rollover  # noqa: E402
import ledger  # noqa: E402
import memory_append  # noqa: E402
import memory_boot  # noqa: E402
import memory_compile  # noqa: E402
import memory_recall  # noqa: E402
import setup  # noqa: E402
import vault_check  # noqa: E402
import vault_names  # noqa: E402
import vault_settings  # noqa: E402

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

    def test_removed_line_or_source_is_not_recalled(self):
        rel = 'profile/preferences.md'
        # 同じ決定が決定ログにもある。似た行は1行にまとまるので、テーマ別の行だけを確かめるため、決定ログのほうは外す
        decisions = self.vault / 'decisions.md'
        write(decisions, '\n'.join(line for line in read(decisions).split('\n') if '12時台に会議を入れない' not in line))
        memory_compile.compile_vault(self.vault, TODAY)
        self.assertIn(rel, self.files_recalled())
        source = self.vault / rel
        text = read(source)
        write(source, text.replace('12時台に会議を入れない', '12時台に会議を入れてよい'))
        self.assertNotIn(rel, self.files_recalled())
        write(source, text)
        os.utime(str(source), (1, 1))   # 更新時刻だけ違う（行は今のファイルに残っているので出す）
        self.assertIn(rel, self.files_recalled())
        memory_compile.compile_vault(self.vault, TODAY)
        self.assertIn(rel, self.files_recalled())
        source.unlink()
        self.assertNotIn(rel, self.files_recalled())

    @mock.patch.dict(os.environ, {'WORK_AGENT_INDEX_DB': '0'})   # 従来の index.json（SQLite を使わないとき）の確認
    def test_old_index_version_is_ignored(self):
        self.assertTrue(memory_compile.compile_vault(self.vault, TODAY)['ok'])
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
        for needle in ('plugin list --json', 'plugin marketplace update $Plugin *>', 'Py -I -c $code'):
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


NAMES_TABLE = """# 設定

## 起点ファイルの実名

| 役割 | 実名 |
|---|---|
%s
"""


def multi_level_vault(root, rows):
    root.mkdir(parents=True, exist_ok=True)
    write(root / 'settings.md', NAMES_TABLE % '\n'.join('| %s | %s |' % row for row in rows))


class UnionMergeBlankLine(unittest.TestCase):
    def check(self, base, other):
        merged, added = conflict_merge.union_merge(base, other)
        back = set(conflict_merge.blocks_of(merged))
        missing = [b for b in conflict_merge.blocks_of(base) + conflict_merge.blocks_of(other) if b.strip() and b not in back]
        self.assertEqual(missing, [], merged)
        self.assertEqual(conflict_merge.union_merge(merged, other)[0], merged)   # もう一度統合しても変わらない
        return merged

    def test_copy_only_block_then_blank_then_indented_line(self):
        merged = self.check('# 決定ログ\n\n- 08:00 base\n', '# 決定ログ\n\n- 08:00 base\n- 09:00 item A\n\n  indented detail\n')
        self.assertIn('- 09:00 item A\n\n  indented detail', merged)

    def test_inserted_item_before_indented_base_block(self):
        merged = self.check('- a\n\n  code\n', '- a\n\n- new\n')
        self.assertTrue(merged.startswith('- a\n'))

    def test_merge_one_succeeds(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            write(root / 'decisions.md', '- 2026-11-01 [仕事] 元\n')
            write(root / 'decisions (1).md', '- 2026-11-01 [仕事] 元\n- 2026-11-02 [仕事] 足す\n\n  続きの行\n')
            report = conflict_merge.run(root, TODAY, apply=True)
            self.assertEqual((report['summary']['merged'], report['summary']['unmerged']), (1, 0), report)
            self.assertIn('  続きの行', read(root / 'decisions.md'))


class MultiLevelNames(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.root = Path(self.folder.name) / 'vault'

    def test_compile_prunes_multi_level_archive_diary_and_ledger(self):
        multi_level_vault(self.root, [('アーカイブフォルダ', 'Notes/Archive/'), ('日記フォルダ', 'Notes/Diary/'), ('台帳フォルダ', 'Notes/Ledger/')])
        write(self.root / 'Notes' / 'Archive' / 'old.md', '- 古い箇条書きのメモです\n')
        write(self.root / 'Notes' / 'Diary' / '2026-11-28.md', '## ログ\n- 09:00 日記の行です、です\n')
        write(self.root / 'Notes' / 'Ledger' / 'pc.md', '- 2026-11-28 09:00 [決定] 台帳の件です\n')
        write(self.root / 'Notes' / 'Topic' / 't.md', '- テーマ別の箇条書きです\n')
        names = vault_names.load(self.root)
        scanned = memory_compile.scan_sources(self.root, names, TODAY)
        self.assertEqual([s.rel for s in scanned['theme']], ['Notes/Topic/t.md'])
        self.assertEqual([s.rel for s in scanned['diary']], ['Notes/Diary/2026-11-28.md'])
        self.assertEqual([s.rel for s in scanned['ledger']], ['Notes/Ledger/pc.md'])

    def test_compile_still_prunes_single_level_names(self):
        self.root.mkdir()
        write(self.root / 'archive' / 'old.md', '- 古い箇条書きのメモです\n')
        write(self.root / 'work' / 'archive' / 'old.md', '- 古い箇条書きのメモです\n')
        write(self.root / 'work' / 'w.md', '- 仕事の箇条書きです\n')
        scanned = memory_compile.scan_sources(self.root, vault_names.load(self.root), TODAY)
        self.assertEqual([s.rel for s in scanned['theme']], ['work/w.md'])

    def test_vault_check_uses_relative_paths(self):
        multi_level_vault(self.root, [('アーカイブフォルダ', 'Notes/Archive/'), ('台帳フォルダ', 'Notes/Ledger/'), ('確認メモ', 'ok/メモ.md')])
        write(self.root / 'Notes' / 'Archive' / 'sub' / 'a.md', 'x\n')
        write(self.root / 'Notes' / 'Ledger' / 'month' / 'a.md', 'x\n')
        names = vault_names.load(self.root)
        everything, for_readme = vault_check.walk_dirs(self.root, names['archive'], names['ledger'])
        readme = [p.as_posix() for p in for_readme]
        self.assertIn('Notes/Archive', readme)
        self.assertIn('Notes/Ledger', readme)
        self.assertNotIn('Notes/Archive/sub', readme)
        self.assertNotIn('Notes/Ledger/month', readme)
        # 確認メモ（サブフォルダ）の中の禁止語の警告行を、禁止語の見つかりとして数えない
        write(self.root / 'ok' / 'メモ.md', '- 2026-11-28 [確認] 禁止語「Phoenix」を含む行が a.md に 1 行ある — 未解決\n')
        hits, lines = vault_check.find_banned(self.root, names, ['Phoenix'], TODAY)
        self.assertEqual(hits, [])

    def test_conflict_merge_uses_relative_paths(self):
        names = dict(vault_names.parse(''), decisions='Notes/decisions.md', review='Notes/review.md', diary='Notes/Diary', archive='Notes/Archive')
        kind = lambda folder, name: conflict_merge.mergeable_kind(names, Path(folder), name)
        self.assertEqual(kind('Notes', 'decisions.md'), '決定ログ')
        self.assertEqual(kind('Notes', 'review.md'), '確認メモ')
        self.assertEqual(kind('Notes/Diary', '2026-11-28.md'), '日記')
        self.assertIsNone(kind('.', 'decisions.md'))
        self.assertIsNone(kind('Notes', 'other.md'))
        root = self.root
        multi_level_vault(root, [('アーカイブフォルダ', 'Notes/Archive/'), ('決定ログ', 'Notes/decisions.md')])
        write(root / 'Notes' / 'decisions.md', '- 2026-11-01 [仕事] 元\n')
        write(root / 'Notes' / 'decisions (1).md', '- 2026-11-01 [仕事] 元\n')
        write(root / 'Notes' / 'Archive' / 'sync-conflicts-x' / 'old (1).md', 'x\n')
        found = conflict_merge.find_conflicts(root, vault_names.load(root))
        self.assertEqual([(c['folder'].as_posix(), c['name'], c['kind']) for c in found], [('Notes', 'decisions (1).md', '決定ログ')])


class SmallFixes(unittest.TestCase):
    def test_append_decision_rejects_empty_field(self):
        with tempfile.TemporaryDirectory() as folder:
            for field in ('[]', ' [ ] ', '  '):
                with self.assertRaises(ValueError):
                    memory_append.append_decision(Path(folder), field, '本文', TODAY)
            self.assertFalse((Path(folder) / 'decisions.md').exists())

    def test_settings_example_only_when_value_starts_with_example(self):
        text = '## 機密の扱い\n\n- 禁止語：顧客A（例外あり）、顧客B\n- 記録しない語：（例: 社外秘）\n- 記録しない作業フォルダ：(例) work\n'
        found = vault_settings.parse(text)
        self.assertEqual(found['banned'], ['顧客A（例外あり）', '顧客B'])
        self.assertEqual(found['exclude_words'], [])
        self.assertEqual(found['exclude_dirs'], [])

    def test_combined_passes_today(self):
        with mock.patch.dict(os.environ, {'WORK_AGENT_MEMORY_BOOT': '1'}), \
                mock.patch.object(memory_boot, 'memory_context', return_value='記憶') as patched:
            memory_boot.combined(today=TODAY, host='codex')
        self.assertEqual(patched.call_args[1].get('today'), TODAY)

    def test_review_summary_uses_open_suffix(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            write(root / 'review-notes.md', '\n'.join([
                '# 確認メモ', '',
                '- 2026-11-01 [確認] 件A — 未解決',
                '- 2026-11-02 [確認] 未解決だった件を直した 解決：済み',
                '- 2026-11-03 [確認] 件C 未解決と書いたが解決: 済み',
                '- 2026-11-04 [確認] 件D - 未解決', '']))
            text = memory_boot.review_summary(root)
            self.assertIn('未解決 2 件', text)
            self.assertIn('件A', text)
            self.assertIn('件D', text)
            self.assertNotIn('件C', text)

    def test_banned_suppression_needs_exact_path_and_scan_is_complete(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            names = vault_names.load(root)
            write(root / 'a.md', '- Phoenix の件\n')
            write(root / 'work' / 'a.md', '- Phoenix の件\n')
            write(root / 'review-notes.md', '- 2026-11-28 [確認] 禁止語「Phoenix」を含む行が work/a.md に 1 行ある（最初は 1 行目）。 — 未解決\n')
            hits, lines = vault_check.find_banned(root, names, ['Phoenix'], TODAY)
            self.assertEqual(len(lines), 1, lines)
            self.assertIn('a.md に', lines[0])
            self.assertNotIn('work/a.md', lines[0])
            # 打ち切り: 上限を超える件数のあとのフォルダでも、確認メモへ足す行を集める
            for number in range(8):
                write(root / ('d%02d' % number) / 'x.md', '\n'.join('- Phoenix %d' % i for i in range(40)))
            write(root / 'zzz' / 'last.md', '- Phoenix の件\n')
            vault_check._ENTRIES.clear()   # 同じ点検の間だけ使う、フォルダ一覧の控え
            hits, lines = vault_check.find_banned(root, names, ['Phoenix'], TODAY, limit=5)
            self.assertEqual(len(hits), 5)
            self.assertTrue(any('zzz/last.md' in l for l in lines), lines)


class DocsMatchCode(unittest.TestCase):
    def test_templates_settings_lists_ledger_folder_and_default_names_parse(self):
        text = read(ROOT / 'templates' / 'settings.md')
        self.assertIn('| 台帳フォルダ | ledger/ |', text)
        names = vault_names.parse(text)
        self.assertEqual((names['ledger'], names['archive'], names['diary']), ('ledger', 'archive', 'diary'))

    def test_category_list_matches_usage_categories(self):
        import usage_categories
        shown = '開発／文章・資料／調べもの／予定・タスク／学習／その他'
        for rel in ('skills/memory-conventions/SKILL.md', 'scripts/memory_boot.py', 'templates/settings.md'):
            self.assertIn(shown, read(ROOT / rel), rel)
        for name in shown.split('／')[:-1]:
            self.assertIn(name, [rule[0] for rule in usage_categories.DEFAULT_RULES])

    def test_cloud_doc_sorts_by_version(self):
        self.assertIn('sort -V | tail -n 1', read(ROOT / 'docs' / 'cloud.md'))

    def test_old_wording_is_gone(self):
        self.assertNotIn('おすすめを示す', read(ROOT / 'SPEC.md'))
        self.assertNotIn('会話の始めの自動読み込み（任意）と', read(ROOT / 'skills' / 'setup' / 'SKILL.md'))
        self.assertNotIn('プラグイン本体には、Claude Code のフックを置かない', read(ROOT / 'scripts' / 'setup.py'))

    def test_spec_lists_every_extension_name(self):
        import memory_hooks
        spec = read(ROOT / 'docs' / 'architecture.md')
        guide = read(ROOT / 'docs' / 'extension.md')
        for name in ('NAMES', 'FOLDER_KEYS', 'ROOT_FILE_KEYS', 'KEY_HEADINGS', 'context_sections', 'doctor_items', 'add_arguments',
                     'prepare_setup', 'starter_folders', 'starter_text', 'VAULT_FOLDER_NAME'):
            self.assertIn('`%s' % name, spec)
            self.assertIn('`%s' % name, guide)
            self.assertIn(name, memory_hooks.__doc__)

    def test_readmes_say_recall_runs_on_claude_code_and_codex_only(self):
        names = ['README.ja.md', 'README.md'] + ['README.%s.md' % lang for lang in ('zh-CN', 'zh-TW', 'ko', 'es', 'pt-BR', 'fr', 'de', 'vi', 'id', 'hi')]
        for name in names:
            text = read(ROOT / name)
            line = next(l for l in text.splitlines() if 'memory_recall.py' in l)
            self.assertIn('Claude Code', line, name)
            self.assertIn('Codex', line, name)

    def test_versions_match(self):
        paths = ['.claude-plugin/plugin.json', '.cursor-plugin/plugin.json', '.codex-plugin/plugin.json', '.antigravity-plugin/plugin.json']
        versions = set(json.loads(read(ROOT / p))['version'] for p in paths)
        versions.update(p['version'] for p in json.loads(read(ROOT / '.claude-plugin' / 'marketplace.json'))['plugins'])
        self.assertEqual(len(versions), 1, versions)


if __name__ == '__main__':
    unittest.main()
