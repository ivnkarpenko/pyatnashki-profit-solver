"""Search the graph induced by every board visited by a pool of legal routes."""
from heapq import heappop, heappush

from .problem import replay
from .search import Grid, initial_placed, swapped


def fuse(puzzle, orders):
    grid = Grid(puzzle)
    root = bytes(puzzle.board) if grid.n <= 256 else puzzle.board
    boards = {root}
    for order in orders:
        board = root
        blank = root.index(0)
        for tile, d in order:
            for source, direction in grid.edges[blank]:
                if direction == d and board[source] == tile:
                    break
            else:
                raise ValueError("candidate contains an illegal move")
            board = swapped(board, blank, source)
            blank = source
            boards.add(board)
    # Also include moves between two known states that never appeared
    # consecutively in any route. Each direction has its own price.
    queue = [(0, 0, root, root.index(0))]
    prices = {root: (0, 0)}
    parent = {}
    best = (puzzle.k * initial_placed(root), 0)
    winner = root
    while queue:
        cost, length, board, blank = heappop(queue)
        if (cost, length) != prices[board]:
            continue
        quality = puzzle.k * initial_placed(board) - cost, -length
        if quality > best:
            winner, best = board, quality
        for source, d in grid.edges[blank]:
            child = swapped(board, blank, source)
            price = cost + puzzle.costs[d], length + 1
            if child in boards and (child not in prices or price < prices[child]):
                prices[child] = price
                parent[child] = board, (board[source], d)
                heappush(queue, (*price, child, source))
    route = []
    while winner != root:
        winner, move = parent[winner]
        route.append(move)
    result = tuple(reversed(route))
    if replay(puzzle, result).score != best[0]:
        raise RuntimeError("fused route disagrees with replay")
    return result, len(boards)
