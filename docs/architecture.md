# 仕組み — 全体の形とパーツの役目

いまの仕様と守る約束は [`SPEC.md`](../SPEC.md)。ここには、パーツの意味と境界を書く（細部はコードとテスト、各手順書が正本）。

## 全体の形

```
入口（チャットアプリ・CLI・スケジューラ）   … 交換できる。呼び出すだけ
        │
ハーネス（このプラグイン）                   … 手順書と小さなスクリプト
        │  読む・書く
利用者の記憶フォルダ（クラウドドライブ・ローカルのフォルダ）… 記憶と設定。所有者は利用者
```

- 入口は「起こす役」でしかない。手順書は入口の名前や仕様に依存しない
- 利用者ごとの違いは、記憶フォルダの設定ファイルだけで表す。プラグイン本体は誰にとっても同じ
- 設定ファイルのテーマ別フォルダの表は、任意の「キー」の列（英語の決まった名前）で置き場所を道具に伝える。内容の言葉は自由で、キーが無い表（旧い形）はラベルから推す

## パーツ

| パーツ | どこにあるか | 何のためにあるか |
|---|---|---|
| 記憶の土台 | `skills/memory-core` | 読む・書くの約束の土台。自動読み込みの無い入口が会話の最初に記憶を読むための手順と、取り消せない操作・外部の本文・会社の情報・秘密の扱い |
| 記憶の作法 | `skills/memory-conventions` | 記憶を、どこに・どう書き・どの順に読むかの唯一の決まり。ほかの記憶の手順はすべてこれに従う |
| 記憶の手順 | `skills/memory-index`・`dreaming`、`scripts/vault_check.py`・`decisions_rollover.py`・`conflict_merge.py`・`ledger_fold.py` | 目次を保ち、記憶整理で日々の記録を長期の記憶へ移す |
| 記憶のエンジン | `scripts/memory_boot.py`・`memory_append.py`・`memory_compile.py`・`memory_recall.py`・`diary_backfill.py`、`hook.py`（フックの入口）・`hooks/`・`boot_launcher.py`、`skills/memory-conventions`・`dreaming` | 会話を記憶に変える流れ。読む（セッション開始で自動。Claude Code ではプラグインのフック `hooks/hooks.json` が行う。どの入口も、フックの定義ファイルはイベントごとに `scripts/hook.py` を1つだけ呼び、これが部品（記憶の要点・Claude のメモリの点検・先回りの記憶）を1つずつ隔離して動かし、入口が期待する形で出力を1回にまとめる。外側のプラグインは、定義ファイルを直さずに部品を足せる。初回設定が済んでいなければ、会話の最初に「設定を今始めるか」を尋ねる文脈が入る。済みかどうかの判定は `memory_boot.py` の `setup_state()` が行い、エージェントには任せない。設定済みなのにフォルダを開けないとき（クラウドの同期前など）は、開けないことだけ伝え、設定は勧めない）→ 書く（会話中にその場で）→ 拾い直す（夜間に書き忘れを補う）→ 育てる（日記から長期の記憶へ移し、目次を作り直す）。テーマ別のファイルは、冒頭に種類と関係を書く小さな枠を任意で持てる（無ければフォルダから推す。記憶整理が本文を変えずに足す）。md 以外の原本（PDF・画像など）は動かさず、横に要約カード（`<原本名>.md`）を記憶整理が作り、目次と検索はカードだけを読む。夜と追記のあとに、要約と地図を `.agent/build/` に、引くための索引を端末ごとの SQLite（`scripts/recall_index.py`。既定は `~/.work-agent/index/`。記憶フォルダの外）に、変わったファイルだけの差分で作る（原本は Markdown のまま、枠の種類と関係・本文のリンクも読み、関係の一覧と人が読む地図も作る。作り物はいつでも作り直せる。行数の上限は無い。SQLite が使えないときは従来の `.agent/build/index.json`）。セッション開始で索引が無い・古いときは、背景で作り直す。依頼ごとに、索引から関係しそうな行を最大3行（と、その関係先を1行）だけ先回りで渡す。複数のPCが同期フォルダの同じ記憶を使うときは、任意の「台帳」で書く（記憶フォルダに台帳のフォルダがあるときだけ働き、無ければ今までどおり）。昼の書き込みは端末ごとの自分の台帳への追記だけで共有のファイルには触らず、決定ログと日記（ビュー）へは夜に1台だけが合流する。読むときは、合流前の台帳の行も同じ記憶として扱う。どの段も失敗しても会話を止めず、会話の全文は保存しない |
| 案件の想起・案件のフォルダ | `scripts/recall_project.py`・`project_folder.py`・`project_note_format.py`・`source_cards.py`・`checked_storage.py` | 記憶フォルダの案件のフォルダ（業務フォルダ＝設定の表のキー `business` の行の下の `<案件名>/`）にある学びのノート（`Lessons/`）と、頻用する原本の確かめ用カード（`Source-Cards/`）を、依頼に合わせて引く。確認事項の未質問→回答待ち→解決済みを、版の確認つき・ロックつきで更新する。原本の横に記憶整理が作る要約カードとは別の仕事 |
| 移行 | `scripts/vault_format.py`・`migrate.py`、`docs/migrations.md`・`docs/compat.md` | 記憶フォルダの形式に版（印は `.agent/format.json`）を付け、プラグインを更新しても記憶が壊れないようにする。新しい形式には書かず、古い記憶フォルダは控えを取ってから移行の段で新しい形へ直す。旧い形を読み続ける処理は互換の一覧に集める |
| 初回設定 | `skills/setup`・`scripts/setup.py`・`doctor.py` | 使い始めに、記憶フォルダの場所を利用者が選び（おすすめはせず、決めるのは利用者）、設定ファイルと最初の構成を作る。既存のファイルは上書きしない。夜間の定期実行は、任意で設定する（会話の始めの自動読み込みはプラグインのフックが行うので、設定の質問に含めない） |
| 雛形 | `templates/`・`examples/` | 使い始めの記憶フォルダと設定ファイルのひな形、見本の記憶フォルダ |
| 環境の差を吸収する層 | `scripts/work_config.py`・`work_host.py`・`file_lock.py`・`storage_roots.py`、`hooks/` | 実行環境（Claude Code・Antigravity・Codex・Cursor）、OS、保存先の違いをここに閉じ込め、ほかのスクリプトと手順書を環境から切り離す |
| 定義ファイル | `.claude-plugin/`（正）・`.antigravity-plugin/`・`.codex-plugin/`・`.cursor-plugin/`・`rules/AGENTS.md`（指揮の1枚。どの入口でも同じ。Antigravity はそのまま読む。Cursor は `rules/one-memory.mdc` を生成して `rules` で読む。Claude Code はプラグインの CLAUDE.md を読まず、Codex はプラグインに AGENTS.md を置けないので、セッション開始のフックが `scripts/conductor.py` の短い文として渡す）・`hooks.json`・`hooks/`（Claude Code 用のフックは `hooks/hooks.json`。0.2.0 から本体のプラグインに置く。以前の `setup.py --claude-autoload` で登録した古い読み込みは、`boot_launcher.py` がプラグインのフックを見つけると黙るので二重にならない。外すには `--claude-autoload off`） | 入口ごとに入れるための名札と文脈ファイル。手順書は入口で分けない。名前と版はそろえる |

