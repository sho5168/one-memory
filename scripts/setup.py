"""初回設定: 記憶フォルダ（記憶と設定を置くフォルダ）の場所を利用者が選び、設定ファイルと最初のファイルを作る。

    python -X utf8 scripts/setup.py                       # 対話で行う（見つかった場所の一覧から、利用者が選ぶ）
    python -X utf8 scripts/setup.py --vault PATH --host claude-code --yes   # 対話なし
    python -X utf8 scripts/setup.py --connector "Google Drive の AgentMemory/" --yes   # コネクタ経由の記憶フォルダを設定に書く
    python -X utf8 scripts/setup.py --vault PATH --dry-run   # 何も書かず、作る予定だけを表示する
    python -X utf8 scripts/setup.py --claude-autoload on    # （0.2.0 以降は何もしない。プラグインのフック hooks/hooks.json が読み込む）旧い方式（利用者の settings.json への登録）用
    python -X utf8 scripts/setup.py --claude-autoload off   # 旧い方式で登録したものを外す（やめるとき・移るとき）
    python -X utf8 scripts/setup.py self-test             # 一時フォルダでの自己点検

- 記憶フォルダの場所は利用者が決める。見つかった同期フォルダとこのPCの中のフォルダを、それぞれ何かを書いて中立に並べ、番号か好きなパスで選んでもらう（おすすめ・自動の選択はしない。--yes だけでは場所を選ばず、--vault PATH を求めて止まる）。
  会社の OneDrive・個人の OneDrive・iCloud・Google ドライブ・Dropbox・このPCの中だけ、のどれにするかは利用者の環境しだい。同期フォルダなら、別の PC・クラウドのコネクタからも同じ記憶を使える。
- 設定ファイルは ~/.work-agent/config.json（環境変数 WORK_AGENT_CONFIG があればその場所）。examples/config.example.json をもとにする。
- 記憶フォルダに既に中身があるときは「既存の記憶フォルダ」として、設定ファイルの実名（起点ファイルの実名・テーマ別フォルダの構成）に従い、足りないものだけ作る。--dry-run で作る予定だけを見られる。
- 台帳（ledger/。端末ごとの追記だけのファイル。複数のPCで同期フォルダを使うときの、同期の競合よけ）: 新しい記憶フォルダには作る。
  既存の記憶フォルダには作らない（今までどおり動く）。`--ledger on` で作れる（既存のフォルダにも）。`--ledger off` で、新しいフォルダにも作らない。
- templates/ の雛形（直下のファイルと diary/・profile/・work/・research/・archive/ の README）は、記憶フォルダに無いものだけ作る。既存のファイルは上書きしない。
- --claude-autoload は、旧い方式（0.2.0 より前。利用者の settings.json への登録）のためのもの。いまの自動読み込みはプラグインのフック（hooks/hooks.json）が行うので、on は何もせず、off は旧い登録を外すだけ（記憶フォルダの設定は触らない）。旧い方式の中身は、起動役 scripts/boot_launcher.py を ~/.claude/one-memory/boot.py
  （CLAUDE_CONFIG_DIR があればその下）に写し、利用者の Claude 設定 settings.json の hooks.SessionStart に1件足す。何度実行しても1件のまま、
  他の設定は変えない。最初の1回だけ元を settings.json.bak に残す。off で外す。
  プラグインをキャッシュの外（クローン・シンボリックリンク）に入れているときは、起動役が探せないので、フックに WORK_AGENT_ROOT=<プラグインの場所> を付けて登録していた。
- クラウドドライブのコネクタだけで記憶フォルダを扱う環境（フォルダを直接開けない）では、このスクリプトではなく setup 手順書に従う。
"""
import argparse
import json
import os
import re
import shutil
import sys
import tempfile
from datetime import date, datetime
from pathlib import Path

import memory_hooks
import plugin_identity
import storage_roots
import vault_format
import vault_names
import work_config

ROOT = Path(__file__).resolve().parent.parent
TEMPLATES = ROOT / 'templates'
EXAMPLE_CONFIG = ROOT / 'examples' / 'config.example.json'

