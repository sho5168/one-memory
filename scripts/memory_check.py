"""Claude Code のメモリの点検（読み取り専用・標準ライブラリだけ）。

数えるのは Python、判断は LLM。ここは事実と「候補」を出すだけで、何も書き換えない。

    python scripts/memory_check.py [--project NAME | --memory-dir DIR] [--json]
"""
import argparse
import difflib
import json
import re
import sys
import time
from datetime import date, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import claude_memory as cm  # noqa: E402

OVERSIZED_BYTES = 12 * 1024
OVERSIZED_LINES = 200
OLD_DAYS = 180
DUPLICATE_RATIO = 0.8
NEAR_DUPLICATE_RATIO = 0.6
MAX_TOKENS = 1500

_NEGATION = re.compile(
    r"\b(?:not|never|don't|dont|do not|no longer|avoid|stop|without)\b|しない|ない|やめ|禁止|不要|避け|使わ", re.I)
_DATE = re.compile(r'(?<!\d)(20\d{2})[-/.](0?[1-9]|1[0-2])[-/.](0?[1-9]|[12]\d|3[01])(?!\d)')
_WORD = re.compile(r'[a-z0-9_]+')
_CJK = re.compile(r'[぀-ヿ㐀-鿿豈-﫿가-힯]+')


def tokens(text):
    """英数字の語と、日本語などの2文字の並び。順序は保つ（決まった結果になる）。"""
    text = text.lower()
    out = _WORD.findall(text)
    for run in _CJK.findall(text):
        out.extend(run[i:i + 2] for i in range(max(len(run) - 1, 1)))
    return out[:MAX_TOKENS]


def similarity(a, b):
    """(Jaccard, difflib の比)。Jaccard が低ければ difflib は計算しない。"""
    sa, sb = set(a), set(b)
    if not sa or not sb:
        return 0.0, 0.0
    jac = len(sa & sb) / float(len(sa | sb))
    if jac < 0.3:
        return jac, 0.0
    return jac, difflib.SequenceMatcher(None, a, b, autojunk=False).ratio()


def _str(value):
    """frontmatter の値が入れ子（辞書）などでも、文字列だけを返す。"""
    return value if isinstance(value, str) else ''


def file_text(info):
    front = info['frontmatter'] or {}
    return ' '.join([_str(front.get('name')), _str(front.get('description')), info['body']])


def newest_date(text):
    found = []
    for y, m, d in _DATE.findall(text):
        try:
            found.append(date(int(y), int(m), int(d)))
        except ValueError:
            pass
    return max(found) if found else None


def dropped_lines(raw):
    """起動時に読まれない行数。行数の上限とバイト数の上限の、先に当たるほうで切れる（途中で切れた行も落ちる）。"""
    lines = raw.decode('utf-8', 'replace').splitlines(True)
    kept, used = 0, 0
    for line in lines[:cm.INDEX_MAX_LINES]:
        used += len(line.encode('utf-8'))
        if used > cm.INDEX_MAX_BYTES:
            break
        kept += 1
    return len(lines) - kept


def over_text(ix):
    """上限超過の言い方（行数・バイト数のどちらで落ちるかが分かるように）。"""
    text = '落ちる行 %d' % ix['dropped_lines']
    if ix.get('dropped_bytes'):
        text += '・%d バイト超過' % ix['dropped_bytes']
    return text


def is_inside(memory_dir, rel):
    """リンク先（相対パス）の実体がメモリフォルダの中か。絶対パスや .. で外へ出るものは False。"""
    try:
        (Path(memory_dir) / rel).resolve().relative_to(Path(memory_dir).resolve())
        return True
    except (ValueError, OSError):
        return False


