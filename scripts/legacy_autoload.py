"""0.2.0 より前の、Claude Code の「会話の始めの自動読み込み」の登録（土台）。利用者の settings.json に SessionStart のフックを足す・外す。

いまはプラグインのフック（hooks/hooks.json）が読み込むので、新しく登録する必要はない。ただし、以前の登録が残っている利用者のために、
見つける・外す・（任意で）登録し直す道具を残している。setup.py から切り出したもので、setup.py の `--claude-autoload on|off` と
doctor.py の点検が使う。これまでの名前（setup.autoload_status など）も setup.py から使える。
- 設定ファイルが読めない・形が想定と違うときは、触らずに SetupError で止まる
- 書く前に、設定ファイルの控え（settings.json.bak）を1度だけ取る
"""
import json
import os
import re
import shutil
import sys
from pathlib import Path

import plugin_identity
from starters import SetupError

ROOT = Path(__file__).resolve().parent.parent
LAUNCHER_SOURCE = ROOT / 'scripts' / 'boot_launcher.py'
AUTOLOAD_DIR_NAME = plugin_identity.name()                                  # 旧方式の登録先のフォルダ名（プラグインの名前）
OLD_AUTOLOAD_DIR_NAMES = plugin_identity.LEGACY.get(AUTOLOAD_DIR_NAME, ())   # 旧名（one-memory の agent-memory-dreaming）。既存の登録を見分けて新しい名前に置き換える
AUTOLOAD_FILE_NAME = 'boot.py'


def claude_config_dir():
    env = os.environ.get('CLAUDE_CONFIG_DIR')
    return Path(env) if env else Path.home() / '.claude'


def autoload_paths(config_dir=None):
    base = Path(config_dir) if config_dir else claude_config_dir()
    return base / 'settings.json', base / AUTOLOAD_DIR_NAME / AUTOLOAD_FILE_NAME


def plugin_findable_by_launcher(config_dir=None, root=None):
    """起動役（boot_launcher.py）が、このプラグインを自力で見つけられる場所か。
    Claude のプラグインのキャッシュか、マーケットプレイスの下なら True。クローンやリンクで入れた（方法B など）ときは False。"""
    base = (Path(config_dir) if config_dir else claude_config_dir()) / 'plugins'
    target = Path(root or ROOT).resolve()
    for sub in ('cache', 'marketplaces'):
        try:
            target.relative_to((base / sub).resolve())
            return True
        except ValueError:
            continue
    return False


def usable_python(executable=None):
    """フックに埋め込む Python の絶対パス（/ 区切り）。実在しない・Windows の Microsoft Store の「別名」（本物ではない）なら None。"""
    exe = executable if executable is not None else sys.executable
    if not exe:
        return None
    try:
        path = Path(exe)
        if not path.is_file():
            return None
    except OSError:
        return None
    lowered = str(path).replace('\\', '/').lower()
    if '/windowsapps/' in lowered and 'pythonsoftwarefoundation' not in lowered:
        return None
    return path.as_posix()


def shell_quote(text):
    """bash の二重引用符の中で、そのままの文字として読まれるようにした文字列（\\ \" $ ` は \\ で打ち消す）。両端の " は付ける。"""
    return '"%s"' % re.sub(r'([\\"$`])', r'\\\1', str(text))


def autoload_command(script, root=None, python_exe=None):
    """Windows（Git for Windows の bash）でも通るよう、区切りは / にして二重引用符で囲む（空白・日本語のフォルダ名でも通る）。
    使う Python は、この設定を行っている Python の絶対パスを先頭に埋め込み、だめなら py -3・python3・python の順に試す
    （`py` だけが入っている PC・Microsoft Store の別名だけがある PC でも、何も起きないまま終わらない）。
    root を渡すと、起動役にプラグインの場所を環境変数 WORK_AGENT_ROOT で教える（キャッシュの外に入れたとき用）。"""
    quoted = shell_quote(Path(script).as_posix())
    prefix = 'WORK_AGENT_ROOT=%s ' % shell_quote(Path(root).as_posix()) if root else ''
    interpreters = []
    exe = usable_python(python_exe)
    if exe:
        interpreters.append(shell_quote(exe))
    interpreters.extend(['python3', 'py -3', 'python'])
    parts = ['%s%s -X utf8 %s 2>/dev/null' % (prefix, name, quoted) for name in interpreters]
    return ' || '.join(parts + ['true'])


def is_autoload_command(command):
    text = str(command).replace('\\', '/')
    return any(d + '/' + AUTOLOAD_FILE_NAME in text for d in (AUTOLOAD_DIR_NAME,) + tuple(OLD_AUTOLOAD_DIR_NAMES))


