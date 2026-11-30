"""Compare the compiled engine with independent unrestricted Dijkstra on small boards."""
import argparse
import heapq
from pathlib import Path
import random
import subprocess

from native_proof import read_proof
from pyatnashki.problem import Puzzle,replay


def oracle(board,rows,cols,prices):
    legal={}
    for i in range(rows*cols):
        y,x=divmod(i,cols)
        legal[i]=[(a*cols+b,d) for d,(a,b) in enumerate(((y+1,x),(y-1,x),(y,x+1),(y,x-1)))
                  if 0<=a<rows and 0<=b<cols]
    queue=[(0,board)]
    distance={board:0}
    while queue:
        g,state=heapq.heappop(queue)
        if g!=distance[state]:continue
        z=state.index(0)
        for j,d in legal[z]:
            new=list(state);new[z],new[j]=new[j],0;new=tuple(new)
            ng=g+prices[d]
            if new not in distance or ng<distance[new]:
                distance[new]=ng;heapq.heappush(queue,(ng,new))
    return distance


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("exe",type=Path)
    exe=ap.parse_args().exe.resolve()
    rng=random.Random(58703)
    checks=0
    for rows,cols in [(2,2),(2,3),(3,2),(1,6),(1,65),(65,1)]:
        for k in range(12):
            b=list(range(rows*cols));rng.shuffle(b);b=tuple(b)
            costs=tuple(rng.randint(1,4) for _ in range(4))
            dist=oracle(b,rows,cols,costs)
            goal=rng.choice(list(dist))
            optimum=dist[goal]
            for upper in (optimum,optimum+3):
                request=[rows,cols,upper,10,*costs,*b,*goal]
                raw=subprocess.check_output([exe],input=" ".join(map(str,request)),text=True)
                floors=[int(line.split()[1]) for line in raw.splitlines() if line.startswith("floor ")]
                assert floors[-1]==optimum,(request,raw)
                if upper>optimum:
                    line=next(line for line in raw.splitlines() if line.startswith("solution "))
                    _,g,moves=line.split(" ",2)
                    p=Puzzle(rows,cols,b,100,costs)
                    state=list(b);z=state.index(0);order=[]
                    for ch in moves:
                        d="UDLR".index(ch);j=z+(cols,-cols,1,-1)[d]
                        order.append((state[j],d))
                        state[z],state[j]=state[j],0;z=j
                    value=replay(p,order)
                    assert value.board==goal and value.cost==int(g)==optimum
                checks+=1
    print("Verified",checks,"native searches against exhaustive Dijkstra.")

if __name__=="__main__":main()
