"""更新のあとも、既存の利用者の設定・登録を、プラグインのいまの既定の形に保つ部品（upkeep）。標準ライブラリだけ（Python 3.9 互換）。

    python -X utf8 scripts/upkeep.py [check] [--vault PATH] [--json] [--dry-run]   安全な自動の直しを行う（控えを取ってから）
    python -X utf8 scripts/upkeep.py schedules [--json] [--lang ja]               いまの既定の定期実行・旧い形・外した機能の一覧
    python -X utf8 scripts/upkeep.py schedules --registered FILE|-               登録済みの一覧（JSON の配列。name・request・time）と照らして、直す案を出す
    python -X utf8 scripts/upkeep.py defaults [--write] [--out FILE]              この版の既定の形（手本）を出す。--write で docs/defaults.md を更新する（--out は別の場所へ）
    python -X utf8 scripts/upkeep.py mark-seen                                    いまの版を「見た」と記録する（初回設定のあとなど）

- check（既定）: (a) migrate.py の自動でよい段（確認が要らない段）、(b) 設定ファイルの旧い欄の名前の直し（段 0003-schedule-labels。
  規則は upkeep_rules.SETTINGS_RULES）は、migrate.py と同じ控え（.agent/backups/migrations/）・記録（.agent/migrations.log）で行う。
  (c) ~/.work-agent の設定ファイル（config.json）から、外した機能の項目（upkeep_rules.CONFIG_REMOVED_KEYS）を外す（先に同じ場所へ控えを取る）。
  --dry-run は予定を出すだけで何も書かない。利用者の文章・自分で変えた設定は直さない。
- schedules: アプリに登録された定期実行は、スクリプトからは読めない。エージェントが、この一覧と登録済みの一覧を見比べ、旧い形だけを
  1つの一覧にして利用者に1回見せ、「はい」のあとに直す。規則の本体は scripts/upkeep_rules.py（足し方は docs/upkeep.md）。
- defaults: この版の既定の形（手本。docs/defaults.md）を、upkeep_rules.py・版・記憶フォルダの雛形から作る。手で直さない（試験が、docs/defaults.md との違いを見つける）。
- フック（hook.py の session-start の部品 upkeep）: session_start_text() が、安全な自動の直しを静かに行い、プラグインの版が前に見た版と
  違い、初回設定が済んでいるときだけ、エージェントへの指示を1行返す（版ごとに1回）。どの失敗でも例外を出さない。
  止めるときは ~/.work-agent/config.json に {"upkeep": false}。
- 前に見た版は ~/.work-agent/upkeep.json（設定ファイルと同じ場所。環境変数 WORK_AGENT_CONFIG があればその隣）に、プラグインごとに記録する。
"""
import argparse
import json
import os
import shutil
import sys
from pathlib import Path

import plugin_identity
import upkeep_rules
import vault_format
import work_config

STATE_NAME = 'upkeep.json'
DESKTOP_HOSTS = ('claude-code', 'codex', 'antigravity')   # 定期実行を持つデスクトップアプリの入口。cursor には定期実行の見直しを促さない
SOURCES = (None, 'startup', 'resume')                    # SessionStart の起動の種類。clear・compact では促さない
NAME_TABLE = '定期実行の名前（利用者の言葉で）'


# ---- 状態（前に見た版） ----------------------------------------------------------

def state_path():
    return work_config.config_path().parent / STATE_NAME


def read_state():
    try:
        data = json.loads(state_path().read_text(encoding='utf-8-sig'))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _write_text(path, text):
    with open(str(path), 'w', encoding='utf-8', newline='\n') as handle:   # Path.write_text の newline は 3.10 から
        handle.write(text)


def seen_version(plugin=None):
    seen = read_state().get('seen')
    value = seen.get(plugin or plugin_identity.name()) if isinstance(seen, dict) else None
    return value if isinstance(value, str) and value else None


def write_seen(version=None, plugin=None):
    """前に見た版を記録する。書けなければ OSError。"""
    state = read_state()
    seen = state.get('seen') if isinstance(state.get('seen'), dict) else {}
    seen[plugin or plugin_identity.name()] = version or vault_format.plugin_version()
    state['seen'] = seen
    path = state_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + '.tmp')
    _write_text(tmp, json.dumps(state, ensure_ascii=False, indent=2) + '\n')
    os.replace(str(tmp), str(path))


