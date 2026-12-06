"""日記のログの分類の共有部品（diary_backfill.py が使う）。標準ライブラリだけ。

- 分類は、キーワードで決める（Python。毎回同じ答え）。設定ファイルの「## ログの分類（log-categories）」の行（「- 経理: 請求書, 仕訳」）が先、次に既定。
  上から順に最初に合った分類になる。「プライベート」（ランニング・睡眠・食事・家族など）は、内蔵の語に当たる帯の分類名にすぎない（記録からは除かない。
  除くのは、利用者が設定の「除外」「プライベート」の行に足した語に当たる帯だけ）。
- 同じ会話の応答回は、すき間が15分未満ならひとつの帯にまとめる（夜の拾い直しが、日記の行の始まり・終わりを決めるのに使う）。
"""
import re
from pathlib import Path

import vault_names
import vault_settings

GAP_MINUTES = 15            # 同じ会話で、これ未満のすき間なら同じ帯にする
MIN_BLOCK_MINUTES = 5       # 帯の最短
OPEN_TURN_MINUTES = 5       # 終わりの時刻が無い応答回の長さ
LABEL_LIMIT = 20            # 題の最大の長さ

SETTINGS_HEADING = 'ログの分類'
LEGACY_HEADINGS = ('AI利用の分類',)   # 旧い見出し（既存の記憶フォルダが使っている）。「ログの分類」の節が無いときだけ読む
OTHER = 'その他'

# 既定の分類（上から順。最初に合ったもの）。英字だけの語は単語の切れ目で照合する。
DEFAULT_RULES = [
    ('予定・タスク', ['予定', 'スケジュール', 'カレンダー', 'タスク', 'やること', 'todo', 'リマインド', '日程',
                  'メール', 'schedule', 'calendar', 'task', 'inbox']),
    ('開発', ['コード', 'バグ', '実装', 'テスト', 'スクリプト', 'プログラム', 'エラー', '関数', 'デプロイ', 'リファクタ', 'ビルド',
            'python', 'git', 'github', 'commit', 'pr', 'pull request', 'bug', 'fix', 'refactor', 'build', 'deploy', 'test',
            'api', 'npm', 'sql', 'script', 'code', 'error', 'repo']),
    ('文章・資料', ['文章', '資料', '議事録', '要約', '下書き', '添削', '翻訳', 'スライド', 'メモ', '企画書', '報告書', '提案書', '清書',
                'draft', 'summary', 'summarize', 'slide', 'document', 'proposal', 'report', 'translate', 'memo']),
    ('調べもの', ['調べ', '調査', '比較', 'ニュース', '検索', 'とは', '違い', 'おすすめ', '教えて', 'research', 'search', 'compare',
              'news', 'what is']),
    ('学習', ['勉強', '学習', '試験', '資格', '問題', '演習', '復習', '講座', '読書', 'study', 'exam', 'quiz', 'learn', 'course']),
]
PRIVATE = 'プライベート'
# 私生活の分類名を付ける内蔵の語（分類名のためだけ。この語に当たっても記録は除かない）。英字だけの語は単語の切れ目で照合する。run のような他の意味で使う語は入れない。
PRIVATE_WORDS = ['ランニング', 'ジョギング', '散歩', '睡眠', '就寝', '起床', '食事', '夕食', '昼食', '朝食', '風呂', '買い物', '家族', '趣味',
                 '映画', 'ゲーム', '筋トレ', 'ジム', '体重', '通院', '病院', '旅行', 'デート', '飲み会',
                 'running', 'jogging', 'sleep', 'gym']
SETTING_PRIVATE = ('除外', 'プライベート')
SETTING_UNCOUNTED = ('数えない',)


def clean_label(text, limit=LABEL_LIMIT):
    """短い題。タグ・改行を除き、limit 字までに切る。"""
    text = re.sub(r'<[^>]*>', ' ', text or '')
    text = re.sub(r'\s+', ' ', text).strip()
    return text if len(text) <= limit else text[:limit - 1] + '…'


def _heading(settings_text):
    """読む節の見出しの先頭。「ログの分類」があればそれ、無ければ旧い見出し（AI利用の分類）、どれも無ければ「ログの分類」。"""
    titles = [line[3:].strip() for line in (settings_text or '').splitlines() if line.startswith('## ')]
    for heading in (SETTINGS_HEADING,) + LEGACY_HEADINGS:
        if any(title.startswith(heading) for title in titles):
            return heading
    return SETTINGS_HEADING


def parse_rules(settings_text):
    """設定ファイルの「## ログの分類（log-categories）」の節から、[(分類, [キーワード, …]), …] を読む。「（例」の行は無視。"""
    rules, inside, heading = [], False, _heading(settings_text)
    for line in (settings_text or '').splitlines():
        if line.startswith('## '):
            inside = line[3:].strip().startswith(heading)
            continue
        if not inside:
            continue
        match = re.match(r'^\s*[-*]\s+(.+)$', line)
        if not match or '（例' in line or '(例' in line:
            continue
        body = match.group(1).strip()
        parts = re.split(r'[:：]', body, maxsplit=1)
        if len(parts) != 2:
            continue
        name = parts[0].strip()
        words = [w.strip().lower() for w in re.split(r'[,、，]', parts[1]) if w.strip()]
        if name in SETTING_PRIVATE or name in SETTING_UNCOUNTED:
            continue
        if name and words:
            rules.append((name, words))
    return rules


