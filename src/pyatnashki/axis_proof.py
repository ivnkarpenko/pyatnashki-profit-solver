"""Anytime lower bounds on the number of moves along each board axis."""
from time import perf_counter

from .search import Grid, goal_reachable


def axis_steps(puzzle, vertical, deadline):
    """Collapse each line into a bag of goal-line labels. The blank keeps its line."""
    lines, capacity = ((puzzle.rows, puzzle.cols) if vertical
                       else (puzzle.cols, puzzle.rows))
    def line(cell):
        return cell // puzzle.cols if vertical else cell % puzzle.cols

    width = capacity.bit_length()
    counts = [[0] * lines for _ in range(lines)]
    base = 0
    for cell, tile in enumerate(puzzle.board):
        if tile:
            current, target = line(cell), line(tile - 1)
            counts[current][target] += 1
            base += abs(current - target)
    if base == 0 or perf_counter() >= deadline or base > 500 or lines > 16:
        return base
    units = [[1 << (width * (r * lines + t)) for t in range(lines)] for r in range(lines)]
    key = sum(counts[r][t] * units[r][t] for r in range(lines) for t in range(lines))
    blank = line(puzzle.board.index(0))
    threshold = base
    visits = 0

    def search(hole, state, h, depth):
        nonlocal visits
        if not h:
            return True
        visits += 1
        if visits % 128 == 0 and perf_counter() >= deadline:
            raise TimeoutError
        if seen.get(state, threshold + 1) <= depth:
            return False
        if len(seen) < 150_000:
            seen[state] = depth
        choices = []
        for source in (hole - 1, hole + 1):
            if 0 <= source < lines:
                for target, number in enumerate(counts[source]):
                    if number:
                        nh = h + abs(hole - target) - abs(source - target)
                        if depth + 1 + nh <= threshold:
                            choices.append((nh, source, target))
        for nh, source, target in sorted(choices):
            counts[hole][target] += 1
            counts[source][target] -= 1
            found = search(source, state + units[hole][target] - units[source][target],
                           nh, depth + 1)
            counts[hole][target] -= 1
            counts[source][target] += 1
            if found:
                return True
        return False

    # Every move changes the Manhattan sum by exactly one. The first
    # unexhausted threshold remains a lower bound even if the deadline expires.
    while threshold <= 650 and perf_counter() < deadline:
        seen = {}
        try:
            if search(blank, key, base, 0):
                break
        except TimeoutError:
            break
        threshold += 2
    return threshold


def projection_bound(puzzle, seconds):
    grid = Grid(puzzle)
    simpler = grid.score_bound(puzzle.board)
    if seconds <= 0 or not goal_reachable(puzzle.board, grid):
        return simpler
    start = perf_counter()
    full_cost = 0
    for i, vertical in enumerate((True, False)):
        moves = axis_steps(puzzle, vertical, start + (i + 1) * seconds / 2)
        # Net tile motion is minus the blank's displacement on this axis.
        net = (grid.coordinates[puzzle.board.index(0)][i]
               - grid.coordinates[-1][i])
        positive = (moves + net) // 2
        full_cost += positive * puzzle.costs[2*i+1] + (moves-positive) * puzzle.costs[2*i]
    return min(simpler, max(grid.partial_bound(puzzle.board),
                            puzzle.k * (grid.n - 1) - full_cost))
