"""recall_index.py（端末ごとの SQLite 索引）と、memory_compile.py・memory_recall.py・セッション開始の背景起動の確認（標準ライブラリだけ）。"""
import contextlib
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
SAMPLE = ROOT / 'examples' / 'sample-vault'
sys.path.insert(0, str(ROOT / 'scripts'))

import hook  # noqa: E402
import memory_compile  # noqa: E402
import memory_recall  # noqa: E402
import recall_index  # noqa: E402

TODAY = date(2026, 11, 28)
OLD = 1_000_000_000
RELATED = '昼に会議入れていい？'


def write(path, text, old=True):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode('utf-8'))
    if old:
        os.utime(str(path), (OLD, OLD))


class Base(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.vault = Path(self.folder.name) / 'vault'
        self.index_dir = Path(self.folder.name) / 'index dir（索引）'
        shutil.copytree(str(SAMPLE), str(self.vault))
        for path in self.vault.rglob('*'):
            if path.is_file():
                os.utime(str(path), (OLD, OLD))
        patcher = mock.patch.dict(os.environ, {'WORK_AGENT_INDEX_DIR': str(self.index_dir), 'WORK_AGENT_INDEX_DB': '1'})
        patcher.start()
        self.addCleanup(patcher.stop)

    def build(self, today=TODAY):
        result = memory_compile.compile_vault(self.vault, today)
        self.assertTrue(result['ok'], result)
        self.assertTrue(result.get('db'), result)
        return result

    def db(self):
        conn = sqlite3.connect(str(recall_index.db_path(self.vault)))
        self.addCleanup(conn.close)
        return conn

    def texts(self, where='1=1'):
        with self.db() as conn:
            return [r[0] for r in conn.execute('SELECT text FROM atoms WHERE ' + where)]

    def files(self):
        with self.db() as conn:
            return set(r[0] for r in conn.execute("SELECT DISTINCT file FROM atoms"))


class Placement(Base):
    def test_database_is_outside_the_vault_and_old_artifacts_are_removed(self):
        build = self.vault / '.agent' / 'build'
        write(build / 'index.json', '{}')
        write(build / 'cache.json', '{}')
        self.build()
        path = recall_index.db_path(self.vault)
        self.assertTrue(path.is_file())
        self.assertEqual(path.parent, self.index_dir)
        self.assertRegex(path.name, r'^one-memory-[0-9a-f]{16}\.sqlite$')
        self.assertNotIn(str(self.vault.resolve()), str(path))
        self.assertFalse(any(self.vault in p.parents or p == self.vault for p in [path]))
        self.assertFalse((build / 'index.json').exists())
        self.assertFalse((build / 'cache.json').exists())
        for name in ('digest.md', 'map.md', 'graph.json'):   # 要約・地図は、これまでどおり記憶フォルダに作る
            self.assertTrue((build / name).is_file(), name)
        self.assertFalse(list(self.vault.rglob('*.sqlite*')))

    def test_default_location_is_under_home(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop('WORK_AGENT_INDEX_DIR', None)
            path = recall_index.db_path(self.vault)
        self.assertEqual(path.parent, Path.home() / '.work-agent' / 'index')

    def test_paths_with_spaces_and_non_ascii_open_read_only(self):
        self.build()
        reader = recall_index.Reader.open(self.vault)
        self.assertIsNotNone(reader)
        reader.close()
        self.assertTrue(memory_recall.recall(self.vault, RELATED))

    def test_legacy_mode_keeps_index_and_cache(self):
        with mock.patch.dict(os.environ, {'WORK_AGENT_INDEX_DB': '0'}):
            result = memory_compile.compile_vault(self.vault, TODAY)
        self.assertTrue(result['ok'])
        self.assertFalse(result.get('db'))
        self.assertTrue((self.vault / '.agent' / 'build' / 'index.json').is_file())
        self.assertTrue((self.vault / '.agent' / 'build' / 'cache.json').is_file())
        self.assertFalse(recall_index.db_path(self.vault).exists())

    def test_failed_database_build_falls_back_to_index_json(self):
        with mock.patch.object(recall_index.Builder, 'put_file', side_effect=sqlite3.OperationalError('boom')):
            result = memory_compile.compile_vault(self.vault, TODAY)
        self.assertTrue(result['ok'], result)
        self.assertFalse(result.get('db'))
        self.assertTrue((self.vault / '.agent' / 'build' / 'index.json').is_file())
        self.assertFalse(recall_index.db_path(self.vault).exists())   # 作りかけの索引を残さない
        self.assertTrue(memory_recall.recall(self.vault, RELATED))    # index.json で引ける


class NoCap(Base):
    def test_old_theme_line_beyond_20000_atoms_is_recalled(self):
        for number in range(150):   # 150 ファイル × 150 行 = 22500 行（旧 MAX_ATOMS=20000 を超える）
            lines = ['- メモ%03d-%03d 一般的な内容 項目%d の確認事項' % (number, line, line * 7 + number) for line in range(150)]
            write(self.vault / 'work' / ('bulk-%03d.md' % number), '# 一括 %d\n\n' % number + '\n'.join(lines) + '\n', old=False)
        write(self.vault / 'work' / 'ancient.md', '# 古い案件\n\n- 量子暗号の鍵更新手順は毎週水曜の夜に実施する\n')   # 一番古い更新時刻
        result = self.build()
        self.assertGreater(result['atoms'], memory_compile.MAX_ATOMS)
        found = memory_recall.recall(self.vault, '量子暗号の鍵更新はいつ実施する？')
        self.assertTrue(any('量子暗号の鍵更新手順' in a['text'] and a['file'] == 'work/ancient.md' for a in found), found)
        with mock.patch.dict(os.environ, {'WORK_AGENT_INDEX_DB': '0'}):   # 従来の索引では、この行は落ちていた
            memory_compile.compile_vault(self.vault, TODAY)
            self.assertFalse(any('量子暗号' in a['text'] for a in memory_recall.recall(self.vault, '量子暗号の鍵更新はいつ実施する？')))


class Incremental(Base):
    def parsed(self):
        seen = []
        original = memory_compile.parse_source

        def spy(src, banned):
            seen.append(src.rel)
            return original(src, banned)
        return seen, mock.patch.object(memory_compile, 'parse_source', spy)

    def test_only_changed_files_are_parsed(self):
        self.build()
        seen, patch = self.parsed()
        with patch:
            self.build()
        self.assertEqual(seen, [])
        target = self.vault / 'profile' / 'preferences.md'
        write(target, target.read_text(encoding='utf-8') + '- 新しい好み: 会議の前に資料を配る\n', old=False)
        os.utime(str(target), (OLD + 100, OLD + 100))
        seen, patch = self.parsed()
        with patch:
            self.build()
        self.assertEqual(seen, ['profile/preferences.md'])
        self.assertIn('新しい好み: 会議の前に資料を配る', self.texts("file='profile/preferences.md'"))
        self.assertIn('12時台に会議を入れない', ' '.join(self.texts("file='profile/preferences.md'")))

    def test_same_size_rewrite_with_unchanged_mtime_is_caught_when_racy(self):
        target = self.vault / 'work' / 'racy.md'
        write(target, '# r\n\n- 甲の件は来週に確認する\n', old=False)   # 今書いた（更新時刻が「今」に近い）
        self.build()
        stat = target.stat()
        target.write_bytes('# r\n\n- 乙の件は来週に確認する\n'.encode('utf-8'))   # 同じ大きさ
        os.utime(str(target), ns=(stat.st_atime_ns, stat.st_mtime_ns))
        self.build()
        texts = self.texts("file='work/racy.md'")
        self.assertIn('乙の件は来週に確認する', texts)
        self.assertNotIn('甲の件は来週に確認する', texts)

    def test_deleted_file_atoms_vanish(self):
        write(self.vault / 'work' / 'gone.md', '# 消える\n\n- 稀少な語の行 螺旋階段の点検は金曜\n')
        self.build()
        self.assertTrue(memory_recall.recall(self.vault, '螺旋階段の点検はいつ？'))
        (self.vault / 'work' / 'gone.md').unlink()
        self.build()
        self.assertNotIn('work/gone.md', self.files())
        self.assertEqual(memory_recall.recall(self.vault, '螺旋階段の点検はいつ？'), [])
        with self.db() as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM files WHERE rel='work/gone.md'").fetchone()[0], 0)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM atoms_vocab WHERE term='螺旋'").fetchone()[0], 0)   # 全文の索引からも消えている

    def test_diary_files_enter_and_leave_the_window(self):
        write(self.vault / 'diary' / '2026-11-20.md', '# 2026-11-20\n\n## ログ\n\n- 09:00〜09:30（開発）窓の中の日記の行は索引に入る\n')
        self.build(date(2026, 11, 28))
        self.assertTrue(any('窓の中の日記の行' in t for t in self.texts()))
        self.build(date(2026, 12, 25))   # 31日より後（窓の外）になった
        self.assertFalse(any('窓の中の日記の行' in t for t in self.texts()))
        self.build(date(2026, 11, 28))   # また窓の中
        self.assertTrue(any('窓の中の日記の行' in t for t in self.texts()))

    def test_settings_change_rebuilds_everything(self):
        self.build()
        settings = self.vault / 'settings.md'
        settings.write_text(settings.read_text(encoding='utf-8') + '\n## 機密の扱い（confidentiality）\n\n- 禁止語：会議\n', encoding='utf-8')
        self.build()
        self.assertFalse(any('会議' in t for t in self.texts()))


