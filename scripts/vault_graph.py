"""記憶の関係の地図: テーマ別ファイルの種類・関係（冒頭の枠）と本文のリンクから、graph.json（機械用）と map.md（人用）を作る共通モジュール。標準ライブラリだけ（Python 3.9 互換）。

- graph.json: entities（ファイルごとの題名・種類・状態・別名）と edges（src・rel・dst・from）。from は front_matter（冒頭の枠の related）か body_link（本文のリンク）。
  本文のリンクは、Markdown のリンク `[文](相対パス.md)`（そのファイルのフォルダからの相対。記憶フォルダの中の既存の .md だけ）と `[[名前]]`（ファイル名の幹・別名で、1つに決まるときだけ）。どちらも rel は see_also。
  行き先が無い関係は捨てて、数だけ dangling に残す。禁止語を含む題名・パス・別名のファイルは入れない。
- map.md: 種類ごとの一覧と関係（スマホ・claude.ai の入口が読む。約 MAP_CAP 文字まで）。
- どちらも作り物。いつでも消して作り直せる。読み取り・組み立てだけで、書くのは memory_compile.py。
"""
import json
import posixpath
import re
import unicodedata
from urllib.parse import unquote

import vault_frontmatter
import vault_names
import vault_settings

GRAPH_VERSION = 1
GRAPH_NAME = 'graph.json'
MAP_NAME = 'map.md'
MAX_ENTITIES = 3000
MAX_EDGES = 6000
MAX_LINKS_PER_FILE = 100
MAP_CAP = 6000
HEAD_LINES = 4              # map_text の先頭の見出しと説明の行数（データの囲みの外）
MAP_RELATIONS = 3          # map.md の1項目に書く関係の数の上限
TITLE_CAP = 80
TITLE_READ_CAP = 400        # 題名を読む長さ（禁止語は、80字に切る前の題名で調べる。切れ目をまたぐ語を逃さないため）

MD_LINK = re.compile(r'(?<!!)\[[^\]]*\]\(\s*<?([^)\s>]+)>?(?:\s+"[^"]*")?\s*\)')
WIKI_LINK = re.compile(r'\[\[([^\]\|#]+)(?:[#|][^\]]*)?\]\]')
HEADING = re.compile(r'^#\s+(.+?)\s*#*\s*$')
INLINE_CODE = re.compile(r'`[^`\n]*`')
MD_TEXT = re.compile(r'\[([^\]]*)\]\([^)]*\)')
SCHEME = re.compile(r'^[A-Za-z][A-Za-z0-9+.\-]*:')
FENCE = re.compile(r'^\s*(```|~~~)')

TYPE_LABELS = {'person': '人', 'preference': '好み', 'project': '案件', 'topic': '話題', 'decision': '決定',
               'event': '出来事', 'source': '資料', 'private': '私的'}
REL_LABELS = {'part_of': '一部', 'involves': '関わる人', 'about': '話題', 'decided_in': '決めた場', 'replaces': '置き換え', 'see_also': '参照'}
INVERSE_LABELS = {'part_of': '含む', 'involves': '関わる先', 'about': '言及元', 'decided_in': '決めた事柄', 'replaces': '置換先', 'see_also': '参照元'}


def extract_links(text):
    """本文から (題名, Markdown リンクの行き先の一覧, [[名前]] の一覧)。コードの中は見ない。例外は出さない。"""
    title, targets, names = '', [], []
    try:
        fenced = False
        for line in (text or '').replace('\r\n', '\n').split('\n'):
            if FENCE.match(line):
                fenced = not fenced
                continue
            if fenced:
                continue
            if not title:
                match = HEADING.match(line)
                if match:
                    title = ' '.join(MD_TEXT.sub(r'\1', match.group(1)).split())[:TITLE_READ_CAP]
            plain = INLINE_CODE.sub(' ', line)
            for found in MD_LINK.findall(plain):
                if found not in targets and len(targets) < MAX_LINKS_PER_FILE:
                    targets.append(found)
            for found in WIKI_LINK.findall(plain):
                found = found.strip()
                if found and found not in names and len(names) < MAX_LINKS_PER_FILE:
                    names.append(found)
    except Exception:
        pass
    return title, targets, names


