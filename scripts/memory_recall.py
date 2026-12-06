"""UserPromptSubmit hook: 依頼ごとに、記憶の索引から関係しそうな行を最大3行だけ先回りで渡す。

- 索引（記憶フォルダの .agent/build/index.json。memory_compile.py が作る）を、依頼文の文字の2文字組・英数字の語で BM25 風に引く。
  索引が無い・古い・読めないときは何も出さない（この場で作らない。クラウドドライブでは遅いため）。
  引いた行の元ファイルが索引のあとで変わった・消えたときは、その行を出さない（候補の数件だけ stat する）。今の設定の禁止語を含む行も出さない。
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
import vault_names
import vault_settings
import work_config

LIMIT = 3
TOTAL_CAP = 400
LINE_CAP = 120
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


def is_fresh(vault, index, atom):
    """atom の元ファイルが、索引を作ったときのまま（更新時刻・大きさが同じ）か。変わった・無くなった・控えが無いときは False。候補の数件だけ stat する。"""
    name = atom.get('file')
    if not isinstance(name, str) or not vault_names.is_safe_name(name):   # 「..」や絶対パスの索引の項目は stat もしない
        return False
    saved = index['files'].get(name)
    if not isinstance(saved, list) or len(saved) != 2:
        return False
    real = vault_names.safe_inside(vault, *name.split('/'))   # 記憶フォルダの外を指すリンクは使わない
    if real is None:
        return False
    try:
        stat = os.stat(str(real))
    except (OSError, ValueError):
        return False
    return [stat.st_mtime_ns, stat.st_size] == saved


def recall(vault, prompt, limit=LIMIT):
    """依頼文に関係しそうな atom（{id, text, file, date, score}）を、最大 limit 件。索引が無ければ空。
    元ファイルが索引のあとで変わっていれば出さない。設定の禁止語（今の設定）を含む行は出さない。"""
    index = load_index(vault)
    if index is None:
        return []
    banned = vault_settings.load(vault)['banned']
    found = []
    for score, matched, number in score_atoms(index, prompt):
        if score < MIN_SCORE or matched < MIN_MATCHED:
            continue
        atom = dict(index['atoms'][number])
        if banned and (vault_settings.find_words(atom.get('text', ''), banned) or vault_settings.find_words(atom.get('file', ''), banned)):
            continue
        if not is_fresh(vault, index, atom):
            continue
        atom['score'] = round(score, 2)
        found.append(atom)
        if len(found) >= limit:
            break
    return found


def context_text(atoms, banned=None):
    """atom から注入する文章。全体で約 TOTAL_CAP 文字まで。空なら空文字。"""
    lines, size = [], len(HEADER)
    for atom in atoms:
        line = '- %s（%s）' % (memory_boot.clip(atom['text'], LINE_CAP), atom['file'])
        if banned:   # 念のため（recall が除いているはず）
            line = vault_settings.mask(line, banned)
        if lines and size + len(line) + 1 > TOTAL_CAP:
            break
        lines.append(line)
        size += len(line) + 1
    return HEADER + '\n' + '\n'.join(lines) if lines else ''


def build_context(prompt):
    """設定済みの記憶フォルダから、注入する文章を作る（無ければ空）。"""
    if (os.environ.get('WORK_AGENT_RECALL') or '').strip() == '0':
        return ''
    state, vault = memory_boot.setup_state()
    if state != 'ready' or vault is None:
        return ''
    return context_text(recall(vault, prompt), vault_settings.load(vault)['banned'])


def prompt_of(payload):
    if not isinstance(payload, dict):
        return ''
    value = payload.get('prompt')
    if value is None:
        value = payload.get('user_prompt')
    return value if isinstance(value, str) else ''


def main(argv=None):
    try:
        if sys.stdin is None or sys.stdin.isatty():
            return 0
        payload = memory_boot.read_payload()
        event = payload.get('hook_event_name') or payload.get('hookEventName') if isinstance(payload, dict) else None
        if event not in (None, 'UserPromptSubmit'):
            return 0
        prompt = prompt_of(payload)
        if not prompt:
            return 0
        holder = {}

        def work():
            try:
                holder['text'] = build_context(prompt)
            except Exception:
                holder['text'] = ''
        thread = threading.Thread(target=work, daemon=True)
        thread.start()
        thread.join(TIMEOUT_SECONDS)
        text = holder.get('text') or ''
        if text:
            out = {'hookSpecificOutput': {'hookEventName': 'UserPromptSubmit', 'additionalContext': text}}
            print(json.dumps(out, ensure_ascii=False))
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
