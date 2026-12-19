"""フックから呼ばれる入口（標準ライブラリだけ）。どの失敗でも黙って終わり、会話を止めない（終了コードは常に 0）。

    memory_hook.py session-start   セッション開始: 読み取り専用の点検をして、必要なときだけ短い案内を文脈に足す
    memory_hook.py session-end     セッション終了: 終了時刻を状態ファイルに記録するだけ

- 入力は標準入力の JSON（cwd・session_id・transcript_path など）。壊れていれば何もしない
- フックは判断も書き換えもしない。実際の整理は dream スキル → memory_apply.py（控えつき）が行う
- メモリの中身は文脈へ出さない（件数と種類だけ）
- 状態: <設定フォルダ>/memory-dreaming/state.json（temp へ書いて os.replace）
- 止める: <設定フォルダ>/memory-dreaming/settings.json に {"hooks": false}
- 二重実行の防止: 単体版と同梱版（one-memory など）が両方入っていても、同じ (session_id, イベント) では
  先に来た1つだけが動く（<設定フォルダ>/memory-dreaming/claims/ に印を置く）。印が作れないときは、そのまま動く
"""
import json
import os
import re
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # PYTHONSAFEPATH=1 でも同じフォルダの部品を読めるように
import claude_memory as cm  # noqa: E402
import memory_check as mc  # noqa: E402

THROTTLE_HOURS = 20
MAX_TOPIC_FILES = 150          # これを超えるメモリは重い点検をせず、目次の上限だけ見る
MAX_TOTAL_BYTES = 3 * 1024 * 1024
MAX_CONTEXT_CHARS = 600
CLAIM_WINDOW_SECONDS = 120     # この秒数より古い印は、二重実行ではなく別の起動（resume など）とみなす
CLAIM_MAX_AGE_SECONDS = 2 * 24 * 3600  # これより古い印は掃除する
CLAIM_SWEEP_THRESHOLD = 50     # 印の数がこれを超えたときだけ掃除する
CLAIM_SWEEP_LIMIT = 500        # 掃除で見る最大件数


def state_path():
    return cm.config_dir() / 'memory-dreaming' / 'state.json'


def pending_path(name):
    return cm.config_dir() / 'memory-dreaming' / 'pending' / ('%s.json' % name)


def read_state():
    data = cm.read_settings(state_path())
    if not isinstance(data.get('projects'), dict):
        data['projects'] = {}
    return data


def write_state(state):
    path = state_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix='state.', suffix='.tmp', dir=str(path.parent))
    try:
        with os.fdopen(fd, 'w', encoding='utf-8', newline='\n') as f:
            json.dump(state, f, ensure_ascii=False, indent=2)
            f.write('\n')
        os.replace(tmp, str(path))
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def update_project_state(name, **fields):
    state = read_state()
    entry = state['projects'].get(name)
    if not isinstance(entry, dict):
        entry = {}
    entry.update(fields)
    state['projects'][name] = entry
    write_state(state)


def hooks_enabled():
    return cm.read_settings(cm.dream_settings_path()).get('hooks') is not False


def safe_session_id(value):
    """session_id をファイル名に使える形にする（英数字・_・- だけ、最大100字）。使えなければ None。"""
    if not isinstance(value, str):
        return None
    cleaned = re.sub(r'[^A-Za-z0-9_-]', '', value)[:100]
    return cleaned or None


def sweep_claims(claims_dir, now):
    """古い印を消す（件数が多いときだけ・見る数に上限・失敗は無視）。"""
    try:
        names = os.listdir(str(claims_dir))
        if len(names) <= CLAIM_SWEEP_THRESHOLD:
            return
        for name in names[:CLAIM_SWEEP_LIMIT]:
            path = claims_dir / name
            try:
                if now - path.stat().st_mtime > CLAIM_MAX_AGE_SECONDS:
                    path.unlink()
            except OSError:
                pass
    except OSError:
        pass


