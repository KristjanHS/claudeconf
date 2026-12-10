#!/usr/bin/env python3
"""Removed-guard gate for one refactor slice's diff (TS/JS + Python); per slice only, never a history detector.

usage: git diff -U0 <base> -- <paths> | python3 removed_guards.py   (or: diff -u old new | ...)
Exit 1 when a condition atom, throw/raise/assert, or a guard keyword leaves a file without reappearing on
an added line. C-B4c fixes: calls → `callee(…)` + argument identifiers; arrow / `.filter` predicates read;
atoms with an unbalanced `{`/`}` dropped.
"""

from __future__ import annotations

import json
import re
import sys
from collections import Counter

TERNARY = (
    re.compile(r"\S\s+if\s+(.+?)\s+else\b"),  # python: x if C else y
    re.compile(r"(?:return|=|\(|,)\s*([^?=(,]+?)\s*\?(?![?.])"),  # ts/js: C ? x : y
)
ARROW = re.compile(r"=>\s*([^{;][^;]*)")  # ts/js arrow body; python lambda below
LAMBDA = re.compile(r"\blambda\b[^:]*:\s*(.+)")
PREDICATE = re.compile(r"[<>]=?|[!=]==?|\bis\b|\bin\b|&&|\|\||\band\b|\bor\b|^\s*!")
SPLIT = re.compile(r"&&|\|\||\band\b|\bor\b")
CALL = re.compile(r"([A-Za-z_$][\w$]*(?:\??\.[A-Za-z_$][\w$]*)*)\(([^()]*)\)")
IDENT = re.compile(r"[A-Za-z_$][\w$]*")
KEYWORDS = {
    "not",
    "and",
    "or",
    "in",
    "is",
    "None",
    "True",
    "False",
    "null",
    "undefined",
    "true",
    "false",
}
HARD = re.compile(
    r"\b(throw|raise|assert|invariant|abort|reject)\b|"
    r"\b\w*(auth|valid|sanitiz|permission|allow|deny|limit|guard|escape)\w*\b",
    re.IGNORECASE,
)


def balanced_arg(text: str) -> str:
    """Text inside the leading `(…)`, or up to the first unmatched `)` / top-level `,`."""
    depth = 0
    for i, ch in enumerate(text):
        depth += {"(": 1, ")": -1}.get(ch, 0)
        if depth < 0 or (depth == 0 and ch == ","):
            return text[:i]
    return text


def normalise(atom: str) -> list[str]:
    """`f(a, g(b))` → `f(…)`, `g(…)`, `a`, `b`: an added argument is never a lost atom."""
    out: list[str] = []
    prev = None
    while prev != atom:
        prev = atom

        def sub(m: re.Match) -> str:
            out.extend(i for i in IDENT.findall(m.group(2)) if i not in KEYWORDS)
            return f"{m.group(1)}\x01"  # paren-free marker, so the outer call matches next pass

        atom = CALL.sub(sub, atom)
    atom = atom.replace("\x01", "(…)")
    if atom.count("{") != atom.count("}"):
        return out
    return [atom, *out]


def conditions(line: str) -> list[str]:
    conds = [t.group(1) for rx in TERNARY for t in rx.finditer(line)]
    m = re.match(r"\s*(?:\}\s*else\s+)?(?:if|elif|while)\b\s*(.*)", line)
    if m:
        rest = m.group(1)
        if rest.startswith("("):  # ts/js: take the balanced (...) only
            depth = 0
            for i, ch in enumerate(rest):
                depth += {"(": 1, ")": -1}.get(ch, 0)
                if depth == 0:
                    rest = rest[1:i]
                    break
        conds.append(re.sub(r"[:{]\s*$", "", rest).strip())
    r = re.match(r"\s*return\s+(.*?);?\s*$", line)
    if r and "?" not in r.group(1) and PREDICATE.search(r.group(1)):
        conds.append(r.group(1))  # `if c: return True else: return False` -> `return c`
    for rx in (ARROW, LAMBDA):
        for t in rx.finditer(line):
            body = balanced_arg(t.group(1)).strip().rstrip(";")
            if PREDICATE.search(body):
                conds.append(body)  # guard moved into `.filter(p => …)` / `lambda p: …`
    return conds


def wrapped(a: str) -> bool:
    depth = 0
    for i, ch in enumerate(a):
        depth += {"(": 1, ")": -1}.get(ch, 0)
        if depth == 0 and i < len(a) - 1:
            return False
    return a.startswith("(") and a.endswith(")")


def trim(part: str) -> str:
    """Strip `!`, `not` and unbalanced or wrapping parens; a call's own `)` stays."""
    a = part.strip()
    while True:
        b = re.sub(r"^(!+|not\s+)", "", a).strip()
        if b.startswith("(") and b.count("(") > b.count(")"):
            b = b[1:]
        elif b.endswith(")") and b.count(")") > b.count("("):
            b = b[:-1]
        elif wrapped(b):
            b = b[1:-1]
        if b == a:
            return a
        a = b.strip()


def atoms(line: str) -> list[str]:
    out = []
    for cond in conditions(line):
        for part in SPLIT.split(cond):
            a = trim(part)
            a = re.sub(r"\s+", "", a)
            if a:
                out.extend(normalise(a))
    return out


def hard(line: str) -> list[str]:
    return [m.group(0).lower() for m in HARD.finditer(line)]


def scan(lines) -> list[dict]:
    files: dict[str, dict[str, Counter]] = {}
    cur = None
    for raw in lines:
        if raw.startswith(("+++ ", "--- ")):
            name = raw[4:].split("\t")[0].strip().removeprefix("a/").removeprefix("b/")
            if raw.startswith("+++ "):
                cur = files.setdefault(name, {"-": Counter(), "+": Counter()})
            continue
        if cur is None or raw[:1] not in "+-":
            continue
        body = raw[1:]
        if re.match(r"\s*(#|//)", body):
            continue
        cur[raw[0]].update(atoms(body) + hard(body))
    report = []
    for name, c in files.items():
        lost = c["-"] - c["+"]
        if lost:
            report.append({"file": name, "lost": sorted(lost.elements())})
    return report


def main() -> int:
    report = scan(sys.stdin)
    print(json.dumps({"flagged": report}, indent=1))
    return 1 if report else 0


if __name__ == "__main__":
    sys.exit(main())
