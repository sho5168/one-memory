"""形を保つ部品（upkeep）の規則。データだけ（処理は scripts/upkeep.py と scripts/migrate.py）。標準ライブラリだけ（Python 3.9 互換）。

プラグインの既定を変える・機能を外す・名前を変える変更をするときは、**ここに規則を足す**（docs/upkeep.md）。足さないと
tests/test_upkeep.py が落ちる。更新のあとも、既存の利用者の登録・設定が、いまの既定の形に保たれる。

- SCHEDULES: いまの既定の定期実行（docs/scheduling.md の表と同じでなければならない。試験が照らす）。old は、このプラグインがかつて作った旧い形
  （旧い名前・旧い依頼文・旧い時刻）。**旧い形と一字一句同じときだけ**、直す案に出す。利用者が自分で変えたもの（名前・時刻・依頼文）は直さない。
- REMOVED_SCHEDULES: かつて登録した定期実行のうち、機能ごと外したもの。残っていれば、消す案に出す。
- SETTINGS_RULES: 記憶フォルダの設定ファイルで、プラグインが書いた旧い欄の名前と、雛形が書いた旧い既定の値の行を、いまの形へ直す規則（移行の段 0003-schedule-labels が使う。行が一字一句同じときだけ。利用者が変えた値は直さない）。
- CONFIG_REMOVED_KEYS: ~/.work-agent の設定ファイル（config.json）から外す、外した機能の項目。
- VAULT_FOLDER_NAME / LEGACY_VAULT_FOLDER_NAMES: 初回設定が**新しく**作る記憶フォルダの既定の名前と、旧い既定の名前。既にある記憶フォルダは、名前を変えない・動かさない（候補では、旧い名前のフォルダが既にあればそれを使う）。
- VAULT_FILE_RULES: 記憶フォルダに、無いときだけ作るファイル（移行の段 0004-starter-files・0005-project-folders が行う。既にあるファイルには触らない）。plugins に挙げたプラグインだけ。
- NO_RULE: docs/compat.md に載る旧い形のうち、規則が要らないもの（利用者の文章・日記など）と、その理由。
- アプリに登録された定期実行はスクリプトからは読めない。エージェントが、`python -X utf8 scripts/upkeep.py schedules` の一覧と見比べる。

規則の id は docs/compat.md の行に `（upkeep: <id>, …）` と書いて結びつける（規則が要らない行は `（upkeep: なし）`）。
"""

# 同じ手順書の定期実行が2つ以上あるとき（時刻だけ違う場合を除く）は、重複として1つにする案を出す
DUPLICATE_RULE = '同じ依頼文の定期実行が2つ以上ある（このプラグインが重ねて作ったもの）→ 1つにする案（消すほうは、利用者に選んでもらう）'

# 記憶整理はクラウドだけ（0.41.0 から）
CLOUD_RULE = ('記憶整理はクラウドの定期実行だけ。このPCに登録した記憶整理は、時刻を変えていても消す案を出す。記憶フォルダがクラウドドライブにあり、'
              'アプリにクラウドの定期実行があれば、同じ依頼文でクラウド（火〜土 2:00）に登録する案も出す。できないときは「記憶整理をして」と頼めば動く、と添える。'
              '両方は残さない。「はい」をもらうまで変えない')

# 利用者が変えたものは、直さない（名前・時刻・依頼文のどれも、旧い形と一字一句同じときだけ直す）
LEAVE_RULE = '旧い形と一字一句同じでないもの（利用者が自分で変えた名前・時刻・依頼文）は、直さない・一覧にも入れない'

PWA = 'personal-work-agent'
ONE = 'one-memory'

