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
    return bad + re.findall(r"~/\.claude/(?!projects/)\S*", text)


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
    ],
)
def test_unresolvable_cite_is_caught(cite: str) -> None:
    assert bad_cites(f"see {cite} now")


@pytest.mark.parametrize("skill", ["impag", "mybrain"])
def test_dispatching_skill_names_the_plugin_reviewer(skill: str) -> None:
    """A bare agent name does not resolve to a plugin agent."""
    text = (REPO_ROOT / ".claude" / "skills" / skill / "SKILL.md").read_text()
    assert f"{PLUGIN['name']}:code-reviewer" in text
