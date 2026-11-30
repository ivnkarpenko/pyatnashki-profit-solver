"""Objective bounds, exact search and search over individual moves."""

from bisect import bisect_left
from dataclasses import dataclass
from heapq import heappop, heappush, nlargest
from itertools import count
from time import perf_counter

from .problem import DELTA, replay


class Grid:
    def __init__(self, puzzle):
        self.rows, self.cols = puzzle.rows, puzzle.cols
        self.n = self.rows * self.cols
        self.k = puzzle.k
        self.costs = puzzle.costs
        self.coordinates = tuple(divmod(i, self.cols) for i in range(self.n))
        self.edges = tuple(self.neighbors(i) for i in range(self.n))
        self.direction = tuple(dict(row) for row in self.edges)
        self.table = None
        if self.n <= 64:
            self.table = tuple(tuple(self.distance(i, tile - 1) for i in range(self.n))
                               for tile in range(1, self.n))

    def neighbors(self, cell):
        row, col = self.coordinates[cell]
        return tuple(((row - dr) * self.cols + col - dc, direction)
                     for direction, (dr, dc) in enumerate(DELTA)
                     if 0 <= row - dr < self.rows and 0 <= col - dc < self.cols)

    def distance(self, origin, target):
        """Price of a tile moving from origin to target without obstacles."""
        r1, c1 = self.coordinates[origin]
        r2, c2 = self.coordinates[target]
        dr, dc = r2 - r1, c2 - c1
        return abs(dr) * self.costs[int(dr > 0)] + abs(dc) * self.costs[2 + int(dc > 0)]

    def taxicab(self, a, b):
        r1, c1 = self.coordinates[a]
        r2, c2 = self.coordinates[b]
        return abs(r1 - r2) + abs(c1 - c2)

    def tile_distance(self, tile, cell):
        return self.table[tile - 1][cell] if self.table is not None else self.distance(cell, tile - 1)

    def partial_bound(self, board):
        """Bound finishes with one missing reward separately from all other finishes."""
        return self._partial_bound(board, goal_reachable(board, self))

    def _partial_bound(self, board, reachable):
        # With exactly one misplaced tile the endpoint is uniquely determined
        # by its label: swap that tile with the blank in the canonical goal.
        distance = potential = 0
        smallest = second = self.k
        last = self.n - 1
        line = min(self.rows, self.cols) == 1
        best_delta = None
        for cell, tile in enumerate(board):
            if not tile:
                continue
            d = self.tile_distance(tile, cell)
            distance += d
            gain = max(0, self.k - d)
            potential += gain
            if gain < smallest:
                smallest, second = gain, smallest
            elif gain < second:
                second = gain
            if line or bool(self.taxicab(tile - 1, last) % 2) == reachable:
                delta = self.distance(cell, last) - d
                if best_delta is None or delta < best_delta:
                    best_delta = delta
        # Ignoring all travel by two unplaced tiles costs at least the two
        # smallest nonnegative individual contributions to this relaxation.
        partial = max(0, potential - smallest - second)
        if best_delta is not None:
            partial = max(partial, self.k * (self.n - 2) - distance - best_delta)
        return partial

    def full_cost_bound(self, board, *, displaced=None):
        """Directed Manhattan plus unavoidable departures from goal lines."""
        rows = [[] for _ in range(self.rows)]
        cols = [[] for _ in range(self.cols)]
        extra_row = extra_col = distance = 0
        for cell, tile in enumerate(board):
            if not tile:
                continue
            r, c = self.coordinates[cell]
            target = self.n - 1 if tile == displaced else tile - 1
            tr, tc = self.coordinates[target]
            distance += self.distance(cell, target) if tile == displaced else self.tile_distance(tile, cell)
            # Each tile outside a longest increasing subsequence must leave
            # this line and come back before the line can be in goal order.
            for tails, target, same, axis in ((rows[r], tc, r == tr, 0),
                                              (cols[c], tr, c == tc, 1)):
                if same:
                    i = bisect_left(tails, target)
                    if i == len(tails):
                        tails.append(target)
                    else:
                        tails[i] = target
                        extra_row += axis == 0
                        extra_col += axis == 1
        return (distance + extra_row * sum(self.costs[:2])
                + extra_col * sum(self.costs[2:]))

    def partial_bound_with_floor(self, board, full_floor):
        """For proof runs, check each possible one-missing-tile endpoint."""
        if self.n < 3 or min(self.rows, self.cols) == 1:
            return self.partial_bound(board)
        profits = sorted(max(0, self.k-self.tile_distance(t, i))
                         for i, t in enumerate(board) if t)
        best = sum(profits[2:])
        reachable = goal_reachable(board, self)
        last = self.n-1
        for tile in range(1, self.n):
            goal = tile-1
            if bool(self.taxicab(goal,last) % 2) != reachable:
                continue
            cost = self.full_cost_bound(board, displaced=tile)
            if last in self.direction[goal]:
                # This endpoint can be completed in exactly one more move.
                cost = max(cost, full_floor-self.costs[self.direction[goal][last]])
            best = max(best, self.k*(self.n-2)-cost)
        return best

    def score_bound(self, board):
        reachable = goal_reachable(board, self)
        partial = self._partial_bound(board, reachable)
        if not reachable:
            return partial
        return max(partial, self.k * (self.n - 1) - self.full_cost_bound(board))


