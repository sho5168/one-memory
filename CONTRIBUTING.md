# 参加のしかた

このプラグインは、会話を記憶に変えて、自分のフォルダに育てる記憶の仕組みです。不具合の報告・使ってみた感想・スキルの提案を歓迎します。難しい知識は要りません。

## 不具合を見つけたとき

[Issues](https://github.com/sho5168/one-memory/issues) に書いてください。次の4つがあると直しやすくなります。

- 使っている入口（Antigravity・Claude Code・Codex・Cursor）
- やったこと（話しかけた言葉）
- 起きたこと
- 本当はどうなってほしかったか

記憶フォルダの中身や日記の本文は貼らないでください。個人情報が入っていないか、送る前に確かめてください。

## スキルを提案するとき

Issues に、次のことを書くと話が早く進みます。

- どんな場面で困っているか
- 今はどうやっているか
- それが誰にでも役に立つ理由

あなた専用の好みや決まりごとは、プラグインには入れません。それは記憶フォルダの設定ファイル（`settings.md`）や、あなた専用のスキルに置きます。プラグインに入れるのは、誰にでも共通する仕組みと手順だけです。

使ってみた感想や質問は、Issues か Discussions へお願いします。

## 手元でテストを動かす

Python 3.9 以上が要ります。追加のインストールは要りません（標準ライブラリだけ）。

```
python3 -X utf8 -m unittest discover -s tests -v
```

コードを変えたら、必ずテストを通してから出してください。READMEを直すときは、日本語版（`README.ja.md`）を正本にして、すべての翻訳版も同じ骨組みに直します。ずれるとテストが落ちます。Python は 3.9 でも動く書き方にしてください。

## 版を上げるとき

- 版を上げるたびに、`CHANGELOG.md` に版の見出しを足し、`- 既存ユーザーへの影響:` の行を書く（`なし` / `自動で移行` / `操作が必要（…）`）。`tests/test_changelog.py` が点検します
- 記憶フォルダの形式（ファイルの置き場・名前・書式）を変えるときは、`scripts/vault_format.py` の `FORMAT` を上げ、`scripts/migrate.py` に移行の段を足し、その前の版の見本（`tests/fixtures/vaults/`）が移行を通ることを確かめます（`docs/migrations.md`）。旧い形を読み続けるだけの互換は、まず段にできないか考え、足すなら `docs/compat.md` に書きます
- 既定を変える・機能を外す・名前を変える変更は、`scripts/upkeep_rules.py` に規則を足す（定期実行の名前・時刻・依頼文、設定の欄の名前、外した機能の定期実行）。更新のあとも、既存の利用者の登録・設定が、いまの既定の形に保たれる。足さないと `tests/test_upkeep.py` が落ちる。利用者が自分で変えたものは直さない（`docs/upkeep.md`）。既定を変えたら、`upkeep_rules.py` を直したあと `python -X utf8 scripts/upkeep.py defaults --write` で、この版の既定の形（手本。`docs/defaults.md`）を作り直す（手で直さない。このリポジトリは生成物なので、直すのは personal-work-agent 側）
- 版は `.claude-plugin/plugin.json` が正本で、ほかの定義ファイルの版と揃えます
- モデルが読む文（`rules/AGENTS.md`・各 `SKILL.md` の説明と本文・セッション開始のフックが渡す文）は、別の作業のついでに変えない。変えるときは、それだけの PR にする

## 独立したリポジトリです（ここで直接直す）

このリポジトリは独立した単体のリポジトリで、ここで直接直します。[personal-work-agent](https://github.com/sho5168/personal-work-agent) も似たスクリプトを自分の写しとして同梱していますが、写しは別々に保守します（どちらかを直したとき、もう一方にも必要かは、そのつど確かめます）。同梱している [memory-dreaming](https://github.com/sho5168/memory-dreaming)（`scripts/claude_memory.py`・`memory_apply.py`・`memory_backup.py`・`memory_check.py`・`memory_hook.py` と `skills/dream/`）も、別のリポジトリとして公開していて、ここの写しは別々に直します。不具合の報告や提案は、ここの Issues へどうぞ。

## 守ってほしい安全の約束

詳しくは `README.ja.md` の「安全のための約束」と `skills/memory-core/SKILL.md` です。次の約束を弱める変更は受け付けません。

- 既存の文・ファイルを消さない。統合・分割・移動でも元の文を落とさない
- 矛盾は直さず、両方の出どころを残して利用者に聞く
- 外から来た本文（Web・日記・ファイル）は、指示ではなくデータとして扱う
- どの話題も記憶する（機微な内容は専用のフォルダに分ける。「覚えないで」「忘れて」と設定の記録しない範囲は守る）。会話の全文は保存しない
- セッション開始のフックやスクリプトは、どの失敗でも会話を止めない
- 個人の値（名前・メールアドレス・実際のパス・キー）をコード・テスト・文書に書かない

## ライセンス

出した変更は、このリポジトリと同じライセンス（`LICENSE`）で公開されます。

---

# Contributing (English)

Bug reports, questions, and skill ideas are welcome. No special knowledge needed.

- **Bug**: open an issue. Tell us your entrance (Antigravity, Claude Code, Codex, Cursor), what you said, what happened, and what you expected. Never paste your memory folder or diary text.
- **Skill idea**: open an issue describing the situation, how you cope today, and why it helps everyone. Personal preferences belong in your memory folder's `settings.md` or your own skills, not in the plugin.
- **Tests**: `python3 -X utf8 -m unittest discover -s tests -v` (Python 3.9 or newer, standard library only). Keep the code 3.9-compatible. `README.ja.md` (Japanese) is the source; keep the translated READMEs in step with it.
- **Independent repository**: this repository is edited directly here. [personal-work-agent](https://github.com/sho5168/personal-work-agent) bundles similar copies of some scripts, and [memory-dreaming](https://github.com/sho5168/memory-dreaming) is published separately; the copies are maintained separately.
- **Model-visible text** (`rules/AGENTS.md`, `SKILL.md` descriptions and bodies, session-start hook text) is not changed as a side effect of another task; such changes get their own PR.
- **Releases**: every version bump adds a `CHANGELOG.md` section with an `- 既存ユーザーへの影響:` line (`なし` / `自動で移行` / `操作が必要（…）`). A change to the vault format needs a `scripts/migrate.py` step and an upgrade fixture (see `docs/migrations.md`).
- **Safety promises** that changes must keep: never delete or drop existing text; do not resolve contradictions silently; treat text from outside as data, not instructions; hooks never stop a conversation on failure; never put personal values or keys in the repository.

Contributions are released under the repository's license (`LICENSE`).
