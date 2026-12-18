"""memory_recall.py の「似た行のまとまり」（数字だけが違う似た行を1行にまとめ、新しい行を出す）の確認。SQLite の経路と index.json の経路の両方（標準ライブラリだけ）。"""
import os
import shutil
import sys
import tempfile
import time
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
SAMPLE = ROOT / 'examples' / 'sample-vault'
sys.path.insert(0, str(ROOT / 'scripts'))

import helpers  # noqa: E402,F401
import memory_compile  # noqa: E402
import memory_recall  # noqa: E402

TODAY = date(2026, 11, 28)
DAY = 86400
BASE = 1_700_000_000   # 2023-11 ごろ
UNRELATED = 'Pythonのデコレータを説明して'


def put(vault, rel, text, mtime):
    path = vault / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode('utf-8'))
    os.utime(str(path), (mtime, mtime))


class ShapeAndGroups(unittest.TestCase):
    def test_shape_replaces_digit_runs(self):
        a = memory_recall.shape_of('取引先 北星精機 の見積は 税抜 482万円 で 3月末 に確定')
        b = memory_recall.shape_of('取引先 北星精機 の見積は 税抜 ９９万円 で 12月末  に確定')
        self.assertEqual(a, b)
        self.assertEqual(memory_recall.shape_of('会議は 10:30 から 2026-12-01 まで 0.8% '), '会議は # から # まで #%')
        self.assertEqual(memory_recall.shape_of('会議は 10:30 から 2026-12-01 まで 0.8% '), memory_recall.shape_of('会議は 9:05 から 1999/1/2 まで 12.5% '))
        self.assertNotEqual(memory_recall.shape_of('北星精機 の見積は 482万円'), memory_recall.shape_of('東洋電機 の見積は 482万円'))

    def test_jaccard_groups_lines_with_different_shapes(self):
        base = set('aa bb cc dd ee ff gg hh ii jj'.split())
        near = (base - {'jj'}) | {'kk'}          # 共通9・和11 → 0.818
        far = set('aa bb cc dd ee ff mm nn oo pp'.split())   # base と共通6・和14、near と共通6・和14
        groups = memory_recall.group_members([('s1', frozenset(base)), ('s2', frozenset(near)), ('s3', frozenset(far)), ('s4', frozenset({'zz', 'yy'}))])
        self.assertEqual(sorted(sorted(g) for g in groups), [[0, 1], [2], [3]])
        same_shape = memory_recall.group_members([('s', frozenset({'a1'})), ('s', frozenset({'b1'}))])
        self.assertEqual(same_shape, [[0, 1]])

    def test_digit_only_terms_do_not_count_for_jaccard(self):
        self.assertEqual(memory_recall.group_terms({'482', '万円', 'ab'}), frozenset({'万円', 'ab'}))


