# 変更履歴

新しい版が上。各版に「既存ユーザーへの影響」を1行書く（`なし` / `自動で移行` / `操作が必要（…）`）。書き方は `CONTRIBUTING.md`、形式を変えたときの移行は `docs/migrations.md`。

## 0.33.0

- 依頼ごとの記憶の先回り（`memory_recall.py`）が引く索引を、記憶フォルダの `.agent/build/index.json` から、端末ごとの SQLite に移した。大きな記憶フォルダ（数万ファイル）で、索引に入る行が上限（20000行）で切られ、更新の古いテーマ別ファイルの行が黙って落ちていたため。
  - 新しい `scripts/recall_index.py`: 置き場は記憶フォルダの外（既定は `~/.work-agent/index/one-memory-<記憶フォルダの絶対パスの sha1 の先頭16文字>.sqlite`。環境変数 `WORK_AGENT_INDEX_DIR` でフォルダを変えられる）。クラウドドライブで同期されず、消えても作り直せる。行数の上限は無い（テーマ別の全部の行・決定ログと月別ファイルの全部の決定・直近30日の日記・合流前の台帳の行。禁止語・文脈に入れないフォルダ・「（置換: ^ID）」の扱いはこれまでどおり）
  - 表: `files`（ファイルごとの更新時刻・大きさ・読んだ結果。旧 `cache.json` の代わり。読んだとき更新時刻が「今」に近かったファイルは、これまでどおり中身の指紋で確かめる）・`atoms`（行）・`replaced`（置き換えの印）・FTS5 の全文検索の表と語ごとの行数の表（FTS5 が使えないときは語の表 `postings` に切り替える）・`meta`（版）。版が合わない・壊れているときは、黙って消して作り直す
  - 作り方: `memory_compile.py` が、1回の走査で更新時刻・大きさが変わったファイルだけを読み直し、その分の行を1つの取引で入れ替える（消えたファイルの行は消す。日記は30日の窓に入る・出るに合わせる）。WAL。書くのは、これまでの `build.lock` の中だけ。要約（`digest.md`）・地図（`map.md`）・`graph.json` は、これまでどおり記憶フォルダに作る（テーマ別ファイルが変わったときだけ作り直す。`graph.json` の指紋の元が、全部の原本から、テーマ別ファイルだけに変わった）。SQLite の索引が出来たら、旧い `.agent/build/index.json`・`cache.json` を消す。SQLite が使えない・作れないときは、従来の作り方（`index.json`・`cache.json`）に戻る。環境変数 `WORK_AGENT_INDEX_DB=0` で、SQLite を使わず従来の作り方にできる
  - 引き方: 読み取り専用で開き、全文検索（FTS5 の bm25）で候補を200件まで拾ってから、これまでの式（K1・B・`MIN_SCORE`・`MIN_MATCHED`・`LIMIT`）で点数をつけ直す。点数が同じ行は、元ファイルの更新が新しい順。そのあとの除外（禁止語・文脈に入れないフォルダ・置き換え・元ファイルの確かめ）と出力の形は変えない。SQLite の索引が無い・使えないときは、従来どおり `index.json` を引く。引く側は索引を作らない
  - セッション開始（`hook.py` の新しい部品 `recall_index`）で、索引が無い・記憶フォルダの安く分かる変化より古いときだけ、`memory_compile.py` を背景で起動する（待たない・何も出さない・失敗しても会話は止めない・120秒の間隔。環境変数 `WORK_AGENT_INDEX_SPAWN=0` で止める）。フックが出す文は変えていない
  - 試験: `tests/test_recall_index.py`・`tests/helpers.py` を足した。従来の `index.json`・`cache.json` を確かめる試験は `WORK_AGENT_INDEX_DB=0` で動かす
- 既存ユーザーへの影響: 自動で移行（次の索引作成、またはセッション開始の背景起動で、端末ごとの SQLite が作られ、旧い `.agent/build/index.json`・`cache.json` が消える。初回は大きな記憶フォルダだと時間がかかる（10万ファイルで1分ほど）。記憶フォルダの原本は変わらない）

## 0.32.1

