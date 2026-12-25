# 記憶フォルダの形式と移行

記憶フォルダ（利用者のファイルの置き場）には「形式の版」がある。プラグインを更新しても、利用者の記憶が壊れたり、読めなくなったりしないための仕組み。

- 形式 1 ＝ 今の記憶フォルダの形（0.17.0 で宣言した。0.18.0 は形式を上げず、足すだけの段を1つ足した。0.19.0 は形式も段も変えない）
- 印: `<記憶フォルダ>/.agent/format.json`（`{"format": 1, "written_by": "one-memory 0.19.0"}`）。印が無い記憶フォルダは「古い（legacy）」で、形式 1 として扱う
- 判定と「書いてよいか」: `scripts/vault_format.py`（`status()`・`ensure_writable()`）
- 移行: `scripts/migrate.py`（`python -X utf8 scripts/migrate.py [--vault PATH] [--json] [--dry-run] [--yes]`）

## 約束

- 新しい形式の記憶フォルダ（このプラグインより新しい版が作ったもの）には書かない。読むだけにして、プラグインの更新を案内する
- 移行は、触るファイルを `.agent/backups/migrations/YYYY-MM-DD/<元の相対パス>` に控えてから行う（日付はこの PC のローカル時刻。控えがすでにあれば上書きせず番号を付ける）。ファイルは消さない
- 何度実行しても同じ結果になる（冪等）。適用した段は `.agent/migrations.log` に1行（時刻・段の ID・プラグインの版）残る
- ほかの処理が書き込み中（ロック中）のときは、何もせず、そう伝える
- 利用者の文章を含むファイルを動かす・名前を変える段（`needs_confirm=True`）は、利用者の了承（`--yes`）なしには適用しない。セッション開始の文脈が、利用者に一言尋ねる
- セッション開始のフック・boot は、移行がどう失敗しても会話を止めない

## 段を足す手順

形式を変える（ファイルの置き場・名前・書式を変える）変更をするときは、次を一緒に行う。

1. `scripts/vault_format.py` の `FORMAT` を上げる（例: 1 → 2）
2. `scripts/migrate.py` の `MIGRATIONS` の末尾に `Step(...)` を1つ足す
   - `id`: 通し番号つきの名前（例 `0002-rename-notes-folder`）
   - `from_format` / `to_format`: 適用前・適用後の版（この例なら 1 と 2）。`MIGRATIONS` は、つながる順（None → 1 → 2 → …）に並べる
   - `needs_confirm`: 文章を含むファイルを動かす・名前を変えるなら `True`、足すだけ・機械用のファイルだけなら `False`
   - `description`: 日本語の説明（利用者に見せる）
   - `files(vault)`: 触る既存のファイルの Path の一覧（適用前に控える対象）
   - `apply(vault)`: 適用する。何度呼んでも同じ結果になるように書く（すでに済んでいれば何もしない）。消さない・上書きで置き換えない（動かすなら `.agent/backups/` へ）
3. `tests/fixtures/vaults/<今の版>/` に、その版で作った記憶フォルダを足す（`tests/fixtures/vaults/README.md`）。`tests/test_upgrade.py` は、見本を全部、今のコードで移行して、行が減らないことを確かめる
4. `CHANGELOG.md` に版の見出しを足し、`- 既存ユーザーへの影響:` を書く（`自動で移行` または `操作が必要（…）`）
5. 旧い形を読み続ける処理（互換）を足すくらいなら、段にする。互換を足すなら `docs/compat.md` に書く

## 足すだけの段と、形式を上げる段

| | 足すだけの段（additive） | 形式を上げる段 |
|---|---|---|
| 変える内容 | 既存のものに足すだけ（例: 設定の表に列を足す）。読む側は、足す前の形も読み続ける | 置き場・名前・書式を変える |
| `FORMAT` | 上げない（from_format ＝ to_format ＝ いまの形式） | 上げる |
| `Step` | `needed(vault) -> bool` を付ける。必要なときだけ `plan()` に出る | `needed` なし（`from_format` がつながる順に出る） |
| 印 | 書き換えない | 適用後に `to_format` を書く |
| 古いプラグイン | 足したものを無視して読める（形式が同じなので書ける） | 新しい形式は読むだけになる |

- 足すだけの段は、済んでいる・対象が無いときは `needed` が False になるので、何度実行しても同じ（冪等）。`needs_confirm` は、文章を動かさないので `False`
- 例: `0002-theme-keys`（0.18.0）。設定ファイル（`settings.md`。旧名の `設定.md` も）の「テーマ別フォルダの構成」の表に「キー」の列を足す。表の行以外の文字・改行コードは変えず、控えを取ってから書く。設定ファイルや表が無いときは何もしない
- 例: `0003-schedule-labels`（0.23.0）。設定ファイルの旧い欄の名前（`夜間の整理：`・見出し `## AI利用の分類（ai-usage）`）を、いまの名前に直す。欄の値は変えない。規則（旧い行と新しい行）は `scripts/upkeep_rules.py` の `SETTINGS_RULES`。セッション開始のフックの部品 `upkeep` の仕組みと、規則の足し方は `docs/upkeep.md`
- 例: `0004-starter-files`（0.24.14）。外側のプラグインの差し込み `starter_files` が足す、記憶フォルダ直下のファイル（例: 空のタスク一覧）を、無いときだけ作る。既にあるファイルには触らない（控えの対象も無い）。one-memory 単体は差し込みが無いので、予定に出ない
- 例: `0005-project-folders`（0.32.0）。案件のフォルダの置き場（業務フォルダの `projects/`）の案内 `README.md` を、無いときだけ作る（足すだけ・形式は上げない）。業務フォルダが無い記憶フォルダには、フォルダを新しく作らない。案件のフォルダ・`context.md`・`rules.md` は、案件を作るとき `scripts/project_folder.py new` が作る。旧い1ファイルの案件メモ（`projects/<案件名>.md`）は動かさず、読み続ける
- 例: `0007-entry-in-index`（0.47.0）。目次の先頭に「最初に読むもの」「書くときの決まり」の2節を足し、前の版が自動で作った `.agent/boot.md` を目次への案内に置き換える（どちらも控えを取る。ほかの行・手書きの `boot.md` は変えない）

## 確かめ方

```
python -X utf8 scripts/migrate.py --dry-run    # 予定を見る（何も書かない）
python -X utf8 scripts/migrate.py              # 自動でよい段だけ適用する
python -X utf8 scripts/migrate.py --yes        # 確認が要る段も適用する
python -X utf8 -m unittest tests.test_upgrade -v
```