class Rules(Base):
    def test_supersession_across_files(self):
        write(self.vault / 'decisions' / '2025-01.md', '# decisions 2025-01\n\n- 2025-01-10 [仕事] 古い方針は紙で承認する ^abc123\n- 2025-01-09 [仕事] 別の古い方針は残る（会話）\n')
        write(self.vault / 'decisions' / '2025-02.md', '# decisions 2025-02\n\n- 2025-02-03 [仕事] 新しい方針は電子で承認する（置換: ^abc123）\n')
        self.build()
        texts = self.texts()
        self.assertTrue(any('新しい方針は電子で承認する' in t for t in texts))
        self.assertTrue(any('別の古い方針は残る' in t for t in texts))
        self.assertFalse(any('紙で承認' in a['text'] for a in memory_recall.recall(self.vault, '古い方針は紙で承認する？')), 'a replaced line is not recalled')
        found = memory_recall.recall(self.vault, '新しい方針は電子で承認する？')
        self.assertTrue(any('電子で承認' in a['text'] for a in found))
        # 置き換えた側のファイルを消すと、古い行がまた出る
        (self.vault / 'decisions' / '2025-02.md').unlink()
        self.build()
        self.assertTrue(any('古い方針は紙で承認する' in a['text'] for a in memory_recall.recall(self.vault, '古い方針は紙で承認する？')))

    def test_current_decision_log_supersedes_monthly_line(self):
        write(self.vault / 'decisions' / '2025-03.md', '# decisions 2025-03\n\n- 2025-03-01 [仕事] さらに古い運用は手書きで残す ^def456\n')
        path = self.vault / 'decisions.md'
        write(path, path.read_text(encoding='utf-8') + '- 2026-11-27 [仕事] 手書きをやめて入力に変える（置換: ^def456）\n')
        self.build()
        self.assertFalse(any('さらに古い運用は手書き' in a['text'] for a in memory_recall.recall(self.vault, 'さらに古い運用は手書きで残す？')))
        self.assertTrue(any('手書きをやめて入力に変える' in t for t in self.texts()))

    def test_banned_words_and_banned_paths(self):
        settings = self.vault / 'settings.md'
        settings.write_text(settings.read_text(encoding='utf-8') + '\n## 機密の扱い（confidentiality）\n\n- 禁止語：極秘案件, 山田\n', encoding='utf-8')
        write(self.vault / 'work' / 'a.md', '- 極秘案件の単価は社外に出さない\n- 通常の案件の単価は表にある\n')
        write(self.vault / 'work' / '山田メモ.md', '- 山田の担当範囲は見積まで\n')
        write(self.vault / 'decisions' / '2025-01.md', '- 2025-01-10 [仕事] 極秘案件の発注は止める（会話）\n- 2025-01-11 [仕事] 通常の決定は索引に入る（会話）\n')
        self.build()
        joined = ' '.join(self.texts())
        self.assertNotIn('極秘案件', joined)
        self.assertIn('通常の案件の単価は表にある', joined)
        self.assertIn('通常の決定は索引に入る', joined)
        self.assertNotIn('work/山田メモ.md', self.files())
        # 設定を後から変えても、引く側が今の禁止語で除く
        settings.write_text(settings.read_text(encoding='utf-8').replace('極秘案件, 山田', '極秘案件, 山田, 通常の案件'), encoding='utf-8')
        self.assertFalse(any('通常の案件' in a['text'] for a in memory_recall.recall(self.vault, '通常の案件の単価はどこにある？')))

    def test_context_exclude_folder_stays_out(self):
        settings = self.vault / 'settings.md'
        settings.write_text(settings.read_text(encoding='utf-8') + '\n## 機密の扱い（confidentiality）\n\n- 文脈に入れないフォルダ：private\n', encoding='utf-8')
        write(self.vault / 'private' / 'x.md', '- 非公開フォルダの中の稀少な行 琥珀色の鍵\n')
        write(self.vault / 'work' / 'y.md', '- 公開側の稀少な行 琥珀色の鍵は金庫\n')
        self.build()
        self.assertNotIn('private/x.md', self.files())

    def test_ledger_lines_are_indexed_and_replaced_lines_are_dropped(self):
        import ledger
        first, ident = ledger.format_line('2026-11-20', '09:00', 'decision', '[仕事] 週次の定例は火曜の午前に変更する')
        second, _ = ledger.format_line('2026-11-21', '09:00', 'decision', '[仕事] 週次の定例は水曜に戻す（置換: ^%s）' % ident)
        write(self.vault / 'ledger' / '2026-11' / 'pc-a.md', '# ledger\n\n%s\n%s\n' % (first, second), old=False)
        self.build()
        self.assertEqual(set(self.files()) & {'ledger/2026-11/pc-a.md'}, {'ledger/2026-11/pc-a.md'})
        found = memory_recall.recall(self.vault, '週次の定例はいつ？')
        self.assertTrue(any('水曜に戻す' in a['text'] for a in found), found)
        self.assertFalse(any('火曜の午前に変更' in a['text'] for a in found), found)


