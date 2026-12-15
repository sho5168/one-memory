#!/usr/bin/env bash
# One Memory のインストーラ（macOS / Linux）。
#
#   curl -fsSL https://raw.githubusercontent.com/sho5168/one-memory/main/install.sh | bash
#   bash install.sh [--local] [--vault PATH] [--connector 説明] [--host claude-code|antigravity|codex|cursor] [--yes] [--overwrite-config] [--no-doctor] [--no-autoload]
#
# やること: 入口（既定は Claude Code。--host で Antigravity・Codex・Cursor も選べる）にプラグインを入れる（入っていれば更新）→ 初回設定（scripts/setup.py）→ 点検（scripts/doctor.py）。
# sudo は使わない。記憶フォルダの場所は利用者が決める。
set -euo pipefail

REPO="sho5168/one-memory"
PLUGIN="one-memory"
PLUGIN_ID="${PLUGIN}@${PLUGIN}"

say() { printf '%s\n' "$*"; }
die() { printf '✗ %s\n' "$*" >&2; exit 1; }
# 前に --local で作ったリンクの行き先が消えていると、[ -e ] は偽になり、リンクの作り直しが「File exists」で失敗する。壊れたリンクだけ外す（実体のフォルダは消さない）
drop_broken_link() { if [ -L "$1" ] && [ ! -e "$1" ]; then rm -f "$1"; say "  壊れたリンクを外した: $1"; fi; }

usage() {
  cat <<'USAGE'
使い方: bash install.sh [オプション]
  --local              GitHub ではなく、いまのクローン（このスクリプトのあるフォルダ）から入れる
  --vault PATH         記憶フォルダ（対話なしで決める）
  --connector 説明     記憶フォルダがコネクタ経由のとき、その場所の説明（例: "Google Drive の Agent Memory/"）
  --host NAME          使う入口（claude-code / antigravity / codex / cursor。既定は claude-code）
  --yes                確認に「はい」と答える（対話なし。場所は --vault PATH で必ず指定する）
  --overwrite-config   既存の設定ファイルの記憶フォルダを書き換える
  --no-doctor          最後の点検を行わない
  --no-autoload        （互換のため残してある。0.2.0 から会話の始めの読み込みはプラグインのフックが行うので、何もしない）
  -h, --help           この説明
USAGE
}

LOCAL=0
DOCTOR=1
AUTOLOAD=1
YES=0
HAVE_TARGET=0
SETUP_ARGS=()
HOST="claude-code"

while [ $# -gt 0 ]; do
  case "$1" in
    --local) LOCAL=1 ;;
    --no-doctor) DOCTOR=0 ;;
    --no-autoload) AUTOLOAD=0 ;;
    --yes|-y) YES=1; SETUP_ARGS+=(--yes) ;;
    --overwrite-config) SETUP_ARGS+=(--overwrite-config) ;;
    --vault|--connector|--host)
      [ $# -ge 2 ] || die "$1 には値が要る"
      [ "$1" = "--host" ] && HOST="$2" || HAVE_TARGET=1
      SETUP_ARGS+=("$1" "$2"); shift ;;
    --vault=*|--connector=*|--host=*)
      [ "${1%%=*}" = "--host" ] && HOST="${1#*=}" || HAVE_TARGET=1
      SETUP_ARGS+=("${1%%=*}" "${1#*=}") ;;
    -h|--help) usage; exit 0 ;;
    *) usage >&2; die "知らないオプション: $1" ;;
  esac
  shift
done

case "$HOST" in
  claude-code|antigravity|codex|cursor) ;;
  *) die "--host は claude-code / antigravity / codex / cursor のどれか（指定値: ${HOST}）" ;;
esac

# --- 前提の確認 ---
if [ "$HOST" = "codex" ] && ! command -v codex >/dev/null 2>&1; then
  cat >&2 <<'MSG'
✗ Codex（codex コマンド）が見つからない。先に入れてから、もう一度実行する。
  入れ方: https://developers.openai.com/codex
  入れたあとは、新しい端末を開いてから実行する。
MSG
  exit 1
fi
if [ "$HOST" = "cursor" ] && [ "$LOCAL" = 0 ] && ! command -v git >/dev/null 2>&1; then
  die "git が見つからない（クローンして入れる）。git を入れてから、もう一度実行する"
fi
if [ "$HOST" = "antigravity" ] && [ "$LOCAL" = 0 ] && ! command -v agy >/dev/null 2>&1 && ! command -v git >/dev/null 2>&1; then
  die "git が見つからない（agy も無いため、クローンして入れる）。git を入れてから、もう一度実行する"
