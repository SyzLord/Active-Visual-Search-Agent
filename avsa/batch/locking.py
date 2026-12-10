"""Nonblocking process lock held independently of SQLite transactions."""

from contextlib import contextmanager
import errno
import os
from pathlib import Path


if os.name == "nt":
    import msvcrt

    def _lock(handle):
        handle.seek(0)
        msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
else:
    import fcntl

    def _lock(handle):
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)


class WriterBusy(ValueError):
    """A different process owns this batch's write lock."""


@contextmanager
def exclusive(path: Path):
    lock_path = path.with_name(path.name + ".lock")
    # The file must outlive its lock holders. Unlinking it could give a second
    # process a different file to lock while the first process is still active.
    with lock_path.open("a+b", buffering=0) as handle:
        try:
            _lock(handle)
        except OSError as exc:
            if exc.errno not in (errno.EACCES, errno.EAGAIN, errno.EDEADLK) and getattr(exc, "winerror", None) != 33:
                raise
            raise WriterBusy("该进度文件已有一个批量进程在写入") from exc
        yield