# 記憶フォルダの直下に置く雛形（雛形の名前, 記憶フォルダでの名前）。設定ファイルは、旧名の 設定.md が既にあれば作らない。
STARTER_FILES = [('index.md', 'index.md'), ('decisions.md', 'decisions.md'), ('review-notes.md', 'review-notes.md'),
                 ('GOAL.md', 'GOAL.md'), ('settings.md', 'settings.md')]
SETTINGS_NAMES = ('settings.md', '設定.md')

# 記憶フォルダの中に作るフォルダ（templates/folders/<名前>/README.md が雛形）
STARTER_FOLDERS = ('diary', 'profile', 'work', 'research', 'archive')
DEFAULT_THEMES = vault_names.DEFAULT_THEME_FOLDERS
VAULT_FOLDER_NAME = memory_hooks.get('VAULT_FOLDER_NAME') or 'AgentMemory'   # 外側のプラグインが決めてよい（memory_extension.VAULT_FOLDER_NAME）
LEDGER_TEMPLATE = 'ledger'   # 台帳フォルダの README の雛形（フォルダの実名は設定の「台帳フォルダ」）


def sync_roots(home=None, windows_drives=None):
    """見つかった同期フォルダ [(ラベル, フォルダ)]。会社のものが先（storage_roots）。"""
    return [(item['label'], item['path']) for item in storage_roots.find_roots(home, windows_drives)]


def vault_candidates(home=None, windows_drives=None, work_pc=None):
    """記憶フォルダの候補 [(説明, パス)]。見つかった同期フォルダを、それぞれが何かを平易に書いて並べ、最後にこのPCの中のフォルダ。
    どれかをおすすめ・先に選んでおくことはしない（選ぶのは利用者）。work_pc は互換のため受け取るだけ。"""
    home = Path(home) if home else Path.home()
    roots = storage_roots.find_roots(home, windows_drives)
    documents = home / 'Documents'
    local = documents / VAULT_FOLDER_NAME if documents.is_dir() else home / VAULT_FOLDER_NAME
    kind, label = storage_roots.classify_path(local, home, windows_drives)
    if kind == storage_roots.LOCAL:
        local_label = 'このPCの中だけ（ほかのPCとは共有されません）'
    else:
        local_label = '%sの中の Documents' % label
    items = [(r['label'], r['path'] / VAULT_FOLDER_NAME) for r in roots]
    if not any(path == local for _, path in items):
        items.append((local_label, local))
    return items


def choose_vault_text(input_fn=input, out=print, home=None, work_pc=None):
    """候補を中立に並べ、利用者に番号か好きなパスで選んでもらう。選ばれたパスの文字列を返す。何も選ばれないときは SetupError（おすすめも自動の選択もしない）。"""
    candidates = vault_candidates(home)
    other = len(candidates) + 1
    out('記憶フォルダは、記憶と設定を置くフォルダです。場所は利用者が決めます（あとで変えられます）。')
    out('見つかった場所:')
    for number, (label, path) in enumerate(candidates, 1):
        out('  %d. %s  %s' % (number, path, label))
    out('  %d. 別の場所を入力する' % other)
    for _ in range(3):
        answer = ask('番号か、好きなフォルダのパス: ', input_fn)
        if answer.isdigit() and 1 <= int(answer) <= len(candidates):
            return str(candidates[int(answer) - 1][1])
        if answer.isdigit() and int(answer) == other:
            answer = ask('フォルダのパス: ', input_fn)
        if answer:
            return answer
        out('場所が選ばれていません。番号かパスを入力してください。')
    raise SetupError('記憶フォルダの場所が決まりませんでした。場所を決めてから、もう一度実行してください（--vault PATH でも指定できます）')


class SetupError(ValueError):
    pass


def ask(question, input_fn=input):
    return input_fn(question).strip()


def confirm(question, assume_yes=False, input_fn=input):
    if assume_yes:
        return True
    return ask(question + ' [y/N] ', input_fn).lower() in ('y', 'yes', 'はい', 'ｙ')


def read_config(path):
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding='utf-8-sig'))
    except (OSError, ValueError):
        raise SetupError('設定ファイルを読めません（壊れている可能性があります）: %s。直すか、別の場所を WORK_AGENT_CONFIG で指定してください' % path)
    if not isinstance(data, dict):
        raise SetupError('設定ファイルが JSON のオブジェクトではありません: %s' % path)
    return data


