"""記憶フォルダの雛形（索引・決定ログ・設定ファイル・フォルダの README など）を、無いときだけ写す（土台）。

初回設定（setup.py）と、定期点検（upkeep.py）が使う。setup.py から切り出したもので、setup.copy_starters など、これまでの名前も setup.py から使える。
- templates/ の雛形を読み、外側のプラグインが加工できる（memory_hooks の starter_text・starter_folders）
- 記憶フォルダの設定ファイルがあれば、その「起点ファイルの実名」「テーマ別フォルダの構成」に従う
- 既にあるものは上書きしない。dry_run なら何も書かず、作る予定だけ返す
"""
import os
import shutil
from datetime import datetime
from pathlib import Path

import memory_hooks
import vault_names

ROOT = Path(__file__).resolve().parent.parent
TEMPLATES = ROOT / 'templates'
LEDGER_TEMPLATE = 'ledger'   # 台帳フォルダの README の雛形（フォルダの実名は設定の「台帳フォルダ」）

# 記憶フォルダの直下に置く雛形（雛形の名前, 記憶フォルダでの名前）。設定ファイルは、旧名の 設定.md が既にあれば作らない。
STARTER_FILES = [('index.md', 'index.md'), ('decisions.md', 'decisions.md'), ('review-notes.md', 'review-notes.md'),
                 ('GOAL.md', 'GOAL.md'), ('settings.md', 'settings.md')]
SETTINGS_NAMES = ('settings.md', '設定.md')

# 記憶フォルダの中に作るフォルダ（templates/folders/<名前>/README.md が雛形）
STARTER_FOLDERS = ('diary', 'profile', 'work', 'research', 'archive')
DEFAULT_THEMES = vault_names.DEFAULT_THEME_FOLDERS


class SetupError(ValueError):
    """雛形を写せないとき（同名のファイルがあるなど）。setup.SetupError と同じもの。"""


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


def extra_files(names):
    """外側のプラグインが、直下に無いときだけ作るファイル [(実名, 本文)]（memory_extension.starter_files）。無い・壊れているときは空。"""
    items = memory_hooks.call('starter_files', names) or []
    return [(n, x) for n, x in items if isinstance(n, str) and n and isinstance(x, str)]


def projects_folder(vault, names):
    """案件のフォルダの置き場（<業務フォルダ>/projects。記憶フォルダからの相対パス）。設定ファイルがあって業務フォルダがまだ無いときは、フォルダを新しく作らないので None。"""
    try:
        business = vault_names.business_folder(vault, names)
        if names['settings_file'] is not None and not vault_names.inside(vault, *business.split('/')).is_dir():
            return None
        return '%s/projects' % business
    except (OSError, ValueError):
        return None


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
    for target_name, text in extra_files(names):   # 外側のプラグインが足すファイル（例: 空のタスク一覧）。既にあれば上書きしない
        target = vault_names.inside(vault, target_name)
        if target.exists():
            kept.append(target_name)
            continue
        if not dry_run:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(text.encode('utf-8'))
        created.append(target_name)
    # フォルダ: (実名, 雛形のフォルダ名, 既存のフォルダにも README を足すか)
    folders = [(names['diary'], 'diary'), (names['archive'], 'archive')]
    folders += [(real, template) for real, template in (memory_hooks.call('starter_folders', names) or [])]   # 外側のプラグインが足すフォルダ
    if names['has_theme_table']:
        folders += [(f, f if f in DEFAULT_THEMES else None) for f in names['themes']]
    else:
        folders += [(f, f) for f in DEFAULT_THEMES]
    business = projects_folder(vault, names)
    if business:
        folders.append((business, 'projects'))   # 案件のフォルダの置き場の案内（案件ごとの context.md・rules.md は project_folder.py が作る）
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
