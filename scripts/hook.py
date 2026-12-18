"""フックの入口（1イベントにつき1つのコマンド）。標準ライブラリだけ。どの失敗でも会話を止めない（常に終了コード0）。

    python -X utf8 scripts/hook.py <イベント> --host <入口> [--format claude|antigravity|cursor] < フックの入力(JSON)
    python -X utf8 scripts/hook.py session-start --host <入口> --print   （手での読み込み。素の文で出す。副作用なし）

イベント（フックの設定のイベント名との対応）:
- session-start: SessionStart / sessionStart。部品は conductor（指揮の短い文。claude-code・codex だけ。rules/AGENTS.md から。手での読み込みには付けない）→ memory_boot（記憶の要点＋書く規則＋出力形式の規則）→ upkeep（更新のあとも既定の形に保つ。
  安全な自動の直しを静かに行い、版が変わったときだけ定期実行の見直しを1行で頼む。docs/upkeep.md）→ memory_hook の session-start
  （Claude Code 自身のメモリの点検。入口が claude-code のときだけ。起動の種類が startup・resume のときだけ）。
  あわせて recall_index が、記憶の索引（端末ごとの SQLite）が無い・古いときだけ、memory_compile.py を背景で起動する（待たない・何も出さない）
- prompt: UserPromptSubmit。部品は memory_recall（依頼ごとの先回りの記憶）
- session-end: SessionEnd。部品は memory_hook の session-end（時刻の記録だけ。入口が claude-code のときだけ。何も出さない）
- それ以外の名前（stop・interrupt など）: 部品は外側のプラグインのものだけ。何も出さない（副作用だけ）

部品は上の順に1回ずつ動く。1つ失敗しても、ほかの部品は動く（例外は飲み込む）。外側のプラグインは、memory_extension.hook_components(event, host)
で部品を足せる（契約は docs/extension.md）。部品が返した文は、空行1つ（\\n\\n）で区切って1つの文脈にまとめ、入口が期待する形で1回だけ出す:
- claude-code・codex: {"hookSpecificOutput": {"hookEventName": ..., "additionalContext": 文脈}}（文が無ければ何も出さない）
- antigravity（session-start）: {"injectSteps": [{"systemMessage": {"systemMessage": 文脈}}]}（記憶フォルダの内容はデータの区切りで囲む。失敗は {}）
- cursor（session-start）: {"additional_context": 文脈}（失敗は {}）

memory_boot.py・memory_recall.py・memory_hook.py は、これまでどおり単独でも動く（古い登録・boot_launcher.py・手での実行のため）。
memory_hook の二重起動の防止（claims）は、このスクリプトが同じ関数を呼ぶのでそのまま効く（単体の memory-dreaming と同梱版が並んでも、先に来た1つだけが動く）。
"""
import argparse
import contextlib
import io
import json
import os
import sys
import time

import memory_hooks

EVENTS = ('session-start', 'prompt', 'session-end')
HOOK_EVENT_NAMES = {'session-start': 'SessionStart', 'prompt': 'UserPromptSubmit', 'session-end': 'SessionEnd'}
SEPARATOR = '\n\n'
DREAM_HOST = 'claude-code'                     # セッション終了の時刻の記録をするのは、この入口だけ
DREAM_START_HOSTS = ('claude-code', 'codex')   # 自分自身のメモリを点検する入口（Cursor は組み込みのメモリが無く、Antigravity の Knowledge は形が違うので、あとの版）
CONDUCTOR_HOSTS = ('claude-code', 'codex')    # 指揮の短い文をフックで渡す入口（Antigravity・Cursor は rules/ のファイルを自分で読むので、二重にしない）
DREAM_SOURCES = ('startup', 'resume')          # SessionStart の起動の種類。clear・compact では点検しない（これまでの matcher と同じ）
# 部品を動かし始めてよい時間（秒）。超えたら、残りの部品は動かさない（フックの上限を超えないように）
BUDGETS = {'session-start': 8.0, 'prompt': 4.0, 'session-end': 4.0}


class Context(object):
    """部品に渡す情報。event・host・fmt（出力の形）・payload（フックの入力。dict か None）・valid（この入力が、このイベントの入力として正しいか）。"""

    def __init__(self, event, host, fmt, payload):
        self.event = event
        self.host = host
        self.fmt = fmt
        self.payload = payload
        self.valid = fmt != 'claude' or event not in HOOK_EVENT_NAMES or _is_event(payload, host, event)

    @property
    def source(self):
        """SessionStart の起動の種類（startup・resume・clear・compact）。無ければ None。"""
        value = self.payload.get('source') if isinstance(self.payload, dict) else None
        return value if isinstance(value, str) else None