def prepare_vault(vault, assume_yes=False, input_fn=input):
    """記憶フォルダを確認し、無ければ確認のうえ作る。作った・既にあったを返す。"""
    if vault.exists() and not vault.is_dir():
        raise SetupError('フォルダではありません: %s' % vault)
    if vault.is_dir():
        return False
    if not confirm('フォルダが無いので作ります。よいですか: %s' % vault, assume_yes, input_fn):
        raise SetupError('フォルダを作らないので、設定を中止しました')
    vault.mkdir(parents=True, exist_ok=True)
    return True


def save_config(path, data):
    """設定ファイルを書く。書けないとき（入口の安全機能でワークスペースの外に書けない等）は、書く中身つきで止まる。"""
    text = json.dumps(data, ensure_ascii=False, indent=2) + '\n'
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding='utf-8')
    except OSError as error:
        raise SetupError('設定ファイルを書けませんでした: %s（%s）\n'
                         'この入口の安全機能で、スクリプトからは書けないことがあります。ファイルを作る道具で、次の中身をそのまま書いてください。\n%s'
                         % (path, error.__class__.__name__, text))


def declined(result):
    """write_config / write_connector_config の結果が「利用者が断ったので既存の設定を残した」か。同じ設定で変更なしの場合は含めない。"""
    return result.startswith('変更なし（既存の設定ファイルを残しました')


def write_config(path, vault, host, assume_yes=False, overwrite=False, input_fn=input):
    """設定ファイルを書く。既存の設定は、利用者の確認なしに消さない。結果の文字列を返す。"""
    existing = read_config(path)
    if existing is None:
        data = json.loads(EXAMPLE_CONFIG.read_text(encoding='utf-8'))
        data['vault'] = str(vault)
        data['host'] = host
        action = '作成'
    else:
        data = existing
        current = data.get('vault')
        same_vault = isinstance(current, str) and current.strip() and Path(current).expanduser() == vault
        connector = data.get('vault_access') == 'connector'
        if same_vault and not connector and data.get('host', host) == host:
            return '変更なし（既に同じ記憶フォルダが設定されています）'
        if same_vault and connector:   # 同じフォルダでも、設定がコネクタ経由のままなら、ローカルへ戻す
            question = '設定ファイルはコネクタ経由の記憶フォルダ（%s）になっています。ローカルの記憶フォルダ（%s）に戻しますか' % (data.get('vault_hint'), vault)
            ok = overwrite or (not assume_yes and confirm(question, input_fn=input_fn))
        elif same_vault:
            question = '設定ファイルの入口（host）を %s から %s に更新します。よいですか' % (data.get('host'), host)
            ok = overwrite or confirm(question, assume_yes, input_fn)
        elif current and Path(str(current)).expanduser() != vault:
            question = '設定ファイルには別の記憶フォルダ（%s）があります。この場所に書き換えますか' % current
            ok = overwrite or (not assume_yes and confirm(question, input_fn=input_fn))
        elif connector and data.get('vault_hint'):
            question = '設定ファイルはコネクタ経由の記憶フォルダ（%s）になっています。ローカルの記憶フォルダ（%s）に書き換えますか' % (data.get('vault_hint'), vault)
            ok = overwrite or (not assume_yes and confirm(question, input_fn=input_fn))
        else:
            question = '既存の設定ファイルに記憶フォルダの場所を書き足します。よいですか'
            ok = overwrite or confirm(question, assume_yes, input_fn)
        if not ok:
            return '変更なし（既存の設定ファイルを残しました。直接 "vault" を書き換えるか、--overwrite-config を付けて再実行してください）'
        data['vault'] = str(vault)
        data['host'] = host   # 入口を変えて設定し直したときも、設定ファイルの host を今の入口にそろえる
        if data.get('vault_access') == 'connector':
            data['vault_access'] = 'local'
            data.pop('vault_hint', None)
        action = '更新'
    save_config(path, data)
    return '%s: %s' % (action, path)