fi
if [ "$HOST" = "claude-code" ] && ! command -v claude >/dev/null 2>&1; then
  cat >&2 <<'MSG'
✗ Claude Code（claude コマンド）が見つからない。先に入れてから、もう一度実行する。
  入れ方: https://docs.claude.com/ja/docs/claude-code/setup
  （macOS / Linux の例: curl -fsSL https://claude.ai/install.sh | bash ）
  入れたあとは、新しい端末を開いてから実行する。
MSG
  exit 1
fi

PY=""
for candidate in python3 python; do
  if command -v "$candidate" >/dev/null 2>&1 && "$candidate" -I -c 'import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)' >/dev/null 2>&1; then
    PY="$candidate"
    break
  fi
done
[ -n "$PY" ] || die "Python 3.9 以上（python3 または python）が見つからない。https://www.python.org/downloads/ から入れる"

# 入力の元: 端末があればそこから聞く（curl | bash でも聞ける）。無ければ対話なしで決める必要がある
INTERACTIVE=0
TTY_IN=""
if [ -t 0 ]; then
  INTERACTIVE=1
elif (exec </dev/tty) 2>/dev/null; then
  INTERACTIVE=1
  TTY_IN="/dev/tty"
fi
if [ "$HAVE_TARGET" = 0 ] && { [ "$INTERACTIVE" = 0 ] || [ "$YES" = 1 ]; }; then
  die "記憶フォルダの場所は利用者が決めます（--yes だけでは選びません）。--vault PATH で場所を付けて、もう一度実行する（端末があれば、--yes なしで実行すると一覧から選べる）"
fi


local_source() {
  # --local のとき、このスクリプトのあるフォルダ（クローン）を返す
  local script="${BASH_SOURCE[0]:-}"
  [ -n "$script" ] && [ -f "$script" ] || die "--local は、クローンした install.sh を直接実行したときだけ使える"
  (cd "$(dirname "$script")" && pwd)
}

if [ "$HOST" = "antigravity" ]; then
  say "▶ Antigravity にプラグインを入れる"
  PLUGIN_DIR="$HOME/.gemini/config/plugins/$PLUGIN"
  URL="https://github.com/$REPO"
  SOURCE="$URL"
  if [ "$LOCAL" = 1 ]; then
    SOURCE="$(local_source)"
    [ -f "$SOURCE/.antigravity-plugin/plugin.json" ] || die "プラグインの定義が見つからない: $SOURCE/.antigravity-plugin/plugin.json"
  fi
  if command -v agy >/dev/null 2>&1; then
    agy plugin install "$SOURCE" || die "agy plugin install が失敗した。GitHub への接続を確かめる"
  elif [ "$LOCAL" = 1 ]; then
    mkdir -p "$(dirname "$PLUGIN_DIR")"
    drop_broken_link "$PLUGIN_DIR"
    if [ -e "$PLUGIN_DIR" ]; then
      say "  既にある: ${PLUGIN_DIR}（そのまま使う）"
    else
      ln -s "$SOURCE" "$PLUGIN_DIR" || die "リンクを作れなかった: $PLUGIN_DIR"
    fi
  else
    command -v git >/dev/null 2>&1 || die "git が見つからない。git を入れてから、もう一度実行する"
    mkdir -p "$(dirname "$PLUGIN_DIR")"
    drop_broken_link "$PLUGIN_DIR"
    if [ -d "$PLUGIN_DIR/.git" ]; then
      say "  入っているので、更新する（git pull）"
      git -C "$PLUGIN_DIR" pull --ff-only || say "  （更新できなかった。入っているものをそのまま使う）"
    elif [ -e "$PLUGIN_DIR" ]; then
      say "  既にある: ${PLUGIN_DIR}（git のフォルダではないので、そのまま使う）"
    else
      git clone "$URL" "$PLUGIN_DIR" || die "git clone が失敗した。GitHub への接続を確かめる"
    fi
  fi
  VERSION="$("$PY" -I -c 'import json,sys; print(json.load(open(sys.argv[1], encoding="utf-8-sig")).get("version", ""))' "$PLUGIN_DIR/.antigravity-plugin/plugin.json" 2>/dev/null || true)"
