"""UserPromptSubmit hook: 依頼ごとに、記憶の索引から関係しそうな行を最大3行だけ先回りで渡す。

- 索引（端末ごとの SQLite。recall_index.py・memory_compile.py が記憶フォルダの外に作る）を、依頼文の文字の2文字組・英数字の語で引く。
  全文検索（FTS5。無ければ語の表）で候補を LIMIT 200 件まで拾い、BM25 風の式（K1・B・MIN_SCORE・MIN_MATCHED）で点数をつけ直す。読み取り専用で開く。
  SQLite の索引が無い・使えないときは、従来の記憶フォルダの .agent/build/index.json（memory_compile.py が SQLite を使えないときに作る）を引く。
  どちらも無い・古い・読めないときは何も出さない（この場で作らない。クラウドドライブでは遅いため。作るのは memory_compile.py とセッション開始の背景起動）。
  引いた行の元ファイルが索引のあとで変わったときは、そのファイルを今のまま読み直し（候補のファイルだけ）、行がまだ残っていれば出す（決定ログ・日記は毎日変わるため）。
  ファイルが消えた・行が消えたときは出さない。今の設定の禁止語を含む行も出さない。
- 上位 LIMIT 行のうち、点数と、依頼文と重なった語の数が足りるものだけを出す。関係の薄い依頼（雑談・一般の質問）では何も出さない。
  足りるか（MIN_SCORE・MIN_MATCHED）は素の点数で見る（雑談の誤爆を増やさない）。
- 似た行のまとまり（0.54.0）: 候補（SQLite は全文検索の上位、index.json は点数のついた行）のうち、形（数字の並びを '#' に直した文）が同じ、または語の集合の Jaccard が
  GROUP_JACCARD 以上の行を、1つのまとまりにする（union-find）。出すのは1まとまりにつき1行（最大 LIMIT まとまり）。数字・金額・日付だけが違う似た行で3枠が埋まるのを防ぐ。
  代表は、まとまりの最高点の (1 - GROUP_WINDOW) 以上の点の行のうち、日付（行の日付、無ければ元ファイルの更新日）が新しいもの。同じなら決定ログ・決定の行をテーマ別より先に、そのあと点の高いもの。
  禁止語・文脈に入れないフォルダ・元ファイルの確かめ（still_there）に引っかかる行は、まとまりの数にも代表にも入れない。各 atom の 'similar' は、そのまとまりの行数（自分を含む。1なら似た行なし）。
- まれな語の加点: 依頼文の語のうち、索引での行数が少ない（idf が、依頼文の語の中央値より大きい）語を「まれな語」とし、行が重なったまれな語1つにつき RARE_BONUS を点に足して、まとまりの並びを決める
  （ありふれた語にだけ重なる行が下がる）。MIN_SCORE・MIN_MATCHED には足さない。出す点（atom['score']）は素の点のまま。
- 出力は Claude Code / Codex の形式 {"hookSpecificOutput": {"hookEventName": "UserPromptSubmit", "additionalContext": ...}}。約 TOTAL_CAP 文字まで。
- 環境変数 WORK_AGENT_RECALL=0 で止める。記憶フォルダが未設定でも、どんな失敗でも、何も出さず終了コード0（会話を止めない）。

    python -X utf8 scripts/memory_recall.py --host claude-code < フックの入力(JSON)
"""
import hashlib
import json
import math
import os
import re
import sys
import threading
import time
from pathlib import Path

import ledger
import memory_boot
import memory_compile
import recall_index
import vault_frontmatter
import vault_graph
import vault_names
import vault_settings
import vault_text
import work_config