def write_connector_config(path, hint, host, assume_yes=False, overwrite=False, input_fn=input):
    """記憶フォルダがコネクタ経由のとき、設定ファイルに vault_access と vault_hint を書く。結果の文字列を返す。"""
    existing = read_config(path)
    if existing is None:
        data = json.loads(EXAMPLE_CONFIG.read_text(encoding='utf-8'))
        data.pop('vault', None)
        data['host'] = host
        action = '作成'
    else:
        data = existing
        current = data.get('vault')
        local = isinstance(current, str) and current.strip()
        connector = data.get('vault_access') == 'connector'
        if connector and data.get('vault_hint') == hint and not local:
            if data.get('host', host) == host:
                return '変更なし（既に同じ設定です）'
            ok = overwrite or confirm('設定ファイルの入口（host）を %s から %s に更新します。よいですか' % (data.get('host'), host), assume_yes, input_fn)
        elif local:   # ローカルの記憶フォルダの設定を置き換える（write_config と同じく、--yes だけでは書き換えない）
            question = '設定ファイルにはローカルの記憶フォルダ（%s）があります。コネクタ経由（%s）に書き換えますか' % (current, hint)
            ok = overwrite or (not assume_yes and confirm(question, input_fn=input_fn))
        elif connector and data.get('vault_hint'):
            question = '設定ファイルには別のコネクタ経由の記憶フォルダ（%s）があります。（%s）に書き換えますか' % (data.get('vault_hint'), hint)
            ok = overwrite or (not assume_yes and confirm(question, input_fn=input_fn))
        else:
            ok = overwrite or confirm('既存の設定ファイルにコネクタ経由の記憶フォルダ（%s）を書き足します。よいですか' % hint, assume_yes, input_fn)
        if not ok:
            return '変更なし（既存の設定ファイルを残しました。--overwrite-config を付けて再実行してください）'
        data['host'] = host
        data.pop('vault', None)   # コネクタ経由にしたら、ローカルの場所は残さない（読む側で食い違うため）
        action = '更新'
    data['vault_access'] = 'connector'
    data['vault_hint'] = hint
    save_config(path, data)
    return '%s: %s' % (action, path)


def _read_template(template_name, names=None):
    """雛形の本文。外側のプラグインが加工できる（memory_extension.starter_text）。改行はそのまま。"""
    text = (TEMPLATES / template_name).read_bytes().decode('utf-8')
    changed = memory_hooks.call('starter_text', template_name, text, names or vault_names.parse(''))
    return changed if isinstance(changed, str) else text


def _rename_text(text, names):
    """雛形の本文の既定名を、設定の実名に置き換える（目次の雛形用）。"""
    for default, key in (('review-notes.md', 'review'), ('decisions.md', 'decisions'), ('GOAL.md', 'goal'),
                         ('index.md', 'index')):
        text = text.replace(default, names[key])
    text = text.replace('| diary/ |', '| %s/ |' % names['diary']).replace('| archive/ |', '| %s/ |' % names['archive'])
    text = text.replace('へ archive/', 'へ %s/' % names['archive'])
    return text


def _index_text(names, custom):
    text = _read_template('index.md', names)
    if not custom:
        return text
    text = _rename_text(text, names)
    if names['has_theme_table']:
        rows = []
        for line in text.splitlines():
            if any(line.startswith('| %s/ |' % f) for f in STARTER_FOLDERS if f in DEFAULT_THEMES):
                continue
            rows.append(line)
            if line.startswith('| %s/ |' % names['diary']):
                for folder in names['themes']:
                    rows.append('| %s/ | 設定の「テーマ別フォルダの構成」にあるフォルダ |' % folder)
        text = '\n'.join(rows) + '\n'
    return text