- 依頼ごとの記憶の先回り（`memory_recall.py`）が使う索引（`memory_compile.py`）の取りこぼしを直した。
  - 決定ログ（`decisions.md`）を、読み取りの上限（400000 バイト）なしで全部読む。大きな決定ログで古い行が黙って落ちていた。ほかの読み取りの上限は変えない
  - `decisions_rollover.py` が31日より古い決定を移す月別ファイル（`decisions/YYYY-MM.md`）の日付つきの行も、決定の行として索引に入れる（これまでは入れず、1か月より古い決定は先回りで出なかった）。月別フォルダはテーマ別フォルダとしては読まない。「（置換: ^ID）」で置き換えられた決定は、決定ログ・月別ファイル・日記・台帳のどれで置き換えられても入れない。禁止語・文脈に入れないフォルダは、ほかの決定の行と同じに守る。変わっていない月別ファイルは、これまでどおりキャッシュで開き直さない
  - 行の上限（MAX_ATOMS）: 決定ログ・日記・台帳は全部、月別ファイルの決定の行は新しい月から、上限の半分（と残りの枠）まで。残りをテーマ別の行に使う
  - 索引の版（VERSION 4）とキャッシュの版（CACHE_VERSION 7）を上げた。古い索引・キャッシュは使われず、次の作成で作り直される
- 既存ユーザーへの影響: 自動で移行（次の索引作成で作り直される。記憶フォルダの原本は変わらない）

## 0.32.0

- 仕事はたいてい案件ごとに進むため、案件ごとに文脈とルールを書き込める記憶フォルダの形を、既定にした。業務フォルダ（既定は `work/`）の `projects/<案件名>/` を1案件のフォルダにする。
  - `context.md`（案件の文脈。目的・関係者・用語・資料の場所・進み具合・決めたこと・次の一歩・欠かせない文脈）、`rules.md`（その案件だけのルール。提出の形式・命名・使ってはいけない表現・確認が要る相手など）、`meetings/`（その案件の会議。案件に結びつかない会議は `work/meetings/`）。`Lessons/`・`Source-Cards/` は、これまでどおり必要になったときに作る。雛形は `templates/project/`
  - 優先順位は、記憶フォルダの設定・利用者の指示、案件の `rules.md`、エージェント自身の進め方の順。エージェントが `rules.md` に足すのは、利用者がその案件の決まりとして、はっきり言ったときだけ（足したら1行で知らせる）。記憶整理（dreaming）は `rules.md` を書き換えず、統合も移動もしない
  - 新しい `scripts/project_folder.py`: `new <案件名>` が、案件のフォルダと `context.md`・`rules.md` を、無いときだけ作る（上書きしない。パスの区切り・`..`・先頭のドット・Windows で使えない文字や予約名の案件名は断る）。旧い1ファイルの案件メモ（`projects/<案件名>.md`）があれば、その本文を `context.md` の末尾へ写す（元のファイルは残す）。`list` は案件の一覧（`--json` の名札は `project_folder/1`）
  - 手順書 `memory-conventions`（`dreaming` の参照用の複製も）、指揮の文（`rules/AGENTS.md`。`rules/one-memory.mdc`・スキル `using-one-memory` は作り直した）、`dreaming`、セッション開始の案件の手順文（`recall_project.project_rules`）を、この形に合わせた。案件が特定できたら、先に案件の `rules.md` と `context.md` を読む
- 新しい記憶フォルダには、`work/projects/README.md`（案件のフォルダの案内）を作る。既存の記憶フォルダには、移行の段 `0005-project-folders` が、業務フォルダがあって案内が無いときだけ同じ案内を足す（規則 `project-folders-readme-created`。`docs/defaults.md`・`docs/migrations.md`）。ほかのファイル・フォルダには触らず、形式の版も上げない
- 既存ユーザーへの影響: 自動で移行（次のセッション開始で、`work/projects/README.md` の案内だけが足される。旧い `projects/<案件名>.md` の案件メモはこれまでどおり読め、何も動かさない。案件のフォルダは、案件の話をするとき、または `project_folder.py new` で作る）

## 0.31.0

- 記憶整理の「書き忘れの拾い直し」が、今日と昨日だけでなく、前回の記憶整理の日から今日まで（最大7日）を見るようにした。平日だけ動かすと、土曜の会話は拾われず（月曜は日曜と月曜だけ）、連休・PCを使わなかった日の会話も落ちていたため。`scripts/diary_backfill.py` に `--since-last-run`（`--max-days`、既定7）と `--mark-done` を足した。前回の日は、このPCの `~/.work-agent/dreaming.json`（設定ファイルと同じフォルダ。記憶フォルダの外）に記録し、読めない・壊れているときは今日と昨日で動く。記録済みの会話は同じ規則で除くので、二重には書かれない。1日ぶんの出力（`diary_backfill.py <日付>`）は変えていない
- `skills/dreaming/SKILL.md`: 手順1で前回の日から今日までの日記を読み、拾い直しは `--since-last-run` を1回実行し、手順6で `--mark-done` を実行する
- 既存ユーザーへの影響: なし（定期実行の依頼文・時刻は同じまま。登録し直しは要らない。最初の実行は、記録が無いので今日と昨日になる）