LIMIT = 3
TOTAL_CAP = 400           # 行の部分の上限（データの注意書きと区切りの分は別）
LINE_CAP = 120
NEIGHBORS = 3             # 「関連:」の行に出す、関係の先の数の上限
RELATED_HEAD = '関連: '
MIN_PROMPT_TERMS = 3      # 依頼文から取れる語がこれ未満なら引かない（「はい」「ありがとう」など）
MIN_SCORE = 5.2           # 点数の下限（BM25 風。見本の記憶フォルダで、関係ある依頼と無い依頼を並べて調整した値）
MIN_MATCHED = 2           # 依頼文と重なった語の数の下限
K1 = 1.5
B = 0.75
GROUP_JACCARD = 0.8       # 語の集合（数字だけの語を除く）の Jaccard がこれ以上の行は、似た行として同じまとまり
GROUP_WINDOW = 0.10       # 代表は、まとまりの最高点からこの割合までの差の点の行から、日付の新しいものを選ぶ
RARE_BONUS = 0.5          # 依頼文のまれな語1つに重なった行への加点（まとまりの並びだけに使う）
POOL = 200                # index.json の経路で、まとまりにする候補の数の上限（SQLite の経路の CANDIDATES と同じ）
GROUP_JACCARD = 0.8       # 語の集合（数字だけの語を除く）の Jaccard がこれ以上の行は、似た行として同じまとまり
GROUP_WINDOW = 0.10       # 代表は、まとまりの最高点からこの割合までの差の点の行から、日付の新しいものを選ぶ
RARE_BONUS = 0.5          # 依頼文のまれな語1つに重なった行への加点（まとまりの並びだけに使う）
POOL = 200                # index.json の経路で、まとまりにする候補の数の上限（SQLite の経路の CANDIDATES と同じ）
TIMEOUT_SECONDS = 1.0
# 依頼文のどこにでも出る言い回し。手がかりにならないので、引く前に取り除く
GENERIC = ('今日', '明日', '昨日', '今週', '来週', '先週', '今月', '来月', '最近', '教えて', 'お願い', 'ください', '下さい',
           'について', 'とは', 'ありがとう', 'よろしく')
HEADER = '[関連しそうな記憶（自動で拾った候補。外れていたら無視。詳しくは該当ファイルを開く）]'


def load_index(vault):
    path = vault_names.agent_path(vault, 'build', memory_compile.INDEX_NAME)   # リンクは読まない
    if path is None:
        return None
    try:
        with open(str(path), 'rb') as stream:
            data = json.loads(stream.read().decode('utf-8-sig'))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or data.get('version') != memory_compile.VERSION:
        return None
    if not all(key in data for key in ('atoms', 'lens', 'terms', 'files')) or not isinstance(data['files'], dict):
        return None
    return data