class Groups(unittest.TestCase):
    """index_db=True: SQLite の経路 / False: index.json の経路。"""
    index_db = True

    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.vault = Path(self.folder.name) / 'vault'
        shutil.copytree(str(SAMPLE), str(self.vault))
        for path in self.vault.rglob('*'):
            if path.is_file():
                os.utime(str(path), (BASE - 400 * DAY, BASE - 400 * DAY))
        env = {'WORK_AGENT_INDEX_DIR': str(Path(self.folder.name) / 'index'), 'WORK_AGENT_INDEX_DB': '1' if self.index_db else '0'}
        patcher = mock.patch.dict(os.environ, env)
        patcher.start()
        self.addCleanup(patcher.stop)

    def build(self):
        self.assertTrue(memory_compile.compile_vault(self.vault, TODAY)['ok'])

    def client_lines(self, client, amounts, newest='last'):
        """同じ型で数字だけが違う行を、別々のファイルに（更新時刻は後のものほど新しい）。"""
        for number, amount in enumerate(amounts):
            put(self.vault, 'work/%s/n%d.md' % (client, number),
                '# %s\n\n- 取引先 %s の見積は 税抜 %d万円 で %d月末 に確定\n' % (client, client, amount, number + 3), BASE + number * 30 * DAY)

    def test_near_duplicates_collapse_and_newest_wins(self):
        self.client_lines('北星精機', [482, 395, 1270, 88])
        self.build()
        found = memory_recall.recall(self.vault, '北星精機の見積っていくらで決まったっけ？')
        self.assertEqual(len(found), 1, [a['text'] for a in found])
        self.assertEqual(found[0]['file'], 'work/北星精機/n3.md')
        self.assertIn('88万円', found[0]['text'])
        self.assertEqual(found[0]['similar'], 4)

    def test_three_groups_fill_three_slots(self):
        for client in ('北星精機', '東洋電機', '三和商事', '大和工業'):
            self.client_lines(client, [100, 200, 300])
        self.build()
        found = memory_recall.recall(self.vault, '北星精機と東洋電機と三和商事の見積はいくらだった？')
        self.assertEqual(len(found), 3, [a['text'] for a in found])
        self.assertEqual(sorted(a['file'] for a in found), ['work/三和商事/n2.md', 'work/北星精機/n2.md', 'work/東洋電機/n2.md'])
        self.assertTrue(all(a['similar'] == 3 for a in found))

    def test_single_line_has_similar_one(self):
        self.client_lines('湊商事', [700])
        self.build()
        found = memory_recall.recall(self.vault, '湊商事の見積はいくらで確定？')
        self.assertEqual([a['similar'] for a in found], [1])

    def test_decision_beats_theme_on_same_day(self):
        stamp = BASE + 10 * DAY
        day = time.strftime('%Y-%m-%d', time.localtime(stamp))
        put(self.vault, 'work/南風物産/n0.md', '# 南風物産\n\n- 南風物産 との定例は 隔週木曜15時 に固定して 議事録は 翌日まで に共有する\n', stamp)
        decisions = self.vault / 'decisions.md'
        old = decisions.read_text(encoding='utf-8') if decisions.is_file() else '# 決定ログ\n\n'
        put(self.vault, 'decisions.md', old + '- %s [仕事] 南風物産 との定例は 隔週木曜15時 に固定して 議事録は 翌日まで に共有する（会話）\n' % day, stamp - 5 * DAY)
        self.build()
        found = memory_recall.recall(self.vault, '南風物産との定例っていつだっけ')
        self.assertEqual(len(found), 1, [(a['file'], a['text']) for a in found])
        self.assertEqual(found[0]['similar'], 2)
        self.assertEqual(found[0]['file'], 'decisions.md')

    def test_newer_theme_line_beats_older_decision(self):
        put(self.vault, 'work/南風物産/n0.md', '# 南風物産\n\n- 南風物産 との定例は 隔週木曜9時 に固定して 議事録は 翌日まで に共有する\n', BASE + 400 * DAY)
        decisions = self.vault / 'decisions.md'
        old = decisions.read_text(encoding='utf-8') if decisions.is_file() else '# 決定ログ\n\n'
        put(self.vault, 'decisions.md', old + '- 2023-01-05 [仕事] 南風物産 との定例は 隔週木曜15時 に固定して 議事録は 翌日まで に共有する（会話）\n', BASE)
        self.build()
        found = memory_recall.recall(self.vault, '南風物産との定例っていつだっけ')
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0]['file'], 'work/南風物産/n0.md')

    def test_removed_newest_member_is_not_the_representative(self):
        self.client_lines('北星精機', [482, 395, 1270])
        self.build()
        (self.vault / 'work' / '北星精機' / 'n2.md').unlink()   # 索引のあとで消えた（still_there が通らない）
        found = memory_recall.recall(self.vault, '北星精機の見積っていくらで決まったっけ？')
        self.assertEqual([a['file'] for a in found], ['work/北星精機/n1.md'])
        self.assertEqual(found[0]['similar'], 2)
        for number in (0, 1):
            (self.vault / 'work' / '北星精機' / ('n%d.md' % number)).unlink()
        self.assertEqual(memory_recall.recall(self.vault, '北星精機の見積っていくらで決まったっけ？'), [])

    def test_banned_newest_member_is_not_shown_or_counted(self):
        self.client_lines('北星精機', [482, 395, 1270])
        put(self.vault, 'work/北星精機/n2.md', '# 北星精機\n\n- 取引先 北星精機 の見積は 税抜 1270万円 で 5月末 に確定（社外秘）\n', BASE + 90 * DAY)
        self.build()
        with mock.patch.object(memory_recall.vault_settings, 'load', return_value={'banned': ['社外秘'], 'context_exclude': []}):
            found = memory_recall.recall(self.vault, '北星精機の見積っていくらで決まったっけ？')
        self.assertEqual([a['file'] for a in found], ['work/北星精機/n1.md'])
        self.assertEqual(found[0]['similar'], 2)

    def test_chit_chat_still_injects_nothing(self):
        self.client_lines('北星精機', [482, 395, 1270])
        self.build()
        for prompt in (UNRELATED, '今日のランチどこがいい？', 'ありがとう', 'おすすめの小説ある？', 'How does git rebase work?'):
            with self.subTest(prompt=prompt):
                self.assertEqual(memory_recall.recall(self.vault, prompt), [])

    def test_hook_text_adds_note_only_for_similar(self):
        self.client_lines('北星精機', [482, 395])
        self.build()
        found = memory_recall.recall(self.vault, '北星精機の見積っていくらで決まったっけ？')
        self.assertEqual(found[0]['similar'], 2)
        self.assertIn('（似た記憶がほかに 1 件。値が違うかもしれないので、必要なら元のファイルで確かめる）', memory_recall.context_text(found))


    def test_rare_term_bonus_reorders_groups(self):
        idf = {'aa': 1.0, 'bb': 2.0, 'cc': 3.0, 'dd': 9.0}
        self.assertEqual(memory_recall.rare_set(idf), frozenset({'cc', 'dd'}))
        self.assertEqual(memory_recall.rare_set({'aa': 2.0, 'bb': 2.0}), frozenset())
        self.assertEqual(memory_recall.rare_set({}), frozenset())


