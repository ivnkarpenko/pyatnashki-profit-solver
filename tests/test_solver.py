from dataclasses import replace
import heapq
from pathlib import Path
from random import Random
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from pyatnashki.problem import Puzzle, PuzzleError, format_result, parse, replay
from pyatnashki.solver import METHODS, solve
from pyatnashki.repair import repair


def exhaustive(puzzle):
    """Independent Dijkstra over every reachable board, without any bound."""
    root = puzzle.board
    w, h = puzzle.cols, puzzle.rows
    neighbors = {}
    for cell in range(len(root)):
        row, col = divmod(cell, w)
        neighbors[cell] = [(rr*w+cc, puzzle.costs[d])
                           for d, (rr, cc) in enumerate(((row+1, col), (row-1, col),
                                                          (row, col+1), (row, col-1)))
                           if 0 <= rr < h and 0 <= cc < w]
    prices = {root: 0}
    queue = [(0, root, root.index(0))]
    best = 0
    done = 0
    while queue:
        paid, state, blank = heapq.heappop(queue)
        if prices[state] != paid:
            continue
        done += 1
        placed = sum(state[i] == i+1 for i in range(len(root)-1))
        best = max(best, puzzle.k * placed - paid)
        for other, charge in neighbors[blank]:
            board = list(state)
            board[blank], board[other] = board[other], 0
            board = tuple(board)
            price = paid + charge
            if board not in prices or price < prices[board]:
                prices[board] = price
                heapq.heappush(queue, (price, board, other))
    return best, done


class SolverTests(unittest.TestCase):
    def test_examples_and_roundtrip(self):
        p = parse((ROOT / "examples/puzzle.txt").read_bytes())
        result = solve(p)
        checked = replay(p, result.order)
        self.assertEqual(checked.score, 56)
        self.assertTrue(result.optimal)
        self.assertEqual(parse(format_result(p, result.order, checked)).order, result.order)
        empty = parse(format_result(p, ()))
        self.assertEqual(empty.order, ())
        self.assertEqual(replay(empty, empty.order).score, 36)

    def test_full_enumeration_partial_board(self):
        puzzle = parse((ROOT / "examples/partial.txt").read_bytes())
        self.assertEqual(exhaustive(puzzle), (688, 181440))
        candidate = solve(puzzle)
        self.assertEqual(candidate.score, 688)
        self.assertTrue(candidate.optimal)

    def test_exact_against_full_enumeration(self):
        rng = Random(614298)
        for rows, cols in ((1, 9), (9, 1), (2, 2), (2, 3), (3, 2), (2, 4)):
            for _ in range(10):
                board = list(range(rows * cols))
                rng.shuffle(board)
                puzzle = Puzzle(rows, cols, tuple(board), rng.randrange(1, 16),
                                tuple(rng.randrange(5) for _ in range(4)))
                want, _ = exhaustive(puzzle)
                result = solve(puzzle, seconds=5)
                self.assertEqual(replay(puzzle, result.order).score, want)
                self.assertTrue(result.optimal)

    def test_asymmetric_zero_and_huge_prices(self):
        puzzle = Puzzle(2, 3, (1, 2, 3, 4, 0, 5), 10, (1000, 0, 20, 0))
        self.assertEqual(solve(puzzle).score, 40)
        self.assertEqual(replay(puzzle, ((5, 2),)).score, 30)
        self.assertEqual(solve(replace(puzzle, costs=(10**100, 0, 0, 10**200))).score, 50)
        self.assertEqual(solve(replace(puzzle, k=0)).order, ())
        self.assertEqual(solve(Puzzle(1, 1, (0,), 999)).score, 0)
        self.assertEqual(solve(puzzle, seconds=0).score, 40)
        self.assertEqual(solve(puzzle, method="astar", max_nodes=1).order, ())
        zero = Puzzle(3, 3, (2,1,3,4,5,6,7,8,0), 1, (0, 0, 0, 0))
        solution = solve(zero)
        self.assertTrue(solution.optimal)
        self.assertEqual(solution.score, 7)

    def test_format_compatibility(self):
        raw = "cost\r\n3 2 1 0 / data\r\nsize 1 2 -- комментарий\r\n= 1 /\r\norder\r\n/\r\n"
        self.assertEqual(parse(raw.encode("cp1251")).order, ())
        self.assertEqual(parse(raw.encode("utf-16")).costs, (3, 2, 1, 0))
        with self.assertRaises(PuzzleError):
            parse(raw, strict=True)
        puzzle = parse("ROUTE\nkeep arbitrary data\n/\nDATA\nSIZE 1 2\n= 1\n/\nSCORE\n1 /\nSCORE\n2 /")
        self.assertEqual(puzzle.k, 2)
        self.assertEqual(len(puzzle.warnings), 2)
        for bad in ("DATA\nSIZE 101 1\n/\n",
                    "DATA\nSIZE 1 2\n0 1\n/\n",
                    "DATA\nSIZE 1 2\n= 1 /\nSCORE\n-1 /",
                    "DATA\nSIZE 1 2\n= 1 /\nORDER\n1 LL /",
                    "DATA\nSIZE 1 2\n= 1 /\nORDER\n1 L 1 R /"):
            with self.subTest(bad=bad), self.assertRaises(PuzzleError):
                parse(bad)

    def test_cli_roundtrip_and_invalid_exit(self):
        with tempfile.TemporaryDirectory() as tmp:
            outfile = Path(tmp) / "out.txt"
            base = [sys.executable, str(ROOT / "solver.py")]
            run = subprocess.run(base + [str(ROOT / "examples/puzzle.txt"), "-o", str(outfile)],
                                 capture_output=True, check=True)
            self.assertIn(b"astar", run.stderr)
            checked = subprocess.run(base + [str(outfile)], capture_output=True, check=True)
            self.assertIn(b"F = 56", checked.stdout)
            invalid = Path(tmp) / "invalid.txt"
            puzzle = parse((ROOT / "examples/puzzle.txt").read_bytes())
            invalid.write_text(format_result(puzzle, ((5, 2),)), encoding="utf-8")
            failure = subprocess.run(base + [str(invalid)], capture_output=True)
            self.assertEqual(failure.returncode, 2)
            self.assertIn(b"ORDER_INVALID", failure.stderr)

    def test_repair_preserves_board_and_reduces_cost(self):
        puzzle = Puzzle(2, 3, (1, 2, 3, 4, 0, 5), 10, (4, 2, 1, 3))
        order = ((5, 2), (5, 3), (5, 2), (5, 3), (5, 2))
        shortcut = repair(puzzle, order)
        self.assertEqual(replay(puzzle, shortcut).board, replay(puzzle, order).board)
        self.assertEqual(replay(puzzle, shortcut).cost, 1)

    def test_all_strategies_return_replayable_improvements(self):
        board = (1, 2, 3, 4, 5, 0, 7, 8, 9, 6, 10, 11)
        puzzle = Puzzle(3, 4, board, 15, (1, 0, 2, 5))
        for method in METHODS:
            with self.subTest(method=method):
                candidate = solve(puzzle, method=method, seconds=0.2)
                self.assertEqual(candidate.score, replay(puzzle, candidate.order).score)
                self.assertGreaterEqual(candidate.score, replay(puzzle, ()).score)
                self.assertGreaterEqual(candidate.upper_bound, candidate.score)


if __name__ == "__main__":
    unittest.main()
