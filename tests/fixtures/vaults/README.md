# 古い版の記憶フォルダの見本

`tests/test_upgrade.py` が、ここにある見本を一時フォルダへ写して、今のコードで移行・読み込み・追記までできること（行が1つも減らないこと）を確かめる。

## 作り方

- 各フォルダ名は、その版のプラグイン（`.claude-plugin/plugin.json` の `version`）。**その版の本物のコード**（`git worktree add /tmp/om-<版> <コミット>`）で作った
- 手順: 偽のホーム・設定ファイル（`WORK_AGENT_CONFIG`）・端末名（`WORK_AGENT_DEVICE=pc-a`）を指定し、その版の `scripts/setup.py --vault <一時フォルダ> --host claude-code --yes` で記憶フォルダを作る → その版の `scripts/memory_append.py` で決定2件・日記のログ2行を足す → 好みのファイル（`profile/preferences.md`）と企画メモ（`work/sample-project.md`）を足す → その版の `memory_compile.py` を動かす
- 中身は、作り物の一般的な文だけ（個人の値は入れない）
- `.agent/`（ロック・boot.md・索引。一時フォルダの絶対パスが入るうえ、作り直せる）は入れていない。形式の印も、この見本には無い（古い記憶フォルダの再現）

| フォルダ | コミット | 補足 |
|---|---|---|
| `0.10.3/` | `fd090dd` | `setup.py --ledger off`（台帳なし。決定ログ・日記へ直接書く形） |
| `0.14.0/` | `8b8863e` | 台帳あり（新しい記憶フォルダの既定） |
| `0.16.1/` | `017c4b9` | 台帳あり（0.17.0 の直前） |

## 版を出すたびに

版を上げるたびに、その版のコードで見本を1つ足す（`tests/fixtures/vaults/<版>/`）。形式を変える版（`FORMAT` を上げる版）では、必ずその前の版の見本が移行を通ることを確かめる（`docs/migrations.md`）。