# kind: name（定期実行の名前）・request（依頼文）・time（時刻）。since: 今の形に変わった版（そのプラグインの版ではなく PWA の版）。
SCHEDULES = [
    {
        'id': 'memory-tidy',
        'plugins': (PWA, ONE),
        'name': '記憶整理',
        'time': '火〜土 2:00',
        'cloud_only': True,   # クラウドの定期実行だけ。旧い時刻（このPC向け）の登録は、消す案に出す
        'request': 'dreaming の手順で記憶整理をして',
        'old': [
            {'kind': 'time', 'value': '毎日 3:00', 'since': '0.115.0', 'cloud': True, 'note': '旧い既定。火〜土 2:00 へ'},
            {'kind': 'name', 'value': '夜間の整理', 'since': '0.29.0'},
            {'kind': 'request', 'value': 'dreaming の手順で夜間の整理をして', 'since': '0.29.0'},
            {'kind': 'time', 'value': '月〜金 17:00', 'since': '0.89.0', 'note': '旧いこのPC向けの既定'},
            {'kind': 'time', 'value': '月〜金 16:45', 'since': '0.89.0', 'note': '旧いこのPC向けの既定'},
        ],
    },
    {
        'id': 'briefing',
        'plugins': (PWA,),
        'name': '今日の予定',
        'time': '月〜金 8:45',
        'request': 'briefing の手順で今日の予定を作って届けて',
        'old': [
            {'kind': 'time', 'value': '月〜金 9:00', 'since': '0.35.8', 'note': '旧い既定。月〜金 8:45 へ'},
        ],
    },
    {
        'id': 'self-improve',
        'plugins': (PWA,),
        'name': 'Agent自己改善',
        'time': '月〜金 16:40',
        'request': 'self-improvement の手順でAgent自己改善をして',
        'old': [
            {'kind': 'name', 'value': 'エージェント自己改善', 'since': '0.35.2'},
            {'kind': 'request', 'value': 'self-improvement の手順でエージェント自己改善をして', 'since': '0.35.2'},
            {'kind': 'name', 'value': '自己改善の点検', 'since': '0.29.0'},
            {'kind': 'request', 'value': 'self-improvement の手順で自己改善の点検をして', 'since': '0.29.0'},
            {'kind': 'request', 'value': 'self-improvement の手順で週次の自己改善の点検をして', 'since': '0.29.0'},
            {'kind': 'time', 'value': '毎週土曜 8:00', 'since': '0.29.0', 'note': '旧い既定。月〜金 16:40 へ'},
            {'kind': 'time', 'value': '月〜金 16:45', 'since': '0.36.1', 'note': '旧い既定。月〜金 16:40 へ'},
            {'kind': 'time', 'value': '月・水・金 10:00', 'since': '0.35.9', 'note': '旧い既定。月〜金 16:40（毎営業日。提案が無い日は静かに終える）へ'},
        ],
    },
    {
        'id': 'mail',
        'plugins': (PWA,),
        'name': 'メールの確認',
        'time': '毎日 8:30・12:00・15:00・16:30',
        'request': 'mail-check の手順でメールを確認して',
        'old': [
            {'kind': 'time', 'value': '毎日 8:30・12:00・15:00・16:40', 'since': '0.36.1', 'note': '旧い既定。毎日 8:30・12:00・15:00・16:30 へ'},
            {'kind': 'time', 'value': '毎日 9:15・12:00・18:00', 'since': '0.35.5', 'note': '旧い既定。毎日 8:30・12:00・15:00・16:30 へ'},
            {'kind': 'time', 'value': '毎日 9:00・12:00・15:00・18:00', 'since': '0.35.6', 'note': '旧い既定。毎日 8:30・12:00・15:00・16:30 へ'},
            {'kind': 'time', 'value': '毎日 8:45・12:00・15:00・16:45', 'since': '0.35.8', 'note': '旧い既定。毎日 8:30・12:00・15:00・16:30 へ'},
        ],
    },
    {
        'id': 'weekly-report',
        'plugins': (PWA,),
        'name': '週次活動レポート',
        'time': '毎週月曜 9:00',
        'request': 'ai-usage の手順で週次活動レポートを作って（先週ぶん）',
        'old': [
            {'kind': 'name', 'value': 'AI利用の図', 'since': '0.29.0'},
            {'kind': 'request', 'value': 'ai-usage の手順で今週のAI利用の図を作って', 'since': '0.29.0'},
            {'kind': 'time', 'value': '毎週日曜 20:00', 'since': '0.29.0', 'note': '旧い既定。毎週月曜 9:00（先週ぶん）へ'},
            {'kind': 'time', 'value': '毎週金曜 16:15', 'since': '0.35.5', 'note': '旧い既定。毎週月曜 9:00（先週ぶん）へ'},
            {'kind': 'time', 'value': '毎週金曜 16:30', 'since': '0.35.7', 'note': '旧い既定。毎週月曜 9:00（先週ぶん）へ'},
            {'kind': 'time', 'value': '毎週金曜 16:50', 'since': '0.36.0', 'note': '旧い既定。毎週月曜 9:00（先週ぶん）へ'},
            {'kind': 'request', 'value': 'ai-usage の手順で週次活動レポートを作って', 'since': '0.36.0', 'note': '旧い依頼文。先週ぶんを月曜に作る依頼文へ'},
        ],
    },
    {
        'id': 'monthly-report',
        'plugins': (PWA,),
        'name': '月次活動レポート',
        'time': '毎月の最初の平日 9:10',
        'request': 'ai-usage の手順で月次活動レポートを作って（先月ぶん。月の最初の平日だけ）',
        'old': [
            {'kind': 'name', 'value': 'AI利用の図', 'since': '0.29.0'},
            {'kind': 'request', 'value': 'ai-usage の手順で今月のAI利用の図を作って（今月の最後の平日だけ）', 'since': '0.29.0'},
            {'kind': 'request', 'value': 'ai-usage の手順で月次活動レポートを作って（今月の最後の平日だけ）', 'since': '0.36.0', 'note': '旧い依頼文。先月ぶんを月初に作る依頼文へ'},
            {'kind': 'time', 'value': '毎月の最後の平日 16:30', 'since': '0.36.0', 'note': '旧い既定。毎月の最初の平日 9:10（先月ぶん）へ'},
        ],
    },
]

