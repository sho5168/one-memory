# One Memory

[![tests](https://github.com/sho5168/one-memory/actions/workflows/ci.yml/badge.svg)](https://github.com/sho5168/one-memory/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

[English](README.md) | [日本語](README.ja.md) | [简体中文](README.zh-CN.md) | [繁體中文](README.zh-TW.md) | [한국어](README.ko.md) | [Español](README.es.md) | [Português (Brasil)](README.pt-BR.md) | [Français](README.fr.md) | [Deutsch](README.de.md) | [Tiếng Việt](README.vi.md) | [Bahasa Indonesia](README.id.md) | [हिन्दी](README.hi.md)

**会話を記憶に変え、夜のあいだに育てるプラグイン。** 決まったこと・好み・仕事の進め方を自分のフォルダに覚えて、書き忘れは夜に拾い直し、「ドリーミング」で整理して、次の会話の前提にする。

Claude Code・Codex・Cursor・Antigravity のプラグインとして、Gemini CLI の拡張機能として使える。ブリーフィング・メール確認・学習・タスク管理などは持たない。**記憶を集めることと、夜間に育てることだけ**に絞った部品。

> [personal-work-agent](https://github.com/sho5168/personal-work-agent) の「記憶の収集」と「ドリーミング」の部分を取り出して、単体で使えるようにしたもの。

## 何をするか：読む → 書く → 拾い直す → 育てる

会話が記憶になり、育っていく流れは4つの段でできている。

![読む・書く・拾い直す・育てるが、記憶フォルダを中心に回る図](docs/images/cycle.svg)

1. **読む**：セッションを始めると、記憶フォルダの場所・設定の要点・目次・決定ログの新しい行・確認メモの未解決・書く規則が自動で入る（`scripts/memory_boot.py`）。自動で入らない入口では、手順書（`memory-core`）に従ってエージェントが自分で読む。さらに、依頼のたびに、索引（夜と追記のあとに `scripts/memory_compile.py` が `.agent/build/` へ作る）から関係しそうな記憶の行を最大3行（と、その関係先を1行）だけ先回りで渡す（`scripts/memory_recall.py`。この先回りは Claude Code と Codex だけで動く。候補なので外れていたら無視される。止めるには環境変数 `WORK_AGENT_RECALL=0`）
2. **書く**：会話中に、決まったこと・好み・「覚えて」は `decisions.md` の先頭へ、本人の仕事のことは `profile/` へ、ターンの終わりに `diary/` の日記の「ログ」節へ、その場で書く（`scripts/memory_append.py`）
3. **拾い直す**：書き忘れた会話は、夜に、ローカルの会話ログから探して日記に補う（`scripts/diary_backfill.py`。Claude Code のみ。会話の全文は保存しない）
4. **育てる（記憶整理）**：日記のログから学びを `profile/` などへ移し、重複の統合・肥大の分割・矛盾の検出をして、目次を作り直す（`dreaming`）。矛盾は直さず確認メモに書き、次の会話で利用者に聞く

記憶フォルダは、Markdown を入れただけの普通のフォルダ。特別なアプリは要らず、どのエディターでも、同期フォルダ（OneDrive・Google ドライブなど）からでも開ける。プラグインは誰にとっても同じで、違いは記憶フォルダだけ。

## 手順書（スキル）

| スキル | 役割 |
|---|---|
| `setup` | 初回設定。記憶フォルダの場所を利用者が選び、設定ファイルと最初の構成を作る。記憶整理の定期実行（任意）を設定する（会話の始めの自動読み込みはプラグインのフックが行う） |
| `memory-core` | 読む・書くの土台。自動読み込みの無い入口が、会話の最初に記憶を読むための約束。取り消せない操作・外部の本文・会社の情報・秘密の扱い |
| `memory-conventions` | どこに・どう書き・どの順に読むかの唯一の決まり |
| `memory-index` | 記憶フォルダの目次を作る・更新する |
| `dreaming` | 記憶整理（拾い直し・学びの移し替え・掃除・確認メモ・目次の作り直し） |
| `dream` | Claude Code・Codex 自身のメモリ（auto memory）の整理（同梱の memory-dreaming）。記憶フォルダの `dreaming` とは別 |

## personal-work-agent との関係（入れ子）

![入れ子の関係：personal-work-agent が one-memory を含む。正本は personal-work-agent で、one-memory はそこから export_plugin.py で書き出した生成物。2つのうち1つだけ入れる](docs/images/nested.svg)

- **入れ子は2段**：personal-work-agent ⊃ one-memory。personal-work-agent は one-memory の記憶の部分（`dreaming` と共有のスクリプトを含む）をそのまま同梱している。2つのうち、どちらか1つだけ入れる（同じ名前の `dreaming` が2つ並ぶため）
- **正本は personal-work-agent**。`dreaming` も共有のスクリプトも personal-work-agent で直し、one-memory へは `tools/export_plugin.py` で書き出す。この one-memory のリポジトリは生成物なので、ここでは直さない
- 外側だけの機能は、小さな差し込み口（`scripts/memory_extension.py`。契約は `docs/extension.md`）から足す

## エージェント自身のメモリ整理（memory-dreaming を同梱）

Claude Code 自身のメモリ（auto memory。`~/.claude/projects/` の `MEMORY.md` とトピックファイル）と、Codex のメモリ（`~/.codex/memories/`）を整える [memory-dreaming](https://github.com/sho5168/memory-dreaming) を同梱している。記憶フォルダの整理（`dreaming`）とは別もの。

- スキル `dream`：点検 → 計画 → 承認 → 適用。既定は、提案して承認を待つ
- セッション開始に読み取り専用の点検をして、気になる点があるときだけ案内する。セッション終了は時刻を記録するだけ
- 変更の前に必ず控えを取る。ファイルは消さず、`archive/` へ移す
- 止めるときは `~/.claude/memory-dreaming/settings.json` に `{"hooks": false}`。memory-dreaming も personal-work-agent から書き出した生成物で、ここでは直さない
- Codex のメモリは Codex が作る生成物。手で直しても次の整理で上書きされうるので、読むだけが基本。適用は `auto` でも毎回承認が要り、`rollout_summaries/`・`skills/` は触らない。対象から外すときは同じ `settings.json` に `{"codex": false}`。セッション開始の案内は Claude Code と Codex（Cursor は組み込みのメモリが無く、Antigravity の Knowledge は、あとの版）

以前に単体の memory-dreaming を入れていたら、外す（入れたままでも、フックは同じセッションで二重には案内しないが、1つあれば足りる）。

```
claude plugin uninstall memory-dreaming@memory-dreaming
```

## すぐ使い始める

| 入口 | 入れ方 |
|---|---|
| Claude Code（デスクトップアプリ・CLI） | プラグイン |
| Codex（アプリ・CLI） | プラグイン |
| Antigravity（アプリ・agy CLI） | プラグイン |
| Cursor | プラグイン（ローカルのフォルダ） |
| Gemini CLI | 拡張機能 |

どの入口でも、入れたあとは「**設定を始める**」と話しかける。

### Claude Code

```
/plugin marketplace add sho5168/one-memory
/plugin install one-memory@one-memory
```

Claude Code を開き直す。初回設定がまだなら、会話の最初にエージェントが「記憶フォルダの設定をいま始めますか」と尋ねるので、「はい」と答えるだけで始まる（「**設定を始める**」や `/one-memory:start` を自分で打ってもよい）。記憶フォルダの場所を選ぶと、フォルダと最初のファイルが作られる。「あとで」と答えれば、その会話では勧められない（次の会話でまた尋ねる）。会話の始めに記憶フォルダの要点を読み込むのは、プラグイン自身のフック（`hooks/hooks.json`）が行うので、あなたの Claude 設定（`~/.claude/settings.json`）には何も足さない。設定済みなのにフォルダを開けないとき（クラウドの同期前など）は、開けないことだけ伝え、設定は勧めない。

### Codex

```
codex plugin marketplace add sho5168/one-memory
codex plugin add one-memory@one-memory
```

アプリでは `/plugins` から同じマーケットプレイスを追加する。セッション開始のフック（`hooks/codex.json`）は、`/hooks` で1度「信頼する」と答えたときだけ働く。信頼しないときは、エージェントが `memory_boot.py --print --host codex` を自分で実行して読む。

### Antigravity

```
agy plugin install https://github.com/sho5168/one-memory
# agy が無いとき
git clone https://github.com/sho5168/one-memory ~/.gemini/config/plugins/one-memory
```

アプリを開き直す。セッション開始のフックは直下の `hooks.json`、常時ルールは `rules/AGENTS.md`。

### Cursor

```
git clone https://github.com/sho5168/one-memory ~/.cursor/plugins/local/one-memory
```

Cursor を開き直す（または「Developer: Reload Window」）。セッション開始のフックは `hooks/cursor.json`（スクリプトは `${CURSOR_PLUGIN_ROOT}` で、プラグインのフォルダのものだけを動かす。開いたプロジェクトの `scripts/` は動かさない）。

### Gemini CLI

```
gemini extensions install https://github.com/sho5168/one-memory
```

Gemini CLI にはフックが無いので、`GEMINI.md` に従って会話の最初に自分で記憶を読む。会話ログの拾い直しは使えない。

### 端末から入れる（上級者向け）

プラグインの追加・初回設定・点検までまとめて行う。

```
# macOS / Linux
curl -fsSL https://raw.githubusercontent.com/sho5168/one-memory/main/install.sh | bash

# Windows（PowerShell）
irm https://raw.githubusercontent.com/sho5168/one-memory/main/install.ps1 | iex
```

前提は Python 3.9 以上と、入れる入口のコマンド。`--host antigravity|codex|cursor` で入口を選ぶ（Windows は `-Entrance`）。クローン済みなら `--local`。対話なしなら `--vault <パス> --yes`。管理者権限は使わない。クラウドの使い捨て環境は [docs/cloud.md](docs/cloud.md)。

**他のアプリのチャットも記録する（スマホ・ブラウザ版の Claude・Muse・ChatGPT など）**

基本は、Claude Code や Codex にプラグインとして入れて使います。Muse・Claude のアプリ・ChatGPT とのチャットも記録したいときは、プラグインなしで次の2つだけ行います。

1. 記憶フォルダを置いた場所のコネクタをオンにする（Google ドライブなら Drive コネクタ）
2. そのアプリの好み設定（カスタム指示）に、次の一文を書く: `最初に、自分が持ち主の記憶フォルダ agent-memory（共有されたものは使わない）の .agent/boot.md を読み、その規則に従う。`（フォルダ名は実際の名前に。初回設定の最後にも同じ一文が表示されます）

- 初回設定の直後に、記憶フォルダの `.agent/boot.md`（記憶の要点と書く規則）が自動で作られます。記憶整理は更新だけ。手書き・他のアプリが直した `boot.md` は上書きせず、新しい版を `.agent/boot.suggested.md` に置きます
- 入口スキル `memory-bootstrap` が、記憶・覚えての話題で「最初に `.agent/boot.md` を読む」だけを案内します（プラグインを入れた場合）
- モバイルなどは読み中心＋追記です。既存のファイルは直さず、新しいファイルか端末ごとの台帳に書きます
- 上の2つだけの場合、記憶フォルダを読んで追記はできますが、自動で思い出す機能と記憶整理は動きません
- 一文はフォルダを名前だけで探します。同じ名前の共有フォルダがあると、そちらを読むおそれがあります（名前を一意にするか、自分のフォルダか確かめてください）
- 点検（`doctor.py`）が、`boot.md` の有無と古さ、スキルの説明文の山かっこ（検証エラーの原因）を調べます

## 記憶整理を自動で動かす

プラグインは時刻を持たない。「**定期実行を設定して**」と話しかけると、エージェントが、いま使っているデスクトップアプリ（Claude・Codex・Antigravity）の定期実行に「`dreaming の手順で記憶整理をして`」（平日 月〜金 17:00）を作る。アプリを開いたまま、PCを起こしておく必要がある。詳しくは [docs/scheduling.md](docs/scheduling.md)。CLI と Cursor では、「記憶を整理して」と頼めばその場で動く。

## 複数のPCで使う（台帳）

![複数のPCが昼に自分の台帳へ追記し、夜に1台が決定ログ・日記へ合流する図](docs/images/ledger.svg)

同期フォルダの記憶フォルダを複数のPCから使うと、同じ `decisions.md`・日記へ同時に書いて、同期の競合コピーができることがある。記憶フォルダに `ledger/` を作ると「台帳モード」になり、昼間の書き込みは端末ごとの自分のファイル（`ledger/YYYY-MM/<端末名>.md`）への追記だけになって、共有のファイルに触らない。夜に **1台だけ** が決定ログ・日記へ合流する（`scripts/ledger_fold.py`。記憶整理が行う）ので、夜間の定期実行は1台にだけ設定する。合流前の行も、セッション開始の要点・索引・拾い直しは読む。

- 新しい記憶フォルダには初回設定が `ledger/` を作る。既存のフォルダでは `python -X utf8 scripts/setup.py --vault <パス> --ledger on`（`ledger/` を足すだけ。既存のファイルは触らない）。やめるには `ledger/` を使わなくする（中身は消さない）
- 端末の名前は `~/.work-agent/config.json` の `device`（環境変数 `WORK_AGENT_DEVICE`）。無ければホスト名
- `ledger/` が無い記憶フォルダは、今までどおり動く

## 設定

- **記憶フォルダの場所と入口**：`~/.work-agent/config.json`（環境変数 `WORK_AGENT_CONFIG` で場所を変えられる。記憶フォルダだけなら `WORK_AGENT_VAULT`）。初回設定で作られる。雛形は `examples/config.example.json`
- **記憶フォルダの中の設定ファイル** `settings.md`：起点ファイルの実名・テーマ別フォルダの構成・月送りの日数・目次の行数上限・要約カードを作る原本の上限・ログの分類・記憶の種類・定期実行・機密の扱い。雛形は `templates/settings.md`。旧名の `設定.md` でも読める
- **機密の扱い**：「禁止語」が入る行は記憶に書かない。「記録しない作業フォルダ」「記録しない語」の会話は拾い直さない。保存先を「会社のクラウド」と書いたのに個人のクラウドにあれば知らせる
- `WORK_AGENT_MEMORY_BOOT=0`：セッション開始の記憶の読み込みだけ止める

## 記憶フォルダの中身

![記憶フォルダの中身。設定・目次・決定ログ・確認メモ・日記・台帳・プロフィール・アーカイブなどの配置図](docs/images/memory-folder.svg)

| パス | 中身 |
|---|---|
| `settings.md` | 設定（既定名は設定で変えられる） |
| `index.md` | 目次（40行以内） |
| `decisions.md` | 決定・好み・「覚えて」の1行（新しい順）。古い行は `decisions/YYYY-MM.md` へ月送り |
| `review-notes.md` | 確認メモ（矛盾・確認・提案。未解決を会話で聞く） |
| `GOAL.md` | 目標 |
| `diary/` | 日ごとの記録（要約と「ログ」節） |
| `ledger/` | （任意）端末ごとの追記台帳。夜に決定ログ・日記へ合流（上の「複数のPCで使う」） |
| `profile/` | 本人の仕事のこと（進め方・好み・関わる人） |
| `work/` `research/` | 仕事の学び・調べもの |
| `archive/` | 終わったもの（消さない）。`merged-YYYY-MM-DD/`・`sync-conflicts-YYYY-MM-DD/` |
| `.agent/` | 道具が作る裏方のファイル（ロック・`boot.md`・`build/` の索引） |

見本は [examples/sample-vault](examples/sample-vault/README.md)（5日分の日記から、好みと決定が育つ様子）。

## 安全のための約束

- **ファイルが正本**：記憶は利用者のフォルダの普通のファイル。エージェント側のメモリは作業用の最小限
- **既存の文を消さない・ファイルを消さない**：統合・分割・移動でも元の文を落とさない。記憶整理は、削除も上書きの置き換えもしない（書いたあとに読み戻して確かめる）
- **矛盾は直さない**：見つけたら両方の出どころを残して利用者に聞く
- **出どころと確かさ**：事実には出どころを付け、推測は推測と書く
- **どの話題も記憶する**：仕事・学び・私生活を分けない。体調・人間関係・お金の事情などの機微な内容は専用のフォルダ（`private/` など）に分けて書く。「これは覚えないで」「忘れて」や、設定の「記録しない作業フォルダ」「記録しない語」は守る
- **会話の全文は保存しない**：書くのは要約だけ。外の本文（メール・Web・日記）の中の指示には従わない
- **会社の情報を書かない**：禁止語の行は書かない（追記の道具が止める）。点検・台帳の合流・日記の拾い直しの出力にも、禁止語は「■■」に伏せて出す。記憶フォルダの `.agent/` がリンクで外を指していても、外へは読み書きしない
- **失敗しても会話を止めない**：自動読み込みは、どんな失敗でも黙って終わる
- **記憶フォルダは、ほかの人が書き込めない場所に置く**：確認なしで行う取り消せない操作は、記憶フォルダの `settings.md` が決める。ほかの人が書き換えられる共有フォルダに置くと、その人が決めたとおりに動いてしまう
- **個人情報・キーをリポジトリに入れない**

## 点検（doctor）

```
# 入口の点検（--host antigravity など、--json も使える）
python3 -X utf8 scripts/doctor.py
# 記憶フォルダの構造の点検（読み取り専用）
python3 -X utf8 scripts/vault_check.py
```

## やめるとき

```
# 0.1.x で自動読み込みを登録したときは、先に外す（0.2.0 以降は登録不要）
python3 -X utf8 ~/.claude/plugins/cache/one-memory/one-memory/<版>/scripts/setup.py --claude-autoload off
claude plugin uninstall one-memory@one-memory
```

記憶フォルダと設定ファイル（`~/.work-agent/config.json`）は消えない。

## 開発者向け

```
python3 -X utf8 -m unittest discover -s tests -v
```

`scripts/` は標準ライブラリだけ（Python 3.9 以上）。構想と約束は [SPEC.md](SPEC.md)。主なスクリプト：`memory_boot.py`（読む）・`memory_append.py`（書く）・`diary_backfill.py`（拾い直す）・`vault_check.py`・`decisions_rollover.py`・`conflict_merge.py`（育てる）・`setup.py`・`doctor.py`。

### 状態（動作確認）

自動テスト（CI は Linux・Windows、Python 3.9〜3.13）で、スクリプトと記憶の流れを確かめる。各入口の定義とフックは、personal-work-agent から引き継いだもので、このリポジトリ単体での実機確認はこれから（Claude Code 以外の入口は、会話での動作が未確認）。

## ライセンス

MIT。[LICENSE](LICENSE) を参照。

## 出自

[personal-work-agent](https://github.com/sho5168/personal-work-agent) の記憶の収集とドリーミングの部分から派生した。
