"""UserPromptSubmit hook: 依頼ごとに、記憶の索引から関係しそうな行を最大3行だけ先回りで渡す。

- 索引（記憶フォルダの .agent/build/index.json。memory_compile.py が作る）を、依頼文の文字の2文字組・英数字の語で BM25 風に引く。
  索引が無い・古い・読めないときは何も出さない（この場で作らない。クラウドドライブでは遅いため）。
  引いた行の元ファイルが索引のあとで変わったときは、そのファイルを今のまま読み直し（候補のファイルだけ）、行がまだ残っていれば出す（決定ログ・日記は毎日変わるため）。
  ファイルが消えた・行が消えたときは出さない。今の設定の禁止語を含む行も出さない。
- 上位 LIMIT 行のうち、点数と、依頼文と重なった語の数が足りるものだけを出す。関係の薄い依頼（雑談・一般の質問）では何も出さない。
- 出力は Claude Code / Codex の形式 {"hookSpecificOutput": {"hookEventName": "UserPromptSubmit", "additionalContext": ...}}。約 TOTAL_CAP 文字まで。
- 環境変数 WORK_AGENT_RECALL=0 で止める。記憶フォルダが未設定でも、どんな失敗でも、何も出さず終了コード0（会話を止めない）。

    python -X utf8 scripts/memory_recall.py --host claude-code < フックの入力(JSON)
"""
import json
import math
import os
import sys
import threading
from pathlib import Path

import memory_boot
import memory_compile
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


def score_atoms(index, prompt):
    """[(点数, 重なった語の数, atom の番号)] を点数の高い順に。"""
    for word in GENERIC:
        prompt = prompt.replace(word, ' ')
    query = set(memory_compile.terms_of(prompt))
    atoms, lens, postings = index['atoms'], index['lens'], index['terms']
    count = len(atoms)
    if count == 0 or len(query) < MIN_PROMPT_TERMS:
        return []
    average = (sum(lens) / float(count)) or 1.0
    scores, matched = {}, {}
    for term in query:
        found = postings.get(term)
        if not found:
            continue
        idf = math.log(1.0 + (count - len(found) + 0.5) / (len(found) + 0.5))
        for number in found:
            length = lens[number]
            weight = idf * (K1 + 1.0) / (1.0 + K1 * (1.0 - B + B * length / average))
            scores[number] = scores.get(number, 0.0) + weight
            matched[number] = matched.get(number, 0) + 1
    ranked = [(score, matched[number], number) for number, score in scores.items()]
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
    """(atom の一覧, 索引 or None)。"""
    index = load_index(vault)
    if index is None:
        return [], None
    settings = vault_settings.load(vault)
    banned, folders = settings['banned'], settings['context_exclude']
    found, cache = [], {}
    for score, matched, number in score_atoms(index, prompt):
        if score < MIN_SCORE or matched < MIN_MATCHED:
            continue
        atom = dict(index['atoms'][number])
        if folders and vault_settings.is_context_excluded(atom.get('file', ''), folders):   # 古い索引でも、除くフォルダの行は出さない
            continue
        if banned and (vault_settings.find_words(atom.get('text', ''), banned) or vault_settings.find_words(atom.get('file', ''), banned)):
            continue
        if not still_there(vault, index, atom, cache):
            continue
        atom['score'] = round(score, 2)
        found.append(atom)
        if len(found) >= limit:
            break
    return found, index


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


def context_text(atoms, banned=None, related=''):
    """atom から注入する文章。全体で約 TOTAL_CAP 文字まで。空なら空文字。related は関連の1行（収まるときだけ足す）。"""
    lines, size = [], len(HEADER)
    for atom in atoms:
        line = '- %s（%s）' % (vault_text.clip(atom['text'], LINE_CAP), atom['file'])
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