def claim(event, kind, now=None):
    """この (session_id, イベント) をまだ誰も処理していなければ True（印を置く）。
    すでに印があれば False。session_id が無いときや、印の操作に失敗したときは True（止めない）。"""
    sid = safe_session_id(event.get('session_id'))
    if sid is None:
        return True
    now = time.time() if now is None else now
    try:
        claims_dir = cm.config_dir() / 'memory-dreaming' / 'claims'
        claims_dir.mkdir(parents=True, exist_ok=True)
        path = claims_dir / ('%s.%s' % (sid, kind))
        try:
            fd = os.open(str(path), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        except FileExistsError:
            try:
                age = now - path.stat().st_mtime
            except OSError:
                return True
            if 0 <= age < CLAIM_WINDOW_SECONDS:
                return False  # 同じ起動の二重実行
            os.utime(str(path), None)  # 古い印: 同じ session_id の別の起動（resume など）。印を更新して動く
            return True
        os.close(fd)
        sweep_claims(claims_dir, now)
        return True
    except OSError:
        return True


def read_event():
    if sys.stdin is None or sys.stdin.isatty():
        return None
    try:
        data = json.loads(sys.stdin.read())
    except (ValueError, OSError):
        return None
    return data if isinstance(data, dict) else None


def project_name_for_cwd(cwd):
    """Claude Code と同じ対応: 英数字以外を - に置き換えたものがフォルダ名。"""
    return re.sub(r'[^a-zA-Z0-9]', '-', cwd)


def locate(event):
    """({'name', 'memory_dir'}) か None。autoMemoryDirectory があればそれ、無ければ transcript_path の親、無ければ cwd から。"""
    override = cm.auto_memory_override()
    if override is not None:
        return {'name': 'custom', 'memory_dir': override} if override.is_dir() else None
    projects_root = cm.config_dir() / 'projects'
    candidates = []
    tp = event.get('transcript_path')
    if isinstance(tp, str) and tp:
        candidates.append(Path(tp).parent)
    cwd = event.get('cwd')
    if isinstance(cwd, str) and cwd:
        candidates.append(projects_root / project_name_for_cwd(cwd))
    for proj in candidates:
        if proj.name in ('', '.', '..'):
            continue
        try:
            same_root = proj.resolve().parent == projects_root.resolve()
        except OSError:
            continue
        if same_root and (proj / 'memory').is_dir():
            return {'name': proj.name, 'memory_dir': proj / 'memory'}
    return None


def quick_scan(memory_dir, host='claude'):
    """(目次の行数, バイト数, トピック数, 合計バイト数)。重い点検をしてよいかの判断用。"""
    index = Path(memory_dir) / cm.INDEX_NAME
    try:
        raw = index.read_bytes()
    except OSError:
        raw = b''
    count, total = 0, len(raw)
    top = str(memory_dir)
    for dirpath, dirnames, filenames in os.walk(top):
        at_top = dirpath == top
        if at_top:  # archive/ と MEMORY.md は、直下のものだけ除く（claude_memory.topic_files と同じ）
            dirnames[:] = [d for d in dirnames if d != cm.ARCHIVE_DIR and not cm.is_protected(host, d)]   # Codex の整理しないフォルダは数えない
        for fn in filenames:
            rel = os.path.relpath(os.path.join(dirpath, fn), top).replace(os.sep, '/')
            if fn.endswith('.md') and not (at_top and fn == cm.INDEX_NAME) and not cm.is_protected(host, rel):
                count += 1
                try:
                    total += os.path.getsize(os.path.join(dirpath, fn))
                except OSError:
                    pass
        if count > MAX_TOPIC_FILES or total > MAX_TOTAL_BYTES:
            break
    return len(raw.decode('utf-8', 'replace').splitlines()), len(raw), count, total


def is_hard(lines, nbytes):
    """目次が上限を超えている（いま内容が落ちている）。"""
    return lines > cm.INDEX_MAX_LINES or nbytes > cm.INDEX_MAX_BYTES


HOST_LABELS = {'claude': 'Claude Code', 'codex': 'Codex'}


def locate_for(event, host):
    """hook を呼んだ入口（host）自身のメモリ。claude-code は locate()、codex は ~/.codex/memories（あれば）。
    Cursor は組み込みのメモリを廃止、Antigravity の Knowledge は形が違う（あとの版）ので、いまは対象なし（None）。"""
    if host == 'codex':
        found = cm.codex_projects()
        return dict(found[0]) if found else None
    if host in (None, 'claude-code'):
        return locate(event)
    return None


def findings(report):
    """案内に値する問題の [(重さ, 文)] と、実際に案内するかどうか。"""
    ix = report['index']
    items = []
    if report.get('host') == 'codex':  # Codex のメモリは生成物。目次の上限・frontmatter・孤立は見ない。重複と大きすぎるものだけ
        dups = [d for d in report['duplicates'] if d['kind'] == 'duplicate']
        if dups:
            items.append((3, '重複ファイル %d 組' % len(dups)))
        if report['oversized']:
            items.append((6, '大きすぎるファイル %d 件' % len(report['oversized'])))
        return sorted(items), bool(items)
    if ix['over_limit']:
        items.append((0, '目次 MEMORY.md が上限超過（起動時に%s）' % mc.over_text(ix)))
    elif ix['near_limit']:
        items.append((1, '目次 MEMORY.md が上限に近い（%d 行・%d バイト）' % (ix['lines'], ix['bytes'])))
    dups = [d for d in report['duplicates'] if d['kind'] == 'duplicate']
    if report['broken_links']:
        items.append((2, '目次のリンク切れ %d 件' % len(report['broken_links'])))
    if dups:
        items.append((3, '重複ファイル %d 組' % len(dups)))
    minor = len(report['orphans']) + len(report['frontmatter_issues']) + len(report['oversized'])
    if report['orphans']:
        items.append((4, '目次に無いファイル %d 件' % len(report['orphans'])))
    if report['frontmatter_issues']:
        items.append((5, 'frontmatter の不足 %d 件' % len(report['frontmatter_issues'])))
    if report['oversized']:
        items.append((6, '大きすぎるファイル %d 件' % len(report['oversized'])))
    notify = (ix['over_limit'] or ix['near_limit'] or bool(report['broken_links']) or bool(dups) or minor >= 3)
    return sorted(items), notify


def build_context(items, mode, pending, host='claude'):
    label = HOST_LABELS.get(host, host)
    total = len(items)
    top = '、'.join(text for _, text in items[:3])
    parts = []
    if pending:
        # 承認待ちの計画は、mode が auto でも必ず承認を取る（自動適用の指示は出さない）
        if total:
            parts.append('[memory-dreaming] %s のメモリに気になる点が %d 種類ある（%s）。' % (label, total, top))
        else:
            parts.append('[memory-dreaming]')
        parts.append('定期実行が作った承認待ちの計画がある（%s）。dream スキルで差分を見せ、承認を取る。承認なしでは適用しない。' % pending)
        return ' '.join(parts)[:MAX_CONTEXT_CHARS]
    parts.append('[memory-dreaming] %s のメモリに気になる点が %d 種類ある（%s）。' % (label, total, top))
    if host == 'codex':
        parts.append('Codex のメモリは Codex が作る生成物で、直しても上書きされうる。読むだけが基本。利用者の依頼を妨げず、区切りのよいところで一言'
                     '「Codex のメモリを点検しましょうか」と尋ねる。承諾されたら dream スキルで点検から始め、適用は承認の印を付けて、毎回承認を取る'
                     '（設定が auto でも）。断られたら、その会話では触れない。')
    elif mode == 'auto':
        parts.append('設定は auto。いまの依頼が一段落したら、dream スキルの手順で点検し、安全な変更だけを適用する'
                     '（統合・目次の短縮・リンク切れの修正・frontmatter の補完。矛盾の解決はしない。控えと archive は使う。承認なしで適用する分、戻せる形を残すため）。'
                     '終わったら3行で報告する。')
    else:
        parts.append('利用者の依頼を妨げず、区切りのよいところで一言だけ「メモリを整理しましょうか」と尋ねる。'
                     '承諾されたら dream スキル（提案モード）で点検から始める。断られたら、その会話では触れない。')
    text = ' '.join(parts)
    return text[:MAX_CONTEXT_CHARS]


def emit(context):
    sys.stdout.write(json.dumps({'hookSpecificOutput': {'hookEventName': 'SessionStart',
                                                         'additionalContext': context}}, ensure_ascii=False))
    sys.stdout.write('\n')


def session_start(event, now=None, host='claude-code'):
    if not hooks_enabled():
        return
    found = locate_for(event, host)
    if found is None:
        return
    if not claim(event, 'session-start' if host in (None, 'claude-code') else 'session-start-' + host):
        return
    now = time.time() if now is None else now
    name, memory_dir = found['name'], found['memory_dir']
    host_kind = cm.host_of(found)
    lines, nbytes, count, total = quick_scan(memory_dir, host_kind)
    hard = host_kind != 'codex' and is_hard(lines, nbytes)   # Codex のメモリに目次の行数・バイトの上限は無い
    entry = read_state()['projects'].get(name)
    last = entry.get('last_check') if isinstance(entry, dict) else None
    recent_check = isinstance(last, (int, float)) and 0 <= now - last < THROTTLE_HOURS * 3600
    pend = pending_path(name)
    pending = pend.name if pend.is_file() else None
    if recent_check and not hard and not pending:
        return
    items, notify, evaluated = [], False, False
    if count > MAX_TOPIC_FILES or total > MAX_TOTAL_BYTES:
        # 大きすぎるメモリは、重い点検を避けて目次の上限だけ見る
        evaluated = True
        if hard:
            items = [(0, '目次 MEMORY.md が上限超過（%d 行・%d バイト）' % (lines, nbytes))]
            notify = True
    elif not recent_check or hard:
        report = mc.analyze(memory_dir, now=now, host=cm.host_of(found))
        items, notify = findings(report)
        evaluated = True
    if evaluated:
        try:
            update_project_state(name, last_check=now)
        except OSError:
            pass
    if notify or pending:
        emit(build_context(items, cm.dream_mode(), pending, cm.host_of(found)))


def session_end(event, now=None):
    if not hooks_enabled():
        return
    if not claim(event, 'session-end'):
        return
    found = locate(event)
    if found is None:
        return
    update_project_state(found['name'], last_session_end=time.time() if now is None else now)


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    try:
        event = read_event()
        if event is None or not argv:
            return 0
        if argv[0] == 'session-start':
            session_start(event)
        elif argv[0] == 'session-end':
            session_end(event)
    except BaseException:  # フックは会話を止めない
        pass
    return 0


if __name__ == '__main__':
    sys.exit(main())