elif [ "$HOST" = "cursor" ]; then
  say "▶ Cursor にプラグインを入れる（ローカルのフォルダに置く）"
  PLUGIN_DIR="$HOME/.cursor/plugins/local/$PLUGIN"
  URL="https://github.com/$REPO"
  mkdir -p "$(dirname "$PLUGIN_DIR")"
  drop_broken_link "$PLUGIN_DIR"
  if [ "$LOCAL" = 1 ]; then
    SOURCE="$(local_source)"
    [ -f "$SOURCE/.cursor-plugin/plugin.json" ] || die "プラグインの定義が見つからない: $SOURCE/.cursor-plugin/plugin.json"
    if [ -e "$PLUGIN_DIR" ]; then
      say "  既にある: ${PLUGIN_DIR}（そのまま使う）"
    else
      ln -s "$SOURCE" "$PLUGIN_DIR" || die "リンクを作れなかった: $PLUGIN_DIR"
    fi
  elif [ -d "$PLUGIN_DIR/.git" ]; then
    say "  入っているので、更新する（git pull）"
    git -C "$PLUGIN_DIR" pull --ff-only || say "  （更新できなかった。入っているものをそのまま使う）"
  elif [ -e "$PLUGIN_DIR" ]; then
    say "  既にある: ${PLUGIN_DIR}（git のフォルダではないので、そのまま使う）"
  else
    git clone "$URL" "$PLUGIN_DIR" || die "git clone が失敗した。GitHub への接続を確かめる"
  fi
  VERSION="$("$PY" -I -c 'import json,sys; print(json.load(open(sys.argv[1], encoding="utf-8-sig")).get("version", ""))' "$PLUGIN_DIR/.cursor-plugin/plugin.json" 2>/dev/null || true)"
elif [ "$HOST" = "codex" ]; then
  say "▶ Codex にプラグインを入れる"
  SOURCE="$REPO"
  if [ "$LOCAL" = 1 ]; then
    SOURCE="$(local_source)"
    [ -f "$SOURCE/.claude-plugin/marketplace.json" ] || die "プラグインの定義が見つからない: $SOURCE/.claude-plugin/marketplace.json"
  fi
  codex plugin marketplace add "$SOURCE" || say "  （追加できなかった、または既に追加済み。続ける）"
  codex plugin add "$PLUGIN_ID" || die "プラグインを入れられなかった（codex plugin add）。GitHub への接続を確かめる"
  PLUGIN_DIR="$(ls -d "${CODEX_HOME:-$HOME/.codex}"/plugins/cache/"$PLUGIN"/"$PLUGIN"/*/ 2>/dev/null | { sort -V 2>/dev/null || sort; } | tail -n 1 || true)"   # 版は数で比べる（0.9.0 より 0.14.2 が新しい）
  PLUGIN_DIR="${PLUGIN_DIR%/}"
  VERSION="$(basename "${PLUGIN_DIR:-?}")"
else
# --- プラグインを入れる ---
SOURCE="$REPO"
if [ "$LOCAL" = 1 ]; then
  SCRIPT="${BASH_SOURCE[0]:-}"
  [ -n "$SCRIPT" ] && [ -f "$SCRIPT" ] || die "--local は、クローンした install.sh を直接実行したときだけ使える"
  SOURCE="$(cd "$(dirname "$SCRIPT")" && pwd)"
  [ -f "$SOURCE/.claude-plugin/marketplace.json" ] || die "プラグインの定義が見つからない: $SOURCE/.claude-plugin/marketplace.json"
fi

say "▶ マーケットプレイスを追加する（${SOURCE}）"
if ! claude plugin marketplace add "$SOURCE"; then
  say "  追加できなかったので、既にある定義を更新する"
  claude plugin marketplace update "$PLUGIN" || die "マーケットプレイスを追加も更新もできない。GitHub への接続を確かめる"
else
  # 既にあるときも最新にしておく（失敗しても続ける）
  claude plugin marketplace update "$PLUGIN" >/dev/null 2>&1 || true
fi

# 入っているかは claude plugin list --json で確かめる
installed_info() {
  claude plugin list --json 2>/dev/null | "$PY" -I -c '
import json, sys
try:
    data = json.load(sys.stdin)
except ValueError:
    sys.exit(0)
for entry in data if isinstance(data, list) else []:
    if isinstance(entry, dict) and entry.get("id") == sys.argv[1]:
        print(entry.get("version", ""), entry.get("readFromFolder") or entry.get("installPath", ""), sep="\t")
        break
' "$PLUGIN_ID" || true
}