# 機能ごと外した定期実行。request_equals は一字一句同じ依頼文、request_contains はその語を含む依頼文（承認済みの利用者の文面で作られたもの）
REMOVED_SCHEDULES = [
    {
        'id': 'daily-check',
        'plugins': (PWA,),
        'names': ('日次点検', 'Daily record check'),
        'time': '月〜金 16:45',
        'request_equals': ('定期実行ガイドの日次点検に従い、チャットの記録漏れを確認して',),
        'request_contains': (),
        'removed': '0.31.0',
        'action': 'delete',
        'reason': '日次点検は記憶整理に統合され（0.30.0）、チャットの記録漏れの確認は外した（0.31.0）。動くのは日記の拾い直しだけで、記憶整理が同じことをする',
    },
    {
        'id': 'task-completion-check',
        'plugins': (PWA,),
        'names': ('定期完了確認',),
        'time': '',
        'request_equals': (),
        'request_contains': ('定期完了確認',),
        'removed': '0.31.0',
        'action': 'delete',
        'reason': '定期のタスク完了確認は外した（手順が無い）。タスク管理は残り、朝の今日の予定に今日のタスクを渡す',
    },
    {
        'id': 'agent-memory-tidy',
        'plugins': (ONE,),
        'names': (),
        'time': '',
        'request_equals': ('dream の手順でメモリを整理して',),
        'request_contains': (),
        'removed': '0.36.0',
        'action': 'delete',
        'reason': 'AI 本体のメモリの整理（dream）は、このプラグインから外した。手順が無いので、この定期実行は消してよい',
    },
]

# 記憶フォルダの設定ファイルの旧い欄。kind: line-prefix（行の頭が old の行の頭を new にする。値は利用者のものなので変えない）
# ・line（行が old と一字一句同じとき、new にする）。unless_present: 設定ファイルにこの頭の行がすでにあるときは直さない。
SETTINGS_RULES = [
    {
        'id': 'settings-label-memory-tidy',
        'kind': 'line-prefix',
        'old': '- 夜間の整理：',
        'new': '- 記憶整理：',
        'unless_present': '- 記憶整理：',
        'since': '0.29.0',
    },
    {
        'id': 'settings-heading-log-categories',
        'kind': 'line',
        'old': '## AI利用の分類（ai-usage）',
        'new': '## ログの分類（log-categories）',
        'unless_present': '## ログの分類',
        'since': '0.9.0',
    },
    {
        # 「残す日数」の既定を 2日 → 1日（0.41.1。Sho の決定 2026-12-11）。雛形が書いた行と一字一句同じときだけ直す（自分で変えた値は触らない）
        'id': 'settings-keep-days-default-1',
        'kind': 'line',
        'old': '- 残す日数：2（既定。これより新しい定期実行の会話は残す）',
        'new': '- 残す日数：1（既定。これより新しい定期実行の会話は残す）',
        'since': '0.41.1',
    },
]

