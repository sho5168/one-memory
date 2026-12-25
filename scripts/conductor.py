"""指揮の1枚（rules/AGENTS.md）を、入口ごとの形にする。標準ライブラリと plugin_identity だけ。

rules/AGENTS.md が、どの入口でも同じ「指揮」の正本。入口ごとの読み込み方:
- Antigravity: rules/AGENTS.md をそのまま読む（常時ルール）
- Cursor: rules/one-memory.mdc（このスクリプトが rules/AGENTS.md から作る。alwaysApply: true）
- Claude Code・Codex: プラグインに同梱した CLAUDE.md・AGENTS.md は読まれないため、セッション開始のフックが hook_text() を渡す
  （hook.py の conductor 部品）

- フックが働かない入口: skills/using-one-memory/SKILL.md（このスクリプトが rules/AGENTS.md から作る。名前で読み込む）

    python -X utf8 scripts/conductor.py --write   rules/one-memory.mdc と skills/using-one-memory/SKILL.md を作り直す
    python -X utf8 scripts/conductor.py --check   どちらかが古ければ終了コード1
"""
import sys
from pathlib import Path

import plugin_identity

ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / 'rules' / 'AGENTS.md'
MDC = ROOT / 'rules' / 'one-memory.mdc'
SKILL_NAME = 'using-one-memory'
SKILL = ROOT / 'skills' / SKILL_NAME / 'SKILL.md'
SECTIONS = ('役割', '会話の最初に', '記憶フォルダ', '手順書（スキル）の使い所', '出力の規則', '守ること')
HOOK_SECTIONS = ('役割', '記憶フォルダ', '手順書（スキル）の使い所', '守ること')   # 出力の規則はフックが別に渡す。「会話の最初に」はフックが動かないときの手順
HOOK_LIMIT = 3500
MDC_DESCRIPTION = '記憶エージェントの指揮（役割・記憶フォルダ・手順書の使い所・出力の規則・守ること）。常に読む'
SKILL_DESCRIPTION = ('one-memory の中心の約束（指揮）。役割、スキルの使い所、記憶フォルダの決まり、出力の形、守ることをまとめて読む。'
                     '会話の始めに「[指揮（one-memory）]」のブロックが文脈に無いとき、またはこのプラグインの使い方を聞かれたときに読む')
SKILL_NOTE = '<!-- rules/AGENTS.md から scripts/conductor.py --write で作った生成物。手で直さない -->'


def source_text():
    """rules/AGENTS.md の中身。読めなければ空の文字列。"""
    try:
        return SOURCE.read_text(encoding='utf-8').replace('\r\n', '\n')
    except Exception:
        return ''


def sections(text):
    """{節の名前: 本文}。節の見出しは SECTIONS にある名前の「## 」の行だけ（出力の規則の中の「## 結論」などは本文）。"""
    found, current, lines = {}, None, []
    for line in text.split('\n'):
        title = line[3:].strip() if line.startswith('## ') else None
        if title in SECTIONS:
            if current:
                found[current] = '\n'.join(lines).strip()
            current, lines = title, []
        elif current:
            lines.append(line)
    if current:
        found[current] = '\n'.join(lines).strip()
    return found


def vault_line():
    """フックで渡す「記憶フォルダ: …」の1行。決まっていなければ未設定の案内。何があっても例外を出さない。"""
    try:
        import work_config
        try:
            return '記憶フォルダ: %s' % work_config.vault_path()
        except Exception:
            if work_config.vault_access() == 'connector':
                hint = work_config.vault_hint()
                return '記憶フォルダ: コネクタ経由%s' % ('（%s）' % hint if hint else '')
    except Exception:
        pass
    return '記憶フォルダ: まだ決まっていません（この実行環境の設定）。先にストレージのコネクタで利用者本人の記憶フォルダを探し、無ければスキル `setup` で決める'


def hook_text():
    """Claude Code・Codex のセッション開始で渡す、短い指揮の文。読めなければ空の文字列。"""
    try:
        found = sections(source_text())
        parts = ['[指揮（%s）]' % plugin_identity.name()]
        for name in HOOK_SECTIONS:
            if found.get(name):
                body = found[name]
                if name == '記憶フォルダ':
                    body = '%s\n%s' % (vault_line(), body)
                parts.append('【%s】\n%s' % (name, body))
        text = '\n\n'.join(parts) if len(parts) > 1 else ''
        return text[:HOOK_LIMIT].rstrip()
    except Exception:
        return ''


def mdc_text():
    """Cursor の常時ルール（rules/one-memory.mdc）の中身。"""
    body = source_text()
    if not body:
        return ''
    return '---\ndescription: %s\nalwaysApply: true\n---\n\n%s' % (MDC_DESCRIPTION, body.lstrip('\n'))


def skill_text():
    """フックが働かない入口で名前から読み込む手順書（skills/using-one-memory/SKILL.md）の中身。"""
    body = source_text()
    if not body:
        return ''
    return '---\nname: %s\ndescription: %s\n---\n\n%s\n\n%s' % (SKILL_NAME, SKILL_DESCRIPTION, SKILL_NOTE, body.lstrip('\n'))


def _same(path, expected):
    try:
        return bool(expected) and path.read_text(encoding='utf-8').replace('\r\n', '\n') == expected
    except Exception:
        return False


def is_current():
    return _same(MDC, mdc_text())


def skill_is_current():
    return _same(SKILL, skill_text())


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(str(path), 'w', encoding='utf-8', newline='\n') as handle:
        handle.write(text)


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if '--write' in argv:
        text = mdc_text()
        if not text:
            sys.stderr.write('rules/AGENTS.md を読めません\n')
            return 1
        _write(MDC, text)
        _write(SKILL, skill_text())
        print('書きました: rules/one-memory.mdc, skills/%s/SKILL.md' % SKILL_NAME)
        return 0
    if '--check' in argv:
        stale = [label for label, ok in (('rules/one-memory.mdc', is_current()),
                                         ('skills/%s/SKILL.md' % SKILL_NAME, skill_is_current())) if not ok]
        if not stale:
            print('rules/one-memory.mdc と skills/%s/SKILL.md は最新です' % SKILL_NAME)
            return 0
        sys.stderr.write('%s が古い。`python -X utf8 scripts/conductor.py --write` で作り直す\n' % '、'.join(stale))
        return 1
    print(__doc__)
    return 0


if __name__ == '__main__':
    sys.exit(main())
