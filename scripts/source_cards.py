"""頻用原本の要約カード。原本を更新したら同じカードを再登録する。

原本は記憶フォルダの中に置き、カードには記憶フォルダからの相対パス（/区切り）を書く。
記憶フォルダを複数の PC で同期しても、どの PC でも同じカードで原本を確かめられる。
"""
import argparse
import hashlib
from pathlib import Path, PurePosixPath
import re

from checked_storage import digest, lock, write_checked
from work_config import vault_path

CHUNK = 1024 * 1024


def fingerprint(path):
    """原本の SHA-256。hashlib.file_digest（3.11 以上）を使わず、3.9 でも動くように分けて読む。"""
    h = hashlib.sha256()
    with Path(path).open('rb') as handle:
        for block in iter(lambda: handle.read(CHUNK), b''):
            h.update(block)
    return h.hexdigest()


def source_relative(vault, source):
    """原本の記憶フォルダからの相対パス（/区切り）。記憶フォルダの外なら ValueError。"""
    vault = Path(vault).resolve()
    path = Path(source).resolve(strict=True)
    if not path.is_relative_to(vault):
        raise ValueError('原本は記憶フォルダの中に置いてください（カードには記憶フォルダからの相対パスを書きます）')
    return path, path.relative_to(vault).as_posix()


def source_location(vault, value):
    """カードの「原本」の値を実際のパスにする。記憶フォルダの外を指すときは None。"""
    if not value:
        return None
    vault = Path(vault).resolve()
    part = PurePosixPath(value)
    if part.is_absolute() or re.match(r'^[A-Za-z]:', value) or '\\' in value or '..' in part.parts:
        return None
    path = (vault / Path(*part.parts)).resolve()
    return path if path.is_relative_to(vault) else None


def register(root, key, source, version, location, summary, vault):
    root = Path(root).resolve()
    vault = Path(vault).resolve()
    if not re.fullmatch(r'[\w-]+', key) or any(not v.strip() or '\n' in v or '\r' in v for v in (summary, version, location)):
        raise ValueError('資料IDと1行の版・参照箇所・用途を指定してください')
    path, relative = source_relative(vault, source)
    suffix = path.suffix.lower()
    if suffix not in ('.xlsx', '.xlsm', '.xls', '.pdf'):
        raise ValueError('設計Excelまたは手順書PDFを指定してください')
    if suffix == '.pdf' and not re.fullmatch('[1-9][0-9]*', location):
        raise ValueError('PDFは先頭を1とするページ番号を指定してください')
    folder = root / 'Source-Cards'
    card = folder / (key + '.md')
    if not card.resolve().is_relative_to(root):
        raise ValueError('案件フォルダ外のカードです')
    with lock(folder / '.register.lock'):
        previous = digest(card)
        fields = dict(用途=summary, 原本=relative, 版=version, **({'ページ': location} if suffix == '.pdf' else {'シート': location}), SHA256=fingerprint(path))
        content = '# ' + key + '\n\n' + ''.join(f'- {k}: {v}\n' for k, v in fields.items())
        write_checked(card, content.encode(), previous)
    return str(card)


def search_cards(root, terms, vault):
    root = Path(root).resolve()
    vault = Path(vault).resolve()
    found = []
    for card in sorted((root / 'Source-Cards').glob('*.md')):
        if not card.resolve().is_relative_to(root):
            continue
        try:
            text = card.read_text(encoding='utf-8-sig')
        except (OSError, UnicodeDecodeError):
            continue
        fields = dict(re.findall(r'^- (用途|原本|版|ページ|シート|SHA256): (.+?)\r?$', text, re.M))
        score = sum(t in (card.stem + ' ' + fields.get('用途', '') + ' ' + fields.get('シート', '')).casefold() for t in terms)
        if not score:
            continue
        found.append((score, str(card), fields))
    results = []
    for _, name, fields in sorted(found, key=lambda x: (-x[0], x[1]))[:3]:
        path = source_location(vault, fields.get('原本', ''))
        try:
            verified = path is not None and path.is_file() and fingerprint(path) == fields.get('SHA256')
        except OSError:
            verified = False
        item = dict(card=name, verified=verified, **fields)
        if path is not None:
            item['原本の場所'] = str(path)
        results.append(item)
    return results


if __name__ == '__main__':
    from recall_project import project_root, run_cli
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ('project', 'key', 'source', 'version', 'location', 'summary'):
        parser.add_argument('--' + field, required=True)
    parser.add_argument('--vault', type=Path)

    def command():
        args = parser.parse_args()
        vault = (args.vault or vault_path()).resolve()
        root = project_root(vault, args.project)
        return register(root, args.key, Path(args.source), args.version, args.location, args.summary, vault)
    run_cli(command, json_output=False)