def _is_event(payload, host, event):
    import memory_boot
    if event == 'prompt':
        return isinstance(payload, dict)
    return memory_boot.is_hook_event(payload, host, HOOK_EVENT_NAMES.get(event, event))


class Component(object):
    def __init__(self, name, run, where='last'):
        self.name = name
        self.run = run
        self.where = where


# ---- 内蔵の部品（run は文字列か None を返す） ---------------------------------------

def run_conductor(ctx):
    """指揮の短い文（rules/AGENTS.md から。conductor.hook_text）。Claude Code・Codex はプラグインの CLAUDE.md・AGENTS.md を読まないので、ここで渡す。手での読み込み（--print）には付けない。"""
    if not ctx.valid or ctx.fmt == 'print':
        return None
    import conductor
    return conductor.hook_text() or None


def run_boot(ctx):
    """記憶の要点＋書く規則＋出力形式の規則（memory_boot）。claude 系の出力は、SessionStart の入力のときだけ。"""
    import memory_boot
    if not ctx.valid:
        return None
    if ctx.fmt == 'print':   # 手での読み込み（--print）。副作用なし（boot.md の書き出し・写しなどをしない）
        return memory_boot.memory_context(host=ctx.host, side_effects=False)
    return memory_boot.combined(host=ctx.host, wrap=ctx.fmt == 'antigravity')


def run_upkeep(ctx):
    """更新のあとの形の維持（upkeep）。安全な自動の直しを静かに行い、版が変わっていれば定期実行の見直しを頼む1行を返す。"""
    if not ctx.valid or ctx.fmt == 'print':   # 手での読み込み（--print）は副作用なし
        return None
    import upkeep
    return upkeep.session_start_text(host=ctx.host, source=ctx.source)


def run_index(ctx):
    """依頼ごとの先回りの記憶の索引（端末ごとの SQLite。recall_index）が無い・古いとき、memory_compile.py を背景で起動する。待たない・何も返さない・失敗しても何も起きない。"""
    if not ctx.valid or ctx.fmt == 'print' or ctx.source not in (None, 'startup', 'resume'):
        return None
    import memory_boot
    import recall_index
    state, vault = memory_boot.setup_state()
    if state == 'ready' and vault is not None:
        recall_index.ensure_built_in_background(vault)
    return None


def run_dream_start(ctx):
    """入口（Claude Code・Codex）自身のメモリの点検（memory_hook の session-start。claims で二重起動を防ぐ）。気になる点があるときだけ文を返す。"""
    if not isinstance(ctx.payload, dict) or ctx.source not in (None,) + DREAM_SOURCES:
        return None
    import memory_hook
    buffer = io.StringIO()
    with contextlib.redirect_stdout(buffer):
        memory_hook.session_start(ctx.payload, host=ctx.host)
    text = buffer.getvalue().strip()
    if not text:
        return None
    return json.loads(text)['hookSpecificOutput']['additionalContext']


def run_dream_end(ctx):
    """セッション終了の時刻の記録（memory_hook の session-end）。何も返さない。"""
    if not isinstance(ctx.payload, dict):
        return None
    import memory_hook
    with contextlib.redirect_stdout(io.StringIO()):
        memory_hook.session_end(ctx.payload)
    return None


def run_recall(ctx):
    """依頼ごとの先回りの記憶（memory_recall）。"""
    import memory_recall
    return memory_recall.recall_text(ctx.payload) or None


def builtin_components(event, host):
    if event == 'session-start':
        found = [Component('memory_boot', run_boot), Component('upkeep', run_upkeep), Component('recall_index', run_index)]
        if host in CONDUCTOR_HOSTS:
            found.insert(0, Component('conductor', run_conductor))
        if host in DREAM_START_HOSTS:
            found.append(Component('memory_hook:session-start', run_dream_start))
        return found
    if event == 'prompt':
        return [Component('memory_recall', run_recall)]
    if event == 'session-end' and host == DREAM_HOST:
        return [Component('memory_hook:session-end', run_dream_end)]
    return []


