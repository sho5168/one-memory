"""実行環境（host）ごとの違いを閉じ込める層。

host は work_config.host()（環境変数 WORK_AGENT_HOST／設定の "host"。claude-code / antigravity / codex / cursor）。
入口ごとの違いをこの層に閉じ込める。呼び出し側（diary_backfill.py・doctor.py）は入口の違いを意識しない。

- 会話の記録の読み取り: その日に始まった応答回（activity_turns。作業フォルダ cwd も付く）。読めるのは claude-code と codex。他の入口は HostError（理由つき）
- このプラグインの入っていそうな場所（plugin_dirs）: doctor や案内が使う

会話ログ: ~/.claude/projects/<プロジェクト>/*.jsonl と、~/.codex の sessions/・archived_sessions/（JSON Lines）を読む。環境変数 CLAUDE_CONFIG_DIR・CODEX_HOME があればそこを使う。
  形式は公開仕様ではなく推測を含む。読めない形（時刻や種別が1件も読み取れない等）に当たったときは、
  理由つきの HostError で止まる。一部の行だけ読めないときは読み飛ばし、notes に件数を返す。
"""
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import time

import plugin_identity
import work_config

INTERRUPT_PREFIX = '[Request interrupted by user'
IN_PROGRESS_SECONDS = 300


class HostError(ValueError):
    """この環境の会話ログ・導入先を読み取れないとき（理由つき）。"""


# ---- 名前・指標 ------------------------------------------------------------------

def name():
    return work_config.host()


def home(host=None):
    """host の設定フォルダ（CLAUDE_CONFIG_DIR か ~/.claude）。"""
    return Path(os.environ.get('CLAUDE_CONFIG_DIR') or Path.home() / '.claude')


def _check(host):
    host = host or name()
    if host not in work_config.HOSTS:
        raise HostError('知らない入口です: %s（%s のどれか）' % (host, ' / '.join(work_config.HOSTS)))
    return host


def version_key(path):
    """版のフォルダ名（0.14.2 など）を数の並びにして比べる。文字の並びでは 0.9.0 が 0.14.2 より新しくなってしまう。数でない名前は古い扱い。"""
    name = Path(path).name
    numbers = tuple(int(n) for n in re.findall(r'\d+', name)[:4]) if re.match(r'^v?\d', name) else ()
    return (numbers, name)


def plugin_dirs(host=None, include_nested=False):
    """このプラグインが入っていそうな場所の候補（存在するものだけ。新しい版が後ろ）。
    既定は、今の名前と旧名だけ（入っているかの点検用。外側のプラグインの中の one-memory を、外側が入っているとは数えない）。
    include_nested=True は、入れ子の内側の名前（plugin_identity.KNOWN）も候補にする。"""
    host = _check(host)
    names = plugin_identity.install_names(own_first=True) if include_nested else plugin_identity.own_names(own_first=True)
    if host == 'antigravity':
        found = [Path.home() / '.gemini' / 'config' / 'plugins' / n for n in names]
    elif host == 'cursor':
        found = [Path.home() / '.cursor' / 'plugins' / 'local' / n for n in names]
    else:
        if host == 'codex':
            base = Path(os.environ.get('CODEX_HOME') or Path.home() / '.codex')
        else:
            base = home(host)
        found = []
        for n in (plugin_identity.install_names() if include_nested else plugin_identity.own_names()):  # 旧名を先に、新名を後ろ（新しい版が後ろ）
            found += sorted((base / 'plugins' / 'cache' / n / n).glob('*'), key=version_key)
    return [p for p in found if p.is_dir()]


# ---- 会話の記録（Claude Code） ---------------------------------------------------

def _timestamp(value):
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.timestamp()


def _message_text(entry):
    message = entry.get('message')
    content = message.get('content') if isinstance(message, dict) else None
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return '\n'.join(block['text'] for block in content
                         if isinstance(block, dict) and block.get('type') == 'text' and isinstance(block.get('text'), str))
    return ''


def _is_prompt(entry):
    """利用者が打った依頼か（ツールの結果・メタ情報・要約・割り込みの印・子エージェントの発言は除く）。"""
    if entry.get('type') != 'user' or entry.get('isSidechain') or entry.get('isMeta') or entry.get('isCompactSummary'):
        return False
    text = _message_text(entry).strip()
    return bool(text) and not text.startswith(INTERRUPT_PREFIX) and not text.startswith('<local-command')


