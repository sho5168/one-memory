"""承認された計画（plan JSON）をメモリフォルダへ適用する（標準ライブラリだけ）。

既定は dry-run（unified diff を出すだけ。何も書かない）。`--apply` のときだけ、控えを取ってから書く。
ファイルは消さない（archive_file は <メモリ>/archive/YYYY-MM-DD/ へ移す）。

plan の形:
{
  "memory_dir": "...",                # 省略時は --memory-dir
  "project": "...",                   # 省略してよい。書くなら memory_dir に対応するプロジェクト名と同じであること（控えの名前は memory_dir から決まる）
  "base_hashes": {"MEMORY.md": "<sha256>", "new.md": null},   # 計画を作ったときの状態。触るファイルは全部必要。無いファイルは null
  "ops": [
    {"op": "write_file", "path": "a.md", "content": "全文"},          # target: "user_claude_md" で利用者の CLAUDE.md
    {"op": "update_index", "content": "MEMORY.md の全文"},
    {"op": "archive_file", "path": "old.md", "reason": "古い"}
  ]
}
base_hashes は `memory_apply.py snapshot` で取る。利用者の CLAUDE.md（target: "user_claude_md"）も触るなら、
`--with-claude-md` を付ける（キー "CLAUDE.md (user)" に sha256。無ければ null）。

    python scripts/memory_apply.py snapshot --memory-dir DIR [--with-claude-md]
    python scripts/memory_apply.py plan.json            # dry-run（差分の末尾に「# approval: <印>」を出す）
    python scripts/memory_apply.py plan.json --apply --approval <印>

承認の印: dry-run が出す印（差分の全文の sha256 の先頭16桁）を `--approval` に付けたときだけ適用する。
利用者が見た差分と、これから書く差分が同じだと確かめるため。印が無い・違うときは拒否する。
例外は、利用者が ~/.claude/memory-dreaming/settings.json に {"mode": "auto"} を書いたとき（印なしで適用できる）。ただし auto でも、Codex のメモリ（host: codex）は印が毎回要る。
"""
import argparse
import contextlib
import difflib
import hashlib
import hmac
import json
import os
import re
import shutil
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import claude_memory as cm  # noqa: E402
import memory_backup  # noqa: E402

CLAUDE_MD_KEY = 'CLAUDE.md (user)'
LOCK_STALE_SECONDS = 600
CONTROL_CHARS = re.compile('[\x00-\x1f\x7f]')
APPROVAL_LENGTH = 16


class PlanError(Exception):
    pass


def sha256_file(path):
    path = Path(path)
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None


def snapshot(memory_dir, with_claude_md=False):
    """{相対パス: sha256}（archive/ も含む。MEMORY.md も）。with_claude_md なら利用者の CLAUDE.md も（無ければ null）。"""
    memory_dir = Path(memory_dir)
    out = {p.relative_to(memory_dir).as_posix(): sha256_file(p) for p in sorted(cm.all_files(memory_dir))}
    if with_claude_md:
        out[CLAUDE_MD_KEY] = sha256_file(cm.user_claude_md())
    return out


def check_inside(memory_dir, path):
    """path（メモリフォルダの下）に、シンボリックリンクが無く、実体もメモリフォルダの中にあること。"""
    memory_dir = Path(memory_dir)
    path = Path(path)
    try:
        rel = path.relative_to(memory_dir)
    except ValueError:
        raise PlanError('メモリフォルダの外: %s' % path)
    cur = memory_dir
    for part in rel.parts:
        cur = cur / part
        if cur.is_symlink():
            raise PlanError('シンボリックリンクは扱わない: %s' % rel.as_posix())
    try:
        path.resolve().relative_to(memory_dir.resolve())
    except ValueError:
        raise PlanError('メモリフォルダの外を指している: %s' % rel.as_posix())


