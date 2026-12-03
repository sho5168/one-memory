"""SessionStart hook: inject the three-heading output format rule every session.

Reads the hook payload (JSON) from stdin. On SessionStart, prints a JSON
object whose additionalContext carries the output-format instruction, so the
rule is active from the first turn of every session without the user having
to restate it. Any other event (or unreadable input) exits silently so this
hook can never break a session.
"""
import json
import sys

import plugin_identity

INSTRUCTION = """[出力形式の規則（{plugin}）]
まとまった出力（作業の報告・調査結果・提案・計画・比較のまとめ）は、次の3つの小見出しをこの順で使い、各見出しの下に文章を書くこと。

## 結論
答え・結果・決まったことを先に、1〜3文で。

## 内容
根拠・詳細・内訳。箇条書き可。不確かな点は不確かと明記する。

## 次のアクション
次にやることを、担当（本人／エージェント）と期限・条件つきで。ない場合は省略せず「なし」と書く。

短い質疑応答や雑談には適用しない。見出しの前後に前置きや末尾のまとめを付けない。各見出しは要点だけにし、中身は軽く保つこと。""".replace('{plugin}', plugin_identity.name())


def main():
    try:
        payload = json.load(sys.stdin)
    except Exception:
        return 0
    if not isinstance(payload, dict):
        return 0
    if payload.get("hook_event_name") != "SessionStart":
        return 0
    out = {
        "hookSpecificOutput": {
            "hookEventName": "SessionStart",
            "additionalContext": INSTRUCTION,
        }
    }
    print(json.dumps(out, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
