"""Checkpoint exhaustive fixed-price decisions by splitting timed-out prefixes."""
import argparse
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
from pathlib import Path
import subprocess
from time import perf_counter

from native_proof import Grid, parse, replay


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("input",type=Path);ap.add_argument("checkpoint",type=Path)
    ap.add_argument("--exe",type=Path,required=True);ap.add_argument("--seconds",type=int,default=160)
    ap.add_argument("--workers",type=int,default=4);ap.add_argument("--slice",type=int,default=3)
    ap.add_argument("--initial-floor",type=int,required=True,help="previously proven full cost lower bound")
    opt=ap.parse_args()
    raw=opt.input.read_bytes();digest=sha256(raw).hexdigest()
    p=parse(raw);goal=replay(p,p.order);grid=Grid(p)
    if goal.placed!=grid.n-1:raise ValueError("incumbent must solve the whole board")
    if opt.checkpoint.exists():
        doc=json.loads(opt.checkpoint.read_text())
        if doc["input_sha256"]!=digest:raise ValueError("changed input")
    else:
        doc=dict(input_sha256=digest,floor=opt.initial_floor,pending=[""],resolved=0,
                 nodes=0,elapsed=0,witness=None,completed=[])
    start=perf_counter()
    def prepare(prefix):
        b=list(p.board);z=b.index(0);cost=0
        for ch in prefix:
            d="UDLR".index(ch)
            s=next(v for v,dd in grid.edges[z] if dd==d)
            b[z],b[s]=b[s],0;z=s;cost+=p.costs[d]
        return b,z,cost
    def attempt(prefix):
        b,z,cost=prepare(prefix)
        if cost+grid.full_cost_bound(b)>doc["floor"]:return -1,0,"",[]
        data=[p.rows,p.cols,doc["floor"]-cost,opt.slice,*p.costs,*b,*goal.board]
        raw=subprocess.check_output([opt.exe.resolve(),"--decision"],input=" ".join(map(str,data)),text=True)
        parts=raw.split()
        if parts[0]!="decision":raise ValueError("wrong native protocol")
        status,nodes=map(int,parts[1:3])
        children=[]
        if status==-2:
            for _,d in grid.edges[z]:
                if not prefix or d!=("UDLR".index(prefix[-1])^1):children.append(prefix+"UDLR"[d])
        return status,nodes,parts[3] if len(parts)>3 else "",children
    def save(pending):
        doc["pending"]=list(pending)
        tmp=opt.checkpoint.with_suffix(".tmp")
        tmp.write_text(json.dumps(doc),encoding="utf-8");tmp.replace(opt.checkpoint)
    pending=deque(doc["pending"])
    base_elapsed=doc["elapsed"]
    with ThreadPoolExecutor(opt.workers) as pool:
        while perf_counter()-start<opt.seconds and doc["floor"]<goal.cost and doc["witness"] is None:
            if not pending:
                doc["completed"].append(doc["floor"])
                doc["floor"]+=1;pending.append("")
                print("new certified floor",doc["floor"],flush=True);save(pending)
                continue
            batch=[pending.popleft() for _ in range(min(len(pending),opt.workers))]
            for prefix,(status,nodes,suffix,children) in zip(batch,pool.map(attempt,batch)):
                doc["nodes"]+=nodes
                if status==-1:doc["resolved"]+=1
                elif status==-2:pending.extend(children)
                else:
                    witness=prefix+suffix
                    b,_,charge=prepare(witness)
                    if tuple(b)!=goal.board or charge!=doc["floor"]:raise ValueError("invalid optimum witness")
                    doc["witness"]=witness
            doc["elapsed"]=base_elapsed+perf_counter()-start
            save(pending)
    print("floor",doc["floor"],"pending",len(pending),"nodes",doc["nodes"],"witness",doc["witness"])

if __name__=="__main__":main()