def safe_relative(memory_dir, rel, host='claude'):
    if not isinstance(rel, str) or not rel or '\\' in rel or rel.startswith('/') or ':' in rel:
        raise PlanError('不正なパス: %r' % (rel,))
    if CONTROL_CHARS.search(rel):
        raise PlanError('制御文字は使えない: %r' % (rel,))
    parts = rel.split('/')
    if any(p in ('', '.', '..') for p in parts):
        raise PlanError('不正なパス: %r' % (rel,))
    if any(p.endswith('.') or p.endswith(' ') for p in parts):
        raise PlanError('名前の末尾に「.」や空白は使えない: %r' % (rel,))
    if parts[0].strip(' .').casefold() == cm.ARCHIVE_DIR:
        raise PlanError('archive/ へは直接書けない: %s' % rel)
    if not rel.endswith('.md'):
        raise PlanError('Markdown（.md）だけ扱う: %s' % rel)
    if cm.is_protected(host, '/'.join(p.strip(' .') for p in parts)):
        raise PlanError('Codex が作り直す・材料にするファイルは触らない（rollout_summaries/・skills/・raw_memories.md・memory_summary.md）: %s' % rel)
    if rel.casefold() == cm.INDEX_NAME.casefold():
        raise PlanError('MEMORY.md は update_index で書く（write_file / archive_file では触れない）')
    path = Path(memory_dir).joinpath(*parts)
    check_inside(memory_dir, path)
    return path


def read_text_or_empty(path, label=None):
    """UTF-8 として読めなければ PlanError（置き換え読みはしない）。"""
    path = Path(path)
    if not path.is_file():
        return ''
    try:
        return path.read_bytes().decode('utf-8')
    except UnicodeDecodeError:
        raise PlanError('UTF-8 として読めないので触らない: %s' % (label or path.name))


def build_changes(plan, memory_dir, today, host='claude'):
    """計画を検証して、[{'kind','key','path','old','new', ...}] にする。何も書かない。"""
    memory_dir = Path(memory_dir)
    changes, seen, dests = [], set(), set()
    ops = plan.get('ops')
    if not isinstance(ops, list) or not ops:
        raise PlanError('ops が空')
    for op in ops:
        kind = op.get('op') if isinstance(op, dict) else None
        if kind in ('write_file', 'update_index'):
            if not isinstance(op.get('content'), str):
                raise PlanError('content（全文）が必要: %s' % kind)
            if kind == 'update_index':
                key, path = cm.INDEX_NAME, memory_dir / cm.INDEX_NAME
            elif op.get('target') == 'user_claude_md':
                if host != 'claude':
                    raise PlanError('利用者の CLAUDE.md は、Claude Code のメモリの整理でだけ触る')
                key, path = CLAUDE_MD_KEY, cm.user_claude_md()
                if path.is_symlink():
                    raise PlanError('シンボリックリンクは扱わない: CLAUDE.md')
            else:
                key, path = op.get('path'), safe_relative(memory_dir, op.get('path'), host)
            if str(key).casefold() in seen:
                raise PlanError('同じファイルを2回触っている: %s' % key)
            seen.add(str(key).casefold())
            if kind == 'update_index':
                check_inside(memory_dir, path)
            changes.append({'kind': kind, 'key': key, 'path': path,
                            'old': read_text_or_empty(path, key), 'new': op['content'], 'existed': path.is_file()})
        elif kind == 'archive_file':
            rel = op.get('path')
            if isinstance(rel, str) and rel.casefold() == cm.INDEX_NAME.casefold():
                raise PlanError('MEMORY.md は移せない')
            path = safe_relative(memory_dir, rel, host)
            if not path.is_file():
                raise PlanError('移すファイルが無い: %s' % rel)
            if rel.casefold() in seen:
                raise PlanError('同じファイルを2回触っている: %s' % rel)
            seen.add(rel.casefold())
            reason = str(op.get('reason') or '').replace('\n', ' ').replace('-->', '')
            dest = memory_dir / cm.ARCHIVE_DIR / today / rel
            n = 1
            check_inside(memory_dir, dest.parent)
            while dest.exists() or str(dest).casefold() in dests:
                n += 1
                dest = dest.with_name('%s-%d%s' % (path.stem, n, path.suffix))
            dests.add(str(dest).casefold())
            old = read_text_or_empty(path, rel)
            mark = '<!-- archived by memory-dreaming on %s%s -->\n' % (today, ': ' + reason if reason else '')
            changes.append({'kind': kind, 'key': rel, 'path': path, 'dest': dest,
                            'old': old, 'new': mark + old, 'existed': True})
        else:
            raise PlanError('知らない op: %r' % (kind,))
    return changes