if [ -n "$(installed_info)" ]; then
  say "▶ プラグインは入っているので、更新する"
  claude plugin update "$PLUGIN_ID" || say "  （更新は変更なし、または失敗。入っているものをそのまま使う）"
else
  say "▶ プラグインを入れる"
  claude plugin install "$PLUGIN_ID" || die "プラグインを入れられなかった"
fi

INFO="$(installed_info)"
[ -n "$INFO" ] || die "プラグインが入った記録が見つからない。claude plugin list で確かめる"
VERSION="${INFO%%$'\t'*}"
PLUGIN_DIR="${INFO#*$'\t'}"
if [ ! -f "$PLUGIN_DIR/scripts/setup.py" ]; then
  # 記録の場所に無いときは、既定の置き場所から最新を探す
  CONFIG_DIR="${CLAUDE_CONFIG_DIR:-$HOME/.claude}"
  PLUGIN_DIR="$(ls -d "$CONFIG_DIR"/plugins/cache/"$PLUGIN"/"$PLUGIN"/*/ 2>/dev/null | { sort -V 2>/dev/null || sort; } | tail -n 1 || true)"
  PLUGIN_DIR="${PLUGIN_DIR%/}"
fi
fi
[ -n "$PLUGIN_DIR" ] && [ -f "$PLUGIN_DIR/scripts/setup.py" ] || die "入れたプラグインの場所が見つからない（scripts/setup.py）"

# --- 初回設定 ---
say "▶ 初回設定（記憶フォルダの場所を決める）"
run_setup() {
  if [ -n "$TTY_IN" ]; then
    "$PY" -X utf8 "$PLUGIN_DIR/scripts/setup.py" ${SETUP_ARGS[@]+"${SETUP_ARGS[@]}"} </dev/tty
  else
    "$PY" -X utf8 "$PLUGIN_DIR/scripts/setup.py" ${SETUP_ARGS[@]+"${SETUP_ARGS[@]}"}
  fi
}
run_setup || die "初回設定が終わらなかった。もう一度: $PY -X utf8 \"$PLUGIN_DIR/scripts/setup.py\""

# （会話の始めの自動読み込みは、0.2.0 からプラグイン自身のフックが行う。--no-autoload は互換のために残してあり、何もしない）

# --- 点検 ---
if [ "$DOCTOR" = 1 ]; then
  say ""
  say "▶ 点検（doctor）"
  if [ ! -f "$PLUGIN_DIR/scripts/doctor.py" ]; then
    say "  （入っているプラグインの版に doctor が無い。claude plugin update $PLUGIN_ID のあと、再実行する）"
  else
    "$PY" -X utf8 "$PLUGIN_DIR/scripts/doctor.py" --host "$HOST" || say "  （✗ の項目は、→ の案内で直せる。直したら doctor をもう一度実行する）"
  fi
fi

# --- 結果 ---
VAULT_TEXT="$("$PY" -X utf8 -I -c '
import sys
sys.path.insert(0, sys.argv[1])
import work_config
try:
    print(work_config.vault_path())
except Exception:
    hint = work_config.vault_hint()
    print("コネクタ経由（%s）" % hint if work_config.vault_access() == "connector" else "未設定")
' "$PLUGIN_DIR/scripts" 2>/dev/null || echo "不明")"

say ""
say "────────────────────────────────"
case "$HOST" in
  antigravity) LABEL="Antigravity のプラグイン"; OPEN="Antigravity を開いて（アプリを開き直す）" ;;
  codex) LABEL="Codex のプラグイン"; OPEN="Codex を開いて（新しい会話を始める）" ;;
  cursor) LABEL="Cursor のプラグイン"; OPEN="Cursor を再起動して（または Developer: Reload Window を実行して、新しいチャットを始める）" ;;
  *) LABEL="Claude Code のプラグイン"; OPEN="Claude Code を開いて（端末で claude）" ;;
esac
say "入れたもの: One Memory v${VERSION}（${LABEL}）"
say "プラグインの場所: $PLUGIN_DIR"
say "記憶フォルダ: $VAULT_TEXT"
say "もう一度点検: $PY -X utf8 \"$PLUGIN_DIR/scripts/doctor.py\" --host $HOST"
say ""
say "次の一歩: ${OPEN}、こう話しかける。"
say "  「設定を始める」    自動読み込みや記憶整理の定期実行を案内する"
say "  「覚えて: 〜」      すぐ試したいとき。決まったことが記憶フォルダの decisions.md に入る"
say "（既に開いているものは、いったん閉じて開き直すと、プラグインが読み込まれる）"
