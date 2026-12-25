"""フックが働かない入口（スマホ・ブラウザ版・クラウド）の入口は、目次（index）の先頭の2節。その2節を足す・旧い boot.md を案内に置き換える部品。"""
import re
from pathlib import Path

import vault_names
import vault_tools

READ_HEADING = '## 最初に読むもの'
WRITE_HEADING = '## 書くときの決まり'
HEADINGS = (READ_HEADING, WRITE_HEADING)
LABELS = tuple(h[3:] for h in HEADINGS)
AUTO_MARK = '自動で作られるファイルです'   # 旧い版が作った boot.md の1行目の印。印の無いものは手書きなので触らない
RETIRED = 'このファイルは使わなくなりました'
OLD_FILE = 'boot.md'


def preference_line(folder_name, index_name='index.md'):
    """アプリの好み設定に貼る一行（フックが働かない入口が、会話の最初に目次を読むための入口）。"""
    return ('最初に、自分が持ち主の記憶フォルダ %s（共有されたものは使わない）の %s を読み、その「最初に読むもの」と「書くときの決まり」に従う。'
            % (folder_name, index_name))


def template_sections(names):
    """雛形の目次（templates/index.md）の2節を、起点ファイルの実名にして返す。"""
    text = (Path(__file__).resolve().parent.parent / 'templates' / 'index.md').read_bytes().decode('utf-8').replace('\r\n', '\n')
    start = text.index(READ_HEADING)
    end = text.find('\n## ', text.index(WRITE_HEADING) + len(WRITE_HEADING))
    body = text[start:end if end >= 0 else len(text)].rstrip() + '\n'
    for default, key in (('decisions.md', 'decisions'), ('review-notes.md', 'review'), ('diary/', 'diary')):
        real = names[key] + ('/' if default.endswith('/') else '')
        body = body.replace(default, real)
    if names.get('settings_file'):
        body = body.replace('settings.md', Path(str(names['settings_file'])).name)
    return body


def add_sections(text, names):
    """目次の本文に、無い節だけを最初の「## 」の前へ足して返す。足すものが無ければ None。元の行は変えない。"""
    have = [line.strip() for line in text.split('\n')]
    blocks = re.split(r'(?m)^(?=## )', template_sections(names))
    missing = [b.rstrip() for b in blocks if b and b.split('\n', 1)[0].strip() not in have]
    if not missing:
        return None
    eol = '\r\n' if '\r\n' in text else '\n'
    block = ('\n\n'.join(missing) + '\n\n').replace('\n', eol)
    found = re.search(r'(?m)^## ', text)
    if found:
        return text[:found.start()] + block + text[found.start():]
    return text.rstrip() + eol * 2 + block


def without_sections(text):
    """2節を除いた本文（目次の行数の上限には、この2節を数えない）。"""
    out, skip = [], False
    for line in text.split('\n'):
        if line.startswith('## '):
            skip = line.strip() in HEADINGS
        if not skip:
            out.append(line)
    return '\n'.join(out)


def _read(path):
    if path is None or not path.is_file():
        return None
    try:
        return path.read_bytes().decode('utf-8')
    except (OSError, UnicodeDecodeError):
        return None


def _index(vault, names):
    return vault_names.safe_inside(vault, names['index'])


def old_boot(vault):
    """旧い版が自動で作った boot.md（まだ案内に置き換えていないもの）の Path。無ければ None。"""
    path = vault_names.agent_path(vault, OLD_FILE)
    text = _read(path)
    if text is None:
        return None
    head = text.lstrip('\ufeff').split('\n', 1)[0]
    return path if AUTO_MARK in head and RETIRED not in head else None


def stub_text(vault, names):
    return ('<!-- %s（%s） -->\n'
            '記憶フォルダの %s を読み、その「最初に読むもの」と「書くときの決まり」に従ってください。\n\n'
            'アプリの好み設定の一行は、次に直してください。\n%s\n'
            % (AUTO_MARK, RETIRED, names['index'], preference_line(Path(vault).name, names['index'])))


def needed(vault):
    names = vault_names.load(vault)
    text = _read(_index(vault, names))
    return text is not None and (add_sections(text, names) is not None or old_boot(vault) is not None)


def files(vault):
    names = vault_names.load(vault)
    index = _index(vault, names)
    return [p for p in (index, old_boot(vault)) if p is not None and p.is_file()]


def apply(vault):
    """目次に2節を足してから、旧い boot.md を案内1つに置き換える（目次が無ければ何もしない）。何度呼んでも同じ。"""
    names = vault_names.load(vault)
    index = _index(vault, names)
    text = _read(index)
    if text is None:
        return
    new = add_sections(text, names)
    if new is not None:
        vault_tools.write_doc(index, new)
    boot = old_boot(vault)
    if boot is not None:
        vault_tools.write_doc(boot, stub_text(vault, names))
