#!/usr/bin/env python3
"""cycle_breakers.py <depcruise.json>: propose cut edges for runtime TS import cycles (Eades-Lin-Smyth greedy FAS).

census.py imports `breakers()`.
Type-only, core, npm and unresolved edges are not part of the runtime graph.
"""

from __future__ import annotations

import json
import sys
from collections import defaultdict


def graph(dc: dict) -> dict[str, set[str]]:
    g: dict[str, set[str]] = defaultdict(set)
    for m in dc.get("modules", []):
        for d in m.get("dependencies", []):
            types = d.get("dependencyTypes", [])
            if "type-only" in types or d.get("coreModule") or d.get("couldNotResolve"):
                continue
            if any(t.startswith("npm") for t in types):
                continue
            g[m["source"]].add(d["resolved"])
    return g


def sccs(g: dict[str, set[str]]) -> list[set[str]]:
    """Iterative Tarjan; components of size > 1 only."""
    idx: dict[str, int] = {}
    low: dict[str, int] = {}
    stack: list[str] = []
    on: set[str] = set()
    out: list[set[str]] = []
    nodes = sorted(set(g) | {v for vs in g.values() for v in vs})
    counter = 0
    for root in nodes:
        if root in idx:
            continue
        work = [(root, iter(sorted(g.get(root, ()))))]
        idx[root] = low[root] = counter
        counter += 1
        stack.append(root)
        on.add(root)
        while work:
            v, it = work[-1]
            advanced = False
            for w in it:
                if w not in idx:
                    idx[w] = low[w] = counter
                    counter += 1
                    stack.append(w)
                    on.add(w)
                    work.append((w, iter(sorted(g.get(w, ())))))
                    advanced = True
                    break
                if w in on:
                    low[v] = min(low[v], idx[w])
            if advanced:
                continue
            work.pop()
            if work:
                low[work[-1][0]] = min(low[work[-1][0]], low[v])
            if low[v] == idx[v]:
                comp = set()
                while True:
                    w = stack.pop()
                    on.discard(w)
                    comp.add(w)
                    if w == v:
                        break
                if len(comp) > 1:
                    out.append(comp)
    return out


def eades(comp: set[str], g: dict[str, set[str]]) -> list[tuple[str, str]]:
    sub = {v: {w for w in g.get(v, ()) if w in comp} for v in comp}
    pred = {v: {u for u in comp if v in sub[u]} for v in comp}
    left: list[str] = []
    right: list[str] = []
    rem = set(comp)
    while rem:
        changed = True
        while changed:
            changed = False
            for v in sorted(rem):
                if not (sub[v] & rem):
                    right.insert(0, v)
                    rem.discard(v)
                    changed = True
                elif not (pred[v] & rem):
                    left.append(v)
                    rem.discard(v)
                    changed = True
        if rem:
            v = max(sorted(rem), key=lambda x: len(sub[x] & rem) - len(pred[x] & rem))
            left.append(v)
            rem.discard(v)
    order = {v: i for i, v in enumerate(left + right)}
    return sorted((u, w) for u in comp for w in sub[u] if order[w] < order[u])


def breakers(dc: dict) -> list[dict]:
    g = graph(dc)
    return [{"scc": sorted(c), "cut": eades(c, g)} for c in sccs(g)]


if __name__ == "__main__":
    with open(sys.argv[1]) as fh:
        print(json.dumps(breakers(json.load(fh)), indent=1))