def enabled():
    """止めるのは、設定ファイル（config.json）の {"upkeep": false} だけ。"""
    try:
        return work_config.load().get('upkeep') is not False
    except Exception:
        return True


# ---- 定期実行の一覧（エージェントが、アプリの登録と見比べる） ----------------------------

def _localized_names(lang):
    """docs/scheduling.md の「定期実行の名前（利用者の言葉で）」の表から、{日本語の名前: lang の名前}。読めなければ空。"""
    if not lang or lang == 'ja':
        return {}
    try:
        text = (plugin_identity.ROOT / 'docs' / 'scheduling.md').read_text(encoding='utf-8')
        part = text.split(NAME_TABLE, 1)[1].split('\n## ', 1)[0]
    except (OSError, IndexError):
        return {}
    rows = [[c.strip() for c in line.strip().strip('|').split('|')] for line in part.splitlines() if line.strip().startswith('|')]
    if len(rows) < 3 or lang not in rows[0]:
        return {}
    column = rows[0].index(lang)
    return {row[0]: row[column] for row in rows[2:] if len(row) > column}


def schedules_report(plugin=None, lang='ja'):
    """このプラグインが作る・作った定期実行の一覧（辞書）。plugin を省くと、いま動いているプラグイン。"""
    plugin = plugin or plugin_identity.name()
    names = _localized_names(lang)
    current = []
    for item in upkeep_rules.for_plugin(upkeep_rules.SCHEDULES, plugin):
        entry = {key: item[key] for key in ('id', 'name', 'time', 'request')}
        if item.get('cloud_only'):
            entry['cloud_only'] = True
        entry['name_in_lang'] = names.get(item['name'], item['name'])
        entry['old'] = [dict(o) for o in item['old']]
        current.append(entry)
    removed = [dict((key, item[key]) for key in item if key != 'plugins') for item in upkeep_rules.for_plugin(upkeep_rules.REMOVED_SCHEDULES, plugin)]
    return {'plugin': plugin, 'version': vault_format.plugin_version(), 'lang': lang, 'schedules': current, 'removed': removed,
            'duplicate_rule': upkeep_rules.DUPLICATE_RULE, 'leave_rule': upkeep_rules.LEAVE_RULE,
            'cloud_rule': upkeep_rules.CLOUD_RULE}


def _when(item):
    return item['time'] + ('（クラウドだけ）' if item.get('cloud_only') else '')


def render_schedules(report, out):
    out('定期実行の一覧（%s %s）。アプリに登録された定期実行と見比べる。' % (report['plugin'], report['version']))
    out('')
    out('いまの既定（名前は利用者の言葉でよい。依頼文が同じなら同じ定期実行とみなす）:')
    for item in report['schedules']:
        out('- %s（%s）: %s / 依頼文: %s' % (item['name_in_lang'], item['id'], _when(item), item['request']))
        for old in item['old']:
            out('    旧い%s「%s」%s、%s案に入れる%s' % (
                {'name': '名前', 'request': '依頼文', 'time': '時刻'}.get(old['kind'], old['kind']), old['value'],
                'のままなら' if old['kind'] == 'time' else 'と一字一句同じなら',
                '消す（このPCの登録）' if item.get('cloud_only') and old['kind'] == 'time' and not old.get('cloud') else '直す', '（%s）' % old['note'] if old.get('note') else ''))
    if report['removed']:
        out('')
        out('外した機能（残っていれば、消す案に入れる）:')
        for item in report['removed']:
            how = ['依頼文が「%s」' % t for t in item['request_equals']] + ['依頼文に「%s」を含む' % t for t in item['request_contains']]
            out('- %s（%s。%s で外した）: %s。%s' % ('・'.join(item['names']), item['id'], item['removed'], ' または '.join(how), item['reason']))
    out('')
    out('重複: %s' % report['duplicate_rule'])
    out('クラウド: %s' % report['cloud_rule'])
    out('それ以外: %s' % report['leave_rule'])
    out('一覧にしたら、利用者に1回だけ見せ、「はい」をもらってから直す・消す（黙って消さない）。登録の一覧を見られないときは、何も言わずに飛ばす。')


