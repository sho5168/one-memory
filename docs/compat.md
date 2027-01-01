# 互換の一覧

古い形（名前・書式・方式）を読み続けるための処理を、ここに1か所で並べる。今は残しているが、いずれ外す。

| 何を読むか | どこ | 入った版 | 外す予定 |
|---|---|---|---|
| 案件のフォルダの旧い `rules.md`。`principles.md` の「守ること」と同じに扱い、記憶整理が移す （upkeep: project-rules-merged） | `scripts/recall_project.py`・`project_folder.py`・`skills/memory-conventions`・`skills/dreaming`・`rules/AGENTS.md` | 0.63.0 | 未定（`rules.md` が残らなくなってから） |
| 日記の旧い置き場（日記フォルダの直下の `YYYY-MM-DD.md`）。既定は `YYYY/MM/YYYY-MM-DD.md` になった。直下の日記も読み、記憶整理が移す （upkeep: diary-year-month） | `scripts/vault_names.py`（`diary_files`・`diary_path`）・`skills/dreaming/SKILL.md` | 0.59.0 | 未定（直下の日記が残らなくなってから） |
| 旧名の設定ファイル `設定.md`（`settings.md` が先、無ければ読む） | `scripts/vault_names.py`（`SETTINGS_NAMES`）・`vault_settings.py`・`setup.py`（あれば設定ファイルを作らない）、`skills/memory-conventions` | 0.1.0（最初から） | 未定（移行の道具へ移したあと。`settings.md` へ名前を変える段として） |
| 新しく作る記憶フォルダの既定の名前を `Agent Memory` にした（旧い既定は `AgentMemory`）。同じ場所に旧い名前のフォルダが既にあれば、候補の一覧でもそのフォルダを出す。既にある記憶フォルダは、名前を変えない・動かさない （upkeep: vault-folder-name） | `scripts/setup.py`（`existing_or_default`・`LEGACY_FOLDER_NAMES`）・`scripts/upkeep_rules.py`（`LEGACY_VAULT_FOLDER_NAMES`） | 0.24.0 | 未定（旧い名前の記憶フォルダが残らなくなってから。利用者のフォルダなので、こちらからは動かさない） |
| 設定ファイルの旧い見出し「AI利用の分類」（「ログの分類」が無いときだけ）。移行の段 `0003-schedule-labels` が、見出しの行が `## AI利用の分類（ai-usage）` と一字一句同じときだけ、新しい見出しに直す （upkeep: settings-heading-log-categories） | `scripts/usage_categories.py`（`LEGACY_HEADINGS`） | 0.9.0（推測。0.3.0 の追加時からの可能性） | 未定（移行の道具へ移したあと） |
| 設定の旧い欄「残す日数」（古い定期実行の会話のアーカイブ）の既定を 2日から1日にした。雛形が書いた旧い既定の行 `- 残す日数：2（既定。これより新しい定期実行の会話は残す）` と一字一句同じときだけ、移行の段 `0003-schedule-labels` が1の行に直す（控えを取ってから。自分で変えた値・書き方を変えた行は直さない）（upkeep: settings-keep-days-default-1） | `scripts/upkeep_rules.py` | 0.41.1 | 未定（旧い既定の行を持つ利用者が残らなくなったら） |
| 旧い表示名「夜間の整理」（0.21.0 で「記憶整理」に改名）を読む: 旧い依頼文 `dreaming の手順で夜間の整理をして` で始まる会話を、自動の実行として扱う（要約しない）。設定の欄 `夜間の整理：` を `記憶整理：` と同じ意味で読む。移行の段 `0003-schedule-labels` が、欄の名前だけを `記憶整理：` に直す（控えを取ってから。値は変えない。新しい欄がすでにあるときは直さない）。雛形の差し込み口は、新しい欄が無ければ旧い欄の次に足す （upkeep: memory-tidy, settings-label-memory-tidy） | `skills/dreaming/SKILL.md`・`skills/setup/SKILL.md`・`docs/scheduling.md`・`scripts/memory_extension.py`（外側のプラグイン側の差し込み）・`scripts/usage_categories.py` が読む日記の行の目印 | 0.21.0 | 未定（旧い依頼文で登録した定期実行・旧い欄の設定ファイルが残らなくなってから。0.22.0 より前には外さない） |
| 旧いプラグイン名 `agent-memory-dreaming`（入っているとみなす・導入先の探索） | `scripts/plugin_identity.py`（`LEGACY`・`KNOWN`）・`doctor.py`・`work_host.py` | 0.9.0 | 未定（旧名の利用者がいなくなってから） |
| 日記のログの古い形の行（`- HH:MM 内容`。`--time` で書ける） | `scripts/memory_append.py`・`vault_tools.py`（`LOG_LINE`） | 0.1.0（最初から） | 未定（記憶フォルダの古い行は書き換えないので、読む処理は残す） |
| 旧名の `now_jst`・`today_jst`（中身はローカル時刻） | `scripts/vault_tools.py` | 0.10.1（日付をローカル時刻にそろえたとき） | 未定（外側のプラグインが使わなくなってから） |
| `setup.py` の `work_pc` 引数（互換のため受け取るだけ） | `scripts/setup.py` | 0.1.0（推測） | 未定 |
| 記憶フォルダの形式の印が無い（legacy）ものを形式 1 として読む | `scripts/vault_format.py`・`migrate.py` | 0.17.0 | 移行で印を足したあとも、印の無いフォルダは読めるまま残す |
| 設定ファイルの「テーマ別フォルダの構成」の表が2列（キーの列が無い）のとき、ラベルの言葉（好み・本人 など）から置き場所を推す | `scripts/vault_names.py`（`theme_hint`） | 0.18.0 | 3列目のキーが入る移行（`0002-theme-keys`）のあとも、2列の表は読めるまま残す（キーがある表はキーが先） |
| 設定ファイルの表のキー列が無い（2列の）とき、案件・業務のフォルダをラベルの言葉（案件・業務・仕事。進め方・好み・人の行は後回し）から推す | `scripts/vault_names.py`（`business_folder`） | 0.19.0（personal-work-agent の `agent_paths` から移した） | 0.18.0 の移行（`0002-theme-keys`）のあとも、2列の表は読めるまま残す（キーがある表はキーが先） |
| 旧い単独のフックの呼び方（`memory_boot.py`・`memory_recall.py` を、定義ファイルや古い登録が直接呼ぶ） | `scripts/memory_boot.py`・`memory_recall.py` | 0.19.0（定義ファイルが `hook.py` に変わった版） | 未定（古い登録が残っていないと分かってから。当面は単独でも同じ出力で動く） |
| 外した AI 本体のメモリの整理（`dream` スキルと点検のフック）。記憶フォルダの記憶整理（`dreaming`）は残る （upkeep: agent-memory-tidy） | 自分で作った「dream の手順でメモリを整理して」の定期実行は、手順が無いので消してよい（知らせるのは `scripts/upkeep_rules.py`） | 0.36.0 | 未定 |
| 前の版の `archive/`（記憶フォルダの退避先）。作るのはやめた。すでにあるものは、想起・点検・競合の確認から今までどおり外し、`archive/skill-tests/` の試験の記録は読み続ける（upkeep: removed-archive-folder） | `scripts/vault_names.py`（`アーカイブフォルダ`） | 0.45.0 | 未定（利用者の `archive/` が残らなくなってから） |
| 要約カード（md 以外の原本の横の `<原本名>.md` を記憶整理が作る機能と、`vault_check.py` の `cards_*`）を外した。記憶フォルダの資料と作成済みのカードは残り、設定の「要約カードを作る原本の上限（MB）」の行は読まれないだけ （upkeep: removed-summary-cards） | `skills/dreaming/SKILL.md`・`scripts/vault_check.py` | 0.58.0 | なし |
| 記憶整理の最後の「古い定期実行の会話の片づけ」（Claude デスクトップの Code タブ。記憶整理がクラウドだけになり、ほぼ動かなくなった） （upkeep: removed-run-chat-cleanup） | 設定の欄「古い定期実行の会話のアーカイブ」「残す日数」は読まないだけで残ってよい。古い実行の会話は、アプリで手でアーカイブする | 0.46.0 |
| 手順書 `memory-index`。目次の作り方は `memory-conventions` の参照資料 （upkeep: merged-memory-index） | 専用スキルに旧い名前が残っていても、そのままでよい | 0.62.0 |
| 記憶フォルダの設定ファイル（`settings.md`）で許可を増やすこと（取り消せない操作の扱いなど） （upkeep: removed-settings-permissions） | 利用者ごとの決まりはアプリの好み設定に書く。設定に残った節は読まないだけで消さない | 0.62.0 |
| 記憶の要点を写した `.agent/boot.md`（フックの無い入口向け）と `memory_boot.py --write-file`。入口は目次の先頭の2節にした。自動で作った `boot.md` は、移行の段 `0007-entry-in-index` が控えを取って目次への案内に置き換える（古い好み設定の一行でも目次にたどり着く） （upkeep: removed-boot-file） | 手書きの `boot.md` は変えない（読まれ続けるので、要らなければ利用者が消すか、好み設定の一行を直す） | 0.47.0 |

## 規則

- 旧い形を持つもの（定期実行の名前・時刻・依頼文、設定の欄の名前）を変える、または機能を外すときは、`scripts/upkeep_rules.py` に規則を足し、この表の行の頭に `（upkeep: <規則の id>）` を付ける（`docs/upkeep.md`）。足さないと `tests/test_upkeep.py` が落ちる
- 新しい互換（旧い形を読み続ける処理）は、この表に足す。足す前に、**移行の段（`scripts/migrate.py`。`docs/migrations.md`）として実装できないか**を考える。段にすれば、控えを取って新しい形へ直せるので、互換の処理を外せる
- 表の「入った版」は `git log -S` で調べた版。確かでないものは「推測」と書く
