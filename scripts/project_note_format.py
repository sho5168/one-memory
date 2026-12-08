from datetime import datetime, timezone, timedelta
from pathlib import Path
import re
from urllib.parse import unquote

WIKI = re.compile(r'\[\[([^\]\n]+)\]\]')
MARKDOWN = re.compile(r'(?<!!)\[[^\]\n]+\]\(([^)\n]+)\)')
JST = timezone(timedelta(hours=9))


def within(vault, name):
    p = (vault / name).resolve()
    if not p.is_relative_to(vault.resolve()):
        raise ValueError('保管庫外の対象です')
    return p


def lifecycle(text, today=None):
    # CRLF のノート（バイト列のまま読んだもの）でも、行末の CR を値に含めない
    top = text.replace('\r\n', '\n').split('\n## ', 1)[0]
    fields = {k: re.findall(r'^- ' + k + r': (.+)$', top, re.M) for k in ('記憶状態', '後継', '再確認日')}
    status = fields['記憶状態'][0] if fields['記憶状態'] else '未分類'
    errors = []
    if status not in ('現行', '廃止', '要再確認', '未分類') or any(len(v) > 1 for v in fields.values()):
        status = '要再確認'
        errors.append('記憶メタデータが不正または重複')
    if fields['再確認日']:
        try:
            due = datetime.strptime(fields['再確認日'][0], '%Y-%m-%d').date()
            if due <= (today or datetime.now(JST).date()) and status == '現行':
                status = '要再確認'
        except ValueError:
            status = '要再確認'
            errors.append('再確認日が不正')
    successor = fields['後継'][0] if fields['後継'] else None
    if status == '廃止' and not successor:
        errors.append('廃止した学びに後継または「なし」の記載がない')
    elif successor and not (successor.startswith('なし') or WIKI.fullmatch(successor)):
        errors.append('後継はノートリンクまたは「なし」で指定する')
    if errors and status != '廃止':
        status = '要再確認'
    return dict(status=status, successor=successor, errors=errors)


def links(text):
    # サンプルコード中のリンクは本文の根拠として検査しない。
    text = re.sub(r'(?ms)^```[^\n]*\n.*?^```\s*$', '', text)
    result = [x.split('|', 1)[0] for x in WIKI.findall(text)]
    result += [x.strip('<>').split(' "', 1)[0] for x in MARKDOWN.findall(text)]
    return [unquote(x).split('#', 1)[0] for x in result if x and not x.startswith('#')]