def _norm(name):
    name = unicodedata.normalize('NFKC', name or '').strip().casefold()
    return name[:-3] if name.endswith('.md') else name


def resolve_md(src, target, known):
    """src のファイルからの相対の Markdown リンクの行き先 → 記憶フォルダ基準のパス。使えない（外部・アンカーだけ・外へ出る・.md でない）ときは None。"""
    value = unquote(target.strip()).replace('\\', '/')
    value = value.split('#', 1)[0].split('?', 1)[0]
    if not value or value.startswith('/') or SCHEME.match(value) or not value.lower().endswith('.md'):
        return None
    joined = posixpath.normpath(posixpath.join(posixpath.dirname(src), value))
    if joined in ('.', '..') or joined.startswith('../') or joined.startswith('/'):
        return None
    return joined


def build_graph(records, banned, fingerprint, generated):
    """records: [(相対パス, {'f': 冒頭の枠から読んだ情報, 'g': [題名, [リンクの行き先], [[名前]]]})]。{version, generated, fingerprint, entities, edges, dangling}。"""
    def bad(value):
        return bool(banned and value and vault_settings.find_words(value, banned))
    entities, links = {}, {}
    for rel, info in sorted(records, key=lambda r: r[0].split('/')):
        meta, found = info.get('f') or {}, info.get('g') or ['', [], []]
        title = found[0] or rel.rsplit('/', 1)[-1][:-3]
        banned_title = bad(title) or (len(found) > 3 and bool(found[3]))       # 切る前の題名で調べる（TITLE_CAP の切れ目で禁止語が壊れて、すり抜けないように）
        title = title[:TITLE_CAP]
        aliases = [a for a in (meta.get('aliases') or []) if isinstance(a, str)]
        if bad(rel) or banned_title or bad(title) or any(bad(a) for a in aliases) or len(entities) >= MAX_ENTITIES:
            continue
        entities[rel] = {'path': rel, 'title': title, 'type': meta.get('type') or '', 'inferred': bool(meta.get('inferred')),
                         'status': meta.get('status') or '', 'aliases': aliases,
                         'file': meta.get('file') or '', 'kind': meta.get('kind') or ''}
        links[rel] = (meta.get('related') or {}, found[1], found[2])
    names = {}
    for rel, entity in entities.items():
        stem = rel.rsplit('/', 1)[-1]
        for key in [_norm(stem), _norm(rel)] + [_norm(a) for a in entity['aliases']]:
            if key:
                names.setdefault(key, set()).add(rel)
    edges, seen, dangling = [], set(), 0

    def add(src, rel, dst, origin):
        if src == dst or (src, rel, dst) in seen:
            return
        seen.add((src, rel, dst))
        edges.append({'src': src, 'rel': rel, 'dst': dst, 'from': origin})
    for src in entities:
        related, targets, wikis = links[src]
        for rel_name, paths in sorted(related.items()):
            for dst in paths:
                if dst in entities:
                    add(src, rel_name, dst, 'front_matter')
                else:
                    dangling += 1
        for target in targets:
            dst = resolve_md(src, target, entities)
            if dst is None:
                continue
            if dst in entities:
                add(src, 'see_also', dst, 'body_link')
            else:
                dangling += 1
        for name in wikis:
            hit = names.get(_norm(name))
            if hit and len(hit) == 1:
                add(src, 'see_also', next(iter(hit)), 'body_link')
    edges.sort(key=lambda e: (e['src'], e['rel'], e['dst']))
    return {'version': GRAPH_VERSION, 'generated': generated, 'fingerprint': fingerprint,
            'entities': list(entities.values()), 'edges': edges[:MAX_EDGES], 'dangling': dangling}


def graph_text(graph):
    return json.dumps(graph, ensure_ascii=False, separators=(',', ':')) + '\n'


def same_graph(old, new):
    """生成日時を除いて同じか。"""
    try:
        a, b = json.loads(old), json.loads(new)
        a.pop('generated', None)
        b.pop('generated', None)
        return a == b
    except ValueError:
        return False


