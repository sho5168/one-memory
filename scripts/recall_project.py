"""案件内の学びと個別の確認事項を検索する（記憶の部品。案件のフォルダは、設定の表のキー business の行から決める）。

- 業務フォルダは vault_names.business_folder（外側のプラグインの差し込み口 business_root → 表のキー business → ラベルの推定 → work）
- 案件のフォルダ（<業務フォルダ>/<案件名>/。既定の置き場は <業務フォルダ>/projects/<案件名>/。作るのは project_folder.py）の下の Lessons/（学びノート）と Source-Cards/（原本カード。source_cards.py）が対象
- 案件のフォルダの context.md（案件の文脈）と rules.md（案件のルール）は、このスクリプトでは引かない。エージェントが直接読む（project_rules の手順文）
- search・ask・resolve の JSON の名札は "recall_project/1"（変えない）
"""
import argparse
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import sys

from checked_storage import lock, write_checked
from source_cards import search_cards
from project_note_format import JST, lifecycle, links, within
import vault_names
from work_config import FriendlyError, vault_path

# 行末の CR（CRLF のノート）は詳細に含めない
ISSUE = re.compile(r'^- 確認事項\[([\w-]+)\] (未質問|回答待ち|解決済み) (.+?)\r?$', re.M)
ISSUE_LOCK = ('locks', 'project-issues.lock')

LAYOUT_HINT = ('案件の検索は、案件ごとのフォルダ（例: {business}/projects/<案件名>/ の下に、学びノートの Lessons/ と'
               '原本カードの Source-Cards/ を置く構成）が対象です。'
               '{business}/projects/<案件名>.md のような1ファイルの案件メモには対応していません。'
               'そのファイルは、このスクリプトを使わずに直接読んでください。')


class ProjectError(ValueError):
    """案件の指定や構成が対象外のとき（トレースバックなしで案内だけを出す）。"""


def project_root(vault, project):
    business_rel = vault_names.business_folder(vault)
    root = within(vault, project)
    business = within(vault, business_rel)
    if business not in root.parents:
        raise ProjectError(f'業務フォルダ（{business_rel}/）の下の案件フォルダを、記憶フォルダからの相対パスで指定してください')
    if root.is_file() or (not root.is_dir() and root.with_name(root.name + '.md').is_file()):
        raise ProjectError(LAYOUT_HINT.format(business=business_rel))
    if not root.is_dir():
        raise ProjectError(f'案件フォルダが見つかりません: {project}')
    return root


def related_notes(root, vault, source, body, catalog, retired):
    """明示された根拠・後継だけを案件内で1段解決する。"""
    found = []
    section = ''
    for line in re.sub(r'(?ms)^```[^\n]*\n.*?^```[^\n]*', '', body).splitlines():
        if line.startswith('#'):
            section = line.lstrip('# ').strip()
        label = re.sub(r'^[-*\s]+', '', line).split('：')[0].split(':')[0].strip()
        category = next((key for key in ('根拠', '後継') if label.startswith(key) or section.startswith(key)), '')
        if not category or (retired and category != '後継'):
            continue
        for target in links(line):
            part = Path(target)
            if part.drive or part.root or ':' in target or part.suffix not in ('', '.md'):
                continue
            if not part.suffix:
                part = part.with_suffix('.md')
            candidates = [(base / part).resolve() for base in (source.parent, vault)]
            matches = [x for x in candidates if x.is_relative_to(root) and x.is_file()]
            if not matches and len(part.parts) == 1:
                matches = catalog.get(part.name, [])
            if len(set(matches)) != 1:
                continue
            dest = matches[0]
            if dest == source or not dest.is_relative_to(root):
                continue
            if category == '後継':
                if 'Lessons' not in dest.relative_to(root).parts or lifecycle(dest.read_text(encoding='utf-8-sig'))['status'] != '現行':
                    continue
            item = dict(source=str(source.relative_to(vault)), relation=category, target=str(dest.relative_to(vault)))
            if item not in found:
                found.append(item)
    return found