def _claude_files(base, since):
    root = Path(base) / 'projects'
    if not root.is_dir():
        raise HostError('Claude Code の会話ログの場所が見つかりません: %s（CLAUDE_CONFIG_DIR を確認してください）' % root)
    files = []
    for path in root.glob('*/*.jsonl'):
        try:
            if path.stat().st_mtime >= since:
                files.append(path)
        except OSError:
            continue
    return sorted(files)


def _claude_parse(path):
    """1つの会話ログから応答回の一覧を作る。戻り値は (turns, 読めなかった行数, 時刻と種別を読めた行数)。"""
    entries, bad = [], 0
    with path.open(encoding='utf-8', errors='replace') as stream:
        for line in stream:
            line = line.strip()
            if not line:
                continue
            try:
                value = json.loads(line)
            except ValueError:
                bad += 1
                continue
            if isinstance(value, dict):
                entries.append(value)
            else:
                bad += 1
    try:
        modified = path.stat().st_mtime
    except OSError:
        modified = 0
    turns, current, valid, title = [], None, 0, ''
    for entry in entries:
        stamp = _timestamp(entry.get('timestamp'))
        if stamp is None or not isinstance(entry.get('type'), str):
            continue
        valid += 1
        if _is_prompt(entry):
            text = _message_text(entry).strip()
            title = title or text[:160]
            current = dict(thread_id=str(entry.get('sessionId') or path.stem), turn_id=str(entry.get('uuid') or ''),
                           started_at=stamp, end=stamp, cwd=entry.get('cwd'), user_text=text, assistant_text='',
                           interrupted=False, answered=False)
            turns.append(current)
            continue
        if current is None:
            continue
        if entry['type'] in ('user', 'assistant', 'system'):
            current['end'] = max(current['end'], stamp)
        if entry['type'] == 'user' and _message_text(entry).strip().startswith(INTERRUPT_PREFIX):
            current['interrupted'] = True
        if entry['type'] == 'assistant' and not entry.get('isSidechain'):
            text = _message_text(entry).strip()
            if text:
                current['assistant_text'] = text
                current['answered'] = True
    fallback = next((e.get('cwd') for e in entries if isinstance(e.get('cwd'), str)), None)
    for turn in turns:
        turn['title'] = title
        turn['cwd'] = turn['cwd'] or fallback
    if turns and time.time() - modified < IN_PROGRESS_SECONDS and not turns[-1]['answered'] and not turns[-1]['interrupted']:
        turns[-1]['status'] = 'inprogress'
    for turn in turns:
        turn.setdefault('status', 'interrupted' if turn['interrupted'] else 'completed' if turn['answered'] else 'failed')
    return turns, bad, valid


def _activity(found, source, since, until):
    turns = []
    for turn in found:
        pending = turn['status'] == 'inprogress'
        if turn['started_at'] >= until or (not pending and turn['end'] < since):
            continue
        turns.append(dict(thread_id=turn['thread_id'], turn_id=turn['turn_id'], started_at=turn['started_at'],
                          completed_at=None if pending else turn['end'],
                          duration_ms=None if pending else int(round((turn['end'] - turn['started_at']) * 1000)),
                          status=turn['status'], source=source, title=turn['title'], cwd=turn.get('cwd'),
                          user_text=turn['user_text'][:500], user_text_full=turn['user_text'], assistant_text=turn['assistant_text'][:500]))
    turns.sort(key=lambda t: (t['started_at'], t['turn_id']))
    return turns


# ---- 会話の記録（Codex） ---------------------------------------------------------

IDE_REQUEST = '## My request for Codex:'   # IDE の拡張が依頼の前に足す文脈の、区切りの行


def codex_home():
    return Path(os.environ.get('CODEX_HOME') or Path.home() / '.codex')