def load_graph(vault, fingerprint):
    """.agent/build/graph.json。無い・壊れている・版が違う・索引の指紋と合わない（古い）ときは None。"""
    try:
        path = vault_names.agent_path(vault, 'build', GRAPH_NAME)
        if path is None:
            return None
        with open(str(path), 'rb') as stream:
            data = json.loads(stream.read().decode('utf-8-sig'))
        if (not isinstance(data, dict) or data.get('version') != GRAPH_VERSION or not fingerprint
                or data.get('fingerprint') != fingerprint
                or not isinstance(data.get('entities'), list) or not isinstance(data.get('edges'), list)):
            return None
        return data
    except Exception:
        return None


def _type_order(types):
    extra = sorted(t for t in types if t not in vault_frontmatter.DEFAULT_TYPES)
    return [t for t in vault_frontmatter.DEFAULT_TYPES if t in types] + extra


def map_text(graph, banned=None):
    """人が読む地図。種類ごとの節。約 MAP_CAP 文字まで（超えるぶんは、省いた数を最後の行に書く）。"""
    entities = [e for e in graph.get('entities', []) if isinstance(e, dict)]
    titles = dict((e['path'], e['title']) for e in entities)
    outgoing = {}
    for edge in graph.get('edges', []):
        if edge['dst'] in titles:
            outgoing.setdefault(edge['src'], []).append(edge)
    head = ['# 記憶の地図', '', '自動で作られるファイルです。直接は直さない。種類（冒頭の枠の type）と関係（related・本文のリンク）から、いつでも作り直せます。',
            '推測は、冒頭の枠が無く、フォルダから種類を推したものです。']
    by_type = {}
    for entity in entities:
        by_type.setdefault(entity['type'], []).append(entity)
    blocks = []     # [(節の見出しか None, 行)]
    for kind in _type_order(by_type):
        label = TYPE_LABELS.get(kind)
        blocks.append(('## %s（%s）' % (label, kind) if label else '## %s' % kind, None))
        for entity in sorted(by_type[kind], key=lambda e: e['path'].split('/')):
            line = '- %s — %s' % (entity['title'], entity['path'])
            if entity.get('inferred'):
                line += '（推測）'
            if entity.get('kind'):
                line += '（種別: %s）' % entity['kind']
            if entity.get('status'):
                line += '（状態: %s）' % entity['status']
            rels = ['%s→%s' % (REL_LABELS.get(e['rel'], e['rel']), titles[e['dst']]) for e in outgoing.get(entity['path'], [])[:MAP_RELATIONS]]
            if rels:
                line += '\n  関係: ' + '、'.join(rels)
            blocks.append((None, line))
    out = list(head)
    import memory_boot
    size = sum(len(x) + 1 for x in out) + len(memory_boot.wrap_data('')) + 2     # 囲みの分を先に引く
    total = sum(1 for h, _ in blocks if h is None)
    shown = 0
    reserve = 60
    pending_heading = None
    for heading, line in blocks:
        if heading is not None:
            pending_heading = heading
            continue
        add = (['', pending_heading] if pending_heading else []) + [line]
        cost = sum(len(x) + 1 for x in add)
        if size + cost + reserve > MAP_CAP:
            break
        out.extend(add)
        size += cost
        pending_heading = None
        shown += 1
    if not total:
        out.extend(['', '（まだ、一覧にするファイルがありません）'])
    elif shown < total:
        out.extend(['', '…ほか %d 件は省きました（上限）' % (total - shown)])
    return vault_settings.signature_line(banned) + _frame_map(out)


def _frame_map(lines):
    """map.md の本文（題名・パスはファイルから読んだ内容）を、boot.md と同じデータの区切りで囲む。先頭の見出しと説明は囲みの外。"""
    import memory_boot      # 区切りの文言を1か所にそろえる（循環を避けるため、ここで読む）
    head = lines[:HEAD_LINES]
    body = '\n'.join(lines[HEAD_LINES:])
    return '\n'.join(head) + '\n\n' + memory_boot.wrap_data(body) + '\n'