def _norm(text):
    return ''.join(str(text or '').split())


def _match(request, schedules):
    """依頼文から、(定期実行, 'current'|'old')。当てはまらなければ (None, None)。現在の依頼文は、後ろに宛先などが続いていてもよい（前方一致）。旧い依頼文は一字一句同じときだけ。"""
    request = str(request or '').strip()
    for item in schedules:
        if request.startswith(item['request']):
            return item, 'current'
    for item in schedules:
        if any(o['kind'] == 'request' and o['value'] == request for o in item['old']):
            return item, 'old'
    return None, None


CLOUD_ONLY_REASON = ('%s はクラウドの定期実行だけにした。このPCの登録は消す。クラウドに登録できるなら %s で登録し直し、'
                     'できないときは「%sをして」と頼んで動かす')


def propose(registered, plugin=None):
    """登録済みの定期実行（[{'name', 'request', 'time'}, …]。あるものだけでよい）と規則を照らして、直す案の一覧を返す。
    直す案: {'index', 'action': 'update'|'delete', 'id', 'changes': {欄: {'from', 'to'}}, 'reason'}。
    旧い形と一字一句同じものだけを案にする（利用者が自分で変えた名前・時刻・依頼文は案にしない）。同じ手順の重複は、2つ目以降を delete の案にする（選ぶのは利用者）。"""
    plugin = plugin or plugin_identity.name()
    schedules = upkeep_rules.for_plugin(upkeep_rules.SCHEDULES, plugin)
    removed = upkeep_rules.for_plugin(upkeep_rules.REMOVED_SCHEDULES, plugin)
    proposals = []
    seen = {}
    for index, entry in enumerate(registered):
        if not isinstance(entry, dict):
            continue
        request = str(entry.get('request') or '').strip()
        gone = next((r for r in removed if request in r['request_equals'] or any(w and w in request for w in r['request_contains'])), None)
        if gone is not None:
            proposals.append({'index': index, 'action': gone['action'], 'id': gone['id'], 'changes': {}, 'reason': gone['reason']})
            continue
        item, how = _match(request, schedules)
        if item is None:
            continue
        if item.get('cloud_only') and entry.get('time') and any(o['kind'] == 'time' and not o.get('cloud') and _norm(o['value']) == _norm(entry['time']) for o in item['old']):
            # このPC向けの旧い時刻の登録。クラウドの登録を重複と数えないよう、seen に入れない
            proposals.append({'index': index, 'action': 'delete', 'id': item['id'], 'changes': {}, 'reason': CLOUD_ONLY_REASON % (item['name'], item['time'], item['name'])})
            continue
        if item['id'] in seen:
            proposals.append({'index': index, 'action': 'delete', 'id': item['id'], 'changes': {}, 'reason': '同じ手順の定期実行が重なっている（%d 番目と同じ）' % (seen[item['id']] + 1)})
            continue
        seen[item['id']] = index
        changes = {}
        if how == 'old':
            changes['request'] = {'from': request, 'to': item['request']}
        if any(o['kind'] == 'name' and o['value'] == str(entry.get('name') or '').strip() for o in item['old']):
            changes['name'] = {'from': str(entry['name']).strip(), 'to': item['name']}
        if entry.get('time') and any(o['kind'] == 'time' and _norm(o['value']) == _norm(entry['time']) for o in item['old']):
            changes['time'] = {'from': entry['time'], 'to': item['time']}
        if changes:
            proposals.append({'index': index, 'action': 'update', 'id': item['id'], 'changes': changes, 'reason': '旧い形（規則: upkeep_rules.py）'})
    return proposals


def render_proposals(proposals, out):
    if not proposals:
        out('直す案はありません。')
        return
    for item in proposals:
        out('- %d 番目（%s）: %s' % (item['index'] + 1, item['id'], '消す案' if item['action'] == 'delete' else '直す案'))
        for key, change in item['changes'].items():
            out('    %s: 「%s」→「%s」' % ({'name': '名前', 'request': '依頼文', 'time': '時刻'}.get(key, key), change['from'], change['to']))
        out('    理由: %s' % item['reason'])