# ~/.work-agent の設定ファイル（config.json）の最上位から外す項目。calendar_url は、外したタスクの画面（0.34.0）の「予定を開く」リンクの上書きだった。
# （paths の中の calendar_events は、最上位ではないので外さない。読まれないだけで害はない）
CONFIG_REMOVED_KEYS = ('calendar_url',)

# 記憶フォルダに、無いときだけ作るファイル（初回設定と、更新のあとの自動の直しの両方。中身は外側のプラグインの差し込み memory_extension.starter_files）。
# 既にあるファイル（利用者が書いたもの・名前を変えたもの）は、読みもしない・書き換えもしない。one-memory 単体には差し込みが無いので、tasks.md は作らない（案件の案内 work/projects/README.md は雛形と移行の段 0005 が作る）。
VAULT_FILE_RULES = [
    {
        'id': 'task-list-created',
        'plugins': (PWA,),
        'file': 'tasks.md',
        'role': 'タスク管理ファイル（設定の「起点ファイルの実名」で名前を変えてよい）',
        'content': '空のタスク一覧（先頭の行が `<!-- task-memory:v1 -->` の形式と、短い説明）',
        'since': '0.89.0',
        'note': '朝の今日の予定が、無いファイルを読んで止まらないようにするため。設定の paths.task_list で別の置き場を決めている人には作らない',
    },
    {
        # 案件ごとのフォルダ（<業務フォルダ>/projects/<案件名>/ に context.md・goal.md・principles.md）を既定にする。更新で作るのは、置き場の案内だけ（移行の段 0005-project-folders）。
        # 案件のフォルダと中の md は、案件を作るとき（scripts/project_folder.py new）に作る。旧い1ファイルの案件メモ（projects/<案件名>.md）は、読み続け、動かさない
        'id': 'project-folders-readme-created',
        'plugins': (ONE,),
        'file': 'work/projects/README.md',
        'role': '案件のフォルダの置き場の案内（業務フォルダの projects/。業務フォルダの名前は設定の表のキー business で変えてよい）',
        'content': '案件ごとのフォルダの構成の案内（雛形 templates/folders/projects/README.md）。1案件のフォルダは context.md（今の状態）・goal.md（目標）・principles.md（原則）と meetings/。'
                   'すでにあるファイル・フォルダには触らない。業務フォルダが無い記憶フォルダには、フォルダを新しく作らない',
        'since': '0.32.0',
        'note': '仕事は案件ごとに進むため、案件ごとの文脈とルールを書く場所を、既定の形として用意するため。'
                '案件の決まり（principles.md の「守ること」）は、記憶フォルダの設定・利用者の指示の次に優先し、エージェントは利用者がはっきり言ったときだけ足す。記憶整理（dreaming）は書き換えない',
    },
]

# 初回設定が新しく作る記憶フォルダの名前（0.35.0 から。Sho の決定 2026-12-10）。旧い既定の名前（one-memory は AgentMemory、PWA は PersonalAgent。agent-memory は、手で付けた名前の例）
# のフォルダが同じ場所に既にあれば、そのフォルダを使う。利用者が自分で付けた名前も、そのまま使う。名前を変える移行・直しの規則は無い。
VAULT_FOLDER_NAME = 'Agent Memory'
LEGACY_VAULT_FOLDER_NAMES = ('AgentMemory', 'PersonalAgent', 'agent-memory')

