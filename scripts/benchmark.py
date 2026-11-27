"""Reproducible generated cases; write all routes and measurements."""
import argparse
from datetime import datetime
import hashlib
import json
from pathlib import Path
import platform
from random import Random
import sys
from time import perf_counter
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from pyatnashki.problem import Puzzle, format_result, replay
from pyatnashki.solver import METHODS, solve


# Shapes, costs and reward cover separate economic regimes.
CASES = (
    (1, 100, "perm", 0, 100, (1, 0, 4, 7)),
    (2, 3, "perm", 0, 9, (0, 4, 3, 1)),
    (3, 3, "perm", 0, 11, (9, 0, 0, 5)),
    (3, 3, "perm", 0, 4, (0, 0, 0, 0)),
    (4, 4, "walk", 45, 100, (1, 1, 1, 1)),
    (4, 4, "perm", 0, 100, (1, 1, 1, 1)),
    (4, 4, "walk", 70, 8, (0, 4, 1, 2)),
    (2, 8, "walk", 75, 10, (9, 1, 0, 3)),
    (4, 5, "perm", 0, 100, (2, 1, 5, 1)),
    (5, 5, "walk", 100, 100, (4, 1, 2, 0)),
    (6, 8, "walk", 160, 100, (1, 1, 1, 1)),
    (6, 8, "perm", 0, 60, (4, 1, 0, 2)),
    (10, 10, "walk", 220, 12, (0, 3, 0, 5)),
    (10, 10, "perm", 0, 60, (1, 1, 1, 1)),
    (20, 30, "walk", 700, 100, (1, 1, 1, 1)),
    (25, 40, "perm", 0, 40, (3, 1, 7, 1)),
    (2, 100, "perm", 0, 100, (1, 0, 3, 1)),
    (100, 2, "perm", 0, 100, (1, 0, 3, 1)),
    (50, 60, "perm", 0, 160, (0, 0, 0, 0)),
    (100, 100, "walk", 800, 100, (1, 1, 1, 1)),
    (100, 100, "perm", 0, 100, (1, 1, 1, 1)),
    (100, 100, "perm", 0, 20, (0, 1, 3, 2)),
    (100, 99, "perm", 0, 500, (2, 1, 0, 3)),
)


def generated(seed):
    for index, (rows, cols, kind, count, k, costs) in enumerate(CASES, 1):
        case_seed = seed * 1000 + index
        rng = Random(case_seed)
        board = [*range(1, rows * cols), 0]
        if kind == "perm":
            rng.shuffle(board)
        else:
            blank, previous = len(board)-1, -1
            for _ in range(count):
                r, c = divmod(blank, cols)
                choices = [(r+dr)*cols+c+dc for dr,dc in ((1,0),(-1,0),(0,1),(0,-1))
                           if 0 <= r+dr < rows and 0 <= c+dc < cols]
                source = rng.choice([i for i in choices if i != previous] or choices)
                board[blank], board[source] = board[source], board[blank]
                previous, blank = blank, source
        label = f"{index:02d}_{rows}x{cols}_{kind}{count}"
        yield label, Puzzle(rows, cols, tuple(board), k, costs), case_seed


def sha(data):
    return hashlib.sha256(data).hexdigest()


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--split", choices=("dev", "holdout"), required=True)
    ap.add_argument("--seconds", type=float, default=0.5)
    ap.add_argument("--seeds", type=int, nargs="+")
    ap.add_argument("--cases", type=int, nargs="+", help="generated case numbers")
    ap.add_argument("--methods", nargs="+", choices=METHODS,
                    default=METHODS)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()
    seeds = args.seeds or ([37] if args.split == "dev" else [73, 137])
    tasks = [(f"s{seed}_{name}", p, tag) for seed in seeds
             for name, p, tag in generated(seed)
             if args.cases is None or int(name.split("_", 1)[0]) in args.cases]
    if not tasks:
        raise SystemExit("no benchmark inputs")
    args.out.mkdir(parents=True, exist_ok=False)
    (args.out / "inputs").mkdir()
    (args.out / "orders").mkdir()
    sources = (ROOT / "src" / "pyatnashki").glob("*.py")
    hashes = {p.name: sha(p.read_bytes()) for p in sorted(sources)}
    code_revision = sha(json.dumps(hashes, sort_keys=True).encode())
    config = vars(args) | {"out": str(args.out), "seeds": seeds, "command": sys.argv,
                           "source_hashes": hashes, "code_revision": code_revision,
                           "date": datetime.now(ZoneInfo("Europe/Moscow")).isoformat()}
    (args.out / "config.json").write_text(json.dumps(config, indent=2) + "\n", encoding="utf-8")
    env = dict(python=sys.version, platform=platform.platform(), processor=platform.processor(), workers=1)
    (args.out / "environment.json").write_text(json.dumps(env, indent=2) + "\n", encoding="utf-8")
    with (args.out / "metrics.jsonl").open("w", encoding="utf-8") as log:
        for label, puzzle, seed in tasks:
            raw = format_result(puzzle, None).encode()
            (args.out / "inputs" / f"{label}.txt").write_bytes(raw)
            initial = replay(puzzle, ()).score
            scores = []
            for method in args.methods:
                start = perf_counter()
                result = solve(puzzle, method=method, seconds=args.seconds)
                elapsed = perf_counter() - start
                proof = replay(puzzle, result.order)
                assert proof.score == result.score >= initial and result.score <= result.upper_bound
                output = format_result(puzzle, result.order, proof, optimal=result.optimal,
                                       upper_bound=result.upper_bound)
                filename = f"{label}_{method}.txt"
                (args.out / "orders" / filename).write_text(output, encoding="utf-8")
                record = dict(case_id=label, input_sha256=sha(raw), order_file="orders/"+filename,
                              code_revision=code_revision, mode="GENERATE_ORDER", algorithm=method,
                              winning_component=result.method, seed=seed, budget_seconds=args.seconds,
                              rows=puzzle.rows, cols=puzzle.cols, K=puzzle.k, costs=puzzle.costs,
                              F_initial=initial, F_final=result.score, improvement=result.score-initial,
                              P_final=proof.placed, paid_cost=proof.cost, moves=len(result.order),
                              elapsed_seconds=elapsed, peak_memory_bytes=None, verification_status="VERIFIED",
                              upper_bound=result.upper_bound, optimality_status="PROVEN" if result.optimal else "OPEN",
                              stop_reason=result.reason, expanded=result.expanded)
                print(json.dumps(record), file=log, flush=True)
                scores.append(f"{method}={result.score}")
            print(label, *scores, flush=True)


if __name__ == "__main__":
    main()