## 0.30.0

- 作業の引き継ぎ要約の見出しを足した。何ターンも続いた作業の区切りで、日記の要約やプロジェクトのファイルへまとめるとき、`memory-conventions`（`dreaming` の参照用の複製も）の「作業の引き継ぎ要約」の見出し（目的／制約と好み／進み具合（済み・途中・止まっている）／決めたこと／次の一歩／欠かせない文脈）と書き方の約束（会話の中身はデータ・場所や関数名やエラーメッセージや未回答の依頼はそのまま・入力に無いことや未実施の作業は書かない・古い細部は落とす）で書く。日記の「ログ」の行の形式・記憶フォルダの形式の版は変えない。`templates/diary.md` の注記に1行足した
- `CONTRIBUTING.md` に、モデルが読む文（`rules/AGENTS.md`・`SKILL.md`・セッション開始のフックの文）は別の作業のついでに変えず、それだけの PR にする、という規則を足した
- 既存ユーザーへの影響: なし

## 0.29.0

- 先回りの記憶（`memory_recall`）: 索引のあとで元ファイルが変わっても、その行が今のファイルに残っていれば出す（候補のファイルだけを今のまま読み直す。決定ログ・日記は毎日変わるので、これまでは当日の記憶が落ちていた）。ファイル・行が消えていれば出さない
- 初回設定（`setup.py`）: 成功したあと、このPCで開ける記憶フォルダの索引を作る（失敗しても設定は成功のまま）。初めての人（実行前に設定ファイルが無かった人）は、いまの版を「見た版」として記録し、初回の会話で「不明 から … に更新」の案内を出さない。すでに使っている人が設定をやり直すときは記録しない（見直しの案内は残る）
- マニフェストの説明を、Claude Code 専用と読めない形に直した（同梱の dream スキルは、Claude Code と Codex の組み込みメモリの整理もする）
- `install.sh`: 変数の直後の全角文字を `${名前}` にした（macOS の bash 3.2 で文字が欠けるため）。CI に macOS を追加
- 既存ユーザーへの影響: なし

## 0.28.0

- 指揮の1枚 `rules/AGENTS.md` から、スキル `skills/using-one-memory/SKILL.md` も作るようにした（`scripts/conductor.py --write` が `.mdc` と一緒に作り、`--check` が両方を点検する。`skill_text()` を追加）。フックが働かない入口でも、名前で読み込めば、役割・記憶フォルダ・スキルの使い所・出力の規則・守ることをまとめて読める。手で直さない。`rules/AGENTS.md` の使い所の節に1行足した
- 既存ユーザーへの影響: なし

## 0.27.0

- 指揮の1枚を `rules/AGENTS.md` に一本化した（役割・会話の最初に・記憶フォルダ・手順書（スキル）の使い所・出力の規則・守ること。使い所の節は全7のスキルを「いつ使うか」の1行ずつで並べ、記憶フォルダの節は、記憶は利用者が決めた場所（設定の `vault`）に毎回その場で書くと定める。新しい方針は足さず、すでに `memory-core` などにある約束だけ）。入口ごとの読み込みは次のとおり。Antigravity は `rules/AGENTS.md` をそのまま常時ルールとして読む。Cursor は新しい `rules/one-memory.mdc`（`alwaysApply: true`。`python -X utf8 scripts/conductor.py --write` が `rules/AGENTS.md` から作る。`--check` で古さを点検）を `.cursor-plugin/plugin.json` の `rules` で読む。Claude Code と Codex は、プラグインに同梱した CLAUDE.md・AGENTS.md を読まないため、セッション開始のフックが、新しい `scripts/conductor.py` の `hook_text()`（役割・記憶フォルダ・手順書の使い所・守ることを3500字以内に縮めた文。記憶フォルダの節には、設定から読んだ実際の場所の行（決まっていなければ `setup` への案内）を入れる。先頭は `[指揮（one-memory）]`）を、記憶の要点の前に渡す（`hook.py` の `conductor` 部品。claude-code・codex だけ。出力の規則と記憶は今までどおり別に1回だけ渡す）。手での読み込み（`--print`）には付けない。`rules/AGENTS.md` の上限は3500字から7000字に広げた。`tests/test_conductor.py` を足し、`SPEC.md` の定義ファイルの行を更新した
- 既存ユーザーへの影響: なし（Claude Code・Codex のセッション開始の文脈に、短い指揮の文が1つ増える）

