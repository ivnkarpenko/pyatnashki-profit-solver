"""Improve, verify and resume a collection of fields on another machine."""

import argparse
import math
from pathlib import Path
import shutil
import sys
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from pyatnashki.checkpoint import Record, field_lock
from pyatnashki.polish import polish
from pyatnashki.problem import parse
from pyatnashki.native_route import applicable, native_polish
from pyatnashki.solver import solve


def improve(record, args):
    p, started = record.puzzle, perf_counter()
    deadline = started + args.seconds
    can_polish = bool(args.route_exe and len(p.board) <= 100 and max(p.costs) <= 1000)
    node = shutil.which("node") and len(p.board) <= 256 and min(p.costs) > 0
    fraction = (0.18 if record.order else 0.7) if can_polish or node else 1
    seconds = args.seconds * fraction
    result = solve(p, seconds=seconds, workers=args.workers, seed=record.attempt,
                   incumbent=record.order)
    record.consider(result.order)
    record.tighten(result.upper_bound)
    record.save()
    native = can_polish and applicable(p, record.order)
    if record.result.score != record.upper and node and perf_counter() < deadline:
        budget = (deadline-perf_counter()) * (0.18 if native else 1)
        order = polish(p, record.order, seconds=budget, workers=args.workers, seed=record.attempt)
        if record.consider(order):
            record.save()
    if record.result.score != record.upper and native and perf_counter() < deadline:
        def publish(order):
            if record.consider(order):
                record.save()
                print(record.path.stem, "new F", record.result.score, flush=True)
        native_polish(p, record.order, args.route_exe, deadline-perf_counter(),
                      args.workers, record.attempt, publish)
    record.attempt += 1
    record.save()


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("action", choices=("improve", "verify"))
    ap.add_argument("--fields", type=Path, default=ROOT/"fields")
    ap.add_argument("--records", type=Path, default=ROOT/"records")
    ap.add_argument("--field", action="append", help="input stem, repeatable")
    ap.add_argument("--seconds", type=float, default=10, help="seconds per open field per round")
    ap.add_argument("--rounds", type=int, default=1)
    ap.add_argument("--workers", type=int, default=1)
    ap.add_argument("--route-exe", type=Path, help="compiled scripts/native/route_beam.cpp")
    args = ap.parse_args()
    if (not math.isfinite(args.seconds) or args.seconds < 0 or args.rounds < 1
            or not 1 <= args.workers <= 32):
        ap.error("invalid seconds, rounds or workers")
    files = sorted(args.fields.glob("*.txt"))
    if args.field:
        missing = set(args.field) - {f.stem for f in files}
        if missing:
            ap.error(f"unknown fields: {sorted(missing)}")
        files = [f for f in files if f.stem in args.field]
    if not files or (args.route_exe and not args.route_exe.is_file()):
        ap.error("no fields or route executable missing")
    for _ in range(args.rounds if args.action == "improve" else 1):
        total = upper = proven = 0
        for field in files:
            puzzle = parse(field.read_bytes())
            path = args.records / field.name
            def process():
                record = Record(puzzle, path)
                if args.action == "improve":
                    if record.result.score < record.upper:
                        improve(record, args)
                    elif not path.exists():
                        record.save()
                elif not path.exists():
                    raise ValueError(f"missing checkpoint {path}")
                print(f"{field.stem:6} F={record.result.score} upper={record.upper}"
                      f" cost={record.result.cost} round={record.attempt}", flush=True)
                return record
            if args.action == "improve":
                with field_lock(path.with_suffix(".lock")):
                    record = process()
            else:
                record = process()
            total += record.result.score
            upper += record.upper
            proven += record.result.score == record.upper
        print(f"total={total} upper={upper} proven={proven}/{len(files)}", flush=True)
        if proven == len(files):
            break


if __name__ == "__main__":
    main()
