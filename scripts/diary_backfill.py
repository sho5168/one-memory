"""日記の拾い直し: その日の会話のうち、日記の「ログ」節にまだ行が無いものを、要約の材料として一覧にする。

    python scripts/diary_backfill.py                 # 昨日
    python scripts/diary_backfill.py 2026-11-20      # 日付を指定（today・yesterday も使える）
    python scripts/diary_backfill.py --project 名前   # 作業フォルダの名前に含まれる会話だけ
    python scripts/diary_backfill.py --since-last-run             # 前回の記憶整理の日から今日まで（最大 --max-days 日。既定7）を、まとめて1つの JSON で
    python scripts/diary_backfill.py --mark-done                  # 記憶整理が終わったので、今日の日付をこのPCに記録する

- host（work_config.host(): claude-code・codex）のローカルの会話ログを、scripts/work_host.py の読み取り口で読む（読み取り専用）。会話ログを読めるのは Claude Code と Codex だけ。
- 会話ごと（セッションごと）に、同じ会話の応答回をすき間15分未満でひとまとめにした「帯」を、ID・始まりと終わりの時刻・分類・最初の依頼（短く切る）・応答回の数・
  書く行の頭（line_head: 「HH:MM〜HH:MM（分類）」）つきで JSON を標準出力に出す。会話の全文は出さず、ファイルにも書かない。
- 分類は、キーワードで決める（scripts/usage_categories.py。設定の「ログの分類（log-categories）」が先、次に既定）。内蔵の私生活の語に当たる帯も、ほかの帯と同じに出す（分類名が「プライベート」になるだけ）。出さないのは、利用者が設定の「除外」「プライベート」の行に足した語に当たる帯だけ（private_skipped に件数だけ出す。無ければ 0）。
- 要約して日記へ書くのは、どの話題の会話でも同じ（仕事・学び・私生活を分けない）。ただし利用者が「これは覚えないで」「忘れて」と言った話題・設定で除いた会話は要約しない（呼び出し側の約束）。
  書く行の形は「- HH:MM〜HH:MM（分類）話題 — 頼まれたこと／やったこと・決めたこと（拾い直し: <IDの先頭8文字>）」。
- 日記の「ログ」節に「- HH:MM …」の行が帯の時間帯（始まりの5分前〜終わりの15分後）にある、または ID の先頭8文字がある行の時間帯が帯と重なるものは、記録済みとして除く（ID が日記にあるだけでは、同じ会話の別の帯を隠さない）。
  拾い直して書く行の末尾に「（拾い直し: <IDの先頭8文字>）」と付けると、次の実行で確実に記録済みになる。
- 台帳モード（記憶フォルダに ledger/ がある）では、台帳にあるその日のログの行（日記へ合流する前のもの）も、日記の行と同じに「記録済み」として数える。
- 記憶フォルダがローカルのフォルダでないとき（コネクタ経由など）は日記を照合できないので、diary_checked を false にして全部を出す。照合は呼び出し側が行う。
- 設定ファイルの「機密の扱い」の「記録しない作業フォルダ」（名前の一部）に当たる作業フォルダの会話は読まない・「記録しない語」が出る帯は出さない（既定で働く。--exclude-dir / --exclude-word で足せる）。
  除いた帯の数だけを excluded_skipped に出す（中身・名前は出さない）。
- 会話ログを読めないときは ok を false にして、理由（reason）を出し、終了コード 1 で終わる。
- --since-last-run: 前回の記憶整理が終わった日（--mark-done が記録した日。その日を含む。その日のうちに増えた会話も拾う）から今日までの日付を、古い順に並べ、
  1日ずつ上の形（1日ぶんの出力）で調べて、{"contract": "diary_backfill/1", "dates": [日付…], "last_run": 前回の日 or null, "days": [1日ぶんの出力…], "ok": …} の1つの JSON にする。
  日付は直近 --max-days 日（既定7）までに切る。記録が無い・読めない・壊れている・未来の日付のときは、今日と昨日。記録済みの会話は1日ぶんの出力と同じ規則で除くので、二重には書かれない。
  ok は、どの日も会話ログを読めたとき true（そうでなければ false で終了コード 1）。--project・--exclude-dir・--exclude-word・--vault・--diary-dir も使える。
- --mark-done: 今日の日付を、このPCの状態ファイル（設定ファイルと同じフォルダの dreaming.json。記憶フォルダの中ではない）へ記録する。
  会話ログはこのPCにあるので、記録もこのPCに持つ。書けなくても会話は止めない（ok を false にして、次回は今日と昨日に戻る）。
"""
import argparse
import json
import re
import sqlite3
import os
import sys
from datetime import date, datetime, time, timedelta
from pathlib import Path