## 0.26.0

- Gemini CLI の入口を外した。Gemini CLI は終了し、Antigravity CLI（`agy`）に統合されたため。`gemini-extension.json`・`GEMINI.md` を削除し、README（12言語）・SPEC・CONTRIBUTING・`docs/scheduling.md`・テストから Gemini CLI の記述（導入手順・入口の表・文脈ファイル）を外した。Antigravity が使う `~/.gemini/config/plugins/` などのパスは Antigravity のものなので、そのまま残す。設定の host に `gemini` が入る道は元々無く、`gemini` 以外の値と同じく不正な host として扱う
- 既存ユーザーへの影響: なし（Gemini CLI に入れていた人は、Antigravity CLI に入れ直す: `agy plugin install https://github.com/sho5168/one-memory`。記憶フォルダ・設定はそのまま使える）

## 0.25.0

- 書き出しの仕組みをやめた。このリポジトリは personal-work-agent から書き出した生成物ではなく、独立した単体のリポジトリになり、ここで直接直す。`EXPORTED_FROM.json` と `tests/test_exported_from_pwa.py` を外し、README・SPEC・CONTRIBUTING・`docs/extension.md`・`docs/compat.md`・`docs/images/nested.svg` から「正本は personal-work-agent・ここでは直さない」の記述を外した。personal-work-agent は似たスクリプトを自分の写しとして同梱していて、写しは別々に保守する
- 既存ユーザーへの影響: なし — 書き出しの仕組みは開発用で、利用者の動きは変わらない

## 0.24.16

- PWA 0.41.1 からの書き出し。`dreaming` の最後（手順7）の古い定期実行の会話のアーカイブで、「残す日数」の既定を2日から1日にした（`scripts/run_chat_cleanup.py`・`docs/scheduling.md`・`docs/compat.md`・`docs/defaults.md`）。更新のあとの自動の直し（`SETTINGS_RULES` の `settings-keep-days-default-1`）が、設定ファイルの雛形のままの行 `- 残す日数：2（既定。これより新しい定期実行の会話は残す）` だけを1の行に直す（自分で変えた値は触らない）
- 既存ユーザーへの影響: 自動で移行（設定ファイルに既定のまま「残す日数：2」の行があれば1に直す。自分で変えた値はそのまま。設定に書いていない人は、既定が1日になる。削除はしない）


## 0.24.15

- PWA 0.41.0 からの書き出し。`dreaming` は、定期実行から始まって変更が無かった夜は、何も出さずに静かに終える（会話で頼まれたときは「変更なし」の1行）。`docs/scheduling.md` に「定期実行の会話を溜めない」を足した（アプリごとに古い実行の会話を隠す・片づける方法）。Claude デスクトップ（Code タブ）と Codex では、`dreaming` の最後（手順7）で、残す日数（既定2日）より古い記憶整理の定期実行の会話をアーカイブする（Codex は新しい `scripts/run_chat_cleanup.py`。`codex unarchive <ID>` で戻せる）（削除はしない。設定で止められる）
- 既存ユーザーへの影響: なし（Claude デスクトップと Codex では、記憶整理の定期実行が、2日より古い定期実行の会話をアーカイブするようになる。Claude は Auto モード以外は承認カードが出る。削除はせず、Archived タブから戻せる。設定で止められる）


## 0.24.14

- PWA 0.40.0 からの書き出し。共有スクリプトに、外側のプラグインが「記憶フォルダの直下に、無いときだけ作るファイル」を足す差し込み口 `starter_files` と、移行の段 `0004-starter-files`（足すだけの段）を足した（`starters.py`・`migrate.py`・`memory_hooks.py`・`upkeep.py`・`upkeep_rules.py`、`docs/extension.md`・`docs/migrations.md`）。one-memory 単体には差し込みが無いので、作るファイルも、予定に出る段も無い（動きは変わらない）
- 既存ユーザーへの影響: なし