def recall(vault, project, query):
    vault = Path(vault).resolve()   # 短い名前（Windows の RUNNER~1 など）と解決後の名前の食い違いで relative_to が落ちないように
    root = project_root(vault, project)
    terms = set(query.casefold().split())
    lessons, questions, pending, decisions = [], [], [], []
    paths = sorted(root.rglob('*.md'))
    catalog = {}
    retired_matches = []
    for path in paths:
        if path.resolve().is_relative_to(root):
            catalog.setdefault(path.name, []).append(path.resolve())
    for path in paths:
        if 'Lessons' not in path.relative_to(root).parts or path.name.startswith('_'):
            continue
        try:
            within(root, path)   # 案件フォルダの外を指すリンクは、検索全体を止めずにそのノートだけ飛ばす
            body = path.read_text(encoding='utf-8-sig')
        except (OSError, ValueError):
            continue
        status = lifecycle(body)['status']
        if status == '廃止':
            hits = sum(t in (path.stem + ' ' + body.splitlines()[0]).casefold() for t in terms)
            if hits:
                retired_matches.append((hits, str(path.relative_to(vault))))
            continue
        name = str(path.relative_to(vault))
        for key, state, detail in ISSUE.findall(body):
            if any(t in (path.stem + detail).casefold() for t in terms):
                bucket = {'未質問': questions, '回答待ち': pending, '解決済み': decisions}[state]
                item = dict(note=name, id=key, status=state, detail=detail)
                if state == '未質問':
                    item['next_action'] = '今回の依頼に直接関係する矛盾ならaskを実行し、ask=trueのとき双方の根拠を示して、どの条件を採用するか本人に質問する。'
                bucket.append(item)
        if status != '現行':
            continue
        lines = ISSUE.sub('', body).splitlines()
        title = (path.stem + ' ' + ' '.join(x for x in lines if x.startswith('# '))).casefold()
        conditions = ' '.join(x for x in lines if '適用条件' in x).casefold()
        score = sum(4 * (t in title) + 3 * (t in conditions) + (t in '\n'.join(lines).casefold()) for t in terms)
        if score:
            lessons.append((score, name))
    selected = [n for _, n in sorted(lessons, key=lambda x: (-x[0], x[1]))[:3]]
    redirects = [n for _, n in sorted(retired_matches, key=lambda x: (-x[0], x[1]))[:3]]
    relations = []
    for name in selected + redirects:
        source = vault / name
        relations.extend(related_notes(root, vault, source, source.read_text(encoding='utf-8-sig'), catalog, name in redirects))
    result = dict(lessons=selected, relations=relations, source_cards=search_cards(root, terms, vault),
                  questions=questions, pending=pending, decisions=decisions)
    if not (root / 'Lessons').is_dir() and not (root / 'Source-Cards').is_dir():
        result['notice'] = LAYOUT_HINT.format(business=vault_names.business_folder(vault))
    return result


def transition(vault, args):
    root = project_root(vault, args.project)
    path = within(root, within(vault, args.note))
    if path.suffix != '.md' or 'Lessons' not in path.relative_to(root).parts:
        raise ValueError('案件の学びノートを指定してください')
    lock_path = vault_names.agent_path(vault, *ISSUE_LOCK)
    if lock_path is None:
        raise ProjectError('記憶フォルダの裏方の置き場（.agent/）を使えません')
    with lock(lock_path):
        raw = path.read_bytes()
        body = raw.decode('utf-8')
        hits = [m for m in ISSUE.finditer(body) if m[1] == args.id]
        if len(hits) != 1:
            raise ValueError('確認事項を一意に特定できません')
        m = hits[0]
        state = '回答待ち' if args.action == 'ask' else '解決済み'
        if args.action == 'ask' and m[2] != '未質問':
            return {'ask': False}
        if args.action == 'resolve' and (m[2] == '解決済み' or not args.answer or not args.condition):
            raise ValueError('未解決の事項、明示回答、適用条件が必要です')
        suffix = '' if args.action == 'ask' else f' ／ 回答: {args.answer} ／ 適用条件: {args.condition} ／ {datetime.now(JST).date()}'
        if '\n' in suffix or '\r' in suffix:
            raise ValueError('回答と条件は1行で指定してください')
        end = m.end(3)
        updated = body[:m.start(2)] + state + body[m.end(2):end] + suffix + body[end:]
        write_checked(path, updated.encode(), hashlib.sha256(raw).hexdigest())
        return {'ask': args.action == 'ask', 'state': state}


