"""Run/replay the exact full-goal threshold engine and derive a profit certificate."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
from pathlib import Path
import platform
import subprocess
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"src"))
from pyatnashki.problem import format_result,parse,replay
from pyatnashki.search import Grid


def command_input(p,reverse,seconds):
    r=replay(p,p.order)
    if r.placed!=len(p.board)-1:raise ValueError("proof needs an incumbent at the full goal")
    a,b=(r.board,p.board) if reverse else (p.board,r.board)
    costs=tuple(p.costs[d^1] for d in range(4)) if reverse else p.costs
    return " ".join(map(str,[p.rows,p.cols,r.cost,seconds,*costs,*a,*b]))


def read_proof(p,raw,reverse):
    lines=raw.splitlines()
    if not lines or lines[-1].split()[0] not in ("timeout","nodes"):
        raise ValueError("unfinished native log")
    floors=[int(line.split()[1]) for line in lines if line.startswith("floor ")]
    if not floors or floors!=list(range(floors[0],floors[-1]+1)):
        raise ValueError("missing floor")
    route=p.order
    for line in lines:
        if not line.startswith("solution "):continue
        _,paid,directions=line.split(" ",2)
        directions=["UDLR".index(x) for x in directions]
        if reverse:directions=[d^1 for d in reversed(directions)]
        board=list(p.board);grid=Grid(p);blank=board.index(0);moves=[]
        for d in directions:
            source=next(v for v,dd in grid.edges[blank] if dd==d)
            moves.append((board[source],d))
            board[blank],board[source]=board[source],0
            blank=source
        route=tuple(moves)
        verified=replay(p,route)
        if verified.placed!=len(board)-1 or verified.cost!=int(paid) or verified.cost!=floors[-1]:
            raise ValueError("invalid full-goal witness")
    if replay(p,route).cost<floors[-1]:raise ValueError("inconsistent cost floor")
    return floors[-1],route,int(lines[-1].split()[1])


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("input",type=Path);ap.add_argument("out",type=Path)
    ap.add_argument("--exe",type=Path,required=True);ap.add_argument("--seconds",type=int,default=330)
    ap.add_argument("--collect",action="store_true",help="reuse completed logs from this input")
    args=ap.parse_args()
    p=parse(args.input.read_bytes())
    args.out.mkdir(parents=True,exist_ok=True)
    source=Path(__file__).with_name("native")/"threshold.c"
    records=[]
    def job(reverse):
        name=args.input.stem+("_back" if reverse else "_front")
        log=args.out/(name+".log")
        request=command_input(p,reverse,args.seconds)
        if not args.collect:
            with log.open("w") as f:subprocess.run([args.exe.resolve()],input=request,text=True,stdout=f,check=True)
        raw=log.read_text()
        floor,order,nodes=read_proof(p,raw,reverse)
        return dict(reverse=reverse,full_cost_floor=floor,nodes=nodes,log=log.name,
                    request_sha256=sha256(request.encode()).hexdigest(),
                    log_sha256=sha256(log.read_bytes()).hexdigest()),order
    with ThreadPoolExecutor(2) as pool:
        results=list(pool.map(job,(False,True)))
    candidates=[p.order]
    for record,order in results:
        records.append(record);candidates.append(order)
    order=min(candidates,key=lambda o:(replay(p,o).cost,len(o)))
    result=replay(p,order)
    floor=max(r["full_cost_floor"] for r in records)
    partial=Grid(p).partial_bound(p.board)
    upper=max(p.k*(len(p.board)-1)-floor,partial)
    (args.out/(args.input.stem+"_native.txt")).write_text(format_result(p,order,result,
        optimal=result.score==upper,upper_bound=upper),encoding="utf-8")
    (args.out/(args.input.stem+"_proof.json")).write_text(json.dumps(dict(
        input_sha256=sha256(args.input.read_bytes()).hexdigest(),source_sha256=sha256(source.read_bytes()).hexdigest(),
        exe_sha256=sha256(args.exe.read_bytes()).hexdigest(),platform=platform.platform(),seconds=args.seconds,
        runs=records,partial_bound=partial,full_cost_floor=floor,upper_bound=upper),indent=2),encoding="utf-8")
    print(args.input.stem,result.score,upper)

if __name__=="__main__":
    main()