import ledger
import usage_categories
import vault_names
import vault_settings
import work_config
import work_host

CONTRACT = 'diary_backfill/1'   # --since-last-run の --json の名札（1日ぶんの出力には付けない。docs/contracts.md があれば照合される）
STATE_NAME = 'dreaming.json'
DEFAULT_MAX_DAYS = 7

LOG_HEADING = re.compile(r'^##\s*ログ\s*$')
LOG_RANGE = re.compile(r'^\s*[-*]\s+(\d{1,2}):(\d{2})(?:\s*[〜~～]\s*(\d{1,2}):(\d{2}))?')
FIRST_MESSAGE_LIMIT = 80
BEFORE_MINUTES = 5
AFTER_MINUTES = 15


def parse_date(text):
    text = (text or 'yesterday').strip().lower()
    if text == 'today':
        return datetime.now().astimezone().date()
    if text == 'yesterday':
        return datetime.now().astimezone().date() - timedelta(days=1)
    return date.fromisoformat(text)


def today_local():
    return datetime.now().astimezone().date()


def state_path():
    """このPCの状態ファイル。設定ファイル（~/.work-agent/config.json。WORK_AGENT_CONFIG で変わる）と同じフォルダ。記憶フォルダの外。"""
    return work_config.config_path().parent / STATE_NAME


def read_last_run(path=None):
    """前回の記憶整理が終わった日（date）。記録が無い・読めない・壊れている・形が違うときは None。"""
    try:
        data = json.loads(Path(path or state_path()).read_text(encoding='utf-8-sig'))
        value = data.get('last_run') if isinstance(data, dict) else None
        return date.fromisoformat(value) if isinstance(value, str) else None
    except (OSError, ValueError, TypeError):
        return None


def mark_done(today=None, path=None):
    """今日の日付を前回の記憶整理の日として記録する（temp に書いて置き換える）。書けなければ OSError。ほかの欄は残す。"""
    path = Path(path or state_path())
    try:
        data = json.loads(path.read_text(encoding='utf-8-sig'))
    except (OSError, ValueError):
        data = {}
    data = data if isinstance(data, dict) else {}
    data['last_run'] = (today or today_local()).isoformat()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + '.tmp')
    with open(str(tmp), 'w', encoding='utf-8', newline='\n') as handle:   # Path.write_text の newline は 3.10 から
        handle.write(json.dumps(data, ensure_ascii=False, indent=2) + '\n')
    os.replace(str(tmp), str(path))
    return data['last_run']


def dates_since_last_run(today=None, max_days=DEFAULT_MAX_DAYS, last_run=None):
    """前回の日（含む）から今日までの日付を古い順に。直近 max_days 日までに切る。前回が無い・未来のときは、今日と昨日。"""
    today = today or today_local()
    limit = max(1, int(max_days))
    if last_run is None or last_run > today:
        first = today - timedelta(days=1)
    else:
        first = last_run
    first = max(first, today - timedelta(days=limit - 1))
    return [first + timedelta(days=n) for n in range((today - first).days + 1)]


def build_since_last_run(today=None, max_days=DEFAULT_MAX_DAYS, state=None, **options):
    """前回の記憶整理の日から今日までを、1日ずつ build() して1つにまとめる。状態を読めなくても今日と昨日で動く。"""
    today = today or today_local()
    last_run = read_last_run(state)
    dates = dates_since_last_run(today, max_days, last_run)
    days = [build(day, **options) for day in dates]
    return {'contract': CONTRACT, 'ok': all(d.get('ok') for d in days), 'today': today.isoformat(),
            'last_run': last_run.isoformat() if last_run else None,
            'dates': [d.isoformat() for d in dates], 'days': days}