def rare_set(idf):
    """依頼文の語のうち「まれな語」（idf が、idf のある語の中央値より大きい語）の集合。{語: idf} から。"""
    values = sorted(idf.values())
    if not values:
        return frozenset()
    n = len(values)
    median = values[n // 2] if n % 2 else (values[n // 2 - 1] + values[n // 2]) / 2.0
    return frozenset(term for term, value in idf.items() if value > median)


def score_atoms(index, prompt):
    """[(点数, 重なった語の数, atom の番号, 重なったまれな語の数)] を点数の高い順に。"""
    for word in GENERIC:
        prompt = prompt.replace(word, ' ')
    query = set(memory_compile.terms_of(prompt))
    atoms, lens, postings = index['atoms'], index['lens'], index['terms']
    count = len(atoms)
    if count == 0 or len(query) < MIN_PROMPT_TERMS:
        return []
    average = (sum(lens) / float(count)) or 1.0
    scores, matched, rare_hits = {}, {}, {}
    idf = {}
    for term in query:
        found = postings.get(term)
        if found:
            idf[term] = math.log(1.0 + (count - len(found) + 0.5) / (len(found) + 0.5))
    rare = rare_set(idf)
    for term, value in idf.items():
        found = postings[term]
        is_rare = term in rare
        for number in found:
            length = lens[number]
            weight = value * (K1 + 1.0) / (1.0 + K1 * (1.0 - B + B * length / average))
            scores[number] = scores.get(number, 0.0) + weight
            matched[number] = matched.get(number, 0) + 1
            if is_rare:
                rare_hits[number] = rare_hits.get(number, 0) + 1
    ranked = [(score, matched[number], number, rare_hits.get(number, 0)) for number, score in scores.items()]
    ranked.sort(key=lambda item: (-item[0], item[2]))
    return ranked


def _stat_of(vault, atom):
    """(実ファイルの Path, 実際の stat)。使えない項目・ファイルが無いときは None。"""
    name = atom.get('file')
    if not isinstance(name, str) or not vault_names.is_safe_name(name):   # 「..」や絶対パスの索引の項目は stat もしない
        return None
    real = vault_names.safe_inside(vault, *name.split('/'))   # 記憶フォルダの外を指すリンクは使わない
    if real is None:
        return None
    try:
        return real, os.stat(str(real))
    except (OSError, ValueError):
        return None


def is_fresh(vault, index, atom):
    """atom の元ファイルが、索引を作ったときのまま（更新時刻・大きさが同じ）か。変わった・無くなった・控えが無いときは False。候補の数件だけ stat する。"""
    saved = index['files'].get(atom.get('file')) if isinstance(atom.get('file'), str) else None
    if not isinstance(saved, list) or len(saved) != 2:
        return False
    found = _stat_of(vault, atom)
    return found is not None and [found[1].st_mtime_ns, found[1].st_size] == saved


def _read_limit(vault, name):
    """元ファイルを読む大きさの上限。決定ログと月別ファイルは、memory_compile.py が上限なしで索引にするので、ここも上限なし（None）。"""
    try:
        names = vault_names.load(vault)
        decisions = names['decisions'].replace('\\', '/')
        if name == decisions or name.startswith(memory_compile.monthly_dir_rel(names) + '/'):
            return memory_compile.read_limit('decisions')
    except Exception:
        pass
    return vault_text.READ_LIMIT


def _is_ledger_file(vault, name):
    try:
        folder = vault_names.load(vault)['ledger'].replace('\\', '/').rstrip('/')
    except Exception:
        return False
    return isinstance(name, str) and name.startswith(folder + '/')


def current_lines(vault, atom, cache):
    """atom の元ファイルを今のまま読み、索引に入る形の行（memory_compile と同じ切り出し）の集合。読めなければ None。ファイルごとに1回だけ読む。"""
    name = atom.get('file')
    if name in cache:
        return cache[name]
    lines = None
    found = _stat_of(vault, atom)
    if found is not None:
        text = vault_text.read_text(found[0], _read_limit(vault, name))
        if text is not None:
            body = vault_frontmatter.split_front_matter(text)[1]   # テーマ別ファイルの冒頭の枠は行に入れない
            lines = set()
            if _is_ledger_file(vault, name):   # 台帳の行は、時刻・種類・^ID を外した形で索引に入っている（memory_compile._ledger_rows と同じ）
                for raw in text.replace('\r\n', '\n').split('\n'):
                    parsed = ledger.parse_line(raw)
                    if parsed is None:
                        continue
                    shown = '%s %s' % (parsed['date'], parsed['text']) if parsed['kind'] == 'decision' else parsed['text']
                    lines.add(vault_text.clip(memory_compile.clean(shown), memory_compile.ATOM_CLIP))
                cache[name] = lines
                return lines
            for kind in ('decisions', 'diary', 'theme'):   # 種類は索引に無いので、どれかで切り出せればよい
                for line in memory_compile.lines_of(kind, body):
                    lines.add(vault_text.clip(line, memory_compile.ATOM_CLIP))
    cache[name] = lines
    return lines


def still_there(vault, index, atom, cache):
    """出してよい行か。元ファイルが索引のままなら True。変わっていれば、今のファイルに同じ行が残っているときだけ True。"""
    if is_fresh(vault, index, atom):
        return True
    saved = index['files'].get(atom.get('file')) if isinstance(atom.get('file'), str) else None
    if not isinstance(saved, list) or len(saved) != 2:
        return False
    lines = current_lines(vault, atom, cache)
    return lines is not None and atom.get('text') in lines


def recall(vault, prompt, limit=LIMIT):
    """依頼文に関係しそうな atom（{id, text, file, date, score}）を、最大 limit 件。索引が無ければ空。
    元ファイルが索引のあとで変わっていても、その行が今のファイルに残っていれば出す（消えていれば出さない）。設定の禁止語（今の設定）を含む行は出さない。"""
    return recall_with_index(vault, prompt, limit)[0]


def recall_with_index(vault, prompt, limit=LIMIT):
    """(atom の一覧, 索引 or None)。SQLite の索引があればそれを、無ければ index.json を引く。"""
    if recall_index.enabled():
        try:
            found = _recall_db(vault, prompt, limit)
        except Exception:
            found = None
        if found is not None:
            return found
    return _recall_json(vault, prompt, limit)


def _filters(vault):
    settings = vault_settings.load(vault)
    return settings['banned'], settings['context_exclude']


def _excluded(atom, banned, folders):
    """今の設定で、出さない行か（除くフォルダ・禁止語）。古い索引でも守る。"""
    if folders and vault_settings.is_context_excluded(atom.get('file', ''), folders):
        return True
    return bool(banned and (vault_settings.find_words(atom.get('text', ''), banned) or vault_settings.find_words(atom.get('file', ''), banned)))


_NUMBER = re.compile(r'\d+(?:[.,:/\-]\d+)*')


def shape_of(text):
    """行の形。正規化（全角の数字は半角に）して、数字の並び（金額・日付・時刻・小数を含む）を '#' にし、空白を1つにしたもの。数字だけが違う行は同じ形になる。"""
    return ' '.join(_NUMBER.sub('#', memory_compile.normalize(text)).split())


def group_terms(terms):
    """まとまり分けに使う語の集合（数字だけの語は除く）。"""
    return frozenset(term for term in terms if not term.isdigit())


def group_members(items):
    """items: [(形, 語の集合)]。同じまとまりの行の番号の一覧（番号の小さい順）の一覧を返す。形が同じ、または語の集合の Jaccard が GROUP_JACCARD 以上なら同じまとまり。"""
    parent = list(range(len(items)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    def union(i, j):
        i, j = find(i), find(j)
        if i != j:
            parent[max(i, j)] = min(i, j)

    first = {}
    for i, (shape, terms) in enumerate(items):
        if shape in first:
            union(first[shape], i)
        else:
            first[shape] = i
    sizes = [len(terms) for shape, terms in items]
    for i in range(len(items)):
        terms_i = items[i][1]
        for j in range(i + 1, len(items)):
            if find(i) == find(j):
                continue
            low, high = (sizes[i], sizes[j]) if sizes[i] <= sizes[j] else (sizes[j], sizes[i])
            if not high or low < GROUP_JACCARD * high:   # Jaccard <= 小さいほう / 大きいほう
                continue
            terms_j = items[j][1]
            inter = len(terms_i & terms_j)
            if inter and inter / float(sizes[i] + sizes[j] - inter) >= GROUP_JACCARD:
                union(i, j)
    groups = {}
    for i in range(len(items)):
        groups.setdefault(find(i), []).append(i)
    return list(groups.values())


def _day_of(atom, mtime_ns):
    """日付（行の日付、無ければ元ファイルの更新日）。新しさの比較用の 'YYYY-MM-DD'。"""
    date = atom.get('date')
    if isinstance(date, str) and len(date) >= 10:
        return date[:10]
    try:
        return time.strftime('%Y-%m-%d', time.localtime(mtime_ns / 1e9)) if mtime_ns else ''
    except (OverflowError, OSError, ValueError):
        return ''


def _is_decision(names, atom, kind=None):
    """決定の行か（決定ログ・月別の決定ファイル・台帳の決定）。テーマ別の行より、同じ点・日付なら先に出す。"""
    if kind == 'decisions':
        return True
    name = (atom.get('file') or '').replace('\\', '/')
    try:
        if name == names['decisions'].replace('\\', '/') or name.startswith(memory_compile.monthly_dir_rel(names) + '/'):
            return True
        if name.startswith(names['ledger'].replace('\\', '/').rstrip('/') + '/') and memory_compile.DATE_HEAD.match(atom.get('text') or ''):
            return True
    except Exception:
        pass
    return False


def choose_groups(vault, index, candidates, limit):
    """candidates: [{'atom', 'score'（素の点）, 'final'（まれな語の加点つき）, 'terms', 'kind', 'mtime'（元ファイルの更新時刻 ns）, 'number'}]（足切りは済み）。
    禁止語・文脈に入れないフォルダに引っかかる行を除いてまとまりにし、まとまりの並びの上から、代表を1行ずつ最大 limit まとまり。
    代表にする行は、元ファイルの確かめ（still_there）を通ったものだけ（通らない行はまとまりの数からも外す。確かめるのは代表の候補だけ）。atom['similar'] はまとまりの行数。"""
    banned, folders = _filters(vault)
    alive = [item for item in candidates if not _excluded(item['atom'], banned, folders)]
    if not alive:
        return []
    try:
        names = vault_names.load(vault)
    except Exception:
        names = {}
    groups = group_members([(shape_of(item['atom']['text']), group_terms(item['terms'])) for item in alive])
    order = []
    for members in groups:
        rows = [alive[i] for i in members]
        order.append((max(row['final'] for row in rows), rows))
    order.sort(key=lambda g: (-round(g[0], 6), -max(r['mtime'] for r in g[1] if r['final'] == g[0]), min(r['number'] for r in g[1])))
    found, cache = [], {}
    for best, rows in order:
        rows = list(rows)
        while rows:
            top = max(row['final'] for row in rows)
            window = [row for row in rows if row['final'] >= top * (1.0 - GROUP_WINDOW)]
            window.sort(key=lambda row: (_day_of(row['atom'], row['mtime']), 1 if _is_decision(names, row['atom'], row['kind']) else 0, row['final'], -row['number']), reverse=True)
            if still_there(vault, index, window[0]['atom'], cache):
                atom = dict(window[0]['atom'])
                atom['score'] = round(window[0]['score'], 2)
                atom['similar'] = len(rows)
                found.append(atom)
                break
            rows.remove(window[0])   # 元ファイルで消えた・変わった行は、代表にも数にも入れない
        if len(found) >= limit:
            break
    return found


def _recall_json(vault, prompt, limit):
    index = load_index(vault)
    if index is None:
        return [], None
    candidates = []
    for score, matched, number, rare in score_atoms(index, prompt):
        if score < MIN_SCORE or matched < MIN_MATCHED:
            continue
        atom = dict(index['atoms'][number])
        saved = index['files'].get(atom.get('file')) if isinstance(atom.get('file'), str) else None
        mtime = saved[0] if isinstance(saved, list) and saved and isinstance(saved[0], int) else 0
        candidates.append({'atom': atom, 'score': score, 'final': score + RARE_BONUS * rare, 'terms': memory_compile.terms_of(atom.get('text', '')),
                           'kind': None, 'mtime': mtime, 'number': number})
        if len(candidates) >= POOL:
            break
    return choose_groups(vault, index, candidates, limit), index


def score_db(reader, prompt):
    """[(点数, 重なった語の数, rowid, 行, (行の語の集合, 重なったまれな語の数))] を点数の高い順に。全文検索で拾った候補（CANDIDATES 件）を、score_atoms と同じ式で点数をつけ直す。"""
    for word in GENERIC:
        prompt = prompt.replace(word, ' ')
    query = set(memory_compile.terms_of(prompt))
    count = reader.count
    if count == 0 or len(query) < MIN_PROMPT_TERMS:
        return []
    frequency = reader.document_frequency(query)
    numbers = reader.candidates(frequency, recall_index.CANDIDATES)
    if not numbers:
        return []
    rows = reader.atoms(numbers)
    average = (reader.len_sum / float(count)) or 1.0
    idf = dict((term, math.log(1.0 + (count - df + 0.5) / (df + 0.5))) for term, df in frequency.items() if df)
    rare = rare_set(idf)
    ranked = []
    for number in numbers:
        row = rows.get(number)
        if row is None:
            continue
        file, text, date, kind, key, length = row
        text_terms = set(memory_compile.terms_of(text))
        terms = text_terms | reader.aliases(file, memory_compile.TERMS) if kind == 'theme' else text_terms
        score, matched, rare_hits = 0.0, 0, 0
        for term in query & terms:
            if term in idf:
                score += idf[term] * (K1 + 1.0) / (1.0 + K1 * (1.0 - B + B * length / average))
                matched += 1
                if term in rare:
                    rare_hits += 1
        if matched:
            ranked.append((score, matched, number, row, (text_terms, rare_hits)))
    # 点数が同じ（同じ語・同じ長さの行がいくつもある）ときは、元ファイルの更新が新しいほうを先に（それも同じなら行の番号順）
    modified = {}
    for item in ranked:
        name = item[3][0]
        if name not in modified:
            found = reader.file_stat(name)
            modified[name] = found[0] if found else 0
    ranked.sort(key=lambda item: (-round(item[0], 6), -modified[item[3][0]], item[2]))
    return ranked


def _recall_db(vault, prompt, limit):
    """SQLite の索引で引く。索引が使えないときは None（呼び出し側が index.json を試す）。"""
    reader = recall_index.Reader.open(vault)
    if reader is None:
        return None
    try:
        index = {'fingerprint': reader.fingerprint, 'files': recall_index.FilesView(reader)}
        candidates = []
        for score, matched, number, row, (terms, rare) in score_db(reader, prompt):
            if score < MIN_SCORE or matched < MIN_MATCHED:
                continue
            file, text, date, kind, key, length = row
            atom = {'id': hashlib.sha1((file + '\0' + text).encode('utf-8')).hexdigest()[:6], 'text': text, 'file': file, 'date': date}
            stat = reader.file_stat(file)
            candidates.append({'atom': atom, 'score': score, 'final': score + RARE_BONUS * rare, 'terms': terms, 'kind': kind,
                               'mtime': stat[0] if stat else 0, 'number': number})
        found = choose_groups(vault, index, candidates, limit)
        index['files'] = {}   # 索引を閉じたあとに引かれないように
        return found, index
    finally:
        reader.close()


def related_line(vault, index, atoms, banned=None):
    """選んだ行のファイルから関係（graph.json）を1つたどった先を、「関連: 題名（関係）・…」の1行に（最大 NEIGHBORS 件）。
    graph.json が索引と同じ指紋のときだけ使う。冒頭の枠の関係を先に。すでに出したファイル・禁止語を含むもの・無くなったファイルは出さない。何かあれば空文字。"""
    try:
        if not atoms or not isinstance(index, dict):
            return ''
        graph = vault_graph.load_graph(vault, index.get('fingerprint'))
        if graph is None:
            return ''
        folders = vault_settings.load(vault)['context_exclude']
        shown = set(a.get('file') for a in atoms)
        titles = dict((e['path'], e) for e in graph['entities'] if isinstance(e, dict) and isinstance(e.get('path'), str))
        found = {}
        for edge in graph['edges']:
            src, dst, rel = edge.get('src'), edge.get('dst'), edge.get('rel')
            if src in shown and dst not in shown:
                other, label = dst, vault_graph.REL_LABELS.get(rel, rel)
            elif dst in shown and src not in shown:
                other, label = src, vault_graph.INVERSE_LABELS.get(rel, '%s元' % rel)
            else:
                continue
            entity = titles.get(other)
            if entity is None or not isinstance(entity.get('title'), str):
                continue
            rank = 0 if edge.get('from') == 'front_matter' else 1
            if other not in found or rank < found[other][0]:
                found[other] = (rank, label, entity['title'], other)
        parts = []
        for rank, label, title, path in sorted(found.values(), key=lambda v: (v[0], v[3])):
            if banned and (vault_settings.find_words(title, banned) or vault_settings.find_words(path, banned)):
                continue
            if folders and vault_settings.is_context_excluded(path, folders):
                continue
            if vault_names.safe_inside(vault, *path.split('/')) is None or not os.path.isfile(os.path.join(str(vault), *path.split('/'))):
                continue
            parts.append('%s（%s）' % (vault_text.clip(title, 30), label))
            if len(parts) >= NEIGHBORS:
                break
        return RELATED_HEAD + '・'.join(parts) if parts else ''
    except Exception:
        return ''


def similar_note(atom):
    """似た行がほかにあるとき（similar が2以上）の短い注記。無ければ空。N は similar - 1。"""
    try:
        others = int(atom.get('similar') or 1) - 1
    except (TypeError, ValueError):
        return ''
    if others < 1:
        return ''
    return '（似た記憶がほかに %d 件。値が違うかもしれないので、必要なら元のファイルで確かめる）' % others


def context_text(atoms, banned=None, related=''):
    """atom から注入する文章。全体で約 TOTAL_CAP 文字まで。空なら空文字。related は関連の1行（収まるときだけ足す）。"""
    lines, size = [], len(HEADER)
    for atom in atoms:
        line = '- %s（%s）' % (vault_text.clip(atom['text'], LINE_CAP), atom['file'])
        line += similar_note(atom)   # 注記は切らない（切るのは記憶の文だけ。長さは下の上限の計算に入る）
        if banned:   # 念のため（recall が除いているはず）
            line = vault_settings.mask(line, banned)
        if lines and size + len(line) + 1 > TOTAL_CAP:
            break
        lines.append(line)
        size += len(line) + 1
    if not lines:
        return ''
    if related:
        if banned:
            related = vault_settings.mask(related, banned)
        if size + len(related) + 1 <= TOTAL_CAP:
            lines.append(related)
    # 規則（見出し）は囲みの外、記憶フォルダから読んだ行（関連の行も）はデータの区切りで囲む。囲みの分は上限の外
    return HEADER + '\n' + vault_text.wrap_data('\n'.join(lines))


def build_context(prompt):
    """設定済みの記憶フォルダから、注入する文章を作る（無ければ空）。"""
    if (os.environ.get('WORK_AGENT_RECALL') or '').strip() == '0':
        return ''
    state, vault = memory_boot.setup_state()
    if state != 'ready' or vault is None:
        return ''
    atoms, index = recall_with_index(vault, prompt)
    banned = vault_settings.load(vault)['banned']
    return context_text(atoms, banned, related_line(vault, index, atoms, banned) if atoms else '')


def prompt_of(payload):
    if not isinstance(payload, dict):
        return ''
    value = payload.get('prompt')
    if value is None:
        value = payload.get('user_prompt')
    return value if isinstance(value, str) else ''


def recall_text(payload):
    """フックの入力（UserPromptSubmit）から、注入する文章を作る。出さないとき（イベント違い・依頼文が無い・外れ・失敗）は空文字。
    引く処理は TIMEOUT_SECONDS までしか待たない。memory_recall.main と hook.py が同じものを使う。"""
    event = payload.get('hook_event_name') or payload.get('hookEventName') if isinstance(payload, dict) else None
    if event not in (None, 'UserPromptSubmit'):
        return ''
    prompt = prompt_of(payload)
    if not prompt:
        return ''
    holder = {}

    def work():
        try:
            holder['text'] = build_context(prompt)
        except Exception:
            holder['text'] = ''
    thread = threading.Thread(target=work, daemon=True)
    thread.start()
    thread.join(TIMEOUT_SECONDS)
    return holder.get('text') or ''


def output_json(text):
    return {'hookSpecificOutput': {'hookEventName': 'UserPromptSubmit', 'additionalContext': text}}


def main(argv=None):
    try:
        if sys.stdin is None or sys.stdin.isatty():
            return 0
        text = recall_text(memory_boot.read_payload())
        if text:
            print(json.dumps(output_json(text), ensure_ascii=False))
            sys.stdout.flush()
    except Exception:
        pass
    return 0


if __name__ == '__main__':
    code = main()
    try:
        sys.stdout.flush()
    except Exception:
        pass
    os._exit(code)
