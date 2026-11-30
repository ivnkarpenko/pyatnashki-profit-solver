// Optional Node.js worker. Input and output are JSON, directions move tiles.
// Optimizes a given route by searching for cheaper paths between its snapshots.
"use strict";
const fs = require("node:fs");
const { performance } = require("node:perf_hooks");
const { rewrite } = require("./permutation_search.js");
const input = JSON.parse(fs.readFileSync(0, "utf8"));
const { rows, cols, board, costs, seconds, seed } = input;
const n = rows * cols;
if (!costs.every(x => Number.isSafeInteger(x) && x > 0) ||
    Math.max(...costs) * (n + input.order.length + 1) >= Number.MAX_SAFE_INTEGER / 8)
    throw Error("This optional worker requires positive, safely representable costs");
const edges = Array.from({length: n}, (_, i) => [
    i + cols < n ? i + cols : -1, i >= cols ? i - cols : -1,
    i % cols < cols - 1 ? i + 1 : -1, i % cols ? i - 1 : -1
]);
let randomState = seed >>> 0;
function random() {
    randomState = (Math.imul(1664525, randomState) + 1013904223) >>> 0;
    return randomState / 4294967296;
}
const row = Array.from({length: n}, (_, i) => Math.floor(i / cols));
const col = Array.from({length: n}, (_, i) => i % cols);
function distance(i, j) {
    const dr = row[j] - row[i], dc = col[j] - col[i];
    return Math.abs(dr) * costs[dr > 0 ? 1 : 0] + Math.abs(dc) * costs[dc > 0 ? 3 : 2];
}
function snapshots(route) {
    const states = [board.slice()];
    const charges = [0];
    let blank = board.indexOf(0);
    for (const d of route) {
        const next = edges[blank][d], state = states.at(-1).slice();
        if (next < 0) throw Error("Invalid source route");
        state[blank] = state[next];
        state[next] = 0;
        blank = next;
        states.push(state);
        charges.push(charges.at(-1) + costs[d]);
    }
    return {states, charges};
}
let nodes = 0;
const deadline = performance.now() + seconds * 1000;
function reconnect(start, goal, limit, nodeCap) {
    const target = new Int32Array(n);
    goal.forEach((t,i) => target[t] = i);
    const dist = start.reduce((h,t,i) => h + (t ? distance(i,target[t]) : 0), 0);
    if (dist > limit) return null;
    const state = start.slice(), path = [];
    const stop = nodes + nodeCap;
    const rotation = Math.floor(random() * 4);
    let aborted = false;
    function visit(blank, previous, paid, h, bound) {
        if (!h) return true;
        if (++nodes >= stop || ((nodes & 1023) === 0 && performance.now() >= deadline)) {
            aborted = true;
            return false;
        }
        // Explore moves that reduce Manhattan distance before detours.
        for (let pass = 0; pass < 2; ++pass) for (let k = 0; k < 4; ++k) {
            const d = (rotation + k) & 3, source = edges[blank][d];
            if (source < 0 || source === previous) continue;
            const tile = state[source], targetCell = target[tile];
            const nh = h + distance(blank,targetCell) - distance(source,targetCell);
            if ((nh < h) !== (pass === 0) || paid + costs[d] + nh > bound) continue;
            state[blank] = tile;
            state[source] = 0;
            path.push(d);
            if (visit(source, blank, paid + costs[d], nh, bound)) return true;
            path.pop();
            state[source] = tile;
            state[blank] = 0;
            if (aborted) return false;
        }
        return false;
    }
    for (let bound = dist; bound <= limit && !aborted; ++bound)
        if (visit(state.indexOf(0), -1, 0, dist, bound)) return path;
    return null;
}
let route = input.order.slice(), best = route.slice(), price = 0, rounds = 0, changes = 0;
const cost = route => route.reduce((v,d) => v + costs[d], 0);
price = cost(best);
while (route.length >= 4 && performance.now() < deadline) {
    const {states, charges} = snapshots(route);
    if (route.length >= 16 && (rounds + seed) % 3 === 0) {
        const next = rewrite(states, charges, route, edges, costs, random,
                             Math.min(deadline, performance.now()+800), 4 + rounds % 5, 2);
        if (next && next.length <= 2048 && cost(next) <= cost(route)) {
            const final = snapshots(next).states.at(-1);
            if (!final.every((tile,i) => tile === states.at(-1)[i]))
                throw Error("Permutation rewrite changed endpoint");
            route = next;
            const paid = cost(route);
            if (paid < price || (paid === price && route.length < best.length)) {
                best = route.slice(); price = paid;
            }
        }
        rounds++;
        continue;
    }
    const candidates = [];
    const lengths = [8, 12, 16, 20, 24, 28, 32, 40, 48, 60, 72, 90, route.length];
    for (let i = 0; i < route.length; i++) {
        for (const length of new Set(lengths)) {
            const j = i + length;
            if (j > route.length) continue;
            const targets = new Int32Array(n);
            states[j].forEach((t,c) => targets[t] = c);
            const h = states[i].reduce((v,t,c) => v + (t ? distance(c,targets[t]) : 0), 0);
            const excess = charges[j] - charges[i] - h;
            if (excess > 0 || (rounds % 3 === 2 && random() < 0.06))
                candidates.push({i,j,rank:(excess + 2) * (0.2 + random()) / Math.sqrt(length)});
        }
    }
    candidates.sort((a,b) => b.rank - a.rank);
    if (!candidates.length) break;
    let changed = false;
    // Occasionally find an equal-cost path. Its intermediate states create
    // new windows on the next pass, while the saved incumbent never worsens.
    const allowNeutral = rounds % 3 === 2;
    const cap = [12000, 55000, 18000, 150000][rounds % 4];
    for (const {i,j} of candidates.slice(0, 100)) {
        if (performance.now() >= deadline) break;
        const old = route.slice(i,j);
        const alt = reconnect(states[i],states[j],charges[j]-charges[i]-(allowNeutral ? 0 : 1),cap);
        if (alt && (alt.length !== old.length || alt.some((d,k) => d !== old[k]))) {
            route.splice(i, j-i, ...alt);
            changed = true;
            changes++;
            const now = cost(route);
            if (now < price || (now === price && route.length < best.length)) {
                best = route.slice(); price = now;
            }
            break;
        }
    }
    if (!changed && rounds % 5 === 4) route = best.slice();
    rounds++;
}
process.stdout.write(JSON.stringify({order:best, cost:price, nodes, rounds, changes}));