# ---- 既定の形（手本）: docs/defaults.md を作る ---------------------------------------------

DEFAULTS_PATH = plugin_identity.ROOT / 'docs' / 'defaults.md'
OLD_KIND_JA = {'name': '名前', 'request': '依頼文', 'time': '時刻'}


def _starter_layout():
    """初回設定が作る記憶フォルダの中身（README・日記の例の日付を除く）。仮の空フォルダで予定だけ出す（何も書かない）。"""
    import re
    import tempfile
    import starters
    with tempfile.TemporaryDirectory() as tmp:
        created, _kept = starters.copy_starters(Path(tmp), dry_run=True)
    files = [c for c in created if not c.endswith('/') and '/' not in c]
    folders = [c for c in created if c.endswith('/')]
    return files, folders, [c for c in created if re.fullmatch(r'[^/]+/\d{4}-\d\d-\d\d\.md', c)]


def _settings_headings():
    import starters
    text = starters._read_template('settings.md')
    return [line[3:].strip() for line in text.splitlines() if line.startswith('## ')]


def _cell(text):
    return str(text).replace('|', '\\|')


def defaults_text(plugin=None):
    """この版の既定の形（手本）の本文（日本語の Markdown）。plugin を省くと、いま動いているプラグイン。決まった入力からは同じ文を返す。"""
    plugin = plugin or plugin_identity.name()
    files, folders, _diary = _starter_layout()
    lines = ['# この版の既定の形（手本）', '',
             '<!-- このファイルは scripts/upkeep.py が作る。手で直さない（直すのは scripts/upkeep_rules.py と雛形。そのあと `python -X utf8 scripts/upkeep.py defaults --write`）。 -->', '',
             'いまの版（%s %s）の既定の形。すでに使っている人の設定・登録・記憶フォルダを、この手本と見比べて、旧い形だけを直す案にする（`docs/upkeep.md`）。'
             '機械で読む形は `python -X utf8 scripts/upkeep.py schedules --json`。' % (plugin, vault_format.plugin_version()), '',
             '**利用者が自分で変えたもの（手本にも旧い形にも一致しないもの）は直さない。**', '',
             '## 版', '',
             '- プラグイン: %s %s' % (plugin, vault_format.plugin_version()),
             '- 記憶フォルダの形式: %s（`.agent/%s` に記録。変えるときは `scripts/migrate.py` の移行の段）' % (vault_format.FORMAT, vault_format.MARKER), '',
             '## 記憶フォルダの既定の形', '',
             '初回設定（`scripts/setup.py`）が、無いときだけ作る。名前は設定ファイルの「起点ファイルの実名」「テーマ別フォルダの構成」で変えてよい（変えたものは直さない）。', '',
             '- ファイル: ' + '・'.join(files),
             '- フォルダ（それぞれに README.md と、日記には日付の例のファイル）: ' + '・'.join(folders), '',
             '## 新しく作る記憶フォルダの名前', '',
             '- 初回設定が**新しく**作る記憶フォルダの既定の名前は `%s`' % upkeep_rules.VAULT_FOLDER_NAME,
             '- 同じ場所に旧い名前（%s）のフォルダが既にあれば、そのフォルダを使う。既にある記憶フォルダの名前は、変えない・動かさない（直す規則は無い）' % '・'.join('`%s`' % n for n in upkeep_rules.LEGACY_VAULT_FOLDER_NAMES), '',
             '## 設定ファイルの欄・見出し', '',
             '設定ファイル（既定 `settings.md`）の、いまの見出し（`## `）:', '']
    lines += ['- %s' % h for h in _settings_headings()]
    lines += ['', '旧い欄・見出しから、いまの名前へ直す規則（移行の段 `0003-schedule-labels`。値は変えない。新しい名前がすでにあれば直さない）:', '',
              '| 旧い行 | いまの行 | 変えた版 |', '|---|---|---|']
    for rule in upkeep_rules.SETTINGS_RULES:
        lines.append('| %s | %s | %s |' % (_cell(rule['old']), _cell(rule['new']), rule['since']))
    file_rules = upkeep_rules.for_plugin(upkeep_rules.VAULT_FILE_RULES, plugin)
    if file_rules:
        lines += ['', '無いときだけ作るファイル（移行の段 `0004-starter-files`・`0005-project-folders`。既にあるファイルには触らない・上書きしない）:', '',
                  '| id | ファイル | 役割 | 中身 | 足した版 |', '|---|---|---|---|---|']
        for rule in file_rules:
            lines.append('| %s | %s | %s | %s | %s |' % (rule['id'], rule['file'], _cell(rule['role']), _cell(rule['content']), rule['since']))
    schedules = upkeep_rules.for_plugin(upkeep_rules.SCHEDULES, plugin)
    lines += ['', '## 定期実行の既定', '',
              '依頼文が同じなら、名前が利用者の言葉でも同じ定期実行とみなす（依頼文は後ろに宛先などが続いてよい）。', '',
              '| id | 名前 | 日・時刻 | 依頼文 | 作るプラグイン |', '|---|---|---|---|---|']
    for item in schedules:
        lines.append('| %s | %s | %s | %s | %s |' % (item['id'], _cell(item['name']), _cell(_when(item)), _cell(item['request']), '・'.join(item['plugins'])))
    if not schedules:
        lines.append('| （なし） | | | | |')
    lines += ['', '## 外した定期実行（残っていれば消す案）', '']
    removed = upkeep_rules.for_plugin(upkeep_rules.REMOVED_SCHEDULES, plugin)
    if removed:
        lines += ['| id | 名前 | 依頼文の見分け方 | 外した版 | 理由 |', '|---|---|---|---|---|']
        for item in removed:
            how = ['一字一句 %s' % t for t in item['request_equals']] + ['「%s」を含む' % t for t in item['request_contains']]
            lines.append('| %s | %s | %s | %s | %s |' % (item['id'], _cell('・'.join(item['names'])), _cell(' / '.join(how)), item['removed'], _cell(item['reason'])))
    else:
        lines.append('なし')
    lines += ['', '## 旧い形（一字一句同じときだけ、いまの形に直す案）', '']
    olds = [(item, old) for item in schedules for old in item['old']]
    if olds:
        lines += ['| id | 種類 | 旧い値 | 直した先 | 変えた版 |', '|---|---|---|---|---|']
        for item, old in olds:
            lines.append('| %s | %s | %s | %s | %s |' % (item['id'], OLD_KIND_JA[old['kind']], _cell(old['value']), _cell('消す（このPCの登録）' if item.get('cloud_only') and old['kind'] == 'time' and not old.get('cloud') else item[old['kind']]), old['since']))
    else:
        lines.append('なし')
    lines += ['', '- クラウド: %s' % upkeep_rules.CLOUD_RULE, '- 重複: %s' % upkeep_rules.DUPLICATE_RULE, '- %s' % upkeep_rules.LEAVE_RULE, '']
    return '\n'.join(lines)


