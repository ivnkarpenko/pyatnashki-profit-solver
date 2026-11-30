"""Try eliminating each still-competitive partial endpoint at the incumbent score."""
from concurrent.futures import ThreadPoolExecutor
import argparse
import json
from pathlib import Path
import subprocess

from native_proof import Grid,parse,replay,format_result


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    for key in ("input","prior","output"):ap.add_argument(key,type=Path)
    ap.add_argument("--exe",type=Path,required=True);ap.add_argument("--seconds",type=int,default=12)
    ap.add_argument("--full-floor",type=int,required=True)
    opt=ap.parse_args();p=parse(opt.input.read_bytes());grid=Grid(p)
    old=json.loads(opt.prior.read_text());out=opt.output.parent
    prev=parse((out/old["input"]).read_bytes())
    if (p.board,p.costs,p.k,p.rows,p.cols)!=(prev.board,prev.costs,prev.k,prev.rows,prev.cols):
        raise ValueError("different certified input")
    witness=replay(p,p.order);n=grid.n
    if witness.placed!=n-1:raise ValueError("full incumbent required")
    limit=(n-2)*p.k-witness.score-1
    def run(record):
        if "upper" not in record:return record
        t=record["tile"];b=list(witness.board);b[t-1],b[-1]=0,t
        # Appending the one final move makes this a complete solution.
        if grid.taxicab(t-1,n-1)==1:
            d=grid.direction[t-1][n-1]
            record["upper"]=min(record["upper"],(n-2)*p.k-(opt.full_floor-p.costs[d]))
        if record["upper"]<=witness.score:return record
        req=[p.rows,p.cols,limit,opt.seconds,*p.costs,*p.board,*b]
        answer=subprocess.check_output([opt.exe.resolve(),"--decision"],input=" ".join(map(str,req)),text=True)
        parts=answer.split();status=int(parts[1]);record["decision_nodes"]=int(parts[2])
        if status==-1:
            record["upper"]=min(witness.score,record["upper"])
        elif status>=0:
            g=Grid(p);board=list(p.board);blank=board.index(0);route=[]
            for ch in parts[3]:
                d="UDLR".index(ch);s=next(v for v,dd in g.edges[blank] if dd==d)
                route.append((board[s],d));board[blank],board[s]=board[s],0;blank=s
            r=replay(p,route)
            if r.board!=tuple(b) or r.cost!=status:raise RuntimeError("bad endpoint")
            (out/f"ref10_partial{t}.txt").write_text(format_result(p,route,r),encoding="utf-8")
            record["score"]=r.score
        return record
    with ThreadPoolExecutor(4) as pool:cases=list(pool.map(run,old["cases"]))
    bound=max(old["at_least_two_missing_upper"],*(r["upper"] for r in cases if "upper" in r))
    opt.output.write_text(json.dumps(dict(input=opt.input.name,partial_upper=bound,
        at_least_two_missing_upper=old["at_least_two_missing_upper"],cases=cases,
        seconds=opt.seconds,decision_cost_limit=limit),indent=2))
    print("all partial finishes <=",bound)

if __name__=="__main__":main()