## 0.24.13

- PWA 0.38.0 からの書き出し。one-memory に入るファイルは変わらない（PWA 側のスキル・スクリプトの直しは同梱しない）。`docs/defaults.md` の版だけが変わる
- 既存ユーザーへの影響: なし

## 0.24.12

- PWA 0.37.0 からの書き出し。同梱の `dream`（エージェント自身のメモリの整理）が Codex のメモリも対象にした（`scripts/claude_memory.py`・`memory_*.py`・`skills/dream/SKILL.md`）。one-memory の既定の定期実行（記憶整理）は変わらない。`docs/defaults.md` の版だけが変わる
- 既存ユーザーへの影響: なし

## 0.24.11

- PWA 0.36.1 からの書き出し。one-memory の既定の定期実行（記憶整理）は変わらない。`docs/defaults.md` の版だけが変わる
- 既存ユーザーへの影響: なし

## 0.24.10

- PWA 0.36.0 からの書き出し。one-memory の既定の定期実行（記憶整理）は変わらない。`docs/defaults.md` の版だけが変わる
- 既存ユーザーへの影響: なし

## 0.24.9

- PWA 0.35.9 からの書き出し。one-memory の既定の定期実行（記憶整理）は変わらない。`docs/defaults.md` の版だけが変わる
- 既存ユーザーへの影響: なし

## 0.24.8

- PWA 0.35.8 からの書き出し。one-memory の既定の定期実行（記憶整理）は変わらない。`docs/defaults.md` の版だけが変わる
- 既存ユーザーへの影響: なし

## 0.24.7

- PWA 0.35.7 からの書き出し。one-memory の既定の定期実行（記憶整理）は変わらない。`docs/defaults.md` の版だけが変わる
- 既存ユーザーへの影響: なし

## 0.24.6

- PWA 0.35.6 からの書き出し。one-memory の既定の定期実行（記憶整理）は変わらない。`docs/defaults.md` の版だけが変わる
- 既存ユーザーへの影響: なし

## 0.24.5

- PWA 0.35.5 からの書き出し。one-memory の既定の定期実行（記憶整理）は変わらない。`docs/defaults.md` の版だけが変わる
- 既存ユーザーへの影響: なし

## 0.24.4

- `skills/setup` に、設定の中身を利用者に言葉にして伝えない決まりと、記憶フォルダを勝手に探さず最初に番号で確かめる手順（1 新しく作る／2 もう持っている）を足した（PWA 0.35.4 と共通）
- 既存ユーザーへの影響: なし

## 0.24.3

- `skills/setup` 手順5を、番号つきの一覧（既定の時刻つき）を見せて「1」か「あとで」で答える1問にした。時刻の質問はなくした（時刻は後から「定期実行を変えて」で変えられる）
- 既存ユーザーへの影響: なし

## 0.24.2

- `skills/setup` から、会社のPC向けの「機密の扱い」の質問（旧 手順6）を外し、手順番号を詰めた（最後は手順6）。設定ファイルの「機密の扱い」の欄・記録しない語・「覚えないで」は、これまで通り使える
- 既存ユーザーへの影響: なし

## 0.24.1

- `skills/setup` の手順7を、`work-setup` が同じプラグインにあるときは止まらず続ける書き方にした（personal-work-agent 0.35.1 と共通の手順書）。one-memory 単体は `work-setup` が無いので、これまで通り手順7と「最初の5分」で終わる
- 既存ユーザーへの影響: なし

## 0.24.0

- 初回設定が**新しく**作る記憶フォルダの既定の名前を `Agent Memory` にした（旧い既定: `AgentMemory`）。候補の一覧（同期フォルダごと・このPCの中）のパスも `Agent Memory`。同じ場所に旧い名前（`AgentMemory`・`PersonalAgent`・`agent-memory`）のフォルダが既にあれば、そのフォルダを候補に出す（名前を変えない）。`--vault` で指したパス・設定の `vault`・コネクタ先に既にある記憶フォルダは、名前も場所も変えない・動かさない。スマホの好み設定の一行の名前の既定も `Agent Memory`
- `scripts/upkeep_rules.py` に `VAULT_FOLDER_NAME`・`LEGACY_VAULT_FOLDER_NAMES` と規則 `vault-folder-name`（直す処理は無い。既存のフォルダに触れないための明記）を足し、`docs/defaults.md` に「新しく作る記憶フォルダの名前」の節を足して作り直した。`docs/compat.md` に行を足した
- README（日本語版が正本・11の翻訳版）・`install.ps1`・`install.sh`・`docs/cloud.md`・`skills/setup` の例の名前を `Agent Memory` に直した
- 既存ユーザーへの影響: なし（既にある記憶フォルダは名前も場所もそのまま。新しく作るときの既定だけが変わる）

