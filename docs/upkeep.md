# 更新のあとも既定の形に保つ（upkeep）

プラグインを更新すると、既定の定期実行の名前・時刻・依頼文や、設定ファイルの欄の名前が変わることがある。すでに使っている人の登録や設定は、そのままでは旧い形で残る。`upkeep`（形を保つ部品）は、**このプラグインが前に作った旧い形だけ**を、いまの既定の形に直す。規則は `scripts/upkeep_rules.py` の1か所にある。

## 手本（この版の既定の形）

[`docs/defaults.md`](defaults.md) が、この版の既定の形（記憶フォルダの形・設定の見出し・定期実行の既定・外した定期実行・旧い形）を1枚にした**手本**。エージェントと `upkeep` は、既存の設定・登録をこの手本と見比べる（機械で読む形は `upkeep.py schedules --json`）。手本は `scripts/upkeep_rules.py`・版・記憶フォルダの雛形から `upkeep.py defaults --write` で作る生成物で、手で直さない（`tests/test_upkeep.py` が、手本との違いを見つける）。手本にも旧い形にも一致しないもの（利用者が自分で変えたもの）は直さない。

## 何をするか

| 対象 | 行うこと | 誰が |
|---|---|---|
| 記憶フォルダ（形式・設定ファイルの旧い欄の名前） | 自動でよい移行の段を、控えを取ってから適用する（`scripts/migrate.py`。欄の名前の直しは段 `0003-schedule-labels`） | スクリプト（セッション開始・`upkeep.py`） |
| 設定ファイル（`~/.work-agent/config.json`）の、外した機能の項目 | 先に同じ場所へ `config.json.bak-<日時>` を取ってから、その項目だけ外す。いま外す項目は `calendar_url`（外したタスクの画面のもの。`CONFIG_REMOVED_KEYS`） | スクリプト |
| アプリに登録された定期実行 | スクリプトからは読めない。エージェントが一覧を作り、利用者に1回だけ見せ、「はい」のあとに直す・消す | エージェント |

セッションを始めるたびに、フック（`scripts/hook.py` の部品 `upkeep`）が次を行う。

1. 初回設定が済んでいるときだけ、安全な自動の直しを静かに行う（直したときだけ短い1行）
2. プラグインの版が、前に見た版（`~/.work-agent/upkeep.json`）と違うときだけ、エージェントへ指示を1行返す: 「更新された。`scripts/upkeep.py schedules` の一覧と、アプリの登録を見比べ、旧い形・外した機能・重複を1つの一覧にして、1回だけ尋ねてから直す」。版ごとに1回だけ
3. デスクトップアプリ（Claude・Codex・Antigravity）の入口だけ。Cursor には定期実行の見直しを促さない

登録の一覧を見られないアプリでは、エージェントは何も言わずに飛ばす。初回設定の定期実行を作ったあとは、`python -X utf8 scripts/upkeep.py mark-seen` で、いまの版を「見た」と記録する（作ったばかりの登録を、同じ版で見直さないため）。

## 安全の約束

- **利用者が自分で変えたものは直さない。** 直すのは、規則に書いた旧い名前・旧い依頼文と一字一句同じもの、旧い既定の時刻のままのもの、外した機能の定期実行、このプラグインが重ねて作った重複だけ
- 変える前に控えを取る（記憶フォルダは `archive/migrations/<日付>/`、設定ファイルは隣の `config.json.bak-<日時>`）。ファイルは消さない
- 何度実行しても同じ（冪等）。直したものは、もう一度は直さない
- 定期実行の直し・消すは、**一覧を1回見せて「はい」をもらってから**行う。黙って消さない
- フックは、どの失敗でも会話を止めない。短く終わる（部品の時間の上限の中）。ほかの処理が書き込み中なら、何もせず次の機会に回す
- 止めるときは `~/.work-agent/config.json` に `{"upkeep": false}`

## コマンド

```
python -X utf8 scripts/upkeep.py                  # 安全な自動の直しを行う（控えを取ってから）
python -X utf8 scripts/upkeep.py --dry-run --json # 予定だけ見る（何も書かない）
python -X utf8 scripts/upkeep.py schedules        # いまの既定・旧い形・外した機能の一覧（エージェントが登録と見比べる）
python -X utf8 scripts/upkeep.py schedules --json --lang en
python -X utf8 scripts/upkeep.py schedules --registered 登録の一覧.json   # 登録済み（name・request・time の配列）と照らして、直す案・消す案を出す（- は標準入力）
python -X utf8 scripts/upkeep.py defaults         # この版の既定の形（手本）を表示する（--write で docs/defaults.md を更新）
python -X utf8 scripts/upkeep.py mark-seen        # いまの版を見た版として記録する
```

## 規則の足し方（変更を出す人へ）

**既定を変える・機能を消す・名前を変える PR は、`scripts/upkeep_rules.py` に規則を足す。** 足さないと `tests/test_upkeep.py` が落ちる。

| 変えたもの | 足す規則 |
|---|---|
| 定期実行の名前・時刻・依頼文を変えた | `SCHEDULES` の現在の値（`docs/scheduling.md` の表と同じにする）を書き換え、前の値を `old` に足す（`kind` は name・request・time。`since` は変えた版） |
| 定期実行の機能を外した | `REMOVED_SCHEDULES` に、旧い名前・依頼文・外した版を足す（`action` は `delete`） |
| 記憶フォルダの直下に、無いときだけ作るファイルを足した（例: 空のタスク一覧） | `VAULT_FILE_RULES` に足す（移行の段 `0004-starter-files` が使う。中身は外側のプラグインの `memory_extension.starter_files`。既にあるファイルには触らない） |
| 設定ファイルの欄・見出しの名前を変えた | `SETTINGS_RULES` に旧い行と新しい行を足す（移行の段 `0003-schedule-labels` が使う。値は変えない。新しい欄がすでにあれば直さない） |
| `~/.work-agent/config.json` の項目を外した | `CONFIG_REMOVED_KEYS` にキーを足す |
| 規則が要らない（利用者の文章・日記。読むだけで足りる） | `NO_RULE` に理由を足す |

規則を直したら、`python -X utf8 scripts/upkeep.py defaults --write` で `docs/defaults.md` を作り直す（one-memory の手本は、書き出した one-memory の中で同じコマンドを動かして、`export/one-memory/overlay/docs/defaults.md` に置く。プラグインごとに内容が違う）。

あわせて、`docs/compat.md` の該当の行の頭に `（upkeep: <規則の id>）` を付ける。`tests/test_upkeep.py` が次を確かめる。

- `docs/scheduling.md` の表の名前・時刻・依頼文が、`SCHEDULES` の現在の値と同じ
- `docs/compat.md` の「外した機能」の行と、旧い名前・欄・依頼文を扱う行が、規則に結びついている
- `skills/setup`・`skills/work-setup` に書かれた依頼文が、`SCHEDULES` の現在の依頼文と同じ
- 旧い形の依頼文が、`docs/scheduling.md` の表に現在の値として残っていない
- `docs/defaults.md` が、`upkeep.py defaults` の出力と同じ

形式を変える（ファイルの置き場・名前・書式を変える）ときの移行の段は `docs/migrations.md`（one-memory）と `CONTRIBUTING.md` を見る。
