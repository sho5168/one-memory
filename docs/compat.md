# 互換の一覧

古い形（名前・書式・方式）を読み続けるための処理を、ここに1か所で並べる。今は残しているが、いずれ外す。

| 何を読むか | どこ | 入った版 | 外す予定 |
|---|---|---|---|
| 旧名の設定ファイル `設定.md`（`settings.md` が先、無ければ読む） | `scripts/vault_names.py`（`SETTINGS_NAMES`）・`vault_settings.py`・`setup.py`（あれば設定ファイルを作らない）、`skills/memory-conventions` | 0.1.0（最初から） | 未定（移行の道具へ移したあと。`settings.md` へ名前を変える段として） |
| 設定ファイルの旧い見出し「AI利用の分類」（「ログの分類」が無いときだけ） | `scripts/usage_categories.py`（`LEGACY_HEADINGS`） | 0.9.0（推測。0.3.0 の追加時からの可能性） | 未定（移行の道具へ移したあと） |
| 旧いプラグイン名 `agent-memory-dreaming`（入っているとみなす・導入先の探索） | `scripts/plugin_identity.py`（`LEGACY`・`KNOWN`）・`doctor.py`・`work_host.py`・`setup.py`（`OLD_AUTOLOAD_DIR_NAMES`） | 0.9.0 | 未定（旧名の利用者がいなくなってから） |
| 旧名の導入先でも起動役が探す | `scripts/boot_launcher.py`（`OLD_NAME`） | 0.5.0 | 未定（旧い方式の登録 `--claude-autoload` をやめるときに一緒に） |
| 旧い方式の自動読み込み（利用者の settings.json への登録）の取り外し・二重にならない判定 | `scripts/setup.py`（`--claude-autoload on/off`）・`boot_launcher.py`・`doctor.py` | 0.2.0 | 未定（利用者の登録が残っていないと分かってから） |
| 日記のログの古い形の行（`- HH:MM 内容`。`--time` で書ける） | `scripts/memory_append.py`・`vault_tools.py`（`LOG_LINE`） | 0.1.0（最初から） | 未定（記憶フォルダの古い行は書き換えないので、読む処理は残す） |
| 旧名の `now_jst`・`today_jst`（中身はローカル時刻） | `scripts/vault_tools.py` | 0.10.1（日付をローカル時刻にそろえたとき） | 未定（外側のプラグインが使わなくなってから） |
| `setup.py` の `work_pc` 引数（互換のため受け取るだけ） | `scripts/setup.py` | 0.1.0（推測） | 未定 |
| 記憶フォルダの形式の印が無い（legacy）ものを形式 1 として読む | `scripts/vault_format.py`・`migrate.py` | 0.17.0 | 移行で印を足したあとも、印の無いフォルダは読めるまま残す |
| 設定ファイルの「テーマ別フォルダの構成」の表が2列（キーの列が無い）のとき、ラベルの言葉（好み・本人 など）から置き場所を推す | `scripts/vault_names.py`（`theme_hint`） | 0.18.0 | 3列目のキーが入る移行（`0002-theme-keys`）のあとも、2列の表は読めるまま残す（キーがある表はキーが先） |

## 規則

- 新しい互換（旧い形を読み続ける処理）は、この表に足す。足す前に、**移行の段（`scripts/migrate.py`。`docs/migrations.md`）として実装できないか**を考える。段にすれば、控えを取って新しい形へ直せるので、互換の処理を外せる
- 表の「入った版」は `git log -S` で調べた版。確かでないものは「推測」と書く
- 同梱している memory-dreaming の文（`claude_memory.py` など）は、ここで直さない（正本は memory-dreaming）
