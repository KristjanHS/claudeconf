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
    r"\b(?:(?P<crit>(?i:criticals?)\b(?![- ]path|\s+review)|Crit\b)"
    r"|(?P<imp>(?i:importants?)\b|Imp\b))"
)
# A lowercase word after a lowercase severity makes it an adjective ("critical points").
ADJECTIVE = re.compile(r"\s+(?!(?:findings?|issues?|fixed|or|nor|and)\b)[a-z]")
# Finding ids count as findings in a list or tally: "- C1: ...", "(review C1, I2–I4)", "0 Critical, I1/I2".
FINDING_IDS = re.compile(
    r"(?:^[ \t]*(?:[-*·•][ \t]*)?|\breview[ \t]+|(?i:critical|important)s?\b[ \t]*[,;:][ \t]*)"
    r"(?P<ids>[CI]\d+\b(?:[ \t]*[/+,–-][ \t]*[CI]?\d+\b)*)",
    re.M,
)
NEGATED = re.compile(
    r"\b(?:no|0|zero|nor|neither|without|not|none|nothing)(?:\s+|-)$", re.I
)
NEGATED_AFTER = re.compile(r"\s*(?:[:=(—–-]\s*)?(?:none|nil|zero|0(?![.\d]))\b", re.I)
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


def review_text(text: str) -> str:
    """The whole message when its subject names a review; else each paragraph naming one + the next."""
    paras = re.split(r"\n[ \t]*\n", text.strip())
    if REVIEW_LINE.search(paras[0].split("\n", 1)[0]):
        return text
    keep = {j for i, p in enumerate(paras) if REVIEW_LINE.search(p) for j in (i, i + 1)}
    return "\n\n".join(paras[j] for j in sorted(keep) if j < len(paras))


def verdict(text: str) -> str | None:
    """critical / important / clean from a message's review tally; None when it tallies neither.

    The worst finding wins. `clean` needs both severities seen and every mention negated
    ("no Critical or Important", "Critical 0, Important 0"); a review that rules out only one
    severity is not counted.
    """
    text = review_text(text)
    ms = [
        m
        for m in SEVERITY.finditer(text)
        if not (m[0].islower() and ADJECTIVE.match(text, m.end()))
    ]
    neg = [
        bool(NEGATED.search(text[max(0, m.start() - 12) : m.start()]))
        or bool(NEGATED_AFTER.match(text, m.end()))
        for m in ms
    ]
    for k in range(1, len(ms)):  # "no Critical or Important"
        if neg[k - 1] and CHAINED.fullmatch(text[ms[k - 1].end() : ms[k].start()]):
            neg[k] = True
    for k in range(len(ms) - 2, -1, -1):  # "Critical/Important: none"
        if neg[k + 1] and CHAINED.fullmatch(text[ms[k].end() : ms[k + 1].start()]):
            neg[k] = True
    seen: dict[str, set[bool]] = {"critical": set(), "important": set()}
    for m, n in zip(ms, neg, strict=True):
        seen["critical" if m["crit"] else "important"].add(n)
    for m in FINDING_IDS.finditer(text):
        for kind in re.findall(r"[CI]", m["ids"]):
            seen["critical" if kind == "C" else "important"].add(False)
    if False in seen["critical"]:
        return "critical"
    if False in seen["important"]:
        return "important"
    if seen["critical"] and seen["important"]:
        return "clean"
    return None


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
