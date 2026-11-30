// Replacing a piece of a blank walk with another walk to the same cell
// permutes tile labels. Subsequent directions carry that permutation intact.
// Two disjoint edits with inverse label permutations preserve the final board.
"use strict";
function rewrite(states, charges, route, edges, costs, random, deadline, depth, slack) {
    const n = states[0].length, holes = states.map(s => s.indexOf(0));
    const pending = Array.from({length: states.length}, () => new Map());
    const available = new Map();
    const availablePairs = new Map();
    let best = null, ties = 0, nodes = 0;
    const walk = [];
    function offer(gain, edits, piece) {
        if (gain < 0 || (best && best.gain > gain)) return;
        if (!best || best.gain < gain) ties = 0;
        if (random() * ++ties < 1)
            best = {gain, edits: [...edits, {...piece, moves: walk.slice()}]};
    }
    const encode = (a,b) => a * 256 + b;
    const inverse = perm => perm.map(k => encode(k % 256, k >> 8)).sort((a,b) => a-b);
    const keyOf = perm => perm.join(",");
    // Only keep compositions that can be undone by a small third edit.
    function compose(first, second) {
        const get = (p,k) => {
            const entry = p.find(x => (x >> 8) === k);
            return entry === undefined ? k : entry % 256;
        };
        const domain = new Set([...first, ...second].map(x => x >> 8));
        const out = [];
        for (const a of domain) {
            const b = get(first, get(second, a));
            if (a !== b) out.push(encode(a,b));
        }
        return out.sort((a,b) => a-b);
    }
    for (let i = 0; i < route.length && performance.now() < deadline; ++i) {
        for (const [key, edit] of pending[i]) {
            const old = available.get(key);
            if (!old || edit.gain > old.gain) available.set(key, edit);
            for (const chain of edit.chains || []) {
                const prev = availablePairs.get(chain.key);
                if (!prev || prev.gain < chain.gain) availablePairs.set(chain.key, chain);
            }
        }
        const ends = Array.from({length:n}, () => []);
        const base = states[i];
        for (let j=i+1; j<states.length && j-i<=64; j++) {
            const end = states[j], changed = [];
            for (let c=0; c<n; ++c) if (end[c] !== base[c]) changed.push(c);
            if (changed.length <= depth+7) ends[holes[j]].push({j,end,changed});
        }
        const board = base.slice();
        const touched = new Uint8Array(n);
        const cells = [];
        // For each endpoint and label permutation keep only the cheapest edit
        // starting here before considering three-way combinations.
        const local = new Map();
        function visit(hole, prev, paid) {
            if ((++nodes & 1023) === 0 && performance.now() >= deadline) return;
            for (const {j,end,changed} of ends[hole]) {
                const gain = charges[j]-charges[i]-paid;
                if (gain < -slack) continue;
                let diff = [];
                for (const c of changed) {
                    if (board[c] !== end[c]) diff.push(encode(end[c],board[c]));
                    if (diff.length>6) break;
                }
                if (diff.length>6) continue;
                for (const c of cells) {
                    if (end[c] === base[c] && board[c] !== end[c])
                        diff.push(encode(end[c],board[c]));
                }
                if (!diff.length) {
                    if (gain || walk.length !== j-i || walk.some((d,k)=>route[i+k]!==d))
                        offer(gain, [], {i,j});
                } else if (diff.length<=6) {
                    diff.sort((a,b)=>a-b);
                    const key=keyOf(diff), inv=keyOf(inverse(diff));
                    const single=available.get(inv), pair=availablePairs.get(inv);
                    if (single) offer(gain+single.gain,[single],{i,j});
                    if (pair) offer(gain+pair.gain,pair.edits,{i,j});
                    const localKey = j+"|"+key;
                    const old=local.get(localKey);
                    if (!old || old.gain<gain)
                        local.set(localKey,{i,j,gain,key,diff,moves:walk.slice()});
                }
            }
            if (walk.length === depth) return;
            for (let d=0; d<4; ++d) {
                const next=edges[hole][d];
                if (next<0 || next===prev) continue;
                const fresh=!touched[next];
                if (fresh) { touched[next]=1; cells.push(next); }
                board[hole]=board[next]; board[next]=0; walk.push(d);
                visit(next,hole,paid+costs[d]);
                walk.pop(); board[next]=board[hole]; board[hole]=0;
                if (fresh) { touched[next]=0; cells.pop(); }
            }
        }
        cells.push(holes[i]); touched[holes[i]]=1;
        visit(holes[i],-1,0);
        for (const edit of local.values()) {
            const slot = pending[edit.j], old=slot.get(edit.key);
            if (old && old.gain >= edit.gain && old.i >= edit.i) continue;
            // Compose only with overlapping small permutations. A disjoint
            // product is also legal, but rarely occurs in a single short edit.
            if (edit.diff.length<=4 && edit.gain>=0) {
                edit.chains=[];
                for (const prev of available.values()) {
                    if (prev.diff.length>4 || prev.gain+edit.gain<=0 ||
                        !edit.diff.some(x=>prev.diff.some(y=>(x>>8)===(y>>8)))) continue;
                    const product=compose(prev.diff,edit.diff);
                    if (product.length && product.length<=6)
                        edit.chains.push({key:keyOf(product),gain:prev.gain+edit.gain,edits:[prev,edit]});
                }
            }
            if (!old || edit.gain>=old.gain) slot.set(edit.key,edit);
        }
    }
    if (!best) return null;
    const result=route.slice();
    for (const e of best.edits.slice().reverse()) result.splice(e.i,e.j-e.i,...e.moves);
    return result;
}
module.exports = {rewrite};
