"""Portfolio with a common objective, time budget and certificate semantics."""

from dataclasses import replace
import math
from time import perf_counter

from .bridge import bridge
from .ida import ida
from .macros import construct, macro
from .problem import replay
from .search import Grid, Solution, beam, best_first, goal_reachable, initial_placed, linear

METHODS = ("hybrid", "astar", "dijkstra", "weighted", "beam", "greedy", "macro", "construct", "bridge", "ida")


def solve(puzzle, *, method="hybrid", seconds=3.0, width=72, max_nodes=170_000):
    if puzzle.order is not None:
        raise ValueError("solve requires an absent ORDER; use replay to check submitted moves")
    if method not in METHODS:
        raise ValueError(f"unknown method {method!r}")
    if not math.isfinite(seconds) or seconds < 0 or width < 1 or max_nodes < 1:
        raise ValueError("time must be finite and nonnegative; width and max_nodes must be positive")
    started = perf_counter()
    deadline = started + seconds
    grid = Grid(puzzle)
    if min(grid.rows, grid.cols) == 1:
        return linear(puzzle, grid)
    bound = grid.score_bound(puzzle.board)
    base = Solution((), grid.k * initial_placed(puzzle.board), bound, "empty route", "stop")
    if base.optimal or perf_counter() >= deadline:
        return replace(base, reason="root bound" if base.optimal else "time limit")
    if grid.n <= 9:
        cap = max_nodes if max_nodes != 170_000 else 200_000
    else:
        cap = min(max_nodes, max(500, 4_000_000 // grid.n))
    best = base
    expanded = 0
    reason = base.reason

    def run(name, stage_deadline, **options):
        nonlocal best, bound, expanded, reason
        if best.score == bound or perf_counter() >= stage_deadline:
            return
        if name in ("astar", "dijkstra", "weighted"):
            result = best_first(puzzle, grid, stage_deadline, method=name, max_nodes=cap,
                                weight=3 if name == "weighted" else 1, incumbent=best)
        elif name in ("greedy", "beam"):
            stage_width = min(width, max(8, 36_000 // grid.n))
            result = beam(puzzle, grid, stage_deadline, width=stage_width, greedy=name == "greedy",
                          **options)
        elif name == "bridge":
            if grid.n <= 64 and goal_reachable(puzzle.board, grid):
                result = bridge(puzzle, grid, stage_deadline, width=max(400, width * 7))
            else:
                result = beam(puzzle, grid, stage_deadline, width=min(width, max(8, 36_000 // grid.n)))
        elif name == "ida":
            result = ida(puzzle, grid, stage_deadline)
        elif name == "construct":
            result = construct(puzzle, grid, stage_deadline, upper_bound=bound, **options)
        else:
            result = macro(puzzle, grid, stage_deadline, upper_bound=bound, **options)
        expanded += result.expanded
        if result.upper_bound is not None:
            bound = min(bound, result.upper_bound)
        if (result.score, -len(result.order)) > (best.score, -len(best.order)):
            best = result
        reason = result.reason

    if method != "hybrid":
        run(method, deadline)
    elif grid.n <= 9:
        run("astar", deadline)
    elif grid.n <= 25:
        reachable = goal_reachable(puzzle.board, grid)
        if reachable and sum(grid.tile_distance(t, i) for i, t in enumerate(puzzle.board) if t) < grid.k:
            run("ida", min(started + 0.12 * seconds, deadline))
        run("beam", min(started + 0.2 * seconds, deadline), weight=3)
        run("weighted", min(started + 0.43 * seconds, deadline))
        if reachable and grid.k > 2 * max(puzzle.costs):
            run("construct", min(started + 0.53 * seconds, deadline), axis=True)
            run("bridge", min(started + 0.88 * seconds, deadline))
        run("astar", deadline)
    else:
        misplaced = grid.n - 1 - initial_placed(puzzle.board)
        mean_distance = sum(grid.tile_distance(t, i)
                            for i, t in enumerate(puzzle.board) if t) // max(1, misplaced)
        near_goal = misplaced < min(0.45 * grid.n, 160)
        cheap = mean_distance * (5 if near_goal or grid.n <= 400 else 14) <= grid.k
        wide_economic_search = min(grid.rows, grid.cols) > 2
        if cheap or (grid.n <= 400 and wide_economic_search):
            cut = 0.88 if grid.n > 400 else 0.35
            run("construct", min(started + cut * seconds, deadline), axis=True)
        if grid.n <= 400 and near_goal:
            run("beam", min(started + 0.83 * seconds, deadline), weight=2)
        if not cheap or grid.n <= 400:
            run("macro", min(started + 0.93 * seconds, deadline), breadth=8)
        if perf_counter() < started + 0.96 * seconds:
            run("construct", deadline)
        if perf_counter() < started + 0.98 * seconds:
            run("macro", deadline, breadth=5, protect=0)
    if best.score == bound:
        reason = "bound matched"
    checked = replay(puzzle, best.order)
    if checked.score != best.score or checked.score > bound:
        raise RuntimeError("route or bound disagrees with independent replay")
    return replace(best, upper_bound=bound, reason=reason, expanded=expanded)
