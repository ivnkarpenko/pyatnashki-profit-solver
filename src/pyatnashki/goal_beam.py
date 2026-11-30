"""Beam search towards a reachable full or one-tile-short finish."""

from bisect import bisect_left
from heapq import nsmallest
from time import perf_counter

from .search import Solution, goal_reachable, initial_placed, path, swapped


def goal_beam(puzzle, grid, deadline, *, width, variant=0):
    root = bytes(puzzle.board)
    bound = grid.score_bound(root)
    placed = initial_placed(root)
    best, saved = grid.k * placed, None
    expanded = 0

    def result(reason):
        return Solution(path(saved), best, bound, reason, "goal-beam", expanded)

    weights = (1 + sum(grid.costs[:2]), 1 + sum(grid.costs[2:]))
    unit = min(weights)
    targets = [grid.n - 1, *range(grid.n - 1)]
    if not goal_reachable(root, grid):
        # A transposition of the solved blank with a tile on its own colour
        # changes the reachability class. Try different cheap such endpoints.
        last = grid.n - 1
        choices = []
        for cell, tile in enumerate(root):
            if tile and grid.taxicab(tile - 1, last) % 2 == 0:
                delta = grid.distance(cell, last) - grid.tile_distance(tile, cell)
                choices.append((delta, grid.taxicab(tile - 1, last), tile))
        if not choices:
            return result("no reachable target")
        choices.sort()
        tile = choices[variant % min(4, len(choices))][2]
        targets[0], targets[tile] = targets[tile], last

    coords = grid.coordinates
    goals = [coords[cell] for cell in targets]
    distances = [tuple(abs(r - rr) * weights[0] + abs(c - cc) * weights[1]
                       for rr, cc in coords) for r, c in goals]

    def conflict(board, axis, line):
        cells = (range(line * grid.cols, (line + 1) * grid.cols) if axis == 0
                 else range(line, grid.n, grid.cols))
        tails = []
        skipped = 0
        for cell in cells:
            tile = board[cell]
            if tile and goals[tile][axis] == line:
                along = goals[tile][1 - axis]
                i = bisect_left(tails, along)
                if i == len(tails):
                    tails.append(along)
                else:
                    tails[i] = along
                    skipped += 1
        return 2 * weights[axis] * skipped

    h = sum(distances[t][i] for i, t in enumerate(root) if t)
    h += sum(conflict(root, axis, line) for axis, count in enumerate((grid.rows, grid.cols))
             for line in range(count))
    blank = root.index(0)
    frontier = [(root, blank, -1, 0, h, placed, None)]
    # A bounded history avoids loops on large boards. Forgetting a state
    # only affects search quality; this beam never certifies pruned states.
    seen = {root: 0}
    bias = (1, 3, 0, 2)[variant % 4]
    edges = [row[variant % len(row):] + row[:variant % len(row)] for row in grid.edges]
    max_depth = max(80, 6 * sum(grid.taxicab(i, targets[t]) for i, t in enumerate(root) if t))
    for _ in range(max_depth):
        candidates = {}
        for board, hole, previous, paid, h, placed, trace in frontier:
            if expanded % 16 == 0 and perf_counter() >= deadline:
                return result("time limit")
            expanded += 1
            for source, direction in edges[hole]:
                if source == previous:
                    continue
                tile = board[source]
                cost = paid + grid.costs[direction]
                child = swapped(board, hole, source)
                if child in seen and seen[child] <= cost:
                    continue
                prior = candidates.get(child)
                if prior is not None and prior[1][3] <= cost:
                    continue
                np = placed + (tile == hole + 1) - (tile == source + 1)
                child_trace = trace, (tile, direction)
                score = grid.k * np - cost
                if score > best:
                    best, saved = score, child_trace
                    if best == bound:
                        return result("bound matched")
                nh = h + distances[tile][hole] - distances[tile][source]
                axis = direction // 2
                line = goals[tile][axis]
                if line == coords[hole][axis] or line == coords[source][axis]:
                    nh += conflict(child, axis, line) - conflict(board, axis, line)
                if nh == 0:
                    return result("reached target")
                # The score of a prefix and the guide to a distant finish
                # use different units. K must not drown out tile travel.
                rank = (4 * nh - bias * unit * np + cost, nh, -np)
                candidates[child] = rank, (child, source, hole, cost, nh, np, child_trace)
        if not candidates:
            break
        frontier = [node for _, node in nsmallest(width, candidates.values(), key=lambda x: x[0])]
        if len(seen) > max(1024, 80 * width):
            seen.clear()
        seen.update((node[0], node[3]) for node in frontier)
    return result("beam exhausted")