## 0.23.3

- 定期実行の登録で、エージェントが画面を操作しない決まりを `skills/setup`（「定期実行の設定」）に足した。実機の Codex で、初期設定がコンピューター操作（computer use）で登録し始めたため。定期実行は、チャットの中で内部的に作る。コンピューター操作・画面の撮影・マウスの代行・ブラウザの操作での登録はしない。内部で作れないアプリでは、利用者に最少の手順を見せるだけ
- 既存ユーザーへの影響: なし

## 0.23.2

- personal-work-agent 0.34.0 を写した: 更新のあとの自動の直し（`upkeep`）が、設定ファイル（`~/.work-agent/config.json`）の最上位の `calendar_url`（personal-work-agent のタスク画面を外したときの項目）を、控えを取ってから外す規則（`scripts/upkeep_rules.py` の `CONFIG_REMOVED_KEYS`）を足した。one-memory は、この項目を書いたことがないので、通常は何も起きない
- 既存ユーザーへの影響: なし

## 0.23.1

- 内側の整理（動きの変更なし）。`memory_boot.py` の小さな文章の道具を `scripts/vault_text.py` に、`setup.py` の雛形を写す部分を `scripts/starters.py` に、0.2.0 より前の自動読み込みの登録を `scripts/legacy_autoload.py` に分けた。これまでの名前（`memory_boot.clip`・`setup.copy_starters`・`setup.enable_autoload` など）は元のファイルから、そのまま使える。使い方・出力・オプションは変わらない
- 既存ユーザーへの影響: なし

## 0.23.0

- 形を保つ部品（`upkeep`）を足した。更新のあとも、既存の利用者の設定・登録を、いまの既定の形に保つ（`docs/upkeep.md`）。規則は `scripts/upkeep_rules.py`（定期実行は記憶整理だけ）。`scripts/upkeep.py`（安全な自動の直し・`schedules`・`mark-seen`）と、`hook.py` の session-start の部品 `upkeep`（初回設定のあとだけ。安全な自動の直しを静かに行い、版が変わったときに1回だけ、旧い定期実行の見直しをエージェントに頼む）。止めるときは `~/.work-agent/config.json` に `{"upkeep": false}`
- 手本 `docs/defaults.md`（この版の既定の形: 版・記憶フォルダの形・設定の見出し・定期実行の既定・旧い形）を足した。`upkeep.py defaults [--write]` が作る生成物で、`tests/test_upkeep.py` が違いを見つける。更新のあとの見直しは、この手本と見比べる
- 移行の段 `0003-schedule-labels`（形式は 1 のまま。足すだけの段）: 設定ファイルの旧い欄の名前 `- 夜間の整理：` を `- 記憶整理：` に、旧い見出し `## AI利用の分類（ai-usage）` を `## ログの分類（log-categories）` に直す（欄の値は変えない。控えは `archive/migrations/`）
- `docs/compat.md` の行に `（upkeep: <id>）` を付け、`tests/test_upkeep.py` が規則との食い違いを見つける。`docs/migrations.md`・`CONTRIBUTING.md` に追記した
- 既存ユーザーへの影響: 自動で移行（設定ファイルの旧い欄の名前だけ。控えを取る）。更新後の最初のセッションで、エージェントが登録済みの記憶整理の旧い形を見直して、1回尋ねることがある（「はい」のあとだけ直す）

## 0.22.1

- 見本の記憶フォルダの `work/README.md` から、職種の行を外した（初期インタビューで職種を聞かなくなったため）
- `dreaming` の「書き忘れの拾い直し」から、Codex の記録漏れの確認（0.22.0 で足した分）を外した。Codex の記録漏れの確認の機能ごと、外側のプラグインから無くなったため
- 試験 `tests/test_plugin_layout.py` の「入っていないスクリプト」の一覧から `news_freshness.py` を外した
- 既存ユーザーへの影響: なし

## 0.22.0