def goal_reachable(board, grid):
    if min(grid.rows, grid.cols) == 1:
        return all(tile == i for i, tile in enumerate((t for t in board if t), 1))
    # Parity of a permutation of all objects, including the blank.
    seen = bytearray(grid.n)
    parity = 0
    for i in range(grid.n):
        while not seen[i]:
            seen[i] = 1
            i = (board[i] or grid.n) - 1
            if not seen[i]:
                parity ^= 1
    return parity == grid.taxicab(board.index(0), grid.n - 1) % 2


@dataclass(frozen=True, slots=True)
class Solution:
    order: tuple
    score: int
    upper_bound: int | None
    reason: str
    method: str
    expanded: int = 0

    @property
    def optimal(self):
        return self.score == self.upper_bound


def initial_placed(board):
    return sum(tile == i for i, tile in enumerate(board, 1))


def swapped(board, blank, source):
    new = bytearray(board) if isinstance(board, bytes) else list(board)
    new[blank], new[source] = new[source], 0
    return bytes(new) if isinstance(board, bytes) else tuple(new)


def path(trace):
    moves = []
    while trace is not None:
        trace, move = trace
        moves.append(move)
    return tuple(reversed(moves))


def linear(puzzle, grid):
    best_profit, best_path = puzzle.k * initial_placed(puzzle.board), ()
    start = puzzle.board.index(0)
    for step in (-1, 1):
        blank, placed, price, route = start, initial_placed(puzzle.board), 0, []
        while 0 <= blank + step < grid.n:
            source = blank + step
            tile = puzzle.board[source]
            direction = grid.direction[blank][source]
            placed += (tile == blank + 1) - (tile == source + 1)
            price += puzzle.costs[direction]
            route.append((tile, direction))
            blank = source
            profit = puzzle.k * placed - price
            if profit > best_profit:
                best_profit, best_path = profit, tuple(route)
    return Solution(best_path, best_profit, best_profit, "line exhausted", "line")


def best_first(puzzle, grid, deadline, *, method="astar", max_nodes=170_000, weight=1, incumbent=None):
    root = bytes(puzzle.board) if grid.n <= 256 else puzzle.board
    k = puzzle.k
    root_g = 0
    potential = sum(max(0, k - grid.tile_distance(t, i)) for i, t in enumerate(root) if t)
    parity_limit = not goal_reachable(root, grid)
    initial_bound = grid.score_bound(root)
    best_trace, best_score = None, k * initial_placed(root)
    best_order = ()
    if incumbent is not None and incumbent.score > best_score:
        best_score, best_order = incumbent.score, incumbent.order
    if best_score == initial_bound:
        return Solution(best_order, best_score, best_score, "root bound", method)
    max_reward = k * (grid.n - 1)
    serial = count()
    heap = []
    best_cost = {root: 0}

    def enqueue(g, board, blank, p, pot, bound, trace):
        h = max_reward - bound
        priority = g if method == "dijkstra" else g + weight * h
        heappush(heap, (priority, h, next(serial), g, board, blank, p, pot, bound - g, trace))

    enqueue(root_g, root, root.index(0), initial_placed(root), potential, initial_bound, None)
    expanded = 0
    reason = "frontier exhausted"
    truncated_bound = None
    while heap:
        if method == "astar" and max_reward - heap[0][0] <= best_score:
            reason = "frontier bound"
            break
        if expanded % 32 == 0 and perf_counter() >= deadline:
            reason = "time limit"
            break
        if len(best_cost) >= max_nodes:
            reason = "memory limit"
            break
        _, _, _, g, board, blank, placed, pot, ub, trace = heappop(heap)
        if g != best_cost[board] or ub <= best_score:
            continue
        expanded += 1
        for source, direction in grid.edges[blank]:
            tile = board[source]
            new_g = g + puzzle.costs[direction]
            new_p = placed + (tile == blank + 1) - (tile == source + 1)
            profit = k * new_p - new_g
            move = (tile, direction)
            if profit > best_score:
                best_score, best_trace = profit, (trace, move)
            new_pot = (pot + max(0, k - grid.tile_distance(tile, blank))
                       - max(0, k - grid.tile_distance(tile, source)))
            if new_pot - new_g <= best_score:
                continue
            child = swapped(board, blank, source)
            if child in best_cost and new_g >= best_cost[child]:
                continue
            bound = new_pot
            if parity_limit:
                bound -= min(max(0, k - grid.tile_distance(t, i)) for i, t in enumerate(child) if t)
            if bound - new_g <= best_score:
                continue
            best_cost[child] = new_g
            enqueue(new_g, child, source, new_p, new_pot, bound, (trace, move))
    if reason in ("time limit", "memory limit"):
        truncated_bound = max((entry[8] for entry in heap), default=best_score)
    upper_bound = best_score if truncated_bound is None else max(best_score, min(initial_bound, truncated_bound))
    return Solution(path(best_trace) if best_trace is not None else best_order,
                    best_score, upper_bound, reason, method, expanded)


