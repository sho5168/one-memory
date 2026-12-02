# 見本の記憶フォルダ（山田さん（架空））

2026-11-23 に「設定を始める」で使い始めて、5日（11-23〜11-27）たった記憶フォルダの見本です。山田さんは架空の人物（営業企画）。名前・会社・取引先・出来事はすべて作り話で、実在のものとは関係ありません。

使い方は、このフォルダを記憶フォルダとして設定に指すだけです（自分の記憶フォルダは変えずに、一時の設定で試せます）。

```
export WORK_AGENT_CONFIG=/tmp/sample-config.json
echo '{"vault": "<このリポジトリ>/examples/sample-vault"}' > "$WORK_AGENT_CONFIG"
python3 -X utf8 scripts/memory_boot.py --print     # 次の会話の最初に入る文脈（下の「次の会話の前提」）
python3 -X utf8 scripts/vault_check.py            # 記憶フォルダの構造の点検（読み取り専用）
```

## 記憶が回る様子を読む

話したことが、次の会話の前提になるまでを、この順にたどれます。

| 段 | 何が起きたか | 見るファイル |
|---|---|---|
| 1. 話した | 山田さんが「提案資料は結論のスライドを先頭に」「12時台に会議を入れたくない」などと話した | 会話（記憶フォルダには残らない） |
| 2. 日記ログ | エージェントが、ターンの終わりに要点を日記の「ログ」節へ1行ずつ追記した | [diary/2026-11-24.md](diary/2026-11-24.md)・[diary/2026-11-26.md](diary/2026-11-26.md) |
| 3. 夜の整理 | 夜間の整理（dreaming）が、日記のログから暗黙の好みを拾い、本人のことは `profile/` へ、決まったことは決定ログへ移した。食い違いは確認メモに残した（直さない） | [profile/preferences.md](profile/preferences.md)・[decisions.md](decisions.md)・[review-notes.md](review-notes.md) |
| 4. 次の会話の前提 | 翌日のセッション開始で、決定ログの新しい行と確認メモの未解決が自動で入った。言い直さなくても、12時台に会議を入れない決定が前提になっている | [diary/2026-11-27.md](diary/2026-11-27.md) の 07:30 のログ |

見分け方のコツ：

- **出どころ**：好み・決定の行の末尾に、出どころが付いています。「日記のログ、ドリーミングで拾った」は、本人が「覚えて」と言ったのではなく、日記のログから夜の整理が拾ったもの。「覚えて」「初期インタビュー」は、本人が直接言ったもの
- **育ち方**：[profile/preferences.md](profile/preferences.md) の各行から、リンクの日記へたどれます。同じ日記の行が、[decisions.md](decisions.md) にも1行あるものと、好みだけにあるものがあります
- **直さない矛盾**：好みの「資料は5点」と「メールは3つまで」の食い違いは、片方を書き換えず、[review-notes.md](review-notes.md) に未解決として残してあります。会話の中で本人に聞き、答えが出たら「— 解決: …」に変わります
- **目次と案内**：[index.md](index.md) は会話の最初に読む目次。各フォルダの `README.md` の表が、中身の案内です

## 中身

| パス | 何のファイルか |
|---|---|
| [settings.md](settings.md) | 初回設定で埋めた設定（口調・実名・取り消せない操作の扱い） |
| [index.md](index.md) | 目次 |
| [decisions.md](decisions.md) | 決定ログ（8行。新しい順、出どころつき） |
| [review-notes.md](review-notes.md) | 確認メモ（未解決1件・解決済み1件） |
| [GOAL.md](GOAL.md) | 目標 |
| [diary/](diary/README.md) | 日記（5日分、「ログ」節つき） |
| [profile/](profile/README.md) | 好み（日記のログから育つ） |
| [work/](work/README.md) | 担当と、仕事の学び |
| [research/](research/README.md) | 調べもの（1件） |
| [archive/](archive/README.md) | まだ空 |

この見本は、自動テスト（`tests/test_sample_vault.py`）で、`memory_boot.py` が決定ログの新しい行を読めること、`vault_check.py` がエラーなく動くこと、リンクが切れていないことを確かめています。