def extension_components(event, host):
    """外側のプラグインの部品（memory_extension.hook_components(event, host)）。関数か {'name', 'run', 'where'}（where は first か last）のリスト。"""
    found = []
    given = memory_hooks.call('hook_components', event, host)
    for item in given if isinstance(given, (list, tuple)) else ():
        if callable(item):
            found.append(Component(getattr(item, '__name__', 'extension'), item))
        elif isinstance(item, dict) and callable(item.get('run')):
            where = 'first' if item.get('where') == 'first' else 'last'
            found.append(Component(str(item.get('name') or getattr(item['run'], '__name__', 'extension')), item['run'], where))
    return found


def components(event, host):
    """このイベント・入口で動かす部品を、動かす順に並べたもの。"""
    extra = extension_components(event, host)
    return ([c for c in extra if c.where == 'first'] + builtin_components(event, host) + [c for c in extra if c.where != 'first'])


def registered(event, host):
    """動かす部品の名前（順に）。試験と診断のため。"""
    return [c.name for c in components(event, host)]


# ---- 実行と出力 -----------------------------------------------------------------

def collect(event, host, fmt, payload, budget=None):
    """部品を順に動かし、返された文を集める。部品ごとに隔離する（失敗しても次へ）。"""
    ctx = Context(event, host, fmt, payload)
    started = time.time()
    limit = BUDGETS.get(event, 4.0) if budget is None else budget
    texts = []
    for position, component in enumerate(components(event, host)):
        if position and time.time() - started > limit:
            break
        try:
            text = component.run(ctx)
        except BaseException as error:   # 部品の失敗で会話を止めない（SystemExit も含む。Ctrl-C だけは通す）
            if isinstance(error, KeyboardInterrupt):
                raise
            continue
        if isinstance(text, str) and text.strip():
            texts.append(text)
    return texts


def render(event, fmt, texts):
    """集めた文を、入口が期待する出力（文字列。出さないときは None）にする。"""
    if event not in HOOK_EVENT_NAMES or event == 'session-end':
        return None
    text = SEPARATOR.join(texts)
    if fmt == 'print':   # --print: 素の文（session-start だけ）
        return text if event == 'session-start' and texts else None
    if event == 'session-start' and fmt == 'antigravity':
        return json.dumps({'injectSteps': [{'systemMessage': {'systemMessage': text}}]} if texts else {}, ensure_ascii=False)
    if event == 'session-start' and fmt == 'cursor':
        return json.dumps({'additional_context': text} if texts else {}, ensure_ascii=False)
    if not texts:
        return None
    return json.dumps({'hookSpecificOutput': {'hookEventName': HOOK_EVENT_NAMES[event], 'additionalContext': text}}, ensure_ascii=False)


def format_for(host, fmt=None):
    if fmt in ('claude', 'antigravity', 'cursor'):
        return fmt
    return host if host in ('antigravity', 'cursor') else 'claude'


def parse_args(argv):
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument('event', nargs='?')
    parser.add_argument('--host')
    parser.add_argument('--format', dest='fmt')
    parser.add_argument('--print', dest='show', action='store_true')
    try:
        args, _ = parser.parse_known_args(argv)
    except SystemExit:
        args = argparse.Namespace(event=argv[0] if argv else None, host=None, fmt=None, show=False)
    return args


def resolve_host(host):
    import work_config
    if host in work_config.HOSTS:
        return host
    try:
        return work_config.host()
    except Exception:
        return 'claude-code'


def read_payload():
    if sys.stdin is None or sys.stdin.isatty():
        return None
    try:
        data = json.load(sys.stdin)
    except Exception:
        return None
    return data if isinstance(data, dict) else None


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    fmt = event = None
    try:
        args = parse_args(argv)
        event = args.event
        if not event:
            return 0
        host = resolve_host(args.host)
        fmt = 'print' if args.show else format_for(host, args.fmt)
        payload = None if args.show else read_payload()
        output = render(event, fmt, collect(event, host, fmt, payload))
        if output:
            sys.stdout.write(output + '\n')
            sys.stdout.flush()
    except BaseException:
        if fmt in ('antigravity', 'cursor') and event == 'session-start':
            try:
                sys.stdout.write('{}\n')
            except Exception:
                pass
    return 0


if __name__ == '__main__':
    code = main()
    try:
        sys.stdout.flush()
    except Exception:
        pass
    os._exit(code)
