"""Per-function cognitive complexity for shell (tree-sitter-bash), plus one `<main>` record per file.

usage: uvx -q --with tree-sitter==0.26.0 --with tree-sitter-bash==0.25.1 python -I sh_fn_metrics.py FILE...
Emits a JSON list of {file, fn, line, end_line, loc, cognitive, ccn, max_nesting, params}; `<main>` scores the
top-level statements outside any function (C-B4a).
"""

import json
import re
import sys

import tree_sitter_bash
from tree_sitter import Language, Parser

LANG = Language(tree_sitter_bash.language())
NESTING = {
    "if_statement",
    "for_statement",
    "c_style_for_statement",
    "while_statement",
    "case_statement",
}
FLAT = {"elif_clause", "else_clause"}
POS = re.compile(rb"\$\{?([1-9])")


def bool_runs(node) -> tuple[int, int]:
    """Runs of like boolean operators under a list / test node (Sonar: each sequence +1), and the op count."""
    ops = []

    def walk(n):
        if n.type in ("&&", "||"):
            ops.append(n.type)
        for c in n.children:
            if c.type not in NESTING and c.type != "function_definition":
                walk(c)

    walk(node)
    runs = sum(1 for i, op in enumerate(ops) if i == 0 or ops[i - 1] != op)
    return runs, len(ops)


def score(node) -> tuple[int, int, int]:
    cog, ccn, max_depth = 0, 1, 0

    def visit(n, depth):
        nonlocal cog, ccn, max_depth
        t, child_depth = n.type, depth
        if t in NESTING:
            cog += 1 + depth
            ccn += t != "case_statement"
            child_depth = depth + 1
            max_depth = max(max_depth, child_depth)
        elif t in FLAT:
            cog += 1
            ccn += t == "elif_clause"
        elif t == "case_item":
            ccn += 1
        elif t == "function_definition":
            child_depth = depth + 1
        outer_chain = n.parent is None or n.parent.type != "list"
        if t in ("list", "test_command") and outer_chain:
            runs, nops = bool_runs(n)
            cog += runs
            ccn += nops
        for c in n.children:
            visit(c, child_depth)

    visit(node, 0)
    return cog, ccn, max_depth


def loc(text: bytes) -> int:
    return sum(
        1 for ln in text.splitlines() if ln.strip() and not ln.strip().startswith(b"#")
    )


def records(path: str) -> list[dict]:
    with open(path, "rb") as fh:
        src = fh.read()
    root = Parser(LANG).parse(src).root_node
    out, stack = [], [root]
    while stack:
        n = stack.pop()
        if n.type == "function_definition":
            cog, ccn, depth = score(n.child_by_field_name("body"))
            text = src[n.start_byte : n.end_byte]
            out.append(
                {
                    "file": path,
                    "fn": n.child_by_field_name("name").text.decode(),
                    "line": n.start_point[0] + 1,
                    "end_line": n.end_point[0] + 1,
                    "loc": loc(text),
                    "cognitive": cog,
                    "ccn": ccn,
                    "max_nesting": depth,
                    "params": max((int(m) for m in POS.findall(text)), default=0),
                }
            )
        stack.extend(reversed(n.children))
    cog = ccn_extra = depth = lines = 0
    for c in root.children:
        if c.type == "function_definition":
            continue
        a, b, d = score(c)
        cog, ccn_extra, depth = cog + a, ccn_extra + b - 1, max(depth, d)
        lines += loc(src[c.start_byte : c.end_byte])
    out.append(
        {
            "file": path,
            "fn": "<main>",
            "line": 1,
            "end_line": root.end_point[0] + 1,
            "loc": lines,
            "cognitive": cog,
            "ccn": 1 + ccn_extra,
            "max_nesting": depth,
            "params": 0,
        }
    )
    return out


if __name__ == "__main__":
    json.dump([r for p in sys.argv[1:] for r in records(p)], sys.stdout, indent=1)
    print()
