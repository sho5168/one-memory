"""Claude Code の SessionStart の起動役。

「設定を始める」のときに利用者が選ぶと、setup.py がこのファイルを ~/.claude/one-memory/boot.py に写し、利用者の Claude 設定（settings.json）のフックから呼ぶ。
プラグインの版が変わっても場所が変わらないように、プラグインのキャッシュの外に置く。

プラグイン（one-memory）の scripts/memory_boot.py を探して、同じ引数・標準入力で実行し、出力をそのまま渡す。
プラグイン本体に hooks/hooks.json がある版（0.2.0 以降）では、プラグインのフックが同じ文脈を渡すので、二重にならないよう何も出さない
（この起動役は、古い登録の残りを無害にするためだけに残してある。外すには setup.py --claude-autoload off）。
どんな失敗でも会話を止めない（常に終了コード0・何も出さない）。待つのは約4.5秒まで（フックの上限は5秒）。

探す順:
  1. 環境変数 WORK_AGENT_ROOT（プラグインのフォルダ）
  2. ~/.claude/plugins/cache/*/one-memory/*/scripts/memory_boot.py（無ければ旧名 agent-memory-dreaming）（いちばん新しい版・新しい更新日時）
  3. ~/.claude/plugins/marketplaces/*/scripts/memory_boot.py（その親に .claude-plugin/plugin.json があり name が one-memory のもの）
  CLAUDE_CONFIG_DIR があれば ~/.claude の代わりにそれを使う。
"""
import json
import os
import re
import subprocess
import sys
from pathlib import Path

MAIN_NAME = 'one-memory'
OLD_NAME = 'agent-memory-dreaming'  # 旧名（0.4.x まで）。既存の入れ方でも動くよう後ろに探す
NAMES = (MAIN_NAME, OLD_NAME)
BUDGET_SECONDS = 4.5


def config_dir():
    env = os.environ.get('CLAUDE_CONFIG_DIR')
    return Path(env) if env else Path.home() / '.claude'


def version_key(path):
    """.../one-memory/<版>/scripts/memory_boot.py の <版> を、数の並びにして比べられるようにする。"""
    numbers = tuple(int(n) for n in re.findall(r'\d+', path.parent.parent.name)[:4])
    try:
        mtime = path.stat().st_mtime
    except OSError:
        mtime = 0
    return (numbers, mtime)


def is_main_plugin(folder):
    try:
        data = json.loads((folder / '.claude-plugin' / 'plugin.json').read_text(encoding='utf-8'))
        return data.get('name') in NAMES
    except (OSError, ValueError, AttributeError):
        return False


def find_script():
    root = os.environ.get('WORK_AGENT_ROOT')
    if root:
        candidate = Path(root) / 'scripts' / 'memory_boot.py'
        if candidate.is_file():
            return candidate
    base = config_dir() / 'plugins'
    for name in NAMES:
        cached = [p for p in base.glob('cache/*/%s/*/scripts/memory_boot.py' % name) if p.is_file()]
        if cached:
            return max(cached, key=version_key)
    for candidate in sorted(base.glob('marketplaces/*/scripts/memory_boot.py')):
        if candidate.is_file() and is_main_plugin(candidate.parent.parent):
            return candidate
    return None


def main():
    script = find_script()
    if script is None:
        return
    # プラグイン自身のフック（hooks/hooks.json）が会話の始めに読み込むので、ここでも出すと二重になる。出さない
    # （hooks/hooks.json が無い古い版のプラグインのときだけ、この起動役が働く。WORK_AGENT_FORCE_LAUNCHER=1 で強制）
    if (script.parent.parent / 'hooks' / 'hooks.json').is_file() and os.environ.get('WORK_AGENT_FORCE_LAUNCHER') != '1':
        return
    try:
        data = sys.stdin.buffer.read() if not sys.stdin.isatty() else b''
    except (OSError, ValueError):
        data = b''
    env = dict(os.environ)
    env['PYTHONUTF8'] = '1'
    done = subprocess.run([sys.executable, '-X', 'utf8', str(script)] + sys.argv[1:], input=data,
                          stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env=env, timeout=BUDGET_SECONDS)
    if done.returncode == 0 and done.stdout:
        sys.stdout.buffer.write(done.stdout)
        sys.stdout.buffer.flush()


if __name__ == '__main__':
    try:
        main()
    except BaseException:  # どんな失敗でも会話を止めない
        pass
    sys.exit(0)
