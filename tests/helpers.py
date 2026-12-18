"""試験の共通の準備（標準ライブラリだけ）。"""
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'scripts'))

# 索引（SQLite）の置き場は仮のフォルダへ。背景の作り直しの起動は止める（試験が本物の ~/.work-agent に書かない・勝手に作り物が増えない）。
# 個々の試験で上書きしてよい。discover は全部の試験を先に読み込むので、ここで1回決めれば全体に効く
os.environ.setdefault('WORK_AGENT_INDEX_DIR', tempfile.mkdtemp(prefix='wa-index-'))
os.environ.setdefault('WORK_AGENT_INDEX_SPAWN', '0')
