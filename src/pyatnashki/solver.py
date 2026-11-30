"""Portfolio with a common objective, time budget and certificate semantics."""

from dataclasses import replace
from concurrent.futures import ProcessPoolExecutor
import math
from time import perf_counter

from .bridge import bridge
from .fusion import fuse
from .goal_beam import goal_beam
from .ida import ida
from .macros import construct, macro
from .problem import replay
from .repair import repair
from .search import Grid, Solution, beam, best_first, goal_reachable, initial_placed, linear

METHODS = ("hybrid", "classic", "astar", "dijkstra", "weighted", "beam", "greedy",
           "macro", "construct", "bridge", "ida", "guided", "economic", "goal-beam")


def _search(puzzle, method, deadline, width, max_nodes, variant, incumbent=(), *, detours=True):
    started = perf_counter()
    seconds = max(0, deadline - started)
    grid = Grid(puzzle)
    if min(grid.rows, grid.cols) == 1:
        return linear(puzzle, grid)
    bound = grid.score_bound(puzzle.board)
    base = Solution((), grid.k * initial_placed(puzzle.board), bound, "empty route", "stop")
    if incumbent:
        score = replay(puzzle, incumbent).score
        if score > bound:
            raise RuntimeError("incumbent exceeds score bound")
        if score > base.score:
            base = Solution(incumbent, score, bound, "verified incumbent", "incumbent")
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
        elif name == "goal-beam" and grid.n <= 256:
            result = goal_beam(puzzle, grid, stage_deadline, width=width, variant=variant)
        elif name in ("guided", "goal-beam"):
            result = construct(puzzle, grid, stage_deadline, upper_bound=bound,
                               axis=bool(variant % 2), guided=1 + variant % 3)
            result = replace(result, method="guided")
        elif name == "economic":
            result = macro(puzzle, grid, stage_deadline, upper_bound=bound,
                           guided=1 + variant % 3, breadth=8 + variant % 9, protect=0)
            result = replace(result, method="economic")
        elif name == "construct":
            result = construct(puzzle, grid, stage_deadline, upper_bound=bound,
                               detours=detours, **options)
        else:
            result = macro(puzzle, grid, stage_deadline, upper_bound=bound,
                           detours=detours, **options)
        expanded += result.expanded
        if result.upper_bound is not None:
            bound = min(bound, result.upper_bound)
        if (result.score, -len(result.order)) > (best.score, -len(best.order)):
            best = result
        reason = result.reason

    if method != "classic":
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


def _quality(candidate):
    return candidate.score, -len(candidate.order)


def _portfolio(puzzle, deadline, width, max_nodes, variant, incumbent):
    started = perf_counter()
    seconds = max(0, deadline - started)
    n = len(puzzle.board)
    if n > 400 and max(puzzle.costs) == 0:
        return _search(puzzle, "construct", deadline, width, max_nodes, variant, incumbent)
    if n > 400 and variant == 0 and puzzle.k >= 2 * (puzzle.rows + puzzle.cols):
        # Long constructive and macro runs keep accumulating placements. A
        # restart halfway through is particularly costly at high reward.
        best = _search(puzzle, "classic", deadline, width, max_nodes, variant, incumbent)
        if (best.optimal or perf_counter() >= deadline
                or initial_placed(puzzle.board) < (n - 1) // 2):
            return best
        # The fast blank detour changes which nearby tiles are moved. Where
        # placements are already common, try the A* tie order with spare time.
        alternative = _search(puzzle, "classic", deadline, width, max_nodes, variant,
                              best.order, detours=False)
        return replace(max((best, alternative), key=_quality),
                       upper_bound=min(best.upper_bound, alternative.upper_bound),
                       expanded=best.expanded + alternative.expanded)
    # Keep the previous hybrid in the competition. Other lanes use different
    # widths, border orders and target boards, even when starting from scratch.
    primary = "classic" if variant % 4 == 0 else ("goal-beam" if n <= 256 else "economic")
    best = _search(puzzle, primary, started + 0.56 * seconds, width, max_nodes, variant, incumbent)
    bound, expanded = best.upper_bound, best.expanded
    routes = [best.order] if best.order else []
    if n > 400 and initial_placed(puzzle.board) < n // 4 and max(puzzle.costs):
        steps = ("economic", "guided", "macro")
    else:
        steps = ("guided", "goal-beam" if n <= 256 else "economic", "guided")
    for i, method in enumerate(steps):
        if best.score == bound or perf_counter() >= deadline:
            break
        stop = min(deadline, perf_counter() + (deadline - perf_counter()) / (len(steps) - i + 0.4))
        found = _search(puzzle, method, stop, width, max_nodes, variant+i, best.order)
        expanded += found.expanded
        bound = min(bound, found.upper_bound)
        if found.order and found.order not in routes:
            routes.append(found.order)
        best = max((best, found), key=_quality)
    if best.score < bound and perf_counter() < deadline:
        if len(routes) > 1 and sum(map(len, routes)) * n <= 150_000:
            order, _ = fuse(puzzle, routes)
            found = replace(best, order=order, score=replay(puzzle, order).score, method="fusion")
            best = max((best, found), key=_quality)
        if 4 <= len(best.order) <= 500 and n <= 256 and perf_counter() < deadline:
            order = repair(puzzle, best.order, seconds=deadline-perf_counter())
            found = replace(best, order=order, score=replay(puzzle, order).score, method="repair")
            best = max((best, found), key=_quality)
    if replay(puzzle, best.order).score != best.score or best.score > bound:
        raise RuntimeError("portfolio result disagrees with replay or proof")
    return replace(best, upper_bound=bound, expanded=expanded,
                   reason="bound matched" if best.score == bound else best.reason)


def solve(puzzle, *, method="hybrid", seconds=3.0, width=72, max_nodes=170_000,
          workers=1, seed=0, incumbent=()):
    if puzzle.order is not None:
        raise ValueError("solve requires an absent ORDER; use replay to check submitted moves")
    if method not in METHODS:
        raise ValueError(f"unknown method {method!r}")
    if not math.isfinite(seconds) or seconds < 0 or width < 1 or max_nodes < 1:
        raise ValueError("time must be finite and nonnegative; width and max_nodes must be positive")
    if not 1 <= workers <= 32:
        raise ValueError("workers must be in 1..32")
    incumbent = tuple(incumbent)
    if incumbent:
        replay(puzzle, incumbent)
    deadline = perf_counter() + seconds
    if method != "hybrid" or len(puzzle.board) <= 9 or min(puzzle.rows, puzzle.cols) == 1:
        return _search(puzzle, "classic" if method == "hybrid" else method, deadline,
                       width, max_nodes, seed, incumbent)
    if workers == 1 or not seconds:
        return _portfolio(puzzle, deadline, width, max_nodes, seed, incumbent)
    with ProcessPoolExecutor(max_workers=workers-1) as pool:
        jobs = [pool.submit(_portfolio, puzzle, deadline, max(4, width * (2+i) // 3),
                            max_nodes, seed+i, incumbent) for i in range(1, workers)]
        candidates = [_portfolio(puzzle, deadline, width, max_nodes, seed, incumbent),
                      *(job.result() for job in jobs)]
    best = max(candidates, key=_quality)
    upper = min(x.upper_bound for x in candidates)
    if best.score > upper:
        raise RuntimeError("worker results disagree on score bound")
    return replace(best, upper_bound=upper, expanded=sum(x.expanded for x in candidates))
