"""Stream, independently verify and retain improvements from CPU route workers."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import subprocess
from threading import Lock

from .checkpoint import directions_to_order
from .problem import replay


def applicable(puzzle, order):
    return len(puzzle.board) <= 100 and max(puzzle.costs) <= 1000 and 4 <= len(order) <= 2048


def native_polish(puzzle, order, exe, seconds, workers, seed=0, on_improvement=None):
    best = tuple(order)
    start = replay(puzzle, order)
    if not applicable(puzzle, order) or seconds <= 0:
        return best
    quality = start.cost, len(order)
    lock = Lock()
    def worker(i):
        nonlocal best, quality
        reverse = (seed+i) % 2 == 1
        codes = [d for _, d in order]
        prices = puzzle.costs
        if reverse:
            codes = [d^1 for d in reversed(codes)]
            prices = tuple(prices[d^1] for d in range(4))
        worker_seed = (seed*1009 + i*65537 + 17) % 2**32
        request = [puzzle.rows, puzzle.cols, worker_seed, seconds, *prices,
                   *(start.board if reverse else puzzle.board), "".join("UDLR"[d] for d in codes)]
        with subprocess.Popen([str(Path(exe).resolve())], stdin=subprocess.PIPE,
                              stdout=subprocess.PIPE, text=True) as job:
            job.stdin.write(" ".join(map(str, request)) + "\n")
            job.stdin.close()
            for line in job.stdout:
                price, directions = line.rstrip("\r\n").split(" ", 1)
                if reverse:
                    directions = directions[::-1].translate(str.maketrans("UDLR","DURL"))
                candidate = directions_to_order(puzzle, directions)
                checked = replay(puzzle, candidate)
                if checked.board != start.board or checked.cost != int(price):
                    raise ValueError("native worker returned an inconsistent route")
                with lock:
                    if (checked.cost, len(candidate)) < quality:
                        best, quality = candidate, (checked.cost, len(candidate))
                        if on_improvement:
                            on_improvement(candidate)
            if job.wait() != 0:
                raise ValueError("native route worker failed")
    with ThreadPoolExecutor(workers) as pool:
        list(pool.map(worker, range(workers)))
    return best
