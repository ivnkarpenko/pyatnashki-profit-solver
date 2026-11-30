from pathlib import Path
from random import Random
import shutil
import sys
from time import perf_counter
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from pyatnashki.axis_proof import projection_bound
from pyatnashki.fusion import fuse
from pyatnashki.ida import ida
from pyatnashki.macros import construct
from pyatnashki.polish import polish
from pyatnashki.problem import Puzzle, replay
from pyatnashki.search import Grid
from test_solver import exhaustive


class StageTwo(unittest.TestCase):
    def test_construct_recovers_blocked_border_on_large_board(self):
        board = list(range(110))
        Random(9).shuffle(board)
        p = Puzzle(10, 11, tuple(board), 1, (0, 0, 0, 0))
        found = construct(p, Grid(p), perf_counter() + 5)
        checked = replay(p, found.order)
        self.assertEqual(checked.board, (*range(1, 110), 0))
        self.assertEqual((checked.score, found.upper_bound), (109, 109))

    def test_fusion_finds_edge_absent_from_both_routes(self):
        p = Puzzle(2, 2, (0, 1, 3, 2))
        short = ((1, 2),)
        long = ((3, 0), (2, 2), (1, 1), (3, 3), (2, 0), (1, 2),
                (3, 1), (2, 3), (1, 0), (3, 2))
        route, count = fuse(p, [short, long])
        self.assertEqual(count, 12)
        self.assertEqual(route, short + ((2, 0),))
        self.assertEqual(replay(p, route).score, 298)

    def test_partial_and_full_bounds_enclose_exhaustive_profit(self):
        rng = Random(190529)
        for rows, cols in [(2, 3), (3, 2), (2, 2)]:
            for _ in range(30):
                board = list(range(rows * cols))
                rng.shuffle(board)
                p = Puzzle(rows, cols, tuple(board), rng.randrange(12),
                           tuple(rng.randrange(5) for _ in range(4)))
                optimum, _ = exhaustive(p)
                grid = Grid(p)
                self.assertGreaterEqual(grid.score_bound(board), optimum)
                self.assertGreaterEqual(projection_bound(p, 0.025), optimum)
                for seconds in (0, 0.015):
                    result = ida(p, grid, perf_counter() + seconds)
                    self.assertGreaterEqual(result.upper_bound, optimum)
                    self.assertEqual(replay(p, result.order).score, result.score)

    @unittest.skipUnless(shutil.which("node"), "optional Node.js worker")
    def test_parallel_shortcut(self):
        p = Puzzle(2, 3, (1, 2, 3, 4, 0, 5), 10, (4, 2, 1, 3))
        route = ((5, 2), (5, 3)) * 4 + ((5, 2),)
        found = polish(p, route, workers=2, seconds=0.15)
        self.assertEqual(found, ((5, 2),))
        self.assertEqual(replay(p, found).board, replay(p, route).board)
