"""Every figure in README's hand-kept cost table is still stated by the page its row links."""

from __future__ import annotations

import re
from pathlib import Path

from conftest import REPO_ROOT

END_MARKER = "<!-- context-cost:end -->"
FIGURE = re.compile(r"(?<![\w.])\d+(?:\.\d+)?(?:%|x|×)?")
LINK = re.compile(r"\]\(([^)#]+)(?:#[^)]*)?\)")


def table_rows(readme: str) -> list[list[str]]:
    after = readme.split(END_MARKER, 1)[1].split("\n## ", 1)[0]
    rows = [
        ln
        for ln in after.splitlines()
        if ln.startswith("|") and not ln.startswith("|---")
    ]
    return [[c.strip() for c in ln.strip("|").split("|")] for ln in rows[1:]]


def stale_figures(readme: str, root: Path) -> list[str]:
    problems = []
    for metric, figure, source in table_rows(readme):
        link = LINK.search(source)
        figures = FIGURE.findall(figure)
        if not link or not figures:
            problems.append(f"{metric}: needs a figure and a source link")
            continue
        page = (root / link.group(1)).read_text(encoding="utf-8")
        for fig in figures:
            if not re.search(rf"(?<![\d.]){re.escape(fig)}(?!\d)", page):
                problems.append(f"{metric}: {fig} not in {link.group(1)}")
    return problems


def test_cost_table_has_rows() -> None:
    assert len(table_rows((REPO_ROOT / "README.md").read_text(encoding="utf-8"))) >= 3


def test_cost_figures_match_source_pages() -> None:
    assert (
        stale_figures((REPO_ROOT / "README.md").read_text(encoding="utf-8"), REPO_ROOT)
        == []
    )