def analyze(memory_dir, today=None, now=None, claude_md=None, host='claude'):
    memory_dir = Path(memory_dir)
    now = time.time() if now is None else now
    today = today or datetime.fromtimestamp(now).date()
    report = {'memory_dir': str(memory_dir), 'today': today.isoformat(), 'host': host}
    codex = host == 'codex'  # Codex のメモリは Codex が作る生成物。目次の上限・frontmatter の決まりは当てない

    index_path = memory_dir / cm.INDEX_NAME
    raw = index_path.read_bytes() if index_path.is_file() else b''
    text = raw.decode('utf-8', 'replace')
    lines = text.splitlines()
    entries = cm.parse_index(text)
    report['index'] = {
        'exists': index_path.is_file(), 'lines': len(lines), 'bytes': len(raw), 'entries': len(entries),
        'max_lines': cm.INDEX_MAX_LINES, 'max_bytes': cm.INDEX_MAX_BYTES,
        'over_limit': not codex and (len(lines) > cm.INDEX_MAX_LINES or len(raw) > cm.INDEX_MAX_BYTES),
        'dropped_lines': 0 if codex else dropped_lines(raw),
        'dropped_bytes': 0 if codex else max(len(raw) - cm.INDEX_MAX_BYTES, 0),
        'near_limit': not codex and (len(lines) > cm.INDEX_MAX_LINES * 0.8 or len(raw) > cm.INDEX_MAX_BYTES * 0.8),
    }

    files = cm.topic_files(memory_dir, host)
    linked = set()
    broken = []
    for e in entries:
        if cm.is_external(e['target']):
            continue
        rel = cm.normalize_target(e['target'])
        if not is_inside(memory_dir, rel):
            broken.append({'line': e['line'], 'title': e['title'], 'target': e['target'], 'outside': True})
            continue
        linked.add(rel)
        if rel not in files and not (memory_dir / rel).is_file():
            broken.append({'line': e['line'], 'title': e['title'], 'target': e['target']})
    report['broken_links'] = broken
    report['orphans'] = [] if codex else sorted(set(files) - linked)  # Codex の目次は、リンクで並べる形とは限らない

    missing = []
    for rel, info in ({} if codex else files).items():
        front = info['frontmatter']
        if front is None:
            missing.append({'file': rel, 'problem': 'no_frontmatter'})
            continue
        lacks = [k for k in ('name', 'description', 'type') if not _str(front.get(k))]
        if lacks:
            missing.append({'file': rel, 'problem': 'missing_fields', 'fields': lacks})
        typ = _str(front.get('type'))
        if typ and typ not in cm.VALID_TYPES:
            missing.append({'file': rel, 'problem': 'invalid_type', 'type': typ})
    report['frontmatter_issues'] = missing

    report['oversized'] = [
        {'file': rel, 'bytes': i['size'], 'lines': i['lines']} for rel, i in files.items()
        if i['size'] > OVERSIZED_BYTES or i['lines'] > OVERSIZED_LINES]

    old = []
    for rel, info in files.items():
        newest = newest_date(info['body'])
        if newest is not None and (today - newest).days > OLD_DAYS:
            old.append({'file': rel, 'newest_date': newest.isoformat(), 'age_days': (today - newest).days})
    report['old_dated'] = sorted(old, key=lambda x: -x['age_days'])

    toks = {rel: tokens(file_text(i)) for rel, i in files.items()}
    dups, contra = [], []
    names = sorted(files)
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            jac, ratio = similarity(toks[a], toks[b])
            # 否定の有無だけが違う（ほぼ同じ文で片方だけ否定）なら、重複ではなく矛盾の候補にする
            if jac >= 0.3 and bool(_NEGATION.search(file_text(files[a]))) != bool(_NEGATION.search(file_text(files[b]))):
                contra.append({'files': [a, b], 'overlap': round(jac, 3)})
            elif ratio >= NEAR_DUPLICATE_RATIO:
                dups.append({'files': [a, b], 'similarity': round(ratio, 3),
                             'kind': 'duplicate' if ratio >= DUPLICATE_RATIO else 'near_duplicate'})
    report['duplicates'] = sorted(dups, key=lambda x: -x['similarity'])
    report['contradiction_candidates'] = sorted(contra, key=lambda x: -x['overlap'])[:20]
    contra = report['contradiction_candidates']

    recent = cm.recently_modified(cm.all_files(memory_dir), now=now)  # Codex は裏で書くので、整理の対象外のファイルも含めて見る
    report['recently_modified'] = sorted(Path(p).relative_to(memory_dir).as_posix() for p in recent)
    report['active'] = bool(recent)

    if claude_md is not None:
        p = Path(claude_md)
        n = len(p.read_text(encoding='utf-8', errors='replace').splitlines()) if p.is_file() else 0
        report['claude_md'] = {'path': str(p), 'exists': p.is_file(), 'lines': n, 'over_recommended': n > 200}

    report['counts'] = {
        'topic_files': len(files),
        'issues': (int(report['index']['over_limit']) + len(broken) + len(report['orphans']) + len(missing)
                   + len(report['oversized']) + len(old) + len(dups) + len(contra)),
    }
    return report