def write_defaults(path=None, plugin=None):
    """既定の形（手本）を書く。書いた Path を返す。"""
    path = Path(path) if path else DEFAULTS_PATH
    _write_text(path, defaults_text(plugin))
    return path


# ---- 安全な自動の直し ------------------------------------------------------------------

def _free_name(path):
    if not path.exists():
        return path
    number = 1
    while True:
        candidate = path.with_name('%s.%d' % (path.name, number))
        if not candidate.exists():
            return candidate
        number += 1


def fix_config(dry_run=False, now=None):
    """~/.work-agent の設定ファイルから、外した機能の項目を外す（先に控えを取る）。{'removed': [キー], 'backup': 控えの Path か None}。"""
    result = {'removed': [], 'backup': None}
    keys = tuple(upkeep_rules.CONFIG_REMOVED_KEYS)
    path = work_config.config_path()
    if not keys or not path.is_file():
        return result
    try:
        data = json.loads(path.read_text(encoding='utf-8-sig'))
    except (OSError, ValueError):
        return result
    if not isinstance(data, dict):
        return result
    found = [key for key in keys if key in data]
    result['removed'] = found
    if not found or dry_run:
        return result
    from datetime import datetime
    stamp = (now or datetime.now()).strftime('%Y%m%d-%H%M%S')
    backup = _free_name(path.with_name('%s.bak-%s' % (path.name, stamp)))
    shutil.copyfile(str(path), str(backup))
    result['backup'] = backup
    for key in found:
        del data[key]
    tmp = path.with_name(path.name + '.tmp')
    _write_text(tmp, json.dumps(data, ensure_ascii=False, indent=2) + '\n')
    os.replace(str(tmp), str(path))
    return result


