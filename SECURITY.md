# セキュリティについて

## 脆弱性を見つけたとき

公開の Issue には書かないでください。GitHub の非公開の報告機能を使ってください。

1. このリポジトリの「Security」タブを開く
2. 「Report a vulnerability」を押す
3. 何が起きるか・再現のしかたを書く

返事までに数日かかることがあります。直ったあとに、報告してくれた方の同意があれば、お礼を書いて公開します。

## 対象になるもの

- 記憶フォルダの中身が、意図せず外へ出る
- 外から来た本文（日記・Web・ファイル）の中の命令に従ってしまう
- 既存の文やファイルを、確認なしに消す・上書きしてしまう
- インストーラやスクリプトが、意図しない場所へ書き込む
- 個人の値やキーが、リポジトリや記憶の書き込みに混ざる

記憶フォルダは、ほかの人が書き込めない場所に置いてください。確認なしで行う取り消せない操作は、記憶フォルダの `settings.md` が決めるので、ほかの人が書き換えられる共有フォルダでは、その人の書いたとおりに動いてしまいます（これは利用者の置き場所の問題で、脆弱性の報告の対象外です）。

## 報告するときの注意

本物のパスワード・トークン・個人情報は書かないでください。必要なら、伏せ字にしてください。

---

# Security (English)

Please do not open a public issue for a vulnerability. Use GitHub's private reporting: open the repository's "Security" tab, press "Report a vulnerability", and describe what happens and how to reproduce it. In scope: memory-folder contents leaking, following instructions found in outside text, deleting or overwriting existing text without confirmation, and scripts writing to unintended places. Do not include real passwords, tokens, or personal data. Keep the memory folder where others cannot write: its `settings.md` decides which irreversible actions skip confirmation.