def parse_options(settings_text):
    """同じ節から、(足すプライベートの語, 数えない分類名) を読む。「- 除外: 語, 語」「- 数えない: 分類名, 分類名」。「（例」の行は無視。"""
    private, uncounted, inside, heading = [], [], False, _heading(settings_text)
    for line in (settings_text or '').splitlines():
        if line.startswith('## '):
            inside = line[3:].strip().startswith(heading)
            continue
        match = re.match(r'^\s*[-*]\s+(.+)$', line)
        if not inside or not match or '（例' in line or '(例' in line:
            continue
        parts = re.split(r'[:：]', match.group(1).strip(), maxsplit=1)
        if len(parts) != 2:
            continue
        words = [w.strip() for w in re.split(r'[,、，]', parts[1]) if w.strip()]
        if parts[0].strip() in SETTING_PRIVATE:
            private.extend(w.lower() for w in words)
        elif parts[0].strip() in SETTING_UNCOUNTED:
            uncounted.extend(words)
    return private, uncounted


def is_private(texts, extra_words=None, builtin=True):
    """手がかりのどれかが、プライベートの語に当たるか。builtin=False なら、利用者が設定で足した語（extra_words）だけで見る。"""
    words = (PRIVATE_WORDS if builtin else []) + list(extra_words or [])
    for text in texts:
        low = (text or '').lower()
        if low.strip() and any(_hit(w, low) for w in words):
            return True
    return False


def _hit(word, text):
    if re.fullmatch(r'[a-z0-9 .\-_]+', word):
        return re.search(r'(?<![a-z0-9])' + re.escape(word) + r'(?![a-z0-9])', text) is not None
    return word in text


def classify(texts, user_rules=None):
    """texts は優先順の文字列のリスト（先頭ほど強い手がかり。題・作業フォルダ名 → 依頼文）。
    手がかりごとに、利用者の規則 → 既定の規則の順で最初に合った分類を返す。どれも合わなければ「その他」。"""
    rules = list(user_rules or []) + DEFAULT_RULES
    for text in texts:
        low = (text or '').lower()
        if not low.strip():
            continue
        for name, words in rules:
            if any(_hit(w, low) for w in words):
                return name
    return OTHER


def load_settings(root):
    """記憶フォルダの設定ファイルから (規則, プライベートの語, 数えない分類名, 注記のリスト) を読む。"""
    rules, private, uncounted, notes = [], [], [], []
    if root is None:
        return rules, private, uncounted, notes
    path = vault_names.settings_file(root)
    if path is not None:
        try:
            text = path.read_bytes().decode('utf-8', 'replace').lstrip('\ufeff')
            rules = parse_rules(text)
            private, uncounted = parse_options(text)
        except OSError:
            notes.append('設定ファイルを読めないので、既定の分類で数えました')
    return rules, private, uncounted, notes


def folder_name(cwd):
    return Path(cwd.replace('\\', '/')).name if isinstance(cwd, str) and cwd else ''


def merge_turns(items):
    """1つの会話の応答回（work_host.activity_turns の形。開始順）を、すき間が15分未満ならひとつにまとめる。
    戻り値は [{'start', 'end', 'turns'}, …]（秒）。終わりの無い応答回は5分、帯の最短は5分。"""
    runs = []
    for turn in sorted(items, key=lambda t: t['started_at']):
        end = max(turn.get('completed_at') or turn['started_at'] + OPEN_TURN_MINUTES * 60, turn['started_at'])
        if runs and turn['started_at'] - runs[-1]['end'] < GAP_MINUTES * 60:
            runs[-1]['end'] = max(runs[-1]['end'], end)
            runs[-1]['turns'].append(turn)
        else:
            runs.append({'start': turn['started_at'], 'end': end, 'turns': [turn]})
    for run in runs:
        run['end'] = max(run['end'], run['start'] + MIN_BLOCK_MINUTES * 60)
    return runs


def run_clues(run):
    """帯の、プライベートの語を照合する手がかり（題・作業フォルダ名）。"""
    first = run['turns'][0]
    cwd = next((t.get('cwd') for t in run['turns'] if isinstance(t.get('cwd'), str)), '') or ''
    label = clean_label(first.get('user_text') or first.get('title') or '')
    return [' '.join([label, folder_name(cwd)]), first.get('title') or '']


def run_full_text(run):
    """帯の、除外の語を照合する全文: 帯のすべての応答回の依頼文（切らない）・題・作業フォルダ名。"""
    parts = []
    for turn in run['turns']:
        parts.append(turn.get('user_text_full') or turn.get('user_text') or '')
        parts.append(turn.get('title') or '')
        parts.append(folder_name(turn.get('cwd')))
    return '\n'.join(parts)


def is_user_excluded_run(run, private_words=None):
    """帯が、利用者が設定の「除外」「プライベート」に足した語に当たるか（当たれば記録から除く。内蔵の語では除かない）。
    最初の応答回・先頭の数十字だけでなく、帯のすべての応答回の依頼文の全文・題で見る（全角・半角のゆれも同じ語として扱う）。"""
    return bool(private_words) and bool(vault_settings.find_words(run_full_text(run), private_words))


def classify_run(run, user_rules=None, private_words=None):
    """まとめた帯の分類。題・作業フォルダ名 → 依頼文の順に手がかりにする。プライベートの語（内蔵＋利用者の語）に当たれば分類名は「プライベート」（記録から除くかは is_user_excluded_run が決める）。"""
    first = run['turns'][0]
    cwd = next((t.get('cwd') for t in run['turns'] if isinstance(t.get('cwd'), str)), '') or ''
    label = clean_label(first.get('user_text') or first.get('title') or '')
    near = ' '.join([label, folder_name(cwd)])
    deep = [' '.join((t.get('user_text') or '') for t in run['turns']), first.get('title') or '']
    if is_private([near, first.get('title') or ''], private_words):
        return PRIVATE
    return classify([near] + deep, user_rules)
