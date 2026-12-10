"""Bats test-smell probe (no maintained bats linter exists; shellcheck covers SC2314/SC2315 only).

Usage: python3 -I bats_smells.py <path>... -> JSON list.
Per @test block:
  test-smells/run-unchecked  a bare `run` (not `run -N` / `run !`) whose result is never checked before the next
                             run or block end: no $status/$output/${lines[..]}/assert_*/refute_*/[ ]/oracle helper
                             (bats `run` swallows the exit code)
  test-smells/skipped        unconditional `skip` as the first statement
  test-smells/no-oracle      block has no run, no [ / [[ / test, no assert/refute, no grep -q, no fail/false,
                             and calls no file-local helper that holds an oracle
"""

import json
import re
import sys
from pathlib import Path

TEST_RE = re.compile(r"^\s*@test\s+(['\"])(.*)\1\s*\{\s*$")
HELPER_DEF_RE = re.compile(r"^\s*(?:function\s+)?([A-Za-z_][\w-]*)\s*\(\)\s*\{")
RUN_RE = re.compile(r"^\s*run\b")
RUN_CHECKED_RE = re.compile(r"^\s*run\s+(-\d+|!)\s")  # bats >=1.5 built-in status check
CHECK_RE = re.compile(
    r"\$status|\$\{?output\}?|\$\{lines\[|\w*assert\w*|\w*refute\w*|\[\s|\[\[\s|\bfail\b"
)
ORACLE_RE = re.compile(
    r"\[\s|\[\[\s|\btest\s|\w*assert\w*|\w*refute\w*|\bgrep\s+-\w*q|\bdiff\b|"
    r"^\s*!\s|\bcmp\b|\bfail\b|\bfalse\b|return\s+1|exit\s+1|\bbats_require\w*|\brun\b"
)


def oracle_helpers(lines):
    """File-local helper functions whose body holds an oracle (direct, then transitive)."""
    bodies, cur = {}, None
    for s in lines:
        m = HELPER_DEF_RE.match(s)
        if m and not TEST_RE.match(s):
            cur = m.group(1)
            bodies[cur] = []
        elif cur is not None:
            if s.startswith("}"):
                cur = None
            else:
                bodies[cur].append(s)
    good = {
        n
        for n, b in bodies.items()
        if any(CHECK_RE.search(t) or RUN_CHECKED_RE.match(t) for t in b)
    }
    changed = True
    while changed:
        changed = False
        for n, b in bodies.items():
            if n not in good and any(
                re.search(rf"\b{re.escape(g)}\b", t) for g in good for t in b
            ):
                good.add(n)
                changed = True
    return good


def blocks(lines):
    i = 0
    while i < len(lines):
        m = TEST_RE.match(lines[i])
        if not m:
            i += 1
            continue
        start, depth, body = i, 1, []
        i += 1
        while i < len(lines) and depth:
            s = lines[i]
            depth += s.count("{") - s.count("}")
            if depth > 0:
                body.append((i + 1, s))
            i += 1
        yield m.group(2), start + 1, body


def scan(path):
    out = []
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    helpers = oracle_helpers(lines)
    helper_re = (
        re.compile(r"\b(" + "|".join(map(re.escape, sorted(helpers))) + r")\b")
        if helpers
        else None
    )

    def checks(t):
        return bool(CHECK_RE.search(t) or (helper_re and helper_re.search(t)))

    for name, line, body in blocks(lines):
        code = [
            (n, s.split(" #")[0])
            for n, s in body
            if s.strip() and not s.strip().startswith("#")
        ]

        def hit(probe, ln, name=name):
            out.append(
                {
                    "id": "test-smells",
                    "probe": probe,
                    "file": str(path),
                    "line": ln,
                    "test": name,
                }
            )

        if code and re.match(r"^\s*skip\b", code[0][1]):
            hit("skipped", code[0][0])
            continue
        if not any(
            ORACLE_RE.search(s) or (helper_re and helper_re.search(s)) for _, s in code
        ):
            hit("no-oracle", line)
            continue
        for idx, (n, s) in enumerate(code):
            if RUN_RE.match(s) and not RUN_CHECKED_RE.match(s):
                rest = []
                for _, t in code[idx + 1 :]:
                    if RUN_RE.match(t):
                        break
                    rest.append(t)
                if not any(checks(t) for t in rest):
                    hit("run-unchecked", n)
    return out


def main(argv):
    files = []
    for arg in argv or ["."]:
        p = Path(arg)
        files += (
            [p]
            if p.is_file()
            else sorted(
                f
                for f in p.rglob("*.bats")
                if "bats-core" not in f.parts and "helpers" not in f.parts
            )
        )
    json.dump([h for f in files for h in scan(f)], sys.stdout, indent=1)


if __name__ == "__main__":
    main(sys.argv[1:])
