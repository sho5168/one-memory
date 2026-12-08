"""記憶への1行追記を、安全に行う（決定ログの先頭へ・日記の「ログ」節の末尾へ）。

    python -X utf8 scripts/memory_append.py decision --field 仕事 --text "週次会議は火曜に変更" [--date YYYY-MM-DD]
    python -X utf8 scripts/memory_append.py log --text "話題 — やったこと" --start HH:MM [--end HH:MM] --category 開発 [--date YYYY-MM-DD]
    python -X utf8 scripts/memory_append.py log --text "話題 — やったこと" [--time HH:MM] [--date YYYY-MM-DD]   # 古い形

- decision: 「- YYYY-MM-DD [分野] 内容」を決定ログへ足す。場所は、最初の日付の行の手前。日付の行が無ければ「<!-- ここから…」の注釈の直後、
  それも無ければ最初の「- 」の行の手前、どれも無ければ末尾（空行のあと）。決定ログが無ければ templates/decisions.md から作る。
  同じ行がすでにあれば何もせず duplicate を true にして返す。
- log: 「- HH:MM〜HH:MM（分類）内容」（--start があるとき。--end の既定はローカル時刻の今、--category は必須）、または古い形の
  「- HH:MM 内容」（--start が無いとき）を、日記（日記フォルダ/YYYY-MM-DD.md）の「## ログ」節の末尾へ足す。日記が無ければ templates/diary.md から作り、
  節が無ければファイルの末尾に「## ログ」を足す。既存の行は書き換えない。同じ行が節にすでにあれば duplicate を true にして返す。
- どちらも、ロックして、書く直前に読み直し、書いたあとに読み戻して確かめる（元の行が全部残っていること・足した行があること）。
- 設定ファイルの「機密の扱い」の「禁止語」が --text（decision は --field も）に入っていると、書かずに止めて blocked を true にする（ok は false・終了コード 1。
  理由は平易な文で reason に、見つけた語は blocked_words に）。--mask を付けると、その語を「■■」に置き換えて書く（masked_words に出す）。
  すでにあるファイルの行は、夜の点検（vault_check.py の banned_hits）が見つけて確認メモへ挙げる。
- 書いたあと（重複でないとき）、記憶フォルダの .agent/boot.md（セッション開始で渡す文脈と同じ内容。Python もフックも使えない入口が読む）を作り直す。失敗しても追記の結果は変えない。boot_file に書いたか（true/false）を出す。続けて、AI 用の索引と要約（.agent/build/。memory_compile.py）も作り直し、build_index に成功したか（true/false）を出す（失敗しても追記の結果は変えない）。
- 台帳モード（記憶フォルダに台帳フォルダ ledger/ があるとき。ledger.py）: decision と log は、決定ログ・日記ではなく、この端末の台帳
  ledger/YYYY-MM/<端末名>.md の末尾へ「- YYYY-MM-DD HH:MM decision|log 本文 ^ID」を1行足す（追記だけ。ID は日付・種類・本文から作る6桁）。
  共有のファイルには触らないので、複数のPCが同時に書いても同期の競合が起きない。決定ログ・日記へは、夜に1台が ledger_fold.py で合流する。
  重複の確認は、台帳の全ファイルと、決定ログ・日記の両方で行う。--replaces <ID> を付けると、その ID の行を置き換える件になる（本文に「（置換: ^ID）」が入り、前の行は消さない）。
  report の path は書いた台帳のファイル、ledger は true、id は件の ID。
- 出力は JSON {ok, path, line, ...}。ファイル名は設定ファイルの実名（vault_names）に従う。時刻・日付の既定はローカル時刻。
- 記憶フォルダの形式（.agent/format.json。vault_format.py）がこのプラグインより新しいときは、書かずに ok を false にして理由を出す（読むだけ）。
- 記憶フォルダがローカルでないときは ok を false にして理由を出し、終了コード 1 で終わる。
"""
import argparse
import re
import sys
from collections import Counter
from pathlib import Path

import memory_boot
import ledger
import memory_compile
import vault_format
import vault_names
import vault_settings
import vault_tools
import work_config

TEMPLATES = Path(__file__).resolve().parent.parent / 'templates'
MARKER = re.compile(r'^<!--\s*ここから')
TIME = re.compile(r'^([01]?\d|2[0-3]):([0-5]\d)$')
FALLBACK = {
    'decisions.md': '# 決定ログ（decisions）\n\n<!-- ここから下に、新しい行を先頭へ足していく -->\n',
    'diary.md': '# YYYY-MM-DD\n\n## ログ\n',
}


