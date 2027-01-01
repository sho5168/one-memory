# 種類と関係の枠

## 種類と関係（ファイルの冒頭）

テーマ別のファイルの冒頭に、種類と関係を書く小さな枠（YAML）を任意で置ける。書かなくても動く。

```
---
type: project
status: active
aliases: [ワンメモリ, one-memory]
related:
  part_of: work/personal-work-agent.md
  involves: [profile/people/tanaka.md]
  see_also: [research/file-memory-paper.md]
---
```

- 書くのは、スカラー・`[a, b]` の一覧・`related:` の下の1段の入れ子だけ。値の関係先は、記憶フォルダからの相対パス（1つなら文字列、複数なら一覧）
- 種類（type）は既定の8つ：person（人）・preference（好み・進め方）・project（案件・個人開発）・topic（調べもの・学びのテーマ）・decision（決定）・event（日々の出来事）・source（外の資料の要約）・private（機微な内容）。設定の「記憶の種類（types）」の節に「- 名前: 説明」で足せる
- 関係（related）は既定の6つ：part_of（所属）・involves（関わる人）・about（話題）・decided_in（決定の場）・replaces（置き換え）・see_also（参照）
- `aliases` は別名。検索はこの語でもそのファイルを見つける
- 枠が無いファイルは、最上位のフォルダから種類を推す（profile→person、work・projects→project、research→topic、private→private、ほかは topic）。推したものは「推定」と区別される
- 会話中に新しく作るファイルには、この枠を付ける。決定ログ・日記の行は今までの1行の形のまま（枠は付けない）。README・目次・決定ログ・確認メモ・目標・日記・アーカイブにも付けない
- 既存のファイルへの書き足しは、記憶整理（`dreaming`）が毎晩自動で行う。冒頭に枠を足すだけで、本文は1文字も変えない（書いたあとに読み戻して確かめる）。書き換えられないストレージ（別のアプリが作ったファイルで編集できないなど）のファイルには触らず、そのフォルダの `README.md` の表に「種類」「関係」の列を足して代える
- 種類と関係の一覧は、`.agent/build/map.md`（種類ごとの一覧と関係。PC のセッション開始と追記のあとに自動で作られる作り物で、直さない。いつでも作り直せる）にもある。スマホや claude.ai で全体を見渡したいとき、必要なときだけ開く。機械用の `graph.json`（関係の一覧。冒頭の枠の関係と、本文のリンク `[文](相対パス.md)`・`[[名前]]`）から作る