class Resilience(Base):
    def test_fts_unavailable_falls_back_to_postings(self):
        with mock.patch.object(recall_index, '_create_fts', side_effect=sqlite3.OperationalError('no such module: fts5')):
            self.build()
        with self.db() as conn:
            self.assertEqual(conn.execute("SELECT value FROM meta WHERE key='fts'").fetchone()[0], '0')
            self.assertGreater(conn.execute('SELECT COUNT(*) FROM postings').fetchone()[0], 0)
        found = memory_recall.recall(self.vault, RELATED)
        self.assertTrue(any('12時台に会議を入れない' in a['text'] for a in found), found)
        # 差分更新と削除も postings で動く
        write(self.vault / 'work' / 'p.md', '- 臨時の稀少な行 紫陽花の剪定は六月\n')
        self.build()
        self.assertTrue(memory_recall.recall(self.vault, '紫陽花の剪定はいつ？'))
        (self.vault / 'work' / 'p.md').unlink()
        self.build()
        self.assertEqual(memory_recall.recall(self.vault, '紫陽花の剪定はいつ？'), [])

    def test_corrupt_database_is_rebuilt(self):
        self.build()
        path = recall_index.db_path(self.vault)
        path.write_bytes(b'garbage' * 100)
        for suffix in ('-wal', '-shm'):
            try:
                os.remove(str(path) + suffix)
            except OSError:
                pass
        self.assertEqual(memory_recall.recall(self.vault, RELATED), [])   # 引く側は作り直さず、黙って何も出さない
        self.build()
        self.assertTrue(memory_recall.recall(self.vault, RELATED))

    def test_schema_version_mismatch_is_rebuilt(self):
        self.build()
        conn = self.db()   # 開いたまま作り直す（Windows ではファイルを消せない。中の表を消して作り直す）
        conn.execute("UPDATE meta SET value='0' WHERE key='schema'")
        conn.commit()
        self.assertIsNone(recall_index.Reader.open(self.vault))
        seen = []
        original = memory_compile.parse_source
        with mock.patch.object(memory_compile, 'parse_source', lambda src, banned: seen.append(src.rel) or original(src, banned)):
            self.build()
        self.assertGreater(len(seen), 5)   # 全部読み直した
        reader = recall_index.Reader.open(self.vault)
        self.assertIsNotNone(reader)
        reader.close()

    def test_unfinished_database_is_not_used(self):
        self.build()
        with self.db() as conn:
            conn.execute("UPDATE meta SET value='0' WHERE key='complete'")
            conn.commit()
        self.assertIsNone(recall_index.Reader.open(self.vault))

    def test_recall_falls_back_to_index_json_when_no_database(self):
        with mock.patch.dict(os.environ, {'WORK_AGENT_INDEX_DB': '0'}):
            memory_compile.compile_vault(self.vault, TODAY)
        self.assertFalse(recall_index.db_path(self.vault).exists())
        self.assertTrue(memory_recall.recall(self.vault, RELATED))   # DB 無効でない（既定）でも、DB が無ければ index.json

    def test_recall_never_builds(self):
        memory_recall.recall(self.vault, RELATED)
        self.assertFalse(recall_index.db_path(self.vault).exists())
        self.assertFalse(self.index_dir.exists())

    def test_busy_lock_reports_instead_of_raising(self):
        import file_lock
        lock = self.vault / '.agent' / 'build.lock'
        with file_lock.file_lock(lock):
            result = memory_compile.compile_vault(self.vault, TODAY)
        self.assertEqual(result['ok'], False)