# docs/compat.md の行のうち、規則が要らないもの。id（compat の行の `upkeep: なし` と別に、理由を残す）: 理由
NO_RULE = {
    'project-rules-merged': '案件の rules.md を principles.md にまとめた。rules.md は利用者の文章なので、記憶整理が行を移すまで読み続ける。スクリプトの自動の直しでは動かさない',
    'diary-year-month': '日記の置き場を年/月のフォルダにした。直下の日記は利用者のデータなので、記憶整理が移すまで読み続ける。スクリプトの自動の直しでは動かさない',
    'merged-memory-index': '手順書 memory-index を memory-conventions の参照資料にまとめた（0.62.0）。定期実行も設定もこの名前を持たないので、直す規則は無い',
    'removed-settings-permissions': '記憶フォルダの設定ファイルで許可を増やすのをやめた（決まりは好み設定）。設定に残った権限の節は利用者の文章なので、書き換えない・消さない',
    'defaults-not-copied': '記憶フォルダの雛形（設定・目次・README）に既定を写すのをやめた。写ってある分は記憶整理が片づける（利用者が変えた表・行は残す）',
    'removed-summary-cards': '要約カードを作る機能を外した。記憶フォルダの資料と作成済みのカードは利用者のファイルなので、動かさない・消さない。設定の上限の欄は読まないだけ',
    'vault-goal-lowercase': '目標の一覧の既定の名前を goal.md にした（旧い既定は GOAL.md）。既にある記憶フォルダの GOAL.md は利用者のファイルなので、自動では改名しない（設定の「起点ファイルの実名」の名前を使う）',
    'removed-boot-file': '記憶の要点の写し（.agent/boot.md）をなくした。目次に2節を足して、自動で作った boot.md を案内に置き換えるのは移行の段 0007-entry-in-index が行う。手書きの boot.md は利用者のものなので変えない',
    'diary-old-names': '日記のログの旧い名前の行は、利用者のデータ。書き換えない（数えない行として読み続ける）',
    'removed-news': '設定に残ったニュースの欄は、読まないだけ。利用者の文章なので消さない',
    'removed-task-screen': 'タスクの画面は、規則の対象になる定期実行を持たなかった。設定の calendar_url は CONFIG_REMOVED_KEYS で外す。記憶フォルダの予定ファイルは、利用者のファイルなので消さない（読まないだけ）',
    'vault-folder-name': '新しく作る記憶フォルダの既定の名前を Agent Memory にした（旧い既定は AgentMemory・PersonalAgent）。既にある記憶フォルダの名前は変えない・動かさない。候補の一覧では、同じ場所に旧い名前のフォルダがあればそれを出す。直す規則は無い',
    'removed-run-chat-cleanup': '記憶整理の最後の「古い定期実行の会話の片づけ」は外した。設定の欄「古い定期実行の会話のアーカイブ」「残す日数」は、読まないだけ。利用者の文章なので消さない',
    'removed-domain-modules': '設定に残った表・職種の行は、読まないだけ。利用者の文章なので消さない',
    'removed-old-version-cleanup': '旧い台帳（ledger/）の引き上げを外した。記憶フォルダの中の利用者のファイルなので、動かさない・消さない（読まないだけ）',
    'merged-memory-entry': '手順書 memory-bootstrap を memory-core にまとめた（0.53.0）。定期実行も設定もこの名前を持たないので、直す規則は無い。専用スキルに旧い名前が残っていても、利用者の文章なので書き換えない',
    'merged-memory-core': '手順書 memory-core を memory-conventions にまとめた（0.57.0）。定期実行も設定もこの名前を持たないので、直す規則は無い。専用スキルに旧い名前が残っていても、利用者の文章なので書き換えない',
    'removed-archive-folder': '記憶フォルダの archive/ を既定の構成から外した。すでにある archive/ は利用者のデータなので、動かさない・消さない（想起や点検からは、今までどおり外す）',
    'removed-old-autoload': '利用者の settings.json は書き換えない。公開前の数日だけあった方式で、残っていても会話は止まらない（二重に読み込まれることはある）',
    'removed-source-cards': '案件の原本カードは、登録する手順が無かった。利用者が自分で置いたファイルは残す',
}


def rule_ids():
    """規則の id（compat の行の `upkeep:` が指してよい名前）。"""
    ids = {s['id'] for s in SCHEDULES} | {s['id'] for s in REMOVED_SCHEDULES} | {r['id'] for r in SETTINGS_RULES} | {r['id'] for r in VAULT_FILE_RULES} | set(NO_RULE)
    return ids


def for_plugin(items, plugin):
    """plugins に plugin を含む項目だけ（plugins の無い項目は全部のプラグイン向け）。"""
    return [i for i in items if 'plugins' not in i or plugin in i['plugins']]
