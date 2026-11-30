"""Resume exact positive-cost full-goal search at the first unfinished prefix."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
from pathlib import Path
import subprocess
from time import perf_counter

from native_proof import command_input, read_proof
from pyatnashki.checkpoint import Record, atomic_text, directions_to_order, field_lock
from pyatnashki.problem import parse, replay
from pyatnashki.search import Grid

ROOT = Path(__file__).resolve().parents[1]


def baseline(field, p, directory, grid):
    lower = grid.full_cost_bound(p.board)
    manifest = directory / (field.stem + "_proof.json")
    if manifest.exists():
        report = json.loads(manifest.read_text(encoding="utf8"))
        for item in report["runs"]:
            raw = (directory / item["log"]).read_bytes()
            request = command_input(p, item["reverse"], report["seconds"])
            # Canonical requests bind both endpoint boards, prices and budget.
            # Git can change CRLF on checkout without changing a single move.
            if (item["log_sha256"] not in {sha256(raw).hexdigest(),
                                           sha256(raw.replace(b"\r\n", b"\n")).hexdigest()}
                    or sha256(request.encode()).hexdigest() != item["request_sha256"]):
                raise ValueError("native proof log or request hash mismatch")
            floor, _, _ = read_proof(p, raw.decode(), item["reverse"])
            lower = max(lower, floor)
    return lower


def resume(field, records, exe, seconds, workers, slice_seconds):
    p = parse(field.read_bytes())
    grid = Grid(p)
    directory = records / "proofs" / field.stem
    state_path = directory / "frontier.json"
    record = Record(p, records / field.name)
    goal = (*range(1, grid.n), 0)
    # A partial incumbent can beat a complete route on other cost schedules.
    # Keep the full witness and the profit incumbent separately.
    full = [o for o in (p.order, record.order) if o is not None and replay(p, o).board == goal]
    if not full:
        raise ValueError("this proof needs at least one full ORDER")
    witness = min(full, key=lambda o: replay(p, o).cost)
    price = replay(p, witness).cost
    if grid.n > 100 or min(p.costs) < 1 or max(p.costs) > 100 or price > 500:
        raise ValueError("native limits: 100 cells, charges 1..100, full cost <= 500")
    floor = baseline(field, p, directory, grid)
    state = dict(version=1, puzzle=record.digest, floor=floor, pending=[""], nodes=0,
                 closed=0, splits=0)
    if state_path.exists():
        state = json.loads(state_path.read_text(encoding="utf8"))
        if state["version"] != 1 or state["puzzle"] != record.digest or state["floor"] < floor:
            raise ValueError("checkpoint puzzle or proof version mismatch")
        if "full_witness" in state:
            saved = directions_to_order(p, state["full_witness"])
            checked = replay(p, saved)
            if checked.board != goal or checked.cost != state["floor"]:
                raise ValueError("checkpoint full witness is inconsistent")
            witness, price = saved, checked.cost
    if state["floor"] > price:
        raise ValueError("verified route contradicts full-cost floor")
    if state["floor"] < price and not state["pending"]:
        raise ValueError("unfinished checkpoint has no pending prefixes")
    partial = grid.partial_bound_with_floor(p.board, state["floor"])
    def save():
        if state["floor"] == price:
            state["pending"] = []
        record.consider(witness)
        record.tighten(max(partial, p.k * (grid.n-1) - state["floor"]))
        atomic_text(state_path, json.dumps(state, indent=2) + "\n")
        record.save()
    save()
    def check(prefix):
        moves = directions_to_order(p, prefix)
        head = replay(p, moves)
        budget = state["floor"] - head.cost
        if budget < 0 or grid.full_cost_bound(head.board) > budget:
            return -1, 0, "", []
        remaining = max(1, min(slice_seconds, int(deadline-perf_counter())))
        payload = [p.rows, p.cols, budget, remaining, *p.costs, *head.board, *goal]
        raw = subprocess.check_output([str(exe.resolve()), "--decision"],
                                      input=" ".join(map(str, payload)), text=True)
        tag, value, nodes, *path = raw.split()
        status = int(value)
        if tag != "decision" or status < -2:
            raise ValueError("unexpected native decision")
        children = []
        if status == -2:
            for _, d in grid.edges[head.board.index(0)]:
                if not moves or d != moves[-1][1] ^ 1:
                    children.append(prefix + "UDLR"[d])
        return status, int(nodes), prefix + (path[0] if path else ""), children

    deadline = perf_counter() + seconds
    with ThreadPoolExecutor(workers) as pool:
        while state["floor"] < price and perf_counter() < deadline:
            # Peek before dispatch. A killed process repeats only this batch.
            batch = state["pending"][:workers]
            answers = list(pool.map(check, batch))
            del state["pending"][:len(batch)]
            for status, nodes, route, children in answers:
                state["nodes"] += nodes
                if status >= 0:
                    found = directions_to_order(p, route)
                    checked = replay(p, found)
                    if checked.board != goal or checked.cost != state["floor"]:
                        raise ValueError("invalid full witness from prefix")
                    witness, price = found, checked.cost
                    state["full_witness"] = route
                    state["pending"] = []
                    break
                if status == -2:
                    state["splits"] += 1
                    state["pending"].extend(children)
                else:
                    state["closed"] += 1
            if not state["pending"] and state["floor"] < price:
                state["floor"] += 1
                state["pending"] = [""]
                print("full cost floor", state["floor"], flush=True)
            save()
    print(field.stem, "F", record.result.score, "upper", record.upper,
          "full cost floor", state["floor"], "pending prefixes", len(state["pending"]))


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("field", type=Path)
    ap.add_argument("--records", type=Path, default=ROOT/"records")
    ap.add_argument("--exe", type=Path, required=True)
    ap.add_argument("--seconds", type=int, default=60)
    ap.add_argument("--workers", type=int, default=2)
    ap.add_argument("--slice", type=int, default=2)
    args = ap.parse_args()
    if min(args.seconds, args.slice) < 1 or not 1 <= args.workers <= 32:
        ap.error("use positive durations and 1..32 workers")
    with field_lock((args.records/args.field.name).with_suffix(".lock")):
        resume(args.field, args.records, args.exe, args.seconds, args.workers, args.slice)


if __name__ == "__main__":
    main()