class SameOutput(Base):
    def test_hook_context_equals_the_index_json_output(self):
        self.build()
        for prompt in (RELATED, 'Pythonのデコレータを説明して', '昼の会議の入れ方を決めた経緯は？'):
            with self.subTest(prompt=prompt):
                db_atoms = memory_recall.recall(self.vault, prompt)
                with mock.patch.dict(os.environ, {'WORK_AGENT_INDEX_DB': '0'}):
                    memory_compile.compile_vault(self.vault, TODAY)
                    json_atoms = memory_recall.recall(self.vault, prompt)
                    json_context = memory_recall.context_text(json_atoms)
                self.build()
                self.assertEqual([(a['file'], a['text']) for a in db_atoms], [(a['file'], a['text']) for a in json_atoms])
                self.assertEqual(memory_recall.context_text(db_atoms), json_context)
                self.assertTrue(set(db_atoms[0]) == set(json_atoms[0])) if db_atoms else None

    def test_output_format(self):
        self.build()
        payload = {'hook_event_name': 'UserPromptSubmit', 'prompt': RELATED}
        with mock.patch.dict(os.environ, {'WORK_AGENT_VAULT': str(self.vault)}):
            text = memory_recall.build_context(RELATED)
        self.assertTrue(text.startswith(memory_recall.HEADER))
        self.assertIn('- ', text)
        self.assertIn('12時台に会議を入れない', text)
        self.assertEqual(memory_recall.output_json(text)['hookSpecificOutput']['hookEventName'], 'UserPromptSubmit')
        self.assertIsInstance(payload, dict)


