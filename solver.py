"""Run with: python solver.py INPUT [-o OUTPUT] [--seconds 3]."""

import argparse
from dataclasses import replace
import math
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))
from pyatnashki.problem import PuzzleError, format_result, parse, replay
from pyatnashki.axis_proof import projection_bound
from pyatnashki.polish import polish
from pyatnashki.native_route import native_polish
from pyatnashki.checkpoint import atomic_text
from pyatnashki.solver import METHODS, solve


def main(argv=None):
    sys.set_int_max_str_digits(0)
    parser = argparse.ArgumentParser(description="Optimize or verify a sliding-tile ORDER.")
    parser.add_argument("input", help="input file, or - for stdin")
    parser.add_argument("-o", "--output", type=Path, help="write result atomically to this file")
    parser.add_argument("--seconds", type=float, default=3.0, help="search budget in seconds")
    parser.add_argument("--method", choices=METHODS, default="hybrid")
    parser.add_argument("--improve", action="store_true",
                        help="optimize using the input ORDER as a verified incumbent")
    parser.add_argument("--seed", type=int, default=0, help="portfolio variant")
    parser.add_argument("--width", type=int, default=72, help="beam width")
    parser.add_argument("--polish-seconds", type=float, default=0,
                        help="extra route optimization budget per worker (Node.js 18+)")
    parser.add_argument("--workers", type=int, default=1, help="parallel hybrid search and polishing workers (1..32)")
    parser.add_argument("--route-exe", type=Path, help="use a compiled C++ worker for --polish-seconds")
    parser.add_argument("--proof-seconds", type=float, default=0, help="extra axis proof budget")
    parser.add_argument("--max-nodes", type=int, default=170_000, help="exact-search state limit")
    parser.add_argument("--strict", action="store_true", help="reject unknown and duplicate blocks and lowercase keywords")
    args = parser.parse_args(argv)
    try:
        raw = sys.stdin.buffer.read() if args.input == "-" else Path(args.input).read_bytes()
        puzzle = parse(raw, strict=args.strict)
        for warning in puzzle.warnings:
            print(f"WARNING: {warning}", file=sys.stderr)
        if puzzle.order is None or args.improve:
            if not all(math.isfinite(s) and s >= 0 for s in (args.polish_seconds, args.proof_seconds)):
                raise ValueError("extra budgets must be finite and nonnegative")
            if not 1 <= args.workers <= 32:
                raise ValueError("workers must be in 1..32")
            incumbent = puzzle.order or ()
            puzzle = replace(puzzle, order=None)
            solution = solve(puzzle, method=args.method, seconds=args.seconds,
                             width=args.width, max_nodes=args.max_nodes, incumbent=incumbent,
                             workers=args.workers, seed=args.seed)
            order = solution.order
            upper = solution.upper_bound
            if args.proof_seconds and solution.score < upper:
                upper = min(upper, projection_bound(puzzle, args.proof_seconds))
            if args.polish_seconds and solution.score < upper:
                if args.route_exe:
                    order = native_polish(puzzle, order, args.route_exe, args.polish_seconds,
                                          args.workers, args.seed)
                else:
                    order = polish(puzzle, order, seconds=args.polish_seconds,
                                   workers=args.workers, seed=args.seed)
            result = replay(puzzle, order)
            if result.score > upper:
                raise RuntimeError("route exceeds the computed upper bound")
            data = format_result(puzzle, order, result, optimal=result.score == upper,
                                 upper_bound=upper)
            print(f"search={args.method}, best={solution.method}, expanded={solution.expanded}, {solution.reason}",
                  file=sys.stderr)
        else:
            order = puzzle.order
            data = format_result(puzzle, order, replay(puzzle, order))
        if args.output is None:
            sys.stdout.buffer.write(data.encode("utf-8"))
        else:
            atomic_text(args.output, data)
    except PuzzleError as exc:
        print(f"{exc.status}: {exc}", file=sys.stderr)
        return 2
    except (OSError, ValueError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