def copy_starters(vault, names=None, dry_run=False, ledger=False):
    """雛形を、無いときだけ記憶フォルダへ写す。(作ったもの, 既にあって残したもの) を返す。dry_run なら何も書かず、作る予定を返す。

    記憶フォルダに設定ファイルがあれば、その「起点ファイルの実名」「テーマ別フォルダの構成」に従う（既定名のファイル・フォルダは作らない）。
    ledger=True のときだけ、台帳フォルダ（と README）も作る。
    """
    names = names or vault_names.load(vault)
    custom = names['settings_file'] is not None
    created, kept = [], []

    def write(target, text):
        if not dry_run:
            target.write_text(text, encoding='utf-8')

    starters = [('index.md', names['index']), ('decisions.md', names['decisions']), ('review-notes.md', names['review']),
                ('GOAL.md', names['goal']), ('settings.md', 'settings.md')]
    for source_name, target_name in starters:
        target = vault_names.inside(vault, target_name)
        if source_name == 'settings.md' and names['settings_file'] is not None:
            kept.append(names['settings_file'].name)
            continue
        if target.exists():
            kept.append(target_name)
            continue
        if not dry_run:
            target.parent.mkdir(parents=True, exist_ok=True)
        if source_name == 'index.md':
            write(target, _index_text(names, custom))
        elif custom and source_name in ('decisions.md', 'review-notes.md', 'GOAL.md'):
            write(target, _rename_text(_read_template(source_name, names), names))
        elif not dry_run:
            target.write_bytes(_read_template(source_name, names).encode('utf-8'))
        created.append(target_name)
    # フォルダ: (実名, 雛形のフォルダ名, 既存のフォルダにも README を足すか)
    folders = [(names['diary'], 'diary'), (names['archive'], 'archive')]
    folders += [(real, template) for real, template in (memory_hooks.call('starter_folders', names) or [])]   # 外側のプラグインが足すフォルダ
    if names['has_theme_table']:
        folders += [(f, f if f in DEFAULT_THEMES else None) for f in names['themes']]
    else:
        folders += [(f, f) for f in DEFAULT_THEMES]
    if ledger:
        folders.append((names['ledger'], LEDGER_TEMPLATE))
    for real, template in folders:
        target = vault_names.inside(vault, real)
        if target.exists() and not target.is_dir():
            raise SetupError('フォルダを作れません（同名のファイルがあります）: %s' % target)
        is_new = not target.is_dir()
        if is_new:
            if not dry_run:
                target.mkdir(parents=True, exist_ok=True)
            created.append(real + '/')
        source = TEMPLATES / 'folders' / template / 'README.md' if template else None
        readme = target / 'README.md'
        if source is None or not source.is_file():
            continue
        if custom and not is_new:
            continue
        if os.path.lexists(str(readme)):   # リンク（切れたものも）があれば、あるものとして書かない（リンク先へ書き出さない）
            kept.append(real + '/README.md')
        else:
            if not dry_run:
                shutil.copyfile(str(source), str(readme))
            created.append(real + '/README.md')
    diary = vault_names.inside(vault, names['diary'])
    today = datetime.now().astimezone().date().isoformat()
    example = diary / (today + '.md')
    if os.path.lexists(str(example)):
        kept.append('%s/%s.md' % (names['diary'], today))
    elif not custom or not diary.is_dir():
        text = _read_template('diary.md', names).replace('YYYY-MM-DD', today, 1)
        if not dry_run:
            diary.mkdir(parents=True, exist_ok=True)
            example.write_text(text, encoding='utf-8')
        created.append('%s/%s.md' % (names['diary'], today))
    return created, kept


def has_content(vault):
    try:
        return vault.is_dir() and any(True for _ in vault.iterdir())
    except OSError:
        return False


def preference_line(folder_name):
    """スマホの「好み設定」に貼る一行（フックが働かない入口が、会話の最初に boot.md を読むための入口）。"""
    return '最初に、自分が持ち主の記憶フォルダ %s（共有されたものは使わない）の .agent/boot.md を読み、その規則に従う。' % (folder_name or 'agent-memory')


def make_boot_file(vault, out):
    """初回設定の直後に .agent/boot.md を作る（既にある手書きの版は上書きしない。夜間の整理は更新だけ）。失敗しても設定は止めない。"""
    try:
        import memory_boot
        path = vault_names.agent_path(vault, 'boot.md')
        existed = path is not None and path.is_file()
        written = memory_boot.write_boot_file(vault)
        if written:
            out('boot.md を作りました: %s' % written)
        elif existed and memory_boot.boot_status(vault)[0] == 'manual':
            out('boot.md は既にあるので、上書きしませんでした（新しい版は .agent/%s に置きました）' % memory_boot.SUGGESTED_FILE)
    except Exception:
        out('boot.md は作れませんでした（あとで「記憶を整理して」と頼むと作り直します）')


def print_preference(out, folder_name):
    out('')
    out('スマホ・ブラウザ版の Claude でも使うには、Claude の「好み設定」（設定 > 一般 > 好み）に、次の一行を貼ってください:')
    out('  ' + preference_line(folder_name))


