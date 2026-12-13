# 外側のプラグインが足せる差し込み口（拡張の契約）

one-memory の `scripts/` と似た共有スクリプトは、入れ子の外側のプラグイン（personal-work-agent）にも、自分の写しとして入っている（写しは別々に保守する）。外側のプラグインが「自分だけの機能」を足したいときは、ここにある共有スクリプトを直さず、外側の `scripts/memory_extension.py` から、次の小さな差し込み口だけを使う。

- `memory_extension.py` は、**one-memory には無い**。外側のプラグインが自分の `scripts/` に置く（あれば読み、無ければ何も変わらない）
- 共有のスクリプトは `memory_hooks.py` 経由でだけ読む。どの差し込み口も省略できる。差し込みの関数が失敗しても、共有のスクリプトは止まらない（無いものとして動く）
- 差し込み口に、特定のプラグインの名前や動きを書かない。足す中身は外側が持つ

## プラグインの名前

プラグインの名前は、スクリプトを入れているプラグインの `.claude-plugin/plugin.json` の `name` から実行時に読む（`scripts/plugin_identity.py`）。「[記憶のルール（<名前>）]」「[出力形式の規則（<名前>）]」「<名前>:setup」、doctor の `<名前>@<名前>`、導入先のフォルダ名、導入の案内（`repository` から読む）が、外側のプラグインの名前になる。旧名（`agent-memory-dreaming`）は、one-memory が今まで挙げていたものだけを残す。

## 差し込み口の一覧

`memory_extension.py` に次の名前を置く（すべて任意）。

| 名前 | 型 | 使う場所 | 内容 |
|---|---|---|---|
| `NAMES` | `{役割名: (キー, 既定名)}` | `vault_names` | 設定ファイルの「起点ファイルの実名」の表に、役割（行）を足す。読んだ実名は `names[キー]` に入る |
| `FOLDER_KEYS` | キーの並び | `vault_names`・`memory_compile` | `NAMES` のうち、フォルダのキー（末尾の `/` を取る）。記憶のテーマ別フォルダではないので、`memory_compile` は索引に入れない |
| `ROOT_FILE_KEYS` | キーの並び | `vault_check` | `NAMES` のうち、記憶フォルダの直下に置いてよいファイルのキー（「余計なファイル」にしない） |
| `KEY_HEADINGS` | 見出しの並び | `memory_boot` | セッション開始の文脈に入れる設定ファイルの節の見出し（先頭の語）を足す |
| `context_sections(vault, names, host, side_effects)` | 文字列のリストを返す | `memory_boot` | 文脈に足す文章。`vault`・`names` が `None` のときはコネクタ経由。`side_effects` が False のとき（`--print`・`boot.md` の書き出し）は、写しなどの副作用を起こさない |
| `doctor_items(host)` | 点検項目のリストを返す | `doctor`（one-memory） | doctor の点検項目を足す |
| `add_arguments(parser)` | 引数を足す | `setup`（one-memory） | `setup.py` に引数を足す |
| `prepare_setup(args)` | `(config_file, out)` を受ける関数か `None` を返す | `setup`（one-memory） | 引数の検査（`SetupError` で止める）と、設定ファイルへ書く処理。設定ファイルを書いたあとに呼ばれる |
| `starter_folders(names)` | `[(実名, 雛形のフォルダ名)]` を返す | `setup`（one-memory） | 新しい記憶フォルダに作るフォルダを足す（雛形は `templates/folders/<雛形>/README.md`） |
| `starter_files(names)` | `[(実名, 本文)]` を返す | `starters`（`setup`・移行の段 `0004-starter-files`） | 記憶フォルダの直下に、**無いときだけ**作るファイルを足す（既にあれば読まず・上書きしない）。新しい記憶フォルダの作成と、既存の記憶フォルダへの定期の直しの両方で使う。one-memory 単体は差し込みが無いので何も作らない |
| `starter_text(template_name, text, names)` | 文字列を返す | `setup`（one-memory） | 写す雛形（`index.md`・`settings.md`・`diary.md` など）の本文を加工する |
| `VAULT_FOLDER_NAME` | 文字列 | `setup`（one-memory） | 新しく作る記憶フォルダの既定の名前 |
| `business_root(vault, names)` | 記憶フォルダからの相対フォルダ（`/` 区切り）か `None` を返す | `vault_names.business_folder`（`recall_project`・`source_cards`） | 案件・業務のフォルダを、外側の設定（例: `paths.business_root`）で決める。`None`（や絶対パス・`..` を含む値）なら、設定の表のキー `business` → ラベルの推定 → `work` の順で決まる。`vault` が `None`（記憶フォルダが未設定）のときも呼ばれる |
| `hook_components(event, host)` | 部品のリストを返す | `hook`（`scripts/hook.py`） | フックの入口が、そのイベント・入口で動かす部品を足す。下の「フックの入口」を見る |

