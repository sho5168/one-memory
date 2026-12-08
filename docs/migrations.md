# 記憶フォルダの形式と移行

記憶フォルダ（利用者のファイルの置き場）には「形式の版」がある。プラグインを更新しても、利用者の記憶が壊れたり、読めなくなったりしないための仕組み。

- 形式 1 ＝ 今の記憶フォルダの形（0.17.0 は、これを宣言するだけで、形は変えない）
- 印: `<記憶フォルダ>/.agent/format.json`（`{"format": 1, "written_by": "one-memory 0.17.0"}`）。印が無い記憶フォルダは「古い（legacy）」で、形式 1 として扱う
- 判定と「書いてよいか」: `scripts/vault_format.py`（`status()`・`ensure_writable()`）
- 移行: `scripts/migrate.py`（`python -X utf8 scripts/migrate.py [--vault PATH] [--json] [--dry-run] [--yes]`）

## 約束

- 新しい形式の記憶フォルダ（このプラグインより新しい版が作ったもの）には書かない。読むだけにして、プラグインの更新を案内する
- 移行は、触るファイルを `archive/migrations/YYYY-MM-DD/<元の相対パス>` に控えてから行う（日付はこの PC のローカル時刻。控えがすでにあれば上書きせず番号を付ける）。ファイルは消さない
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
   - `apply(vault)`: 適用する。何度呼んでも同じ結果になるように書く（すでに済んでいれば何もしない）。消さない・上書きで置き換えない（動かすなら `archive/` へ）
3. `tests/fixtures/vaults/<今の版>/` に、その版で作った記憶フォルダを足す（`tests/fixtures/vaults/README.md`）。`tests/test_upgrade.py` は、見本を全部、今のコードで移行して、行が減らないことを確かめる
4. `CHANGELOG.md` に版の見出しを足し、`- 既存ユーザーへの影響:` を書く（`自動で移行` または `操作が必要（…）`）
5. 旧い形を読み続ける処理（互換）を足すくらいなら、段にする。互換を足すなら `docs/compat.md` に書く

## 確かめ方

```
python -X utf8 scripts/migrate.py --dry-run    # 予定を見る（何も書かない）
python -X utf8 scripts/migrate.py              # 自動でよい段だけ適用する
python -X utf8 scripts/migrate.py --yes        # 確認が要る段も適用する
python -X utf8 -m unittest tests.test_upgrade -v
```