def run(vault_arg=None, host_arg=None, assume_yes=False, overwrite_config=False, input_fn=input, out=print, connector_arg=None,
        dry_run=False, work_pc=None, ledger_arg=None, after_setup=None):
    """ledger_arg: 'on'（台帳フォルダを作る。既存のフォルダにも）／'off'（作らない）／None（新しい記憶フォルダには作り、既存のフォルダには作らない）。
    after_setup: 設定ファイルを書いたあとに呼ぶ関数 (設定ファイルの Path, out)。外側のプラグインの差し込み（memory_extension.prepare_setup）が渡す。"""
    config_file = work_config.config_path()
    if connector_arg is not None:
        return run_connector(connector_arg, host_arg, config_file, assume_yes, overwrite_config, input_fn, out, after_setup)
    if vault_arg:
        vault_text = vault_arg
    elif assume_yes:
        raise SetupError('記憶フォルダの場所が決まっていません。--yes だけでは場所を選びません。--vault PATH で場所を指定してください'
                         '（候補は、--yes なしで setup.py を実行すると一覧が出ます）')
    else:
        vault_text = choose_vault_text(input_fn, out, work_pc=work_pc)
    if not vault_text:
        raise SetupError('記憶フォルダの場所が空です。決めてからもう一度実行してください')
    vault = Path(vault_text).expanduser()
    if not vault.is_absolute():
        vault = Path.cwd() / vault
    vault = Path(os.path.abspath(str(vault)))
    if host_arg:
        host = host_arg
    else:
        host = work_config.DEFAULT_HOST
    if host not in work_config.HOSTS:
        raise SetupError('host には %s のどれかを指定してください（指定値: %s）' % (' / '.join(work_config.HOSTS), host))
    existing = has_content(vault)
    skipped = False   # 既存の記憶フォルダで作成を断られたとき、boot.md も作らない
    ledger = ledger_arg == 'on' or (ledger_arg is None and not existing)
    if existing:
        names = vault_names.load(vault)
        out('既存の記憶フォルダを見つけました。設定の実名に従い、足りないものだけ作ります')
        if names['settings_file'] is None:
            out('（設定ファイルが無いので、既定の名前で足りないものを作ります）')
        planned, kept = copy_starters(vault, names, dry_run=True, ledger=ledger)
        for name in planned:
            out('作る予定: %s' % name)
        if not planned:
            out('作るものはありません（足りないものはありませんでした）')
        if dry_run:
            out('--dry-run のため、何も書いていません')
            return vault
        result = write_config(config_file, vault, host, assume_yes, overwrite_config, input_fn)
        out('設定ファイル  ' + result)
        if after_setup and not declined(result):   # 断られて設定を書いていないときは、外側の追加の設定も書かない
            after_setup(config_file, out)
        if planned and confirm('上のものを作ります。よいですか', assume_yes, input_fn):
            created, kept = copy_starters(vault, names, ledger=ledger)
            for name in created:
                out('作成: %s' % name)
        elif planned:
            out('作らずに終わりました')
            skipped = True
        for name in kept:
            out('既にあるので残しました: %s' % name)
    else:
        if dry_run:
            out('新しい記憶フォルダとして作る予定です: %s' % vault)
            planned, _ = copy_starters(vault, vault_names.parse(''), dry_run=True, ledger=ledger) if vault.is_dir() else ([], [])
            for name in planned or ['%s ほか既定の雛形' % ', '.join(n for _, n in STARTER_FILES)]:
                out('作る予定: %s' % name)
            out('--dry-run のため、何も書いていません')
            return vault
        created_folder = prepare_vault(vault, assume_yes, input_fn)
        if created_folder:
            out('フォルダを作りました: %s' % vault)
        result = write_config(config_file, vault, host, assume_yes, overwrite_config, input_fn)
        out('設定ファイル  ' + result)
        if after_setup and not declined(result):   # 断られて設定を書いていないときは、外側の追加の設定も書かない
            after_setup(config_file, out)
        created, kept = copy_starters(vault, ledger=ledger)
        for name in created:
            out('作成: %s' % name)
        for name in kept:
            out('既にあるので残しました: %s' % name)
        try:
            vault_format.write_marker(vault)   # 新しい記憶フォルダには形式の印を書く（既存のフォルダは移行 migrate.py に任せる）
        except (OSError, ValueError):
            pass
    if not skipped:
        make_boot_file(vault, out)
    if ledger and not dry_run:
        out('台帳モード: この端末の名前は「%s」です（設定の device か環境変数 WORK_AGENT_DEVICE で変えられます）。夜間の整理は1台だけに設定してください' % work_config.device())
    out('')
    out('初回設定が終わりました。記憶フォルダ: %s' % vault)
    print_preference(out, vault.name)
    out('次は、エージェントに「設定を始める」と話しかけると、記憶の自動読み込みや夜間の整理（ドリーミング）の設定を案内します（setup 手順書）。')
    return vault