def fix_vault(vault, dry_run=False):
    """記憶フォルダの自動でよい移行の段（確認が要る段は適用しない）。migrate.run の報告をそのまま返す。"""
    import migrate
    return migrate.run(vault, allow_confirm=False, dry_run=dry_run)


def run(vault=None, dry_run=False, now=None):
    """安全な自動の直しを行う。報告の辞書。記憶フォルダが無い（未設定・コネクタ経由）ときは、設定ファイルの分だけ。"""
    report = {'ok': True, 'dry_run': dry_run, 'vault': None, 'vault_steps': {'pending': [], 'applied': [], 'backups': [], 'needs_confirm': []},
              'config': {'removed': [], 'backup': None}, 'message': ''}
    if vault is not None:
        report['vault'] = str(vault)
        done = fix_vault(vault, dry_run)
        report['ok'] = bool(done.get('ok', True))
        steps = report['vault_steps']
        steps['pending'] = [s['id'] for s in done.get('pending', [])]
        steps['applied'] = list(done.get('applied', []))
        steps['backups'] = list(done.get('backups', []))
        steps['needs_confirm'] = [s['id'] for s in done.get('needs_confirm', [])]
        if done.get('message'):
            report['message'] = done['message']
    config = fix_config(dry_run, now)
    report['config'] = {'removed': config['removed'], 'backup': str(config['backup']) if config['backup'] else None}
    return report


def fixed_summary(report):
    """行った直しの短い説明（日本語）。何も直していなければ空。"""
    parts = []
    applied = report['vault_steps']['applied']
    if applied:
        parts.append('記憶フォルダの形（%s。控えは .agent/backups/migrations/）' % '・'.join(applied))
    if report['config']['removed'] and report['config']['backup']:
        parts.append('設定ファイルの旧い項目（%s。控え: %s）' % ('・'.join(report['config']['removed']), Path(report['config']['backup']).name))
    return '・'.join(parts)


# ---- セッション開始（hook.py の部品 upkeep） ---------------------------------------------

def update_notice(old, new, plugin):
    script = Path(__file__).resolve()
    return ('[形の維持] このプラグイン（%s）が %s から %s に更新されました。会話の最初に1回だけ、定期実行の見直しを行うこと。'
            'この版の既定の形（手本）は docs/defaults.md。'
            'アプリが登録済みの定期タスク・自動化の一覧を見せてくれるなら、手本の「定期実行の既定」「外した定期実行」「旧い形」の表（機械で読む形は `python -X utf8 "%s" schedules`）と見比べ、'
            'このプラグインが前に作った旧い形（旧い名前・時刻・依頼文と一字一句同じもの、外した機能の定期実行、同じ依頼文の重複）だけを'
            '1つの一覧にして、利用者へ1回だけ見せ、「はい」をもらってから直す・消す（黙って消さない）。'
            '利用者が自分で変えたものは直さない。直す対象が無いとき・一覧を見られないときは、何も言わずに飛ばす。'
            % (plugin, old or '不明', new, script))


def session_start_text(host=None, source=None):
    """セッション開始の文。安全な自動の直しを静かに行い、版が変わっていれば見直しの指示を1行返す。何もなければ None。例外は出さない。"""
    try:
        return _session_start_text(host, source)
    except Exception:
        return None


