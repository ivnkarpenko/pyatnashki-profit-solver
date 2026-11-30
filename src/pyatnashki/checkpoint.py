"""Portable verified route checkpoints. Original inputs are never overwritten."""

from contextlib import contextmanager
from dataclasses import replace
from hashlib import sha256
import os
from pathlib import Path
import re
import tempfile

from .problem import DELTA, format_result, parse, replay
from .search import Grid


def identity(puzzle):
    return sha256(format_result(puzzle, None).encode()).hexdigest()


def atomic_text(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        tmp = Path(f.name)
        try:
            f.write(text.encode("utf8"))
            f.flush()
            os.fsync(f.fileno())
        except BaseException:
            f.close()
            tmp.unlink(missing_ok=True)
            raise
    try:
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


@contextmanager
def field_lock(path):
    """The OS releases the advisory lock even after interruption."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a+b") as lock:
        if os.name == "nt":
            import msvcrt
            if not lock.tell():
                lock.write(b"0")
                lock.flush()
            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


def directions_to_order(puzzle, directions):
    board = list(puzzle.board)
    hole = board.index(0)
    order = []
    for code in directions:
        d = "UDLR".index(code)
        r, c = divmod(hole, puzzle.cols)
        dr, dc = DELTA[d]
        r, c = r-dr, c-dc
        if not (0 <= r < puzzle.rows and 0 <= c < puzzle.cols):
            raise ValueError("worker step leaves the board")
        source = r*puzzle.cols+c
        order.append((board[source], d))
        board[hole], board[source] = board[source], 0
        hole = source
    return tuple(order)


class Record:
    def __init__(self, puzzle, path):
        self.puzzle = replace(puzzle, order=None)
        self.path = path
        self.order = ()
        self.result = replay(puzzle, ())
        self.upper = Grid(puzzle).score_bound(puzzle.board)
        self.attempt = 0
        self.digest = identity(puzzle)
        self.consider(puzzle.order or ())
        if path.exists():
            text = path.read_text(encoding="utf8")
            stored = parse(text)
            if identity(stored) != self.digest or stored.order is None:
                raise ValueError(f"{path}: checkpoint belongs to different input or lacks ORDER")
            self.consider(stored.order)
            for name in ("NEXT_ATTEMPT", "UPPER_BOUND"):
                entries = re.findall(rf"^-- {name} (\d+)$", text, re.MULTILINE)
                if len(entries) != 1:
                    raise ValueError(f"{path}: invalid {name}")
                if name == "NEXT_ATTEMPT":
                    self.attempt = int(entries[0])
                else:
                    self.tighten(int(entries[0]))

    def tighten(self, upper):
        if upper < self.result.score:
            raise ValueError("upper bound contradicts verified route")
        self.upper = min(self.upper, upper)

    def consider(self, order):
        checked = replay(self.puzzle, order)
        if checked.score > self.upper:
            raise ValueError("route exceeds the current bound")
        if (checked.score, -len(order)) <= (self.result.score, -len(self.order)):
            return False
        self.order, self.result = tuple(order), checked
        return True

    def save(self):
        text = format_result(self.puzzle, self.order, self.result,
                             optimal=self.result.score == self.upper, upper_bound=self.upper)
        atomic_text(self.path, text + f"-- NEXT_ATTEMPT {self.attempt}\n")
