"""scripts/outcome_stats.py verdict() over literal commit messages; needs no sibling checkout."""

from __future__ import annotations

import importlib.util

import pytest

from conftest import REPO_ROOT

_spec = importlib.util.spec_from_file_location(
    "outcome_stats", REPO_ROOT / "scripts" / "outcome_stats.py"
)
assert _spec is not None and _spec.loader is not None
outcome_stats = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(outcome_stats)

CASES = [
    # a review named in a body line tallies there or in the next paragraph
    ("fix: x\n\nReview of abc: no Critical, two Important.", "important"),
    (
        "fix: x\n\nReview of abc returned:\n\n- Critical: none\n- Important: one",
        "important",
    ),
    # a review named only in the subject: its tally may sit anywhere in the body
    (
        "fix(review): close the round\n\nFour findings.\n\n- CRITICAL — x\n- IMPORTANT — y",
        "critical",
    ),
    (
        "fix: review fixes\n\n(Context.)\n\nCRITICAL (C1). x\n\nIMPORTANT (I2). y",
        "critical",
    ),
    (
        "fix(x): seven review findings\n\nNumbers unchanged.\n\nIMPORTANT 2 — x",
        "important",
    ),
    # plurals
    ("fix: x\n\nReview of abc returned two CRITICALs, both fixed.", "critical"),
    ("fix: x\n\nReview: no Criticals, three Importants.", "important"),
    # finding ids count as findings
    (
        "fix: x\n\nReview of a..b (code-reviewer, no Critical):\n- I1 probe: x\n- I2 probe: y",
        "important",
    ),
    ("plan: done\n\nReview a..b: 0 Critical, I1/I2 + N1–N3 fixed", "important"),
    ("fix(review): x\n\n- C1: a\n- I1: b", "critical"),
    ("fix: x\n\nFollow-up (review C1), tests added", "critical"),
    ("docs(plans): x\n\nStage C1 shipped; C2 waits", None),
    # only one severity ruled out: not counted
    ("fix(review): trim\n\nReview returned no Critical/Blocking. Fixes applied.", None),
    ("fix: x\n\nReview: no Important.", None),
    # negation after the severity word
    ("fix: x\n\nReview: Critical: none, Important: 2", "important"),
    ("fix: x\n\nReview: Critical 0, Important 0", "clean"),
    ("fix: x\n\nReview: Critical (0), Important (0)", "clean"),
    ("fix: x\n\nReview: Critical/Important: none", "clean"),
    ("fix: x\n\nReview: Critical or Important — none", "clean"),
    # negation before it
    ("fix: x\n\nReview: no Critical or Important", "clean"),
    ("fix: x\n\nReview: neither Critical nor Important", "clean"),
    ("fix: x\n\nReview found nothing Critical and nothing Important", "clean"),
    ("fix: x\n\nReview: not Critical, not Important", "clean"),
    ("fix: x\n\nReview: none Critical, none Important", "clean"),
    # a found mention outranks a negated one; a count is not a zero
    ("fix: x\n\nReview: no Critical at first; re-review: Critical 1", "critical"),
    ("fix: x\n\nReview: Critical 1, Important 0", "critical"),
    # not a severity
    ("fix: x\n\nReview: the critical path is unchanged.", None),
    ("fix: x\n\nReview notes the critical points.", None),
    ("fix: x\n\nNo tally line here, but Critical and Important appear.", None),
    ("fix: x\n\nReviewed.\n\nNotes.\n\nCritical and Important, out of range.", None),
]


@pytest.mark.parametrize(("message", "want"), CASES)
def test_verdict(message: str, want: str | None) -> None:
    assert outcome_stats.verdict(message) == want
