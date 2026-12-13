"""docs/measurements/outcomes.md matches the repos it reports on.

The claudeconf column equals `scripts/outcome_stats.py` over the history before the page's last edit
(HEAD while the page has uncommitted edits), so unrelated commits never stale it. Each other column
equals that project's README outcome row when the project is checked out beside this repo (skipped
otherwise). The summary sentence states each row's lowest-to-highest range, which the README cost
table copies (`test_readme_cost_figures.py`). The page's review table equals
`outcome_stats.py --reviews` over each column's checkout up to the page's last commit.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

from conftest import REPO_ROOT

PAGE = "docs/measurements/outcomes.md"
STATS = "scripts/outcome_stats.py"
PROJECTS = ("crash-dash", "my-vector", "transcribe-offline")
REVERTED = "Agent commits later reverted"
REVIEW_FIX = "Agent commits that fix a review finding"
VERDICT = "Review verdict"
# WITHOUT_COLUMN: repos whose public history yields no review data, so the page gives them no column
REVIEW_COLUMNS = ("crash-dash (private history)", "my-vector")
WITHOUT_COLUMN = ("crash-dash", "transcribe-offline")


def run(*cmd: str) -> str:
    return subprocess.run(
        cmd, cwd=REPO_ROOT, capture_output=True, text=True, check=True
    ).stdout


def page_text() -> str:
    return (REPO_ROOT / PAGE).read_text(encoding="utf-8")


def page_table(text: str, first: str = "Outcome") -> dict[str, dict[str, str]]:
    """The table whose first header cell is `first`."""
    block = text.split(f"| {first} |", 1)[1].split("\n\n", 1)[0]
    lines = [
        ln
        for ln in f"| {first} |{block}".splitlines()
        if ln.startswith("|") and not ln.startswith("|---")
    ]
    cells = [[c.strip() for c in ln.strip("|").split("|")] for ln in lines]
    header = cells[0][1:]
    return {row[0]: dict(zip(header, row[1:], strict=True)) for row in cells[1:]}


def share(value: str) -> float:
    return {"under 1%": 0.5, "over 99%": 99.5}.get(value) or int(value.rstrip("%"))


def span(values: list[str]) -> str:
    lo, hi = min(values, key=share), max(values, key=share)
    if lo == hi:
        return lo
    plain = all(v[:-1].isdigit() for v in (lo, hi))
    return f"{lo[:-1]}–{hi}" if plain else f"{lo} to {hi}"


def stats_rev() -> str:
    if run("git", "status", "--porcelain", "--", PAGE):
        return "HEAD"
    return run("git", "log", "-1", "--format=%H", "--", PAGE).strip() + "^"


def test_claudeconf_column_matches_this_repos_history() -> None:
    if run("git", "rev-parse", "--is-shallow-repository").strip() != "false":
        pytest.skip("needs the full git history; CI checks out a shallow clone")
    rev = stats_rev()
    out = run(sys.executable, "-I", STATS, rev)
    want = dict(line.split(": ", 1) for line in out.splitlines())
    got = {label: cols["claudeconf"] for label, cols in page_table(page_text()).items()}
    assert got == want, f"{PAGE} claudeconf column vs `{STATS} {rev}`"


@pytest.mark.parametrize("project", PROJECTS)
def test_project_column_matches_its_readme(project: str) -> None:
    readme = REPO_ROOT.parent / project / "README.md"
    if not readme.is_file():
        pytest.skip(f"{project} is not checked out beside this repo")
    text = readme.read_text(encoding="utf-8")
    for label, cols in page_table(page_text()).items():
        cell = re.search(rf"^\| {re.escape(label)} \| ([^|]+?) \|", text, re.M)
        assert cell, f"{project}/README.md has no outcome row {label!r}"
        assert cell[1] == cols[project], f"{PAGE} {project} {label!r} != its README"


def test_summary_sentence_states_each_rows_range() -> None:
    text = page_text()
    table = page_table(text)
    sentence = (
        f"Across the four repos, {span(list(table[REVERTED].values()))} of agent"
        f" commits were later reverted and {span(list(table[REVIEW_FIX].values()))}"
        " fix a review finding."
    )
    assert sentence in " ".join(text.split())


def review_checkout(column: str) -> str:
    """Sibling checkout a column counts; a private one is named only in the private config."""
    if "private" not in column:
        return column
    dotfiles = Path(os.environ.get("DOTFILES") or REPO_ROOT.parent / "dotfiles")
    config = dotfiles / "claudeconf-publish" / "portfolio.toml"
    if not config.is_file():
        pytest.skip("the private config is not on this machine")
    return tomllib.loads(config.read_text(encoding="utf-8"))["review_histories"][column]


def review_stats(checkout: str) -> dict[str, str]:
    repo = REPO_ROOT.parent / checkout
    if not (repo / ".git").exists():
        pytest.skip(f"{checkout} is not checked out beside this repo")
    edited = run("git", "status", "--porcelain", "--", PAGE)
    until = (
        []
        if edited
        else [run("git", "log", "-1", "--format=%cI", "--", PAGE).strip()]
    )
    out = run(sys.executable, "-I", STATS, "--reviews", str(repo), *until)
    return dict(line.split(": ", 1) for line in out.splitlines())


def test_review_table_has_one_column_per_pinned_history() -> None:
    table = page_table(page_text(), VERDICT)
    assert all(list(cols) == list(REVIEW_COLUMNS) for cols in table.values())


@pytest.mark.parametrize("column", REVIEW_COLUMNS)
def test_review_column_matches_its_history(column: str) -> None:
    want = review_stats(review_checkout(column))
    table = page_table(page_text(), VERDICT)
    assert {label: cols[column] for label, cols in table.items()} == want


@pytest.mark.parametrize("checkout", WITHOUT_COLUMN)
def test_repo_without_a_column_has_no_review_data(checkout: str) -> None:
    assert review_stats(checkout) == {}
