"""Bound every competitive one-tile-missing endpoint, including parity and asymmetric costs."""
from concurrent.futures import ThreadPoolExecutor
import argparse
import json
from pathlib import Path
import subprocess

from native_proof import Grid,parse,replay
from pyatnashki.problem import format_result
from pyatnashki.search import goal_reachable


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("input",type=Path);ap.add_argument("output",type=Path)
    ap.add_argument("--seconds",type=int,default=3);ap.add_argument("--exe",type=Path,required=True)
    ap.add_argument("--reverse",action="store_true")
    ap.add_argument("--prior",type=Path,help="verified endpoint floors on the same starting puzzle")
    opt=ap.parse_args();p=parse(opt.input.read_bytes());grid=Grid(p);n=grid.n
    incumbent=replay(p,p.order)
    goal=tuple(range(1,n))+(0,)
    if incumbent.board!=goal:raise ValueError("expected verified full goal")
    vals=sorted(max(0,p.k-grid.tile_distance(t,i)) for i,t in enumerate(p.board) if t)
    two_missing=sum(vals[2:])
    required=(n-2)*p.k-incumbent.score
    if not 0<required<=500:raise ValueError("unsupported decision threshold")
    prior={}
    if opt.prior:
        previous=json.loads(opt.prior.read_text())
        if previous["input"]!=opt.input.name:raise ValueError("different input")
        prior={r["tile"]:r for r in previous["cases"] if "upper" in r}
    def run(t):
        b=list(goal);b[t-1],b[-1]=0,t
        if not goal_reachable(b,grid):return dict(tile=t,status="parity")
        if t in prior and prior[t]["upper"]<=incumbent.score:return prior[t]
        prices=tuple(p.costs[d^1] for d in range(4)) if opt.reverse else p.costs
        a,goal_board=(b,p.board) if opt.reverse else (p.board,b)
        req=[p.rows,p.cols,required,opt.seconds,*prices,*a,*goal_board]
        raw=subprocess.check_output([opt.exe.resolve()],input=" ".join(map(str,req)),text=True)
        lines=raw.splitlines()
        floor=max(int(x.split()[1]) for x in lines if x.startswith("floor "))
        floor=max(floor,prior.get(t,{}).get("full_endpoint_cost_floor",0))
        record=dict(tile=t,full_endpoint_cost_floor=floor,upper=(n-2)*p.k-floor,reverse=opt.reverse,
                    nodes=int(lines[-1].split()[1]),status=lines[-1].split()[0])
        solution=next((x for x in lines if x.startswith("solution ")),None)
        if solution:
            _,cost,word=solution.split(" ",2)
            if opt.reverse:word="".join("UDLR"["UDLR".index(ch)^1] for ch in reversed(word))
            board=list(p.board);z=board.index(0);order=[]
            for ch in word:
                d="UDLR".index(ch);s=next(v for v,dd in grid.edges[z] if dd==d)
                order.append((board[s],d));board[z],board[s]=board[s],0;z=s
            r=replay(p,order)
            if r.board!=tuple(b) or r.cost!=int(cost):raise RuntimeError("bad partial replay")
            (opt.output.parent/f"ref10_partial{t}.txt").write_text(format_result(p,order,r),encoding="utf-8")
            record["score"]=r.score
        return record
    with ThreadPoolExecutor(4) as pool:records=list(pool.map(run,range(1,n)))
    upper=max([two_missing]+[r["upper"] for r in records if "upper" in r])
    opt.output.write_text(json.dumps(dict(input=opt.input.name,incumbent=incumbent.score,
        seconds=opt.seconds,at_least_two_missing_upper=two_missing,partial_upper=upper,cases=records),indent=2))
    print("partial upper",upper,"two or more missing",two_missing,flush=True)

if __name__=="__main__":main()