def log_section(diary_text):
    """日記の本文から「ログ」節の行を返す（見出しの次から、次の ## の手前まで）。"""
    lines, inside = [], False
    for line in diary_text.splitlines():
        if LOG_HEADING.match(line.strip()):
            inside = True
            continue
        if inside and line.startswith('## '):
            break
        if inside:
            lines.append(line)
    return lines


def logged_ranges(lines):
    """ログ節の行から [(始まりの分, 終わりの分 or None, 行の文字列), …]。終わりは「HH:MM〜HH:MM」の形のときだけ。"""
    found = []
    for line in lines:
        match = LOG_RANGE.match(line)
        if match and int(match.group(1)) < 24 and int(match.group(2)) < 60:
            start = int(match.group(1)) * 60 + int(match.group(2))
            end = None
            if match.group(3) and int(match.group(3)) < 24 and int(match.group(4)) < 60:
                end = int(match.group(3)) * 60 + int(match.group(4))
            found.append((start, end, line))
    return found


def is_logged(session, ranges):
    """帯の時間帯（始まりの5分前〜終わりの15分後）に日記の行の開始時刻がある、
    または ID の先頭8文字がある行の時間帯（始まり〜終わり）が帯と重なるとき True。
    ID が日記のどこかにあるだけでは、同じ会話の別の帯を隠さない。"""
    low, high = session['start_minute'] - BEFORE_MINUTES, session['end_minute'] + AFTER_MINUTES
    short_id = session['session_id'][:8]
    for start, end, line in ranges:
        if low <= start <= high:
            return True
        if short_id and short_id in line and start <= session['end_minute'] and (end if end is not None else start) >= session['start_minute']:
            return True
    return False


def short(text, limit=FIRST_MESSAGE_LIMIT):
    text = re.sub(r'\s+', ' ', text or '').strip()
    return text if len(text) <= limit else text[:limit - 1] + '…'


def clock_text(moment, day):
    """その日の中の HH:MM。日をまたぐ終わりは 23:59 に切る。"""
    if moment.date() != day:
        return '23:59'
    return moment.strftime('%H:%M')


def path_matches(cwd, entries):
    """作業フォルダ cwd（パス）が、「記録しない作業フォルダ」の項目（名前の一部・パスの一部。大文字小文字は区別しない）のどれかに当たるか。"""
    low = (cwd or '').replace('\\', '/').lower()
    return any(e.strip().replace('\\', '/').strip('/').lower() in low for e in entries if e.strip().strip('/\\'))