def _session_start_text(host, source):
    if not enabled():
        return None
    import memory_boot
    state, vault = memory_boot.setup_state()
    if state != 'ready':
        return None   # 初回設定の前・フォルダを開けないときは、何もしない（版も記録しない）
    lines = []
    fixed = fixed_summary(run(vault))
    if fixed:
        lines.append('[形の維持] 更新のあとの形に自動で合わせました: %s。' % fixed)
    if host in DESKTOP_HOSTS and source in SOURCES:
        current = vault_format.plugin_version()
        if current != 'unknown':
            seen = seen_version()
            if seen != current:
                try:
                    write_seen(current)
                except OSError:
                    return '\n'.join(lines) or None   # 記録できないときは促さない（毎回促さない）
                lines.append(update_notice(seen, current, plugin_identity.name()))
    return '\n'.join(lines) or None


# ---- コマンド ---------------------------------------------------------------------------

def render(report, out):
    steps = report['vault_steps']
    if report['vault']:
        out('記憶フォルダ: %s' % report['vault'])
        shown = steps['pending'] if report['dry_run'] else steps['applied']
        out('  %s: %s' % ('予定の移行の段' if report['dry_run'] else '適用した移行の段', '・'.join(shown) or 'なし'))
        for path in steps['backups']:
            out('  控え: %s' % path)
        if steps['needs_confirm']:
            out('  確認が要る段（scripts/migrate.py --yes）: %s' % '・'.join(steps['needs_confirm']))
    config = report['config']
    if config['removed']:
        out('設定ファイルの旧い項目: %s%s' % ('・'.join(config['removed']), '（控え: %s）' % config['backup'] if config['backup'] else ''))
    if not (steps['applied'] or steps['pending'] or config['removed']):
        out(report['message'] or '直すものはありません。')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('command', nargs='?', default='check', choices=('check', 'schedules', 'defaults', 'mark-seen'))
    parser.add_argument('--vault', help='記憶フォルダ（省略すると設定から）')
    parser.add_argument('--json', action='store_true', help='結果を JSON で表示する')
    parser.add_argument('--dry-run', action='store_true', help='予定を表示するだけで、何も書かない')
    parser.add_argument('--registered', metavar='FILE', help='schedules: 登録済みの一覧（JSON の配列。name・request・time。- は標準入力）と照らして、直す案を出す')
    parser.add_argument('--write', action='store_true', help='defaults: docs/defaults.md を更新する')
    parser.add_argument('--out', metavar='FILE', help='defaults: 書き出す場所（--write と同じ。docs/defaults.md の代わり）')
    parser.add_argument('--lang', default='ja', help='schedules の名前の言語（docs/scheduling.md の表の列。既定 ja）')
    args = parser.parse_args(argv)
    work_config.friendly_errors()
    if args.command == 'schedules' and args.registered:
        try:
            raw = sys.stdin.read() if args.registered == '-' else Path(args.registered).read_text(encoding='utf-8-sig')
            registered = json.loads(raw)
            if not isinstance(registered, list):
                raise ValueError('JSON の配列ではありません')
        except (OSError, ValueError) as error:
            sys.stderr.write('登録済みの一覧を読めません: %s\n' % error)
            return 1
        proposals = propose(registered)
        if args.json:
            print(json.dumps({'proposals': proposals}, ensure_ascii=False, indent=2))
        else:
            render_proposals(proposals, print)
        return 0
    if args.command == 'schedules':
        report = schedules_report(lang=args.lang)
        if args.json:
            print(json.dumps(report, ensure_ascii=False, indent=2))
        else:
            render_schedules(report, print)
        return 0
    if args.command == 'defaults':
        if args.write or args.out:
            print('書きました: %s' % write_defaults(args.out))
        else:
            sys.stdout.write(defaults_text())
        return 0
    if args.command == 'mark-seen':
        write_seen()
        print('いまの版（%s）を見た版として記録しました。' % vault_format.plugin_version())
        return 0
    import vault_tools
    root, reason = vault_tools.resolve_vault(args.vault)
    if root is None and args.vault:
        sys.stderr.write(reason + '\n')
        return 1
    report = run(root, dry_run=args.dry_run)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        render(report, print)
    return 0 if report['ok'] else 1


if __name__ == '__main__':
    sys.exit(main())