## フックの入口（`scripts/hook.py`）

定義ファイル（`hooks/hooks.json`・`codex.json`・`cursor.json`・ルートの `hooks.json`）は、イベントごとに `hook.py <イベント> --host <入口>` を1つだけ呼ぶ。外側のプラグインは、自分の定義ファイルを直さずに、部品を足せる。

- イベント: `session-start`（SessionStart）・`prompt`（UserPromptSubmit）・`session-end`（SessionEnd）。ほかの名前（`stop`・`interrupt` など）も受ける。そのときは差し込みの部品だけが動き、何も出力しない（副作用だけ）
- 内蔵の部品（この順）: session-start は `memory_boot` → `memory_hook:session-start`（Claude Code 自身のメモリの点検。入口が `claude-code` で、起動の種類が startup・resume のときだけ）。prompt は `memory_recall`。session-end は `memory_hook:session-end`（入口が `claude-code` のときだけ）
- 差し込み: `hook_components(event, host)` が、関数か `{'name': 名前, 'run': 関数, 'where': 'first' か 'last'}` のリストを返す。関数は `run(ctx)` で、文字列（文脈に足す文）か `None` を返す。`where` を省くと内蔵の部品のあと（`last`）、`first` は内蔵の部品の前。`ctx` は `event`・`host`・`fmt`（`claude`・`cursor`・`antigravity`）・`payload`（フックの入力。dict か `None`）・`valid`（この入力が、そのイベントの入力として正しいか。Claude 系の出力で、SessionStart 以外の入力なら False）・`source`（SessionStart の起動の種類）
- 各部品は隔離される。例外（`SystemExit` を含む）は飲み込み、次の部品へ進む。`hook_components` 自体が失敗しても、内蔵の部品だけで動く。部品を動かし始めてよい時間には上限があり（session-start 8秒・prompt と session-end 4秒）、超えたら残りは動かさない
- 出力: 部品が返した文を空行1つで区切って1つの文脈にし、入口が期待する形で1回だけ出す（claude-code・codex は `hookSpecificOutput.additionalContext`、cursor は `additional_context`、antigravity は `injectSteps` の `systemMessage`。後ろ2つは、文が無いとき `{}`）。**データの囲みの外に置きたい文（手順・規則）は `where: 'first'` で返す**（antigravity の systemMessage でも、記憶フォルダの内容の囲みより前に入る）
- 単体で動く `memory_boot.py`・`memory_recall.py`・`memory_hook.py` は、そのまま残る。memory_hook の二重起動の防止（`<設定フォルダ>/memory-dreaming/claims/`）は、hook.py も同じ関数を呼ぶので、単体の memory-dreaming と同梱版が並んでも効く

## 一般の読み取り（互換）

外側の差し込みとは別に、共有のスクリプトは次を読む。

- `usage_categories`: 設定の「ログの分類（log-categories）」の節が無いときだけ、旧い見出し「AI利用の分類」の節を読む（既存の記憶フォルダの互換）
- `work_config.FriendlyError`: これを継承したエラーは、`friendly_errors()` が、トレースバックなしで案内の文だけを出して止める

## 読み込みの注意（循環 import）

`memory_extension.py` は、最初に `memory_hooks.get()` / `call()` / `has_extension()` が呼ばれたときに、1回だけ読まれる（遅延読み込み）。
`memory_extension.py` の先頭（モジュールの最上位）で `import setup` や `import memory_boot` をすると、それらが `memory_hooks` を使う途中で循環し、
差し込みが読み込み前の状態（`VAULT_FOLDER_NAME` などが既定値）で動いたり、読み込みに失敗したりする。**`setup`・`memory_boot` などの共有モジュールは、関数の中で import する。**

読み込みに失敗しても、会話は止めず、差し込みなしで動く。ただし黙って無効にはしない。標準エラーへ1回だけ知らせ、`memory_hooks.load_error()` に理由を残し、doctor が「差し込みを読めた」の項目（任意）で報告する。

## 守ること

- 差し込み口を増やすときは、ここ（`docs/extension.md`）と `tests/test_extension_hooks.py` に足す。足す前に、外側のプラグインの自前のスクリプト（共有のモジュールを import して使う）で済まないかを考える
- 共有スクリプト・手順書・雛形は、このリポジトリで直接直す。personal-work-agent の写しは別々に保守するので、直したら、あちらにも必要かを別に確かめる