def shell_quote(value):
    """Windows は PowerShell、ほかの環境は POSIX シェル用に1語を囲む。"""
    value = str(value)
    if os.name == 'nt':
        # PowerShell の単一引用符内では $ やバッククォートがそのまま渡る。
        quotes = "'\u2018\u2019\u201a\u201b"
        return "'" + ''.join("'" + ch if ch in quotes else ch for ch in value) + "'"
    return shlex.quote(value)


def project_rules():
    """案件の記憶を引く手順文（セッション開始で、記憶フォルダの外＝データの区切りの外で渡すための文）。
    記憶フォルダのパスは埋め込まない（このスクリプトは設定から記憶フォルダを読む）。インタプリタは、いま動いているもの。
    渡すかどうかは呼ぶ側が決める（memory_boot の既定の文脈には入れない。外側のプラグインが hook_components で渡す）。"""
    def build(script):
        text = '%s -X utf8 %s' % (shell_quote(sys.executable or 'python3'), shell_quote(Path(__file__).resolve().with_name(script)))
        return '& ' + text if os.name == 'nt' else text
    command, folder = build('recall_project.py'), build('project_folder.py')
    return (f'案件が特定できたら、まず <案件>/rules.md（その案件のルール。記憶フォルダの設定・利用者の指示の次に従う）と context.md を読む。'
            f'案件の一覧は {folder} list --json。'
            f'続けて {command} search '
            '--project 案件の相対パス --query 作業名 を実行する。別案件の記憶は混ぜない。'
            'lessons と relations の根拠・後継を1段読み、適用条件の合う事実を回答に使う。'
            '必要な矛盾は ask --project ... --note ... --id ... で記録し、ask=trueなら本人に質問する。'
            '明示回答は resolve に同じ引数と --answer 回答 --condition 適用条件を渡して保存する。'
            'pending は再質問せず、decisions は条件を確認して再利用する。'
            'source_cards は verified=true の原本を開き、指定シートまたはページを確認して回答に使う。')


CONTRACT = 'recall_project/1'   # search・ask・resolve の JSON の名札（docs/contracts.md）


def run_cli(command, json_output=True):
    """コマンドの入口。想定内の失敗（案件の指定・構成・同時更新など）はトレースバックなしで案内だけを出す。"""
    try:
        result = command()
    except (ValueError, OSError, FriendlyError) as error:
        sys.stderr.write(f'エラー: {error}\n')
        raise SystemExit(2)
    if json_output and isinstance(result, dict):
        result = dict(contract=CONTRACT, **result)
    print(json.dumps(result, ensure_ascii=False) if json_output else result)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['search', 'ask', 'resolve'])
    parser.add_argument('--vault', type=Path)
    parser.add_argument('--project', required=True)
    parser.add_argument('--query', default='')
    for field in ('note', 'id', 'answer', 'condition'):
        parser.add_argument('--' + field)
    args = parser.parse_args(argv)

    def command():
        vault = (args.vault or vault_path()).resolve()
        return recall(vault, args.project, args.query) if args.action == 'search' else transition(vault, args)
    run_cli(command)


if __name__ == '__main__':
    main()
