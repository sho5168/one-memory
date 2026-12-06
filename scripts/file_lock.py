"""プロセス間のファイルロック（Windows は msvcrt、macOS・Linux は fcntl）。

どの OS でも同じ挙動にする: ロックファイルの先頭1バイトを待たずに（ノンブロッキングで）ロックし、
取れなければ OSError（busy_message を渡したときは ValueError）を投げる。閉じるときに解除する。
"""
import contextlib
import os
from pathlib import Path

if os.name == 'nt':
    import msvcrt

    def _acquire(handle):
        msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)

    def _release(handle):
        msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
else:
    import fcntl

    def _acquire(handle):
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)

    def _release(handle):
        fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


@contextlib.contextmanager
def file_lock(path, busy_message=None):
    """path のロックファイルを取る。取れなければ OSError（busy_message があれば ValueError）。"""
    path = Path(path)
    if os.path.islink(str(path)):   # リンク（切れたリンクも）はたどらない。リンクの行き先にロックファイルを作らない
        if busy_message is None:
            raise OSError('ロックファイルがシンボリックリンクです（使いません）: %s' % path)
        raise ValueError('ロックファイルがシンボリックリンクです（使いません）')
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('a+b') as handle:
        # 先頭を読まずに大きさで判断する（Windows では他のプロセスがロック中の範囲を読むと失敗する）
        handle.seek(0, os.SEEK_END)
        if handle.tell() == 0:
            handle.write(b'0')
            handle.flush()
        handle.seek(0)
        try:
            _acquire(handle)
        except OSError:
            if busy_message is None:
                raise
            raise ValueError(busy_message)
        try:
            yield
        finally:
            handle.seek(0)
            _release(handle)


if __name__ == '__main__':
    import tempfile
    with tempfile.TemporaryDirectory() as folder:
        target = Path(folder) / 'sub' / 'x.lock'
        with file_lock(target):
            try:
                with file_lock(target, busy_message='busy'):
                    raise SystemExit('二重にロックできてしまいました')
            except ValueError as error:
                assert str(error) == 'busy'
        with file_lock(target):
            pass
    print('file_lock self-test passed')