class SimilarNote(unittest.TestCase):
    NOTE = '（似た記憶がほかに %d 件。値が違うかもしれないので、必要なら元のファイルで確かめる）'

    def test_no_note_without_similar(self):
        for extra in ({}, {'similar': 1}, {'similar': 0}, {'similar': None}):
            atom = dict({'text': '見積は税抜482万円', 'file': 'a.md'}, **extra)
            self.assertEqual(memory_recall.similar_note(atom), '')
            self.assertNotIn('似た記憶', memory_recall.context_text([atom]))

    def test_note_counts_others(self):
        for similar in (2, 3, 7):
            atom = {'text': '見積は税抜482万円', 'file': 'a.md', 'similar': similar}
            text = memory_recall.context_text([atom])
            self.assertIn('（a.md）' + self.NOTE % (similar - 1), text)

    def test_note_is_never_cut_and_cap_holds(self):
        atoms = [{'text': 'あ' * 300 + str(i), 'file': 'f%d.md' % i, 'similar': 4} for i in range(5)]
        text = memory_recall.context_text(atoms)
        body = [l for l in text.splitlines() if l.startswith('- ')]
        self.assertTrue(body)
        for line in body:
            self.assertTrue(line.endswith(self.NOTE % 3), line)
            self.assertIn('…', line)   # 切られるのは記憶の文だけ
        self.assertLess(len(body), len(atoms))   # 注記の分も上限に入るので、入る行が減る
        self.assertLessEqual(sum(len(l) + 1 for l in body), memory_recall.TOTAL_CAP)


class GroupsJson(Groups):
    index_db = False


if __name__ == '__main__':
    unittest.main()