def _codex_parse(path):
    """Codex の会話ログ1つから応答回の一覧を作る。戻り値は (turns, 読めなかった行数, 種別を読めた行数)。
    形式は公開仕様ではなく推測を含む。利用者の依頼は event_msg の user_message、返事は agent_message。子エージェントの会話は数えない。"""
    turns, current, bad, valid, title = [], None, 0, 0, ''
    thread_id, cwd = path.stem, None
    try:
        modified = path.stat().st_mtime
    except OSError:
        modified = 0
    with path.open(encoding='utf-8', errors='replace') as stream:
        for line in stream:
            line = line.strip()
            if not line:
                continue
            try:
                entry = json.loads(line)
            except ValueError:
                bad += 1
                continue
            payload = entry.get('payload') if isinstance(entry, dict) else None
            if not isinstance(payload, dict):
                continue
            kind = payload.get('type') if entry.get('type') in ('event_msg', 'response_item') else entry.get('type')
            if entry.get('type') == 'session_meta':
                valid += 1
                if isinstance(payload.get('source'), dict) and 'subagent' in payload['source']:
                    return [], bad, valid
                thread_id = str(payload.get('id') or thread_id)
                cwd = payload.get('cwd') or cwd
                continue
            if entry.get('type') == 'turn_context':
                cwd = payload.get('cwd') or cwd
                continue
            stamp = _timestamp(entry.get('timestamp'))
            if stamp is None or not isinstance(kind, str):
                continue
            valid += 1
            text = payload.get('message') if isinstance(payload.get('message'), str) else ''
            if kind == 'user_message':
                text = text.split(IDE_REQUEST, 1)[-1].strip()
                if text:
                    title = title or text[:160]
                    current = dict(thread_id=thread_id, turn_id='%s-%d' % (thread_id, len(turns)), started_at=stamp, end=stamp, cwd=cwd,
                                   user_text=text, assistant_text='', interrupted=False, answered=False)
                    turns.append(current)
                continue
            if current is None:
                continue
            current['end'] = max(current['end'], stamp)
            if kind == 'agent_message' and text.strip():
                current['assistant_text'] = text.strip()
                current['answered'] = True
            elif kind == 'turn_aborted':
                current['interrupted'] = True
    for turn in turns:
        turn['title'] = title
    if turns and time.time() - modified < IN_PROGRESS_SECONDS and not turns[-1]['answered'] and not turns[-1]['interrupted']:
        turns[-1]['status'] = 'inprogress'
    for turn in turns:
        turn.setdefault('status', 'interrupted' if turn['interrupted'] else 'completed' if turn['answered'] else 'failed')
    return turns, bad, valid


def _codex_files(base, since):
    """sessions/（いまの会話）と archived_sessions/（片づけた会話）の、since 以降に更新されたログ。"""
    base = Path(base)
    if not (base / 'sessions').is_dir():
        raise HostError('Codex の会話ログの場所が見つかりません: %s（CODEX_HOME を確認してください）' % (base / 'sessions'))
    files = []
    for folder in ('sessions', 'archived_sessions'):
        for path in (base / folder).glob('**/*.jsonl'):
            try:
                if path.stat().st_mtime >= since:
                    files.append(path)
            except OSError:
                continue
    return sorted(files)


def _read_turns(files, parse, label):
    """会話ログの全応答回と、読み取りの注記。どれも読めなければ HostError。"""
    turns, notes, unreadable, bad_lines = [], [], [], 0
    for path in files:
        try:
            found, bad, valid = parse(path)
        except OSError as error:
            unreadable.append('%s（%s）' % (path.name, type(error).__name__))
            continue
        if valid == 0:
            unreadable.append('%s（時刻と種別を読み取れる行がありません）' % path.name)
            continue
        bad_lines += bad
        turns.extend(found)
    if files and len(unreadable) == len(files):
        raise HostError('%s の会話ログの形式を読み取れません（形式が変わった可能性）: ' % label + '、'.join(unreadable[:3]))
    if unreadable:
        notes.append('読み取れない会話ログを %d 件読み飛ばしました: %s' % (len(unreadable), '、'.join(unreadable[:3])))
    if bad_lines:
        notes.append('JSON として読めない行を %d 行読み飛ばしました' % bad_lines)
    return turns, notes


# ---- 会話の記録（切り替え） ------------------------------------------------------

def activity_turns(since, until, home_dir=None, host=None):
    """日記の拾い直しの元になる応答回（since 以降に終わった・まだ終わっていない・until より前に始まった）と注記。"""
    host = _check(host)
    if host == 'claude-code':
        files, parse, label = _claude_files(home_dir or home(host), since), _claude_parse, 'Claude Code'
    elif host == 'codex':
        files, parse, label = _codex_files(home_dir or codex_home(), since), _codex_parse, 'Codex'
    else:
        raise HostError('この入口の会話ログはまだ読めません。会話中の書き込みが基本です')
    turns, notes = _read_turns(files, parse, label)
    return _activity(turns, host, since, until), notes
