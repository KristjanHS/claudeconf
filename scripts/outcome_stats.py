#!/usr/bin/env python3
"""Prints outcome figures from git history: python3 scripts/outcome_stats.py [REV]

Default: this repo's agent-commit shares, the claudeconf column of docs/measurements/outcomes.md.
`--reviews REPO [UNTIL]`: review verdict shares of REPO's history, docs/measurements/README.md.

An agent commit is a non-merge commit with a `Co-Authored-By: Claude` trailer. Figures are ratios
only: no commit counts, sizes or dates leave this script.
"""

import re
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
AGENT = re.compile(r"^co-authored-by:\s*claude\b", re.I | re.M)
REVERTS_SHA = re.compile(r"This reverts commit ([0-9a-f]{7,40})")
REVERT_SUBJECT = re.compile(r'^Revert "(.*)"$')
FIX = re.compile(r"^fix(\([^)]*\))?!?:", re.I)
REVIEW = re.compile(r"\breview\b", re.I)
REVIEW_LINE = re.compile(r"\breview", re.I)
SEVERITY = re.compile(
    r"\b(?:(?i:critical)(?![- ]path|\s+review)|(?i:important)|Crit|Imp)\b"
)
NEGATED = re.compile(r"(?:\bno|\b0|\bzero|\bnor|\bwithout)[\s-]+$", re.I)
CHAINED = re.compile(r"\s*/\s*|\s+(?:or|nor)\s+", re.I)
MIN_REVIEWS = 10


def pct(n: int, d: int) -> str:
    p = 100 * n / d
    if n in (0, d):
        return f"{100 * n // d}%"
    return "under 1%" if p < 0.5 else "over 99%" if p >= 99.5 else f"{int(p + 0.5)}%"


def rows(rev: str = "HEAD") -> dict[str, str]:
    log = subprocess.run(
        ["git", "-C", str(REPO), "log", "--format=%H%x1f%P%x1f%s%x1f%B%x1e", rev],
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    commits = [c.strip("\n").split("\x1f") for c in log.split("\x1e") if c.strip()]
    shas = {s for _, _, _, body in commits for s in REVERTS_SHA.findall(body)}
    subjects = {m[1] for _, _, subj, _ in commits if (m := REVERT_SUBJECT.match(subj))}
    agent = [
        (h, s)
        for h, parents, s, body in commits
        if " " not in parents and AGENT.search(body)
    ]
    if not agent:
        return {}
    reverted = sum(
        1 for h, s in agent if s in subjects or any(h.startswith(x) for x in shas)
    )
    review_fixes = sum(1 for _, s in agent if FIX.match(s) and REVIEW.search(s))
    return {
        "Agent commits later reverted": pct(reverted, len(agent)),
        "Agent commits that fix a review finding": pct(review_fixes, len(agent)),
    }


def verdict(text: str) -> str | None:
    """critical / important / clean from a message's review lines (+ each one's wrapped next line)."""
    ls = text.splitlines()
    keep = {j for i, ln in enumerate(ls) if REVIEW_LINE.search(ln) for j in (i, i + 1)}
    lines = "\n".join(ls[j] for j in sorted(keep) if j < len(ls))
    found, seen, prev = set(), False, None
    for m in SEVERITY.finditer(lines):
        neg = bool(NEGATED.search(lines[max(0, m.start() - 12) : m.start()]))
        if prev and prev[1] and CHAINED.fullmatch(lines[prev[0] : m.start()]):
            neg = True
        seen = True
        if not neg:
            found.add("critical" if m[0].lower().startswith("crit") else "important")
        prev = (m.end(), neg)
    if not seen:
        return None
    return "critical" if "critical" in found else "important" if found else "clean"


def review_rows(repo: str, until: str | None = None) -> dict[str, str]:
    cmd = ["git", "-C", repo, "log", "--no-merges", "--format=%B%x1e"]
    log = subprocess.run(
        cmd + ([f"--until={until}"] if until else []),
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    verdicts = [v for b in log.split("\x1e") if (v := verdict(b))]
    if len(verdicts) < MIN_REVIEWS:
        return {}
    return {
        "Reviews that caught a Critical": pct(
            verdicts.count("critical"), len(verdicts)
        ),
        "Reviews that caught Important only": pct(
            verdicts.count("important"), len(verdicts)
        ),
        "Reviews with no Critical or Important": pct(
            verdicts.count("clean"), len(verdicts)
        ),
    }


if __name__ == "__main__":
    args = sys.argv[1:]
    out = review_rows(*args[1:3]) if args[:1] == ["--reviews"] else rows(*args[:1])
    for label, value in out.items():
        print(f"{label}: {value}")
