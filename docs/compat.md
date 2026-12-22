# 互換の一覧

古い形（名前・書式・方式）を読み続けるための処理を、ここに1か所で並べる。今は残しているが、いずれ外す。

| 何を読むか | どこ | 入った版 | 外す予定 |
|---|---|---|---|
| 旧名の設定ファイル `設定.md`（`settings.md` が先、無ければ読む） | `scripts/vault_names.py`（`SETTINGS_NAMES`）・`vault_settings.py`・`setup.py`（あれば設定ファイルを作らない）、`skills/memory-conventions` | 0.1.0（最初から） | 未定（移行の道具へ移したあと。`settings.md` へ名前を変える段として） |
| 新しく作る記憶フォルダの既定の名前を `Agent Memory` にした（旧い既定は `AgentMemory`）。同じ場所に旧い名前のフォルダが既にあれば、候補の一覧でもそのフォルダを出す。既にある記憶フォルダは、名前を変えない・動かさない （upkeep: vault-folder-name） | `scripts/setup.py`（`existing_or_default`・`LEGACY_FOLDER_NAMES`）・`scripts/upkeep_rules.py`（`LEGACY_VAULT_FOLDER_NAMES`） | 0.24.0 | 未定（旧い名前の記憶フォルダが残らなくなってから。利用者のフォルダなので、こちらからは動かさない） |
| 設定ファイルの旧い見出し「AI利用の分類」（「ログの分類」が無いときだけ）。移行の段 `0003-schedule-labels` が、見出しの行が `## AI利用の分類（ai-usage）` と一字一句同じときだけ、新しい見出しに直す （upkeep: settings-heading-log-categories） | `scripts/usage_categories.py`（`LEGACY_HEADINGS`） | 0.9.0（推測。0.3.0 の追加時からの可能性） | 未定（移行の道具へ移したあと） |
| 設定の旧い欄「残す日数」（古い定期実行の会話のアーカイブ）の既定を 2日から1日にした。雛形が書いた旧い既定の行 `- 残す日数：2（既定。これより新しい定期実行の会話は残す）` と一字一句同じときだけ、移行の段 `0003-schedule-labels` が1の行に直す（控えを取ってから。自分で変えた値・書き方を変えた行は直さない）（upkeep: settings-keep-days-default-1） | `scripts/run_chat_cleanup.py`（`DEFAULT_KEEP_DAYS`）・`skills/dreaming/SKILL.md`・`templates/settings.md` | 0.41.1 | 未定（旧い既定の行を持つ利用者が残らなくなったら） |
| 旧い表示名「夜間の整理」（0.21.0 で「記憶整理」に改名）を読む: 旧い依頼文 `dreaming の手順で夜間の整理をして` で始まる会話を、自動の実行として扱う（要約しない）。設定の欄 `夜間の整理：` を `記憶整理：` と同じ意味で読む。移行の段 `0003-schedule-labels` が、欄の名前だけを `記憶整理：` に直す（控えを取ってから。値は変えない。新しい欄がすでにあるときは直さない）。雛形の差し込み口は、新しい欄が無ければ旧い欄の次に足す （upkeep: memory-tidy, settings-label-memory-tidy） | `skills/dreaming/SKILL.md`・`skills/setup/SKILL.md`・`docs/scheduling.md`・`scripts/memory_extension.py`（外側のプラグイン側の差し込み）・`scripts/usage_categories.py` が読む日記の行の目印 | 0.21.0 | 未定（旧い依頼文で登録した定期実行・旧い欄の設定ファイルが残らなくなってから。0.22.0 より前には外さない） |
| 旧いプラグイン名 `agent-memory-dreaming`（入っているとみなす・導入先の探索） | `scripts/plugin_identity.py`（`LEGACY`・`KNOWN`）・`doctor.py`・`work_host.py`・`setup.py`（`OLD_AUTOLOAD_DIR_NAMES`） | 0.9.0 | 未定（旧名の利用者がいなくなってから） |
| 旧名の導入先でも起動役が探す | `scripts/boot_launcher.py`（`OLD_NAME`） | 0.5.0 | 未定（旧い方式の登録 `--claude-autoload` をやめるときに一緒に） |
| 旧い方式の自動読み込み（利用者の settings.json への登録）の取り外し・二重にならない判定 | `scripts/setup.py`（`--claude-autoload on/off`）・`boot_launcher.py`・`doctor.py` | 0.2.0 | 未定（利用者の登録が残っていないと分かってから） |
| 日記のログの古い形の行（`- HH:MM 内容`。`--time` で書ける） | `scripts/memory_append.py`・`vault_tools.py`（`LOG_LINE`） | 0.1.0（最初から） | 未定（記憶フォルダの古い行は書き換えないので、読む処理は残す） |
| 旧名の `now_jst`・`today_jst`（中身はローカル時刻） | `scripts/vault_tools.py` | 0.10.1（日付をローカル時刻にそろえたとき） | 未定（外側のプラグインが使わなくなってから） |
| `setup.py` の `work_pc` 引数（互換のため受け取るだけ） | `scripts/setup.py` | 0.1.0（推測） | 未定 |
| 記憶フォルダの形式の印が無い（legacy）ものを形式 1 として読む | `scripts/vault_format.py`・`migrate.py` | 0.17.0 | 移行で印を足したあとも、印の無いフォルダは読めるまま残す |
| 設定ファイルの「テーマ別フォルダの構成」の表が2列（キーの列が無い）のとき、ラベルの言葉（好み・本人 など）から置き場所を推す | `scripts/vault_names.py`（`theme_hint`） | 0.18.0 | 3列目のキーが入る移行（`0002-theme-keys`）のあとも、2列の表は読めるまま残す（キーがある表はキーが先） |
| 設定ファイルの表のキー列が無い（2列の）とき、案件・業務のフォルダをラベルの言葉（案件・業務・仕事。進め方・好み・人の行は後回し）から推す | `scripts/vault_names.py`（`business_folder`） | 0.19.0（personal-work-agent の `agent_paths` から移した） | 0.18.0 の移行（`0002-theme-keys`）のあとも、2列の表は読めるまま残す（キーがある表はキーが先） |
| 旧い単独のフックの呼び方（`memory_boot.py`・`memory_recall.py` を、定義ファイルや古い登録が直接呼ぶ） | `scripts/memory_boot.py`・`memory_recall.py`・`boot_launcher.py` | 0.19.0（定義ファイルが `hook.py` に変わった版） | 未定（古い登録が残っていないと分かってから。当面は単独でも同じ出力で動く） |
| 外した AI 本体のメモリの整理（`dream` スキルと点検のフック）。記憶フォルダの記憶整理（`dreaming`）は残る （upkeep: agent-memory-tidy） | 自分で作った「dream の手順でメモリを整理して」の定期実行は、手順が無いので消してよい（知らせるのは `scripts/upkeep_rules.py`） | 0.36.0 | 未定 |

