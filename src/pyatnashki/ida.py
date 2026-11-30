"""IDA* for the complete goal and valid intermediate partial answers."""

from bisect import bisect_left
from collections import deque
from functools import lru_cache
from time import perf_counter

from .search import Solution, goal_reachable, initial_placed


class _Timeout(Exception):
    pass


@lru_cache(maxsize=12)
def walking_table(lines, slots):
    """Exact number of axis moves in the projection onto line populations."""
    bits = slots.bit_length()
    mask = (1 << bits) - 1
    increment = tuple(tuple(1 << (bits * (i * lines + j)) for j in range(lines))
                      for i in range(lines))
    root = sum((slots - (i == lines - 1)) * increment[i][i] for i in range(lines))
    distance = {root: 0}
    queue = deque([(root, lines - 1)])
    while queue:
        state, blank = queue.popleft()
        cost = distance[state] + 1
        for source in (blank-1, blank+1):
            if 0 <= source < lines:
                for target in range(lines):
                    unit = increment[source][target]
                    if state & (mask * unit):
                        child = state - unit + increment[blank][target]
                        if child not in distance:
                            distance[child] = cost
                            queue.append((child, source))
    return distance, increment


def ida(puzzle, grid, deadline):
    """Use symmetric edge weights after removing the fixed goal potential."""
    root = puzzle.board
    blank0 = root.index(0)
    root_bound = grid.score_bound(root)
    best = puzzle.k * initial_placed(root)
    saved = ()
    method = "ida"
    vertical = puzzle.costs[0] + puzzle.costs[1]
    horizontal = puzzle.costs[2] + puzzle.costs[3]
    if best == root_bound:
        return Solution((), best, best, "root bound", method)
    if not goal_reachable(root, grid) or not min(vertical, horizontal) or grid.n > 25:
        return Solution((), best, root_bound, "full-goal IDA* inapplicable", method)
    board = bytearray(root)
    route = []
    visited = 0
    rows, cols = grid.rows, grid.cols
    coordinates = grid.coordinates
    destinations = ((-1, -1), *coordinates[:-1])
    axis_cost = (vertical, vertical, horizontal, horizontal)
    distance = tuple(tuple(abs(r - rt) * vertical + abs(c - ct) * horizontal
                           for r, c in coordinates) for rt, ct in destinations)

    def row_conflict(row):
        increasing = []
        length = 0
        for c in range(cols):
            tile = board[row * cols + c]
            if tile and destinations[tile][0] == row:
                target = destinations[tile][1]
                slot = bisect_left(increasing, target)
                if slot == len(increasing):
                    increasing.append(target)
                else:
                    increasing[slot] = target
                length += 1
        return 2 * vertical * (length - len(increasing))

    def col_conflict(col):
        increasing = []
        length = 0
        for r in range(rows):
            tile = board[r * cols + col]
            if tile and destinations[tile][1] == col:
                target = destinations[tile][0]
                slot = bisect_left(increasing, target)
                if slot == len(increasing):
                    increasing.append(target)
                else:
                    increasing[slot] = target
                length += 1
        return 2 * horizontal * (length - len(increasing))

    # Updating conflict on only the adjacent lines avoids a full-board scan.
    affected = {}
    for blank, neighbors in enumerate(grid.edges):
        r, c = coordinates[blank]
        for source, direction in neighbors:
            rr, cc = coordinates[source]
            if direction < 2:
                lines = ((row_conflict, r), (row_conflict, rr), (col_conflict, c))
            else:
                lines = ((row_conflict, r), (col_conflict, c), (col_conflict, cc))
            affected[blank, source] = lines

    h0 = (sum(distance[tile][i] for i, tile in enumerate(board) if tile)
          + sum(row_conflict(r) for r in range(rows)) + sum(col_conflict(c) for c in range(cols)))
    row_table, row_unit = walking_table(rows, cols) if rows <= 4 else ({}, None)
    col_table, col_unit = walking_table(cols, rows) if cols <= 4 else ({}, None)
    row_key = (sum(row_unit[r][destinations[tile][0]] for (r, _), tile in zip(coordinates, board) if tile)
               if row_unit else 0)
    col_key = (sum(col_unit[c][destinations[tile][1]] for (_, c), tile in zip(coordinates, board) if tile)
               if col_unit else 0)

    def lower_bound(conflict, rv, cv):
        return max(conflict, row_table.get(rv, 0) * vertical + col_table.get(cv, 0) * horizontal)

    threshold = lower_bound(h0, row_key, col_key)
    # For fixed endpoints the difference between twice the directed price
    # and the symmetric axis price is independent of the route.
    offset = (2 * sum(grid.tile_distance(t, i) for i, t in enumerate(root) if t)
              - sum(distance[t][i] for i, t in enumerate(root) if t))
    partial = grid.partial_bound(root)

    def dfs(blank, previous, placed, paid, g, h, rv, cv):
        nonlocal visited, best, saved, following
        visited += 1
        if visited % 64 == 0 and perf_counter() >= deadline:
            raise _Timeout
        profit = puzzle.k * placed - paid
        if profit > best:
            best, saved = profit, tuple(route)
        lower = g + lower_bound(h, rv, cv)
        if lower > threshold:
            if following is None or lower < following:
                following = lower
            return None
        if placed == grid.n - 1:
            return paid
        state = bytes(board)
        if state in seen and g >= seen[state]:
            return None
        if len(seen) < 250_000:
            seen[state] = g
        if len(route) >= 120:
            raise _Timeout
        choices = []
        for source, direction in grid.edges[blank]:
            if source == previous:
                continue
            tile = board[source]
            functions = affected[blank, source]
            before = sum(f(i) for f, i in functions)
            board[blank], board[source] = tile, 0
            nh = h + distance[tile][blank] - distance[tile][source]
            nh += sum(f(i) for f, i in functions) - before
            board[blank], board[source] = 0, tile
            r, c = coordinates[blank]
            rr, cc = coordinates[source]
            rt, ct = destinations[tile]
            nxt_row = rv + row_unit[r][rt] - row_unit[rr][rt] if row_unit else 0
            nxt_col = cv + col_unit[c][ct] - col_unit[cc][ct] if col_unit else 0
            score = axis_cost[direction] + lower_bound(nh, nxt_row, nxt_col)
            choices.append((score, source, direction, tile, nh, nxt_row, nxt_col))
        for _, source, direction, tile, nh, nxt_row, nxt_col in sorted(choices):
            board[blank], board[source] = tile, 0
            route.append((tile, direction))
            cost = dfs(source, blank, placed + (tile == blank + 1) - (tile == source + 1),
                       paid + puzzle.costs[direction], g + axis_cost[direction], nh, nxt_row, nxt_col)
            route.pop()
            board[blank], board[source] = 0, tile
            if cost is not None:
                return cost
        return None

    reason = "full-goal frontier exhausted"
    try:
        while perf_counter() < deadline:
            following = None
            seen = {}
            price = dfs(blank0, -1, initial_placed(root), 0, 0, h0, row_key, col_key)
            if price is not None:
                full_score = puzzle.k * (grid.n - 1) - price
                bound = min(root_bound, max(full_score, partial))
                return Solution(saved, best, bound, "minimum full-goal cost proven", method, visited)
            if following is None:
                break
            threshold = following
        if perf_counter() >= deadline:
            reason = "time limit"
    except _Timeout:
        reason = "time or depth limit"
    full_cost_floor = (threshold + offset + 1) // 2
    bound = min(root_bound, max(partial, puzzle.k * (grid.n - 1) - full_cost_floor))
    return Solution(saved, best, bound, reason, method, visited)
