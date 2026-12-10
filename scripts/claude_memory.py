"""Claude Code 自身の組み込みメモリ（auto memory）の場所と中身を読む（標準ライブラリだけ・読み取り専用）。

- 設定フォルダ: 環境変数 CLAUDE_CONFIG_DIR、無ければ ~/.claude
- メモリの場所: <設定フォルダ>/projects/<project>/memory/。settings.json の autoMemoryDirectory があればそれ
- 目次: MEMORY.md（1行1件、トピックファイルへのリンク）。トピックファイルは Markdown（先頭に YAML の frontmatter があってもよい）
- Codex（host: codex）: <CODEX_HOME か ~/.codex>/memories（無ければ memories_v2）。Codex が作る「生成された状態」で、
  再生成で上書きされうる。frontmatter・目次の上限は Claude Code のものを当てない。rollout_summaries/・skills/・
  raw_memories.md・memory_summary.md は Codex の材料・出力なので、整理の対象にしない（読むだけ）
"""
import argparse
import json
import os
import re
import sys
import time
from pathlib import Path

INDEX_NAME = 'MEMORY.md'
ARCHIVE_DIR = 'archive'
INDEX_MAX_LINES = 200
INDEX_MAX_BYTES = 25 * 1024
VALID_TYPES = ('user', 'feedback', 'project', 'reference')
RECENT_MINUTES = 10

_ENTRY = re.compile(r'^\s*[-*+]\s*\[([^\]]*)\]\(([^)\s]+)\)\s*(.*)$')


def config_dir():
    env = os.environ.get('CLAUDE_CONFIG_DIR')
    if env:
        return Path(os.path.expanduser(env))
    return Path(os.path.expanduser('~')) / '.claude'


def read_settings(path):
    try:
        data = json.loads(Path(path).read_text(encoding='utf-8'))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def auto_memory_override():
    """settings.json の autoMemoryDirectory（無ければ None）。"""
    value = read_settings(config_dir() / 'settings.json').get('autoMemoryDirectory')
    if isinstance(value, str) and value.strip():
        return Path(os.path.expanduser(value.strip()))
    return None


def codex_home():
    env = os.environ.get('CODEX_HOME')
    if env:
        return Path(os.path.expanduser(env))
    return Path(os.path.expanduser('~')) / '.codex'


# Codex の記憶フォルダの名前（CLI は memories/ があればそれを使い続け、無ければ memories_v2/）→ 点検・控えでの名前
CODEX_DIRS = (('memories', 'codex'), ('memories_v2', 'codex-v2'))
# Codex が自分で作り直す・材料にするもの。整理の対象にしない（フォルダ直下の名前）
CODEX_PROTECTED_DIRS = ('rollout_summaries', 'skills')
CODEX_PROTECTED_FILES = ('raw_memories.md', 'memory_summary.md')


def codex_enabled():
    """~/.claude/memory-dreaming/settings.json の {"codex": false} で、Codex のメモリを対象から外せる。"""
    return read_settings(dream_settings_path()).get('codex') is not False


def codex_projects():
    root = codex_home()
    found = []
    if codex_enabled():
        for dirname, name in CODEX_DIRS:
            d = root / dirname
            if d.is_dir():
                found.append({'name': name, 'memory_dir': d, 'host': 'codex'})
    return found


def host_of(project):
    return (project or {}).get('host', 'claude')


def user_claude_md():
    return config_dir() / 'CLAUDE.md'


def dream_settings_path():
    return config_dir() / 'memory-dreaming' / 'settings.json'


def dream_mode():
    """'propose'（既定。承認してから適用）か 'auto'（利用者が自分で選んだときだけ）。"""
    mode = read_settings(dream_settings_path()).get('mode')
    return 'auto' if mode == 'auto' else 'propose'


def claude_projects():
    """Claude Code のプロジェクト [{'name', 'memory_dir'}]。autoMemoryDirectory があれば、それ1つだけ。"""
    override = auto_memory_override()
    if override is not None:
        return [{'name': 'custom', 'memory_dir': override}] if override.is_dir() else []
    root = config_dir() / 'projects'
    found = []
    if root.is_dir():
        for p in sorted(root.iterdir()):
            memory = p / 'memory'
            if memory.is_dir():
                found.append({'name': p.name, 'memory_dir': memory})
    return found


def projects():
    """整理できるメモリフォルダ [{'name', 'memory_dir'(, 'host': 'codex')}]。Claude Code のあとに、あれば Codex の分が続く。"""
    return claude_projects() + codex_projects()


def project_for_dir(path):
    """memory_dir（実体で突き合わせる）に対応する projects() の項目。無ければ None。"""
    try:
        target = Path(path).resolve()
    except (OSError, RuntimeError):
        return None
    for p in projects():
        cand = Path(p['memory_dir'])
        if cand.is_symlink():
            continue
        try:
            if cand.resolve() == target:
                return p
        except (OSError, RuntimeError):
            continue
    return None


def is_protected(host, rel):
    """host のメモリフォルダの中の rel（/ 区切りの相対パス）が、整理の対象にしないものか。"""
    if host != 'codex':
        return False
    parts = [x.casefold() for x in rel.split('/')]
    return parts[0] in CODEX_PROTECTED_DIRS or (len(parts) == 1 and parts[0] in CODEX_PROTECTED_FILES)


