"""Meet-in-the-middle beam search to improve complete solutions."""

from heapq import nsmallest
from time import perf_counter

from .search import Solution, goal_reachable, initial_placed, path, swapped


def bridge(puzzle, grid, deadline, *, width=320, weight=3):
    start = bytes(puzzle.board)
    goal = bytes((*range(1, grid.n), 0))
    k = grid.k
    bound = grid.score_bound(start)
    start_p = initial_placed(start)
    best_score, best_moves = k * start_p, ()
    if not goal_reachable(start, grid):
        return Solution((), best_score, bound, "full goal unreachable", "bridge")
    where = [0] * grid.n
    for i, tile in enumerate(start):
        where[tile] = i
    forward_dist = grid.table
    backward_dist = tuple(tuple(grid.distance(where[t], i) for i in range(grid.n))
                          for t in range(1, grid.n))
    if forward_dist is None:
        forward_dist = tuple(tuple(grid.distance(i, t - 1) for i in range(grid.n))
                             for t in range(1, grid.n))

    def remaining(state, table):
        return sum(table[tile-1][i] for i, tile in enumerate(state) if tile)

    frontiers = [[(start, start.index(0), 0, remaining(start, forward_dist), start_p, None)],
                 [(goal, grid.n - 1, 0, remaining(goal, backward_dist), grid.n-1, None)]]
    seen = [{start: (0, None)}, {goal: (0, None)}]
    expanded = 0
    depth = 0
    last_join = 0
    reason = "frontier exhausted"
    while all(frontiers) and best_score < bound:
        side = depth % 2
        depth += 1
        backward = side == 1
        table = backward_dist if backward else forward_dist
        next_layer = {}
        for board, blank, price, h, placed, trace in frontiers[side]:
            if expanded % 32 == 0 and perf_counter() >= deadline:
                return Solution(best_moves, best_score, bound, "time limit", "bridge", expanded)
            expanded += 1
            for source, direction in grid.edges[blank]:
                tile = board[source]
                cost_direction = direction ^ 1 if backward else direction
                g = price + grid.costs[cost_direction]
                target = table[tile-1]
                nh = h + target[blank] - target[source]
                child = swapped(board, blank, source)
                prior = seen[side].get(child)
                if prior is not None and prior[0] <= g:
                    continue
                np = placed + (tile == blank + 1) - (tile == source + 1)
                new_trace = (trace, (tile, cost_direction))
                if not backward and k * np - g > best_score:
                    best_score, best_moves = k * np - g, path(new_trace)
                other = seen[1-side].get(child)
                if other is not None:
                    profit = k * (grid.n - 1) - g - other[0]
                    if profit > best_score:
                        forward, reverse = (other[1], new_trace) if backward else (new_trace, other[1])
                        best_score = profit
                        best_moves = path(forward) + path(reverse)[::-1]
                        last_join = depth
                rank = (weight * nh + g, nh, -np if not backward else 0)
                older = next_layer.get(child)
                if older is None or rank < older[0]:
                    next_layer[child] = (rank, (child, source, g, nh, np, new_trace))
        frontiers[side] = [state for _, state in nsmallest(width, next_layer.values(), key=lambda x: x[0])]
        seen[side].update((s[0], (s[2], s[5])) for s in frontiers[side])
        if best_score >= k * (grid.n - 2) and depth - last_join > 36:
            reason = "joined and stalled"
            break
        if len(seen[side]) > 90_000:
            reason = "memory limit"
            break
    return Solution(best_moves, best_score, bound, reason, "bridge", expanded)
