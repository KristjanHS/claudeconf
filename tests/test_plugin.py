"""The delivery-loop plugin ships what its skills cite: nothing in them points at the author's ~/.claude/."""

from __future__ import annotations

import json
import re

import pytest

from conftest import REPO_ROOT

PLUGIN = json.loads((REPO_ROOT / ".claude-plugin" / "plugin.json").read_text())
REFS = REPO_ROOT / ".claude" / "references"
REF_PREFIX = "${CLAUDE_SKILL_DIR}/../../references/"
# .md names the skills read or write in the user's own project or memory, not shipped files.
USER_FILES = {
    "CLAUDE.md",
    "project_state.md",
    "roadmap.md",
    "upstream-pr-candidates.md",
}
CITE = re.compile(r"[^\s`(]*?([\w-]+\.md)\b")


def bad_cites(text: str) -> list[str]:
    """Reference cites that would not resolve from an installed plugin."""
    bad = []
    for m in CITE.finditer(text):
        cite, name = m.group(0), m.group(1)
        if name in USER_FILES or name == "SKILL.md" or cite.startswith("docs/plans/"):
            continue
        if cite != REF_PREFIX + name or not (REFS / name).is_file():
            bad.append(cite)
    return bad + re.findall(r"(?:~|\$HOME)/\.claude/(?!projects/)\S*", text)


def test_manifest_lists_the_ship_set_and_every_path_exists() -> None:
    assert {s.rsplit("/", 1)[1] for s in PLUGIN["skills"]} == {
        "mybrain",
        "qimpag",
        "impag",
        "finishing-a-development-branch",
        "brutal-honesty-review",
    }
    assert PLUGIN["agents"] == ["./.claude/agents/code-reviewer.md"]
    commands = [
        hook["command"]
        for groups in PLUGIN["hooks"].values()
        for group in groups
        for hook in group["hooks"]
    ]
    scripts = [re.search(r"\$\{CLAUDE_PLUGIN_ROOT\}/([^\"]+)", c) for c in commands]
    assert scripts and all(scripts)
    paths = [f"{s}/SKILL.md" for s in PLUGIN["skills"]] + PLUGIN["agents"]
    paths += [m[1] for m in scripts if m]
    assert [p for p in paths if not (REPO_ROOT / p).is_file()] == []


@pytest.mark.parametrize("skill", PLUGIN["skills"])
def test_shipped_skill_cites_resolve(skill: str) -> None:
    assert not bad_cites((REPO_ROOT / skill / "SKILL.md").read_text())


@pytest.mark.parametrize(
    "cite",
    [
        "~/.claude/references/memory-system.md",
        "`memory-system.md`",
        f"`{REF_PREFIX}not-shipped.md`",
        "~/.claude/rules/",
        "$HOME/.claude/hooks/x.py",
    ],
)
def test_unresolvable_cite_is_caught(cite: str) -> None:
    assert bad_cites(f"see {cite} now")


@pytest.mark.parametrize("skill", ["impag", "mybrain"])
def test_dispatching_skill_names_the_plugin_reviewer(skill: str) -> None:
    """A bare agent name does not resolve to a plugin agent."""
    text = (REPO_ROOT / ".claude" / "skills" / skill / "SKILL.md").read_text()
    dispatches = [
        ln
        for ln in text.splitlines()
        if "fresh `code-reviewer`" in ln or 'subagent_type="code-reviewer"' in ln
    ]
    assert dispatches
    assert all(f"{PLUGIN['name']}:code-reviewer" in ln for ln in dispatches)