def sessions_of_day(day, project=None, home_dir=None, host=None, user_rules=None, private_words=None,
                    exclude_dirs=None, exclude_words=None, counter=None, banned=None):
    """その日（ローカル時間）に始まった応答回を、会話ごとに、すき間15分未満でまとめた帯にする。(sessions, notes)。読めなければ work_host.HostError など。"""
    since = datetime.combine(day, time.min).timestamp()
    until = datetime.combine(day + timedelta(days=1), time.min).timestamp()
    turns, notes = work_host.activity_turns(since, until, home_dir, host)
    groups = {}
    for turn in turns:
        if not (since <= turn['started_at'] < until):
            continue
        groups.setdefault(turn['thread_id'], []).append(turn)
    result = []
    for thread_id, items in groups.items():
        cwd = next((t.get('cwd') for t in items if isinstance(t.get('cwd'), str)), '') or ''
        folder = Path(cwd.replace('\\', '/')).name if cwd else ''
        if project and project not in folder and project not in cwd:
            continue
        if exclude_dirs and path_matches(cwd, exclude_dirs):
            if counter is not None:
                counter['excluded'] = counter.get('excluded', 0) + len(usage_categories.merge_turns(items))
            continue
        for run in usage_categories.merge_turns(items):
            if exclude_words and vault_settings.find_words(' '.join('%s %s' % (t.get('user_text_full') or t.get('user_text') or '', t.get('title') or '') for t in run['turns']),
                                                          exclude_words):
                if counter is not None:
                    counter['excluded'] = counter.get('excluded', 0) + 1
                continue
            first = run['turns'][0]
            start_at = datetime.fromtimestamp(run['start'])
            end_at = datetime.fromtimestamp(run['end'])
            category = usage_categories.classify_run(run, user_rules, private_words)
            start_text, end_text = start_at.strftime('%H:%M'), clock_text(end_at, day)
            result.append({
                'session_id': thread_id,
                'start': start_text,
                'end': end_text,
                'start_minute': start_at.hour * 60 + start_at.minute,
                'end_minute': (end_at.hour * 60 + end_at.minute) if end_at.date() == start_at.date() else 24 * 60 + 14,
                'category': category,
                'private': usage_categories.is_user_excluded_run(run, private_words),  # 利用者が設定の「除外」に足した語に当たる帯だけ、出力の前に除く
                'line_head': '%s〜%s（%s）' % (start_text, end_text, category),
                # 設定の禁止語は「■■」に置き換えてから出す（要約の材料にも機密の語を渡さない。語の途中で切る前に置き換える）
                'first_user_message': short(vault_settings.mask(first.get('user_text') or first.get('title') or '', banned or [])),
                'turns': len(run['turns']),
                'project': vault_settings.mask(folder, banned or []),
                'in_progress': any(t.get('status') == 'inprogress' for t in run['turns']),
            })
    result.sort(key=lambda s: (s['start'], s['session_id']))
    return result, notes


