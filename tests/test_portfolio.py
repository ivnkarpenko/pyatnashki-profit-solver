from dataclasses import replace
from heapq import heapify, heappop, heappush
from itertools import permutations
from pathlib import Path
from random import Random
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from pyatnashki.checkpoint import Record, directions_to_order
from pyatnashki.problem import Puzzle, parse, replay
from pyatnashki.search import Grid
from pyatnashki.solver import solve


def all_profits(rows, cols, k, costs):
    """Multi-source reverse Dijkstra. Every possible finish is a source."""
    states = permutations(range(rows*cols))
    values = {b: k*(len(b)-1-sum(x==i for i,x in enumerate(b,1))) for b in states}
    heap = [(v,b) for b,v in values.items()]
    heapify(heap)
    while heap:
        value, board = heappop(heap)
        if value != values[board]:
            continue
        hole = board.index(0)
        r,c = divmod(hole,cols)
        # Walk backwards, charging for the forward edge into this state.
        for d,(rr,cc) in enumerate(((r-1,c),(r+1,c),(r,c-1),(r,c+1))):
            if 0 <= rr < rows and 0 <= cc < cols:
                i = rr*cols+cc
                a = list(board)
                a[hole],a[i] = a[i],0
                parent = tuple(a)
                price = value+costs[d]
                if price < values[parent]:
                    values[parent] = price
                    heappush(heap,(price,parent))
    return {b:k*(rows*cols-1)-v for b,v in values.items()}


class PortfolioTests(unittest.TestCase):
    def test_hybrid_tries_a_star_blank_walk_when_time_remains(self):
        rows, cols = 20, 30
        board = [*range(1, rows * cols), 0]
        rng = Random(307015)
        blank, previous = len(board) - 1, -1
        for _ in range(700):
            r, c = divmod(blank, cols)
            choices = [(r + dr) * cols + c + dc for dr, dc in ((1, 0), (-1, 0), (0, 1), (0, -1))
                       if 0 <= r + dr < rows and 0 <= c + dc < cols]
            source = rng.choice([i for i in choices if i != previous])
            board[blank], board[source] = board[source], 0
            previous, blank = blank, source
        p = Puzzle(rows, cols, tuple(board))
        found = solve(p, seconds=2)
        checked = replay(p, found.order)
        self.assertEqual(checked.score, found.score)
        self.assertGreaterEqual(checked.score, 53_646)

    def test_every_2_by_3_permutation(self):
        for rows, cols in ((2,3),(3,2)):
            for k,costs in ((17,(1,1,1,1)),(7,(0,4,3,1)),(100,(0,0,0,0)),(3,(9,1,0,6))):
                for board,want in all_profits(rows,cols,k,costs).items():
                    p = Puzzle(rows,cols,board,k,costs)
                    found = solve(p, seconds=3)
                    self.assertEqual((replay(p,found.order).score, found.upper_bound),
                                     (want,want), (p,found))

    def test_walks_with_independent_certificates(self):
        rng = Random(53029)
        for side in (5,10):
            for _ in range(50):
                board = [*range(1,side*side),0]
                costs = tuple(rng.randrange(1,6) for _ in range(4))
                hole = len(board)-1
                seen = {hole}
                reverse_cost = 0
                for __ in range(rng.randint(3,22)):
                    r,c = divmod(hole,side)
                    options = [(a*side+b,d) for d,(a,b) in enumerate(
                        ((r+1,c),(r-1,c),(r,c+1),(r,c-1)))
                        if 0<=a<side and 0<=b<side and a*side+b not in seen]
                    if not options:
                        break
                    cell,d = rng.choice(options)
                    board[cell],board[hole] = 0,board[cell]
                    seen.add(cell)
                    hole = cell
                    reverse_cost += costs[d^1]
                p = Puzzle(side,side,tuple(board),200,costs)
                want = 200*(len(board)-1)-reverse_cost
                found = solve(p, method="goal-beam", seconds=1)
                self.assertEqual((replay(p,found.order).score,found.upper_bound),(want,want))

    def test_resume_and_ignore_unverified_input_comment(self):
        p = parse((ROOT/"fields/ref10.txt").read_bytes())
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/"ref10.txt"
            rec = Record(p,path)
            self.assertFalse(rec.consider(()))
            rec.attempt = 19
            rec.save()
            restored = Record(replace(p,order=None),path)
            self.assertEqual((restored.order,restored.attempt),(p.order,19))
            with self.assertRaises(ValueError):
                Record(replace(p,k=p.k+1),path)
            with self.assertRaises(ValueError):
                rec.tighten(rec.result.score-1)

    def test_collection_and_zero_budget_cli(self):
        for f in (ROOT/"fields").glob("*.txt"):
            p = parse(f.read_bytes())
            record = Record(p, ROOT/"records"/f.name)
            self.assertGreaterEqual(record.result.score,replay(p,p.order or ()).score)
            self.assertGreaterEqual(record.upper,record.result.score)
        proc = subprocess.run([sys.executable,str(ROOT/"solver.py"),str(ROOT/"fields/ref10.txt"),
                               "--improve","--seconds","0"],capture_output=True,check=True)
        found = parse(proc.stdout)
        self.assertGreaterEqual(replay(found,found.order).score,9600)