def render_diff(changes, memory_dir, project=None, host='claude'):
    memory_dir = Path(memory_dir)
    out = ['# memory_dir: %s' % memory_dir.resolve()]
    if project is not None:
        out.append('# backup project: %s' % project)
    if host != 'claude':
        out.append('# host: %s（%s）' % (host, 'Codex が作る生成物。手で直しても、Codex の次の整理で上書きされうる。適用は毎回承認が要る'))
    for c in changes:
        if c['kind'] == 'archive_file':
            out.append('# archive: %s -> %s' % (c['key'], Path(c['dest']).relative_to(memory_dir).as_posix()))
            continue
        label = c['key']
        diff = list(difflib.unified_diff(
            c['old'].splitlines(True), c['new'].splitlines(True),
            fromfile='a/' + label if c['existed'] else '/dev/null', tofile='b/' + label, n=2))
        out.append(''.join(diff) if diff else '# no change: %s\n' % label)
    return '\n'.join(out)


def approval_token(text):
    """dry-run の本文（承認の行を除く）の sha256 の先頭16桁。"""
    return hashlib.sha256(text.encode('utf-8')).hexdigest()[:APPROVAL_LENGTH]


def check_hashes(plan, changes, memory_dir):
    """計画を作ったあとに、触るファイルが変わっていないか。違うものの一覧を返す。"""
    base = plan.get('base_hashes')
    if not isinstance(base, dict):
        raise PlanError('base_hashes が必要（memory_apply.py snapshot で取る）')
    changed = []
    for c in changes:
        key = c['key']
        if key not in base:
            raise PlanError('base_hashes に無い: %s' % key)
        if base[key] != sha256_file(c['path']):
            changed.append(key)
    return changed


def apply_changes(changes, today=None):
    for c in changes:
        path = Path(c['path'])
        if c['kind'] == 'archive_file':
            dest = Path(c['dest'])
            dest.parent.mkdir(parents=True, exist_ok=True)
            write_atomic(dest, c['new'])
            path.unlink()
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            write_atomic(path, c['new'])


def write_atomic(path, text):
    """同じフォルダの一時ファイル（名前は毎回別）へ書いて置き換える。失敗したら一時ファイルを消す。"""
    path = Path(path)
    fd, tmp = tempfile.mkstemp(prefix=path.name + '.', suffix='.dream-tmp', dir=str(path.parent))
    try:
        with os.fdopen(fd, 'wb') as f:
            f.write(text.replace('\r\n', '\n').encode('utf-8'))
        if path.is_file():
            shutil.copymode(str(path), tmp)
        elif os.name != 'nt':
            os.chmod(tmp, 0o600)
        os.replace(tmp, str(path))
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


@contextlib.contextmanager
def apply_lock(lock_path, now=None, stale=LOCK_STALE_SECONDS):
    """ロックファイル（O_EXCL で作る）。すでにあれば PlanError。古い（stale 秒より前の）ものは取り除いて取り直す。"""
    lock_path = Path(lock_path)
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    now = time.time() if now is None else now
    flags = os.O_CREAT | os.O_EXCL | os.O_WRONLY
    for attempt in (0, 1):
        try:
            fd = os.open(str(lock_path), flags, 0o600)
            break
        except FileExistsError:
            try:
                age = now - lock_path.stat().st_mtime
            except OSError:
                age = 0
            if attempt == 0 and age > stale:
                try:
                    lock_path.unlink()
                except OSError:
                    pass
                continue
            raise PlanError('別の適用が進行中（ロック: %s）。終わってからやり直す' % lock_path)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8', newline='\n') as f:
            f.write('%d\n' % os.getpid())
        yield
    finally:
        try:
            lock_path.unlink()
        except OSError:
            pass


