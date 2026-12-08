"""Version-checked file writes and a lock shared by local workflows."""
import contextlib
import hashlib
import os
from pathlib import Path
import tempfile

from file_lock import file_lock
import vault_format


def ensure_writable(path):
    """path が記憶フォルダの中にあり、その形式がこのプラグインより新しいときは、vault_format.FormatTooNew で止める（読むだけにする）。
    記憶フォルダは、path の親をたどって最初に見つかる .agent/format.json の持ち主とする。印が無ければ何もしない。"""
    try:
        parents = list(Path(path).resolve().parents)[:12]
    except (OSError, RuntimeError, ValueError):
        return
    for folder in parents:
        if (folder / '.agent' / vault_format.MARKER).is_file():
            vault_format.ensure_writable(folder)
            return


def digest(path):
    path = Path(path)
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None


def write_checked(path, content, expected):
    path = Path(path)
    ensure_writable(path)   # 新しい形式の記憶フォルダには書かない
    if digest(path) != expected:
        raise ValueError(f'同時更新を検出しました: {path}')
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
            temporary = Path(f.name)
            f.write(content)
            f.flush()
            os.fsync(f.fileno())
        if digest(path) != expected:
            raise ValueError(f'保存直前の更新を検出しました: {path}')
        os.replace(temporary, path)
        if path.read_bytes() != content:
            raise ValueError(f'保存の読戻しが一致しません: {path}')
    finally:
        if temporary and temporary.exists():
            temporary.unlink()


@contextlib.contextmanager
def lock(path):
    with file_lock(path):
        yield