def template(name):
    try:
        return (TEMPLATES / name).read_bytes().decode('utf-8-sig').replace('\r\n', '\n')
    except OSError:
        return FALLBACK[name]


def one_line(value, label):
    value = (value or '').strip()
    if not value or '\n' in value or '\r' in value:
        raise ValueError('%s は1行の文字列で指定してください' % label)
    return value


def split_trailing_blanks(lines):
    """(末尾の空行を除いた行, 除いた空行)。空行を捨てずに戻せるようにする（元の行が1行も減らない、という読み戻し確認と合わせるため）。"""
    body = list(lines)
    tail = []
    while body and body[-1] == '':
        tail.append(body.pop())
    return body, tail


def insert_decision(lines, new_line):
    """決定ログの行のリストに、新しい行を入れた (行のリスト, 入れた位置)。"""
    for number, line in enumerate(lines):
        if vault_tools.DATED.match(line):
            return lines[:number] + [new_line] + lines[number:], number
    for number, line in enumerate(lines):
        if MARKER.match(line.strip()):
            return lines[:number + 1] + [new_line] + lines[number + 1:], number + 1
    for number, line in enumerate(lines):
        if line.startswith('- '):
            return lines[:number] + [new_line] + lines[number:], number
    body, tail = split_trailing_blanks(lines)
    body.extend(['', new_line])
    position = len(body) - 1
    body.extend(tail or [''])
    return body, position


def insert_log(lines, new_line):
    """日記の行のリストの「ログ」節の末尾に行を入れる。節が無ければ末尾に節ごと足す。"""
    found = vault_tools.log_section_range(lines)
    if found is None:
        body, tail = split_trailing_blanks(lines)
        body.extend(['', '## ログ', new_line])
        position = len(body) - 1
        body.extend(tail or [''])
        return body, position
    start, end = found
    last = start
    for number in range(start, end):
        if lines[number].strip():
            last = number
    return lines[:last + 1] + [new_line] + lines[last + 1:], last + 1


def finish(path, original_lines, new_text, new_line, position, newline, bom, created):
    """書いて、読み戻して、元の行が全部残り、足した行が指定の位置にあることを確かめる。"""
    vault_tools.write_doc(path, new_text, newline, bom)
    back, _, _ = vault_tools.read_doc(path, strict=True)
    back_lines = back.split('\n')
    if back != new_text or Counter(original_lines) - Counter(back_lines) or back_lines[position] != new_line:
        raise ValueError('書いたあとの読み戻しの確認に失敗しました: %s' % path)
    return {'ok': True, 'path': str(path), 'line': new_line, 'duplicate': False, 'created': created}


def ledger_path(root, names, device, now):
    return vault_names.inside(root, ledger.ledger_name(names), now.strftime('%Y-%m'), device + '.md')


def ledger_header(device, now):
    return ('# 台帳 %s（%s）\n\n'
            '<!-- この端末（%s）だけが追記する台帳。1行が1件で、追記だけ（行は直さない・消さない）。夜に1台が、決定ログと日記へ合流する（scripts/ledger_fold.py）。\n'
            '     形式： - YYYY-MM-DD HH:MM decision|log 本文 ^ID　（先頭の日付は、その件の日付。HH:MM は書いた時刻） -->\n\n'
            % (now.strftime('%Y-%m'), device, device))


def append_ledger(root, names, kind, day, text, now=None, device=None, replaces=None):
    """この端末の台帳へ、1件を追記する。同じ件がすでにあれば何もせず duplicate を true にして返す。"""
    now = now or vault_tools.now_local()
    device = device or work_config.device()
    body = one_line(text, '--text')
    if replaces:
        body += '（置換: ^%s）' % ledger.clean_id(replaces)
    path = ledger_path(root, names, device, now)
    with vault_tools.locked(root):
        if ledger.exists(root, names, kind, day.isoformat(), body):
            ident = ledger.atom_id(day.isoformat(), kind, body)
            return {'ok': True, 'path': str(path), 'line': body, 'duplicate': True, 'created': False, 'ledger': True, 'id': ident}
        new_line, ident = ledger.format_line(day.isoformat(), now.strftime('%H:%M'), kind, body)
        created = not path.is_file()
        if created:
            text_in, newline, bom = ledger_header(device, now), '\n', False
        else:
            text_in, newline, bom = vault_tools.read_doc(path, strict=True)  # 書く直前に読む
        lines = text_in.split('\n')
        base = lines[:-1] if lines[-1] == '' else list(lines)   # 末尾の改行の分だけ外す（空行は残す）
        new_lines = base + [new_line, '']
        result = finish(path, lines, '\n'.join(new_lines), new_line, len(base), newline, bom, created)
        result.update(ledger=True, id=ident)
        return result