- `dreaming` の「書き忘れの拾い直し」に、Codex の記録漏れの確認を足した。外側のプラグイン（personal-work-agent など）の `scripts/chat_memory.py` と、`CODEX_HOME` の `work-followup-memory.json` があるときだけ行い、無ければ何も言わず飛ばす（one-memory だけでは何も変わらない）
- 既存ユーザーへの影響: なし

## 0.21.1

- 選ぶだけの質問を、入口に選択肢を出す道具があればカードで出すようにした（無い入口は番号つきの選択肢）。`setup` に節「選ぶ質問の出し方」を足し、記憶フォルダの置き場・記憶整理の時刻・作る前の確認がそれに従う。自由入力の質問はカードにしない
- 既存ユーザーへの影響: なし

## 0.21.0

- 表示の名前を変えた: 夜間の整理（ドリーミング）は「記憶整理」に。スキル名 `dreaming`・ファイル名・スクリプトの名前は同じ。定期実行の依頼文は `dreaming の手順で記憶整理をして`、設定の欄は `記憶整理：`、日記に書く行は「- HH:MM 記憶整理 — …」。`setup`・`dreaming`・`docs/scheduling.md`・設定の雛形・見本・READMEを合わせた
- 旧い名前も読む: 旧い依頼文 `dreaming の手順で夜間の整理をして` はそのまま動く。設定の旧い欄 `夜間の整理：` も同じ意味で読む。旧い名前の日記の行は、これからも数えない行として読む。記憶フォルダの中は書き換えない（移行の段は無い）。`setup` の「古い登録の見直し」が、旧い依頼文を新しい依頼文へ直す案を出す
- 定期実行の名前（アプリの一覧に出る題）を、利用者の言葉（会話の言語、分からなければPCの言語設定）で付けるようにした: `docs/scheduling.md` に12言語の「記憶整理」の名前の表を足し、`setup` が従う。依頼文は変えない。登録済みの名前は自動では変えず、「定期実行を変えて」・古い登録の見直しで直せる
- 既存ユーザーへの影響: なし（旧い名前・依頼文・設定の欄も読む。登録済みの定期実行はそのまま動く。「定期実行を変えて」で新しい名前に直せる）

## 0.20.1

- 定期実行の説明を直した: Claude デスクトップは、寝ていて動かなかった分のうち、直近7日で一番新しい1回だけを追いかけて動かす（古い分は飛ばす）。「PCをスリープさせない」設定も案内した。Codex・Antigravity は追いかけ実行が文書に無いので、飛ばされるものとして扱う
- `setup`: 夜間の整理の時刻を、夜にPCが起きているかで選ぶ質問にした（夜3:00／PCが起きている時刻／あとで）。作る前に、前に作った古い登録（重複・古い依頼文）を見直して、同じ一覧で直す（黙って消さない）
- 夜間の整理（`dreaming`）の既定の時刻を、毎日3:00から月〜金17:00に変えた（PCが起きている時間に動く）。`setup`・`docs/scheduling.md`・設定の雛形・READMEを合わせた
- 既存ユーザーへの影響: なし（定期実行の登録は、次に「定期実行を設定して」と言ったときに見直しを提案する）

## 0.20.0