def memory_dir_problem(path):
    """path が Claude Code のメモリフォルダ（projects() が返すもの）でなければ、理由の短い文。よければ None。

    シンボリックリンクのフォルダは、指定されたものも、projects() 側のものも認めない。実体（resolve）で突き合わせる。
    """
    path = Path(path)
    if path.is_symlink():
        return 'メモリフォルダがシンボリックリンク: %s' % path
    try:
        target = path.resolve()
    except (OSError, RuntimeError):
        return 'メモリフォルダを解決できない: %s' % path
    if project_for_dir(target) is not None:
        return None
    return 'Claude Code か Codex のメモリフォルダではない（projects/<名前>/memory・autoMemoryDirectory・Codex の memories/ だけ）: %s' % path


def resolve_project(name):
    for p in projects():
        if p['name'] == name:
            return p
    return None


def _unquote(v):
    """引用符で囲まれた値は中身を返す。囲まれていなければ、空白のあとの「 #」以降（コメント）を除く。片側だけの引用符は触らない。"""
    v = v.strip()
    if len(v) >= 2 and v[0] == v[-1] and v[0] in '\'"':
        return v[1:-1]
    if v[:1] in ('\'', '"'):
        return v
    return re.sub(r'\s+#.*$', '', v).strip()


def parse_frontmatter(text):
    """(frontmatter の辞書 or None, 本文)。「key: value」と、値が空のキーの下の1段のインデント付き入れ子を読む。

    入れ子（例: metadata: の下の type:）は辞書として残し、name / description / type は
    トップレベルに無ければ metadata の中のものを同じ名前で補う。リスト・コメントは読み飛ばす。
    """
    text = text.lstrip('\ufeff')
    m = re.match(r'---[ \t]*\r?\n(.*?)\r?\n---[ \t]*(?:\r?\n|$)', text, re.S)
    if not m:
        return None, text
    data = {}
    parent = None  # 値が空のキー。直後のインデント行がその入れ子になる
    nested_indent = None  # 入れ子の最初の行のインデント。これより深い行は読み飛ばす
    for line in m.group(1).splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith('#') or stripped.startswith('- ') or stripped == '-':
            continue
        k, sep, v = stripped.partition(':')
        k = k.strip()
        if not sep or not k:
            continue
        if line.startswith((' ', '\t')):
            if parent is not None:
                indent = len(line) - len(line.lstrip(' \t'))
                if nested_indent is None:
                    nested_indent = indent
                if indent == nested_indent:
                    if not isinstance(data.get(parent), dict):
                        data[parent] = {}
                    data[parent][k] = _unquote(v)
            continue
        v = _unquote(v)
        data[k] = v
        parent = k if not v else None
        nested_indent = None
    meta = data.get('metadata')
    if isinstance(meta, dict):
        for key in ('name', 'description', 'type'):
            if not data.get(key) and isinstance(meta.get(key), str) and meta[key]:
                data[key] = meta[key]
    return data, text[m.end():]


def parse_index(text):
    """MEMORY.md の項目: [{'line', 'title', 'target', 'note'}]（line は1始まり）。"""
    entries = []
    for i, line in enumerate(text.splitlines(), 1):
        m = _ENTRY.match(line)
        if m:
            entries.append({'line': i, 'title': m.group(1), 'target': m.group(2), 'note': m.group(3)})
    return entries


def is_external(target):
    # 1文字の「X:」は Windows のドライブ（URL のスキームではない）
    return bool(re.match(r'^[a-zA-Z][a-zA-Z0-9+.-]+:', target)) or target.startswith('#')


def normalize_target(target):
    """目次のリンク先を、メモリフォルダからの相対パス（/ 区切り）にする。"""
    target = target.split('#', 1)[0].strip().replace('\\', '/')
    while target.startswith('./'):
        target = target[2:]
    return target


def topic_files(memory_dir, host='claude'):
    """MEMORY.md と archive/ を除く *.md（host が codex なら、整理の対象にしないものも除く）。{相対パス: 情報}。"""
    memory_dir = Path(memory_dir)
    files = {}
    for path in sorted(memory_dir.rglob('*.md')):
        rel = path.relative_to(memory_dir).as_posix()
        if rel == INDEX_NAME or rel.split('/')[0] == ARCHIVE_DIR or is_protected(host, rel):
            continue
        try:
            raw = path.read_bytes()
            text = raw.decode('utf-8', 'replace')
            st = path.stat()
        except OSError:
            continue
        front, body = parse_frontmatter(text)
        files[rel] = {'path': rel, 'size': len(raw), 'lines': len(text.splitlines()),
                      'mtime': st.st_mtime, 'frontmatter': front, 'body': body}
    return files


def recently_modified(paths, minutes=RECENT_MINUTES, now=None):
    now = time.time() if now is None else now
    out = []
    for p in paths:
        try:
            if 0 <= now - Path(p).stat().st_mtime < minutes * 60:  # 未来の時刻は新しいとみなさない
                out.append(str(p))
        except OSError:
            pass
    return out


def all_files(memory_dir):
    return [p for p in Path(memory_dir).rglob('*') if p.is_file()]


def main(argv=None):
    ap = argparse.ArgumentParser(description='Claude Code と Codex のメモリの場所を表示する（名前<TAB>フォルダ<TAB>host）')
    ap.add_argument('what', nargs='?', default='list', choices=['list', 'mode'])
    args = ap.parse_args(argv)
    if args.what == 'mode':
        print(dream_mode())
        return 0
    for p in projects():
        print('%s\t%s\t%s' % (p['name'], p['memory_dir'], host_of(p)))
    return 0


if __name__ == '__main__':
    sys.exit(main())
