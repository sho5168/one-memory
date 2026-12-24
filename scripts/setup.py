"""初回設定: 記憶フォルダ（記憶と設定を置くフォルダ）の場所を利用者が選び、設定ファイルと最初のファイルを作る。

    python -X utf8 scripts/setup.py                       # 対話で行う（見つかった場所の一覧から、利用者が選ぶ）
    python -X utf8 scripts/setup.py --vault PATH --host claude-code --yes   # 対話なし
    python -X utf8 scripts/setup.py --connector "Google Drive の Agent Memory/" --yes   # コネクタ経由の記憶フォルダを設定に書く
    python -X utf8 scripts/setup.py --vault PATH --dry-run   # 何も書かず、作る予定だけを表示する
    python -X utf8 scripts/setup.py --claude-autoload on    # （0.2.0 以降は何もしない。プラグインのフック hooks/hooks.json が読み込む）旧い方式（利用者の settings.json への登録）用
    python -X utf8 scripts/setup.py --claude-autoload off   # 旧い方式で登録したものを外す（やめるとき・移るとき）
    python -X utf8 scripts/setup.py self-test             # 一時フォルダでの自己点検

- 記憶フォルダの場所は利用者が決める。見つかった同期フォルダとこのPCの中のフォルダを、それぞれ何かを書いて並べ（クラウドに置くことをおすすめする）、番号か好きなパスで選んでもらう（おすすめ・自動の選択はしない。--yes だけでは場所を選ばず、--vault PATH を求めて止まる）。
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
import sys
import tempfile
from datetime import date
from pathlib import Path

import memory_hooks
import storage_roots
import upkeep_rules
import vault_format
import vault_names
import work_config
# 旧い自動読み込み（0.2.0 より前の方式）は legacy_autoload.py へ移した。これまでの名前（setup.enable_autoload など）のまま使える
from legacy_autoload import (AUTOLOAD_DIR_NAME, AUTOLOAD_FILE_NAME, LAUNCHER_SOURCE, OLD_AUTOLOAD_DIR_NAMES, _our_hooks,  # noqa: F401
                             _read_settings, _remove_old_launcher, _write_settings, autoload_command, autoload_paths,
                             autoload_status, claude_config_dir, disable_autoload, enable_autoload, is_autoload_command,
                             plugin_findable_by_launcher, registered_autoload_command, shell_quote, usable_python)
# 雛形を写す部分は starters.py へ移した。これまでの名前（setup.copy_starters など）のまま使えるように、ここから読み込み直している
from starters import (DEFAULT_THEMES, LEDGER_TEMPLATE, SETTINGS_NAMES, STARTER_FILES, STARTER_FOLDERS, TEMPLATES, SetupError,  # noqa: F401
                      _index_text, _read_template, _rename_text, copy_starters)

ROOT = Path(__file__).resolve().parent.parent
EXAMPLE_CONFIG = ROOT / 'examples' / 'config.example.json'

VAULT_FOLDER_NAME = memory_hooks.get('VAULT_FOLDER_NAME') or upkeep_rules.VAULT_FOLDER_NAME   # 新しく作るときの既定の名前（Agent Memory）。外側のプラグインが決めてよい（memory_extension.VAULT_FOLDER_NAME）
LEGACY_FOLDER_NAMES = upkeep_rules.LEGACY_VAULT_FOLDER_NAMES   # 旧い既定の名前。同じ場所にあれば、そのフォルダを使う（名前を変えない）


def sync_roots(home=None, windows_drives=None):
    """見つかった同期フォルダ [(ラベル, フォルダ)]。会社のものが先（storage_roots）。"""
    return [(item['label'], item['path']) for item in storage_roots.find_roots(home, windows_drives)]


def existing_or_default(parent):
    """parent の中の記憶フォルダの場所。すでに旧い既定の名前（AgentMemory・PersonalAgent）のフォルダがあればそれ（名前を変えない）、無ければ新しい既定の名前。"""
    parent = Path(parent)
    default = parent / VAULT_FOLDER_NAME
    if default.exists():
        return default
    for name in LEGACY_FOLDER_NAMES:
        if (parent / name).is_dir():
            return parent / name
    return default


def vault_candidates(home=None, windows_drives=None, work_pc=None):
    """記憶フォルダの候補 [(説明, パス)]。見つかった同期フォルダを、それぞれが何かを平易に書いて並べ、最後にこのPCの中のフォルダ。
    おすすめはクラウド（同期フォルダ）だが、先に選んでおくことはしない（選ぶのは利用者）。work_pc は互換のため受け取るだけ。"""
    home = Path(home) if home else Path.home()
    roots = storage_roots.find_roots(home, windows_drives)
    documents = home / 'Documents'
    local = existing_or_default((documents if documents.is_dir() else home))
    kind, label = storage_roots.classify_path(local, home, windows_drives)
    if kind == storage_roots.LOCAL:
        local_label = 'このPCの中だけ（ほかのPCとは共有されません）'
    else:
        local_label = '%sの中の Documents' % label
    items = [(r['label'], existing_or_default(r['path'])) for r in roots]
    if not any(path == local for _, path in items):
        items.append((local_label, local))
    return items


def choose_vault_text(input_fn=input, out=print, home=None, work_pc=None):
    """候補を並べ、利用者に番号か好きなパスで選んでもらう。選ばれたパスの文字列を返す。何も選ばれないときは SetupError（自動の選択はしない）。"""
    candidates = vault_candidates(home)
    other = len(candidates) + 1
    out('記憶フォルダは、記憶と設定を置くフォルダです。場所は利用者が決めます（あとで変えられます）。')
    out('おすすめはクラウドに置くこと（会社の情報なら会社の OneDrive や SharePoint など）です。このPCの中だけでも使えます。')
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


def has_content(vault):
    try:
        return vault.is_dir() and any(True for _ in vault.iterdir())
    except OSError:
        return False


def preference_line(folder_name):
    """スマホの「好み設定」に貼る一行（フックが働かない入口が、会話の最初に boot.md を読むための入口）。"""
    return '最初に、自分が持ち主の記憶フォルダ %s（共有されたものは使わない）の .agent/boot.md を読み、その規則に従う。' % (folder_name or VAULT_FOLDER_NAME)


def make_boot_file(vault, out):
    """初回設定の直後に .agent/boot.md を作る（既にある手書きの版は上書きしない。記憶整理は更新だけ）。失敗しても設定は止めない。"""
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


def record_first_run(vault, config_existed, out):
    """設定が成功したあとの仕上げ（どれも失敗しても設定は成功のまま）。
    - 初めての人（この実行の前に設定ファイルが無かった）は、いまの版を「見た」と記録する。更新の見直しの案内（「不明 から … に更新」）を、初回設定の直後に出さないため。
      すでに使っている人が設定をやり直すときは記録しない（旧い版からの見直しを飛ばさない）。
    - 記憶フォルダ（このPCで開けるもの）の索引（このPC の SQLite。使えないときは .agent/build/index.json）を作る。夜の記憶整理まで、依頼ごとの先回りの引き出し（memory_recall）が空のままにならないように。"""
    if not config_existed and work_config.config_path().exists():   # 断られて設定を書いていないときは記録しない
        try:
            import upkeep
            upkeep.write_seen()
        except Exception:
            pass
    if vault is not None:
        try:
            import memory_compile
            result = memory_compile.compile_vault(vault)
            if result.get('ok'):
                out('索引を作りました（%d行）。依頼ごとの先回りの記憶の引き出しに使います' % result.get('atoms', 0))
        except Exception:
            pass


def run(vault_arg=None, host_arg=None, assume_yes=False, overwrite_config=False, input_fn=input, out=print, connector_arg=None,
        dry_run=False, work_pc=None, ledger_arg=None, after_setup=None):
    """ledger_arg: 'on'（台帳フォルダを作る。既存のフォルダにも）／'off'（作らない）／None（新しい記憶フォルダには作り、既存のフォルダには作らない）。
    after_setup: 設定ファイルを書いたあとに呼ぶ関数 (設定ファイルの Path, out)。外側のプラグインの差し込み（memory_extension.prepare_setup）が渡す。"""
    config_file = work_config.config_path()
    config_existed = config_file.exists()
    if connector_arg is not None:
        return run_connector(connector_arg, host_arg, config_file, assume_yes, overwrite_config, input_fn, out, after_setup, config_existed)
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
        record_first_run(vault, config_existed, out)
    if ledger and not dry_run:
        out('台帳モード: この端末の名前は「%s」です（設定の device か環境変数 WORK_AGENT_DEVICE で変えられます）。記憶整理は1台だけに設定してください' % work_config.device())
    out('')
    out('初回設定が終わりました。記憶フォルダ: %s' % vault)
    print_preference(out, vault.name)
    out('次は、エージェントに「設定を始める」と話しかけると、記憶の自動読み込みや記憶整理（dreaming）の設定を案内します（setup 手順書）。')
    return vault


def run_connector(hint, host_arg, config_file, assume_yes, overwrite_config, input_fn, out, after_setup=None, config_existed=True):
    hint = (hint or '').strip()
    if not hint:
        raise SetupError('--connector には、記憶フォルダの場所の説明（例: "Google Drive の Agent Memory/"）を付けてください')
    host = host_arg or work_config.DEFAULT_HOST
    if host not in work_config.HOSTS:
        raise SetupError('host には %s のどれかを指定してください（指定値: %s）' % (' / '.join(work_config.HOSTS), host))
    result = write_connector_config(config_file, hint, host, assume_yes, overwrite_config, input_fn)
    out('設定ファイル  ' + result)
    if after_setup and not declined(result):   # 断られて設定を書いていないときは、外側の追加の設定も書かない
        after_setup(config_file, out)
    out('')
    record_first_run(None, config_existed, out)   # コネクタ経由は、このPCから開けないので索引は作らない（版の記録だけ）
    out('記憶フォルダはコネクタ経由です（%s）。最初のファイル（.agent/boot.md を含む）は、setup 手順書がコネクタ経由で作ります。' % hint)
    print_preference(out, hint)
    return None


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
                run(str(base / 'x'), 'unknown-host', assume_yes=True, out=lines.append)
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
    parser.add_argument('--connector', metavar='説明', help='記憶フォルダがコネクタ経由のとき、その場所の説明（例: "Google Drive の Agent Memory/"）を設定に書く')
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