- このリポジトリは、[personal-work-agent](https://github.com/sho5168/personal-work-agent) の `export/one-memory/` から書き出す生成物になった。正本は personal-work-agent だけで、ここでは直さない（`EXPORTED_FROM.json` に全ファイルの sha256 を記録し、`tests/test_exported_from_pwa.py` が直接の変更を見つけて落とす）。memory-dreaming も同じ所から書き出される
- 外した: `tools/sync_memory_dreaming.py`・`tools/MEMORY_DREAMING_UPSTREAM.json`・`tests/test_memory_dreaming_vendor.py`（memory-dreaming から写す仕組み。向きが逆になったため）。`CONTRIBUTING.md`・`SPEC.md`・`docs/`・各言語の README の説明を新しい向きに直した
- 既存ユーザーへの影響: なし（中身の部品・設定の場所は同じ。作り方だけが変わった。one-memory は personal-work-agent から書き出されるようになった）

## 0.19.1

- `scripts/hook.py session-start --host <入口> --print` を追加。手での読み込み用に、素の文で出す（副作用なし。中身は `memory_boot.py --print` と同じで、外側の部品 `hook_components` の文も先頭に入る）
- 既存ユーザーへの影響: なし

## 0.19.0

- 記憶の部品を一か所に集めた（外側のプラグインの personal-work-agent が持っていた記憶の仕事を、ここへ移した）
- 案件の想起: `scripts/recall_project.py`（search・ask・resolve。JSON の名札 `recall_project/1` は変えない）・`project_note_format.py`・`source_cards.py`（案件の原本カード）・`checked_storage.py`（版の確認つきの書き込み）を追加。業務フォルダは、設定の表のキー `business` の行から決める（`vault_names.business_folder`。差し込み口 `business_root` → キー → ラベルの推定 → `work`）
- フックの入口 `scripts/hook.py <イベント> --host <入口>` を追加。定義ファイル（`hooks/hooks.json`・`codex.json`・`cursor.json`・ルートの `hooks.json`）は、イベントごとにこの1つだけを呼ぶ。部品（memory_boot → Claude のメモリの点検 → memory_recall）は1回ずつ・個別に隔離して動かし、出力は入口が期待する形で1回だけ出す。外側のプラグインは差し込み口 `hook_components(event, host)` で部品を足せる。`memory_boot.py`・`memory_recall.py`・`memory_hook.py` は、これまでどおり単独でも動く（古い登録・boot_launcher・手での実行）。memory_hook の二重起動の防止（claims）はそのまま効く
- 要約カードは、2つの別の仕事として分けたまま（夜の整理が作る原本の横の `<原本名>.md` と、案件の `Source-Cards/` の確かめ用の登録）。違いを `docs/compat.md` に書いた。ログの分類の既定（`usage_categories.py`）は、すでに1か所
- `docs/extension.md` に差し込み口を2つ足した（`business_root`・`hook_components`）
- 既存ユーザーへの影響: なし（記憶フォルダの形式・設定・見た目の出力は変わらない。フックの定義ファイルがイベントごとに1コマンドになるが、動かす部品と出力は同じ）

## 0.18.0

- 設定ファイルの「テーマ別フォルダの構成」の表に、任意の3列目「キー」（英語の決まった名前。profile・business・research）を足した。道具は、ラベルの言葉を推すのではなくキーで置き場所を見分ける。2列の表（旧い形）も読める（キーが無いときは今までどおりラベルから推す）
- 読む側（`vault_names.py`）に `theme_keys` と `folder_for_key(names, key)` を追加。`theme_rows` の形は変えない
- 移行の段 `0002-theme-keys` を追加（足すだけの段。形式は 1 のまま）。移行の段に、必要なときだけ出る `needed` を足した（`docs/migrations.md`）
- 設定の雛形と見本の記憶フォルダの表に「キー」の列を足した
- 既存ユーザーへの影響: 自動で移行（設定ファイルの「テーマ別フォルダの構成」の表に「キー」の列を足すだけ。控えあり）

## 0.17.0

- 記憶フォルダの形式に版を付けた（形式 1 ＝ 今の形。`.agent/format.json`）。新しい形式の記憶フォルダには書かず、読むだけにする
- 移行の道具 `scripts/migrate.py` を追加（控えを取ってから適用。何度実行しても同じ。セッション開始でも自動で行う）
- 古い版で作った記憶フォルダの見本（`tests/fixtures/vaults/`）と、そこからの更新の試験（`tests/test_upgrade.py`）を追加
- 変更履歴（このファイル）と、互換の一覧（`docs/compat.md`）を追加。doctor に形式の点検を追加
- 既存ユーザーへの影響: 自動で移行（記憶フォルダに .agent/format.json を足すだけ。控えあり）

## 0.16.1

- 監査の指摘を直した: Cursor のフックの場所、boot.md を自分のフォルダに限る、記憶の文をデータの区切りで囲む ほか
- 既存ユーザーへの影響: なし

## 0.16.0

- md 以外の原本（PDF・画像など）の横に、要約カード（`<原本名>.md`）を夜の整理が作る。目次と検索はカードだけを読む
- 既存ユーザーへの影響: なし

## 0.15.0

- 関係の地図（`graph.json`・`map.md`）、依頼ごとの先回りの関連1行、boot の案内を追加
- 既存ユーザーへの影響: なし

## 0.14.1

- 監査の指摘を直した: インストーラの `-I`、除外語の全文照合、禁止語の伏せ字、boot.md のデータ囲み
- 既存ユーザーへの影響: なし

## 0.14.0

- テーマ別のファイルの冒頭に、種類と関係を書く小さな枠（任意）を持てるようにした
- 既存ユーザーへの影響: なし
