# クラウド・チームでの自動導入

使い捨てのクラウド環境（コンテナ）や、チームのリポジトリで、プラグインを自動で入れる方法。記憶フォルダはコンテナの中に残らないので、コネクタ経由（Google Drive など）か、同期するフォルダにする。

## Claude Code on the web（セットアップスクリプト）

環境の設定にあるセットアップスクリプトに、次を書く。セッションの開始前に1回実行される。

```
#!/bin/bash
claude plugin marketplace add sho5168/agent-memory-dreaming
claude plugin install agent-memory-dreaming@agent-memory-dreaming
dir="$(ls -d "$HOME"/.claude/plugins/cache/agent-memory-dreaming/agent-memory-dreaming/*/ | sort | tail -n 1)"
python3 -X utf8 "${dir}scripts/setup.py" --connector "Google Drive の AgentMemory/" --yes
```

- `--connector` の引数は、記憶フォルダの場所の説明。claude.ai でそのドライブのコネクタを追加しておく
- 設定ファイル（`~/.work-agent/config.json`）が既にあれば、確認なしには書き換えない
- 最初のファイルは、会話で「設定を始める」と言ったときに、setup 手順書がコネクタ経由で作る

## クラウドの会話から記憶へ書く（drive-capture）

クラウドのセッションは、記憶フォルダをファイルとして開けないことが多い。Google Drive のコネクタがあれば、`drive-capture` が台帳（`ledger/YYYY-MM/`）へ新しいファイルを1つ作って書く。夜の整理が PC で決定ログ・日記へ合流する。台帳モードが要る（README の「複数のPCで使う（台帳）」）。セッション開始の自動読み込みは、記憶フォルダを開けないときは動かない。

## リポジトリで自動に入れる（`.claude/settings.json`）

チームのリポジトリに次を置くと、そのリポジトリで Claude Code を開いた人に、プラグインの導入が案内される。

```json
{
  "extraKnownMarketplaces": {
    "agent-memory-dreaming": {
      "source": { "source": "github", "repo": "sho5168/agent-memory-dreaming" }
    }
  },
  "enabledPlugins": {
    "agent-memory-dreaming@agent-memory-dreaming": true
  }
}
```

- 各自の初回設定は、各自が「設定を始める」と話して行う。記憶フォルダは個人ごとに別
- 導入のあとの点検は `python3 -X utf8 scripts/doctor.py`（プラグインのフォルダの中）
- 記憶フォルダを決めずに使い始めても、会話は止まらない（記憶の作業の前に、設定を提案するだけ）
