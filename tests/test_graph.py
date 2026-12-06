"""graph.json・map.md（vault_graph.py）と、先回りの関連の1行・boot.md の案内の確認（標準ライブラリだけ）。"""
import json
import shutil
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'scripts'))

import memory_boot  # noqa: E402
import memory_compile  # noqa: E402
import memory_recall  # noqa: E402
import vault_graph  # noqa: E402

TODAY = date(2026, 11, 28)
SAMPLE = ROOT / 'examples' / 'sample-vault'


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode('utf-8'))


class Base(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.vault = Path(self.folder.name) / 'vault'
        self.vault.mkdir()
        write(self.vault / 'settings.md', '# 設定\n')

    def build(self):
        result = memory_compile.compile_vault(self.vault, TODAY)
        self.assertTrue(result['ok'], result)
        return result

    def graph(self):
        return json.loads((self.vault / '.agent' / 'build' / 'graph.json').read_text(encoding='utf-8'))

    def edges(self):
        return set((e['src'], e['rel'], e['dst'], e['from']) for e in self.graph()['edges'])


class Edges(Base):
    def test_front_matter_edges_and_entities(self):
        write(self.vault / 'work' / 'a.md', '---\ntype: project\nstatus: active\naliases: [エー]\nrelated:\n  part_of: work/b.md\n  involves: [profile/p.md, work/missing.md]\n---\n# 案件A\n\n- 範囲を先に決める方針にしている\n')
        write(self.vault / 'work' / 'b.md', '# 親の案件\n\n- 親の案件の説明の行です\n')
        write(self.vault / 'profile' / 'p.md', '# 田中さん\n\n- 連絡はメールで受ける人です\n')
        self.build()
        graph = self.graph()
        self.assertEqual(graph['version'], vault_graph.GRAPH_VERSION)
        self.assertEqual(self.edges(), {('work/a.md', 'part_of', 'work/b.md', 'front_matter'),
                                        ('work/a.md', 'involves', 'profile/p.md', 'front_matter')})
        self.assertEqual(graph['dangling'], 1)
        a = [e for e in graph['entities'] if e['path'] == 'work/a.md'][0]
        self.assertEqual((a['title'], a['type'], a['status'], a['aliases'], a['inferred']), ('案件A', 'project', 'active', ['エー'], False))
        b = [e for e in graph['entities'] if e['path'] == 'work/b.md'][0]
        self.assertTrue(b['inferred'])

    def test_body_markdown_links(self):
        write(self.vault / 'work' / 'a.md', '# A\n\n- [同じ階層](b.md#x) と [親](../research/r.md) と [外](../../out.md) と [無い](none.md)\n- [web](https://example.com/x.md) [ページ内](#top) [画像](pic.png) `[コード](b.md)`\n')
        write(self.vault / 'work' / 'b.md', '# B\n\n- 本文の行です、ここに説明がある\n')
        write(self.vault / 'research' / 'r.md', '# R\n\n- 調べものの行です、ここに説明がある\n')
        self.build()
        self.assertEqual(self.edges(), {('work/a.md', 'see_also', 'work/b.md', 'body_link'),
                                        ('work/a.md', 'see_also', 'research/r.md', 'body_link')})
        self.assertGreaterEqual(self.graph()['dangling'], 1)

    def test_wikilinks_by_stem_and_alias_and_ambiguity(self):
        write(self.vault / 'work' / 'a.md', '# A\n\n- [[beta]] と [[ガンマ]] と [[dup]] と [[nothing]]\n')
        write(self.vault / 'work' / 'beta.md', '# B\n\n- 本文の行です、ここに説明がある\n')
        write(self.vault / 'work' / 'c.md', '---\naliases: [ガンマ]\n---\n# C\n\n- 本文の行です、ここに説明がある\n')
        write(self.vault / 'work' / 'dup.md', '# D1\n\n- 本文の行です、ここに説明がある\n')
        write(self.vault / 'research' / 'dup.md', '# D2\n\n- 本文の行です、ここに説明がある\n')
        self.build()
        self.assertEqual(self.edges(), {('work/a.md', 'see_also', 'work/beta.md', 'body_link'),
                                        ('work/a.md', 'see_also', 'work/c.md', 'body_link')})

    def test_duplicates_are_merged_and_front_matter_wins(self):
        write(self.vault / 'work' / 'a.md', '---\nrelated:\n  see_also: work/b.md\n---\n# A\n\n- [b](b.md) [b](b.md) [[b]]\n')
        write(self.vault / 'work' / 'b.md', '# B\n\n- 本文の行です、ここに説明がある\n')
        self.build()
        self.assertEqual(self.edges(), {('work/a.md', 'see_also', 'work/b.md', 'front_matter')})

    def test_banned_words_are_excluded(self):
        write(self.vault / 'settings.md', '# 設定\n\n## 機密の扱い（confidentiality）\n\n- 禁止語：秘密案件\n')
        write(self.vault / 'work' / 'a.md', '# A\n\n- [秘](secret.md) [b](b.md) の行です、ここに説明\n')
        write(self.vault / 'work' / 'secret.md', '# 秘密案件の話\n\n- 本文の行です、ここに説明がある\n')
        write(self.vault / 'work' / 'b.md', '# B\n\n- 本文の行です、ここに説明がある\n')
        self.build()
        text = (self.vault / '.agent' / 'build' / 'graph.json').read_text(encoding='utf-8')
        self.assertNotIn('秘密案件', text)
        self.assertNotIn('secret.md', text)
        self.assertEqual(self.edges(), {('work/a.md', 'see_also', 'work/b.md', 'body_link')})
        self.assertNotIn('秘密案件', (self.vault / '.agent' / 'build' / 'map.md').read_text(encoding='utf-8'))

    def test_unchanged_content_is_not_rewritten(self):
        write(self.vault / 'work' / 'a.md', '# A\n\n- [b](b.md) の行です、ここに説明がある\n')
        write(self.vault / 'work' / 'b.md', '# B\n\n- 本文の行です、ここに説明がある\n')
        first = self.build()
        self.assertTrue(first['graph_written'] and first['map_written'])
        build = self.vault / '.agent' / 'build'
        before = [(build / n).stat().st_mtime_ns for n in ('graph.json', 'map.md')]
        second = self.build()
        self.assertFalse(second['graph_written'] or second['map_written'])
        self.assertEqual(before, [(build / n).stat().st_mtime_ns for n in ('graph.json', 'map.md')])

    def test_link_change_is_picked_up_through_cache(self):
        write(self.vault / 'work' / 'a.md', '# A\n\n- 本文の行です、ここに説明がある\n')
        write(self.vault / 'work' / 'b.md', '# B\n\n- 本文の行です、ここに説明がある\n')
        self.build()
        self.assertEqual(self.edges(), set())
        write(self.vault / 'work' / 'a.md', '# A\n\n- [b](b.md) の行です、ここに説明がある\n')
        self.build()
        self.assertEqual(len(self.edges()), 1)


class MapFile(Base):
    def test_sections_inferred_mark_relations_and_order(self):
        write(self.vault / 'work' / 'a.md', '---\ntype: project\nstatus: active\nrelated:\n  involves: profile/p.md\n---\n# 案件A\n\n- 本文の行です、ここに説明がある\n')
        write(self.vault / 'profile' / 'p.md', '# 田中さん\n\n- 本文の行です、ここに説明がある\n')
        write(self.vault / 'research' / 'z.md', '---\ntype: gizmo\n---\n# 変な種類\n\n- 本文の行です、ここに説明がある\n')
        self.build()
        text = (self.vault / '.agent' / 'build' / 'map.md').read_text(encoding='utf-8')
        self.assertIn('自動で作られる', text.split('\n', 3)[2])
        self.assertIn('## 人（person）', text)
        self.assertIn('## 案件（project）', text)
        self.assertIn('- 案件A — work/a.md（状態: active）\n  関係: 関わる人→田中さん', text)
        self.assertIn('- 田中さん — profile/p.md（推測）', text)
        self.assertLess(text.index('## 人（person）'), text.index('## 案件（project）'))
        self.assertLess(text.index('## 案件（project）'), text.index('## gizmo'))

    def test_cap_and_omitted_line(self):
        for n in range(120):
            write(self.vault / 'work' / ('f%03d.md' % n), '# 長い題名のファイル %03d あいうえおかきくけこさしすせそ\n\n- 本文の行です、ここに説明がある %d\n' % (n, n))
        self.build()
        text = (self.vault / '.agent' / 'build' / 'map.md').read_text(encoding='utf-8')
        self.assertLessEqual(len(text), vault_graph.MAP_CAP)
        self.assertTrue(text.rstrip('\n').endswith(memory_boot.DATA_END))
        last = text.rstrip('\n').split('\n')[-2]
        self.assertRegex(last, r'^…ほか \d+ 件は省きました')


class Recall(Base):
    def setUp(self):
        Base.setUp(self)
        shutil.rmtree(str(self.vault))
        shutil.copytree(str(SAMPLE), str(self.vault))

    def hit_file(self):
        found = memory_recall.recall(self.vault, '昼に会議入れていい？')
        self.assertTrue(found)
        return found[0]['file']

    def test_related_line_is_added_and_within_cap(self):
        self.build()
        hit = self.hit_file()
        other = 'research/graph-neighbor.md'
        write(self.vault / other, '# 隣のメモ\n\n- 関係のある別の話題のメモです\n')
        text = (self.vault / hit).read_text(encoding='utf-8')
        write(self.vault / hit, '---\nrelated:\n  see_also: %s\n---\n%s' % (other, text))
        self.build()
        atoms, index = memory_recall.recall_with_index(self.vault, '昼に会議入れていい？')
        line = memory_recall.related_line(self.vault, index, atoms)
        self.assertTrue(line.startswith('関連: '), line)
        self.assertIn('隣のメモ（参照）', line)
        context = memory_recall.context_text(atoms, None, line)
        self.assertTrue(context.endswith(line + '\n' + memory_boot.DATA_END))   # 関連の行も、データの囲みの中
        self.assertLessEqual(len(context), memory_recall.TOTAL_CAP + len(memory_recall.HEADER) + len(memory_boot.wrap_data('')))
        self.assertEqual(context.count('関連: '), 1)

    def test_related_line_dropped_when_it_would_not_fit(self):
        atoms = [{'text': 'あ' * 200, 'file': 'x.md'}] * 3
        context = memory_recall.context_text(atoms, None, '関連: ' + 'い' * 100)
        self.assertNotIn('関連: ', context)

    def test_missing_or_corrupt_or_stale_graph_is_harmless(self):
        self.build()
        hit = self.hit_file()
        path = self.vault / '.agent' / 'build' / 'graph.json'
        atoms, index = memory_recall.recall_with_index(self.vault, '昼に会議入れていい？')
        path.write_text('{ broken', encoding='utf-8')
        self.assertEqual(memory_recall.related_line(self.vault, index, atoms), '')
        path.unlink()
        self.assertEqual(memory_recall.related_line(self.vault, index, atoms), '')
        self.assertTrue(memory_recall.context_text(atoms, None, ''))
        self.assertEqual(memory_recall.related_line(self.vault, None, atoms), '')
        self.assertEqual(memory_recall.related_line(self.vault, {'fingerprint': 'x'}, []), '')

    def test_stale_graph_fingerprint_is_not_used(self):
        self.build()
        hit = self.hit_file()
        write(self.vault / 'research' / 'n.md', '# 隣\n\n- 関係のある別の話題のメモです\n')
        text = (self.vault / hit).read_text(encoding='utf-8')
        write(self.vault / hit, '---\nrelated:\n  see_also: research/n.md\n---\n%s' % text)
        self.build()
        atoms, index = memory_recall.recall_with_index(self.vault, '昼に会議入れていい？')
        self.assertTrue(memory_recall.related_line(self.vault, index, atoms))
        self.assertEqual(memory_recall.related_line(self.vault, dict(index, fingerprint='old'), atoms), '')


class Boot(Base):
    def test_boot_mentions_map_only_when_it_exists(self):
        write(self.vault / 'work' / 'a.md', '# A\n\n- 本文の行です、ここに説明がある\n')
        self.assertNotIn('map.md', memory_boot.boot_file_text(self.vault, TODAY))
        self.build()
        text = memory_boot.boot_file_text(self.vault, TODAY)
        self.assertIn('.agent/build/map.md', text)
        self.assertIn(memory_boot.AUTO_MARK, text.split('\n', 1)[0])


if __name__ == '__main__':
    unittest.main()