class Background(Base):
    def setUp(self):
        super().setUp()
        patcher = mock.patch.dict(os.environ, {'WORK_AGENT_INDEX_SPAWN': '1'})
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_spawns_only_when_missing_or_older_than_the_vault(self):
        with mock.patch.object(recall_index, 'spawn_build', return_value=True) as spawn:
            self.assertTrue(recall_index.ensure_built_in_background(self.vault))   # 無い
            self.assertEqual(spawn.call_count, 1)
            self.build()
            spawn.reset_mock()
            self.assertFalse(recall_index.ensure_built_in_background(self.vault))   # 最新
            spawn.assert_not_called()
            future = Path(self.vault / 'decisions.md')
            os.utime(str(future), None)   # 決定ログが、索引を作った後に更新された
            os.utime(str(self.vault / 'diary'), None)
            self.assertTrue(recall_index.ensure_built_in_background(self.vault))
            self.assertEqual(spawn.call_count, 1)

    def test_switch_off_by_environment(self):
        with mock.patch.dict(os.environ, {'WORK_AGENT_INDEX_SPAWN': '0'}), mock.patch.object(recall_index, 'spawn_build') as spawn:
            self.assertFalse(recall_index.ensure_built_in_background(self.vault))
            spawn.assert_not_called()
        with mock.patch.dict(os.environ, {'WORK_AGENT_INDEX_DB': '0'}), mock.patch.object(recall_index, 'spawn_build') as spawn:
            self.assertFalse(recall_index.ensure_built_in_background(self.vault))
            spawn.assert_not_called()

    def test_spawn_is_rate_limited_and_never_raises(self):
        with mock.patch('subprocess.Popen') as popen:
            self.assertTrue(recall_index.spawn_build(self.vault))
            self.assertFalse(recall_index.spawn_build(self.vault))   # 直後は起動しない
            self.assertEqual(popen.call_count, 1)
            command = popen.call_args[0][0]
            self.assertIn('memory_compile.py', command[-3])
            self.assertEqual(command[-2:], ['--vault', str(self.vault)])
        os.remove(str(recall_index.db_path(self.vault).with_suffix('.building')))
        with mock.patch('subprocess.Popen', side_effect=OSError('x')):
            self.assertFalse(recall_index.spawn_build(self.vault))

    def test_session_start_component_adds_no_text_and_never_fails(self):
        with mock.patch.dict(os.environ, {'WORK_AGENT_VAULT': str(self.vault)}), \
                mock.patch.object(recall_index, 'spawn_build', return_value=True) as spawn:
            ctx = hook.Context('session-start', 'claude-code', 'claude', {'hook_event_name': 'SessionStart', 'source': 'startup'})
            self.assertIsNone(hook.run_index(ctx))
            self.assertEqual(spawn.call_count, 1)
            spawn.reset_mock()
            ctx = hook.Context('session-start', 'claude-code', 'claude', {'hook_event_name': 'SessionStart', 'source': 'clear'})
            self.assertIsNone(hook.run_index(ctx))
            spawn.assert_not_called()
        with mock.patch.dict(os.environ, {'WORK_AGENT_VAULT': str(self.vault)}), mock.patch.object(recall_index, 'needs_build', side_effect=RuntimeError('x')):
            ctx = hook.Context('session-start', 'claude-code', 'claude', {'hook_event_name': 'SessionStart', 'source': 'startup'})
            self.assertIsNone(hook.run_index(ctx))


if __name__ == '__main__':
    unittest.main()