def append_decision(root, field, text, day, now=None, device=None, replaces=None):
    names = vault_names.load(root)
    field = one_line(field, '--field').strip('[]').strip()
    if not field:
        raise ValueError('--field は、[] を除いた分野の名前を1語以上で指定してください')
    if ledger.enabled(root, names):
        return append_ledger(root, names, 'decision', day, '[%s] %s' % (field, one_line(text, '--text')), now, device, replaces)
    if replaces:
        raise ValueError('--replaces は、台帳モード（記憶フォルダに %s/ があるとき）だけで使えます' % names['ledger'])
    path = vault_names.inside(root, names['decisions'])
    new_line = '- %s [%s] %s' % (day.isoformat(), field, one_line(text, '--text'))
    with vault_tools.locked(root):
        created = not path.is_file()
        if created:
            body, newline, bom = template('decisions.md'), '\n', False
        else:
            body, newline, bom = vault_tools.read_doc(path, strict=True)  # 書く直前に読む
        lines = body.split('\n')
        if any(line.strip() == new_line for line in lines):
            return {'ok': True, 'path': str(path), 'line': new_line, 'duplicate': True, 'created': False}
        new_lines, position = insert_decision(lines, new_line)
        new_text = '\n'.join(new_lines)
        if not new_text.endswith('\n'):
            new_text += '\n'
        return finish(path, lines, new_text, new_line, position, newline, bom, created)


def clock_of(value, label):
    match = TIME.match((value or '').strip())
    if not match:
        raise ValueError('%s は HH:MM で指定してください' % label)
    return '%02d:%s' % (int(match.group(1)), match.group(2))


def append_log(root, text, time_text, day, end_text=None, category=None, now=None, device=None, replaces=None):
    """end_text か category があれば新しい形「- 始まり〜終わり（分類）[タグ ]内容」。両方必要。無ければ古い形。"""
    names = vault_names.load(root)
    path = vault_names.inside(root, names['diary'], day.isoformat() + '.md')
    stamp = clock_of(time_text, '--time・--start')
    body = one_line(text, '--text')
    if end_text is None and category is None:
        new_line = '- %s %s' % (stamp, body)
    else:
        if end_text is None or category is None:
            raise ValueError('--end と --category は両方指定してください')
        end_stamp = clock_of(end_text, '--end')
        category = one_line(category, '--category')
        if re.search(r'[（）()\[\]]', category):
            raise ValueError('--category に括弧は使えません')
        if end_stamp < stamp:
            raise ValueError('--end は --start より後にしてください')
        new_line = '- %s〜%s（%s）%s' % (stamp, end_stamp, category, body)
    if ledger.enabled(root, names):
        return append_ledger(root, names, 'log', day, new_line[2:], now, device, replaces)
    if replaces:
        raise ValueError('--replaces は、台帳モード（記憶フォルダに %s/ があるとき）だけで使えます' % names['ledger'])
    with vault_tools.locked(root):
        created = not path.is_file()
        if created:
            body, newline, bom = diary_template(day), '\n', False
        else:
            body, newline, bom = vault_tools.read_doc(path, strict=True)
        lines = body.split('\n')
        if any(line.strip() == new_line for line in vault_tools.log_lines(body)):
            return {'ok': True, 'path': str(path), 'line': new_line, 'duplicate': True, 'created': False}
        new_lines, position = insert_log(lines, new_line)
        new_text = '\n'.join(new_lines)
        if not new_text.endswith('\n'):
            new_text += '\n'
        result = finish(path, lines, new_text, new_line, position, newline, bom, created)
        if created:
            # 作ったファイルは、元の行（雛形）が残っていることまで確かめ済み
            result['created'] = True
        return result


def diary_template(day):
    """その日の日記を新しく作るときの本文（雛形の日付を入れたもの）。"""
    return re.sub(r'^# YYYY-MM-DD', '# ' + day.isoformat(), template('diary.md'), count=1, flags=re.M)