def build(day, project=None, home_dir=None, host=None, vault=None, diary_dir=None, exclude_dirs=None, exclude_words=None):
    report = {'date': day.isoformat(), 'ok': True}
    notes = []
    try:
        root = Path(vault) if vault else work_config.vault_path()
    except work_config.VaultNotConfigured:
        root = None
        notes.append('記憶フォルダがローカルのフォルダでないので、日記と照合していません（呼び出し側が日記のログ節と突き合わせてください）')
    user_rules, private_words, _, found = usage_categories.load_settings(root)
    notes.extend(found)
    confidential = vault_settings.load(root) if root is not None else vault_settings.parse('')
    exclude_dirs = list(confidential['exclude_dirs']) + list(exclude_dirs or [])
    exclude_words = list(confidential['exclude_words']) + list(exclude_words or [])
    counter = {}
    try:
        report['host'] = host or work_host.name()
        sessions, host_notes = sessions_of_day(day, project, home_dir, report['host'], user_rules, private_words,
                                               exclude_dirs, exclude_words, counter, confidential['banned'])
    except (work_host.HostError, sqlite3.Error, OSError, ValueError) as error:
        report.update(ok=False, sessions=[], reason='会話ログを読めません: %s' % error)
        return report
    report['notes'] = list(host_notes) + notes
    diary_text, report['diary_checked'] = '', False
    if root is not None:
        diary = root / (diary_dir or vault_names.load(root)['diary']) / (day.isoformat() + '.md')
        report['diary'] = str(diary)
        report['diary_exists'] = diary.is_file()
        if diary.is_file():
            try:
                diary_text = diary.read_text(encoding='utf-8-sig', errors='replace')
                report['diary_checked'] = True
            except OSError as error:
                report['notes'].append('日記を読めません（%s）。照合していません' % type(error).__name__)
        else:
            report['diary_checked'] = True
    lines = log_section(diary_text)
    if root is not None and report['diary_checked']:
        # 台帳モード: 台帳に書かれた、その日のログも「記録済み」として数える（日記へ合流する前でも）
        names = vault_names.load(root)
        if ledger.enabled(root, names):
            lines = lines + ['- ' + a['text'] for a in ledger.read_atoms(root, names, since=day.isoformat(), kind='log')
                             if a['date'] == day.isoformat()]
    ranges = logged_ranges(lines)
    pending, logged, private = [], 0, 0
    for session in sessions:
        if session['private']:  # 利用者が設定の「除外」に足した語に当たる帯は出さない（要約も日記も書かない）
            private += 1
            continue
        if report['diary_checked'] and is_logged(session, ranges):
            logged += 1
            continue
        pending.append({k: v for k, v in session.items() if k not in ('start_minute', 'end_minute')})
    report['sessions_total'] = len(sessions)
    report['already_logged'] = logged
    report['private_skipped'] = private
    report['excluded_skipped'] = counter.get('excluded', 0)   # 「記録しない作業フォルダ」「記録しない語」で除いた帯の数（中身は出さない）
    report['sessions'] = pending
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('date', nargs='?', default='yesterday', help='YYYY-MM-DD・today・yesterday（既定は yesterday）')
    parser.add_argument('--project', help='作業フォルダの名前に含まれる文字。合う会話だけにする')
    parser.add_argument('--exclude-dir', action='append', default=[], metavar='名前', help='この名前を含む作業フォルダの会話を読まない（何度でも指定できる。設定ファイルの「記録しない作業フォルダ」に足される）')
    parser.add_argument('--exclude-word', action='append', default=[], metavar='語', help='この語が出る会話は要約の材料にしない（設定ファイルの「記録しない語」に足される）')
    parser.add_argument('--vault', help='記憶フォルダ（省略すると設定から）')
    parser.add_argument('--diary-dir', default=None, help='記憶フォルダの中の日記フォルダ名（既定は設定ファイルの「日記フォルダ」、無ければ diary）')
    parser.add_argument('--since-last-run', action='store_true', dest='since_last_run', help='前回の記憶整理の日から今日までを、まとめて出す（記録が無ければ今日と昨日）')
    parser.add_argument('--max-days', type=int, default=DEFAULT_MAX_DAYS, dest='max_days', help='--since-last-run で、さかのぼる日数の上限（既定 %d）' % DEFAULT_MAX_DAYS)
    parser.add_argument('--mark-done', action='store_true', dest='mark_done', help='今日の日付を、前回の記憶整理の日としてこのPCに記録する')
    args = parser.parse_args(argv)
    if args.mark_done and (args.since_last_run or args.date != 'yesterday'):
        sys.stderr.write('--mark-done は、ほかの指定と一緒には使えません\n')
        return 2
    if args.mark_done:
        try:
            report = {'contract': CONTRACT, 'ok': True, 'last_run': mark_done()}
        except Exception as error:  # 書けなくても会話は止めない（次回は今日と昨日に戻る）
            report = {'contract': CONTRACT, 'ok': False, 'reason': '記録できませんでした: %s' % type(error).__name__}
        sys.stdout.write(json.dumps(report, ensure_ascii=False, indent=2) + '\n')
        return 0 if report['ok'] else 1
    if args.since_last_run:
        try:
            report = build_since_last_run(max_days=args.max_days, project=args.project, vault=args.vault, diary_dir=args.diary_dir,
                                          exclude_dirs=args.exclude_dir, exclude_words=args.exclude_word)
        except Exception as error:  # 想定外でも、理由つきで JSON を返す
            report = {'contract': CONTRACT, 'ok': False, 'dates': [], 'days': [], 'reason': '想定外の失敗: %s' % type(error).__name__}
        sys.stdout.write(json.dumps(report, ensure_ascii=False, indent=2) + '\n')
        return 0 if report['ok'] else 1
    try:
        day = parse_date(args.date)
    except ValueError:
        sys.stderr.write('日付は YYYY-MM-DD・today・yesterday で指定してください\n')
        return 2
    try:
        report = build(day, args.project, vault=args.vault, diary_dir=args.diary_dir, exclude_dirs=args.exclude_dir, exclude_words=args.exclude_word)
    except Exception as error:  # 想定外でも、理由つきで JSON を返す
        report = {'date': day.isoformat(), 'ok': False, 'sessions': [], 'reason': '想定外の失敗: %s' % type(error).__name__}
    sys.stdout.write(json.dumps(report, ensure_ascii=False, indent=2) + '\n')
    return 0 if report['ok'] else 1


if __name__ == '__main__':
    sys.exit(main())
