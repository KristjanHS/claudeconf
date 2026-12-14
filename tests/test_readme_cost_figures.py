"""README's hand-kept cost table says exactly what its linked pages say.

Each expected row pins the README's metric and figure cells verbatim (so a swapped number or a flipped
qualifier fails) and, for its source page, the context the figure is copied from, figure and unit
together (whitespace-normalised). The README must carry exactly these rows, in this order.
"""

from __future__ import annotations

import re
from pathlib import Path

from conftest import REPO_ROOT

END_MARKER = "<!-- context-cost:end -->"
LINK = re.compile(r"\]\(([^)#]+)(?:#[^)]*)?\)")

COST_MODEL = "docs/measurements/context-cost-model.md"
# Its summary sentence is checked against its own table by test_outcome_table.py.
OUTCOMES = "docs/measurements/outcomes.md"
# (metric cell, figure cell, linked page, contexts the page must state)
EXPECTED = [
    (
        "Share of the bill that is cache reads",
        "35.1%",
        COST_MODEL,
        ("| Line item | Share of cost |", "| cache read | 35.1% |"),
    ),
    (
        "A token once it enters context, vs its list price",
        "~2.6x",
        COST_MODEL,
        ("A token costs about 2.6x its list price once it enters context",),
    ),
    (
        "Summing usage per record instead of per request",
        "inflated one session's totals ~3.4x",
        "docs/measurements/usage-double-counting-trap.md",
        ("summing usage records inflated token totals about 3.4x in one session",),
    ),
    (
        "Deferred tool schemas: saving vs cache penalty",
        "~5x at the central footprint estimate (range ~2x–9x), with five-minute cache writes",
        "docs/measurements/deferred-tools-net-measurement.md",
        (
            "| Schema footprint `F` | Saving to cost |",
            "| 2,000 tokens | ~2x |",
            "| 5,000 tokens (central) | ~5x |",
            "| 8,000 tokens | ~9x |",
            "a footprint I estimated and didn't measure",
            "the saving was about 5 times the cost",
        ),
    ),
    (
        "Batching independent tool calls (projected, not tested)",
        "~16% of the bill",
        COST_MODEL,
        (
            "| Batch independent tool calls into one request | ~16% of the bill |",
            "I projected the lever sizes; I didn't test them.",
        ),
    ),
    (
        "Bundled `/code-review` vs a plain fresh reviewer",
        "no more findings, ~14× the tokens, on one small test",
        "docs/delivery-process.md",
        (
            "On one change with two planted bugs, Claude Code's bundled `/code-review` found no more than"
            " a plain fresh subagent and used about 14× the tokens",
        ),
    ),
    (
        "Agent commits later reverted, per repo",
        "0–1%",
        OUTCOMES,
        ("Across the four repos, 0–1% of agent commits were later reverted",),
    ),
    (
        "Agent commits that fix a review finding, per repo",
        "1–17%",
        OUTCOMES,
        ("and 1–17% fix a review finding.",),
    ),
]


def norm(text: str) -> str:
    return " ".join(text.split())


def table_rows(readme: str) -> list[list[str]]:
    after = readme.split(END_MARKER, 1)[1].split("\n## ", 1)[0]
    rows = [
        ln
        for ln in after.splitlines()
        if ln.startswith("|") and not ln.startswith("|---")
    ]
    return [[c.strip() for c in ln.strip("|").split("|")] for ln in rows[1:]]


def table_problems(readme: str, root: Path) -> list[str]:
    rows = table_rows(readme)
    if len(rows) != len(EXPECTED):
        return [f"README has {len(rows)} cost rows, expected {len(EXPECTED)}"]
    problems = []
    for (metric, figure, source), (want_metric, want_figure, page, contexts) in zip(
        rows, EXPECTED
    ):
        if [metric, figure] != [want_metric, want_figure]:
            problems.append(
                f"row {metric!r} | {figure!r} != {want_metric!r} | {want_figure!r}"
            )
        link = LINK.search(source)
        if not link or link.group(1) != page:
            problems.append(f"{want_metric}: source link is not {page}")
        text = norm((root / page).read_text(encoding="utf-8"))
        problems += [
            f"{page} no longer says {c!r}" for c in contexts if norm(c) not in text
        ]
    return problems


def test_cost_table_matches_expected_rows_and_sources() -> None:
    assert (
        table_problems((REPO_ROOT / "README.md").read_text(encoding="utf-8"), REPO_ROOT)
        == []
    )