def beam(puzzle, grid, deadline, *, width=72, greedy=False, depth_limit=None, weight=3):
    root = bytes(puzzle.board) if grid.n <= 256 else puzzle.board
    p = initial_placed(root)
    k = puzzle.k
    root_bound = grid.score_bound(root)
    best_score, best_trace = k * p, None
    method = "greedy" if greedy else "beam"
    if best_score == root_bound:
        return Solution((), best_score, best_score, "root bound", method)
    distances = sum(grid.taxicab(i, t - 1) for i, t in enumerate(root) if t)
    potential = sum(max(0, k - grid.tile_distance(t, i)) for i, t in enumerate(root) if t)
    frontier = [(root, root.index(0), p, 0, potential, distances, None)]
    expanded = 0
    reason = "beam exhausted"
    depth = 0
    # Per-layer deduplication and a bounded recent history keep memory predictable.
    history = {root: 0}
    history_limit = max(width * 64, 1_024)
    last_improvement = 0
    while frontier and (depth_limit is None or depth < depth_limit):
        depth += 1
        candidates = {}
        if len(history) > history_limit:
            history = {node[0]: node[3] for node in frontier}
        for state, blank, placed, g, pot, dist, trace in frontier:
            if expanded % 32 == 0 and perf_counter() >= deadline:
                return Solution(path(best_trace), best_score, root_bound, "time limit", method, expanded)
            expanded += 1
            for source, direction in grid.edges[blank]:
                tile = state[source]
                cost = puzzle.costs[direction]
                new_g = g + cost
                new_p = placed + (tile == blank + 1) - (tile == source + 1)
                profit = k * new_p - new_g
                if greedy and profit <= best_score:
                    continue
                new_trace = (trace, (tile, direction))
                if profit > best_score:
                    best_score, best_trace = profit, new_trace
                    last_improvement = depth
                    if best_score == root_bound:
                        return Solution(path(best_trace), best_score, root_bound, "root bound", method, expanded)
                new_pot = (pot + max(0, k - grid.tile_distance(tile, blank))
                           - max(0, k - grid.tile_distance(tile, source)))
                if new_pot - new_g <= best_score and not greedy:
                    continue
                child = swapped(state, blank, source)
                if child in history and history[child] <= new_g:
                    continue
                if child in candidates and candidates[child][1][3] <= new_g:
                    continue
                new_dist = dist + grid.taxicab(blank, tile - 1) - grid.taxicab(source, tile - 1)
                rank = (profit, -new_dist) if greedy else (
                    weight * new_pot + k * new_p - 2 * new_g, -new_dist, profit)
                candidates[child] = (rank, (child, source, new_p, new_g, new_pot, new_dist, new_trace))
        frontier = [node for _, node in nlargest(1 if greedy else width, candidates.values(), key=lambda item: item[0])]
        history.update((node[0], node[3]) for node in frontier)
        if depth - last_improvement > max(64, 4 * (grid.rows + grid.cols)):
            reason = "stalled"
            break
    return Solution(path(best_trace), best_score, root_bound, reason, method, expanded)