def banned_check(root, texts, mask):
    """禁止語の確認。(texts を返す（mask のとき置き換え済み）, 止めるときの報告 or None, 伏せた語)。"""
    words = vault_settings.load(root)['banned']
    hits = []
    for text in texts:
        for word in vault_settings.find_words(text, words):
            if word not in hits:
                hits.append(word)
    if not hits:
        return texts, None, []
    if mask:
        masked = [vault_settings.mask(t, hits) for t in texts]
        if any(vault_settings.find_words(t, words) for t in masked):   # 伏せても語が残るなら、書かずに止める
            reason = '禁止語を「■■」に置き換えきれなかったので、書かずに止めました。語を言い換えてからもう一度お願いします。'
            return texts, vault_tools.fail(reason, blocked=True, blocked_words=hits), hits
        return masked, None, hits
    reason = ('この行には、記憶に書かない設定の語（%s）が入っているので、書かずに止めました。語を伏せるか言い換えてからもう一度お願いします'
              '（語を「■■」に置き換えて書くこともできます）。語の一覧は、設定ファイルの「機密の扱い」の「禁止語」です。' % '・'.join(hits))
    report = vault_tools.fail(reason, blocked=True, blocked_words=hits)
    return texts, report, hits


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--vault', help='記憶フォルダ（省略すると設定から）')
    sub = parser.add_subparsers(dest='command', required=True)
    decision = sub.add_parser('decision', help='決定ログの先頭へ1行足す')
    decision.add_argument('--field', required=True, help='分野')
    decision.add_argument('--text', required=True, help='内容（出どころも書く）')
    decision.add_argument('--date', help='YYYY-MM-DD（既定はローカル時刻の今日）')
    decision.add_argument('--replaces', metavar='ID', help='台帳モードのとき、置き換える前の行の ^ID（6桁）。前の行は消さない')
    decision.add_argument('--mask', action='store_true', help='禁止語が入っているとき、止めずに「■■」に置き換えて書く')
    log = sub.add_parser('log', help='日記の「ログ」節の末尾へ1行足す')
    log.add_argument('--text', required=True, help='話題 — やったこと')
    log.add_argument('--time', help='古い形の時刻 HH:MM（既定はローカル時刻の今）')
    log.add_argument('--start', help='話題が始まった時刻 HH:MM（新しい形。--category が必要）')
    log.add_argument('--end', help='話題が終わった時刻 HH:MM（新しい形。既定はローカル時刻の今）')
    log.add_argument('--category', help='分類（開発／文章・資料／調べもの／予定・タスク／学習／その他、または設定で足した分類）')
    log.add_argument('--date', help='YYYY-MM-DD（既定はローカル時刻の今日）')
    log.add_argument('--replaces', metavar='ID', help='台帳モードのとき、置き換える前の行の ^ID（6桁）。前の行は消さない')
    log.add_argument('--mask', action='store_true', help='禁止語が入っているとき、止めずに「■■」に置き換えて書く')
    args = parser.parse_args(argv)
    root, reason = vault_tools.resolve_vault(args.vault)
    if root is None:
        vault_tools.emit(vault_tools.fail(reason))
        return 1
    try:
        vault_format.ensure_writable(root)   # 新しい形式の記憶フォルダには書かない（読むだけ）
        now = vault_tools.now_local()
        day = vault_tools.parse_date(args.date) if args.date else now.date()
        texts = [args.text] + ([args.field] if args.command == 'decision' else [])
        has_category = args.command == 'log' and bool(args.category)
        if has_category:
            texts.append(args.category)
        texts, blocked, masked = banned_check(root, texts, args.mask)
        if blocked is not None:
            vault_tools.emit(blocked)
            return 1
        args.text = texts[0]
        if has_category:
            args.category = texts[-1]
        if args.command == 'decision':
            args.field = texts[1]
            report = append_decision(root, args.field, args.text, day, now=now, replaces=args.replaces)
        else:
            if args.start or args.end or args.category:
                if not args.start or not args.category or args.time:
                    raise ValueError('新しい形は --start と --category が必要です（--time とは同時に使えません）')
                report = append_log(root, args.text, args.start, day, args.end or now.strftime('%H:%M'), args.category,
                                    now=now, replaces=args.replaces)
            else:
                report = append_log(root, args.text, args.time or now.strftime('%H:%M'), day, now=now, replaces=args.replaces)
        if masked:
            report['masked_words'] = masked
        if report.get('ok') and not report.get('duplicate'):
            report['boot_file'] = memory_boot.write_boot_file(root) is not None
            report['build_index'] = bool(memory_compile.compile_vault(root).get('ok'))
    except (OSError, ValueError) as error:
        report = vault_tools.fail('追記できません: %s' % error)
    vault_tools.emit(report)
    return 0 if report['ok'] else 1


if __name__ == '__main__':
    sys.exit(main())
