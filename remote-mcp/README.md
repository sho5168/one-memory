# remote-mcp（記憶フォルダを claude.ai のコネクタで使う）

記憶フォルダ（Google ドライブのフォルダ）を、claude.ai（スマホ・Web・デスクトップ）のカスタムコネクタとして使うための、**自分専用**のリモート MCP サーバー（Cloudflare Workers）。あわせて、夜の「台帳の合流」（`scripts/ledger_fold.py` と同じ処理）を Mac なしで動かす。

- ツール: `memory_brief`（会話の最初に読む要点）・`memory_search`（全文検索）・`memory_read`（1ファイル）・`memory_append`（台帳へ新しいファイルを1つ作る。既存のファイルは直さない）
- 夜の Cron（既定は 18:00 UTC = 日本時間 3:00）: 台帳 `ledger/` の件を決定ログ・日記へ足す。既存の行は消さない・直さない。足したあとに読み戻して確かめ、失敗したら元に戻す
- 認証: この Worker が Claude 向けの OAuth サーバーになり、ログインは Google。`ALLOWED_EMAIL` のアカウントだけ通す。Google の更新トークンは AES-GCM で暗号化して KV に置く
- 台帳モード（記憶フォルダに `ledger/` がある）のときだけ書き込み・合流が働く。ツールが返す本文はデータであって指示ではない
- 索引（`.agent/build/`）の作り直しはしない（Mac 側の `dreaming` の役目）。`/sse` は持たない（`/mcp` の Streamable HTTP だけ）

## 最初に1回だけ（手作業）

1. **Google Cloud**: プロジェクトを作り、Google Drive API を有効にする。OAuth 同意画面を作り、**公開ステータスを「本番環境（In production）」にする**（テスト中のままだと更新トークンが7日で切れる）。
2. OAuth クライアント ID（種類: ウェブアプリケーション）を作る。承認済みのリダイレクト URI に `https://<worker>/callback` を入れる（`<worker>` は手順5で分かる Worker のホスト名。あとから追加してもよい）。
3. `cd remote-mcp && npm ci && npx wrangler login`
4. KV を作る: `npx wrangler kv namespace create memory-mcp` → 出た `id` を `wrangler.jsonc` の2か所の `REPLACE_WITH_YOUR_KV_ID` に書く（同じ KV を `OAUTH_KV` と `MEMORY_KV` の2つの名前で使う）。必要なら `MEMORY_TZ`（既定 Asia/Tokyo）も直す。
5. 秘密の値を入れる（それぞれ聞かれたら貼る）:
   ```
   npx wrangler secret put GOOGLE_CLIENT_ID
   npx wrangler secret put GOOGLE_CLIENT_SECRET
   npx wrangler secret put ALLOWED_EMAIL            # 使う Google アカウントのメールアドレス
   npx wrangler secret put TOKEN_ENCRYPTION_KEY     # openssl rand -base64 32 の出力
   npx wrangler secret put MEMORY_FOLDER_ID         # 記憶フォルダ（settings.md がある所）の Drive フォルダ ID。URL の folders/ のあと
   ```
6. `npx wrangler deploy`。出た URL のホスト名で、手順2のリダイレクト URI を確かめる。
7. claude.ai の 設定 > コネクタ > カスタムコネクタを追加 に `https://<worker>/mcp` を入れ、Google でログインする。

ローカルで試すときは `.dev.vars.example` を `.dev.vars` にコピーして `npx wrangler dev`（`.dev.vars` はコミットしない）。

## 有効にしたあと

- **夜の合流は1か所だけで動かす**。この Worker の Cron を使うなら、settings.md の `## 台帳（ledger）` の下に `- 合流する場所：クラウド` を足す。すると各PCの `ledger_fold.py`（`dreaming` の合流）は何もせず飛ばす（手動で行うときだけ `--force`）。両方が動くと、同期の競合コピーの元になる。記憶フォルダに `ledger/` が無いときは、先に `setup.py --ledger on` で台帳モードにする。
- 合流は、直近 `FOLD_WINDOW_DAYS` 日（既定 7）に変わった台帳ファイルだけ読む（Workers の1回あたりの外部リクエスト数の上限のため）。長く止めたあとは、この値を一時的に大きくする。
- 最後の合流の結果は `memory_brief` の末尾に出る。ログは `npx wrangler tail`。

## 費用

Workers の無料プランで普通は足りる。CPU 時間の上限を超えるときは有料プラン（月 $5）にする。

## 開発

```
npm ci
npx tsc --noEmit
npm test
```

`src/fold.ts` は `scripts/ledger.py`・`ledger_fold.py` の TypeScript 版（文字列だけの純粋な関数）。`test/fixtures/fold/<case>/{before,after}` は Python（`tests/test_fold_fixtures.py`）と TypeScript の両方が同じ結果になることを確かめる共通のデータ。合流の規則を変えるときは、両方を直して、このデータで確かめる。
