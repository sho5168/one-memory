"""このスクリプト群を入れているプラグインの名前を、実行時に読む共通モジュール。標準ライブラリだけ（Python 3.9 互換）。

one-memory ⊂ それを包むプラグイン（personal-work-agent など）、と入れ子で同じスクリプトを写して使うため、
プラグインの名前（文脈の見出し・手順書の呼び方・入っているかの点検・導入先のフォルダ名）は、書き込まずに、
このファイルの親のプラグインの .claude-plugin/plugin.json の name から読む。読めなければ one-memory。
"""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_NAME = 'one-memory'
# 昔の名前で入っていても、同じプラグインとみなす（新しい名前 -> 旧名）。
LEGACY = {'one-memory': ('agent-memory-dreaming',)}
# 入れ子の内側のプラグイン名。外側のプラグインに写されて動くとき、中の名前で入っていても導入先の候補にする（旧名を先、新しい版が後ろ）。
KNOWN = ('agent-memory-dreaming', 'one-memory')


def manifest():
    try:
        data = json.loads((ROOT / '.claude-plugin' / 'plugin.json').read_text(encoding='utf-8'))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def name():
    value = manifest().get('name')
    return value if isinstance(value, str) and value.strip() else DEFAULT_NAME


def repo():
    """GitHub の「持ち主/リポジトリ」。plugin.json の repository から読む。読めなければ None。"""
    url = manifest().get('repository')
    found = re.search(r'github\.com[/:]([^/\s]+/[^/\s]+?)(?:\.git)?/?$', url) if isinstance(url, str) else None
    return found.group(1) if found else None


def plugin_id():
    return '%s@%s' % (name(), name())


def accepted_ids():
    """入っているとみなすプラグイン ID（今の名前と、旧名）。"""
    return tuple('%s@%s' % (n, n) for n in (name(),) + tuple(LEGACY.get(name(), ())))


def install_names(own_first=False):
    """導入先のフォルダ名の候補。own_first=True は今の名前が先頭（探す順が要らないとき）。False は旧名が先で、今の名前が後ろ。"""
    own = name()
    others = [n for n in KNOWN if n != own]
    if own_first:
        return tuple([own] + others)
    ordered = list(KNOWN) if own in KNOWN else list(KNOWN) + [own]
    return tuple(ordered)


def own_names(own_first=False):
    """今の名前と、その旧名だけ（KNOWN は含めない）。外側のプラグインの中で動くとき、内側の名前を「自分が入っている」と数えないために使う。"""
    own = name()
    legacy = list(LEGACY.get(own, ()))
    return tuple([own] + legacy) if own_first else tuple(legacy + [own])