def render_text(r):
    ix = r['index']
    codex = r.get('host') == 'codex'
    out = ['メモリの点検: %s' % r['memory_dir']]
    if codex:
        out.append('- Codex のメモリ（Codex が作る生成物。手で直しても、次の整理で上書きされうる。読むだけが基本で、適用は承認が毎回要る）')
        out.append('- 目次 MEMORY.md: %d 行 / %d バイト' % (ix['lines'], ix['bytes']))
    else:
        out.append('- 目次 MEMORY.md: %d 行 / %d バイト / %d 項目（上限 %d 行・%dKB。超えた分は起動時に読まれない）%s' % (
            ix['lines'], ix['bytes'], ix['entries'], ix['max_lines'], ix['max_bytes'] // 1024,
            ' → 超過（%s）' % over_text(ix) if ix['over_limit']
            else (' → 上限に近い' if ix['near_limit'] else '')))
    out.append('- トピックファイル: %d 件' % r['counts']['topic_files'])
    if not ix['exists']:
        out.append('- 目次 MEMORY.md が無い')
    for b in r['broken_links']:
        out.append('- 目次のリンク切れ（%d 行目）: %s%s' % (b['line'], b['target'], '（メモリフォルダの外）' if b.get('outside') else ''))
    for o in r['orphans']:
        out.append('- 目次に無いファイル: %s' % o)
    for d in r['duplicates']:
        out.append('- %s: %s と %s（類似度 %.2f）' % (
            '重複' if d['kind'] == 'duplicate' else '重複に近い', d['files'][0], d['files'][1], d['similarity']))
    for c in r['contradiction_candidates']:
        out.append('- 矛盾の候補（要確認）: %s と %s' % tuple(c['files']))
    for m in r['frontmatter_issues']:
        extra = ' %s' % ','.join(m['fields']) if 'fields' in m else (' %s' % m['type'] if 'type' in m else '')
        out.append('- frontmatter %s: %s%s' % ({'no_frontmatter': 'が無い', 'missing_fields': 'の項目不足',
                                               'invalid_type': 'の type が不正'}[m['problem']], m['file'], extra))
    for o in r['oversized']:
        out.append('- 大きすぎる: %s（%d バイト・%d 行）' % (o['file'], o['bytes'], o['lines']))
    for o in r['old_dated']:
        out.append('- 古い日付だけのファイル: %s（最新の日付 %s・%d 日前）' % (o['file'], o['newest_date'], o['age_days']))
    if 'claude_md' in r and r['claude_md']['over_recommended']:
        out.append('- CLAUDE.md が長い: %d 行（推奨は 200 行未満）' % r['claude_md']['lines'])
    if r['active']:
        out.append('- 注意: 直近 %d 分以内に更新されたファイルがある（セッション中の可能性。書き換えは待つ）: %s' % (
            cm.RECENT_MINUTES, ', '.join(r['recently_modified'])))
    out.append('→ 気になる点: %d 件' % r['counts']['issues'] if r['counts']['issues'] else '→ 問題は見つからなかった')
    return '\n'.join(out)


def main(argv=None):
    ap = argparse.ArgumentParser(description='Claude Code・Codex のメモリの点検（読み取り専用）')
    ap.add_argument('--project', help='プロジェクト名（projects/ の下のフォルダ名。Codex は codex か codex-v2）')
    ap.add_argument('--memory-dir', help='メモリフォルダを直接指定')
    ap.add_argument('--json', action='store_true')
    args = ap.parse_args(argv)
    if args.memory_dir:
        problem = cm.memory_dir_problem(Path(args.memory_dir))
        if problem:
            print(problem, file=sys.stderr)
            return 2
        found = cm.project_for_dir(args.memory_dir)
        targets = [dict(found, memory_dir=Path(args.memory_dir))]
    elif args.project:
        p = cm.resolve_project(args.project)
        if not p:
            print('プロジェクトが見つからない: %s' % args.project, file=sys.stderr)
            return 2
        targets = [p]
    else:
        targets = cm.projects()
    reports = []
    for t in targets:
        host = cm.host_of(t)
        r = analyze(t['memory_dir'], claude_md=cm.user_claude_md() if host == 'claude' else None, host=host)
        r['project'] = t['name']
        reports.append(r)
    if args.json:
        print(json.dumps(reports, ensure_ascii=False, indent=2))
    elif not reports:
        print('Claude Code・Codex のメモリが見つからない（%s ・ %s）' % (cm.config_dir(), cm.codex_home()))
    else:
        print('\n\n'.join('[%s]\n%s' % (r['project'], render_text(r)) for r in reports))
    return 0


if __name__ == '__main__':
    sys.exit(main())