def run_connector(hint, host_arg, config_file, assume_yes, overwrite_config, input_fn, out, after_setup=None):
    hint = (hint or '').strip()
    if not hint:
        raise SetupError('--connector には、記憶フォルダの場所の説明（例: "Google Drive の AgentMemory/"）を付けてください')
    host = host_arg or work_config.DEFAULT_HOST
    if host not in work_config.HOSTS:
        raise SetupError('host には %s のどれかを指定してください（指定値: %s）' % (' / '.join(work_config.HOSTS), host))
    result = write_connector_config(config_file, hint, host, assume_yes, overwrite_config, input_fn)
    out('設定ファイル  ' + result)
    if after_setup and not declined(result):   # 断られて設定を書いていないときは、外側の追加の設定も書かない
        after_setup(config_file, out)
    out('')
    out('記憶フォルダはコネクタ経由です（%s）。最初のファイル（.agent/boot.md を含む）は、setup 手順書がコネクタ経由で作ります。' % hint)
    print_preference(out, hint)
    return None


# --- Claude Code: 会話の始めの自動読み込み（利用者の settings.json に登録する。任意） ---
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


def self_test():
    with tempfile.TemporaryDirectory() as folder:
        base = Path(folder)
        saved = {k: os.environ.get(k) for k in ('WORK_AGENT_CONFIG', 'WORK_AGENT_VAULT')}
        os.environ['WORK_AGENT_CONFIG'] = str(base / 'cfg' / 'config.json')
        os.environ.pop('WORK_AGENT_VAULT', None)
        lines = []
        try:
            try:
                work_config.vault_path()
                raise AssertionError('未設定なのに記憶フォルダが決まった')
            except work_config.VaultNotConfigured:
                pass
            vault = base / 'my vault'
            run(str(vault), 'claude-code', assume_yes=True, out=lines.append)
            assert work_config.vault_path() == vault, work_config.vault_path()
            for name in ('index.md', 'decisions.md', 'review-notes.md', 'GOAL.md', 'settings.md'):
                assert (vault / name).is_file(), name
            for name in STARTER_FOLDERS:
                readme = (vault / name / 'README.md').read_text(encoding='utf-8')
                assert '| パス | 何のファイルか |' in readme, name
            assert (vault / 'ledger' / 'README.md').is_file()   # 新しい記憶フォルダには台帳フォルダを作る
            assert '## ログ' in next((vault / 'diary').glob('2*.md')).read_text(encoding='utf-8')
            assert list((vault / 'diary').glob('*.md'))
            # 2回目: 既存のファイルは上書きしない
            (vault / 'decisions.md').write_text('利用者が書いた内容\n', encoding='utf-8')
            before = (base / 'cfg' / 'config.json').read_text(encoding='utf-8')
            run(str(vault), 'claude-code', assume_yes=True, out=lines.append)
            assert (vault / 'decisions.md').read_text(encoding='utf-8') == '利用者が書いた内容\n'
            assert (base / 'cfg' / 'config.json').read_text(encoding='utf-8') == before
            # 別の記憶フォルダを --yes だけでは、既存の設定を書き換えない
            other = base / 'other'
            run(str(other), 'claude-code', assume_yes=True, out=lines.append)
            assert work_config.vault_path() == vault
            run(str(other), 'claude-code', assume_yes=True, overwrite_config=True, out=lines.append)
            assert work_config.vault_path() == other
            # 設定.md が既にあるときは settings.md を作らない
            third = base / 'third'
            third.mkdir()
            (third / '設定.md').write_text('x', encoding='utf-8')
            copy_starters(third)
            assert not (third / 'settings.md').exists()
            # 候補の検出（偽の HOME で）。おすすめは出さず、見つかったものを並べる
            fake = base / 'home'
            (fake / 'Documents').mkdir(parents=True)
            assert [p for _, p in vault_candidates(fake, [])] == [fake / 'Documents' / VAULT_FOLDER_NAME]
            (fake / 'Dropbox').mkdir()
            (fake / 'OneDrive - 会社').mkdir()
            found = [p for _, p in vault_candidates(fake, [])]
            assert fake / 'OneDrive - 会社' / VAULT_FOLDER_NAME in found and fake / 'Dropbox' / VAULT_FOLDER_NAME in found
            assert found[-1] == fake / 'Documents' / VAULT_FOLDER_NAME
            # 対話（入力を差し込む）
            answers = iter([str(base / 'ask'), 'y'])
            os.environ['WORK_AGENT_CONFIG'] = str(base / 'cfg2' / 'config.json')
            run(input_fn=lambda _q: next(answers), out=lines.append)
            assert work_config.vault_path() == base / 'ask'
            try:
                run(str(base / 'x'), 'gemini', assume_yes=True, out=lines.append)
                raise AssertionError('不正な host が通った')
            except SetupError:
                pass
        finally:
            for key, value in saved.items():
                if value is None:
                    os.environ.pop(key, None)
                else:
                    os.environ[key] = value
    print('ok')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('command', nargs='?', choices=['self-test'])
    parser.add_argument('--vault', help='記憶フォルダ。省略すると対話で聞く')
    parser.add_argument('--host', choices=work_config.HOSTS, help='使う入口（claude-code / antigravity / codex / cursor。既定は claude-code）')
    parser.add_argument('--connector', metavar='説明', help='記憶フォルダがコネクタ経由のとき、その場所の説明（例: "Google Drive の AgentMemory/"）を設定に書く')
    parser.add_argument('--yes', action='store_true', help='フォルダの作成などの確認に「はい」と答える（対話なし）')
    parser.add_argument('--dry-run', action='store_true', help='何も書かず、作る予定だけを表示する')
    parser.add_argument('--ledger', choices=['on', 'off'],
                        help='台帳フォルダ（ledger/。端末ごとの追記だけのファイル。複数のPCでの同期の競合よけ）。on は既存の記憶フォルダにも作る。off は新しい記憶フォルダにも作らない。省略は、新しい記憶フォルダだけに作る')
    parser.add_argument('--overwrite-config', action='store_true', help='既存の設定ファイルの記憶フォルダを書き換える')
    memory_hooks.call('add_arguments', parser)   # 外側のプラグインが足す引数
    parser.add_argument('--claude-autoload', choices=['on', 'off'],
                        help='Claude Code: on は何もしない（0.2.0 以降はプラグインのフックが読み込む）。off は、以前に利用者の settings.json へ登録した読み込みを外す')
    args = parser.parse_args(argv)
    if args.claude_autoload:
        try:
            if args.claude_autoload == 'on':
                print('0.2.0 から、会話の始めの読み込みはプラグイン自身のフック（hooks/hooks.json）が行うので、登録は要りません（何も変えていません）。'
                      '以前の登録が残っているときは、--claude-autoload off で外せます（残っていても二重には出ません）。')
            else:
                disable_autoload()
        except (SetupError, OSError) as error:
            sys.stderr.write(str(error) + '\n')
            return 1
        return 0
    if args.command == 'self-test':
        self_test()
        return 0
    try:
        prepare = memory_hooks.get('prepare_setup')
        after_setup = prepare(args) if callable(prepare) else None   # 引数の検査（SetupError で止める）。設定を書いたあとに呼ぶ関数を返す
        run(args.vault, args.host, args.yes, args.overwrite_config, connector_arg=args.connector, dry_run=args.dry_run, ledger_arg=args.ledger,
            after_setup=after_setup)
    except SetupError as error:
        sys.stderr.write(str(error) + '\n')
        return 1
    except (EOFError, KeyboardInterrupt):
        sys.stderr.write('\n中止しました（何も書き換えていない場合があります）\n')
        return 1
    return 0


if __name__ == '__main__':
    sys.modules.setdefault('setup', sys.modules[__name__])   # 外側のプラグインの差し込みが import setup しても、同じモジュール（同じ SetupError）になる
    sys.exit(main())
