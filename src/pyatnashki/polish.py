"""Optional parallel diversification of a verified incumbent route."""
from concurrent.futures import ThreadPoolExecutor
import json
import math
from pathlib import Path
import shutil
import subprocess

from .problem import DELTA, replay


def polish(puzzle, order, *, seconds=5, workers=1, seed=0):
    if not math.isfinite(seconds) or seconds < 0 or not 1 <= workers <= 32:
        raise ValueError("polish requires finite seconds >= 0 and 1..32 workers")
    order = tuple(order)
    original = replay(puzzle, order)
    if (not seconds or not 4 <= len(order) <= 2048 or len(puzzle.board) > 256
            or min(puzzle.costs) == 0
            or max(puzzle.costs) * (len(order) + len(puzzle.board) + 1) >= 2**49):
        return order
    node = shutil.which("node")
    if not node:
        raise ValueError("Install Node.js 18+ to use optional route polishing")
    board = puzzle.board
    worker = Path(__file__).with_name("window_search.js")

    def attempt(seed):
        reverse = seed % 2 == 0
        prices = puzzle.costs
        directions = [d for _, d in order]
        if reverse:
            prices = tuple(prices[d ^ 1] for d in range(4))
            directions = [d ^ 1 for d in reversed(directions)]
        request = dict(rows=puzzle.rows, cols=puzzle.cols, costs=prices,
                       board=original.board if reverse else board, order=directions,
                       seconds=seconds, seed=seed)
        job = subprocess.run([node, str(worker)], input=json.dumps(request),
                             capture_output=True, text=True, check=True)
        answer = json.loads(job.stdout)
        state = list(board)
        blank = state.index(0)
        moves = []
        found = answer["order"]
        if reverse:
            found = [d ^ 1 for d in reversed(found)]
        for d in found:
            dr, dc = DELTA[d]
            source = blank - dr * puzzle.cols - dc
            moves.append((state[source], d))
            state[blank], state[source] = state[source], 0
            blank = source
        checked = replay(puzzle, moves)
        if (checked.board != original.board or checked.cost != answer["cost"]
                or checked.cost > original.cost):
            raise RuntimeError("worker returned an inconsistent route")
        return checked.cost, len(moves), tuple(moves)

    with ThreadPoolExecutor(max_workers=workers) as pool:
        return min([(original.cost, len(order), order),
                    *pool.map(attempt, (1 + (seed * 97 + i) % (2**31) for i in range(workers)))])[2]