def run(plan, memory_dir=None, apply=False, idle_minutes=cm.RECENT_MINUTES, now=None, keep=memory_backup.DEFAULT_KEEP,
        approval=None):
    """{'status': 'dry-run'|'applied'|'refused', 'diff', 'reason', 'backup', 'approval'}。

    apply のときは approval（dry-run が出した印）が要る。mode が auto のときだけ省ける。
    """
    now = time.time() if now is None else now
    if not isinstance(plan, dict):
        raise PlanError('計画（JSON のオブジェクト）が必要')
    raw = memory_dir or plan.get('memory_dir')
    if isinstance(raw, Path):
        raw = str(raw)
    if not isinstance(raw, str) or not raw.strip():
        raise PlanError('メモリフォルダが見つからない')
    memory_dir = Path(raw)
    if not memory_dir.is_dir():
        raise PlanError('メモリフォルダが見つからない')
    problem = cm.memory_dir_problem(memory_dir)
    if problem:
        raise PlanError(problem)
    found = cm.project_for_dir(memory_dir)
    project = found['name'] if found else None
    host = cm.host_of(found)
    if project is None:
        raise PlanError('メモリフォルダに対応するプロジェクトが見つからない: %s' % memory_dir)
    claimed = plan.get('project')
    if claimed not in (None, '') and claimed != project:
        raise PlanError('計画の project（%r）が、メモリフォルダのプロジェクト（%s）と違う。控えの名前は memory_dir から決まるので、直すか消す' % (claimed, project))
    try:
        memory_backup.validate_project(project)
    except memory_backup.ProjectNameError as e:
        raise PlanError(str(e))
    today = datetime.fromtimestamp(now).strftime('%Y-%m-%d')
    changes = build_changes(plan, memory_dir, today, host)
    body = render_diff(changes, memory_dir, project, host)
    token = approval_token(body)
    result = {'status': 'dry-run', 'diff': body + '\n# approval: %s\n' % token, 'reason': None, 'backup': None,
              'approval': token}
    if not apply:
        return result
    # auto は Claude Code のメモリだけ。Codex の分は、印つきの承認が毎回要る
    if cm.dream_mode() != 'auto' or host != 'claude' or approval:
        if not isinstance(approval, str) or not approval.strip():
            result.update(status='refused', reason='承認の印が無い。dry-run の「# approval: <印>」を利用者に見せて承認を得てから、--approval <印> を付けて適用する')
            return result
        if not hmac.compare_digest(approval.strip().encode('utf-8'), token.encode('utf-8')):
            result.update(status='refused', reason='承認の印が、いまの差分と合わない（利用者が見た差分と違う。dry-run をやり直して、見せ直す）')
            return result
    lock_path = cm.config_dir() / 'memory-dreaming' / 'apply.lock'
    with apply_lock(lock_path):
        changed = check_hashes(plan, changes, memory_dir)
        if changed:
            result.update(status='refused', reason='計画のあとにファイルが変わった（計画を作り直す）: ' + ', '.join(changed))
            return result
        busy = cm.recently_modified(cm.all_files(memory_dir), minutes=idle_minutes, now=now)
        busy += cm.recently_modified([c['path'] for c in changes if c['key'] == CLAUDE_MD_KEY], minutes=idle_minutes, now=now)
        if busy:
            result.update(status='refused', reason='直近 %d 分以内に更新されたファイルがある（セッション中の可能性）: %s' % (
                idle_minutes, ', '.join(sorted(Path(b).name for b in busy))))
            return result
        extra = [c['path'] for c in changes if c['key'] == CLAUDE_MD_KEY]
        result['backup'] = str(memory_backup.backup(memory_dir, project, extra, keep=keep, now=now))
        apply_changes(changes, today)
        result['status'] = 'applied'
    return result


def main(argv=None):
    ap = argparse.ArgumentParser(description='承認された計画を適用する（既定は dry-run）')
    ap.add_argument('plan', help='plan.json のパス、または snapshot')
    ap.add_argument('--memory-dir')
    ap.add_argument('--apply', action='store_true', help='控えを取ってから書く')
    ap.add_argument('--approval', help='dry-run が出した「# approval: <印>」（auto モード以外の --apply で必須）')
    ap.add_argument('--with-claude-md', action='store_true', help='snapshot に利用者の CLAUDE.md も入れる')
    ap.add_argument('--idle-minutes', type=int, default=cm.RECENT_MINUTES)
    args = ap.parse_args(argv)
    if args.plan == 'snapshot':
        if not args.memory_dir:
            print('--memory-dir が必要', file=sys.stderr)
            return 2
        print(json.dumps(snapshot(args.memory_dir, args.with_claude_md), ensure_ascii=False, indent=2))
        return 0
    try:
        plan = json.loads(Path(args.plan).read_text(encoding='utf-8'))
        result = run(plan, args.memory_dir, args.apply, args.idle_minutes, approval=args.approval)
    except (OSError, ValueError, PlanError) as e:
        print('計画を読めない・不正: %s' % e, file=sys.stderr)
        return 2
    print(result['diff'])
    if result['status'] == 'refused':
        print('適用しなかった: %s' % result['reason'], file=sys.stderr)
        return 2
    if result['status'] == 'applied':
        print('適用した。控え: %s' % result['backup'])
    else:
        print('dry-run（何も書いていない）。適用は --apply --approval <上の印>')
    return 0


if __name__ == '__main__':
    sys.exit(main())