使い方の説明は `README.ja.md`（日本語）と `README.md`（英語）。定期実行の作り方は `docs/scheduling.md`。

**入れ子は2段**: personal-work-agent ⊃ one-memory。one-memory の記憶の部分（`scripts/*.py` の全部・`skills/` の `memory-core`・`memory-conventions`・`memory-index`・`setup`・`dreaming`（記憶整理の手順書と `references/`）・雛形 `templates/`）は、外側のプラグイン（personal-work-agent）も自分の写しとして持つ。この one-memory は独立したリポジトリで、ここで直接直す。写しは別々に保守する。2つのうち1つだけ入れる（同じ名前の `dreaming` が2つ並ぶため）。
外側のプラグインが自分だけの機能（コネクタ・タスク・分類の追加など）を足したいときは、one-memory へ入れず、外側の `scripts/memory_extension.py` から、小さく汎用の差し込み口だけを使う（契約は `docs/extension.md`）。one-memory 自身が持つ差し込み口は、`scripts/memory_hooks.py` が読む13の名前（一覧と契約は `docs/extension.md`）。特定のプラグインの名前や動きは書かない。

- `NAMES`・`FOLDER_KEYS`・`ROOT_FILE_KEYS`・`KEY_HEADINGS`（`vault_names`・`memory_compile`・`vault_check`・`memory_boot`）: 設定ファイルの実名の役割・フォルダのキー・直下に置いてよいファイル・文脈に入れる設定の節を足す
- `context_sections(vault, names, host, side_effects)`（`memory_boot`）: セッション開始の文脈に足す文章
- `add_arguments(parser)`・`prepare_setup(args)`・`starter_folders(names)`・`starter_text(template_name, text, names)`・`VAULT_FOLDER_NAME`（`setup.py`）: 引数・設定を書いたあとの処理・作るフォルダ・雛形の本文の加工・既定のフォルダ名
- `doctor_items(host)`（`doctor.py`）: doctor の点検項目を足す
- `business_root(vault, names)`（`vault_names`）: 案件・業務のフォルダを外側の設定で決める
- `hook_components(event, host)`（`hook.py`）: フックの入口が動かす部品を足す

プラグインの名前（文脈の見出し・`<名前>:setup`・doctor が見るプラグイン ID・導入先）は、書かずに `.claude-plugin/plugin.json` の `name` から読む（`scripts/plugin_identity.py`）。
