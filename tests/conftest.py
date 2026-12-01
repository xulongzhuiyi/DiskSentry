from __future__ import annotations

import os
import time

import pytest

from disksentry.paths import PathGuard
from disksentry.storage import Storage


@pytest.fixture
def guard() -> PathGuard:
    return PathGuard()


@pytest.fixture
def tree(tmp_path):
    root = tmp_path / "tree"
    root.mkdir()
    (root / "a.txt").write_bytes(b"a" * 100)
    (root / "b.log").write_bytes(b"b" * 200)
    sub = root / "sub"
    sub.mkdir()
    (sub / "c.bin").write_bytes(b"c" * 300)
    try:
        os.symlink("..", sub / "loop")
    except OSError:
        pass
    hard1 = root / "hard1"
    hard1.write_bytes(b"h" * 400)
    try:
        os.link(hard1, root / "hard2")
    except OSError:
        pass
    (root / "中文 空格.txt").write_bytes(b"u" * 50)
    try:
        os.mkfifo(root / "fifo")
    except OSError:
        pass
    return root


@pytest.fixture
def storage(tmp_path):
    store = Storage(str(tmp_path / "test.db"))
    yield store
    store.close()


def set_mtime(path, days: float, now: float | None = None) -> None:
    now = now if now is not None else time.time()
    timestamp = now - days * 86400
    os.utime(path, (timestamp, timestamp))


def make_logs_tree(tmp_path):
    logs = tmp_path / "logs"
    logs.mkdir()
    now = time.time()
    files = {
        "old1.log": (100, 40),
        "old2.log": (200, 50),
        "new.log": (300, 1),
        "notes.txt": (400, 40),
    }
    for name, (size, days) in files.items():
        path = logs / name
        path.write_bytes(b"x" * size)
        set_mtime(path, days, now)
    sub = logs / "sub"
    sub.mkdir()
    (sub / "old3.log").write_bytes(b"y" * 500)
    set_mtime(sub / "old3.log", 45, now)
    return logs, now


@pytest.fixture
def logs_tree(tmp_path):
    return make_logs_tree(tmp_path)
