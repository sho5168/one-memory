"""使い始めの点検（doctor）。入れた状態と設定が正しいかを、✓/✗ と直し方で表示する。

    python3 -X utf8 scripts/doctor.py          # 点検して表示する
    python3 -X utf8 scripts/doctor.py --json   # 結果を JSON で表示する
    python3 -X utf8 scripts/doctor.py --host antigravity   # 入口を指定する（claude-code / antigravity / codex / cursor。既定は設定の host）

- 必須の点検がすべて通れば終了コード 0、1つでも落ちれば 1。任意の点検は終了コードに影響しない。
- 何も書き換えない。記憶フォルダの中身は、ファイルがあるかだけを見る。
- 設定ファイルの場所は ~/.work-agent/config.json（環境変数 WORK_AGENT_CONFIG で変えられる）。
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import legacy_autoload
import memory_hooks
import plugin_identity
import vault_format
import vault_names
import vault_settings
import work_config
import work_host

ROOT = Path(__file__).resolve().parent.parent
NAME = plugin_identity.name()                       # このスクリプトを入れているプラグインの名前（plugin.json から読む）
PLUGIN_ID = plugin_identity.plugin_id()
ACCEPTED_NAMES = (NAME,) + tuple(plugin_identity.LEGACY.get(NAME, ()))   # Codex の一覧は <名前>@<マーケットプレイス名> なので、名前＋@ で見る
ACCEPTED_IDS = plugin_identity.accepted_ids()       # 旧名で入っていれば入っているとみなす（one-memory の agent-memory-dreaming など）
REPO = plugin_identity.repo() or ('sho5168/' + NAME)
MIN_PYTHON = (3, 9)
SETUP_COMMAND = 'python3 -X utf8 "%s"' % (ROOT / 'scripts' / 'setup.py')


def item(key, label, ok, detail='', hint='', required=True):
    return {'key': key, 'label': label, 'ok': bool(ok), 'required': required, 'detail': detail, 'hint': '' if ok else hint}


def check_python():
    version = sys.version_info
    text = '%d.%d.%d' % (version[0], version[1], version[2])
    return item('python', 'Python %d.%d 以上' % MIN_PYTHON, tuple(version[:2]) >= MIN_PYTHON, text,
                'Python %d.%d 以上を入れる（https://www.python.org/downloads/）' % MIN_PYTHON)


def run_quiet(command, timeout=30):
    try:
        done = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout)
    except (OSError, subprocess.SubprocessError):
        return None
    return done


def check_claude():
    path = shutil.which('claude')
    return item('claude', 'Claude Code（claude コマンド）', path, path or '',
                'Claude Code を入れる（https://docs.claude.com/ja/docs/claude-code/setup ）。入れたあと、新しい端末を開く')


def installed_plugin(claude_path):
    """入っているプラグインの情報 {version, path}。claude が無い・入っていないときは None。"""
    if not claude_path:
        return None
    done = run_quiet([claude_path, 'plugin', 'list', '--json'])
    if done is None or done.returncode != 0:
        return None
    try:
        data = json.loads(done.stdout.decode('utf-8', 'replace'))
    except ValueError:
        return None
    for entry in data if isinstance(data, list) else []:
        if isinstance(entry, dict) and entry.get('id') in ACCEPTED_IDS:
            return {'version': str(entry.get('version') or ''), 'path': str(entry.get('readFromFolder') or entry.get('installPath') or ''),
                    'enabled': entry.get('enabled') is not False}
    return None


def check_plugin(claude_path):
    if not claude_path:
        return item('plugin', 'プラグインが入っている', False, '', 'Claude Code を入れてから、install.sh（Windows は install.ps1）を実行する')
    info = installed_plugin(claude_path)
    if info is None:
        return item('plugin', 'プラグインが入っている', False, '',
                    'claude plugin marketplace add %s && claude plugin install %s' % (REPO, PLUGIN_ID))
    if not info['enabled']:
        return item('plugin', 'プラグインが入っている', False, 'v%s（無効）' % info['version'], 'claude plugin enable %s' % PLUGIN_ID)
    return item('plugin', 'プラグインが入っている', True, 'v%s' % info['version'])


def check_config():
    path = work_config.config_path()
    if not path.is_file():
        return item('config', '設定ファイル', False, str(path), '初回設定を行う: ' + SETUP_COMMAND)
    try:
        data = json.loads(path.read_text(encoding='utf-8-sig'))
        if not isinstance(data, dict):
            raise ValueError('not an object')
    except (OSError, ValueError):
        return item('config', '設定ファイル', False, str(path), 'JSON として読めない。直すか、消して初回設定をやり直す: ' + SETUP_COMMAND)
    return item('config', '設定ファイル', True, str(path))


def vault_dir():
    """(モード, 記憶フォルダまたは None, 説明)。モードは local / connector / none。"""
    env = (os.environ.get('WORK_AGENT_VAULT') or '').strip()
    if env:
        return 'local', Path(env).expanduser(), '環境変数 WORK_AGENT_VAULT'
    configured = work_config.load().get('vault')
    if isinstance(configured, str) and configured.strip():
        return 'local', Path(configured).expanduser(), ''
    if work_config.vault_access() == 'connector':
        return 'connector', None, work_config.vault_hint()
    return 'none', None, ''


def check_vault():
    mode, vault, note = vault_dir()
    if mode == 'connector':
        return item('vault', '記憶フォルダ（コネクタ経由）', True, note or '場所の説明が未設定（vault_hint）')
    if mode == 'none':
        return item('vault', '記憶フォルダの場所が決まっている', False, '', '初回設定を行う: ' + SETUP_COMMAND)
    if not vault.is_dir():
        return item('vault', '記憶フォルダが開ける', False, str(vault),
                    '同期フォルダなら同期が終わっているか確認する。場所を変えるなら設定ファイルの "vault" を直す')
    return item('vault', '記憶フォルダが開ける', True, str(vault))


def check_format():
    """記憶フォルダの形式の印（.agent/format.json）の状態。新しい形式は読むだけになるので、プラグインの更新を案内する。"""
    label = '記憶フォルダの形式'
    mode, vault, _ = vault_dir()
    if mode == 'connector':
        return item('format', label, True, 'コネクタ経由のため、ここでは確認しない', required=False)
    if mode == 'none' or not vault.is_dir():
        return item('format', label, True, '記憶フォルダが開けないため確認しない', required=False)
    state = vault_format.status(vault)
    detail = '%s（プラグインは形式 %d）' % (vault_format.describe(state), vault_format.FORMAT)
    if state == vault_format.NEWER:
        return item('format', label, False, detail, 'プラグインを更新する（新しい形式の記憶フォルダには書き込まない）')
    if state in (vault_format.LEGACY, vault_format.OLDER):
        return item('format', label, False, detail, 'python -X utf8 scripts/migrate.py で移行する（セッション開始でも自動で行う。控えを取る）', required=False)
    if state == vault_format.UNREADABLE:
        return item('format', label, False, detail, '.agent/format.json を直すか、別の場所へ動かす（消さずに）', required=False)
    return item('format', label, True, detail, required=False)


def check_boot():
    """記憶フォルダの .agent/boot.md（フックの無い入口 claude.ai・スマホが最初に読む）の有無と古さ。"""
    mode, vault, _ = vault_dir()
    if mode == 'connector':
        return item('boot', 'boot.md（スマホ・ブラウザ版の入口）', True, 'コネクタ経由のため、ここでは確認しない', required=False)
    if mode == 'none' or not vault.is_dir():
        return item('boot', 'boot.md（スマホ・ブラウザ版の入口）', True, '記憶フォルダが開けないため確認しない', required=False)
    import memory_boot
    state, note = memory_boot.boot_status(vault)
    label = 'boot.md（スマホ・ブラウザ版の入口）'
    if state == 'missing':
        return item('boot', label, False, '無い', 'python -X utf8 scripts/memory_boot.py --write-file で作る（または「記憶を整理して」と頼む）', required=False)
    if state == 'stale':
        return item('boot', label, False, '古い（%s）' % note, 'python -X utf8 scripts/memory_boot.py --write-file で作り直す', required=False)
    return item('boot', label, True, '手書き版（上書きしない）' if state == 'manual' else '', required=False)


def check_skill_descriptions():
    """SKILL.md の説明文に XML タグ風の記述（山かっこ）があると、claude.ai の検証が通らない。"""
    bad = []
    for path in sorted((ROOT / 'skills').glob('*/SKILL.md')):
        try:
            head = path.read_text(encoding='utf-8-sig').split('\n---', 2)[0]
        except OSError:
            continue
        line = next((l for l in head.splitlines() if l.startswith('description:')), '')
        if '<' in line or '>' in line:
            bad.append(path.parent.name)
    return item('skill_xml', 'スキルの説明文に山かっこが無い（claude.ai の検証）', not bad, ', '.join(bad),
                'SKILL.md の description から < > を外す（例: 「<名前>」→「名前」）', required=False)


def check_starters():
    mode, vault, _ = vault_dir()
    if mode == 'connector':
        return item('starters', '最初のファイル', True, 'コネクタ経由のため、ここでは確認しない（会話の最初に読まれる）')
    if mode == 'none' or not vault.is_dir():
        return item('starters', '最初のファイル（目次・決定ログ・設定・日記）', False, '', '記憶フォルダを決めてから、初回設定を行う: ' + SETUP_COMMAND)
    names = vault_names.load(vault)
    missing = []
    if not (vault / names['index']).is_file():
        missing.append(names['index'])
    if not (vault / names['decisions']).is_file():
        missing.append(names['decisions'])
    if names['settings_file'] is None:
        missing.append('settings.md')
    if not (vault / names['diary']).is_dir():
        missing.append(names['diary'] + '/')
    label = '最初のファイル（目次・決定ログ・設定・日記）'
    if missing:
        return item('starters', label, False, '足りない: ' + '・'.join(missing),
                    '無いものだけ、設定の実名で作られる（既存は上書きしない。先に --dry-run で確認できる）: '
                    + SETUP_COMMAND + ' --vault "%s" --yes' % vault)
    return item('starters', label, True, '・'.join([names['index'], names['decisions'], names['settings_file'].name, names['diary'] + '/']))


def check_storage():
    """記憶フォルダの保存先の区分（設定の「保存先の区分」）と、実際の場所が合っているか。合わないときは警告（必須の点検ではない）。"""
    label = '記憶フォルダの保存先の区分'
    mode, vault, _ = vault_dir()
    if mode != 'local' or not vault.is_dir():
        return item('storage', label, True, 'この PC で開ける記憶フォルダが無いため、ここでは確認しない', required=False)
    settings = vault_settings.load(vault)
    try:
        import storage_roots
        shared = storage_roots.is_shared_location(vault)
    except Exception:
        shared = False
    if shared:   # 確認なしの操作は settings.md が決めるので、ほかの人が書き込める場所は避ける
        return item('storage', label, False, 'チームで共有される場所（SharePoint など）にあります。ほかの人が書き込めると、settings.md を書き換えられます',
                    '記憶フォルダは、自分だけが書き込める場所に置く（共有する人には読み取りだけを許す）', required=False)
    if not settings['class']:
        return item('storage', label, True, '設定の「保存先の区分」は未設定（設定の「機密の扱い」に書くと、置き場所を点検できる）', required=False)
    warning = vault_settings.storage_warning(vault, settings)
    if warning:
        return item('storage', label, False, warning, '会社の保存先（会社の OneDrive など）へ記憶フォルダを移すか、設定ファイルの「保存先の区分」を見直す', required=False)
    return item('storage', label, True, {vault_settings.COMPANY: '会社のクラウド（設定どおり）', vault_settings.PERSONAL: 'このPC（設定どおり）'}[settings['class']], required=False)


def check_hooks():
    label = 'フック（SessionStart）が正しい JSON を返す'
    payload = json.dumps({'hook_event_name': 'SessionStart', 'session_id': 'doctor', 'source': 'startup'}).encode('utf-8')
    env = dict(os.environ)
    env['PYTHONUTF8'] = '1'
    env.pop('WORK_AGENT_MEMORY_BOOT', None)
    try:
        done = subprocess.run([sys.executable, '-X', 'utf8', str(ROOT / 'scripts' / 'hook.py'), 'session-start', '--host', 'claude-code'], input=payload,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env, timeout=20)
        out = json.loads(done.stdout.decode('utf-8'))
        special = out['hookSpecificOutput']
        ok = special['hookEventName'] == 'SessionStart' and isinstance(special['additionalContext'], str) and special['additionalContext']
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError):
        ok = False
    if not ok:
        return item('hooks', label, False, '', 'scripts/hook.py session-start が動かない。Python のバージョンと、プラグインの入れ直しを試す')
    return item('hooks', label, True, 'additionalContext %d 文字' % len(special['additionalContext']))


AUTOLOAD_FIX = ('以前の登録が壊れている。外すなら（外しても、プラグインのフックが読み込む）: ' + 'python3 -X utf8 "%s" --claude-autoload off' % (ROOT / 'scripts' / 'setup.py')
                + '（python3 が無い PC では python か py -3 で実行する）')
VERSION_PROBE = 'import sys; print(sys.version_info[0] * 100 + sys.version_info[1])'
SEGMENT = re.compile(r'^(?:\w+="(?:[^"\\]|\\.)*"\s+)?(?P<exe>"(?:[^"\\]|\\.)+"|py -3|\S+)\s+-X\s+utf8\s+(?P<script>"(?:[^"\\]|\\.)+")')


def hook_shell():
    """登録されたコマンド（bash の書き方）を実行できるシェル。無ければ None。Windows は Git for Windows の bash（WSL の bash は別のフォルダの見え方なので使わない）。"""
    candidates = [shutil.which('bash'), shutil.which('sh')]
    if os.name == 'nt':
        candidates = [c for c in candidates if c and 'system32' not in c.replace('\\', '/').lower()]
        for base in (os.environ.get('ProgramFiles'), os.environ.get('ProgramFiles(x86)'), os.environ.get('LocalAppData')):
            if base:
                candidates.append(os.path.join(base, 'Git', 'bin', 'bash.exe'))
    for candidate in candidates:
        if candidate and os.path.isfile(candidate):
            return candidate
    return None


def _unquote(text):
    """legacy_autoload.shell_quote で付けた二重引用符と、その中の \\ の打ち消しを外す。"""
    if len(text) >= 2 and text[0] == text[-1] == '"':
        return re.sub(r'\\(.)', r'\1', text[1:-1])
    return text


_QUOTED = r'"(?:[^"\\$`\r\n]|\\[\\"$`])*"'   # legacy_autoload.shell_quote の形（\ " $ ` は \ で打ち消してある）。シェルが展開・実行する文字を含まない
_WORD = re.compile(r'^(?:WORK_AGENT_ROOT=%s )?(?:%s|py -3|python3|python) -X utf8 %s 2>/dev/null$' % (_QUOTED, _QUOTED, _QUOTED))
_PYTHON_NAME = re.compile(r'^(?:pythonw?[0-9.]*|py)(?:\.exe)?$', re.I)


def expected_autoload_command(command):
    """登録されたコマンドが、legacy_autoload.autoload_command が作る形（「Python -X utf8 "boot.py" 2>/dev/null」を ' || ' でつなぎ、最後が true）そのものか。
    Python の名前（python*・py）と起動用ファイル名（boot.py）も確かめる。ちがうものは、実行しない（シェルにも Python にも渡さない）。"""
    if not isinstance(command, str) or '\n' in command or '\r' in command:
        return False
    parts = command.split(' || ')
    if len(parts) < 2 or parts[-1] != 'true':
        return False
    for part in parts[:-1]:
        if not _WORD.match(part):
            return False
        found = SEGMENT.match(part)
        if not found:
            return False
        exe = _unquote(found.group('exe'))
        if exe != 'py -3' and not _PYTHON_NAME.match(exe.replace('\\', '/').rsplit('/', 1)[-1]):
            return False
        if _unquote(found.group('script')).replace('\\', '/').rsplit('/', 1)[-1] != 'boot.py':
            return False
    return True


def inspect_command(command):
    """登録されたコマンドの中の Python と起動役を調べる。(動く Python の名前のリスト, 問題の文)。
    想定の形（expected_autoload_command）でなければ何も実行しない。想定どおりのときだけ、登録された Python を「版を表示するだけ」の -c で実行する
    （起動役 boot.py は、ここでは実行しない）。"""
    working, problems, scripts = [], [], set()
    if not expected_autoload_command(command):
        return working, ['登録されたコマンドが、このプラグインが作る形ではないので、実行せずに止めました']
    for part in command.split(' || '):
        found = SEGMENT.match(part.strip())
        if not found:
            continue
        scripts.add(_unquote(found.group('script')))
        exe = _unquote(found.group('exe'))
        argv = ['py', '-3'] if exe == 'py -3' else [exe]
        looks_like_path = '/' in exe or '\\' in exe
        if looks_like_path and not os.path.isfile(exe):
            problems.append('登録された Python が見つかりません（%s）。Python を入れ直した・移した可能性があります' % exe)
            continue
        if not looks_like_path and not shutil.which(argv[0]):
            continue
        done = run_quiet(argv + ['-c', VERSION_PROBE], timeout=15)
        try:
            version = int(done.stdout.decode('utf-8', 'replace').strip()) if done is not None and done.returncode == 0 else 0
        except ValueError:
            version = 0
        if version >= MIN_PYTHON[0] * 100 + MIN_PYTHON[1]:
            working.append(exe)
        elif looks_like_path:
            problems.append('登録された Python が動きません（%s）' % exe)
    for script in scripts:
        if not os.path.isfile(script):
            problems.append('自動読み込みの起動用ファイルがありません（%s）' % script)
    return working, problems


def check_autoload(config_dir=None):
    """登録された自動読み込みのコマンド文字列そのものを調べる（Claude Code のとき）。登録が無ければ「未登録」で通す。登録されているのに動かないときは ✗。"""
    label = '会話の始めの自動読み込み（Claude Code）'
    try:
        command = legacy_autoload.registered_autoload_command(config_dir)
    except legacy_autoload.SetupError as error:
        return item('autoload', label, True, 'Claude の設定ファイルを読めないので確認できない（%s）' % error, required=False)
    if command is None:
        if (ROOT / 'hooks' / 'hooks.json').is_file():
            return item('autoload', label, True, 'プラグインのフック（hooks/hooks.json）が会話の始めに読み込む。個別の登録は要らない（初回設定の前は、設定の案内が入る）', required=False)
        return item('autoload', label, True, '未登録（登録しなくても、会話の始めにエージェントが記憶フォルダを読む）', required=False)
    working, problems = inspect_command(command)
    if not expected_autoload_command(command):   # 想定の形でないコマンドは、シェルにも Python にも渡さない
        return item('autoload', label, False, '、'.join(problems), AUTOLOAD_FIX)
    shell = hook_shell()
    if shell:
        payload = json.dumps({'hook_event_name': 'SessionStart', 'session_id': 'doctor', 'source': 'startup'}).encode('utf-8')
        env = dict(os.environ)
        env['PYTHONUTF8'] = '1'
        env.pop('WORK_AGENT_MEMORY_BOOT', None)
        env['WORK_AGENT_FORCE_LAUNCHER'] = '1'  # 起動役は、プラグインのフックがあると黙る。ここは古い登録が動くかだけを見る
        try:
            done = subprocess.run([shell, '-c', command], input=payload, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env, timeout=30)
            out = json.loads(done.stdout.decode('utf-8'))
            text = out['hookSpecificOutput']['additionalContext']
            if isinstance(text, str) and text:
                return item('autoload', label, True, '登録されたコマンドを実際に実行して、記憶の要点が入ることを確認した（%d 文字）' % len(text))
        except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError):
            pass
        reason = '、'.join(problems) if problems else (
            '登録されたコマンドを実行しても、記憶の要点が出ません（プラグインの場所が見つからない・Python が動かない可能性があります）')
        return item('autoload', label, False, reason, AUTOLOAD_FIX)
    if working and not problems:
        return item('autoload', label, True, '登録された Python は動く（%s）。コマンド自体の実行は、この PC では確認できない（bash が見つからない）' % working[0])
    if not working:
        problems.append('登録されたコマンドで使える Python が見つかりません（python3・py・python のどれも動きません）')
    return item('autoload', label, not problems, '、'.join(problems), AUTOLOAD_FIX)


ANTIGRAVITY_PLUGIN_DIR = '~/.gemini/config/plugins/' + NAME
ANTIGRAVITY_FIX = ('agy plugin install https://github.com/%s'
                   '（agy が無ければ git clone https://github.com/%s %s）。入れたあとアプリを開き直す'
                   % (REPO, REPO, ANTIGRAVITY_PLUGIN_DIR))
CODEX_FIX = ('codex plugin marketplace add %s && codex plugin add %s'
             '（アプリなら /plugins から）。入れたあと新しい会話を開く' % (REPO, PLUGIN_ID))


def check_antigravity_plugin():
    label = 'プラグインのフォルダがある（Antigravity）'
    dirs = work_host.plugin_dirs('antigravity')
    for folder in dirs:
        manifest = folder / '.antigravity-plugin' / 'plugin.json'
        if manifest.is_file():
            try:
                version = str(json.loads(manifest.read_text(encoding='utf-8-sig')).get('version') or '')
            except (OSError, ValueError, AttributeError):
                return item('plugin', label, False, str(manifest), 'plugin.json を読めない。入れ直す: ' + ANTIGRAVITY_FIX)
            return item('plugin', label, True, 'v%s  %s' % (version, folder))
    return item('plugin', label, False, '', ANTIGRAVITY_FIX)


CURSOR_PLUGIN_DIR = '~/.cursor/plugins/local/' + NAME
CURSOR_FIX = ('git clone https://github.com/%s %s'
              '（Cursor はまだ公式の一覧に無いので、ローカルのフォルダに置く）。入れたあと Cursor を再起動するか「Developer: Reload Window」を実行する'
              % (REPO, CURSOR_PLUGIN_DIR))


def check_cursor_plugin():
    label = 'プラグインのフォルダがある（Cursor）'
    if not (ROOT / '.cursor-plugin' / 'plugin.json').is_file():
        return item('plugin', label, False, str(ROOT), '.cursor-plugin/plugin.json が無い。入れ直す: ' + CURSOR_FIX)
    for folder in work_host.plugin_dirs('cursor'):
        manifest = folder / '.cursor-plugin' / 'plugin.json'
        if manifest.is_file():
            try:
                version = str(json.loads(manifest.read_text(encoding='utf-8-sig')).get('version') or '')
            except (OSError, ValueError, AttributeError):
                return item('plugin', label, False, str(manifest), 'plugin.json を読めない。入れ直す: ' + CURSOR_FIX)
            return item('plugin', label, True, 'v%s  %s' % (version, folder))
    return item('plugin', label, False, '', CURSOR_FIX)


def check_codex_cli():
    path = shutil.which('codex')
    return item('codex', 'Codex（codex コマンド）', path, path or '',
                'Codex を入れる（https://developers.openai.com/codex ）。入れたあと、新しい端末を開く')


def check_codex_plugin(codex_path):
    label = 'プラグインが入っている（Codex）'
    if not codex_path:
        return item('plugin', label, False, '', 'Codex を入れてから: ' + CODEX_FIX)
    done = run_quiet([codex_path, 'plugin', 'list'])
    text = done.stdout.decode('utf-8', 'replace') if done is not None and done.returncode == 0 else ''
    lines = [l for l in text.splitlines() if any(n + '@' in l for n in ACCEPTED_NAMES)]
    if not lines:
        return item('plugin', label, False, '', CODEX_FIX)
    lowered = lines[0].lower()
    if 'not installed' in lowered or 'available' in lowered and 'installed' not in lowered:
        return item('plugin', label, False, lines[0].strip(), CODEX_FIX)
    return item('plugin', label, True, lines[0].strip())


def check_optional(command, label):
    path = shutil.which(command)
    return item(command, label, path, path or '未インストール（使うときだけ入れる）', '', required=False)


def run_checks(host='claude-code'):
    """点検項目の一覧。外側のプラグインが足す項目（memory_extension.doctor_items）は末尾に付く。"""
    items = list(_run_checks(host))
    error = memory_hooks.load_error()
    if error:   # 差し込み（memory_extension）が壊れていて読めなかった。黙って無効にしない
        items.append(item('extension', '外側のプラグインの差し込み（memory_extension）を読めた', False, error,
                          'scripts/memory_extension.py を直す（setup や memory_boot の import は関数の中で行う。docs/extension.md）', required=False))
    extra = memory_hooks.call('doctor_items', host)
    items += [i for i in (extra or []) if isinstance(i, dict) and 'key' in i and 'ok' in i]
    return items


def _run_checks(host='claude-code'):
    if host == 'antigravity':
        return [
            check_python(),
            check_antigravity_plugin(),
            check_config(),
            check_vault(),
            check_starters(),
            check_boot(),
            check_format(),
            check_skill_descriptions(),
            check_storage(),
            check_optional('agy', 'agy コマンド（任意。無くてもアプリだけで使える）'),
        ]
    if host == 'cursor':
        return [
            check_python(),
            check_cursor_plugin(),
            check_config(),
            check_vault(),
            check_starters(),
            check_boot(),
            check_format(),
            check_skill_descriptions(),
            check_storage(),
        ]
    if host == 'codex':
        codex = shutil.which('codex')
        return [
            check_python(),
            check_codex_cli(),
            check_codex_plugin(codex),
            check_config(),
            check_vault(),
            check_starters(),
            check_boot(),
            check_format(),
            check_skill_descriptions(),
            check_storage(),
        ]
    claude = shutil.which('claude')
    return [
        check_python(),
        check_claude(),
        check_plugin(claude),
        check_config(),
        check_vault(),
        check_starters(),
        check_boot(),
        check_format(),
        check_skill_descriptions(),
        check_storage(),
        check_hooks(),
        check_autoload(),
    ]


def summarize(items):
    failed = [i for i in items if i['required'] and not i['ok']]
    return {'ok': not failed, 'failed': [i['key'] for i in failed], 'items': items}


def render(result, out):
    for i in result['items']:
        mark = '✓' if i['ok'] else ('✗' if i['required'] else '-')
        line = '%s %s' % (mark, i['label'])
        if i['detail']:
            line += '  ' + i['detail']
        out(line)
        if i['hint']:
            out('    → ' + i['hint'])
    out('')
    out('すべて通りました。「設定を始める」か「覚えて: 〜」と話しかけてください。' if result['ok'] else
        '直す必要のある項目があります（✗）。直したあと、もう一度 doctor を実行してください。')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--json', action='store_true', help='結果を JSON で表示する')
    parser.add_argument('--host', choices=work_config.HOSTS, help='点検する入口（既定は設定の host。無ければ claude-code）')
    args = parser.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding='utf-8')
        except (AttributeError, ValueError):
            pass
    host = args.host
    if not host:
        try:
            host = work_config.host()
        except ValueError:
            host = 'claude-code'
    result = summarize(run_checks(host))
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        render(result, print)
    return 0 if result['ok'] else 1


if __name__ == '__main__':
    sys.exit(main())
