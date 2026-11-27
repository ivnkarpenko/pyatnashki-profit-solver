"""Reduce the cost of verified routes by replacing local subsequences."""

from heapq import heappop, heappush
from itertools import count
from time import perf_counter

from .problem import replay
from .search import Grid


def window_search(grid, cells, start, end, old_cost, deadline, cap):
    cells = tuple(sorted(cells))
    indices = {cell: index for index, cell in enumerate(cells)}
    root = tuple(start[cell] for cell in cells)
    goal = tuple(end[cell] for cell in cells)
    targets = {tile: cell for cell, tile in zip(cells, goal)}
    edges = [[(indices[nxt], d) for nxt, d in grid.edges[cell] if nxt in indices]
             for cell in cells]
    distances = {tile: [grid.distance(cell, target) for cell in cells]
                 for tile, target in targets.items() if tile}
    h = sum(distances[tile][i] for i, tile in enumerate(root) if tile)
    serial = count()
    queue = [(h, h, next(serial), 0, root, root.index(0), None)]
    best = {root: 0}
    visited = 0
    while queue and visited < cap:
        lower, h, _, g, state, blank, trace = heappop(queue)
        if lower >= old_cost:
            break
        if g != best[state]:
            continue
        if state == goal:
            moves = []
            while trace is not None:
                trace, move = trace
                moves.append(move)
            return tuple(reversed(moves))
        visited += 1
        if visited % 32 == 0 and perf_counter() >= deadline:
            break
        for source, direction in edges[blank]:
            tile = state[source]
            ng = g + grid.costs[direction]
            nh = h + distances[tile][blank] - distances[tile][source]
            if ng + nh >= old_cost:
                continue
            new = list(state)
            new[blank], new[source] = tile, 0
            child = tuple(new)
            if child not in best or ng < best[child]:
                best[child] = ng
                heappush(queue, (ng + nh, nh, next(serial), ng, child, source,
                                 (trace, (tile, direction))))
    return None


def windows(puzzle, order, grid, deadline, *, halo=False):
    """Rank windows by route cost above the weighted Manhattan lower bound."""
    board = list(puzzle.board)
    position = [0] * len(board)
    for i, tile in enumerate(board):
        position[tile] = i
    cells = [position[0]]
    prices = [0]
    for tile, direction in order:
        old, blank = position[tile], position[0]
        board[old], board[blank] = 0, tile
        position[0], position[tile] = old, blank
        cells.append(old)
        prices.append(prices[-1] + grid.costs[direction])
    board = list(puzzle.board)
    result = []
    for i in range(len(order)):
        if i % (1 if halo else 2) == 0:
            if perf_counter() >= deadline:
                break
            changed = {cells[i]: 0}
            visited = {cells[i]}
            for j in range(i + 1, min(len(order), i + (48 if halo else 32)) + 1):
                blank, source = cells[j - 1], cells[j]
                changed[blank] = changed.get(source, board[source])
                changed[source] = 0
                visited.add(source)
                if j - i not in (4, 5, 6, 7, 8, 10, 12, 15, 18, 22, 27, 32, 40, 48) and j != len(order):
                    continue
                charge = prices[j] - prices[i]
                before = {board[cell]: cell for cell in visited if board[cell]}
                h = sum(grid.distance(before[changed[cell]], cell)
                        for cell in visited if changed[cell])
                if charge > h:
                    region = set(visited)
                    if halo:
                        region.update(other for c in visited for other, _ in grid.edges[c])
                    result.append((charge - h, j - i, i, j, region,
                                   {cell: board[cell] for cell in region},
                                   {cell: changed.get(cell, board[cell]) for cell in region}, charge))
        blank, source = cells[i], cells[i + 1]
        board[blank], board[source] = board[source], 0
    return result


def repair(puzzle, order, *, seconds=3.0):
    """All accepted substitutions keep the exact board at both endpoints."""
    expected = replay(puzzle, order)
    grid = Grid(puzzle)
    deadline = perf_counter() + seconds
    route = tuple(order)
    halo = False
    while len(route) >= 4 and perf_counter() < deadline:
        proposals = windows(puzzle, route, grid, deadline, halo=halo)
        changes = []
        occupied = set()
        for _, _, i, j, cells, start, end, charge in sorted(proposals, reverse=True,
                                                            key=lambda x: x[:4]):
            if perf_counter() >= deadline:
                break
            if any(index in occupied for index in range(i, j)):
                continue
            if all(start[c] == end[c] for c in cells):
                replacement = ()
            else:
                replacement = window_search(grid, cells, start, end, charge,
                                            min(deadline, perf_counter() + 0.04), cap=5000)
            if replacement is not None:
                changes.append((i, j, replacement))
                occupied.update(range(i, j))
        if not changes:
            if not halo:
                halo = True
                continue
            break
        for i, j, replacement in sorted(changes, reverse=True):
            route = route[:i] + replacement + route[j:]
    checked = replay(puzzle, route)
    if checked.board != expected.board or checked.cost > expected.cost:
        raise RuntimeError("route repair altered the destination or increased cost")
    return route
