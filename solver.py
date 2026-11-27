"""Run with: python solver.py INPUT [-o OUTPUT] [--seconds 3]."""

import argparse
import os
from pathlib import Path
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))
from pyatnashki.problem import PuzzleError, format_result, parse, replay
from pyatnashki.solver import METHODS, solve


def atomic_write(path, content):
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
            temporary = Path(f.name)
            f.write(content)
        os.replace(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def main(argv=None):
    sys.set_int_max_str_digits(0)
    parser = argparse.ArgumentParser(description="Optimize or verify a sliding-tile ORDER.")
    parser.add_argument("input", help="input file, or - for stdin")
    parser.add_argument("-o", "--output", type=Path, help="write result atomically to this file")
    parser.add_argument("--seconds", type=float, default=3.0, help="search budget in seconds")
    parser.add_argument("--method", choices=METHODS, default="hybrid")
    parser.add_argument("--width", type=int, default=72, help="beam width")
    parser.add_argument("--max-nodes", type=int, default=170_000, help="exact-search state limit")
    parser.add_argument("--strict", action="store_true", help="reject unknown and duplicate blocks and lowercase keywords")
    args = parser.parse_args(argv)
    try:
        raw = sys.stdin.buffer.read() if args.input == "-" else Path(args.input).read_bytes()
        puzzle = parse(raw, strict=args.strict)
        for warning in puzzle.warnings:
            print(f"WARNING: {warning}", file=sys.stderr)
        if puzzle.order is None:
            solution = solve(puzzle, method=args.method, seconds=args.seconds,
                             width=args.width, max_nodes=args.max_nodes)
            order = solution.order
            result = replay(puzzle, order)
            data = format_result(puzzle, order, result, optimal=solution.optimal,
                                 upper_bound=solution.upper_bound)
            print(f"search={args.method}, best={solution.method}, expanded={solution.expanded}, {solution.reason}",
                  file=sys.stderr)
        else:
            order = puzzle.order
            data = format_result(puzzle, order, replay(puzzle, order))
        if args.output is None:
            sys.stdout.buffer.write(data.encode("utf-8"))
        else:
            atomic_write(args.output, data.encode("utf-8"))
    except PuzzleError as exc:
        print(f"{exc.status}: {exc}", file=sys.stderr)
        return 2
    except (OSError, ValueError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