def _remove_old_launcher(config_dir=None):
    base = Path(config_dir) if config_dir else claude_config_dir()
    for name in OLD_AUTOLOAD_DIR_NAMES:
        old = base / name / AUTOLOAD_FILE_NAME
        if old.is_file():
            try:
                old.unlink()
                old.parent.rmdir()
            except OSError:
                pass


def _read_settings(path):
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding='utf-8-sig'))
    except (OSError, ValueError) as error:
        raise SetupError('Claude の設定ファイルを読めないので、触らずに止めました: %s（%s）' % (path, error))
    if not isinstance(data, dict):
        raise SetupError('Claude の設定ファイルの形が想定と違うので、触らずに止めました: %s' % path)
    return data


def _write_settings(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    backup = path.with_name(path.name + '.bak')
    if path.exists() and not backup.exists():
        shutil.copy2(str(path), str(backup))
    tmp = path.with_name(path.name + '.tmp')
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    os.replace(str(tmp), str(path))


def _our_hooks(groups):
    """SessionStart のグループの中の、このプラグインのフック [(グループ, フック)]。"""
    found = []
    for group in groups:
        if isinstance(group, dict) and isinstance(group.get('hooks'), list):
            for hook in group['hooks']:
                if isinstance(hook, dict) and is_autoload_command(hook.get('command', '')):
                    found.append((group, hook))
    return found


def registered_autoload_command(config_dir=None):
    """登録されているフックのコマンド文字列。登録が無ければ None。設定ファイルを読めないときは SetupError。"""
    settings, _ = autoload_paths(config_dir)
    data = _read_settings(settings)
    hooks = data.get('hooks')
    groups = hooks.get('SessionStart') if isinstance(hooks, dict) else None
    found = _our_hooks(groups) if isinstance(groups, list) else []
    return str(found[0][1].get('command', '')) if found else None


def autoload_status(config_dir=None):
    """登録されているか（True/False）。設定ファイルが読めないときは None。"""
    settings, _ = autoload_paths(config_dir)
    try:
        data = _read_settings(settings)
    except SetupError:
        return None
    hooks = data.get('hooks')
    groups = hooks.get('SessionStart') if isinstance(hooks, dict) else None
    return bool(isinstance(groups, list) and _our_hooks(groups))


def enable_autoload(config_dir=None, out=print):
    settings, script = autoload_paths(config_dir)
    if not LAUNCHER_SOURCE.is_file():
        raise SetupError('起動役が見つかりません: %s' % LAUNCHER_SOURCE)
    data = _read_settings(settings)
    hooks = data.setdefault('hooks', {})
    if not isinstance(hooks, dict):
        raise SetupError('Claude の設定ファイルの hooks の形が想定と違うので、触らずに止めました: %s' % settings)
    groups = hooks.setdefault('SessionStart', [])
    if not isinstance(groups, list):
        raise SetupError('Claude の設定ファイルの hooks.SessionStart の形が想定と違うので、触らずに止めました: %s' % settings)
    script.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(str(LAUNCHER_SOURCE), str(script))
    command = autoload_command(script, None if plugin_findable_by_launcher(config_dir) else ROOT)
    ours = _our_hooks(groups)
    if ours:
        for _, hook in ours:
            hook['command'] = command
            hook['type'] = 'command'
            hook['timeout'] = 5
        for group, hook in ours[1:]:  # 重複は1件にする
            group['hooks'].remove(hook)
        groups[:] = [g for g in groups if not (isinstance(g, dict) and g.get('hooks') == [])]
    else:
        groups.append({'hooks': [{'type': 'command', 'command': command, 'timeout': 5}]})
    _write_settings(settings, data)
    _remove_old_launcher(config_dir)
    out('会話の始めに記憶フォルダの要点を自動で読み込む設定を登録しました（Claude Code。新しい会話から効きます）: %s' % settings)
    return script


def disable_autoload(config_dir=None, out=print):
    settings, script = autoload_paths(config_dir)
    removed = False
    if settings.exists():
        data = _read_settings(settings)
        hooks = data.get('hooks')
        groups = hooks.get('SessionStart') if isinstance(hooks, dict) else None
        if isinstance(groups, list):
            for group, hook in _our_hooks(groups):
                group['hooks'].remove(hook)
                removed = True
            groups[:] = [g for g in groups if not (isinstance(g, dict) and g.get('hooks') == [])]
            if not groups:
                del hooks['SessionStart']
            if not hooks:
                del data['hooks']
        if removed:
            _write_settings(settings, data)
    if script.is_file():
        script.unlink()
        try:
            script.parent.rmdir()
        except OSError:
            pass
    _remove_old_launcher(config_dir)
    out('自動読み込みの登録を外しました: %s' % settings if removed else '自動読み込みは登録されていませんでした')
    return removed