## 要約カードは2種類ある（互換ではなく、別の仕事）

名前が似ているが、同じ概念ではない。どちらも読み書きを変えず、別々のまま残す（統合しない）。

| | 原本の横の要約カード | 案件の原本カード（`Source-Cards/`） |
|---|---|---|
| 置き場 | 原本の横の `<原本名>.<拡張子>.md`（例: `見積書.pdf.md`） | 案件フォルダの `Source-Cards/<資料ID>.md` |
| 作り手 | 記憶整理（dreaming）が作る。枠（`type: source`・`file:`・`kind:`）つきの Markdown | `source_cards.py` が登録する。行は `- 用途:`・`- 原本:`（記憶フォルダからの相対パス）・`- 版:`・`- シート:` か `- ページ:`・`- SHA256:` |
| 仕事 | 目次・検索が、md でない原本の中身を知るための要約（`vault_check` の `cards_*` が点検） | 頻用する設計 Excel・手順書 PDF の、指定シート・ページを開く前の確かめ（原本の SHA-256 が一致すれば `verified=true`。`recall_project.py search` が返す） |
| 実装 | `scripts/memory_compile.py`・`vault_check.py`・`vault_frontmatter.py` | `scripts/source_cards.py`・`recall_project.py`・`checked_storage.py` |

案件の原本カードの形式（行の名前・`Source-Cards/` の置き場）は、personal-work-agent が作った既存のカードをそのまま読み書きする。変えない。

## 規則

- 旧い形を持つもの（定期実行の名前・時刻・依頼文、設定の欄の名前）を変える、または機能を外すときは、`scripts/upkeep_rules.py` に規則を足し、この表の行の頭に `（upkeep: <規則の id>）` を付ける（`docs/upkeep.md`）。足さないと `tests/test_upkeep.py` が落ちる
- 新しい互換（旧い形を読み続ける処理）は、この表に足す。足す前に、**移行の段（`scripts/migrate.py`。`docs/migrations.md`）として実装できないか**を考える。段にすれば、控えを取って新しい形へ直せるので、互換の処理を外せる
- 表の「入った版」は `git log -S` で調べた版。確かでないものは「推測」と書く
